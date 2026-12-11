"""POS Checkout, Order Creation, Cancellation, and Sales Query Service (Subphase 8.5)."""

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
from app.modules.audit.service import AuditService
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, to_business_date
from app.modules.pos.enums import (
    CANCELLABLE_SALE_STATUSES,
    EDITABLE_CART_STATUSES,
    SaleStatus,
    StockDeductionStatus,
    is_valid_sale_transition,
)
from app.modules.pos.exceptions import (
    EmptyCartError,
    InactiveProductSaleError,
    InvalidCatalogPriceError,
    InvalidPOSDataError,
    InvalidSaleStateError,
    POSIdempotencyConflictError,
    PriceChangedConflictError,
    SaleNotFoundError,
)
from app.modules.pos.payment_contract import StockReservationPort
from app.modules.pos.pricing_service import PricingService, quantize_money
from app.modules.pos.repository import POSRepository
from app.modules.pos.schemas import (
    CancelSaleRequest,
    CartPricingSummary,
    CartValidationIssue,
    CartValidationResponse,
    ConfirmCheckoutRequest,
    SaleListResponse,
    SaleResponse,
)
from app.modules.pos.serializers import to_sale_response
from app.modules.pos.stock_validation_service import StockValidationService
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ConflictError, ForbiddenError


def generate_transaction_number(moment: datetime, store_timezone: str) -> str:
    """Generate a globally unique, Midtrans-compatible transaction ID (25 chars <= 50 limit)."""
    biz_date = to_business_date(moment, store_timezone)
    return f"KUL-ORD-{biz_date:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


