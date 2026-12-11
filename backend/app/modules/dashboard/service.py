"""Read-only Operational Dashboard Aggregation Service (Phase 12 — FR-034).

Architectural guarantees:
- Strictly read-only: NEVER mutates sales, payments, inventory batches, or financial reports.
- Zero duplicated financial formulas: consumes Phase 11 ``FinancialCalculationEngine`` for
  revenue, COGS, profit estimates, consignment net sales, operating expenses, and supplier
  entitlements so Dashboard metrics match Financial Reporting cent-for-cent.
- Zero duplicated expiry or FEFO logic: consumes Phase 6 ``InventoryRepository`` & policy
  helpers, excluding expired/pending batches and subtracting active ``StockReservation`` rows.
- Never fabricates critical stock thresholds: products without product-level or store-level
  thresholds are reported as ``threshold_source="unconfigured"`` and excluded from low-stock counts.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission, UserRole
from app.modules.dashboard.enums import DashboardPeriodPreset
from app.modules.dashboard.exceptions import InvalidDashboardFilterError
from app.modules.dashboard.repository import DashboardRepository
from app.modules.dashboard.schemas import (
    AdminActionTask,
    AdminActiveShiftItem,
    AdminDashboardOverviewResponse,
    AdminRecentMovementItem,
    CashierActiveShiftSummary,
    CashierDashboardOverviewResponse,
    CashierRecentSaleItem,
    CashierTodaySummary,
    DashboardActionableAlertsSummary,
    DashboardConsignmentMetrics,
    DashboardConsignmentSummaryResponse,
    DashboardExpenseMetrics,
    DashboardExpiryMetrics,
    DashboardExpirySummaryResponse,
    DashboardInventoryMetrics,
    DashboardInventorySummaryResponse,
    DashboardOverviewResponse,
    DashboardPaymentMethodStat,
    DashboardPaymentMetrics,
    DashboardPaymentSummaryResponse,
    DashboardProductStockItem,
    DashboardRevenueSummary,
    DashboardStatusCount,
    DashboardSupplierConsignmentItem,
    DashboardTransactionSummary,
)
from app.modules.financial.calculation_engine import (
    MAX_REPORT_PERIOD_DAYS,
    FinancialCalculationEngine,
)
from app.modules.financial.enums import SettlementStatus
from app.modules.financial.serializers import OPERATIONAL_REPORT_DISCLAIMER
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    DEFAULT_EXPIRY_WARNING_DAYS,
    MAX_EXPIRY_WARNING_DAYS,
    MIN_EXPIRY_WARNING_DAYS,
    classify_expiry_state,
    get_business_today,
    resolve_timezone,
)
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.serializers import to_batch_response
from app.modules.payments.enums import PaymentStatus, ReconciliationStatus
from app.modules.pos.enums import SaleStatus
from app.shared.exceptions.base import ForbiddenError


def resolve_dashboard_period(
    *,
    preset: DashboardPeriodPreset,
    timezone_name: str,
    start_date: date | None = None,
    end_date: date | None = None,
    as_of_date: date | None = None,
) -> tuple[date, date, datetime, datetime]:
    """Resolve store-timezone period preset or custom date bounds into UTC half-open range."""
    biz_today = as_of_date or get_business_today(timezone_name)

    if preset == DashboardPeriodPreset.TODAY:
        period_start, period_end = biz_today, biz_today
    elif preset == DashboardPeriodPreset.YESTERDAY:
        yday = biz_today - timedelta(days=1)
        period_start, period_end = yday, yday
    elif preset == DashboardPeriodPreset.LAST_7_DAYS:
        period_start, period_end = biz_today - timedelta(days=6), biz_today
    elif preset == DashboardPeriodPreset.CURRENT_MONTH:
        period_start, period_end = biz_today.replace(day=1), biz_today
    else:
        if start_date is None or end_date is None:
            raise InvalidDashboardFilterError(
                "Periode 'custom' wajib menyertakan parameter start_date dan end_date."
            )
        if end_date < start_date:
            raise InvalidDashboardFilterError("end_date tidak boleh lebih awal dari start_date.")
        span_days = (end_date - start_date).days + 1
        if span_days > MAX_REPORT_PERIOD_DAYS:
            raise InvalidDashboardFilterError(
                f"Rentang periode dashboard maksimal {MAX_REPORT_PERIOD_DAYS} hari."
            )
        period_start, period_end = start_date, end_date

    tz = resolve_timezone(timezone_name)
    start_utc = datetime.combine(period_start, time.min, tzinfo=tz).astimezone(UTC)
    end_utc = datetime.combine(period_end + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
    return period_start, period_end, start_utc, end_utc


class DashboardService:
    """Read-only aggregator combining Phase 4–11 data into Phase 12 Operational Dashboard views."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = DashboardRepository(session)
        self._inv_repo = InventoryRepository(session)
        self._fin_engine = FinancialCalculationEngine(session)

    def _get_store_config(self, store_id: uuid.UUID) -> tuple[str, int, int | None]:
        store = self._repo.get_store_by_id(store_id)
        if store is None:
            return DEFAULT_BUSINESS_TIMEZONE, DEFAULT_EXPIRY_WARNING_DAYS, None
        return (
            store.timezone or DEFAULT_BUSINESS_TIMEZONE,
            store.expiry_warning_days,
            store.default_min_stock_threshold,
        )

    def _build_transaction_summary(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
        cashier_id: uuid.UUID | None = None,
    ) -> DashboardTransactionSummary:
        rows = self._repo.aggregate_sales_by_status(
            store_id=store_id,
            start_utc=start_utc,
            end_utc=end_utc,
            cashier_id=cashier_id,
        )
        counts: dict[str, int] = {}
        breakdown: list[DashboardStatusCount] = []
        total = 0
        for st_val, cnt, amt in sorted(rows, key=lambda x: x[0]):
            counts[st_val] = cnt
            total += cnt
            breakdown.append(
                DashboardStatusCount(
                    status=st_val,
                    count=cnt,
                    amount=amt.quantize(Decimal("0.01")),
                )
            )
        return DashboardTransactionSummary(
            total_transactions=total,
            paid_count=counts.get(SaleStatus.PAID.value, 0),
            awaiting_payment_count=counts.get(SaleStatus.AWAITING_PAYMENT.value, 0),
            awaiting_confirmation_count=counts.get(SaleStatus.AWAITING_CONFIRMATION.value, 0),
            draft_count=counts.get(SaleStatus.DRAFT.value, 0),
            failed_count=counts.get(SaleStatus.FAILED.value, 0),
            expired_count=counts.get(SaleStatus.EXPIRED.value, 0),
            cancelled_count=counts.get(SaleStatus.CANCELLED.value, 0),
            status_breakdown=breakdown,
        )

    def _build_payment_metrics(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
        cashier_id: uuid.UUID | None = None,
    ) -> DashboardPaymentMetrics:
        rows = self._repo.aggregate_payments_by_status_and_method(
            store_id=store_id,
            start_utc=start_utc,
            end_utc=end_utc,
            cashier_id=cashier_id,
        )
        status_counts: dict[str, int] = {}
        status_amounts: dict[str, Decimal] = {}
        method_counts: dict[str, int] = {}
        method_amounts: dict[str, Decimal] = {}
        cash_received = Decimal("0.00")
        digital_received = Decimal("0.00")
        recon_required_count = 0

        for p_status, p_method, recon_status, cnt, amt in rows:
            dec_amt = amt.quantize(Decimal("0.01"))
            status_counts[p_status] = status_counts.get(p_status, 0) + cnt
            status_amounts[p_status] = status_amounts.get(p_status, Decimal("0.00")) + dec_amt
            if recon_status == ReconciliationStatus.RECONCILIATION_REQUIRED.value:
                recon_required_count += cnt
            if p_status == PaymentStatus.PAID.value:
                method_counts[p_method] = method_counts.get(p_method, 0) + cnt
                method_amounts[p_method] = method_amounts.get(p_method, Decimal("0.00")) + dec_amt
                if p_method == "cash":
                    cash_received += dec_amt
                else:
                    digital_received += dec_amt

        status_breakdown = [
            DashboardStatusCount(
                status=st,
                count=status_counts[st],
                amount=status_amounts[st].quantize(Decimal("0.01")),
            )
            for st in sorted(status_counts.keys())
        ]
        method_breakdown = [
            DashboardPaymentMethodStat(
                payment_method=m,
                transaction_count=method_counts[m],
                amount_received=method_amounts[m].quantize(Decimal("0.01")),
            )
            for m in sorted(method_counts.keys())
        ]
        total_received = (cash_received + digital_received).quantize(Decimal("0.01"))
        return DashboardPaymentMetrics(
            cash_payments_received=cash_received.quantize(Decimal("0.01")),
            digital_payments_received=digital_received.quantize(Decimal("0.01")),
            total_payments_received=total_received,
            paid_count=status_counts.get(PaymentStatus.PAID.value, 0),
            pending_count=status_counts.get(PaymentStatus.PENDING.value, 0),
            failed_count=status_counts.get(PaymentStatus.FAILED.value, 0),
            expired_count=status_counts.get(PaymentStatus.EXPIRED.value, 0),
            cancelled_count=status_counts.get(PaymentStatus.CANCELLED.value, 0),
            reconciliation_required_count=recon_required_count,
            status_breakdown=status_breakdown,
            method_breakdown=method_breakdown,
        )

    def _build_inventory_metrics_and_items(
        self,
        *,
        store_id: uuid.UUID,
        reference_date: date,
        default_min_stock_threshold: int | None,
        include_items: bool = True,
    ) -> tuple[DashboardInventoryMetrics, list[DashboardProductStockItem]]:
        raw_rows = self._repo.aggregate_inventory_by_product(
            store_id=store_id,
            reference_date=reference_date,
        )
        items: list[DashboardProductStockItem] = []
        total_on_hand = 0
        total_reserved = 0
        total_available = 0
        store_owned_available = 0
        consignment_available = 0
        expired_units = 0
        pending_inspection_units = 0
        low_stock_count = 0
        out_of_stock_count = 0
        configured_count = 0
        unconfigured_count = 0

        for row in raw_rows:
            prod_threshold = row["min_stock_threshold"]
            if prod_threshold is not None:
                effective_threshold: int | None = int(prod_threshold)
                threshold_source = "product"
            elif default_min_stock_threshold is not None:
                effective_threshold = int(default_min_stock_threshold)
                threshold_source = "store_default"
            else:
                effective_threshold = None
                threshold_source = "unconfigured"

            avail = int(row["available_sellable_units"])
            is_low = effective_threshold is not None and avail <= effective_threshold
            is_oos = avail == 0

            if effective_threshold is not None:
                configured_count += 1
            else:
                unconfigured_count += 1
            if is_low:
                low_stock_count += 1
            if is_oos:
                out_of_stock_count += 1

            total_on_hand += int(row["on_hand_units"])
            total_reserved += int(row["reserved_units"])
            total_available += avail
            store_owned_available += int(row["store_owned_available_units"])
            consignment_available += int(row["consignment_available_units"])
            expired_units += int(row["expired_units"])
            pending_inspection_units += int(row["pending_inspection_units"])

            if include_items:
                items.append(
                    DashboardProductStockItem(
                        product_id=row["product_id"],
                        product_name=row["product_name"],
                        category=row["category"],
                        unit=row["unit"],
                        on_hand_units=int(row["on_hand_units"]),
                        reserved_units=int(row["reserved_units"]),
                        available_sellable_units=avail,
                        expired_units=int(row["expired_units"]),
                        pending_inspection_units=int(row["pending_inspection_units"]),
                        active_batch_count=int(row["active_batch_count"]),
                        effective_min_stock_threshold=effective_threshold,
                        threshold_source=threshold_source,
                        is_low_stock=is_low,
                        is_out_of_stock=is_oos,
                    )
                )

        metrics = DashboardInventoryMetrics(
            active_products_count=len(raw_rows),
            total_on_hand_units=total_on_hand,
            total_reserved_units=total_reserved,
            total_available_sellable_units=total_available,
            store_owned_available_units=store_owned_available,
            consignment_available_units=consignment_available,
            expired_stock_units=expired_units,
            pending_inspection_units=pending_inspection_units,
            low_stock_products_count=low_stock_count,
            out_of_stock_products_count=out_of_stock_count,
            configured_threshold_products_count=configured_count,
            unconfigured_threshold_products_count=unconfigured_count,
            default_min_stock_threshold=default_min_stock_threshold,
        )
        return metrics, items

    def _build_expiry_metrics_and_batches(
        self,
        *,
        store_id: uuid.UUID,
        reference_date: date,
        threshold_days: int,
    ) -> tuple[DashboardExpiryMetrics, list, list]:
        near_batches = self._inv_repo.list_near_expiry_batches(
            store_id=store_id,
            reference_date=reference_date,
            threshold_days=threshold_days,
            include_zero_stock=False,
        )
        expired_batches = self._inv_repo.list_expired_batches(
            store_id=store_id,
            reference_date=reference_date,
            include_zero_stock=False,
        )
        unknown_count = self._repo.count_unknown_expiry_batches(store_id=store_id)

        expiring_today_count = 0
        near_units = 0
        for b in near_batches:
            near_units += b.remaining_quantity
            state, _ = classify_expiry_state(
                expiry_date=b.expiry_date,
                expiration_status=b.expiration_status,
                reference_date=reference_date,
                threshold_days=threshold_days,
            )
            if state == "expiring_today":
                expiring_today_count += 1

        expired_units = sum(b.remaining_quantity for b in expired_batches)
        metrics = DashboardExpiryMetrics(
            expiry_warning_days=threshold_days,
            near_expiry_batches_count=len(near_batches),
            near_expiry_units=near_units,
            expiring_today_batches_count=expiring_today_count,
            expired_batches_count=len(expired_batches),
            expired_units=expired_units,
            unknown_expiry_batches_count=unknown_count,
        )
        return metrics, near_batches, expired_batches

    # ---- Public Endpoints Logic ----

    def get_overview(
        self,
        actor: AuthContext,
        *,
        preset: DashboardPeriodPreset = DashboardPeriodPreset.TODAY,
        start_date: date | None = None,
        end_date: date | None = None,
        store_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
    ) -> DashboardOverviewResponse:
        """Assemble all 8 FR-034 operational dashboard sections from Phase 4–11 services."""
        if not (
            actor.has_permission(Permission.DASHBOARD_READ)
            and actor.has_permission(Permission.REPORTS_READ)
        ):
            raise ForbiddenError(
                "Insufficient permissions to access the full business financial dashboard."
            )
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        tz_name, expiry_days, default_min_stock = self._get_store_config(scoped_store_id)
        biz_today = as_of_date or get_business_today(tz_name)
        period_start, period_end, start_utc, end_utc = resolve_dashboard_period(
            preset=preset,
            timezone_name=tz_name,
            start_date=start_date,
            end_date=end_date,
            as_of_date=biz_today,
        )

        # 1. Revenue, Profit, Consignment Sales, Expenses & Supplier Entitlement from Phase 11
        fin = self._fin_engine.compute(
            store_id=scoped_store_id,
            period_start=period_start,
            period_end=period_end,
            include_inventory_snapshot=False,
        )
        exp_count = int(fin.snapshot.get("expense_count", 0))
        exp_total = fin.total_operating_expenses
        raw_exp_by_cat = fin.snapshot.get("expenses_by_category", {})
        exp_by_cat = {
            str(cat): Decimal(str(amt)).quantize(Decimal("0.01"))
            for cat, amt in raw_exp_by_cat.items()
        }
        if period_start == biz_today and period_end == biz_today:
            today_expenses = exp_total
        else:
            _, today_expenses, _ = self._repo.aggregate_expenses_summary(
                store_id=scoped_store_id,
                period_start=biz_today,
                period_end=biz_today,
            )

        # 2. Transactions & Payments
        tx_summary = self._build_transaction_summary(
            store_id=scoped_store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        pay_metrics = self._build_payment_metrics(
            store_id=scoped_store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )

        # 3. Inventory & Expiry (skip discarded per-product/batch ORM hydration)
        inv_metrics, _ = self._build_inventory_metrics_and_items(
            store_id=scoped_store_id,
            reference_date=biz_today,
            default_min_stock_threshold=default_min_stock,
            include_items=False,
        )
        expiry_agg = self._repo.aggregate_expiry_metrics(
            store_id=scoped_store_id,
            reference_date=biz_today,
            threshold_days=expiry_days,
        )
        expiry_metrics = DashboardExpiryMetrics(
            expiry_warning_days=expiry_days,
            **expiry_agg,
        )

        # 4. Consignment Queue & Active Alerts
        recon_counts = self._repo.get_reconciliation_queue_counts(store_id=scoped_store_id)
        active_suppliers_count = self._repo.count_active_suppliers(store_id=scoped_store_id)
        consign_units_sold = sum(st.consignment_units_sold for st in fin.supplier_settlements)
        has_unresolved_consign = any(st.has_unresolved_terms for st in fin.supplier_settlements)

        alert_agg = self._repo.aggregate_actor_notifications_summary(
            store_id=scoped_store_id,
            recipient_user_id=actor.user_id,
        )

        return DashboardOverviewResponse(
            store_id=scoped_store_id,
            timezone=tz_name,
            currency=fin.currency,
            period_preset=preset,
            period_start=period_start,
            period_end=period_end,
            generated_at=datetime.now(UTC),
            revenue=DashboardRevenueSummary(
                gross_sales=fin.gross_sales,
                discount_total=fin.discount_total,
                returns_adjustment_total=fin.returns_adjustment_total,
                net_sales=fin.net_sales,
                store_owned_net_sales=fin.store_owned_net_sales,
                consignment_net_sales=fin.consignment_net_sales,
                store_owned_cogs=fin.store_owned_cogs,
                gross_profit=fin.gross_profit,
                estimated_net_profit=fin.estimated_net_profit,
                cogs_completeness_status=fin.cogs_completeness_status,
                missing_cost_units_count=fin.missing_cost_units_count,
            ),
            transactions=tx_summary,
            payments=pay_metrics,
            inventory=inv_metrics,
            expiry=expiry_metrics,
            consignment=DashboardConsignmentMetrics(
                consignment_units_sold=consign_units_sold,
                consignment_net_sales=fin.consignment_net_sales,
                estimated_supplier_entitlement=fin.supplier_entitlement_total,
                store_consignment_commission=fin.store_consignment_commission,
                active_suppliers_count=active_suppliers_count,
                pending_approval_reports_count=recon_counts["pending_approval_reports_count"],
                ready_settlement_statements_count=recon_counts["ready_settlement_statements_count"],
                disputed_settlement_statements_count=recon_counts[
                    "disputed_settlement_statements_count"
                ],
                has_unresolved_consignment_terms=has_unresolved_consign,
            ),
            expenses=DashboardExpenseMetrics(
                total_operating_expenses=fin.total_operating_expenses,
                today_operating_expenses=today_expenses,
                recorded_expense_count=exp_count,
                by_category=exp_by_cat,
            ),
            alerts=DashboardActionableAlertsSummary(**alert_agg),
            data_quality_warnings=fin.warnings,
            operational_disclaimer=OPERATIONAL_REPORT_DISCLAIMER,
        )

    def get_inventory_summary(
        self,
        actor: AuthContext,
        *,
        low_stock_only: bool = False,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
    ) -> DashboardInventorySummaryResponse:
        """Return batch-backed stock summary and critical stock items without mutating stock."""
        if not (
            actor.has_permission(Permission.DASHBOARD_READ)
            or actor.has_permission(Permission.INVENTORY_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view inventory dashboard summary.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        tz_name, _, default_min_stock = self._get_store_config(scoped_store_id)
        biz_today = as_of_date or get_business_today(tz_name)

        metrics, all_items = self._build_inventory_metrics_and_items(
            store_id=scoped_store_id,
            reference_date=biz_today,
            default_min_stock_threshold=default_min_stock,
        )
        low_items = [item for item in all_items if item.is_low_stock]
        selected = low_items if low_stock_only else all_items
        paginated = selected[offset : offset + limit]

        return DashboardInventorySummaryResponse(
            store_id=scoped_store_id,
            timezone=tz_name,
            as_of_date=biz_today,
            generated_at=datetime.now(UTC),
            metrics=metrics,
            low_stock_items=low_items[:limit],
            items=paginated,
            total_items=len(selected),
            offset=offset,
            limit=limit,
        )

    def get_expiry_summary(
        self,
        actor: AuthContext,
        *,
        threshold_days: int | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
    ) -> DashboardExpirySummaryResponse:
        """Return near-expiry and expired batch summary using Phase 6 expiry policy."""
        if not (
            actor.has_permission(Permission.DASHBOARD_READ)
            or actor.has_permission(Permission.INVENTORY_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view expiry dashboard summary.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        tz_name, store_expiry_days, _ = self._get_store_config(scoped_store_id)
        effective_days = store_expiry_days if threshold_days is None else threshold_days
        if effective_days < MIN_EXPIRY_WARNING_DAYS or effective_days > MAX_EXPIRY_WARNING_DAYS:
            raise InvalidDashboardFilterError(
                f"threshold_days harus di antara {MIN_EXPIRY_WARNING_DAYS} dan "
                f"{MAX_EXPIRY_WARNING_DAYS}."
            )
        biz_today = as_of_date or get_business_today(tz_name)

        metrics, near_batches, expired_batches = self._build_expiry_metrics_and_batches(
            store_id=scoped_store_id,
            reference_date=biz_today,
            threshold_days=effective_days,
        )
        near_slice = near_batches[offset : offset + limit]
        expired_slice = expired_batches[offset : offset + limit]

        return DashboardExpirySummaryResponse(
            store_id=scoped_store_id,
            timezone=tz_name,
            as_of_date=biz_today,
            generated_at=datetime.now(UTC),
            metrics=metrics,
            near_expiry_batches=[
                to_batch_response(b, reference_date=biz_today, threshold_days=effective_days)
                for b in near_slice
            ],
            near_expiry_total=len(near_batches),
            expired_batches=[
                to_batch_response(b, reference_date=biz_today, threshold_days=effective_days)
                for b in expired_slice
            ],
            expired_total=len(expired_batches),
            offset=offset,
            limit=limit,
        )

    def get_consignment_summary(
        self,
        actor: AuthContext,
        *,
        preset: DashboardPeriodPreset = DashboardPeriodPreset.TODAY,
        start_date: date | None = None,
        end_date: date | None = None,
        supplier_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
    ) -> DashboardConsignmentSummaryResponse:
        """Return consignment summary (store-wide for owner/admin; strictly own for supplier)."""
        if actor.role == UserRole.SUPPLIER:
            if actor.supplier_id is None or actor.store_id is None:
                raise ForbiddenError(
                    "Supplier account is not linked to an active supplier profile."
                )
            if supplier_id is not None and supplier_id != actor.supplier_id:
                raise ForbiddenError(
                    "Suppliers cannot view consignment dashboard data of other suppliers."
                )
            if store_id is not None and store_id != actor.store_id:
                raise ForbiddenError("Client-supplied store_id does not match authorized store.")
            return self._get_supplier_own_consignment_summary(
                store_id=actor.store_id,
                supplier_id=actor.supplier_id,
                preset=preset,
                start_date=start_date,
                end_date=end_date,
                as_of_date=as_of_date,
            )

        if not (
            actor.has_permission(Permission.DASHBOARD_READ)
            or actor.has_permission(Permission.REPORTS_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view consignment dashboard summary.")

        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        tz_name, _, _ = self._get_store_config(scoped_store_id)
        biz_today = as_of_date or get_business_today(tz_name)
        period_start, period_end, _, _ = resolve_dashboard_period(
            preset=preset,
            timezone_name=tz_name,
            start_date=start_date,
            end_date=end_date,
            as_of_date=biz_today,
        )

        fin = self._fin_engine.compute(
            store_id=scoped_store_id,
            period_start=period_start,
            period_end=period_end,
        )
        stock_by_sup = self._repo.aggregate_consignment_stock_by_supplier(
            store_id=scoped_store_id,
            reference_date=biz_today,
            supplier_id=supplier_id,
        )
        recon_counts = self._repo.get_reconciliation_queue_counts(
            store_id=scoped_store_id,
            supplier_id=supplier_id,
        )

        fin_by_sup = {st.supplier_id: st for st in fin.supplier_settlements}
        all_supplier_ids = sorted(
            set(stock_by_sup.keys())
            | ({supplier_id} if supplier_id is not None else set(fin_by_sup.keys())),
            key=lambda sid: (
                (stock_by_sup.get(sid) or {}).get("supplier_name")
                or (fin_by_sup[sid].supplier_name if sid in fin_by_sup else "")
                or str(sid)
            ).lower(),
        )
        if supplier_id is not None:
            all_supplier_ids = [sid for sid in all_supplier_ids if sid == supplier_id]

        items: list[DashboardSupplierConsignmentItem] = []
        for sid in all_supplier_ids:
            stock_info = stock_by_sup.get(sid) or {}
            st = fin_by_sup.get(sid)
            items.append(
                DashboardSupplierConsignmentItem(
                    supplier_id=sid,
                    supplier_code=(
                        stock_info.get("supplier_code") or (st.supplier_code if st else None)
                    ),
                    supplier_name=(
                        stock_info.get("supplier_name") or (st.supplier_name if st else None)
                    ),
                    units_received_total=int(stock_info.get("units_received_total", 0)),
                    units_remaining_active=int(stock_info.get("units_remaining_active", 0)),
                    units_sold_in_period=st.consignment_units_sold if st else 0,
                    units_returned_in_period=st.consignment_units_returned if st else 0,
                    units_damaged_in_period=st.consignment_units_damaged if st else 0,
                    net_consignment_sales=(st.net_consignment_sales if st else Decimal("0.00")),
                    estimated_supplier_entitlement=(
                        st.supplier_entitlement_amount if st else Decimal("0.00")
                    ),
                    store_commission_amount=(st.store_commission_amount if st else Decimal("0.00")),
                    has_unresolved_terms=st.has_unresolved_terms if st else False,
                )
            )

        total_sold = sum(i.units_sold_in_period for i in items)
        total_net = sum((i.net_consignment_sales for i in items), Decimal("0.00")).quantize(
            Decimal("0.01")
        )
        total_entitlement = sum(
            (i.estimated_supplier_entitlement for i in items), Decimal("0.00")
        ).quantize(Decimal("0.01"))
        total_commission = sum(
            ((i.store_commission_amount or Decimal("0.00")) for i in items),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))

        return DashboardConsignmentSummaryResponse(
            store_id=scoped_store_id,
            timezone=tz_name,
            currency=fin.currency,
            scope="store",
            period_preset=preset,
            period_start=period_start,
            period_end=period_end,
            generated_at=datetime.now(UTC),
            consignment_units_sold=total_sold,
            consignment_net_sales=total_net,
            estimated_supplier_entitlement=total_entitlement,
            store_consignment_commission=total_commission,
            pending_approval_reports_count=recon_counts["pending_approval_reports_count"],
            ready_settlement_statements_count=recon_counts["ready_settlement_statements_count"],
            disputed_settlement_statements_count=recon_counts[
                "disputed_settlement_statements_count"
            ],
            has_unresolved_consignment_terms=any(i.has_unresolved_terms for i in items),
            items=items[offset : offset + limit],
            total_suppliers=len(items),
            offset=offset,
            limit=limit,
            operational_disclaimer=OPERATIONAL_REPORT_DISCLAIMER,
        )

    def _get_supplier_own_consignment_summary(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID,
        preset: DashboardPeriodPreset,
        start_date: date | None,
        end_date: date | None,
        as_of_date: date | None,
    ) -> DashboardConsignmentSummaryResponse:
        """Supplier-scoped view exposing ONLY own consignment stock & approved statements."""
        tz_name, _, _ = self._get_store_config(store_id)
        biz_today = as_of_date or get_business_today(tz_name)
        period_start, period_end, start_utc, end_utc = resolve_dashboard_period(
            preset=preset,
            timezone_name=tz_name,
            start_date=start_date,
            end_date=end_date,
            as_of_date=biz_today,
        )
        stock_by_sup = self._repo.aggregate_consignment_stock_by_supplier(
            store_id=store_id,
            reference_date=biz_today,
            supplier_id=supplier_id,
        )
        stock_info = stock_by_sup.get(supplier_id) or {}
        approved_statements = self._repo.list_approved_supplier_settlements_in_period(
            store_id=store_id,
            supplier_id=supplier_id,
            period_start=period_start,
            period_end=period_end,
        )
        adj_counts = self._repo.aggregate_supplier_period_adjustments(
            store_id=store_id,
            supplier_id=supplier_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )

        sold_units = sum(st.consignment_units_sold for st in approved_statements)
        net_sales = sum(
            (Decimal(st.net_consignment_sales) for st in approved_statements),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        entitlement = sum(
            (Decimal(st.supplier_entitlement_amount) for st in approved_statements),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        ready_cnt = sum(
            1
            for st in approved_statements
            if st.status == SettlementStatus.READY_FOR_SETTLEMENT.value
        )
        disputed_cnt = sum(
            1 for st in approved_statements if st.status == SettlementStatus.DISPUTED.value
        )
        settled_cnt = sum(
            1 for st in approved_statements if st.status == SettlementStatus.SETTLED.value
        )
        returned_units = adj_counts.get("supplier_return", 0) + adj_counts.get("customer_return", 0)
        damaged_units = adj_counts.get("damaged", 0)

        item = DashboardSupplierConsignmentItem(
            supplier_id=supplier_id,
            supplier_code=stock_info.get("supplier_code"),
            supplier_name=stock_info.get("supplier_name"),
            units_received_total=int(stock_info.get("units_received_total", 0)),
            units_remaining_active=int(stock_info.get("units_remaining_active", 0)),
            units_sold_in_period=sold_units,
            units_returned_in_period=returned_units,
            units_damaged_in_period=damaged_units,
            net_consignment_sales=net_sales,
            estimated_supplier_entitlement=entitlement,
            store_commission_amount=None,  # Internal store margin hidden from supplier
            has_unresolved_terms=any(st.has_unresolved_terms for st in approved_statements),
            approved_statements_count=len(approved_statements),
            settled_statements_count=settled_cnt,
        )
        return DashboardConsignmentSummaryResponse(
            store_id=store_id,
            timezone=tz_name,
            currency="IDR",
            scope="supplier_own",
            period_preset=preset,
            period_start=period_start,
            period_end=period_end,
            generated_at=datetime.now(UTC),
            consignment_units_sold=sold_units,
            consignment_net_sales=net_sales,
            estimated_supplier_entitlement=entitlement,
            store_consignment_commission=None,
            pending_approval_reports_count=None,
            ready_settlement_statements_count=ready_cnt,
            disputed_settlement_statements_count=disputed_cnt,
            has_unresolved_consignment_terms=item.has_unresolved_terms,
            items=[item],
            total_suppliers=1,
            offset=0,
            limit=1,
            operational_disclaimer=OPERATIONAL_REPORT_DISCLAIMER,
        )

    def get_payment_summary(
        self,
        actor: AuthContext,
        *,
        preset: DashboardPeriodPreset = DashboardPeriodPreset.TODAY,
        start_date: date | None = None,
        end_date: date | None = None,
        store_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
    ) -> DashboardPaymentSummaryResponse:
        """Return validated payment and transaction status summary (cashier sees own only)."""
        if not (
            actor.has_permission(Permission.DASHBOARD_READ)
            or actor.has_permission(Permission.SALES_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view payment status summary.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        tz_name, _, _ = self._get_store_config(scoped_store_id)
        biz_today = as_of_date or get_business_today(tz_name)
        period_start, period_end, start_utc, end_utc = resolve_dashboard_period(
            preset=preset,
            timezone_name=tz_name,
            start_date=start_date,
            end_date=end_date,
            as_of_date=biz_today,
        )
        cashier_scope = (
            actor.user_id
            if (
                actor.role == UserRole.CASHIER
                and not actor.has_permission(Permission.REPORTS_READ)
            )
            else None
        )
        tx_summary = self._build_transaction_summary(
            store_id=scoped_store_id,
            start_utc=start_utc,
            end_utc=end_utc,
            cashier_id=cashier_scope,
        )
        pay_metrics = self._build_payment_metrics(
            store_id=scoped_store_id,
            start_utc=start_utc,
            end_utc=end_utc,
            cashier_id=cashier_scope,
        )
        return DashboardPaymentSummaryResponse(
            store_id=scoped_store_id,
            timezone=tz_name,
            currency="IDR",
            period_preset=preset,
            period_start=period_start,
            period_end=period_end,
            generated_at=datetime.now(UTC),
            transactions=tx_summary,
            payments=pay_metrics,
        )

    def get_admin_overview(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
    ) -> AdminDashboardOverviewResponse:
        """Return operational-only dashboard data for Store Administrators (zero profit/margin)."""
        if not actor.has_permission(Permission.DASHBOARD_READ):
            raise ForbiddenError("Insufficient permissions to access the operational dashboard.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        store = self._repo.get_store_by_id(scoped_store_id)
        store_name = store.name if store is not None else "Toko Kulakan"
        tz_name, expiry_days, default_min_stock = self._get_store_config(scoped_store_id)
        biz_today = as_of_date or get_business_today(tz_name)
        _, _, start_utc, end_utc = resolve_dashboard_period(
            preset=DashboardPeriodPreset.TODAY,
            timezone_name=tz_name,
            as_of_date=biz_today,
        )

        tx_summary = self._build_transaction_summary(
            store_id=scoped_store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        inv_metrics, _ = self._build_inventory_metrics_and_items(
            store_id=scoped_store_id,
            reference_date=biz_today,
            default_min_stock_threshold=default_min_stock,
            include_items=False,
        )
        expiry_metrics, near_batches, expired_batches = self._build_expiry_metrics_and_batches(
            store_id=scoped_store_id,
            reference_date=biz_today,
            threshold_days=expiry_days,
        )
        urgent_batches = [
            to_batch_response(b, reference_date=biz_today, threshold_days=expiry_days)
            for b in (expired_batches[:3] + near_batches[:4])
        ][:6]

        recent_movements = [
            AdminRecentMovementItem(**m)
            for m in self._repo.list_recent_stock_movements(store_id=scoped_store_id, limit=8)
        ]
        pending_ocr_count = self._repo.count_pending_ocr_documents(store_id=scoped_store_id)
        open_stock_counts_count = self._repo.count_open_stock_counts(store_id=scoped_store_id)
        active_shifts = [
            AdminActiveShiftItem(**sh)
            for sh in self._repo.list_open_shifts_summary(store_id=scoped_store_id)
        ]
        alert_agg = self._repo.aggregate_actor_notifications_summary(
            store_id=scoped_store_id,
            recipient_user_id=actor.user_id,
        )

        action_tasks: list[AdminActionTask] = []
        if expiry_metrics.expired_batches_count > 0:
            action_tasks.append(
                AdminActionTask(
                    id="expired_batches",
                    severity="critical",
                    title=f"{expiry_metrics.expired_batches_count} batch sudah kedaluwarsa",
                    description="Periksa fisik batch kedaluwarsa dan catat pemusnahan / waste.",
                    href="/inventory",
                    count=expiry_metrics.expired_batches_count,
                )
            )
        if expiry_metrics.near_expiry_batches_count > 0:
            action_tasks.append(
                AdminActionTask(
                    id="near_expiry",
                    severity="warning",
                    title=f"{expiry_metrics.near_expiry_batches_count} batch mendekati kedaluwarsa",
                    description="Prioritaskan pemakaian batch sesuai urutan FEFO.",
                    href="/inventory",
                    count=expiry_metrics.near_expiry_batches_count,
                )
            )
        if inv_metrics.low_stock_products_count > 0 or inv_metrics.out_of_stock_products_count > 0:
            low_total = inv_metrics.low_stock_products_count
            action_tasks.append(
                AdminActionTask(
                    id="low_stock",
                    severity="warning",
                    title=f"{low_total} produk stok menipis / habis",
                    description="Cek stok bahan baku & siapkan nota belanja atau stok ulang.",
                    href="/inventory",
                    count=low_total,
                )
            )
        if pending_ocr_count > 0:
            action_tasks.append(
                AdminActionTask(
                    id="pending_ocr",
                    severity="info",
                    title=f"{pending_ocr_count} nota menunggu verifikasi",
                    description="Periksa hasil ekstraksi OCR dan cocokkan produk pemasok.",
                    href="/ocr",
                    count=pending_ocr_count,
                )
            )
        if inv_metrics.pending_inspection_units > 0:
            action_tasks.append(
                AdminActionTask(
                    id="pending_inspection",
                    severity="warning",
                    title="Ada stok menunggu inspeksi tanggal kedaluwarsa",
                    description=(
                        "Periksa label fisik batch yang belum memiliki tanggal kedaluwarsa."
                    ),
                    href="/inventory",
                    count=inv_metrics.pending_inspection_units,
                )
            )
        if open_stock_counts_count > 0:
            action_tasks.append(
                AdminActionTask(
                    id="open_opname",
                    severity="info",
                    title=f"{open_stock_counts_count} sesi stock opname terbuka",
                    description="Lengkapi input stok fisik harian untuk peninjauan.",
                    href="/inventory",
                    count=open_stock_counts_count,
                )
            )

        return AdminDashboardOverviewResponse(
            store_id=scoped_store_id,
            store_name=store_name,
            timezone=tz_name,
            as_of_date=biz_today,
            generated_at=datetime.now(UTC),
            transactions=tx_summary,
            inventory=inv_metrics,
            expiry=expiry_metrics,
            urgent_expiry_batches=urgent_batches,
            recent_movements=recent_movements,
            pending_ocr_count=pending_ocr_count,
            open_stock_counts_count=open_stock_counts_count,
            active_shifts=active_shifts,
            alerts=DashboardActionableAlertsSummary(**alert_agg),
            action_tasks=action_tasks,
        )

    def get_cashier_overview(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
    ) -> CashierDashboardOverviewResponse:
        """Return lightweight shift & own-transaction dashboard for Cashiers."""
        if not actor.has_permission(Permission.POS_ACCESS):
            raise ForbiddenError("Insufficient permissions to access the cashier dashboard.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        store = self._repo.get_store_by_id(scoped_store_id)
        store_name = store.name if store is not None else "Toko Kulakan"
        tz_name, _, _ = self._get_store_config(scoped_store_id)
        biz_today = as_of_date or get_business_today(tz_name)
        _, _, start_utc, end_utc = resolve_dashboard_period(
            preset=DashboardPeriodPreset.TODAY,
            timezone_name=tz_name,
            as_of_date=biz_today,
        )

        open_shift = self._repo.get_cashier_open_shift_summary(
            store_id=scoped_store_id,
            cashier_id=actor.user_id,
        )
        today_dict, unfinished_sales, recent_sales = self._repo.list_cashier_sales_in_period(
            store_id=scoped_store_id,
            cashier_id=actor.user_id,
            start_utc=start_utc,
            end_utc=end_utc,
            limit=8,
        )

        def _to_recent_item(sale_obj: object) -> CashierRecentSaleItem:
            from app.db.models.sale import Sale

            assert isinstance(sale_obj, Sale)
            return CashierRecentSaleItem(
                id=sale_obj.id,
                transaction_number=sale_obj.transaction_number,
                status=sale_obj.status,
                payment_method=sale_obj.payment_method,
                grand_total=Decimal(sale_obj.grand_total).quantize(Decimal("0.01")),
                currency=sale_obj.currency,
                item_count=len(sale_obj.items),
                transaction_date=sale_obj.transaction_date,
            )

        return CashierDashboardOverviewResponse(
            store_id=scoped_store_id,
            store_name=store_name,
            cashier_id=actor.user_id,
            cashier_name=actor.full_name,
            timezone=tz_name,
            currency="IDR",
            as_of_date=biz_today,
            generated_at=datetime.now(UTC),
            active_shift=CashierActiveShiftSummary(**open_shift) if open_shift else None,
            today_summary=CashierTodaySummary(**today_dict),
            unfinished_sales=[_to_recent_item(s) for s in unfinished_sales],
            recent_sales=[_to_recent_item(s) for s in recent_sales],
        )
