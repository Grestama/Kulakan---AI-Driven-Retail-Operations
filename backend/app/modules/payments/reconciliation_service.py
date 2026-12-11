"""Subphase 9.5 Payment Status Inquiry, Reconciliation, Cancellation & Read Query Service."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission, UserRole
from app.db.models.payment import Payment, PaymentAttempt, PaymentStatusHistory
from app.integrations.midtrans.base import PaymentProvider
from app.modules.audit.service import AuditService
from app.modules.payments.enums import (
    PaymentAttemptStatus,
    PaymentStatus,
    ReconciliationStatus,
)
from app.modules.payments.exceptions import (
    InvalidPaymentStateError,
    PaymentNotFoundError,
    PaymentProviderRejectedError,
    PaymentVerificationMismatchError,
)
from app.modules.payments.repository import PaymentRepository
from app.modules.payments.reservation_service import StockReservationService
from app.modules.payments.schemas import (
    CancelPaymentRequest,
    PaymentAttemptHistoryResponse,
    PaymentResponse,
    QRISDisplayResponse,
)
from app.modules.payments.serializers import (
    to_attempt_history_response,
    to_payment_response,
    to_qris_display_response,
)
from app.modules.payments.status_engine import (
    GatewayStatusObservation,
    PaymentTransitionService,
)
from app.modules.pos.enums import SaleStatus
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError


class PaymentReconciliationService:
    """Handles Midtrans GET Status inquiry, reconciliation, safe cancellation, and reads."""

    def __init__(
        self,
        session: Session,
        *,
        provider: PaymentProvider | None = None,
        configured_merchant_id: str | None = None,
    ) -> None:
        self._session = session
        self._provider = provider
        self._repo = PaymentRepository(session)
        self._reservations = StockReservationService(session)
        self._audit = AuditService(session)
        self._transitions = PaymentTransitionService(
            session,
            audit=self._audit,
            configured_merchant_id=configured_merchant_id,
        )

    @staticmethod
    def _require_payment_read(actor: AuthContext) -> None:
        if not (
            actor.has_permission(Permission.SALES_READ)
            or actor.has_permission(Permission.REPORTS_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view payment records.")

    @staticmethod
    def _require_payment_action(
        actor: AuthContext, *, allow_finance_reconcile: bool = False
    ) -> None:
        is_pos_writer = actor.has_permission(Permission.POS_ACCESS) and actor.has_permission(
            Permission.SALES_CREATE
        )
        is_reconciler = allow_finance_reconcile and actor.has_permission(Permission.REPORTS_APPROVE)
        if not (is_pos_writer or is_reconciler):
            raise ForbiddenError("Insufficient permissions to manage or reconcile payments.")

    def _select_target_attempt(self, payment: Payment) -> PaymentAttempt:
        """Select the active attempt if present, otherwise the most recent attempt."""
        attempts = self._repo.list_attempts_for_payment(payment.id)
        if not attempts:
            raise PaymentNotFoundError("No payment attempt found for this payment.")
        if payment.active_attempt_id is not None:
            for att in attempts:
                if att.id == payment.active_attempt_id:
                    return att
        return attempts[-1]

    @staticmethod
    def _assert_cashier_sale_ownership(actor: AuthContext, sale_cashier_id: uuid.UUID) -> None:
        if (
            actor.role == UserRole.CASHIER
            and not actor.has_permission(Permission.REPORTS_READ)
            and sale_cashier_id != actor.user_id
        ):
            raise ForbiddenError(
                "Kasir hanya dapat mengakses pembayaran transaksi miliknya sendiri."
            )

    def get_payment(self, actor: AuthContext, payment_id: uuid.UUID) -> PaymentResponse:
        """Fetch a single store-scoped Payment with its active/latest QRIS attempt."""
        self._require_payment_read(actor)
        payment = self._repo.get_payment_by_id(payment_id, include_attempts=True)
        if payment is None:
            raise PaymentNotFoundError("Payment record was not found.")
        assert_same_store(actor, payment.store_id)
        sale = self._repo.get_sale_with_items(payment.sale_id)
        assert sale is not None
        self._assert_cashier_sale_ownership(actor, sale.cashier_id)
        return to_payment_response(payment, sale)

    def get_payment_by_sale(self, actor: AuthContext, sale_id: uuid.UUID) -> PaymentResponse:
        """Fetch the store-scoped Payment associated with a Sale ID."""
        self._require_payment_read(actor)
        payment = self._repo.get_payment_by_sale_id(sale_id, include_attempts=True)
        if payment is None:
            raise PaymentNotFoundError("No payment has been initiated for this sale.")
        assert_same_store(actor, payment.store_id)
        sale = self._repo.get_sale_with_items(payment.sale_id)
        assert sale is not None
        self._assert_cashier_sale_ownership(actor, sale.cashier_id)
        return to_payment_response(payment, sale)

    def get_qris_details(self, actor: AuthContext, payment_id: uuid.UUID) -> QRISDisplayResponse:
        """Return safe QRIS display metadata (qr_string, qr_code_url, expiry) for POS screens."""
        self._require_payment_read(actor)
        payment = self._repo.get_payment_by_id(payment_id, include_attempts=True)
        if payment is None:
            raise PaymentNotFoundError("Payment record was not found.")
        assert_same_store(actor, payment.store_id)
        sale = self._repo.get_sale_with_items(payment.sale_id)
        assert sale is not None
        self._assert_cashier_sale_ownership(actor, sale.cashier_id)
        attempt = self._select_target_attempt(payment)
        return to_qris_display_response(payment, sale, attempt)

    def get_attempt_history(
        self,
        actor: AuthContext,
        payment_id: uuid.UUID,
    ) -> PaymentAttemptHistoryResponse:
        """Return full attempt retry timeline and append-only status history."""
        self._require_payment_read(actor)
        payment = self._repo.get_payment_by_id(payment_id)
        if payment is None:
            raise PaymentNotFoundError("Payment record was not found.")
        assert_same_store(actor, payment.store_id)
        sale = self._repo.get_sale_with_items(payment.sale_id)
        assert sale is not None
        self._assert_cashier_sale_ownership(actor, sale.cashier_id)
        attempts = self._repo.list_attempts_for_payment(payment.id)
        histories = self._repo.list_status_histories_for_payment(payment.id)
        return to_attempt_history_response(payment, attempts, histories)

    def _require_provider(self) -> PaymentProvider:
        if self._provider is None:
            raise RuntimeError("PaymentProvider is required for gateway status/cancel operations.")
        return self._provider

    def reconcile_payment_status(
        self,
        actor: AuthContext,
        payment_id: uuid.UUID,
        *,
        source: str = "reconcile_api",
        allow_finance_reconcile: bool = True,
    ) -> PaymentResponse:
        """Query Midtrans GET Status API and atomically synchronize Payment, Sale & Stock."""
        self._require_payment_action(actor, allow_finance_reconcile=allow_finance_reconcile)
        provider = self._require_provider()

        payment = self._repo.get_payment_by_id(payment_id)
        if payment is None:
            raise PaymentNotFoundError("Payment record was not found.")
        assert_same_store(actor, payment.store_id)

        target_attempt = self._select_target_attempt(payment)
        gateway_order_id = target_attempt.gateway_order_id
        attempt_id = target_attempt.id
        sale_id = payment.sale_id

        # Query Midtrans outside DB write locks
        status_result = provider.get_transaction_status(gateway_order_id)

        try:
            locked_payment = self._repo.get_payment_by_id(payment_id, for_update=True)
            locked_attempt = self._repo.get_attempt_by_id(attempt_id, for_update=True)
            locked_sale = self._repo.get_sale_with_items(sale_id, for_update=True)
            assert (
                locked_payment is not None
                and locked_attempt is not None
                and locked_sale is not None
            )

            if not status_result.found:
                # Midtrans 404: transaction never reached Midtrans (e.g., pre-send timeout).
                if PaymentAttemptStatus(locked_attempt.status) in {
                    PaymentAttemptStatus.INITIATING,
                    PaymentAttemptStatus.RECONCILIATION_REQUIRED,
                }:
                    prev = locked_attempt.status
                    locked_attempt.status = PaymentAttemptStatus.FAILED.value
                    locked_attempt.gateway_status_code = "404"
                    locked_attempt.gateway_status_message = (
                        status_result.status_message or "Transaction not found at Midtrans."
                    )
                    locked_payment.status = PaymentStatus.FAILED.value
                    locked_payment.reconciliation_status = ReconciliationStatus.RECONCILED.value
                    locked_payment.active_attempt_id = None
                    if SaleStatus(locked_sale.status) == SaleStatus.AWAITING_PAYMENT:
                        locked_sale.status = SaleStatus.FAILED.value

                    released = self._reservations.release_attempt_reservations(
                        locked_attempt.id,
                        reason="reconciled_not_found_at_midtrans",
                    )
                    self._session.add(
                        PaymentStatusHistory(
                            store_id=locked_payment.store_id,
                            payment_id=locked_payment.id,
                            payment_attempt_id=locked_attempt.id,
                            previous_status=prev,
                            new_status=PaymentAttemptStatus.FAILED.value,
                            gateway_transaction_status="not_found",
                            source=source,
                            reason="Midtrans GET Status returned 404; attempt confirmed absent.",
                            actor_id=actor.user_id,
                        )
                    )
                    self._audit.record_event(
                        store_id=locked_payment.store_id,
                        actor_id=actor.user_id,
                        action="payment.reconciled_not_found",
                        entity_type="payment",
                        entity_id=locked_payment.id,
                        metadata={
                            "attempt_id": str(locked_attempt.id),
                            "gateway_order_id": gateway_order_id,
                            "released_reservations": released,
                        },
                    )
                    self._session.commit()
                else:
                    raise PaymentVerificationMismatchError(
                        "Midtrans status inquiry returned 404 for an existing registered attempt."
                    )
            else:
                observation = GatewayStatusObservation(
                    gateway_order_id=status_result.gateway_order_id,
                    gateway_transaction_status=status_result.transaction_status or "",
                    source=source,
                    gateway_transaction_id=status_result.gateway_transaction_id,
                    merchant_id=status_result.merchant_id,
                    payment_type=status_result.payment_type,
                    acquirer=status_result.acquirer,
                    gross_amount=status_result.gross_amount,
                    currency=status_result.currency,
                    fraud_status=status_result.fraud_status,
                    gateway_status_code=status_result.status_code,
                    gateway_status_message=status_result.status_message,
                    expiry_time=status_result.expiry_time,
                    transaction_time=status_result.transaction_time,
                    settlement_time=status_result.settlement_time,
                )
                self._transitions.apply_verified_status(
                    payment=locked_payment,
                    attempt=locked_attempt,
                    sale=locked_sale,
                    observation=observation,
                    actor_id=actor.user_id,
                )
                self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        refreshed_payment = self._repo.get_payment_by_id(payment_id, include_attempts=True)
        refreshed_sale = self._repo.get_sale_with_items(sale_id)
        assert refreshed_payment is not None and refreshed_sale is not None
        return to_payment_response(refreshed_payment, refreshed_sale)

    def cancel_payment(
        self,
        actor: AuthContext,
        payment_id: uuid.UUID,
        payload: CancelPaymentRequest,
    ) -> PaymentResponse:
        """Safely cancel a pending payment by notifying Midtrans first, then releasing stock.

        If Midtrans rejects cancellation with status 412 (e.g., customer settled right before
        cancel), automatically reconciles via GET Status so verified funds are NEVER dropped.
        """
        self._require_payment_action(actor, allow_finance_reconcile=False)
        provider = self._require_provider()

        cleaned_reason = clean_display_text(
            payload.reason,
            field_name="Cancellation reason",
            max_length=500,
        )

        payment = self._repo.get_payment_by_id(payment_id)
        if payment is None:
            raise PaymentNotFoundError("Payment record was not found.")
        assert_same_store(actor, payment.store_id)
        sale = self._repo.get_sale_with_items(payment.sale_id)
        assert sale is not None
        self._assert_cashier_sale_ownership(actor, sale.cashier_id)

        if PaymentStatus(payment.status) == PaymentStatus.PAID:
            raise InvalidPaymentStateError("Verified paid payments cannot be cancelled.")
        if PaymentStatus(payment.status) == PaymentStatus.CANCELLED:
            raise InvalidPaymentStateError("Payment is already cancelled.")

        active_attempt = self._repo.get_active_attempt_for_payment(payment.id)
        if active_attempt is not None:
            gateway_order_id = active_attempt.gateway_order_id
            attempt_id = active_attempt.id
            sale_id = payment.sale_id

            try:
                cancel_result = provider.cancel_transaction(gateway_order_id)
            except PaymentProviderRejectedError as exc:
                gw_code = (
                    str(exc.details.get("gateway_status_code"))
                    if isinstance(exc.details, dict)
                    else ""
                )
                if gw_code in {"412", "404", "407"}:
                    # Midtrans says status cannot be modified or doesn't exist -> reconcile truth!
                    return self.reconcile_payment_status(
                        actor,
                        payment_id,
                        source="cancel_reconcile_fallback",
                        allow_finance_reconcile=False,
                    )
                raise

            try:
                locked_payment = self._repo.get_payment_by_id(payment_id, for_update=True)
                locked_attempt = self._repo.get_attempt_by_id(attempt_id, for_update=True)
                locked_sale = self._repo.get_sale_with_items(sale_id, for_update=True)
                assert (
                    locked_payment is not None
                    and locked_attempt is not None
                    and locked_sale is not None
                )

                observation = GatewayStatusObservation(
                    gateway_order_id=cancel_result.gateway_order_id,
                    gateway_transaction_status=cancel_result.transaction_status,
                    source="cancel_api",
                    gateway_transaction_id=cancel_result.gateway_transaction_id,
                    gateway_status_code=cancel_result.status_code,
                    gateway_status_message=cleaned_reason,
                )
                self._transitions.apply_verified_status(
                    payment=locked_payment,
                    attempt=locked_attempt,
                    sale=locked_sale,
                    observation=observation,
                    actor_id=actor.user_id,
                )
                if SaleStatus(locked_sale.status) == SaleStatus.CANCELLED:
                    locked_sale.cancelled_by = actor.user_id
                    locked_sale.cancelled_at = locked_sale.cancelled_at or datetime.now(UTC)
                    locked_sale.cancellation_reason = cleaned_reason
                self._session.commit()
            except Exception:
                self._session.rollback()
                self._audit.discard_pending_events()
                raise

            self._audit.emit_committed_events()
            refreshed_payment = self._repo.get_payment_by_id(payment_id, include_attempts=True)
            refreshed_sale = self._repo.get_sale_with_items(sale_id)
            assert refreshed_payment is not None and refreshed_sale is not None
            return to_payment_response(refreshed_payment, refreshed_sale)

        # No active attempt (e.g., already EXPIRED or FAILED) -> cancel locally safely
        try:
            locked_payment = self._repo.get_payment_by_id(payment_id, for_update=True)
            locked_sale = self._repo.get_sale_with_items(payment.sale_id, for_update=True)
            assert locked_payment is not None and locked_sale is not None
            latest_attempt = self._select_target_attempt(locked_payment)
            prev_status = locked_payment.status

            locked_payment.status = PaymentStatus.CANCELLED.value
            locked_payment.active_attempt_id = None
            if SaleStatus(locked_sale.status) in {
                SaleStatus.AWAITING_PAYMENT,
                SaleStatus.EXPIRED,
                SaleStatus.FAILED,
            }:
                locked_sale.status = SaleStatus.CANCELLED.value
                locked_sale.cancelled_by = actor.user_id
                locked_sale.cancelled_at = datetime.now(UTC)
                locked_sale.cancellation_reason = cleaned_reason

            self._session.add(
                PaymentStatusHistory(
                    store_id=locked_payment.store_id,
                    payment_id=locked_payment.id,
                    payment_attempt_id=latest_attempt.id,
                    previous_status=prev_status,
                    new_status=PaymentStatus.CANCELLED.value,
                    source="cancel_api",
                    reason=cleaned_reason,
                    actor_id=actor.user_id,
                )
            )
            self._audit.record_event(
                store_id=locked_payment.store_id,
                actor_id=actor.user_id,
                action="payment.cancelled_local_inactive",
                entity_type="payment",
                entity_id=locked_payment.id,
                metadata={
                    "sale_id": str(locked_sale.id),
                    "previous_status": prev_status,
                    "reason": cleaned_reason,
                },
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        refreshed_payment = self._repo.get_payment_by_id(payment_id, include_attempts=True)
        refreshed_sale = self._repo.get_sale_with_items(payment.sale_id)
        assert refreshed_payment is not None and refreshed_sale is not None
        return to_payment_response(refreshed_payment, refreshed_sale)