class CheckoutService:
    """Orchestrates pre-checkout validation, explicit cashier confirmation, order creation & cancel.

    Strictly enforces:
    - Orders are NEVER created before explicit cashier confirmation.
    - Stock is NEVER deducted on cart preparation or order creation (awaiting_payment).
    - Orders are NEVER automatically marked Paid (Phase 9 payment verification only).
    - Repeated checkout requests with the same idempotency_key never create duplicate orders.
    """

    def __init__(
        self,
        session: Session,
        *,
        reservation_port: StockReservationPort | None = None,
    ) -> None:
        self._session = session
        self._repo = POSRepository(session)
        self._pricing = PricingService(session)
        self._stock_validator = StockValidationService(
            session,
            reservation_port=reservation_port,
        )
        self._audit = AuditService(session)

    @staticmethod
    def _require_pos_write(actor: AuthContext) -> None:
        if not (
            actor.has_permission(Permission.POS_ACCESS)
            and actor.has_permission(Permission.SALES_CREATE)
        ):
            raise ForbiddenError("Insufficient permissions to execute POS checkout operations.")

    @staticmethod
    def _is_cashier_own_scope(actor: AuthContext) -> bool:
        return actor.role == UserRole.CASHIER and not actor.has_permission(Permission.REPORTS_READ)

    @staticmethod
    def _require_sales_read(actor: AuthContext) -> bool:
        """Authorize sales reads; returns True when actor may also view draft POS carts."""
        can_read_pos = actor.has_permission(Permission.SALES_READ)
        can_read_reports = actor.has_permission(Permission.REPORTS_READ)
        if not (can_read_pos or can_read_reports):
            raise ForbiddenError("Insufficient permissions to view POS sales records.")
        return can_read_pos and actor.has_permission(Permission.POS_ACCESS)

    def _resolve_store_timezone(self, store_id: uuid.UUID) -> str:
        store = self._repo.get_store_by_id(store_id)
        return store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE

    def _commit_with_audit(self, *, conflict_error: Exception | None = None) -> None:
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            if conflict_error is not None:
                raise conflict_error from exc
            raise
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

    def prepare_checkout(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
    ) -> CartValidationResponse:
        """Re-validate products, refresh official catalog prices, and run read-only FEFO checks.

        Transitions a valid draft cart to ``awaiting_confirmation`` (still ``transaction_number =
        None``) so the cashier reviews any price changes and final totals before confirming.
        """
        self._require_pos_write(actor)
        sale = self._repo.get_sale_by_id(sale_id, include_items=True, for_update=True)
        if sale is None:
            raise SaleNotFoundError("POS cart was not found.")
        assert_same_store(actor, sale.store_id)
        if self._is_cashier_own_scope(actor) and sale.cashier_id != actor.user_id:
            raise ForbiddenError("Kasir hanya dapat mengonfirmasi keranjang miliknya sendiri.")

        if sale.shift_id is None:
            from app.modules.shifts.repository import ShiftRepository

            open_shift = ShiftRepository(self._session).get_open_shift_for_cashier(
                sale.store_id, actor.user_id
            )
            if open_shift is not None:
                sale.shift_id = open_shift.id

        current_status = SaleStatus(sale.status)
        if current_status not in EDITABLE_CART_STATUSES:
            raise InvalidSaleStateError(
                f"Transaction in status '{sale.status}' cannot be prepared for checkout."
            )
        if not sale.items:
            raise EmptyCartError("Cart is empty. Add at least one item before checkout.")

        issues: list[CartValidationIssue] = []

        # 1. Stock & active-product validation (read-only FEFO plan)
        stock_validation = self._stock_validator.validate_sale_stock(
            actor,
            sale,
            as_of_date=as_of_date,
        )
        for item_res in stock_validation.items:
            if not item_res.can_fulfill:
                issues.append(
                    CartValidationIssue(
                        code=item_res.issue_code or "INSUFFICIENT_STOCK",
                        message=item_res.message or "Stock validation failed.",
                        product_id=item_res.product_id,
                        sale_item_id=item_res.sale_item_id,
                    )
                )

        # 2. Catalog pricing validation & live price refresh
        pricing_summary: CartPricingSummary
        try:
            pricing_summary = self._pricing.evaluate_cart_pricing(
                sale,
                refresh_snapshots=True,
                require_positive_price=True,
            )
        except (InactiveProductSaleError, InvalidCatalogPriceError, ProductNotFoundError) as exc:
            issues.append(CartValidationIssue(code=exc.error_code, message=exc.message))
            pricing_summary = CartPricingSummary(
                currency=sale.currency,
                subtotal=quantize_money(Decimal(sale.subtotal)),
                grand_total=quantize_money(Decimal(sale.grand_total)),
                has_price_changes=False,
                price_changes=[],
            )

        is_ready = len(issues) == 0 and stock_validation.is_valid
        if is_ready and current_status == SaleStatus.DRAFT:
            if not is_valid_sale_transition(current_status, SaleStatus.AWAITING_CONFIRMATION):
                raise InvalidSaleStateError("Invalid transition to awaiting_confirmation.")
            sale.status = SaleStatus.AWAITING_CONFIRMATION.value

        self._session.flush()
        self._audit.record_event(
            store_id=sale.store_id,
            actor_id=actor.user_id,
            action="pos_cart.checkout_prepared",
            entity_type="sale",
            entity_id=sale.id,
            metadata={
                "status": sale.status,
                "is_ready_for_confirmation": is_ready,
                "has_price_changes": pricing_summary.has_price_changes,
                "grand_total": sale.grand_total,
                "issue_count": len(issues),
            },
        )
        self._commit_with_audit()
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return CartValidationResponse(
            sale_id=loaded.id,
            status=SaleStatus(loaded.status),
            is_ready_for_confirmation=is_ready,
            pricing=pricing_summary,
            stock_validation=stock_validation,
            issues=issues,
            sale=to_sale_response(loaded, pricing_summary=pricing_summary),
        )

    def confirm_checkout(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        payload: ConfirmCheckoutRequest,
        *,
        as_of_date: date | None = None,
    ) -> SaleResponse:
        """Atomically confirm a validated cart into an Awaiting Payment order with unique order ID.

        Guarantees:
        - Idempotent on repeated requests with the same ``idempotency_key``.
        - Re-validates active products, official catalog prices, price drift, and FEFO stock.
        - Never deducts inventory stock and never marks the order Paid.
        """
        self._require_pos_write(actor)
        store_id = assert_store_parameter_matches_scope(actor, None)

        idem_key = (payload.idempotency_key or "").strip()
        if not idem_key:
            raise InvalidPOSDataError(
                "Checkout confirmation requires an idempotency_key "
                "(JSON field or Idempotency-Key header)."
            )

        # 1. Idempotent replay detection BEFORE mutating anything (FR-038)
        existing_by_key = self._repo.get_sale_by_checkout_idempotency_key(store_id, idem_key)
        if existing_by_key is not None:
            if existing_by_key.id != sale_id:
                raise POSIdempotencyConflictError(
                    "Checkout idempotency_key was already used for a different transaction."
                )
            return to_sale_response(existing_by_key, idempotent_replay=True)

        sale = self._repo.get_sale_by_id(sale_id, include_items=True, for_update=True)
        if sale is None:
            raise SaleNotFoundError("POS cart was not found.")
        assert_same_store(actor, sale.store_id)
        if self._is_cashier_own_scope(actor) and sale.cashier_id != actor.user_id:
            raise ForbiddenError("Kasir hanya dapat mengonfirmasi keranjang miliknya sendiri.")

        if sale.shift_id is None:
            from app.modules.shifts.repository import ShiftRepository

            open_shift = ShiftRepository(self._session).get_open_shift_for_cashier(
                sale.store_id, actor.user_id
            )
            if open_shift is not None:
                sale.shift_id = open_shift.id

        current_status = SaleStatus(sale.status)
        if current_status not in EDITABLE_CART_STATUSES:
            raise InvalidSaleStateError(
                f"Transaction in status '{sale.status}' cannot be confirmed again."
            )
        if not is_valid_sale_transition(current_status, SaleStatus.AWAITING_PAYMENT):
            raise InvalidSaleStateError(
                f"Cannot transition sale from '{sale.status}' to 'awaiting_payment'."
            )
        if not sale.items:
            raise EmptyCartError("Cannot confirm checkout for an empty cart.")

        # 2. Check live catalog prices & guard against unacknowledged price drift
        drift_check = self._pricing.evaluate_cart_pricing(
            sale,
            refresh_snapshots=False,
            require_positive_price=True,
        )
        if drift_check.has_price_changes and not payload.accept_price_changes:
            raise PriceChangedConflictError(
                "Harga produk di katalog berubah sejak keranjang dibuat. "
                "Periksa kembali total terbaru sebelum mengonfirmasi pesanan.",
                details={
                    "current_grand_total": str(drift_check.grand_total),
                    "price_changes": [c.model_dump(mode="json") for c in drift_check.price_changes],
                },
            )
        if payload.expected_grand_total is not None:
            expected_total = quantize_money(payload.expected_grand_total)
            if expected_total != drift_check.grand_total:
                raise PriceChangedConflictError(
                    f"Total keranjang yang diharapkan ({expected_total}) berbeda dengan "
                    f"total katalog resmi terbaru ({drift_check.grand_total}).",
                    details={
                        "expected_grand_total": str(expected_total),
                        "current_grand_total": str(drift_check.grand_total),
                        "price_changes": [
                            c.model_dump(mode="json") for c in drift_check.price_changes
                        ],
                    },
                )

        # 3. Validate FEFO stock availability across ALL items (read-only, all-or-nothing)
        self._stock_validator.assert_sale_stock_valid(actor, sale, as_of_date=as_of_date)

        # 4. Freeze latest authoritative catalog snapshots & totals atomically
        final_pricing = self._pricing.evaluate_cart_pricing(
            sale,
            refresh_snapshots=True,
            require_positive_price=True,
        )
        if sale.grand_total <= Decimal("0.00"):
            raise InvalidCatalogPriceError("Order grand total must be greater than zero.")

        if payload.notes is not None:
            sale.notes = clean_display_text(payload.notes, field_name="Notes", max_length=500)

        now = datetime.now(UTC)
        store_tz = self._resolve_store_timezone(sale.store_id)

        # 5. Allocate globally unique transaction number with safe collision retry
        try:
            for attempt in range(3):
                candidate_number = generate_transaction_number(now, store_tz)
                sale.transaction_number = candidate_number
                sale.status = SaleStatus.AWAITING_PAYMENT.value
                sale.transaction_date = now
                sale.confirmed_by = actor.user_id
                sale.confirmed_at = now
                sale.checkout_idempotency_key = idem_key
                sale.stock_deduction_status = StockDeductionStatus.NOT_DEDUCTED.value
                sale.paid_at = None
                try:
                    self._session.flush()
                    break
                except IntegrityError as exc:
                    self._session.rollback()
                    self._audit.discard_pending_events()
                    # Re-check whether concurrent request won the same checkout_idempotency_key
                    concurrent = self._repo.get_sale_by_checkout_idempotency_key(store_id, idem_key)
                    if concurrent is not None and concurrent.id == sale_id:
                        return to_sale_response(concurrent, idempotent_replay=True)
                    if attempt == 2:
                        raise ConflictError(
                            "Failed to allocate a unique transaction number. Please retry."
                        ) from exc
                    # Reload locked sale for retry
                    reloaded = self._repo.get_sale_by_id(
                        sale_id, include_items=True, for_update=True
                    )
                    if reloaded is None:
                        raise SaleNotFoundError("POS cart was not found.") from exc
                    sale = reloaded
                    self._pricing.evaluate_cart_pricing(
                        sale,
                        refresh_snapshots=True,
                        require_positive_price=True,
                    )

            self._audit.record_event(
                store_id=sale.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="pos_order.confirmed",
                entity_type="sale",
                entity_id=sale.id,
                previous_value={"status": "awaiting_confirmation"},
                new_value={
                    "transaction_number": sale.transaction_number,
                    "status": sale.status,
                    "item_count": len(sale.items),
                    "grand_total": sale.grand_total,
                },
                metadata={
                    "transaction_number": sale.transaction_number,
                    "status": sale.status,
                    "item_count": len(sale.items),
                    "grand_total": sale.grand_total,
                    "stock_deduction_status": sale.stock_deduction_status,
                    "checkout_idempotency_key": idem_key,
                },
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded, pricing_summary=final_pricing)

    def cancel_sale(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        payload: CancelSaleRequest,
    ) -> SaleResponse:
        """Cancel an editable cart or an unpaid Awaiting Payment order with full audit trail.

        Paid or payment-gateway-settled orders cannot be cancelled directly via status flip
        and must follow Phase 9 payment/refund rules.
        """
        self._require_pos_write(actor)
        sale = self._repo.get_sale_by_id(sale_id, include_items=True, for_update=True)
        if sale is None:
            raise SaleNotFoundError("POS cart or transaction was not found.")
        assert_same_store(actor, sale.store_id)
        if self._is_cashier_own_scope(actor) and sale.cashier_id != actor.user_id:
            raise ForbiddenError("Kasir hanya dapat membatalkan transaksi miliknya sendiri.")

        current_status = SaleStatus(sale.status)
        if current_status not in CANCELLABLE_SALE_STATUSES or not is_valid_sale_transition(
            current_status, SaleStatus.CANCELLED
        ):
            raise InvalidSaleStateError(
                f"Transaction in status '{sale.status}' cannot be cancelled."
            )
        if (
            sale.paid_at is not None
            or sale.payment_reference is not None
            or sale.stock_deduction_status == StockDeductionStatus.DEDUCTED.value
        ):
            raise InvalidSaleStateError(
                "Transactions with recorded payment or stock deduction cannot be cancelled "
                "directly; follow Phase 9 payment/refund workflow."
            )

        # Prevent bypassing Midtrans cancellation when an active QRIS payment attempt exists.
        from app.modules.payments.repository import PaymentRepository

        pay_repo = PaymentRepository(self._session)
        existing_payment = pay_repo.get_payment_by_sale_id(sale.id)
        if existing_payment is not None:
            active_attempt = pay_repo.get_active_attempt_for_payment(existing_payment.id)
            if active_attempt is not None:
                raise InvalidSaleStateError(
                    "Order has an active QRIS payment attempt. Cancel it through "
                    "POST /api/v1/payments/{payment_id}/cancel so Midtrans is notified safely."
                )

        reason = clean_display_text(
            payload.reason, field_name="Cancellation reason", max_length=500
        )
        now = datetime.now(UTC)
        sale.status = SaleStatus.CANCELLED.value
        sale.cancelled_by = actor.user_id
        sale.cancelled_at = now
        sale.cancellation_reason = reason
        self._session.flush()

        self._audit.record_event(
            store_id=sale.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="pos_sale.cancelled",
            entity_type="sale",
            entity_id=sale.id,
            previous_value={"status": current_status.value},
            new_value={"status": sale.status, "reason": reason},
            metadata={
                "previous_status": current_status.value,
                "transaction_number": sale.transaction_number,
                "reason": reason,
            },
        )
        self._commit_with_audit()
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded)

    def get_sale(self, actor: AuthContext, sale_id: uuid.UUID) -> SaleResponse:
        """Fetch a single store-scoped transaction (drafts restricted to POS-authorized roles)."""
        can_view_drafts = self._require_sales_read(actor)
        sale = self._repo.get_sale_by_id(sale_id, include_items=True)
        if sale is None:
            raise SaleNotFoundError("POS transaction was not found.")
        assert_same_store(actor, sale.store_id)
        if self._is_cashier_own_scope(actor) and sale.cashier_id != actor.user_id:
            raise ForbiddenError("Kasir hanya dapat melihat transaksi miliknya sendiri.")

        if SaleStatus(sale.status) in EDITABLE_CART_STATUSES and not can_view_drafts:
            raise ForbiddenError("Your role can only read confirmed POS orders, not draft carts.")
        return to_sale_response(sale)

    def list_sales(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        status: SaleStatus | None = None,
        include_drafts: bool = False,
        cashier_id: uuid.UUID | None = None,
        transaction_number: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> SaleListResponse:
        """List store-scoped transaction history (drafts excluded by default unless requested)."""
        can_view_drafts = self._require_sales_read(actor)
        effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
        effective_cashier_id = cashier_id
        if self._is_cashier_own_scope(actor):
            if cashier_id is not None and cashier_id != actor.user_id:
                raise ForbiddenError(
                    "Kasir hanya dapat melihat riwayat transaksi miliknya sendiri."
                )
            effective_cashier_id = actor.user_id

        statuses: list[SaleStatus] | None = None
        exclude_statuses: list[SaleStatus] | None = None

        if status is not None:
            if status in EDITABLE_CART_STATUSES and not can_view_drafts:
                raise ForbiddenError(
                    "Your role can only view confirmed POS orders, not draft carts."
                )
            statuses = [status]
        elif include_drafts:
            if not can_view_drafts:
                raise ForbiddenError(
                    "Your role can only view confirmed POS orders, not draft carts."
                )
        else:
            exclude_statuses = [SaleStatus.DRAFT, SaleStatus.AWAITING_CONFIRMATION]

        cleaned_tx_num = transaction_number.strip() if transaction_number else None
        sales, total = self._repo.list_sales(
            store_id=effective_store_id,
            statuses=statuses,
            exclude_statuses=exclude_statuses,
            cashier_id=effective_cashier_id,
            transaction_number=cleaned_tx_num,
            date_from=date_from,
            date_to=date_to,
            offset=offset,
            limit=limit,
        )
        return SaleListResponse(
            items=[to_sale_response(s) for s in sales],
            total=total,
            offset=offset,
            limit=limit,
        )
