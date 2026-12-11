"""Subphase 9.4 Midtrans HTTP Notification Webhook Verification & Durable Processing Service."""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models.payment import PaymentNotificationEvent
from app.integrations.midtrans.base import parse_midtrans_timestamp
from app.integrations.midtrans.signature import MidtransSignatureVerifier
from app.modules.audit.service import AuditService
from app.modules.payments.enums import (
    NotificationProcessingStatus,
    NotificationVerificationStatus,
    PaymentStatus,
)
from app.modules.payments.exceptions import (
    InvalidPaymentDataError,
    PaymentSignatureInvalidError,
    PaymentVerificationMismatchError,
)
from app.modules.payments.repository import PaymentRepository
from app.modules.payments.schemas import MidtransWebhookPayload, WebhookAckResponse
from app.modules.payments.status_engine import (
    GatewayStatusObservation,
    PaymentTransitionService,
)
from app.modules.pos.pricing_service import quantize_money

logger = logging.getLogger(__name__)


def _sanitize_webhook_payload(payload: MidtransWebhookPayload) -> dict[str, Any]:
    """Extract minimal safe diagnostic subset (NEVER persist signature_key or secrets)."""
    return {
        "order_id": payload.order_id,
        "transaction_id": payload.transaction_id,
        "merchant_id": payload.merchant_id,
        "payment_type": payload.payment_type,
        "acquirer": payload.acquirer,
        "issuer": payload.issuer,
        "gross_amount": payload.gross_amount,
        "currency": payload.currency,
        "transaction_status": payload.transaction_status,
        "fraud_status": payload.fraud_status,
        "status_code": payload.status_code,
        "status_message": payload.status_message,
        "transaction_time": payload.transaction_time,
        "settlement_time": payload.settlement_time,
        "expiry_time": payload.expiry_time,
    }


def build_notification_dedup_key(payload: MidtransWebhookPayload) -> str:
    """Build deterministic dedup key distinguishing distinct transitions while catching replays."""
    tx_part = (payload.transaction_id or "").strip() or payload.order_id.strip()
    order_part = payload.order_id.strip()
    status_part = payload.transaction_status.strip().lower()
    code_part = payload.status_code.strip()
    fraud_part = (payload.fraud_status or "").strip().lower() or "none"
    return f"midtrans:{tx_part}:{order_part}:{status_part}:{code_part}:{fraud_part}"[:255]


