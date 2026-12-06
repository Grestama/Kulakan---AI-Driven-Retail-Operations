"""Centralized Financial Business Intelligence & Drill-Down Engine (Subphase 2 & 8).

Strict accounting & integrity guarantees:
- Reuses canonical Phase 11 money quantization, UTC boundary resolution (Asia/Jakarta
  default), and consignment agreement parsers (`parse_consignment_terms`,
  `compute_consignment_line_share`).
- NEVER counts draft, awaiting_confirmation, awaiting_payment, pending, failed, expired,
  cancelled, or status-mismatched sales inside realized revenue KPIs.
- NEVER mixes supplier consignment entitlement into operating expenses or store-owned COGS.
- Unfiltered KPI totals match `FinancialCalculationEngine.compute()` cent-for-cent.
- Read-only; zero mutations except audit event logging when exporting analytics reports.
"""

from __future__ import annotations

import calendar
import csv
import io
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import AuthContext, assert_store_parameter_matches_scope
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc
from app.db.models.financial import (
    Expense,
    FinancialReport,
    SupplierSettlementStatement,
)
from app.db.models.payment import Payment
from app.db.models.product import Product
from app.db.models.sale import Sale
from app.db.models.stock_movement import StockMovement
from app.db.models.supplier import Supplier
from app.modules.audit.service import AuditService
from app.modules.financial.analytics_schemas import (
    ActiveFiltersInfo,
    AnalyticsFilterOptions,
    AnalyticsGranularity,
    AnalyticsPeriodMode,
    CategoryDistributionRow,
    ConsignmentAnalyticsSection,
    ConsignmentTrendPoint,
    ExpenseAnalyticsSection,
    ExpenseCategoryComparisonRow,
    ExpenseTrendPoint,
    FilterProductOption,
    FilterSupplierOption,
    FinancialAnalyticsResponse,
    InputSourceFilter,
    KpiDeltaResponse,
    PaymentAnalyticsSection,
    PaymentMethodAnalyticsRow,
    PaymentStatusAnalyticsRow,
    PeriodWindowInfo,
    ProductAnalyticsRow,
    ProductSortMetric,
    ProfitabilitySection,
    SalesTrendPoint,
    StockSourceFilter,
    SupplierAnalyticsRow,
    TransactionDrilldownItemRow,
    TransactionDrilldownListResponse,
    TransactionDrilldownRow,
    WaterfallStep,
)
from app.modules.financial.calculation_engine import (
    MAX_REPORT_PERIOD_DAYS,
    resolve_period_utc_bounds,
)
from app.modules.financial.consignment_rules import (
    compute_consignment_line_share,
    parse_consignment_terms,
    quantize_money,
)
from app.modules.financial.enums import (
    COGSCompletenessStatus,
    ExpenseCategory,
    FinancialReportStatus,
    ReportExportFormat,
)
from app.modules.financial.exceptions import InvalidFinancialDataError
from app.modules.financial.export_service import (
    _build_pdf_document,
    _format_idr,
    _safe_csv_cell,
)
from app.modules.financial.repository import FinancialRepository
from app.modules.financial.schemas import DataQualityWarning
from app.modules.financial.serializers import OPERATIONAL_REPORT_DISCLAIMER
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    get_business_today,
    resolve_timezone,
)
from app.modules.payments.enums import PaymentStatus, ReconciliationStatus
from app.shared.exceptions.base import ForbiddenError

_PCT_QUANT = Decimal("0.01")
_HUNDRED = Decimal("100")

_MONTH_SHORT_ID = [
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Mei",
    "Jun",
    "Jul",
    "Agu",
    "Sep",
    "Okt",
    "Nov",
    "Des",
]
_MONTH_FULL_ID = [
    "",
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
]
_WEEKDAY_SHORT_ID = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]

EXPENSE_CATEGORY_LABELS: dict[str, str] = {
    ExpenseCategory.UTILITIES.value: "Listrik / Air / Internet",
    ExpenseCategory.PACKAGING.value: "Kemasan & Kantong",
    ExpenseCategory.SUPPLIES.value: "Perlengkapan Toko",
    ExpenseCategory.RENT.value: "Sewa Tempat",
    ExpenseCategory.TRANSPORT.value: "Transportasi & Kirim",
    ExpenseCategory.LABOR.value: "Tenaga Kerja",
    ExpenseCategory.MAINTENANCE.value: "Perawatan & Perbaikan",
    ExpenseCategory.MARKETING.value: "Promosi & Pemasaran",
    ExpenseCategory.STORE_PURCHASE.value: "Pembelian Stok Toko",
    ExpenseCategory.OTHER.value: "Lain-lain",
}

PAYMENT_METHOD_LABELS: dict[str, str] = {
    "cash": "Tunai",
    "qris": "QRIS Dinamis",
    "bank_transfer": "Transfer Bank",
    "e_wallet": "Dompet Digital",
    "card": "Kartu Debit/Kredit",
    "unrecorded": "Belum Tercatat",
}

PAYMENT_STATUS_LABELS: dict[str, str] = {
    "paid": "Lunas Terverifikasi",
    "pending": "Menunggu Pembayaran",
    "reconciliation_required": "Perlu Rekonsiliasi",
    "failed": "Gagal",
    "expired": "Kedaluwarsa",
    "cancelled": "Dibatalkan",
}


def _q_pct(val: Decimal) -> Decimal:
    return val.quantize(_PCT_QUANT, rounding=ROUND_HALF_UP)


def _safe_pct(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    if denominator == Decimal("0.00") or denominator == 0:
        return None
    return _q_pct((numerator / denominator) * _HUNDRED)


def _format_method_label(method: str) -> str:
    low = (method or "unrecorded").lower()
    return PAYMENT_METHOD_LABELS.get(low, low.replace("_", " ").title())


def _is_cash_method(method: str) -> bool:
    return (method or "").lower() == "cash"


def _add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    return divmod(total, 12)[0], divmod(total, 12)[1] + 1


def _format_date_id(d: date) -> str:
    return f"{d.day:02d} {_MONTH_SHORT_ID[d.month]} {d.year}"


def resolve_analytics_period(
    *,
    mode: AnalyticsPeriodMode,
    anchor_date: date,
    period_start: date | None = None,
    period_end: date | None = None,
    monthly_granularity: Literal["day", "week"] = "day",
    compare: bool = True,
) -> PeriodWindowInfo:
    """Resolve current and equal-duration previous reporting windows in business timezone."""
    if mode == AnalyticsPeriodMode.DAILY:
        cur_start = anchor_date
        cur_end = anchor_date
        gran = AnalyticsGranularity.HOUR
        label = _format_date_id(cur_start)
        prev_start = cur_start - timedelta(days=1)
        prev_end = prev_start
        prev_label = _format_date_id(prev_start)
    elif mode == AnalyticsPeriodMode.WEEKLY:
        cur_start = anchor_date - timedelta(days=anchor_date.weekday())  # Monday
        cur_end = cur_start + timedelta(days=6)  # Sunday
        gran = AnalyticsGranularity.DAY
        label = f"{_format_date_id(cur_start)} – {_format_date_id(cur_end)}"
        prev_start = cur_start - timedelta(days=7)
        prev_end = cur_end - timedelta(days=7)
        prev_label = f"{_format_date_id(prev_start)} – {_format_date_id(prev_end)}"
    elif mode == AnalyticsPeriodMode.MONTHLY:
        last_day = calendar.monthrange(anchor_date.year, anchor_date.month)[1]
        cur_start = date(anchor_date.year, anchor_date.month, 1)
        cur_end = date(anchor_date.year, anchor_date.month, last_day)
        gran = (
            AnalyticsGranularity.WEEK if monthly_granularity == "week" else AnalyticsGranularity.DAY
        )
        label = f"{_MONTH_FULL_ID[cur_start.month]} {cur_start.year}"
        py, pm = _add_months(cur_start.year, cur_start.month, -1)
        prev_last = calendar.monthrange(py, pm)[1]
        prev_start = date(py, pm, 1)
        prev_end = date(py, pm, prev_last)
        prev_label = f"{_MONTH_FULL_ID[pm]} {py}"
    elif mode == AnalyticsPeriodMode.YEARLY:
        cur_start = date(anchor_date.year, 1, 1)
        cur_end = date(anchor_date.year, 12, 31)
        gran = AnalyticsGranularity.MONTH
        label = f"Tahun {anchor_date.year}"
        prev_start = date(anchor_date.year - 1, 1, 1)
        prev_end = date(anchor_date.year - 1, 12, 31)
        prev_label = f"Tahun {anchor_date.year - 1}"
    else:
        if period_start is None or period_end is None:
            raise InvalidFinancialDataError(
                "Mode periode kustom memerlukan period_start dan period_end."
            )
        if period_end < period_start:
            raise InvalidFinancialDataError("period_end tidak boleh lebih awal dari period_start.")
        span_days = (period_end - period_start).days + 1
        if span_days > MAX_REPORT_PERIOD_DAYS:
            raise InvalidFinancialDataError(
                f"Rentang periode maksimal adalah {MAX_REPORT_PERIOD_DAYS} hari."
            )
        cur_start = period_start
        cur_end = period_end
        if span_days == 1:
            gran = AnalyticsGranularity.HOUR
        elif span_days <= 45:
            gran = AnalyticsGranularity.DAY
        elif span_days <= 120:
            gran = AnalyticsGranularity.WEEK
        else:
            gran = AnalyticsGranularity.MONTH
        label = (
            _format_date_id(cur_start)
            if cur_start == cur_end
            else f"{_format_date_id(cur_start)} – {_format_date_id(cur_end)}"
        )
        prev_end = cur_start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=span_days - 1)
        prev_label = (
            _format_date_id(prev_start)
            if prev_start == prev_end
            else f"{_format_date_id(prev_start)} – {_format_date_id(prev_end)}"
        )

    return PeriodWindowInfo(
        mode=mode,
        granularity=gran,
        period_start=cur_start,
        period_end=cur_end,
        label=label,
        compare_enabled=compare,
        previous_period_start=prev_start if compare else None,
        previous_period_end=prev_end if compare else None,
        previous_label=prev_label if compare else None,
    )


def _generate_buckets(
    period_start: date,
    period_end: date,
    granularity: AnalyticsGranularity,
    mode: AnalyticsPeriodMode,
) -> list[tuple[str, str, str]]:
    """Return ordered list of `(bucket_key, short_label, full_label)` for continuous charts."""
    buckets: list[tuple[str, str, str]] = []
    if granularity == AnalyticsGranularity.HOUR:
        for h in range(24):
            key = f"{period_start.isoformat()}T{h:02d}"
            short = f"{h:02d}:00"
            full = f"{_format_date_id(period_start)} · {h:02d}:00–{h:02d}:59"
            buckets.append((key, short, full))
        return buckets

    if granularity == AnalyticsGranularity.DAY:
        cur = period_start
        while cur <= period_end:
            key = cur.isoformat()
            if mode == AnalyticsPeriodMode.WEEKLY:
                short = f"{_WEEKDAY_SHORT_ID[cur.weekday()]} {cur.day:02d}"
            elif mode == AnalyticsPeriodMode.MONTHLY:
                short = f"{cur.day:02d}"
            else:
                short = f"{cur.day:02d} {_MONTH_SHORT_ID[cur.month]}"
            full = f"{_WEEKDAY_SHORT_ID[cur.weekday()]}, {_format_date_id(cur)}"
            buckets.append((key, short, full))
            cur += timedelta(days=1)
        return buckets

    if granularity == AnalyticsGranularity.WEEK:
        cur = period_start
        week_idx = 1
        while cur <= period_end:
            wk_end = min(period_end, cur + timedelta(days=6))
            key = f"W{cur.isoformat()}"
            short = (
                f"M{week_idx}"
                if mode == AnalyticsPeriodMode.MONTHLY
                else f"{cur.day:02d}/{cur.month:02d}"
            )
            full = f"Minggu {week_idx} ({_format_date_id(cur)} – {_format_date_id(wk_end)})"
            buckets.append((key, short, full))
            cur = wk_end + timedelta(days=1)
            week_idx += 1
        return buckets

    # MONTH
    y, m = period_start.year, period_start.month
    while (y, m) <= (period_end.year, period_end.month):
        key = f"{y:04d}-{m:02d}"
        short = _MONTH_SHORT_ID[m]
        full = f"{_MONTH_FULL_ID[m]} {y}"
        buckets.append((key, short, full))
        y, m = _add_months(y, m, 1)
    return buckets


