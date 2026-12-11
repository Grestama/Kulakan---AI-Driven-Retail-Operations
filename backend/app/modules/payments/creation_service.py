"""Subphase 9.3 Dynamic QRIS Payment Creation, Idempotency & Safe Retry Service."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission, UserRole
from app.db.models.payment import Payment, PaymentAttempt, PaymentStatusHistory
from app.integrations.midtrans.base import (
    GatewayQRISChargeRequest,
    GatewayQRISItemDetail,
    PaymentProvider,
)
from app.modules.audit.service import AuditService
from app.modules.payments.enums import (
    PaymentAttemptStatus,
    PaymentStatus,
    ReconciliationStatus,
)
from app.modules.payments.exceptions import (
    ActivePaymentAttemptExistsError,
    InvalidPaymentDataError,
    InvalidPaymentStateError,
    PaymentIdempotencyConflictError,
    PaymentProviderError,
    PaymentProviderRateLimitError,
    PaymentProviderRejectedError,
    PaymentProviderTimeoutError,
    PaymentVerificationMismatchError,
)
from app.modules.payments.repository import PaymentRepository
from app.modules.payments.reservation_service import StockReservationService
from app.modules.payments.schemas import (
    CashPaymentResponse,
    CreateCashPaymentRequest,
    CreateQRISPaymentRequest,
    PaymentResponse,
)
from app.modules.payments.serializers import to_payment_response
from app.modules.pos.enums import SaleStatus, StockDeductionStatus, is_valid_sale_transition
from app.modules.pos.exceptions import SaleNotFoundError
from app.modules.pos.pricing_service import quantize_money
from app.shared.exceptions.base import ForbiddenError

_RETRYABLE_SALE_STATUSES: frozenset[SaleStatus] = frozenset(
    {
        SaleStatus.AWAITING_PAYMENT,
        SaleStatus.EXPIRED,
        SaleStatus.FAILED,
    }
)


def build_gateway_order_id(transaction_number: str, attempt_number: int) -> str:
    """Derive a globally unique UUID-based Midtrans order_id per attempt (<= 50 chars).

    Never relies solely on local tenant transaction numbers, preventing cross-tenant
    order_id collisions in multi-tenant BYO-Merchant SaaS deployments.
    """
    _ = transaction_number
    return f"KLK-{uuid.uuid4().hex[:20].upper()}-P{attempt_number:02d}"


class PaymentCreationService:
    """Orchestrates validated Dynamic QRIS creation, FEFO stock reservation, and safe retry."""

    def __init__(
        self,
        session: Session,
        *,
        provider: PaymentProvider | None = None,
        payment_config_id: uuid.UUID | None = None,
        gateway_environment: str | None = None,
        qris_expiry_minutes: int | None = None,
    ) -> None:
        self._session = session
        self._provider = provider
        self._payment_config_id = payment_config_id
        self._gateway_environment = gateway_environment
        self._qris_expiry_minutes = qris_expiry_minutes
        self._repo = PaymentRepository(session)
        self._reservations = StockReservationService(session)
        self._audit = AuditService(session)

    @staticmethod
    def _require_payment_write(actor: AuthContext) -> None:
        if not (
            actor.has_permission(Permission.POS_ACCESS)
            and actor.has_permission(Permission.SALES_CREATE)
        ):
            raise ForbiddenError("Insufficient permissions to create payments.")

    @staticmethod
    def _assert_cashier_sale_ownership(actor: AuthContext, sale_cashier_id: uuid.UUID) -> None:
        if (
            actor.role == UserRole.CASHIER
            and not actor.has_permission(Permission.REPORTS_READ)
            and sale_cashier_id != actor.user_id
        ):
            raise ForbiddenError(
                "Kasir hanya dapat memproses pembayaran untuk transaksinya sendiri."
            )

    def create_qris_payment(
        self,
        actor: AuthContext,
        payload: CreateQRISPaymentRequest,
        *,
        as_of_date: date | None = None,
    ) -> PaymentResponse:
        """Create or safely retry a Dynamic QRIS payment for a confirmed Sale order.

        Two-phase durable flow:
        1. Validate Sale, idempotency, active-attempt lock, reserve FEFO stock, and commit an
           ``initiating`` attempt BEFORE calling Midtrans (zero DB locks held over HTTP).
        2. Call Midtrans Core API ``POST /v2/charge``.
        3. Persist verified QRIS details (``pending``), OR mark ``reconciliation_required`` on
           timeout/unknown error (preserving stock reservations!), OR mark ``failed`` and
           release reservations on definitive gateway rejection.
        """
        self._require_payment_write(actor)
        if self._provider is None:
            raise RuntimeError("PaymentProvider is required for Dynamic QRIS creation.")
        store_id = assert_store_parameter_matches_scope(actor, None)

        idem_key = (payload.idempotency_key or "").strip()
        if not idem_key:
            raise InvalidPaymentDataError(
                "Payment creation requires an idempotency_key "
                "(JSON field or Idempotency-Key header)."
            )

        # 1. Idempotent replay detection BEFORE mutating anything
        existing_by_key = self._repo.get_attempt_by_idempotency_key(store_id, idem_key)
        if existing_by_key is not None:
            if existing_by_key.sale_id != payload.sale_id:
                raise PaymentIdempotencyConflictError(
                    "Payment idempotency_key was already used for a different Sale order."
                )
            payment = self._repo.get_payment_by_id(
                existing_by_key.payment_id,
                include_attempts=True,
            )
            sale = self._repo.get_sale_with_items(existing_by_key.sale_id)
            assert payment is not None and sale is not None
            return to_payment_response(payment, sale, idempotent_replay=True)

        # 2. Validate Sale order strictly on backend (NEVER accept client amount!)
        sale = self._repo.get_sale_with_items(payload.sale_id, for_update=True)
        if sale is None:
            raise SaleNotFoundError("POS Sale order was not found.")
        assert_same_store(actor, sale.store_id)
        self._assert_cashier_sale_ownership(actor, sale.cashier_id)

        sale_status = SaleStatus(sale.status)
        if sale_status not in _RETRYABLE_SALE_STATUSES:
            raise InvalidPaymentStateError(
                f"Cannot create QRIS payment for order in status '{sale.status}'."
            )
        if not sale.transaction_number:
            raise InvalidPaymentStateError(
                "Order must be confirmed with a transaction_number before creating payment."
            )
        if not sale.items:
            raise InvalidPaymentDataError("Cannot create QRIS payment for an order without items.")
        if sale.currency.strip().upper() != "IDR":
            raise InvalidPaymentDataError(
                f"Midtrans Dynamic QRIS only supports IDR currency (order has '{sale.currency}')."
            )

        sale_grand_total = quantize_money(Decimal(sale.grand_total))
        items_sum = quantize_money(
            sum((Decimal(it.subtotal) for it in sale.items), Decimal("0.00"))
        )
        if sale_grand_total <= Decimal("0.00") or sale_grand_total != items_sum:
            raise InvalidPaymentDataError(
                "Order total does not match persisted line item subtotals; payment blocked."
            )
        if sale_grand_total != sale_grand_total.to_integral_value():
            raise InvalidPaymentDataError(
                "Order grand_total must be a whole Rupiah amount for Midtrans Dynamic QRIS."
            )

        # 3. Validate existing Payment & block concurrent active attempts
        payment = self._repo.get_payment_by_sale_id(sale.id, for_update=True)
        if payment is not None:
            if PaymentStatus(payment.status) == PaymentStatus.PAID:
                raise InvalidPaymentStateError("Order has already been paid.")
            active_attempt = self._repo.get_active_attempt_for_payment(
                payment.id,
                for_update=True,
            )
            if active_attempt is not None:
                raise ActivePaymentAttemptExistsError(
                    "An active QRIS payment attempt already exists for this order. "
                    "Use the existing QRIS, reconcile its status, or wait for expiry/cancel.",
                    details={
                        "payment_id": str(payment.id),
                        "active_attempt_id": str(active_attempt.id),
                        "active_attempt_status": active_attempt.status,
                        "gateway_order_id": active_attempt.gateway_order_id,
                    },
                )

        # 4. Phase A: Persist Payment + initiating PaymentAttempt + FEFO StockReservations
        try:
            if payment is None:
                payment = Payment(
                    store_id=sale.store_id,
                    sale_id=sale.id,
                    provider=self._provider.provider_name,
                    payment_method="qris",
                    amount=sale_grand_total,
                    currency="IDR",
                    status=PaymentStatus.PENDING.value,
                    reconciliation_status=ReconciliationStatus.NONE.value,
                    created_by=actor.user_id,
                )
                self._session.add(payment)
                self._session.flush()
            else:
                payment.provider = self._provider.provider_name
                payment.amount = sale_grand_total
                payment.status = PaymentStatus.PENDING.value
                payment.reconciliation_status = ReconciliationStatus.NONE.value

            # Transition EXPIRED/FAILED Sale back to AWAITING_PAYMENT on explicit retry
            if sale_status != SaleStatus.AWAITING_PAYMENT:
                if not is_valid_sale_transition(sale_status, SaleStatus.AWAITING_PAYMENT):
                    raise InvalidPaymentStateError(
                        f"Cannot retry payment for order in status '{sale.status}'."
                    )
                sale.status = SaleStatus.AWAITING_PAYMENT.value

            attempt_number = self._repo.next_attempt_number(payment.id)
            gateway_order_id = build_gateway_order_id(sale.transaction_number, attempt_number)

            attempt = PaymentAttempt(
                store_id=sale.store_id,
                payment_id=payment.id,
                sale_id=sale.id,
                attempt_number=attempt_number,
                provider=self._provider.provider_name,
                payment_method="qris",
                acquirer=payload.acquirer,
                amount=sale_grand_total,
                currency="IDR",
                gateway_order_id=gateway_order_id,
                idempotency_key=idem_key,
                status=PaymentAttemptStatus.INITIATING.value,
                created_by=actor.user_id,
                payment_config_id=self._payment_config_id,
                gateway_environment=self._gateway_environment,
            )
            self._session.add(attempt)
            self._session.flush()

            payment.active_attempt_id = attempt.id
            payment.gateway_order_id = gateway_order_id

            # Reserve FEFO stock WITHOUT decrementing InventoryBatch.remaining_quantity
            self._reservations.reserve_for_attempt(
                sale=sale,
                attempt=attempt,
                as_of_date=as_of_date,
            )

            self._session.add(
                PaymentStatusHistory(
                    store_id=sale.store_id,
                    payment_id=payment.id,
                    payment_attempt_id=attempt.id,
                    previous_status=None,
                    new_status=PaymentAttemptStatus.INITIATING.value,
                    source="payment_create",
                    reason=f"Initiating Midtrans QRIS attempt #{attempt_number}.",
                    actor_id=actor.user_id,
                )
            )
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            # Re-check whether a concurrent caller won the exact same idempotency_key
            concurrent = self._repo.get_attempt_by_idempotency_key(store_id, idem_key)
            if concurrent is not None and concurrent.sale_id == payload.sale_id:
                existing_pay = self._repo.get_payment_by_id(
                    concurrent.payment_id,
                    include_attempts=True,
                )
                existing_sale = self._repo.get_sale_with_items(concurrent.sale_id)
                assert existing_pay is not None and existing_sale is not None
                return to_payment_response(existing_pay, existing_sale, idempotent_replay=True)
            raise ActivePaymentAttemptExistsError(
                "A concurrent payment attempt is already active for this order."
            ) from exc
        except Exception:
            self._session.rollback()
            raise

        payment_id = payment.id
        attempt_id = attempt.id
        charge_request = GatewayQRISChargeRequest(
            gateway_order_id=gateway_order_id,
            amount=sale_grand_total,
            currency="IDR",
            acquirer=payload.acquirer,
            idempotency_key=f"{store_id.hex[:12]}-{idem_key}",
            expiry_minutes=self._qris_expiry_minutes,
            items=tuple(
                GatewayQRISItemDetail(
                    item_id=str(it.product_id),
                    name=it.product_name_snapshot,
                    unit_price=quantize_money(Decimal(it.unit_price_snapshot)),
                    quantity=it.quantity,
                )
                for it in sorted(sale.items, key=lambda x: x.line_number)
            ),
        )

        # 5. Phase B: Call Midtrans Core API POST /v2/charge (outside DB transaction)
        try:
            charge_result = self._provider.create_qris_charge(charge_request)
        except PaymentProviderTimeoutError as exc:
            # Outcome UNKNOWN -> mark reconciliation_required and KEEP stock reservation safely!
            self._mark_attempt_reconciliation_required(
                payment_id=payment_id,
                attempt_id=attempt_id,
                actor_id=actor.user_id,
                error_code=exc.error_code,
                reason=exc.message,
            )
            raise PaymentProviderTimeoutError(
                exc.message,
                details={
                    "payment_id": str(payment_id),
                    "attempt_id": str(attempt_id),
                    "gateway_order_id": gateway_order_id,
                    "reconciliation_required": True,
                },
            ) from exc
        except (PaymentProviderRejectedError, InvalidPaymentDataError) as exc:
            # Definitive rejection -> mark attempt/payment/sale FAILED and release reservations!
            gw_code = (
                str(exc.details.get("gateway_status_code"))
                if isinstance(exc.details, dict) and exc.details.get("gateway_status_code")
                else None
            )
            self._mark_attempt_failed_and_release(
                payment_id=payment_id,
                attempt_id=attempt_id,
                sale_id=sale.id,
                actor_id=actor.user_id,
                error_code=exc.error_code,
                gateway_status_code=gw_code,
                reason=exc.message,
            )
            raise
        except (PaymentProviderRateLimitError, PaymentProviderError) as exc:
            http_status = exc.details.get("http_status") if isinstance(exc.details, dict) else None
            gw_code = (
                str(exc.details.get("gateway_status_code"))
                if isinstance(exc.details, dict) and exc.details.get("gateway_status_code")
                else None
            )
            if (
                http_status in {401, 403}
                or gw_code in {"401", "403"}
                or isinstance(exc, PaymentProviderRateLimitError)
            ):
                # Auth failure or 429 rejected before creating transaction -> safe to release
                self._mark_attempt_failed_and_release(
                    payment_id=payment_id,
                    attempt_id=attempt_id,
                    sale_id=sale.id,
                    actor_id=actor.user_id,
                    error_code=exc.error_code,
                    gateway_status_code=gw_code or (str(http_status) if http_status else None),
                    reason=exc.message,
                )
            else:
                # Transport drop or 5xx -> outcome uncertain, hold reservation for reconciliation
                self._mark_attempt_reconciliation_required(
                    payment_id=payment_id,
                    attempt_id=attempt_id,
                    actor_id=actor.user_id,
                    error_code=exc.error_code,
                    reason=exc.message,
                )
            raise

        # 6. Phase C: Verify gateway response matches local order & persist QRIS details
        if (
            quantize_money(charge_result.gross_amount) != sale_grand_total
            or charge_result.currency.upper() != "IDR"
            or charge_result.gateway_order_id != gateway_order_id
        ):
            self._mark_attempt_reconciliation_required(
                payment_id=payment_id,
                attempt_id=attempt_id,
                actor_id=actor.user_id,
                error_code="PAYMENT_VERIFICATION_MISMATCH",
                reason="Midtrans charge response amount/currency/order_id mismatched local order.",
            )
            raise PaymentVerificationMismatchError(
                "Midtrans charge response metadata did not match the confirmed Sale order."
            )

        try:
            loaded_payment = self._repo.get_payment_by_id(payment_id, for_update=True)
            loaded_attempt = self._repo.get_attempt_by_id(attempt_id, for_update=True)
            loaded_sale = self._repo.get_sale_with_items(sale.id)
            assert (
                loaded_payment is not None
                and loaded_attempt is not None
                and loaded_sale is not None
            )

            loaded_attempt.gateway_transaction_id = charge_result.gateway_transaction_id
            loaded_attempt.gateway_transaction_status = charge_result.transaction_status
            loaded_attempt.fraud_status = charge_result.fraud_status
            loaded_attempt.acquirer = charge_result.acquirer or loaded_attempt.acquirer
            loaded_attempt.qr_string = charge_result.qr_string
            loaded_attempt.qr_code_url = charge_result.qr_code_url
            loaded_attempt.qris_expires_at = charge_result.expiry_time
            loaded_attempt.gateway_status_code = charge_result.status_code
            loaded_attempt.gateway_status_message = charge_result.status_message
            loaded_attempt.status = PaymentAttemptStatus.PENDING.value

            loaded_payment.status = PaymentStatus.PENDING.value
            loaded_payment.gateway_transaction_id = charge_result.gateway_transaction_id
            loaded_payment.active_attempt_id = loaded_attempt.id

            # Sync reservation expiry strictly to Midtrans expiry_time (None if omitted)
            self._reservations.sync_reservation_expiry(
                loaded_attempt.id,
                charge_result.expiry_time,
            )

            self._session.add(
                PaymentStatusHistory(
                    store_id=loaded_payment.store_id,
                    payment_id=loaded_payment.id,
                    payment_attempt_id=loaded_attempt.id,
                    previous_status=PaymentAttemptStatus.INITIATING.value,
                    new_status=PaymentAttemptStatus.PENDING.value,
                    gateway_transaction_status=charge_result.transaction_status,
                    source="charge_api",
                    reason="Midtrans Dynamic QRIS generated successfully.",
                    actor_id=actor.user_id,
                )
            )
            self._audit.record_event(
                store_id=loaded_payment.store_id,
                actor_id=actor.user_id,
                action="payment.qris_created",
                entity_type="payment",
                entity_id=loaded_payment.id,
                metadata={
                    "sale_id": str(loaded_sale.id),
                    "transaction_number": loaded_sale.transaction_number,
                    "attempt_id": str(loaded_attempt.id),
                    "attempt_number": loaded_attempt.attempt_number,
                    "gateway_order_id": loaded_attempt.gateway_order_id,
                    "gateway_transaction_id": loaded_attempt.gateway_transaction_id,
                    "amount": str(loaded_payment.amount),
                    "qris_expires_at": (
                        loaded_attempt.qris_expires_at.isoformat()
                        if loaded_attempt.qris_expires_at
                        else None
                    ),
                },
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        refreshed_payment = self._repo.get_payment_by_id(payment_id, include_attempts=True)
        refreshed_sale = self._repo.get_sale_with_items(sale.id)
        assert refreshed_payment is not None and refreshed_sale is not None
        return to_payment_response(refreshed_payment, refreshed_sale)

    def _mark_attempt_reconciliation_required(
        self,
        *,
        payment_id: uuid.UUID,
        attempt_id: uuid.UUID,
        actor_id: uuid.UUID,
        error_code: str,
        reason: str,
    ) -> None:
        """Persist reconciliation_required without releasing FEFO stock reservations."""
        try:
            payment = self._repo.get_payment_by_id(payment_id, for_update=True)
            attempt = self._repo.get_attempt_by_id(attempt_id, for_update=True)
            if payment is None or attempt is None:
                return
            prev_status = attempt.status
            attempt.status = PaymentAttemptStatus.RECONCILIATION_REQUIRED.value
            attempt.error_code = error_code[:64]
            attempt.gateway_status_message = reason[:500]
            payment.status = PaymentStatus.RECONCILIATION_REQUIRED.value
            payment.reconciliation_status = ReconciliationStatus.RECONCILIATION_REQUIRED.value
            self._session.add(
                PaymentStatusHistory(
                    store_id=payment.store_id,
                    payment_id=payment.id,
                    payment_attempt_id=attempt.id,
                    previous_status=prev_status,
                    new_status=PaymentAttemptStatus.RECONCILIATION_REQUIRED.value,
                    source="charge_api",
                    reason=reason[:500],
                    actor_id=actor_id,
                )
            )
            self._audit.record_event(
                store_id=payment.store_id,
                actor_id=actor_id,
                action="payment.reconciliation_required",
                entity_type="payment",
                entity_id=payment.id,
                metadata={
                    "attempt_id": str(attempt.id),
                    "gateway_order_id": attempt.gateway_order_id,
                    "error_code": error_code,
                },
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

    def _mark_attempt_failed_and_release(
        self,
        *,
        payment_id: uuid.UUID,
        attempt_id: uuid.UUID,
        sale_id: uuid.UUID,
        actor_id: uuid.UUID,
        error_code: str,
        gateway_status_code: str | None,
        reason: str,
    ) -> None:
        """Persist definitive charge failure and release temporary FEFO stock reservations."""
        try:
            payment = self._repo.get_payment_by_id(payment_id, for_update=True)
            attempt = self._repo.get_attempt_by_id(attempt_id, for_update=True)
            sale = self._repo.get_sale_with_items(sale_id, for_update=True)
            if payment is None or attempt is None:
                return
            prev_status = attempt.status
            attempt.status = PaymentAttemptStatus.FAILED.value
            attempt.error_code = error_code[:64]
            attempt.gateway_status_code = gateway_status_code
            attempt.gateway_status_message = reason[:500]

            payment.status = PaymentStatus.FAILED.value
            payment.active_attempt_id = None
            if sale is not None and SaleStatus(sale.status) == SaleStatus.AWAITING_PAYMENT:
                sale.status = SaleStatus.FAILED.value

            released_count = self._reservations.release_attempt_reservations(
                attempt.id,
                reason=f"charge_failed:{error_code}",
            )
            self._session.add(
                PaymentStatusHistory(
                    store_id=payment.store_id,
                    payment_id=payment.id,
                    payment_attempt_id=attempt.id,
                    previous_status=prev_status,
                    new_status=PaymentAttemptStatus.FAILED.value,
                    source="charge_api",
                    reason=reason[:500],
                    actor_id=actor_id,
                )
            )
            self._audit.record_event(
                store_id=payment.store_id,
                actor_id=actor_id,
                action="payment.charge_failed",
                entity_type="payment",
                entity_id=payment.id,
                metadata={
                    "attempt_id": str(attempt.id),
                    "gateway_order_id": attempt.gateway_order_id,
                    "error_code": error_code,
                    "gateway_status_code": gateway_status_code,
                    "released_reservations": released_count,
                },
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

    def record_cash_payment(
        self,
        actor: AuthContext,
        payload: CreateCashPaymentRequest,
        *,
        as_of_date: date | None = None,
    ) -> CashPaymentResponse:
        """Atomically settle a confirmed Sale order with verified physical cash received."""
        self._require_payment_write(actor)
        store_id = assert_store_parameter_matches_scope(actor, None)

        idem_key = (payload.idempotency_key or "").strip()
        if not idem_key:
            raise InvalidPaymentDataError(
                "Cash payment requires an idempotency_key "
                "(JSON field or Idempotency-Key header)."
            )

        existing_by_key = self._repo.get_attempt_by_idempotency_key(store_id, idem_key)
        if existing_by_key is not None:
            if existing_by_key.sale_id != payload.sale_id:
                raise PaymentIdempotencyConflictError(
                    "Payment idempotency_key was already used for a different Sale order."
                )
            payment = self._repo.get_payment_by_id(
                existing_by_key.payment_id,
                include_attempts=True,
            )
            sale = self._repo.get_sale_with_items(existing_by_key.sale_id)
            assert payment is not None and sale is not None
            cash_received = quantize_money(payload.cash_received)
            grand_total = quantize_money(Decimal(sale.grand_total))
            change_amount = quantize_money(max(Decimal("0.00"), cash_received - grand_total))
            return CashPaymentResponse(
                payment=to_payment_response(payment, sale, idempotent_replay=True),
                cash_received=cash_received,
                change_amount=change_amount,
            )

        sale = self._repo.get_sale_with_items(payload.sale_id, for_update=True)
        if sale is None:
            raise SaleNotFoundError("POS Sale order was not found.")
        assert_same_store(actor, sale.store_id)
        self._assert_cashier_sale_ownership(actor, sale.cashier_id)

        sale_status = SaleStatus(sale.status)
        if sale_status not in _RETRYABLE_SALE_STATUSES:
            raise InvalidPaymentStateError(
                f"Cannot record cash payment for order in status '{sale.status}'."
            )
        if not sale.transaction_number:
            raise InvalidPaymentStateError(
                "Order must be confirmed with a transaction_number before payment."
            )
        if not sale.items:
            raise InvalidPaymentDataError("Cannot record cash payment for an order without items.")
        if sale.stock_deduction_status == StockDeductionStatus.DEDUCTED.value:
            raise InvalidPaymentStateError("Order stock has already been deducted.")

        sale_grand_total = quantize_money(Decimal(sale.grand_total))
        items_sum = quantize_money(
            sum((Decimal(it.subtotal) for it in sale.items), Decimal("0.00"))
        )
        if sale_grand_total <= Decimal("0.00") or sale_grand_total != items_sum:
            raise InvalidPaymentDataError(
                "Order total does not match persisted line item subtotals; payment blocked."
            )

        cash_received = quantize_money(payload.cash_received)
        if cash_received < sale_grand_total:
            raise InvalidPaymentDataError(
                f"Uang tunai diterima ({cash_received}) kurang dari "
                f"total tagihan ({sale_grand_total})."
            )
        change_amount = quantize_money(cash_received - sale_grand_total)

        payment = self._repo.get_payment_by_sale_id(sale.id, for_update=True)
        if payment is not None:
            if PaymentStatus(payment.status) == PaymentStatus.PAID:
                raise InvalidPaymentStateError("Order has already been paid.")
            active_attempt = self._repo.get_active_attempt_for_payment(
                payment.id,
                for_update=True,
            )
            if active_attempt is not None:
                raise ActivePaymentAttemptExistsError(
                    "Order memiliki pembayaran QRIS yang masih aktif. "
                    "Batalkan QRIS terlebih dahulu sebelum memproses pembayaran tunai."
                )

        now = datetime.now(UTC)
        try:
            if sale.shift_id is None:
                from app.modules.shifts.repository import ShiftRepository

                open_shift = ShiftRepository(self._session).get_open_shift_for_cashier(
                    store_id, actor.user_id
                )
                if open_shift is not None:
                    sale.shift_id = open_shift.id

            if payment is None:
                payment = Payment(
                    store_id=sale.store_id,
                    sale_id=sale.id,
                    provider="cash",
                    payment_method="cash",
                    amount=sale_grand_total,
                    currency=sale.currency,
                    status=PaymentStatus.PAID.value,
                    reconciliation_status=ReconciliationStatus.NONE.value,
                    paid_at=now,
                    created_by=actor.user_id,
                )
                self._session.add(payment)
                self._session.flush()
            else:
                payment.provider = "cash"
                payment.payment_method = "cash"
                payment.amount = sale_grand_total
                payment.status = PaymentStatus.PAID.value
                payment.reconciliation_status = ReconciliationStatus.NONE.value
                payment.paid_at = now

            attempt_number = self._repo.next_attempt_number(payment.id)
            cash_order_id = f"{sale.transaction_number}-C{attempt_number:02d}"
            cash_tx_id = f"CASH-{cash_order_id}"

            attempt = PaymentAttempt(
                store_id=sale.store_id,
                payment_id=payment.id,
                sale_id=sale.id,
                attempt_number=attempt_number,
                provider="cash",
                payment_method="cash",
                amount=sale_grand_total,
                currency=sale.currency,
                gateway_order_id=cash_order_id,
                gateway_transaction_id=cash_tx_id,
                gateway_transaction_status="settlement",
                idempotency_key=idem_key,
                status=PaymentAttemptStatus.PAID.value,
                paid_at=now,
                created_by=actor.user_id,
            )
            self._session.add(attempt)
            self._session.flush()

            payment.active_attempt_id = attempt.id
            payment.gateway_order_id = cash_order_id
            payment.gateway_transaction_id = cash_tx_id

            # Reserve & immediately commit FEFO stock atomically (single deduction guarantee)
            self._reservations.reserve_for_attempt(
                sale=sale,
                attempt=attempt,
                as_of_date=as_of_date,
            )
            stock_result = self._reservations.commit_attempt_reservations_for_paid_sale(
                sale=sale,
                attempt=attempt,
                actor_id=actor.user_id,
                as_of_date=as_of_date,
            )

            sale.status = SaleStatus.PAID.value
            sale.paid_at = now
            sale.payment_method = "cash"
            sale.payment_reference = cash_tx_id

            from app.modules.kitchen.consumption_service import RecipeConsumptionService

            consumption, _ = RecipeConsumptionService(self._session).consume_for_final_sale_in_tx(
                sale=sale,
                actor_id=actor.user_id,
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
            else:
                sale.stock_deduction_status = StockDeductionStatus.DEDUCTED.value
                sale.stock_deducted_at = sale.stock_deducted_at or now

            self._session.add(
                PaymentStatusHistory(
                    store_id=sale.store_id,
                    payment_id=payment.id,
                    payment_attempt_id=attempt.id,
                    previous_status=None,
                    new_status=PaymentAttemptStatus.PAID.value,
                    gateway_transaction_status="settlement",
                    source="cash_pos",
                    reason=(
                        f"Pembayaran tunai diterima Rp{cash_received:,.2f}, "
                        f"kembalian Rp{change_amount:,.2f}."
                    ),
                    actor_id=actor.user_id,
                )
            )
            self._audit.record_event(
                store_id=sale.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="payment.cash_settled",
                entity_type="payment",
                entity_id=payment.id,
                metadata={
                    "sale_id": str(sale.id),
                    "transaction_number": sale.transaction_number,
                    "shift_id": str(sale.shift_id) if sale.shift_id else None,
                    "amount": str(sale_grand_total),
                    "cash_received": str(cash_received),
                    "change_amount": str(change_amount),
                    "stock_deduction_outcome": stock_result.outcome,
                    "notes": payload.notes,
                },
            )
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            concurrent = self._repo.get_attempt_by_idempotency_key(store_id, idem_key)
            if concurrent is not None and concurrent.sale_id == payload.sale_id:
                existing_pay = self._repo.get_payment_by_id(
                    concurrent.payment_id,
                    include_attempts=True,
                )
                existing_sale = self._repo.get_sale_with_items(concurrent.sale_id)
                assert existing_pay is not None and existing_sale is not None
                return CashPaymentResponse(
                    payment=to_payment_response(
                        existing_pay,
                        existing_sale,
                        idempotent_replay=True,
                    ),
                    cash_received=cash_received,
                    change_amount=change_amount,
                )
            raise ActivePaymentAttemptExistsError(
                "A concurrent payment attempt already exists for this order."
            ) from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        refreshed_payment = self._repo.get_payment_by_id(payment.id, include_attempts=True)
        refreshed_sale = self._repo.get_sale_with_items(sale.id)
        assert refreshed_payment is not None and refreshed_sale is not None
        return CashPaymentResponse(
            payment=to_payment_response(refreshed_payment, refreshed_sale),
            cash_received=cash_received,
            change_amount=change_amount,
        )