class WebhookProcessingService:
    """Verifies Midtrans SHA-512 signatures, persists events durably, and applies transitions.

    Security & reliability guarantees:
    - Signature verification runs FIRST using dedicated ``MIDTRANS_SIGNATURE_SECRET_KEY``.
    - Invalid signatures & mismatched payloads are logged safely without exposing secrets.
    - Verified events are persisted inside the SAME atomic transaction as state & FEFO stock
      updates; any DB failure rolls back and returns non-2xx so Midtrans retries cleanly.
    - Replayed webhooks are deduplicated idempotently without double-deducting inventory.
    """

    def __init__(
        self,
        session: Session,
        *,
        signature_verifier: MidtransSignatureVerifier | None = None,
        verifier_resolver: (
            Callable[[str], tuple[MidtransSignatureVerifier | None, str | None]] | None
        ) = None,
        configured_merchant_id: str | None = None,
    ) -> None:
        self._session = session
        self._verifier = signature_verifier
        self._verifier_resolver = verifier_resolver
        self._configured_merchant_id = configured_merchant_id
        self._repo = PaymentRepository(session)
        self._audit = AuditService(session)
        self._transitions = PaymentTransitionService(
            session,
            audit=self._audit,
            configured_merchant_id=configured_merchant_id,
        )

    def _record_rejected_event(
        self,
        *,
        payload: MidtransWebhookPayload,
        verification_status: NotificationVerificationStatus,
        note: str,
        store_id: uuid.UUID | None = None,
        payment_id: uuid.UUID | None = None,
        payment_attempt_id: uuid.UUID | None = None,
        audit_action: str,
    ) -> None:
        try:
            event = PaymentNotificationEvent(
                store_id=store_id,
                payment_id=payment_id,
                payment_attempt_id=payment_attempt_id,
                provider="midtrans",
                event_dedup_key=f"rejected:{verification_status.value}:{uuid.uuid4().hex}",
                gateway_order_id=payload.order_id.strip()[:64],
                gateway_transaction_id=(
                    payload.transaction_id.strip()[:128] if payload.transaction_id else None
                ),
                notification_type="transaction_status_update",
                gateway_transaction_status=payload.transaction_status.strip().lower()[:32],
                gateway_status_code=payload.status_code.strip()[:16],
                verification_status=verification_status.value,
                processing_status=NotificationProcessingStatus.FAILED.value,
                processing_note=note[:500],
                minimal_payload_json=_sanitize_webhook_payload(payload),
                processed_at=datetime.now(UTC),
            )
            self._session.add(event)
            if store_id is not None:
                self._audit.record_event(
                    store_id=store_id,
                    actor_id=None,
                    action=audit_action,
                    entity_type="payment",
                    entity_id=payment_id,
                    metadata={
                        "gateway_order_id": payload.order_id.strip(),
                        "gateway_transaction_status": payload.transaction_status.strip().lower(),
                        "verification_status": verification_status.value,
                        "note": note[:300],
                    },
                )
            self._session.commit()
            self._audit.emit_committed_events()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            logger.exception("Failed to persist rejected Midtrans webhook diagnostic event.")

    def process_midtrans_notification(
        self,
        payload: MidtransWebhookPayload,
    ) -> WebhookAckResponse:
        """Verify, deduplicate, persist, and process a Midtrans Core API HTTP notification."""
        # 1. Resolve merchant verifier dynamically (central webhook) & verify SHA-512 FIRST
        verifier = self._verifier
        resolved_merchant_id = self._configured_merchant_id
        if self._verifier_resolver is not None:
            verifier, resolved_merchant_id = self._verifier_resolver(payload.order_id.strip())

        is_sig_valid = (
            verifier.verify(
                order_id=payload.order_id,
                status_code=payload.status_code,
                gross_amount=payload.gross_amount,
                provided_signature=payload.signature_key,
            )
            if verifier is not None
            else False
        )
        if not is_sig_valid:
            attempt_hint = self._repo.get_attempt_by_gateway_order_id(payload.order_id.strip())
            logger.warning(
                "Rejected Midtrans webhook with invalid signature (order_id=%s)",
                payload.order_id.strip(),
            )
            self._record_rejected_event(
                payload=payload,
                verification_status=NotificationVerificationStatus.REJECTED_INVALID_SIGNATURE,
                note="SHA-512 signature verification failed.",
                store_id=attempt_hint.store_id if attempt_hint else None,
                payment_id=attempt_hint.payment_id if attempt_hint else None,
                payment_attempt_id=attempt_hint.id if attempt_hint else None,
                audit_action="payment_webhook.invalid_signature",
            )
            raise PaymentSignatureInvalidError("Invalid Midtrans notification signature.")

        transitions = (
            PaymentTransitionService(
                self._session,
                audit=self._audit,
                configured_merchant_id=resolved_merchant_id,
            )
            if self._verifier_resolver is not None
            else self._transitions
        )

        # 2. Parse gross_amount safely
        try:
            gross_amount = quantize_money(Decimal(payload.gross_amount.strip()))
        except (InvalidOperation, ValueError) as exc:
            raise InvalidPaymentDataError(
                "Midtrans webhook gross_amount is not a valid numeric value."
            ) from exc

        # 3. Deterministic deduplication check for identical verified notifications
        dedup_key = build_notification_dedup_key(payload)
        existing_event = self._repo.get_notification_by_dedup_key(dedup_key)
        if existing_event is not None and existing_event.verification_status == (
            NotificationVerificationStatus.VERIFIED.value
        ):
            existing_payment_status: PaymentStatus | None = None
            if existing_event.payment_id is not None:
                pay = self._repo.get_payment_by_id(existing_event.payment_id)
                if pay is not None:
                    existing_payment_status = PaymentStatus(pay.status)
            return WebhookAckResponse(
                received=True,
                event_id=existing_event.id,
                processing_status=NotificationProcessingStatus.IGNORED_DUPLICATE,
                payment_id=existing_event.payment_id,
                payment_status=existing_payment_status,
                duplicate=True,
                note="Duplicate verified Midtrans notification ignored safely.",
            )

        # 4. Lookup local PaymentAttempt, Payment & Sale with row locks
        order_id = payload.order_id.strip()
        attempt = self._repo.get_attempt_by_gateway_order_id(order_id, for_update=True)
        if attempt is None:
            self._record_rejected_event(
                payload=payload,
                verification_status=NotificationVerificationStatus.REJECTED_MISMATCH,
                note="Notification order_id does not match any local payment attempt.",
                audit_action="payment_webhook.unknown_order",
            )
            raise PaymentVerificationMismatchError(
                "Midtrans notification order_id does not match any known payment attempt."
            )

        payment = self._repo.get_payment_by_id(attempt.payment_id, for_update=True)
        sale = self._repo.get_sale_with_items(attempt.sale_id, for_update=True)
        if payment is None or sale is None:
            raise PaymentVerificationMismatchError(
                "Associated payment or sale record could not be loaded."
            )

        observation = GatewayStatusObservation(
            gateway_order_id=order_id,
            gateway_transaction_status=payload.transaction_status.strip().lower(),
            source="webhook",
            gateway_transaction_id=(
                payload.transaction_id.strip() if payload.transaction_id else None
            ),
            merchant_id=payload.merchant_id.strip() if payload.merchant_id else None,
            payment_type=payload.payment_type.strip().lower() if payload.payment_type else None,
            acquirer=payload.acquirer.strip() if payload.acquirer else None,
            gross_amount=gross_amount,
            currency=payload.currency.strip().upper() if payload.currency else None,
            fraud_status=payload.fraud_status.strip().lower() if payload.fraud_status else None,
            gateway_status_code=payload.status_code.strip(),
            gateway_status_message=payload.status_message,
            expiry_time=parse_midtrans_timestamp(payload.expiry_time),
            transaction_time=parse_midtrans_timestamp(payload.transaction_time),
            settlement_time=parse_midtrans_timestamp(payload.settlement_time),
        )

        # 5. Validate local metadata match BEFORE persisting verified event
        try:
            transitions.validate_observation_against_attempt(
                attempt=attempt,
                sale=sale,
                observation=observation,
            )
        except PaymentVerificationMismatchError as exc:
            self._record_rejected_event(
                payload=payload,
                verification_status=NotificationVerificationStatus.REJECTED_MISMATCH,
                note=exc.message,
                store_id=payment.store_id,
                payment_id=payment.id,
                payment_attempt_id=attempt.id,
                audit_action="payment_webhook.mismatch_rejected",
            )
            raise

        # 6. Persist verified event + apply state & atomic FEFO stock update in ONE transaction
        event = PaymentNotificationEvent(
            store_id=payment.store_id,
            payment_id=payment.id,
            payment_attempt_id=attempt.id,
            provider="midtrans",
            event_dedup_key=dedup_key,
            gateway_order_id=order_id[:64],
            gateway_transaction_id=(
                payload.transaction_id.strip()[:128] if payload.transaction_id else None
            ),
            notification_type="transaction_status_update",
            gateway_transaction_status=observation.gateway_transaction_status[:32],
            gateway_status_code=payload.status_code.strip()[:16],
            verification_status=NotificationVerificationStatus.VERIFIED.value,
            processing_status=NotificationProcessingStatus.RECEIVED.value,
            minimal_payload_json=_sanitize_webhook_payload(payload),
        )

        try:
            self._session.add(event)
            self._session.flush()

            outcome = transitions.apply_verified_status(
                payment=payment,
                attempt=attempt,
                sale=sale,
                observation=observation,
                actor_id=None,
            )

            if outcome.result_code == "ignored_out_of_order":
                final_proc = NotificationProcessingStatus.IGNORED_OUT_OF_ORDER
            elif outcome.result_code == "already_in_target_state":
                final_proc = NotificationProcessingStatus.IGNORED_DUPLICATE
            else:
                final_proc = NotificationProcessingStatus.PROCESSED

            event.processing_status = final_proc.value
            event.processing_note = outcome.note[:500] if outcome.note else None
            event.processed_at = datetime.now(UTC)
            self._session.commit()
        except IntegrityError:
            # Concurrent exact duplicate webhook won the unique event_dedup_key insert
            self._session.rollback()
            self._audit.discard_pending_events()
            winner = self._repo.get_notification_by_dedup_key(dedup_key)
            if winner is not None:
                pay = (
                    self._repo.get_payment_by_id(winner.payment_id)
                    if winner.payment_id is not None
                    else None
                )
                return WebhookAckResponse(
                    received=True,
                    event_id=winner.id,
                    processing_status=NotificationProcessingStatus.IGNORED_DUPLICATE,
                    payment_id=winner.payment_id,
                    payment_status=PaymentStatus(pay.status) if pay else None,
                    duplicate=True,
                    note="Concurrent duplicate Midtrans notification deduplicated safely.",
                )
            raise
        except Exception:
            # Any DB persistence or atomic commit error rolls back cleanly and returns non-2xx
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        return WebhookAckResponse(
            received=True,
            event_id=event.id,
            processing_status=NotificationProcessingStatus(event.processing_status),
            payment_id=payment.id,
            payment_status=outcome.payment_status,
            duplicate=(
                event.processing_status == NotificationProcessingStatus.IGNORED_DUPLICATE.value
            ),
            note=outcome.note,
        )