def _bucket_key_for_date(
    d: date,
    period_start: date,
    granularity: AnalyticsGranularity,
    hour: int = 0,
) -> str:
    if granularity == AnalyticsGranularity.HOUR:
        return f"{d.isoformat()}T{hour:02d}"
    if granularity == AnalyticsGranularity.DAY:
        return d.isoformat()
    if granularity == AnalyticsGranularity.WEEK:
        offset_days = max(0, (d - period_start).days)
        wk_start = period_start + timedelta(days=(offset_days // 7) * 7)
        return f"W{wk_start.isoformat()}"
    return f"{d.year:04d}-{d.month:02d}"


def _build_kpi_delta(
    *,
    key: str,
    label: str,
    value: Decimal | None,
    previous_value: Decimal | None,
    compare_enabled: bool,
    is_higher_better: bool,
    unit: Literal["currency", "count", "percent"],
    definition: str,
) -> KpiDeltaResponse:
    if not compare_enabled or value is None or previous_value is None:
        return KpiDeltaResponse(
            key=key,
            label=label,
            value=value,
            previous_value=previous_value if compare_enabled else None,
            change_amount=None,
            change_pct=None,
            direction="unavailable",
            sentiment="neutral",
            is_higher_better=is_higher_better,
            unit=unit,
            definition=definition,
        )

    diff = quantize_money(value - previous_value) if unit != "count" else value - previous_value
    pct = _safe_pct(value - previous_value, abs(previous_value)) if previous_value != 0 else None
    if diff > 0:
        direction: Literal["up", "down", "flat", "unavailable"] = "up"
        sentiment: Literal["positive", "negative", "neutral"] = (
            "positive" if is_higher_better else "negative"
        )
    elif diff < 0:
        direction = "down"
        sentiment = "negative" if is_higher_better else "positive"
    else:
        direction = "flat"
        sentiment = "neutral"

    return KpiDeltaResponse(
        key=key,
        label=label,
        value=value,
        previous_value=previous_value,
        change_amount=diff,
        change_pct=pct,
        direction=direction,
        sentiment=sentiment,
        is_higher_better=is_higher_better,
        unit=unit,
        definition=definition,
    )


@dataclass
class _SupplierAgg:
    supplier_id: uuid.UUID
    supplier_code: str | None
    supplier_name: str
    units_sold: int = 0
    units_returned: int = 0
    units_damaged: int = 0
    gross_sales: Decimal = Decimal("0.00")
    discount_adjustment: Decimal = Decimal("0.00")
    return_damage_adjustment: Decimal = Decimal("0.00")
    net_sales: Decimal = Decimal("0.00")
    supplier_entitlement: Decimal = Decimal("0.00")
    store_commission: Decimal = Decimal("0.00")
    has_unresolved_terms: bool = False
    schemes: set[str] = field(default_factory=set)


@dataclass
class _WindowComputed:
    period_start: date
    period_end: date
    granularity: AnalyticsGranularity
    buckets: list[tuple[str, str, str]]
    verified_transaction_count: int
    excluded_unverified_transaction_count: int
    total_units_sold: int
    gross_sales: Decimal
    discount_total: Decimal
    returns_adjustment_total: Decimal
    net_sales: Decimal
    aov: Decimal | None
    store_owned_net_sales: Decimal
    consignment_net_sales: Decimal
    store_owned_cogs: Decimal
    store_owned_gross_margin: Decimal
    supplier_entitlement_total: Decimal
    store_consignment_commission: Decimal
    gross_profit: Decimal
    gross_profit_margin_pct: Decimal | None
    total_operating_expenses: Decimal
    expense_count: int
    estimated_net_profit: Decimal
    estimated_net_profit_margin_pct: Decimal | None
    cogs_completeness_status: COGSCompletenessStatus
    missing_cost_units_count: int
    cash_received: Decimal
    digital_received: Decimal
    total_verified_received: Decimal
    payment_method_map: dict[str, list[Any]]
    sales_bucket_map: dict[str, dict[str, Any]]
    expense_bucket_map: dict[str, dict[str, Any]]
    expenses_by_category: dict[str, dict[str, Any]]
    consign_bucket_map: dict[str, dict[str, Any]]
    product_map: dict[uuid.UUID, dict[str, Any]]
    category_map: dict[str, dict[str, Any]]
    supplier_map: dict[uuid.UUID, _SupplierAgg]
    has_unresolved_issues: bool
    warnings: list[DataQualityWarning]
    tx_rows: list[TransactionDrilldownRow]


class FinancialAnalyticsService:
    """Computes live interactive Financial BI metrics, drill-downs, and filtered exports."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = FinancialRepository(session)
        self._audit = AuditService(session)

    def _compute_window(
        self,
        *,
        store_id: uuid.UUID,
        tz_name: str,
        period_start: date,
        period_end: date,
        mode: AnalyticsPeriodMode,
        granularity: AnalyticsGranularity,
        category: str | None = None,
        product_id: uuid.UUID | None = None,
        payment_method: str | None = None,
        input_source: InputSourceFilter | None = None,
        stock_source: StockSourceFilter | None = None,
        supplier_id: uuid.UUID | None = None,
        collect_tx_rows: bool = False,
    ) -> _WindowComputed:
        tz = resolve_timezone(tz_name)
        start_utc, end_utc = resolve_period_utc_bounds(
            period_start=period_start,
            period_end=period_end,
            timezone_name=tz_name,
        )
        buckets = _generate_buckets(period_start, period_end, granularity, mode)

        sales_bucket_map: dict[str, dict[str, Any]] = {
            bk: {
                "gross_sales": Decimal("0.00"),
                "net_sales": Decimal("0.00"),
                "discount_total": Decimal("0.00"),
                "returns_adjustment": Decimal("0.00"),
                "transaction_count": 0,
                "units_sold": 0,
            }
            for bk, _, _ in buckets
        }
        expense_bucket_map: dict[str, dict[str, Any]] = {
            bk: {"amount": Decimal("0.00"), "expense_count": 0} for bk, _, _ in buckets
        }
        consign_bucket_map: dict[str, dict[str, Any]] = {
            bk: {
                "consignment_net_sales": Decimal("0.00"),
                "supplier_entitlement": Decimal("0.00"),
                "store_commission": Decimal("0.00"),
                "units_sold": 0,
            }
            for bk, _, _ in buckets
        }

        norm_category = category.strip().lower() if category and category.strip() else None
        norm_pm = (
            payment_method.strip().lower() if payment_method and payment_method.strip() else None
        )
        item_level_filtered = any(
            x is not None for x in (norm_category, product_id, stock_source, supplier_id)
        )

        candidate_paid_sales = self._repo.list_paid_sales_by_paid_at_window(
            store_id=store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        non_paid_sales = self._repo.list_non_paid_sales_in_utc_window(
            store_id=store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        all_sale_ids = list(
            dict.fromkeys(
                [*(s.id for s in candidate_paid_sales), *(sid for sid, _ in non_paid_sales)]
            )
        )
        payments_map: dict[uuid.UUID, Payment] = self._repo.get_payments_by_sale_ids(all_sale_ids)

        warnings: list[DataQualityWarning] = []
        has_unresolved = False
        excluded_unverified_count = len(non_paid_sales)

        verified_sales: list[Sale] = []
        for sale in candidate_paid_sales:
            pay = payments_map.get(sale.id)
            if pay is not None and pay.status != PaymentStatus.PAID.value:
                excluded_unverified_count += 1
                has_unresolved = True
                warnings.append(
                    DataQualityWarning(
                        code="PAYMENT_STATUS_MISMATCH",
                        severity="blocking",
                        message=(
                            f"Transaksi {sale.transaction_number} berstatus 'paid' tetapi catatan "
                            f"pembayaran berstatus '{pay.status}'; dikecualikan dari laporan."
                        ),
                        reference_type="sale",
                        reference_id=str(sale.id),
                    )
                )
                continue
            if (
                pay is not None
                and pay.reconciliation_status
                == ReconciliationStatus.MANUAL_STOCK_RECONCILIATION_REQUIRED.value
            ):
                has_unresolved = True
                warnings.append(
                    DataQualityWarning(
                        code="MANUAL_STOCK_RECONCILIATION_REQUIRED",
                        severity="blocking",
                        message=(
                            f"Transaksi {sale.transaction_number} telah dibayar tetapi "
                            "pengurangan stok FEFO memerlukan rekonsiliasi manual."
                        ),
                        reference_type="payment",
                        reference_id=str(pay.id),
                    )
                )

            # Apply sale-level global filters
            eff_method = (
                pay.payment_method if pay is not None else (sale.payment_method or "unrecorded")
            ).lower()
            if norm_pm is not None and eff_method != norm_pm:
                continue
            if input_source is not None and sale.input_source != input_source.value:
                continue

            verified_sales.append(sale)

        for sale_id, tx_number in non_paid_sales:
            pay = payments_map.get(sale_id)
            if pay is not None and pay.status == PaymentStatus.RECONCILIATION_REQUIRED.value:
                has_unresolved = True
                warnings.append(
                    DataQualityWarning(
                        code="PAYMENT_RECONCILIATION_REQUIRED",
                        severity="warning",
                        message=(
                            f"Transaksi {tx_number or sale_id} memiliki pembayaran "
                            "yang memerlukan rekonsiliasi dan dikecualikan dari pendapatan."
                        ),
                        reference_type="payment",
                        reference_id=str(pay.id),
                    )
                )

        deduction_movements = self._repo.list_sale_deduction_movements(
            store_id=store_id,
            sale_ids=[s.id for s in verified_sales],
        )
        movements_by_sale_product: dict[tuple[str, uuid.UUID], list[StockMovement]] = defaultdict(
            list
        )
        for mv in deduction_movements:
            if mv.reference_id is not None:
                movements_by_sale_product[(mv.reference_id, mv.product_id)].append(mv)

        gross_sales = Decimal("0.00")
        discount_total = Decimal("0.00")
        returns_adjustment_total = Decimal("0.00")
        total_units_sold = 0
        verified_tx_count = 0

        store_owned_net_sales = Decimal("0.00")
        consignment_net_sales = Decimal("0.00")
        store_owned_cogs = Decimal("0.00")
        store_owned_units_sold = 0
        missing_cost_units_count = 0

        cash_received = Decimal("0.00")
        digital_received = Decimal("0.00")
        payment_method_map: dict[str, list[Any]] = defaultdict(lambda: [0, Decimal("0.00")])

        product_map: dict[uuid.UUID, dict[str, Any]] = {}
        category_map: dict[str, dict[str, Any]] = {}
        supplier_map: dict[uuid.UUID, _SupplierAgg] = {}
        tx_rows: list[TransactionDrilldownRow] = []

        for sale in verified_sales:
            assert sale.paid_at is not None
            local_dt = ensure_utc(sale.paid_at).astimezone(tz)
            biz_date = local_dt.date()
            bkey = _bucket_key_for_date(biz_date, period_start, granularity, hour=local_dt.hour)
            if bkey not in sales_bucket_map and buckets:
                bkey = buckets[-1][0]

            pay = payments_map.get(sale.id)
            eff_method = (
                pay.payment_method if pay is not None else (sale.payment_method or "unrecorded")
            ).lower()

            sale_gross_full = quantize_money(Decimal(sale.subtotal))
            sale_grand_full = quantize_money(Decimal(sale.grand_total))
            sale_discount_full = max(
                Decimal("0.00"), quantize_money(sale_gross_full - sale_grand_full)
            )
            discount_ratio = (
                (sale_discount_full / sale_gross_full)
                if sale_gross_full > Decimal("0.00") and sale_discount_full > Decimal("0.00")
                else Decimal("0.00")
            )

            matched_sale = not item_level_filtered
            sale_matched_gross = Decimal("0.00")
            sale_matched_discount = Decimal("0.00")
            sale_matched_net = Decimal("0.00")
            sale_matched_units = 0
            sale_stock_sources: set[str] = set()
            sale_supplier_names: set[str] = set()
            row_items: list[TransactionDrilldownItemRow] = []

            for item in sale.items:
                item_cat = (item.product_category_snapshot or "Lainnya").strip() or "Lainnya"
                if norm_category is not None and item_cat.lower() != norm_category:
                    continue
                if product_id is not None and item.product_id != product_id:
                    continue

                unit_price = quantize_money(Decimal(item.unit_price_snapshot))
                item_gross_full = quantize_money(Decimal(item.subtotal))
                item_discount_full = quantize_money(item_gross_full * discount_ratio)
                item_net_full = quantize_money(item_gross_full - item_discount_full)

                mvs = movements_by_sale_product.get((str(sale.id), item.product_id), [])
                allocated_qty = 0
                item_matched_qty = 0
                item_matched_gross = Decimal("0.00")
                item_matched_discount = Decimal("0.00")
                item_matched_net = Decimal("0.00")
                item_so_units = 0
                item_cn_units = 0

                for mv in mvs:
                    qty_sold = abs(mv.quantity_change)
                    if qty_sold <= 0:
                        continue
                    allocated_qty += qty_sold
                    batch = mv.batch
                    is_store_owned = batch is None or batch.source_type == "store_owned"
                    batch_source = "store_owned" if is_store_owned else "consignment"

                    if stock_source is not None and batch_source != stock_source.value:
                        continue
                    if supplier_id is not None and (
                        is_store_owned or batch is None or batch.supplier_id != supplier_id
                    ):
                        continue

                    slice_gross = quantize_money(unit_price * Decimal(qty_sold))
                    slice_discount = quantize_money(slice_gross * discount_ratio)
                    slice_net = quantize_money(slice_gross - slice_discount)

                    item_matched_qty += qty_sold
                    item_matched_gross += slice_gross
                    item_matched_discount += slice_discount
                    item_matched_net += slice_net
                    sale_stock_sources.add(batch_source)

                    if is_store_owned:
                        item_so_units += qty_sold
                        store_owned_units_sold += qty_sold
                        store_owned_net_sales += slice_net
                        if batch is not None and batch.unit_cost is not None:
                            store_owned_cogs += quantize_money(
                                Decimal(batch.unit_cost) * Decimal(qty_sold)
                            )
                        else:
                            missing_cost_units_count += qty_sold
                    else:
                        assert batch is not None
                        item_cn_units += qty_sold
                        consignment_net_sales += slice_net
                        if bkey in consign_bucket_map:
                            consign_bucket_map[bkey]["consignment_net_sales"] += slice_net
                            consign_bucket_map[bkey]["units_sold"] += qty_sold
                        if batch.supplier_id is None:
                            has_unresolved = True
                            continue
                        sup = batch.supplier
                        sup_name = sup.name if sup is not None else str(batch.supplier_id)
                        sale_supplier_names.add(sup_name)
                        if batch.supplier_id not in supplier_map:
                            supplier_map[batch.supplier_id] = _SupplierAgg(
                                supplier_id=batch.supplier_id,
                                supplier_code=sup.supplier_code if sup is not None else None,
                                supplier_name=sup_name,
                            )
                        st = supplier_map[batch.supplier_id]
                        st.units_sold += qty_sold
                        st.gross_sales += slice_gross
                        st.discount_adjustment += slice_discount
                        st.net_sales += slice_net

                        receipt = batch.consignment_receipt
                        agreement = receipt.agreement if receipt is not None else None
                        if agreement is None:
                            st.has_unresolved_terms = True
                            has_unresolved = True
                            continue
                        parsed_terms = parse_consignment_terms(agreement.terms_data)
                        share = compute_consignment_line_share(
                            terms=parsed_terms,
                            product_id=item.product_id,
                            quantity=qty_sold,
                            gross_amount=slice_gross,
                            net_amount=slice_net,
                        )
                        if not share.resolved:
                            st.has_unresolved_terms = True
                            has_unresolved = True
                        else:
                            if share.sharing_scheme:
                                st.schemes.add(share.sharing_scheme)
                            st.supplier_entitlement += share.supplier_share_amount
                            st.store_commission += share.store_commission_amount
                            if bkey in consign_bucket_map:
                                consign_bucket_map[bkey]["supplier_entitlement"] += (
                                    share.supplier_share_amount
                                )
                                consign_bucket_map[bkey]["store_commission"] += (
                                    share.store_commission_amount
                                )

                unallocated = max(0, item.quantity - allocated_qty)
                if unallocated > 0 and stock_source is None and supplier_id is None:
                    # Include unallocated units strictly when no ownership/supplier filter applies
                    rem_gross = max(
                        Decimal("0.00"), quantize_money(item_gross_full - item_matched_gross)
                    )
                    rem_disc = max(
                        Decimal("0.00"), quantize_money(item_discount_full - item_matched_discount)
                    )
                    rem_net = max(Decimal("0.00"), quantize_money(item_net_full - item_matched_net))
                    item_matched_qty += unallocated
                    item_matched_gross += rem_gross
                    item_matched_discount += rem_disc
                    item_matched_net += rem_net
                    if allocated_qty < item.quantity and not item_level_filtered:
                        has_unresolved = True

                if item_matched_qty <= 0:
                    continue

                matched_sale = True
                if not item_level_filtered:
                    # Preserve exact line amounts from `FinancialCalculationEngine`
                    eff_item_qty = item.quantity
                    eff_item_gross = item_gross_full
                    eff_item_disc = item_discount_full
                    eff_item_net = item_net_full
                else:
                    eff_item_qty = item_matched_qty
                    eff_item_gross = quantize_money(item_matched_gross)
                    eff_item_disc = quantize_money(item_matched_discount)
                    eff_item_net = quantize_money(item_matched_net)

                sale_matched_units += eff_item_qty
                sale_matched_gross += eff_item_gross
                sale_matched_discount += eff_item_disc
                sale_matched_net += eff_item_net
                total_units_sold += eff_item_qty

                if item.product_id not in product_map:
                    product_map[item.product_id] = {
                        "product_id": item.product_id,
                        "product_name": item.product_name_snapshot,
                        "category": item_cat,
                        "unit": item.unit_snapshot,
                        "units_sold": 0,
                        "store_owned_units": 0,
                        "consignment_units": 0,
                        "gross_sales": Decimal("0.00"),
                        "net_sales": Decimal("0.00"),
                        "sale_ids": set(),
                    }
                pm = product_map[item.product_id]
                pm["units_sold"] += eff_item_qty
                pm["store_owned_units"] += item_so_units
                pm["consignment_units"] += item_cn_units
                pm["gross_sales"] += eff_item_gross
                pm["net_sales"] += eff_item_net
                pm["sale_ids"].add(sale.id)

                if item_cat not in category_map:
                    category_map[item_cat] = {
                        "category": item_cat,
                        "units_sold": 0,
                        "product_ids": set(),
                        "gross_sales": Decimal("0.00"),
                        "net_sales": Decimal("0.00"),
                    }
                cm = category_map[item_cat]
                cm["units_sold"] += eff_item_qty
                cm["product_ids"].add(item.product_id)
                cm["gross_sales"] += eff_item_gross
                cm["net_sales"] += eff_item_net

                if collect_tx_rows:
                    row_items.append(
                        TransactionDrilldownItemRow(
                            product_id=item.product_id,
                            product_name=item.product_name_snapshot,
                            category=item_cat,
                            unit=item.unit_snapshot,
                            quantity=eff_item_qty,
                            unit_price=unit_price,
                            gross_amount=eff_item_gross,
                            net_amount=eff_item_net,
                            item_source=item.item_source,
                            store_owned_units=item_so_units,
                            consignment_units=item_cn_units,
                        )
                    )

            if not matched_sale:
                continue

            verified_tx_count += 1
            if not item_level_filtered:
                eff_sale_gross = sale_gross_full
                eff_sale_disc = sale_discount_full
                eff_sale_net = sale_grand_full
                eff_paid_amt = quantize_money(
                    Decimal(pay.amount) if pay is not None else sale_grand_full
                )
            else:
                eff_sale_gross = quantize_money(sale_matched_gross)
                eff_sale_disc = quantize_money(sale_matched_discount)
                eff_sale_net = quantize_money(sale_matched_net)
                eff_paid_amt = eff_sale_net

            gross_sales += eff_sale_gross
            discount_total += eff_sale_disc

            if bkey in sales_bucket_map:
                sales_bucket_map[bkey]["transaction_count"] += 1
                sales_bucket_map[bkey]["units_sold"] += sale_matched_units
                sales_bucket_map[bkey]["gross_sales"] += eff_sale_gross
                sales_bucket_map[bkey]["net_sales"] += eff_sale_net
                sales_bucket_map[bkey]["discount_total"] += eff_sale_disc

            if _is_cash_method(eff_method):
                cash_received += eff_paid_amt
            else:
                digital_received += eff_paid_amt
            payment_method_map[eff_method][0] += 1
            payment_method_map[eff_method][1] += eff_paid_amt

            if collect_tx_rows:
                tx_rows.append(
                    TransactionDrilldownRow(
                        sale_id=sale.id,
                        transaction_number=sale.transaction_number or str(sale.id)[:8],
                        timestamp=ensure_utc(sale.paid_at),
                        business_date=biz_date,
                        item_count=len(row_items),
                        total_units=sale_matched_units,
                        gross_sales=eff_sale_gross,
                        discount_amount=eff_sale_disc,
                        return_adjustment=Decimal("0.00"),
                        net_sales=eff_sale_net,
                        payment_method=eff_method,
                        payment_method_label=_format_method_label(eff_method),
                        payment_status=pay.status if pay is not None else "paid",
                        transaction_status=sale.status,
                        input_source=sale.input_source,
                        included_in_revenue=True,
                        stock_sources=sorted(sale_stock_sources),
                        supplier_names=sorted(sale_supplier_names),
                        items=row_items,
                    )
                )

        # Period return/damage adjustment movements (mirrors FinancialCalculationEngine Step 4)
        adj_movements = self._repo.list_period_adjustment_movements(
            store_id=store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        for mv in adj_movements:
            batch = mv.batch
            if batch is None or batch.source_type != "consignment" or batch.supplier_id is None:
                continue
            if stock_source == StockSourceFilter.STORE_OWNED:
                continue
            if supplier_id is not None and batch.supplier_id != supplier_id:
                continue
            if product_id is not None and mv.product_id != product_id:
                continue
            if (
                norm_category is not None
                and mv.product is not None
                and (mv.product.category or "").strip().lower() != norm_category
            ):
                continue
            if norm_pm is not None or input_source is not None:
                # Stock adjustments are not tied to a payment method or POS input source
                continue

            mv_local = ensure_utc(mv.created_at).astimezone(tz)
            mv_bkey = _bucket_key_for_date(
                mv_local.date(), period_start, granularity, hour=mv_local.hour
            )
            sup = batch.supplier
            if batch.supplier_id not in supplier_map:
                supplier_map[batch.supplier_id] = _SupplierAgg(
                    supplier_id=batch.supplier_id,
                    supplier_code=sup.supplier_code if sup is not None else None,
                    supplier_name=sup.name if sup is not None else str(batch.supplier_id),
                )
            st = supplier_map[batch.supplier_id]
            qty_abs = abs(mv.quantity_change)
            receipt = batch.consignment_receipt
            agreement = receipt.agreement if receipt is not None else None
            parsed_terms = (
                parse_consignment_terms(agreement.terms_data)
                if agreement is not None
                else parse_consignment_terms(None)
            )
            unit_ref_price = (
                quantize_money(Decimal(mv.product.sale_price))
                if mv.product is not None
                else Decimal("0.00")
            )
            ref_value = quantize_money(unit_ref_price * Decimal(qty_abs))

            if mv.movement_type == "supplier_return":
                st.units_returned += qty_abs
            elif mv.movement_type == "customer_return":
                st.units_returned += qty_abs
                if parsed_terms.return_policy == "deduct_from_sales" and parsed_terms.is_valid:
                    share = compute_consignment_line_share(
                        terms=parsed_terms,
                        product_id=mv.product_id,
                        quantity=qty_abs,
                        gross_amount=ref_value,
                        net_amount=ref_value,
                    )
                    if share.resolved:
                        returns_adjustment_total += ref_value
                        consignment_net_sales -= ref_value
                        st.return_damage_adjustment -= ref_value
                        st.net_sales -= ref_value
                        st.supplier_entitlement -= share.supplier_share_amount
                        st.store_commission -= share.store_commission_amount
                        if mv_bkey in sales_bucket_map:
                            sales_bucket_map[mv_bkey]["returns_adjustment"] += ref_value
                            sales_bucket_map[mv_bkey]["net_sales"] -= ref_value
                        if mv_bkey in consign_bucket_map:
                            consign_bucket_map[mv_bkey]["consignment_net_sales"] -= ref_value
                            consign_bucket_map[mv_bkey]["supplier_entitlement"] -= (
                                share.supplier_share_amount
                            )
                            consign_bucket_map[mv_bkey]["store_commission"] -= (
                                share.store_commission_amount
                            )
                elif parsed_terms.return_policy != "store_absorbs":
                    st.has_unresolved_terms = True
                    has_unresolved = True
            elif mv.movement_type == "damaged":
                st.units_damaged += qty_abs
                if parsed_terms.damage_policy == "store_bears_loss" and parsed_terms.is_valid:
                    share = compute_consignment_line_share(
                        terms=parsed_terms,
                        product_id=mv.product_id,
                        quantity=qty_abs,
                        gross_amount=ref_value,
                        net_amount=ref_value,
                    )
                    if share.resolved:
                        st.return_damage_adjustment += share.supplier_share_amount
                        st.supplier_entitlement += share.supplier_share_amount
                        st.store_commission -= share.supplier_share_amount
                        if mv_bkey in consign_bucket_map:
                            consign_bucket_map[mv_bkey]["supplier_entitlement"] += (
                                share.supplier_share_amount
                            )
                            consign_bucket_map[mv_bkey]["store_commission"] -= (
                                share.supplier_share_amount
                            )
                elif parsed_terms.damage_policy == "split" and parsed_terms.is_valid:
                    share = compute_consignment_line_share(
                        terms=parsed_terms,
                        product_id=mv.product_id,
                        quantity=qty_abs,
                        gross_amount=ref_value,
                        net_amount=ref_value,
                    )
                    if share.resolved:
                        half = quantize_money(share.supplier_share_amount / Decimal("2"))
                        st.return_damage_adjustment += half
                        st.supplier_entitlement += half
                        st.store_commission -= half
                        if mv_bkey in consign_bucket_map:
                            consign_bucket_map[mv_bkey]["supplier_entitlement"] += half
                            consign_bucket_map[mv_bkey]["store_commission"] -= half

        # Recorded operating expenses (FR-029 — non-voided only)
        recorded_expenses: list[Expense] = self._repo.list_recorded_expenses_in_period(
            store_id=store_id,
            period_start=period_start,
            period_end=period_end,
        )
        total_operating_expenses = Decimal("0.00")
        expenses_by_category: dict[str, dict[str, Any]] = {}
        for exp in recorded_expenses:
            amt = quantize_money(Decimal(exp.amount))
            total_operating_expenses += amt
            cat_key = str(exp.category)
            if cat_key not in expenses_by_category:
                expenses_by_category[cat_key] = {"count": 0, "amount": Decimal("0.00")}
            expenses_by_category[cat_key]["count"] += 1
            expenses_by_category[cat_key]["amount"] += amt

            exp_hour = (
                ensure_utc(exp.created_at).astimezone(tz).hour
                if granularity == AnalyticsGranularity.HOUR
                else 0
            )
            ebk = _bucket_key_for_date(exp.expense_date, period_start, granularity, hour=exp_hour)
            if ebk in expense_bucket_map:
                expense_bucket_map[ebk]["amount"] += amt
                expense_bucket_map[ebk]["expense_count"] += 1

        total_operating_expenses = quantize_money(total_operating_expenses)

        if store_owned_units_sold == 0:
            cogs_status = COGSCompletenessStatus.NOT_APPLICABLE
        elif missing_cost_units_count > 0:
            cogs_status = COGSCompletenessStatus.INCOMPLETE_MISSING_UNIT_COST
            has_unresolved = True
            warnings.append(
                DataQualityWarning(
                    code="MISSING_STORE_OWNED_UNIT_COST",
                    severity="warning",
                    message=(
                        f"{missing_cost_units_count} unit barang milik toko terjual berasal dari "
                        "batch tanpa unit_cost tercatat. COGS & laba kotor bersifat parsial."
                    ),
                )
            )
        else:
            cogs_status = COGSCompletenessStatus.COMPLETE

        gross_sales = quantize_money(gross_sales)
        discount_total = quantize_money(discount_total)
        returns_adjustment_total = quantize_money(returns_adjustment_total)
        net_sales = quantize_money(gross_sales - discount_total - returns_adjustment_total)
        aov = (
            quantize_money(net_sales / Decimal(verified_tx_count))
            if verified_tx_count > 0
            else None
        )

        store_owned_net_sales = quantize_money(store_owned_net_sales)
        consignment_net_sales = quantize_money(consignment_net_sales)
        store_owned_cogs = quantize_money(store_owned_cogs)
        store_owned_gross_margin = quantize_money(store_owned_net_sales - store_owned_cogs)

        for st in supplier_map.values():
            st.gross_sales = quantize_money(st.gross_sales)
            st.discount_adjustment = quantize_money(st.discount_adjustment)
            st.return_damage_adjustment = quantize_money(st.return_damage_adjustment)
            st.net_sales = quantize_money(st.net_sales)
            st.supplier_entitlement = quantize_money(st.supplier_entitlement)
            st.store_commission = quantize_money(st.store_commission)

        supplier_entitlement_total = quantize_money(
            sum((st.supplier_entitlement for st in supplier_map.values()), Decimal("0.00"))
        )
        store_consignment_commission = quantize_money(
            sum((st.store_commission for st in supplier_map.values()), Decimal("0.00"))
        )

        # Canonical PRD §16.7 formula (identical to FinancialCalculationEngine.compute())
        gross_profit = quantize_money(
            (store_owned_net_sales - store_owned_cogs) + store_consignment_commission
        )
        estimated_net_profit = quantize_money(gross_profit - total_operating_expenses)
        gp_margin = _safe_pct(gross_profit, net_sales)
        np_margin = _safe_pct(estimated_net_profit, net_sales)

        cash_received = quantize_money(cash_received)
        digital_received = quantize_money(digital_received)
        total_verified_received = quantize_money(cash_received + digital_received)

        return _WindowComputed(
            period_start=period_start,
            period_end=period_end,
            granularity=granularity,
            buckets=buckets,
            verified_transaction_count=verified_tx_count,
            excluded_unverified_transaction_count=excluded_unverified_count,
            total_units_sold=total_units_sold,
            gross_sales=gross_sales,
            discount_total=discount_total,
            returns_adjustment_total=returns_adjustment_total,
            net_sales=net_sales,
            aov=aov,
            store_owned_net_sales=store_owned_net_sales,
            consignment_net_sales=consignment_net_sales,
            store_owned_cogs=store_owned_cogs,
            store_owned_gross_margin=store_owned_gross_margin,
            supplier_entitlement_total=supplier_entitlement_total,
            store_consignment_commission=store_consignment_commission,
            gross_profit=gross_profit,
            gross_profit_margin_pct=gp_margin,
            total_operating_expenses=total_operating_expenses,
            expense_count=len(recorded_expenses),
            estimated_net_profit=estimated_net_profit,
            estimated_net_profit_margin_pct=np_margin,
            cogs_completeness_status=cogs_status,
            missing_cost_units_count=missing_cost_units_count,
            cash_received=cash_received,
            digital_received=digital_received,
            total_verified_received=total_verified_received,
            payment_method_map=payment_method_map,
            sales_bucket_map=sales_bucket_map,
            expense_bucket_map=expense_bucket_map,
            expenses_by_category=expenses_by_category,
            consign_bucket_map=consign_bucket_map,
            product_map=product_map,
            category_map=category_map,
            supplier_map=supplier_map,
            has_unresolved_issues=has_unresolved,
            warnings=warnings,
            tx_rows=tx_rows,
        )

    def _query_payment_statuses(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
        payment_method: str | None = None,
    ) -> dict[str, tuple[int, Decimal]]:
        effective_ts = func.coalesce(Payment.paid_at, Payment.created_at)
        filters = [
            Payment.store_id == store_id,
            effective_ts >= start_utc,
            effective_ts < end_utc,
        ]
        if payment_method and payment_method.strip():
            filters.append(func.lower(Payment.payment_method) == payment_method.strip().lower())
        stmt = (
            select(
                Payment.status,
                func.count(Payment.id),
                func.coalesce(func.sum(Payment.amount), Decimal("0.00")),
            )
            .where(*filters)
            .group_by(Payment.status)
        )
        return {
            str(status): (int(cnt), quantize_money(Decimal(str(amt))))
            for status, cnt, amt in self._session.execute(stmt).all()
        }

    def _load_filter_options_and_catalog(
        self,
        store_id: uuid.UUID,
    ) -> tuple[AnalyticsFilterOptions, list[tuple[uuid.UUID, str, str, str]]]:
        prod_rows = self._session.execute(
            select(Product.id, Product.name, Product.category, Product.unit)
            .where(Product.store_id == store_id, Product.status == "active")
            .order_by(Product.name.asc())
        ).all()
        catalog = [
            (r[0], str(r[1]), str(r[2] or "Lainnya"), str(r[3] or "unit")) for r in prod_rows
        ]
        categories = sorted({c for _, _, c, _ in catalog if c})

        sup_rows = self._session.execute(
            select(Supplier.id, Supplier.name, Supplier.supplier_code)
            .where(Supplier.store_id == store_id)
            .order_by(Supplier.name.asc())
        ).all()
        suppliers = [
            FilterSupplierOption(id=r[0], name=str(r[1]), supplier_code=r[2]) for r in sup_rows
        ]

        pm_rows = self._session.scalars(
            select(func.distinct(Payment.payment_method)).where(Payment.store_id == store_id)
        ).all()
        methods_set = {"cash", "qris"}
        for pm in pm_rows:
            if pm:
                methods_set.add(str(pm).lower())

        options = AnalyticsFilterOptions(
            categories=categories,
            products=[
                FilterProductOption(id=pid, name=name, category=cat)
                for pid, name, cat, _ in catalog
            ],
            payment_methods=sorted(methods_set),
            suppliers=suppliers,
        )
        return options, catalog

    def _load_supplier_reconciliation_statuses(
        self,
        *,
        store_id: uuid.UUID,
        period_start: date,
        period_end: date,
    ) -> tuple[dict[uuid.UUID, tuple[str, str]], dict[str, int]]:
        """Map each supplier_id to its latest non-superseded statement status overlapping period."""
        stmt = (
            select(
                SupplierSettlementStatement.supplier_id,
                SupplierSettlementStatement.status,
                SupplierSettlementStatement.statement_number,
                SupplierSettlementStatement.created_at,
            )
            .join(
                FinancialReport,
                FinancialReport.id == SupplierSettlementStatement.financial_report_id,
            )
            .where(
                SupplierSettlementStatement.store_id == store_id,
                FinancialReport.status != FinancialReportStatus.SUPERSEDED.value,
                SupplierSettlementStatement.status != "superseded",
                SupplierSettlementStatement.period_end >= period_start,
                SupplierSettlementStatement.period_start <= period_end,
            )
            .order_by(SupplierSettlementStatement.created_at.desc())
        )
        latest: dict[uuid.UUID, tuple[str, str]] = {}
        counts: dict[str, int] = defaultdict(int)
        for sup_id, status_val, stmt_num, _ in self._session.execute(stmt).all():
            s_str = str(status_val)
            counts[s_str] += 1
            if sup_id not in latest:
                latest[sup_id] = (s_str, str(stmt_num))
        return latest, dict(counts)

    def _build_waterfall(self, cur: _WindowComputed) -> list[WaterfallStep]:
        """Build accurate profitability bridge keeping supplier entitlement explicit."""
        steps: list[WaterfallStep] = []
        running = cur.net_sales
        steps.append(
            WaterfallStep(
                key="net_sales",
                label="Net Sales",
                step_type="start",
                amount=cur.net_sales,
                delta=cur.net_sales,
                running_start=Decimal("0.00"),
                running_end=running,
                note="Penjualan bersih setelah diskon & retur terverifikasi.",
            )
        )

        # Store-owned COGS deduction
        next_after_cogs = quantize_money(running - cur.store_owned_cogs)
        steps.append(
            WaterfallStep(
                key="cogs",
                label="HPP / COGS Toko",
                step_type="deduction",
                amount=cur.store_owned_cogs,
                delta=-cur.store_owned_cogs,
                running_start=running,
                running_end=next_after_cogs,
                note="Biaya pokok barang milik toko yang terjual (batch FEFO).",
            )
        )
        running = next_after_cogs

        # Supplier consignment entitlement (explicit — NOT operating expense!)
        if cur.consignment_net_sales > Decimal("0.00") or cur.supplier_entitlement_total > Decimal(
            "0.00"
        ):
            next_after_sup = quantize_money(running - cur.supplier_entitlement_total)
            steps.append(
                WaterfallStep(
                    key="supplier_entitlement",
                    label="Hak Pemasok",
                    step_type="deduction",
                    amount=cur.supplier_entitlement_total,
                    delta=-cur.supplier_entitlement_total,
                    running_start=running,
                    running_end=next_after_sup,
                    note=(
                        "Kewajiban bagi hasil konsinyasi sesuai perjanjian "
                        "(terpisah dari beban operasional)."
                    ),
                )
            )
            running = next_after_sup

        # Gross Profit subtotal
        steps.append(
            WaterfallStep(
                key="gross_profit",
                label="Laba Kotor",
                step_type="subtotal",
                amount=cur.gross_profit,
                delta=cur.gross_profit,
                running_start=Decimal("0.00"),
                running_end=cur.gross_profit,
                note="Margin barang milik toko + komisi konsinyasi toko.",
            )
        )

        # Operating expenses deduction
        next_after_exp = quantize_money(cur.gross_profit - cur.total_operating_expenses)
        steps.append(
            WaterfallStep(
                key="operating_expenses",
                label="Beban Operasional",
                step_type="deduction",
                amount=cur.total_operating_expenses,
                delta=-cur.total_operating_expenses,
                running_start=cur.gross_profit,
                running_end=next_after_exp,
                note="Total pengeluaran operasional tercatat (non-void).",
            )
        )

        # Estimated Net Profit
        steps.append(
            WaterfallStep(
                key="estimated_net_profit",
                label="Est. Laba Bersih",
                step_type="total",
                amount=cur.estimated_net_profit,
                delta=cur.estimated_net_profit,
                running_start=Decimal("0.00"),
                running_end=cur.estimated_net_profit,
                note=(
                    "Estimasi laba operasional setelah beban tercatat "
                    "(bukan laporan pajak/audit formal)."
                ),
            )
        )
        return steps

    def get_analytics(
        self,
        actor: AuthContext,
        *,
        mode: AnalyticsPeriodMode = AnalyticsPeriodMode.MONTHLY,
        anchor_date: date | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        monthly_granularity: Literal["day", "week"] = "day",
        compare: bool = True,
        category: str | None = None,
        product_id: uuid.UUID | None = None,
        payment_method: str | None = None,
        input_source: InputSourceFilter | None = None,
        stock_source: StockSourceFilter | None = None,
        supplier_id: uuid.UUID | None = None,
        tx_status: str | None = None,
        product_sort: ProductSortMetric = ProductSortMetric.QUANTITY,
        include_zero_sales: bool = True,
        top_limit: int = 8,
        store_id: uuid.UUID | None = None,
    ) -> FinancialAnalyticsResponse:
        """Assemble complete interactive Financial BI analytics for the requested window."""
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to view financial analytics.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        store = self._repo.get_store(scoped_store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        biz_today = get_business_today(tz_name)
        eff_anchor = anchor_date or biz_today

        window = resolve_analytics_period(
            mode=mode,
            anchor_date=eff_anchor,
            period_start=period_start,
            period_end=period_end,
            monthly_granularity=monthly_granularity,
            compare=compare,
        )

        filter_options, catalog = self._load_filter_options_and_catalog(scoped_store_id)
        cur = self._compute_window(
            store_id=scoped_store_id,
            tz_name=tz_name,
            period_start=window.period_start,
            period_end=window.period_end,
            mode=window.mode,
            granularity=window.granularity,
            category=category,
            product_id=product_id,
            payment_method=payment_method,
            input_source=input_source,
            stock_source=stock_source,
            supplier_id=supplier_id,
            collect_tx_rows=False,
        )

        prev: _WindowComputed | None = None
        if compare and window.previous_period_start and window.previous_period_end:
            prev = self._compute_window(
                store_id=scoped_store_id,
                tz_name=tz_name,
                period_start=window.previous_period_start,
                period_end=window.previous_period_end,
                mode=window.mode,
                granularity=window.granularity,
                category=category,
                product_id=product_id,
                payment_method=payment_method,
                input_source=input_source,
                stock_source=stock_source,
                supplier_id=supplier_id,
                collect_tx_rows=False,
            )

        # 8 Core Financial KPI Cards with honest sentiment polarity
        kpis = [
            _build_kpi_delta(
                key="gross_sales",
                label="Total Gross Sales",
                value=cur.gross_sales,
                previous_value=prev.gross_sales if prev else None,
                compare_enabled=compare,
                is_higher_better=True,
                unit="currency",
                definition=(
                    "Total nilai penjualan terverifikasi sebelum pengurangan diskon & retur."
                ),
            ),
            _build_kpi_delta(
                key="net_sales",
                label="Total Net Sales",
                value=cur.net_sales,
                previous_value=prev.net_sales if prev else None,
                compare_enabled=compare,
                is_higher_better=True,
                unit="currency",
                definition=(
                    "Penjualan bersih terverifikasi (Gross Sales − Diskon − Retur Pelanggan)."
                ),
            ),
            _build_kpi_delta(
                key="total_transactions",
                label="Total Transaksi Valid",
                value=Decimal(cur.verified_transaction_count),
                previous_value=Decimal(prev.verified_transaction_count) if prev else None,
                compare_enabled=compare,
                is_higher_better=True,
                unit="count",
                definition=(
                    "Jumlah transaksi berstatus lunas & terverifikasi "
                    "(draft/pending/gagal dikecualikan)."
                ),
            ),
            _build_kpi_delta(
                key="aov",
                label="Average Order Value (AOV)",
                value=cur.aov,
                previous_value=prev.aov if prev else None,
                compare_enabled=compare,
                is_higher_better=True,
                unit="currency",
                definition="Indikator analitik tambahan: Net Sales dibagi jumlah transaksi valid.",
            ),
            _build_kpi_delta(
                key="cogs",
                label="Total COGS (Milik Toko)",
                value=cur.store_owned_cogs,
                previous_value=prev.store_owned_cogs if prev else None,
                compare_enabled=compare,
                is_higher_better=False,
                unit="currency",
                definition=(
                    "Harga pokok penjualan barang milik toko berdasarkan batch FEFO. "
                    "Kenaikan biaya ditandai sebagai peningkatan beban."
                ),
            ),
            _build_kpi_delta(
                key="gross_profit",
                label="Gross Profit",
                value=cur.gross_profit,
                previous_value=prev.gross_profit if prev else None,
                compare_enabled=compare,
                is_higher_better=True,
                unit="currency",
                definition=(
                    "(Net Sales Milik Toko − COGS) + Komisi Konsinyasi Toko "
                    "(hak pemasok dipisahkan eksplisit)."
                ),
            ),
            _build_kpi_delta(
                key="estimated_net_profit",
                label="Estimated Net Profit",
                value=cur.estimated_net_profit,
                previous_value=prev.estimated_net_profit if prev else None,
                compare_enabled=compare,
                is_higher_better=True,
                unit="currency",
                definition=(
                    "Estimasi laba operasional: Gross Profit dikurangi "
                    "pengeluaran operasional tercatat."
                ),
            ),
            _build_kpi_delta(
                key="operating_expenses",
                label="Total Operating Expenses",
                value=cur.total_operating_expenses,
                previous_value=prev.total_operating_expenses if prev else None,
                compare_enabled=compare,
                is_higher_better=False,
                unit="currency",
                definition=(
                    "Total pengeluaran operasional berstatus tercatat (non-void). "
                    "Kenaikan pengeluaran tidak dianggap pertumbuhan positif."
                ),
            ),
        ]

        # Sales Trend aligned index-by-index against previous period
        prev_sales_list = (
            [prev.sales_bucket_map[bk] for bk, _, _ in prev.buckets] if prev is not None else []
        )
        sales_trend: list[SalesTrendPoint] = []
        for idx, (bk, short_lbl, full_lbl) in enumerate(cur.buckets):
            bdata = cur.sales_bucket_map[bk]
            pdata = prev_sales_list[idx] if idx < len(prev_sales_list) else None
            sales_trend.append(
                SalesTrendPoint(
                    bucket_key=bk,
                    label=short_lbl,
                    full_label=full_lbl,
                    gross_sales=quantize_money(bdata["gross_sales"]),
                    net_sales=quantize_money(bdata["net_sales"]),
                    discount_total=quantize_money(bdata["discount_total"]),
                    returns_adjustment=quantize_money(bdata["returns_adjustment"]),
                    transaction_count=int(bdata["transaction_count"]),
                    units_sold=int(bdata["units_sold"]),
                    prev_gross_sales=quantize_money(pdata["gross_sales"]) if pdata else None,
                    prev_net_sales=quantize_money(pdata["net_sales"]) if pdata else None,
                    prev_transaction_count=int(pdata["transaction_count"]) if pdata else None,
                )
            )

        # Product Analytics: Top, Lowest (with zero-sale active products), and Comparison
        total_prod_net = sum(
            (quantize_money(pm["net_sales"]) for pm in cur.product_map.values()),
            Decimal("0.00"),
        )
        sold_rows_raw: list[dict[str, Any]] = []
        for pm in cur.product_map.values():
            p_net = quantize_money(pm["net_sales"])
            contrib = _safe_pct(p_net, total_prod_net) or Decimal("0.00")
            sold_rows_raw.append(
                {
                    "product_id": pm["product_id"],
                    "product_name": pm["product_name"],
                    "category": pm["category"],
                    "unit": pm["unit"],
                    "units_sold": int(pm["units_sold"]),
                    "store_owned_units": int(pm["store_owned_units"]),
                    "consignment_units": int(pm["consignment_units"]),
                    "gross_sales": quantize_money(pm["gross_sales"]),
                    "net_sales": p_net,
                    "contribution_pct": contrib,
                    "transaction_count": len(pm["sale_ids"]),
                    "is_zero_sale": False,
                }
            )

        norm_cat = category.strip().lower() if category and category.strip() else None
        zero_rows_raw: list[dict[str, Any]] = []
        active_filtered_catalog_count = 0
        for pid, pname, pcat, punit in catalog:
            if norm_cat is not None and pcat.lower() != norm_cat:
                continue
            if product_id is not None and pid != product_id:
                continue
            active_filtered_catalog_count += 1
            if pid not in cur.product_map:
                zero_rows_raw.append(
                    {
                        "product_id": pid,
                        "product_name": pname,
                        "category": pcat,
                        "unit": punit,
                        "units_sold": 0,
                        "store_owned_units": 0,
                        "consignment_units": 0,
                        "gross_sales": Decimal("0.00"),
                        "net_sales": Decimal("0.00"),
                        "contribution_pct": Decimal("0.00"),
                        "transaction_count": 0,
                        "is_zero_sale": True,
                    }
                )

        if product_sort == ProductSortMetric.REVENUE:
            top_sorted = sorted(
                sold_rows_raw, key=lambda r: (-r["net_sales"], -r["units_sold"], r["product_name"])
            )
            low_pool = (
                [*sold_rows_raw, *zero_rows_raw] if include_zero_sales else list(sold_rows_raw)
            )
            low_sorted = sorted(
                low_pool, key=lambda r: (r["net_sales"], r["units_sold"], r["product_name"])
            )
        else:
            top_sorted = sorted(
                sold_rows_raw, key=lambda r: (-r["units_sold"], -r["net_sales"], r["product_name"])
            )
            low_pool = (
                [*sold_rows_raw, *zero_rows_raw] if include_zero_sales else list(sold_rows_raw)
            )
            low_sorted = sorted(
                low_pool, key=lambda r: (r["units_sold"], r["net_sales"], r["product_name"])
            )

        top_products = [
            ProductAnalyticsRow(rank=i + 1, **r) for i, r in enumerate(top_sorted[:top_limit])
        ]
        lowest_products = [
            ProductAnalyticsRow(rank=i + 1, **r) for i, r in enumerate(low_sorted[:top_limit])
        ]
        product_comparison = [
            ProductAnalyticsRow(rank=i + 1, **r) for i, r in enumerate(top_sorted[:12])
        ]

        # Category distribution
        category_distribution: list[CategoryDistributionRow] = []
        for cm in sorted(
            cur.category_map.values(),
            key=lambda x: (-quantize_money(x["net_sales"]), x["category"]),
        ):
            c_net = quantize_money(cm["net_sales"])
            category_distribution.append(
                CategoryDistributionRow(
                    category=cm["category"],
                    units_sold=int(cm["units_sold"]),
                    product_count=len(cm["product_ids"]),
                    gross_sales=quantize_money(cm["gross_sales"]),
                    net_sales=c_net,
                    contribution_pct=_safe_pct(c_net, total_prod_net) or Decimal("0.00"),
                )
            )

        # Payment Analytics (verified methods + lifecycle status separation)
        by_method: list[PaymentMethodAnalyticsRow] = []
        for method_key, (cnt, amt) in sorted(
            cur.payment_method_map.items(), key=lambda kv: (-kv[1][1], kv[0])
        ):
            q_amt = quantize_money(amt)
            by_method.append(
                PaymentMethodAnalyticsRow(
                    payment_method=method_key,
                    channel_group="cash" if _is_cash_method(method_key) else "digital",
                    label=_format_method_label(method_key),
                    transaction_count=int(cnt),
                    amount_received=q_amt,
                    share_pct=_safe_pct(q_amt, cur.total_verified_received) or Decimal("0.00"),
                )
            )

        start_utc, end_utc = resolve_period_utc_bounds(
            period_start=window.period_start,
            period_end=window.period_end,
            timezone_name=tz_name,
        )
        raw_statuses = self._query_payment_statuses(
            store_id=scoped_store_id,
            start_utc=start_utc,
            end_utc=end_utc,
            payment_method=payment_method,
        )
        status_order = [
            "paid",
            "pending",
            "reconciliation_required",
            "failed",
            "expired",
            "cancelled",
        ]
        by_status = [
            PaymentStatusAnalyticsRow(
                status=st_key,
                label=PAYMENT_STATUS_LABELS.get(st_key, st_key),
                count=raw_statuses.get(st_key, (0, Decimal("0.00")))[0],
                amount=raw_statuses.get(st_key, (0, Decimal("0.00")))[1],
                included_in_revenue=(st_key == "paid"),
            )
            for st_key in status_order
        ]
        payments_section = PaymentAnalyticsSection(
            cash_received=cur.cash_received,
            digital_received=cur.digital_received,
            total_verified_received=cur.total_verified_received,
            verified_count=cur.verified_transaction_count,
            pending_count=raw_statuses.get("pending", (0, Decimal("0.00")))[0],
            pending_amount=raw_statuses.get("pending", (0, Decimal("0.00")))[1],
            failed_count=raw_statuses.get("failed", (0, Decimal("0.00")))[0],
            failed_amount=raw_statuses.get("failed", (0, Decimal("0.00")))[1],
            expired_count=raw_statuses.get("expired", (0, Decimal("0.00")))[0],
            expired_amount=raw_statuses.get("expired", (0, Decimal("0.00")))[1],
            cancelled_count=raw_statuses.get("cancelled", (0, Decimal("0.00")))[0],
            cancelled_amount=raw_statuses.get("cancelled", (0, Decimal("0.00")))[1],
            reconciliation_required_count=raw_statuses.get(
                "reconciliation_required", (0, Decimal("0.00"))
            )[0],
            reconciliation_required_amount=raw_statuses.get(
                "reconciliation_required", (0, Decimal("0.00"))
            )[1],
            by_method=by_method,
            by_status=by_status,
        )

        # Expense Analytics (trend + category comparison)
        prev_exp_list = (
            [prev.expense_bucket_map[bk] for bk, _, _ in prev.buckets] if prev is not None else []
        )
        expense_trend: list[ExpenseTrendPoint] = []
        for idx, (bk, short_lbl, full_lbl) in enumerate(cur.buckets):
            ed = cur.expense_bucket_map[bk]
            ped = prev_exp_list[idx] if idx < len(prev_exp_list) else None
            expense_trend.append(
                ExpenseTrendPoint(
                    bucket_key=bk,
                    label=short_lbl,
                    full_label=full_lbl,
                    amount=quantize_money(ed["amount"]),
                    expense_count=int(ed["expense_count"]),
                    prev_amount=quantize_money(ped["amount"]) if ped else None,
                )
            )

        all_exp_cats = sorted(
            set(cur.expenses_by_category.keys())
            | (set(prev.expenses_by_category.keys()) if prev else set())
        )
        exp_cat_rows: list[ExpenseCategoryComparisonRow] = []
        for ck in all_exp_cats:
            c_info = cur.expenses_by_category.get(ck, {"count": 0, "amount": Decimal("0.00")})
            c_amt = quantize_money(c_info["amount"])
            p_amt = (
                quantize_money(
                    prev.expenses_by_category.get(ck, {"amount": Decimal("0.00")})["amount"]
                )
                if prev is not None
                else None
            )
            chg = quantize_money(c_amt - p_amt) if p_amt is not None else None
            chg_pct = (
                _safe_pct(c_amt - p_amt, abs(p_amt))
                if p_amt is not None and p_amt > Decimal("0.00")
                else None
            )
            exp_cat_rows.append(
                ExpenseCategoryComparisonRow(
                    category=ck,
                    label=EXPENSE_CATEGORY_LABELS.get(ck, ck.replace("_", " ").title()),
                    expense_count=int(c_info["count"]),
                    amount=c_amt,
                    share_pct=_safe_pct(c_amt, cur.total_operating_expenses) or Decimal("0.00"),
                    previous_amount=p_amt,
                    change_amount=chg,
                    change_pct=chg_pct,
                )
            )
        exp_cat_rows.sort(key=lambda r: (-r.amount, r.category))
        top_exp = exp_cat_rows[0] if exp_cat_rows and exp_cat_rows[0].amount > 0 else None
        prev_exp_total = prev.total_operating_expenses if prev is not None else None
        exp_chg = (
            quantize_money(cur.total_operating_expenses - prev_exp_total)
            if prev_exp_total is not None
            else None
        )
        exp_chg_pct = (
            _safe_pct(cur.total_operating_expenses - prev_exp_total, abs(prev_exp_total))
            if prev_exp_total is not None and prev_exp_total > Decimal("0.00")
            else None
        )
        expenses_section = ExpenseAnalyticsSection(
            total_expenses=cur.total_operating_expenses,
            previous_total_expenses=prev_exp_total,
            change_amount=exp_chg,
            change_pct=exp_chg_pct,
            expense_count=cur.expense_count,
            top_category=top_exp.category if top_exp else None,
            top_category_label=top_exp.label if top_exp else None,
            top_category_amount=top_exp.amount if top_exp else None,
            trend=expense_trend,
            by_category=exp_cat_rows,
        )

        # Profitability waterfall
        profitability_section = ProfitabilitySection(
            gross_sales=cur.gross_sales,
            discount_total=cur.discount_total,
            returns_adjustment_total=cur.returns_adjustment_total,
            net_sales=cur.net_sales,
            store_owned_net_sales=cur.store_owned_net_sales,
            consignment_net_sales=cur.consignment_net_sales,
            store_owned_cogs=cur.store_owned_cogs,
            store_owned_gross_margin=cur.store_owned_gross_margin,
            supplier_entitlement_total=cur.supplier_entitlement_total,
            store_consignment_commission=cur.store_consignment_commission,
            gross_profit=cur.gross_profit,
            gross_profit_margin_pct=cur.gross_profit_margin_pct,
            total_operating_expenses=cur.total_operating_expenses,
            estimated_net_profit=cur.estimated_net_profit,
            estimated_net_profit_margin_pct=cur.estimated_net_profit_margin_pct,
            cogs_completeness_status=cur.cogs_completeness_status,
            missing_cost_units_count=cur.missing_cost_units_count,
            waterfall=self._build_waterfall(cur),
        )

        # Consignment Analytics
        recon_by_sup, recon_counts = self._load_supplier_reconciliation_statuses(
            store_id=scoped_store_id,
            period_start=window.period_start,
            period_end=window.period_end,
        )
        sorted_sups = sorted(
            cur.supplier_map.values(),
            key=lambda s: (-s.net_sales, -s.units_sold, s.supplier_name),
        )
        supplier_rows: list[SupplierAnalyticsRow] = []
        total_consign_units = 0
        for idx, st in enumerate(sorted_sups):
            total_consign_units += st.units_sold
            rec_info = recon_by_sup.get(st.supplier_id)
            rec_status_raw = rec_info[0] if rec_info else "unreported"
            valid_rec: Literal[
                "settled", "ready_for_settlement", "disputed", "draft", "unreported"
            ] = (
                rec_status_raw  # type: ignore[assignment]
                if rec_status_raw in {"settled", "ready_for_settlement", "disputed", "draft"}
                else "unreported"
            )
            scheme_str = ", ".join(sorted(st.schemes)) if st.schemes else None
            supplier_rows.append(
                SupplierAnalyticsRow(
                    rank=idx + 1,
                    supplier_id=st.supplier_id,
                    supplier_code=st.supplier_code,
                    supplier_name=st.supplier_name,
                    units_sold=st.units_sold,
                    units_returned=st.units_returned,
                    units_damaged=st.units_damaged,
                    gross_sales=st.gross_sales,
                    discount_adjustment=st.discount_adjustment,
                    return_damage_adjustment=st.return_damage_adjustment,
                    net_sales=st.net_sales,
                    contribution_pct=_safe_pct(st.net_sales, cur.consignment_net_sales)
                    or Decimal("0.00"),
                    effective_supplier_share_pct=_safe_pct(st.supplier_entitlement, st.net_sales),
                    effective_store_share_pct=_safe_pct(st.store_commission, st.net_sales),
                    sharing_scheme=scheme_str,
                    supplier_entitlement=st.supplier_entitlement,
                    store_commission=st.store_commission,
                    has_unresolved_terms=st.has_unresolved_terms,
                    reconciliation_status=valid_rec,
                    latest_statement_number=rec_info[1] if rec_info else None,
                )
            )

        consign_trend = [
            ConsignmentTrendPoint(
                bucket_key=bk,
                label=short_lbl,
                full_label=full_lbl,
                consignment_net_sales=quantize_money(
                    cur.consign_bucket_map[bk]["consignment_net_sales"]
                ),
                supplier_entitlement=quantize_money(
                    cur.consign_bucket_map[bk]["supplier_entitlement"]
                ),
                store_commission=quantize_money(cur.consign_bucket_map[bk]["store_commission"]),
                units_sold=int(cur.consign_bucket_map[bk]["units_sold"]),
            )
            for bk, short_lbl, full_lbl in cur.buckets
        ]

        consignment_section = ConsignmentAnalyticsSection(
            total_consignment_sales=cur.consignment_net_sales,
            total_consignment_units_sold=total_consign_units,
            total_supplier_entitlement=cur.supplier_entitlement_total,
            total_store_commission=cur.store_consignment_commission,
            share_of_store_net_sales_pct=_safe_pct(cur.consignment_net_sales, cur.net_sales),
            active_suppliers_with_sales=sum(1 for s in supplier_rows if s.units_sold > 0),
            has_unresolved_terms=any(s.has_unresolved_terms for s in supplier_rows),
            settlement_status_counts=recon_counts,
            trend=consign_trend,
            suppliers=supplier_rows,
        )

        item_filtered = any(
            x is not None
            for x in (
                category.strip() if category and category.strip() else None,
                product_id,
                stock_source,
                supplier_id,
            )
        )
        active_filters = ActiveFiltersInfo(
            category=category.strip() if category and category.strip() else None,
            product_id=product_id,
            payment_method=payment_method.strip().lower()
            if payment_method and payment_method.strip()
            else None,
            input_source=input_source,
            stock_source=stock_source,
            supplier_id=supplier_id,
            tx_status=tx_status.strip().lower() if tx_status and tx_status.strip() else None,
            item_level_filtered=item_filtered,
            expenses_scope="store_level_unallocated" if item_filtered else "store_period",
        )

        return FinancialAnalyticsResponse(
            store_id=scoped_store_id,
            timezone=tz_name,
            currency="IDR",
            generated_at=datetime.now(UTC),
            period=window,
            filters=active_filters,
            filter_options=filter_options,
            verified_transaction_count=cur.verified_transaction_count,
            excluded_unverified_transaction_count=cur.excluded_unverified_transaction_count,
            total_units_sold=cur.total_units_sold,
            zero_sale_products_count=len(zero_rows_raw),
            active_catalog_products_count=active_filtered_catalog_count,
            kpis=kpis,
            gross_profit_margin_pct=cur.gross_profit_margin_pct,
            estimated_net_profit_margin_pct=cur.estimated_net_profit_margin_pct,
            prev_gross_profit_margin_pct=prev.gross_profit_margin_pct if prev else None,
            prev_estimated_net_profit_margin_pct=prev.estimated_net_profit_margin_pct
            if prev
            else None,
            sales_trend=sales_trend,
            product_sort=product_sort,
            top_products=top_products,
            lowest_products=lowest_products,
            product_comparison=product_comparison,
            category_distribution=category_distribution,
            payments=payments_section,
            expenses=expenses_section,
            profitability=profitability_section,
            consignment=consignment_section,
            has_unresolved_issues=cur.has_unresolved_issues,
            warnings=cur.warnings,
            operational_disclaimer=OPERATIONAL_REPORT_DISCLAIMER,
        )

    def list_drilldown_transactions(
        self,
        actor: AuthContext,
        *,
        mode: AnalyticsPeriodMode = AnalyticsPeriodMode.MONTHLY,
        anchor_date: date | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        monthly_granularity: Literal["day", "week"] = "day",
        bucket_key: str | None = None,
        category: str | None = None,
        product_id: uuid.UUID | None = None,
        payment_method: str | None = None,
        input_source: InputSourceFilter | None = None,
        stock_source: StockSourceFilter | None = None,
        supplier_id: uuid.UUID | None = None,
        tx_status: str | None = None,
        search: str | None = None,
        sort_by: Literal["date", "net_sales", "gross_sales", "items"] = "date",
        sort_order: Literal["asc", "desc"] = "desc",
        offset: int = 0,
        limit: int = 20,
        store_id: uuid.UUID | None = None,
    ) -> TransactionDrilldownListResponse:
        """Return paginated, searchable, sortable transactions backing the active BI view."""
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to inspect financial transactions.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        store = self._repo.get_store(scoped_store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        tz = resolve_timezone(tz_name)
        eff_anchor = anchor_date or get_business_today(tz_name)

        window = resolve_analytics_period(
            mode=mode,
            anchor_date=eff_anchor,
            period_start=period_start,
            period_end=period_end,
            monthly_granularity=monthly_granularity,
            compare=False,
        )

        norm_status = tx_status.strip().lower() if tx_status and tx_status.strip() else None
        rows: list[TransactionDrilldownRow] = []

        # Include verified paid rows unless explicitly filtered to a non-paid status
        if norm_status in (None, "", "all", "paid"):
            cur = self._compute_window(
                store_id=scoped_store_id,
                tz_name=tz_name,
                period_start=window.period_start,
                period_end=window.period_end,
                mode=window.mode,
                granularity=window.granularity,
                category=category,
                product_id=product_id,
                payment_method=payment_method,
                input_source=input_source,
                stock_source=stock_source,
                supplier_id=supplier_id,
                collect_tx_rows=True,
            )
            rows.extend(cur.tx_rows)

        # Include non-paid transactions when requested (all or specific non-paid status)
        include_non_paid = norm_status not in (None, "", "paid")
        if include_non_paid and stock_source is None and supplier_id is None:
            start_utc, end_utc = resolve_period_utc_bounds(
                period_start=window.period_start,
                period_end=window.period_end,
                timezone_name=tz_name,
            )
            filters = [
                Sale.store_id == scoped_store_id,
                Sale.status != "draft",
                Sale.status != "paid",
                Sale.transaction_date >= start_utc,
                Sale.transaction_date < end_utc,
            ]
            if norm_status and norm_status != "all":
                if norm_status == "pending":
                    filters.append(
                        or_(
                            Sale.status == "awaiting_payment",
                            Sale.status == "awaiting_confirmation",
                        )
                    )
                else:
                    filters.append(Sale.status == norm_status)
            if input_source is not None:
                filters.append(Sale.input_source == input_source.value)

            non_paid_orm = list(
                self._session.scalars(
                    select(Sale)
                    .options(selectinload(Sale.items))
                    .where(and_(*filters))
                    .order_by(Sale.transaction_date.desc())
                ).all()
            )
            np_pay_map = self._repo.get_payments_by_sale_ids([s.id for s in non_paid_orm])
            norm_cat = category.strip().lower() if category and category.strip() else None
            norm_pm = (
                payment_method.strip().lower()
                if payment_method and payment_method.strip()
                else None
            )
            for s in non_paid_orm:
                pay = np_pay_map.get(s.id)
                pm_val = (
                    pay.payment_method if pay is not None else (s.payment_method or "unrecorded")
                ).lower()
                if norm_pm is not None and pm_val != norm_pm:
                    continue
                matched_items = [
                    it
                    for it in s.items
                    if (
                        norm_cat is None or (it.product_category_snapshot or "").lower() == norm_cat
                    )
                    and (product_id is None or it.product_id == product_id)
                ]
                if (norm_cat is not None or product_id is not None) and not matched_items:
                    continue
                local_dt = ensure_utc(s.transaction_date).astimezone(tz)
                gross = quantize_money(Decimal(s.subtotal))
                grand = quantize_money(Decimal(s.grand_total))
                disc = max(Decimal("0.00"), quantize_money(gross - grand))
                rows.append(
                    TransactionDrilldownRow(
                        sale_id=s.id,
                        transaction_number=s.transaction_number or f"DRAFT-{str(s.id)[:6]}",
                        timestamp=ensure_utc(s.transaction_date),
                        business_date=local_dt.date(),
                        item_count=len(matched_items),
                        total_units=sum(it.quantity for it in matched_items),
                        gross_sales=gross,
                        discount_amount=disc,
                        return_adjustment=Decimal("0.00"),
                        net_sales=grand,
                        payment_method=pm_val,
                        payment_method_label=_format_method_label(pm_val),
                        payment_status=pay.status if pay is not None else "pending",
                        transaction_status=s.status,
                        input_source=s.input_source,
                        included_in_revenue=False,
                        stock_sources=[],
                        supplier_names=[],
                        items=[
                            TransactionDrilldownItemRow(
                                product_id=it.product_id,
                                product_name=it.product_name_snapshot,
                                category=it.product_category_snapshot or "Lainnya",
                                unit=it.unit_snapshot,
                                quantity=it.quantity,
                                unit_price=quantize_money(Decimal(it.unit_price_snapshot)),
                                gross_amount=quantize_money(Decimal(it.subtotal)),
                                net_amount=quantize_money(Decimal(it.subtotal)),
                                item_source=it.item_source,
                                store_owned_units=0,
                                consignment_units=0,
                            )
                            for it in matched_items
                        ],
                    )
                )

        # Bucket drill-down filter (when user clicks a point on Sales Trend chart)
        if bucket_key and bucket_key.strip():
            bk_target = bucket_key.strip()
            filtered_bk: list[TransactionDrilldownRow] = []
            for r in rows:
                ldt = ensure_utc(r.timestamp).astimezone(tz)
                rbk = _bucket_key_for_date(
                    ldt.date(), window.period_start, window.granularity, hour=ldt.hour
                )
                if rbk == bk_target:
                    filtered_bk.append(r)
            rows = filtered_bk

        # Free-text search on transaction_number, product name, category, or supplier name
        if search and search.strip():
            q = search.strip().lower()
            rows = [
                r
                for r in rows
                if q in r.transaction_number.lower()
                or q in r.payment_method_label.lower()
                or any(q in it.product_name.lower() or q in it.category.lower() for it in r.items)
                or any(q in sn.lower() for sn in r.supplier_names)
            ]

        verified_only = [r for r in rows if r.included_in_revenue]
        filtered_ver_net = quantize_money(
            sum((r.net_sales for r in verified_only), Decimal("0.00"))
        )
        filtered_ver_gross = quantize_money(
            sum((r.gross_sales for r in verified_only), Decimal("0.00"))
        )

        reverse = sort_order == "desc"
        if sort_by == "net_sales":
            rows.sort(key=lambda r: (r.net_sales, r.timestamp), reverse=reverse)
        elif sort_by == "gross_sales":
            rows.sort(key=lambda r: (r.gross_sales, r.timestamp), reverse=reverse)
        elif sort_by == "items":
            rows.sort(key=lambda r: (r.total_units, r.timestamp), reverse=reverse)
        else:
            rows.sort(key=lambda r: (r.timestamp, r.transaction_number), reverse=reverse)

        total = len(rows)
        page_rows = rows[offset : offset + limit]

        return TransactionDrilldownListResponse(
            period_start=window.period_start,
            period_end=window.period_end,
            timezone=tz_name,
            total=total,
            offset=offset,
            limit=limit,
            filtered_verified_net_sales=filtered_ver_net,
            filtered_verified_gross_sales=filtered_ver_gross,
            filtered_verified_count=len(verified_only),
            items=page_rows,
        )

    def export_analytics(
        self,
        actor: AuthContext,
        *,
        export_format: ReportExportFormat,
        mode: AnalyticsPeriodMode = AnalyticsPeriodMode.MONTHLY,
        anchor_date: date | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        monthly_granularity: Literal["day", "week"] = "day",
        compare: bool = True,
        category: str | None = None,
        product_id: uuid.UUID | None = None,
        payment_method: str | None = None,
        input_source: InputSourceFilter | None = None,
        stock_source: StockSourceFilter | None = None,
        supplier_id: uuid.UUID | None = None,
        product_sort: ProductSortMetric = ProductSortMetric.QUANTITY,
        store_id: uuid.UUID | None = None,
    ) -> tuple[bytes, str, str]:
        """Export the exact active filtered BI dashboard view as CSV (UTF-8 BOM) or PDF 1.4."""
        data = self.get_analytics(
            actor,
            mode=mode,
            anchor_date=anchor_date,
            period_start=period_start,
            period_end=period_end,
            monthly_granularity=monthly_granularity,
            compare=compare,
            category=category,
            product_id=product_id,
            payment_method=payment_method,
            input_source=input_source,
            stock_source=stock_source,
            supplier_id=supplier_id,
            product_sort=product_sort,
            top_limit=20,
            store_id=store_id,
        )

        filter_desc_parts: list[str] = []
        if data.filters.category:
            filter_desc_parts.append(f"Kategori={data.filters.category}")
        if data.filters.product_id:
            prod_match = next(
                (p.name for p in data.filter_options.products if p.id == data.filters.product_id),
                str(data.filters.product_id),
            )
            filter_desc_parts.append(f"Produk={prod_match}")
        if data.filters.payment_method:
            filter_desc_parts.append(f"Metode={_format_method_label(data.filters.payment_method)}")
        if data.filters.input_source:
            filter_desc_parts.append(f"Input={data.filters.input_source.value}")
        if data.filters.stock_source:
            filter_desc_parts.append(f"Sumber={data.filters.stock_source.value}")
        if data.filters.supplier_id:
            sup_match = next(
                (s.name for s in data.filter_options.suppliers if s.id == data.filters.supplier_id),
                str(data.filters.supplier_id),
            )
            filter_desc_parts.append(f"Pemasok={sup_match}")
        filter_summary = (
            ", ".join(filter_desc_parts) if filter_desc_parts else "Semua data (tanpa filter)"
        )

        p_start = data.period.period_start.isoformat()
        p_end = data.period.period_end.isoformat()
        slug = f"kulakan-analytics-{data.period.mode.value}-{p_start}-to-{p_end}"

        if export_format == ReportExportFormat.CSV:
            buf = io.StringIO()
            buf.write("\ufeff")
            w = csv.writer(buf)
            w.writerow(
                [
                    "Bagian",
                    "Indikator / Nama",
                    "Kuantitas / Info",
                    "Nilai (IDR)",
                    "Catatan / Perubahan",
                ]
            )
            w.writerow(
                [
                    "Metadata",
                    "Mode Periode",
                    data.period.mode.value,
                    "",
                    _safe_csv_cell(data.period.label),
                ]
            )
            w.writerow(
                [
                    "Metadata",
                    "Rentang Tanggal",
                    f"{data.period.period_start} s/d {data.period.period_end}",
                    "",
                    _safe_csv_cell(data.timezone),
                ]
            )
            w.writerow(["Metadata", "Filter Aktif", _safe_csv_cell(filter_summary), "", ""])
            w.writerow(
                [
                    "Disclaimer",
                    "Catatan",
                    _safe_csv_cell(data.operational_disclaimer),
                    "",
                    "",
                ]
            )

            for kpi in data.kpis:
                delta_txt = (
                    f"{'+' if (kpi.change_pct or 0) > 0 else ''}{kpi.change_pct}% vs periode lalu"
                    if kpi.change_pct is not None
                    else "-"
                )
                w.writerow(
                    [
                        "KPI",
                        _safe_csv_cell(kpi.label),
                        kpi.value if kpi.unit == "count" else "",
                        kpi.value if kpi.unit == "currency" and kpi.value is not None else "",
                        _safe_csv_cell(delta_txt),
                    ]
                )

            gp_pct_str = (
                str(data.gross_profit_margin_pct)
                if data.gross_profit_margin_pct is not None
                else "N/A"
            )
            np_pct_str = (
                str(data.estimated_net_profit_margin_pct)
                if data.estimated_net_profit_margin_pct is not None
                else "N/A"
            )
            w.writerow(["Profitabilitas", "Gross Profit Margin (%)", gp_pct_str, "", ""])
            w.writerow(["Profitabilitas", "Estimated Net Profit Margin (%)", np_pct_str, "", ""])

            for pm in data.payments.by_method:
                w.writerow(
                    [
                        "Pembayaran",
                        _safe_csv_cell(pm.label),
                        f"{pm.transaction_count} transaksi",
                        pm.amount_received,
                        f"{pm.share_pct}%",
                    ]
                )

            for ec in data.expenses.by_category:
                w.writerow(
                    [
                        "Pengeluaran",
                        _safe_csv_cell(ec.label),
                        f"{ec.expense_count} catatan",
                        ec.amount,
                        f"{ec.share_pct}%",
                    ]
                )

            for pr in data.top_products:
                w.writerow(
                    [
                        "Produk Terlaris",
                        _safe_csv_cell(f"#{pr.rank} {pr.product_name} ({pr.category})"),
                        f"{pr.units_sold} {pr.unit}",
                        pr.net_sales,
                        f"{pr.contribution_pct}%",
                    ]
                )

            for sup in data.consignment.suppliers:
                w.writerow(
                    [
                        "Konsinyasi Pemasok",
                        _safe_csv_cell(sup.supplier_name),
                        f"{sup.units_sold} unit | status={sup.reconciliation_status}",
                        sup.net_sales,
                        (
                            f"Hak Pemasok={sup.supplier_entitlement} | "
                            f"Komisi Toko={sup.store_commission}"
                        ),
                    ]
                )

            for pt in data.sales_trend:
                w.writerow(
                    [
                        "Tren Penjualan",
                        _safe_csv_cell(pt.full_label),
                        f"{pt.transaction_count} tx / {pt.units_sold} unit",
                        pt.net_sales,
                        f"Gross={pt.gross_sales} | Diskon={pt.discount_total}",
                    ]
                )

            payload_bytes = buf.getvalue().encode("utf-8")
            content_type = "text/csv; charset=utf-8"
            filename = f"{slug}.csv"
        else:
            prof = data.profitability
            mode_line = (
                f"Mode: {data.period.mode.value.upper()} | "
                f"Granularitas: {data.period.granularity.value} | TZ: {data.timezone}"
            )
            period_line = (
                f"Periode: {data.period.label} "
                f"({data.period.period_start} s/d {data.period.period_end})"
            )
            lines: list[tuple[str, bool]] = [
                ("KULAKAN - FINANCIAL INTELLIGENCE DASHBOARD REPORT", True),
                (period_line, False),
                (mode_line, False),
                (f"Filter: {filter_summary}", False),
                (f"Dibuat: {data.generated_at.strftime('%Y-%m-%d %H:%M UTC')}", False),
                ("CATATAN: " + data.operational_disclaimer, False),
                ("", False),
                ("1. RINGKASAN KPI KEUANGAN UTAMA", True),
            ]
            for kpi in data.kpis:
                val_str = (
                    "-"
                    if kpi.value is None
                    else (str(int(kpi.value)) if kpi.unit == "count" else _format_idr(kpi.value))
                )
                delta_str = (
                    f" ({'+' if (kpi.change_pct or 0) > 0 else ''}{kpi.change_pct}%)"
                    if kpi.change_pct is not None
                    else ""
                )
                lines.append((f"  - {kpi.label}: {val_str}{delta_str}", False))

            gp_lbl = (
                f"  - Gross Profit Margin: {data.gross_profit_margin_pct}%"
                if data.gross_profit_margin_pct is not None
                else "  - Gross Profit Margin: N/A"
            )
            np_lbl = (
                f"  - Est. Net Profit Margin: {data.estimated_net_profit_margin_pct}%"
                if data.estimated_net_profit_margin_pct is not None
                else "  - Est. Net Profit Margin: N/A"
            )
            excl_count = data.excluded_unverified_transaction_count
            lines.extend(
                [
                    (gp_lbl, False),
                    (np_lbl, False),
                    (f"  - Transaksi belum terverifikasi dikecualikan: {excl_count}", False),
                    ("", False),
                    ("2. STRUKTUR PROFITABILITAS (PEMISAHAN KONSINYASI)", True),
                    (f"  - Net Sales Milik Toko: {_format_idr(prof.store_owned_net_sales)}", False),
                    (f"  - Net Sales Konsinyasi: {_format_idr(prof.consignment_net_sales)}", False),
                    (f"  - COGS Milik Toko: {_format_idr(prof.store_owned_cogs)}", False),
                    (
                        f"  - Hak Pemasok: {_format_idr(prof.supplier_entitlement_total)}",
                        False,
                    ),
                    (
                        f"  - Komisi Toko: {_format_idr(prof.store_consignment_commission)}",
                        False,
                    ),
                    (f"  - Gross Profit: {_format_idr(prof.gross_profit)}", True),
                    (f"  - Beban Operasional: {_format_idr(prof.total_operating_expenses)}", False),
                    (f"  - Estimasi Laba Bersih: {_format_idr(prof.estimated_net_profit)}", True),
                    ("", False),
                    ("3. KOMPOSISI PEMBAYARAN TERVERIFIKASI", True),
                ]
            )
            if data.payments.by_method:
                for pm in data.payments.by_method:
                    pm_txt = (
                        f"  - {pm.label}: {_format_idr(pm.amount_received)} "
                        f"({pm.transaction_count} tx, {pm.share_pct}%)"
                    )
                    lines.append((pm_txt, False))
            else:
                lines.append(("  Belum ada pembayaran terverifikasi pada periode ini.", False))

            lines.extend([("", False), ("4. PENGELUARAN PER KATEGORI", True)])
            if data.expenses.by_category:
                for ec in data.expenses.by_category:
                    ec_txt = (
                        f"  - {ec.label}: {_format_idr(ec.amount)} "
                        f"({ec.expense_count} catatan, {ec.share_pct}%)"
                    )
                    lines.append((ec_txt, False))
            else:
                lines.append(("  Belum ada pengeluaran tercatat pada periode ini.", False))

            lines.append(("", False))
            lines.append(("5. PRODUK TERLARIS", True))
            if data.top_products:
                for pr in data.top_products[:10]:
                    pr_txt = (
                        f"  #{pr.rank} {pr.product_name} ({pr.category}): "
                        f"{pr.units_sold} {pr.unit} | {_format_idr(pr.net_sales)} "
                        f"({pr.contribution_pct}%)"
                    )
                    lines.append((pr_txt, False))
            else:
                lines.append(("  Belum ada penjualan produk pada periode ini.", False))

            lines.append(("", False))
            lines.append(("6. REKAP KONSINYASI & BAGI HASIL PEMASOK", True))
            if data.consignment.suppliers:
                for sup in data.consignment.suppliers:
                    sup_txt = (
                        f"  #{sup.rank} {sup.supplier_name}: "
                        f"Sales {_format_idr(sup.net_sales)} | {sup.units_sold} unit | "
                        f"Hak {_format_idr(sup.supplier_entitlement)} | "
                        f"Komisi {_format_idr(sup.store_commission)} | "
                        f"{sup.reconciliation_status}"
                    )
                    lines.append((sup_txt, False))
            else:
                lines.append(
                    (
                        "  Belum ada aktivitas penjualan konsinyasi pada periode ini.",
                        False,
                    )
                )

            payload_bytes = _build_pdf_document(lines)
            content_type = "application/pdf"
            filename = f"{slug}.pdf"

        self._audit.record_event(
            store_id=data.store_id,
            actor_id=actor.user_id,
            action="financial.analytics.exported",
            entity_type="store",
            entity_id=data.store_id,
            metadata={
                "format": export_format.value,
                "mode": data.period.mode.value,
                "period_start": data.period.period_start.isoformat(),
                "period_end": data.period.period_end.isoformat(),
                "filters": filter_summary,
                "filename": filename,
                "size_bytes": len(payload_bytes),
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        return payload_bytes, content_type, filename
