"""Authoritative Midtrans status mapping & atomic Payment/Sale/Inventory transition engine."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy.orm import Session

from app.db.models.payment import Payment, PaymentAttempt, PaymentStatusHistory
from app.db.models.sale import Sale
from app.modules.audit.service import AuditService
from app.modules.payments.enums import (
    PaymentAttemptStatus,
    PaymentStatus,
    ReconciliationStatus,
    is_valid_attempt_transition,
)
from app.modules.payments.exceptions import PaymentVerificationMismatchError
from app.modules.payments.repository import PaymentRepository
from app.modules.payments.reservation_service import StockReservationService
from app.modules.pos.enums import SaleStatus, StockDeductionStatus
from app.modules.pos.pricing_service import quantize_money


@dataclass(frozen=True)
class GatewayStatusObservation:
    """Verified status observation from either Midtrans HTTP Webhook or GET Status API."""

    gateway_order_id: str
    gateway_transaction_status: str
    source: str
    gateway_transaction_id: str | None = None
    merchant_id: str | None = None
    payment_type: str | None = None
    acquirer: str | None = None
    gross_amount: Decimal | None = None
    currency: str | None = None
    fraud_status: str | None = None
    gateway_status_code: str | None = None
    gateway_status_message: str | None = None
    expiry_time: datetime | None = None
    transaction_time: datetime | None = None
    settlement_time: datetime | None = None


@dataclass(frozen=True)
class TransitionOutcome:
    """Structured outcome returned by ``PaymentTransitionService.apply_verified_status``."""

    applied: bool
    result_code: Literal[
        "applied",
        "already_in_target_state",
        "ignored_out_of_order",
        "manual_reconciliation_flagged",
    ]
    previous_attempt_status: PaymentAttemptStatus
    new_attempt_status: PaymentAttemptStatus
    payment_status: PaymentStatus
    stock_deduction_outcome: str | None = None
    note: str | None = None


class PaymentStatusMapper:
    """Maps Midtrans ``transaction_status`` + ``fraud_status`` into canonical Kulakan states."""

    @staticmethod
    def map_gateway_status(
        *,
        transaction_status: str,
        fraud_status: str | None = None,
    ) -> tuple[PaymentAttemptStatus, bool]:
        """Return ``(target_attempt_status, needs_reconciliation_flag)``.

        Never fabricates ``PAID`` on ambiguous statuses (``challenge``, ``refund``, unknown).
        """
        tx = transaction_status.strip().lower()
        fraud = fraud_status.strip().lower() if fraud_status else None

        if tx == "settlement":
            if fraud in {None, "", "accept"}:
                return PaymentAttemptStatus.PAID, False
            if fraud == "deny":
                return PaymentAttemptStatus.FAILED, False
            return PaymentAttemptStatus.RECONCILIATION_REQUIRED, True

        if tx == "capture":
            if fraud == "accept":
                return PaymentAttemptStatus.PAID, False
            if fraud == "deny":
                return PaymentAttemptStatus.FAILED, False
            return PaymentAttemptStatus.RECONCILIATION_REQUIRED, True

        if tx in {"pending", "authorize"}:
            return PaymentAttemptStatus.PENDING, False

        if tx == "expire":
            return PaymentAttemptStatus.EXPIRED, False

        if tx in {"deny", "failure"}:
            return PaymentAttemptStatus.FAILED, False

        if tx == "cancel":
            return PaymentAttemptStatus.CANCELLED, False

        # Refund / partial_refund / chargeback / unknown gateway status -> flag reconciliation
        return PaymentAttemptStatus.RECONCILIATION_REQUIRED, True


class PaymentTransitionService:
    """Enforces identity validation, monotonic transitions, and atomic stock settlement.

    All mutations flush inside the caller's DB transaction so Webhook and Reconciliation
    services commit Payment, Attempt, Sale, StockReservation, StockMovement, StatusHistory,
    and AuditLog atomically together.
    """

    def __init__(
        self,
        session: Session,
        *,
        audit: AuditService | None = None,
        configured_merchant_id: str | None = None,
    ) -> None:
        self._session = session
        self._repo = PaymentRepository(session)
        self._reservations = StockReservationService(session)
        self._audit = audit or AuditService(session)
        self._configured_merchant_id = (
            configured_merchant_id.strip() if configured_merchant_id else None
        )

    def validate_observation_against_attempt(
        self,
        *,
        attempt: PaymentAttempt,
        sale: Sale,
        observation: GatewayStatusObservation,
    ) -> None:
        """Strictly verify gateway order_id, tx_id, merchant_id, amount, currency & method."""
        if observation.gateway_order_id.strip() != attempt.gateway_order_id:
            raise PaymentVerificationMismatchError(
                "Gateway order_id does not match local payment attempt."
            )

        if (
            attempt.gateway_transaction_id is not None
            and observation.gateway_transaction_id is not None
            and observation.gateway_transaction_id.strip() != attempt.gateway_transaction_id
        ):
            raise PaymentVerificationMismatchError(
                "Gateway transaction_id does not match local payment attempt."
            )

        if (
            self._configured_merchant_id is not None
            and observation.merchant_id is not None
            and observation.merchant_id.strip() != self._configured_merchant_id
        ):
            raise PaymentVerificationMismatchError(
                "Gateway merchant_id does not match configured Midtrans merchant_id."
            )

        if observation.gross_amount is not None:
            observed_amount = quantize_money(observation.gross_amount)
            expected_attempt_amount = quantize_money(Decimal(attempt.amount))
            expected_sale_amount = quantize_money(Decimal(sale.grand_total))
            if (
                observed_amount != expected_attempt_amount
                or observed_amount != expected_sale_amount
            ):
                raise PaymentVerificationMismatchError(
                    f"Gateway gross_amount ({observed_amount}) does not match local order total "
                    f"({expected_sale_amount})."
                )

        if observation.currency is not None:
            observed_currency = observation.currency.strip().upper()
            if observed_currency != attempt.currency.upper() or observed_currency != "IDR":
                raise PaymentVerificationMismatchError(
                    f"Gateway currency '{observed_currency}' does not match expected "
                    f"'{attempt.currency}'."
                )

        if observation.payment_type is not None:
            observed_type = observation.payment_type.strip().lower()
            if observed_type != attempt.payment_method.lower():
                raise PaymentVerificationMismatchError(
                    f"Gateway payment_type '{observed_type}' does not match expected "
                    f"'{attempt.payment_method}'."
                )

    def _record_history(
        self,
        *,
        payment: Payment,
        attempt: PaymentAttempt,
        previous_status: str | None,
        new_status: str,
        gateway_transaction_status: str | None,
        source: str,
        reason: str | None,
        actor_id: uuid.UUID | None,
    ) -> None:
        entry = PaymentStatusHistory(
            store_id=payment.store_id,
            payment_id=payment.id,
            payment_attempt_id=attempt.id,
            previous_status=previous_status,
            new_status=new_status,
            gateway_transaction_status=gateway_transaction_status,
            source=source,
            reason=reason[:500] if reason else None,
            actor_id=actor_id,
        )
        self._session.add(entry)

    def apply_verified_status(
        self,
        *,
        payment: Payment,
        attempt: PaymentAttempt,
        sale: Sale,
        observation: GatewayStatusObservation,
        actor_id: uuid.UUID | None = None,
    ) -> TransitionOutcome:
        """Apply a verified Midtrans status observation atomically inside caller's transaction."""
        self.validate_observation_against_attempt(
            attempt=attempt,
            sale=sale,
            observation=observation,
        )

        current_attempt_status = PaymentAttemptStatus(attempt.status)
        current_payment_status = PaymentStatus(payment.status)
        target_status, force_reconcile_flag = PaymentStatusMapper.map_gateway_status(
            transaction_status=observation.gateway_transaction_status,
            fraud_status=observation.fraud_status,
        )

        # Backfill verified gateway metadata if initially missing (e.g., after charge timeout)
        if attempt.gateway_transaction_id is None and observation.gateway_transaction_id:
            attempt.gateway_transaction_id = observation.gateway_transaction_id.strip()
        if observation.acquirer and not attempt.acquirer:
            attempt.acquirer = observation.acquirer.strip()
        if observation.expiry_time is not None and attempt.qris_expires_at is None:
            attempt.qris_expires_at = observation.expiry_time
            self._reservations.sync_reservation_expiry(attempt.id, observation.expiry_time)

        # 1. Duplicate / already in target state guard
        if current_attempt_status == target_status:
            if (
                target_status == PaymentAttemptStatus.RECONCILIATION_REQUIRED
                or force_reconcile_flag
            ):
                payment.reconciliation_status = ReconciliationStatus.RECONCILIATION_REQUIRED.value
            return TransitionOutcome(
                applied=False,
                result_code="already_in_target_state",
                previous_attempt_status=current_attempt_status,
                new_attempt_status=current_attempt_status,
                payment_status=PaymentStatus(payment.status),
                note=f"Attempt already in status '{current_attempt_status.value}'.",
            )

        # 2. Strict protection against downgrading an already PAID attempt or PAID payment
        if current_attempt_status == PaymentAttemptStatus.PAID:
            if force_reconcile_flag:
                payment.reconciliation_status = ReconciliationStatus.RECONCILIATION_REQUIRED.value
                self._record_history(
                    payment=payment,
                    attempt=attempt,
                    previous_status=current_attempt_status.value,
                    new_status=current_attempt_status.value,
                    gateway_transaction_status=observation.gateway_transaction_status,
                    source=observation.source,
                    reason=(
                        f"Post-settlement gateway event '{observation.gateway_transaction_status}' "
                        "flagged for manual reconciliation."
                    ),
                    actor_id=actor_id,
                )
                self._audit.record_event(
                    store_id=payment.store_id,
                    actor_id=actor_id,
                    action="payment.post_settlement_reconciliation_flagged",
                    entity_type="payment",
                    entity_id=payment.id,
                    metadata={
                        "attempt_id": str(attempt.id),
                        "gateway_order_id": attempt.gateway_order_id,
                        "gateway_transaction_status": observation.gateway_transaction_status,
                        "source": observation.source,
                    },
                )
                self._session.flush()
                return TransitionOutcome(
                    applied=False,
                    result_code="manual_reconciliation_flagged",
                    previous_attempt_status=current_attempt_status,
                    new_attempt_status=current_attempt_status,
                    payment_status=PaymentStatus(payment.status),
                    note="Post-settlement event flagged for manual reconciliation.",
                )
            return TransitionOutcome(
                applied=False,
                result_code="ignored_out_of_order",
                previous_attempt_status=current_attempt_status,
                new_attempt_status=current_attempt_status,
                payment_status=PaymentStatus(payment.status),
                note=(
                    f"Ignored out-of-order '{observation.gateway_transaction_status}' event "
                    "for already PAID attempt."
                ),
            )

        # 3. Double-settlement protection: another attempt already paid this Sale!
        if target_status == PaymentAttemptStatus.PAID and (
            current_payment_status == PaymentStatus.PAID
            or SaleStatus(sale.status) == SaleStatus.PAID
        ):
            attempt.status = PaymentAttemptStatus.PAID.value
            attempt.paid_at = observation.settlement_time or datetime.now(UTC)
            attempt.gateway_transaction_status = observation.gateway_transaction_status
            attempt.fraud_status = observation.fraud_status
            attempt.gateway_status_code = observation.gateway_status_code
            attempt.gateway_status_message = observation.gateway_status_message
            payment.reconciliation_status = ReconciliationStatus.RECONCILIATION_REQUIRED.value
            self._reservations.release_attempt_reservations(
                attempt.id,
                reason="duplicate_attempt_settlement_flagged_for_refund",
            )
            self._record_history(
                payment=payment,
                attempt=attempt,
                previous_status=current_attempt_status.value,
                new_status=PaymentAttemptStatus.PAID.value,
                gateway_transaction_status=observation.gateway_transaction_status,
                source=observation.source,
                reason=(
                    "Secondary attempt settled after order was already PAID; "
                    "stock NOT deducted twice — manual refund reconciliation required."
                ),
                actor_id=actor_id,
            )
            self._audit.record_event(
                store_id=payment.store_id,
                actor_id=actor_id,
                action="payment.duplicate_settlement_detected",
                entity_type="payment",
                entity_id=payment.id,
                metadata={
                    "attempt_id": str(attempt.id),
                    "gateway_order_id": attempt.gateway_order_id,
                    "gateway_transaction_id": attempt.gateway_transaction_id,
                    "source": observation.source,
                },
            )
            self._session.flush()
            return TransitionOutcome(
                applied=True,
                result_code="manual_reconciliation_flagged",
                previous_attempt_status=current_attempt_status,
                new_attempt_status=PaymentAttemptStatus.PAID,
                payment_status=PaymentStatus(payment.status),
                stock_deduction_outcome="already_deducted",
                note="Duplicate settlement across attempts flagged; stock not deducted twice.",
            )

        # 4. Validate attempt transition matrix (blocks out-of-order EXPIRED -> PENDING, etc.)
        if not is_valid_attempt_transition(current_attempt_status, target_status):
            return TransitionOutcome(
                applied=False,
                result_code="ignored_out_of_order",
                previous_attempt_status=current_attempt_status,
                new_attempt_status=current_attempt_status,
                payment_status=PaymentStatus(payment.status),
                note=(
                    f"Ignored out-of-order transition '{current_attempt_status.value}' -> "
                    f"'{target_status.value}'."
                ),
            )

        # Update common gateway fields on attempt
        attempt.gateway_transaction_status = observation.gateway_transaction_status
        attempt.fraud_status = observation.fraud_status
        attempt.gateway_status_code = observation.gateway_status_code
        attempt.gateway_status_message = observation.gateway_status_message

        # 5. SETTLEMENT (PAID) — Atomic Payment + Sale + Single FEFO Stock Deduction
        if target_status == PaymentAttemptStatus.PAID:
            now = datetime.now(UTC)
            paid_at = observation.settlement_time or observation.transaction_time or now

            # Commit FEFO stock atomically inside this same transaction
            stock_result = self._reservations.commit_attempt_reservations_for_paid_sale(
                sale=sale,
                attempt=attempt,
                actor_id=actor_id,
            )

            attempt.status = PaymentAttemptStatus.PAID.value
            attempt.paid_at = paid_at

            payment.status = PaymentStatus.PAID.value
            payment.paid_at = paid_at
            payment.active_attempt_id = attempt.id
            payment.gateway_order_id = attempt.gateway_order_id
            payment.gateway_transaction_id = attempt.gateway_transaction_id

            sale.status = SaleStatus.PAID.value
            sale.paid_at = paid_at
            sale.payment_method = attempt.payment_method
            sale.payment_reference = attempt.gateway_transaction_id or attempt.gateway_order_id

            from app.modules.kitchen.consumption_service import RecipeConsumptionService

            consumption, _cons_replayed = RecipeConsumptionService(
                self._session
            ).consume_for_final_sale_in_tx(
                sale=sale,
                actor_id=actor_id,
                audit=self._audit,
            )

            if stock_result.outcome == "manual_stock_reconciliation_required":
                payment.reconciliation_status = (
                    ReconciliationStatus.MANUAL_STOCK_RECONCILIATION_REQUIRED.value
                )
            elif stock_result.outcome == "no_direct_items":
                if consumption is not None and consumption.status == "completed":
                    sale.stock_deduction_status = StockDeductionStatus.DEDUCTED.value
                    sale.stock_deducted_at = sale.stock_deducted_at or now
                if (
                    payment.reconciliation_status
                    == ReconciliationStatus.RECONCILIATION_REQUIRED.value
                ):
                    payment.reconciliation_status = ReconciliationStatus.RECONCILED.value
                else:
                    payment.reconciliation_status = ReconciliationStatus.NONE.value
            else:
                sale.stock_deduction_status = StockDeductionStatus.DEDUCTED.value
                sale.stock_deducted_at = sale.stock_deducted_at or now
                if (
                    payment.reconciliation_status
                    == ReconciliationStatus.RECONCILIATION_REQUIRED.value
                ):
                    payment.reconciliation_status = ReconciliationStatus.RECONCILED.value
                else:
                    payment.reconciliation_status = ReconciliationStatus.NONE.value

            # Defensively release reservations on any other attempt belonging to this payment
            for other in self._repo.list_attempts_for_payment(payment.id):
                if other.id != attempt.id:
                    self._reservations.release_attempt_reservations(
                        other.id,
                        reason="superseded_by_paid_attempt",
                    )

            self._record_history(
                payment=payment,
                attempt=attempt,
                previous_status=current_attempt_status.value,
                new_status=PaymentAttemptStatus.PAID.value,
                gateway_transaction_status=observation.gateway_transaction_status,
                source=observation.source,
                reason=stock_result.reason or "Verified Midtrans QRIS settlement.",
                actor_id=actor_id,
            )
            self._audit.record_event(
                store_id=payment.store_id,
                actor_id=actor_id,
                action=(
                    "payment.manual_stock_reconciliation_required"
                    if stock_result.outcome == "manual_stock_reconciliation_required"
                    else "payment.settled"
                ),
                entity_type="payment",
                entity_id=payment.id,
                metadata={
                    "sale_id": str(sale.id),
                    "transaction_number": sale.transaction_number,
                    "attempt_id": str(attempt.id),
                    "gateway_order_id": attempt.gateway_order_id,
                    "gateway_transaction_id": attempt.gateway_transaction_id,
                    "amount": str(payment.amount),
                    "source": observation.source,
                    "stock_deduction_outcome": stock_result.outcome,
                    "movements_created": stock_result.movements_created,
                    "total_units_deducted": stock_result.total_units_deducted,
                },
            )
            if stock_result.outcome == "manual_stock_reconciliation_required":
                from app.modules.notifications.alert_engine import OperationalAlertEngine
                from app.modules.notifications.enums import NotificationSeverity

                OperationalAlertEngine(self._session).emit_transaction_status_alert(
                    store_id=payment.store_id,
                    sale_id=sale.id,
                    transaction_number=sale.transaction_number or str(sale.id),
                    status_label="reconciliation_required",
                    message=(
                        f"Pembayaran transaksi {sale.transaction_number} berhasil tetapi "
                        "pengurangan stok FEFO memerlukan rekonsiliasi manual."
                    ),
                    severity=NotificationSeverity.CRITICAL,
                    cashier_id=sale.cashier_id,
                )
            self._session.flush()
            return TransitionOutcome(
                applied=True,
                result_code=(
                    "manual_reconciliation_flagged"
                    if stock_result.outcome == "manual_stock_reconciliation_required"
                    else "applied"
                ),
                previous_attempt_status=current_attempt_status,
                new_attempt_status=PaymentAttemptStatus.PAID,
                payment_status=PaymentStatus.PAID,
                stock_deduction_outcome=stock_result.outcome,
                note=stock_result.reason,
            )

        # 6. Non-PAID transitions (PENDING, RECONCILIATION_REQUIRED, EXPIRED, FAILED, CANCELLED)
        attempt.status = target_status.value
        is_current_active = (
            payment.active_attempt_id is None or payment.active_attempt_id == attempt.id
        )

        released_count = 0
        if target_status in {
            PaymentAttemptStatus.EXPIRED,
            PaymentAttemptStatus.FAILED,
            PaymentAttemptStatus.CANCELLED,
        }:
            released_count = self._reservations.release_attempt_reservations(
                attempt.id,
                reason=f"payment_{target_status.value}:{observation.source}",
            )

        if is_current_active and current_payment_status != PaymentStatus.PAID:
            if target_status == PaymentAttemptStatus.PENDING:
                payment.status = PaymentStatus.PENDING.value
                payment.active_attempt_id = attempt.id
                payment.gateway_order_id = attempt.gateway_order_id
                payment.gateway_transaction_id = attempt.gateway_transaction_id
                if (
                    payment.reconciliation_status
                    == ReconciliationStatus.RECONCILIATION_REQUIRED.value
                ):
                    payment.reconciliation_status = ReconciliationStatus.RECONCILED.value
            elif target_status == PaymentAttemptStatus.RECONCILIATION_REQUIRED:
                payment.status = PaymentStatus.RECONCILIATION_REQUIRED.value
                payment.reconciliation_status = ReconciliationStatus.RECONCILIATION_REQUIRED.value
                payment.active_attempt_id = attempt.id
            elif target_status == PaymentAttemptStatus.EXPIRED:
                payment.status = PaymentStatus.EXPIRED.value
                payment.active_attempt_id = None
                if (
                    payment.reconciliation_status
                    == ReconciliationStatus.RECONCILIATION_REQUIRED.value
                ):
                    payment.reconciliation_status = ReconciliationStatus.RECONCILED.value
                if SaleStatus(sale.status) == SaleStatus.AWAITING_PAYMENT:
                    sale.status = SaleStatus.EXPIRED.value
            elif target_status == PaymentAttemptStatus.FAILED:
                payment.status = PaymentStatus.FAILED.value
                payment.active_attempt_id = None
                if (
                    payment.reconciliation_status
                    == ReconciliationStatus.RECONCILIATION_REQUIRED.value
                ):
                    payment.reconciliation_status = ReconciliationStatus.RECONCILED.value
                if SaleStatus(sale.status) == SaleStatus.AWAITING_PAYMENT:
                    sale.status = SaleStatus.FAILED.value
            elif target_status == PaymentAttemptStatus.CANCELLED:
                payment.status = PaymentStatus.CANCELLED.value
                payment.active_attempt_id = None
                if (
                    payment.reconciliation_status
                    == ReconciliationStatus.RECONCILIATION_REQUIRED.value
                ):
                    payment.reconciliation_status = ReconciliationStatus.RECONCILED.value
                if SaleStatus(sale.status) in {
                    SaleStatus.AWAITING_PAYMENT,
                    SaleStatus.EXPIRED,
                    SaleStatus.FAILED,
                }:
                    sale.status = SaleStatus.CANCELLED.value
                    sale.cancelled_at = sale.cancelled_at or datetime.now(UTC)

        self._record_history(
            payment=payment,
            attempt=attempt,
            previous_status=current_attempt_status.value,
            new_status=target_status.value,
            gateway_transaction_status=observation.gateway_transaction_status,
            source=observation.source,
            reason=observation.gateway_status_message,
            actor_id=actor_id,
        )
        self._audit.record_event(
            store_id=payment.store_id,
            actor_id=actor_id,
            action=f"payment.{target_status.value}",
            entity_type="payment",
            entity_id=payment.id,
            metadata={
                "sale_id": str(sale.id),
                "attempt_id": str(attempt.id),
                "gateway_order_id": attempt.gateway_order_id,
                "gateway_transaction_status": observation.gateway_transaction_status,
                "source": observation.source,
                "released_reservations": released_count,
            },
        )
        if target_status in {PaymentAttemptStatus.FAILED, PaymentAttemptStatus.EXPIRED}:
            from app.modules.notifications.alert_engine import OperationalAlertEngine
            from app.modules.notifications.enums import NotificationSeverity

            OperationalAlertEngine(self._session).emit_transaction_status_alert(
                store_id=payment.store_id,
                sale_id=sale.id,
                transaction_number=sale.transaction_number or str(sale.id),
                status_label=target_status.value,
                message=(
                    f"Pembayaran QRIS transaksi {sale.transaction_number or sale.id} "
                    f"berstatus '{target_status.value}' ({released_count} reservasi stok dilepas)."
                ),
                severity=NotificationSeverity.WARNING,
                cashier_id=sale.cashier_id,
            )
        self._session.flush()
        return TransitionOutcome(
            applied=True,
            result_code="applied",
            previous_attempt_status=current_attempt_status,
            new_attempt_status=target_status,
            payment_status=PaymentStatus(payment.status),
        )
