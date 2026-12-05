"""Deterministic Financial Calculation Engine (Subphases 11.3, 11.4 & 11.5).

Covers PRD FR-028 (Daily Sales Summary), FR-030 (Profit Calculation), and FR-031
(Supplier Profit-Sharing Calculation) with strict PRD §16.4 & §16.7 financial rules:
- Excludes all unverified/non-paid sales from final revenue, COGS, profit & settlements.
- Separates Gross Sales, Discounts, Returns, Net Sales, Cash/Digital Payments Received,
  Store-Owned COGS, Supplier Entitlements, Store Consignment Commission, Gross Profit,
  Operating Expenses, and Estimated Net Profit.
- Never fabricates missing unit costs or default consignment sharing percentages.
- Preserves exact per-line sale -> batch -> receipt -> agreement traceability.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.security.tokens import ensure_utc
from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.financial import Expense
from app.db.models.payment import Payment
from app.db.models.sale import Sale
from app.db.models.stock_movement import StockMovement
from app.modules.financial.consignment_rules import (
    compute_consignment_line_share,
    parse_consignment_terms,
    quantize_money,
)
from app.modules.financial.enums import COGSCompletenessStatus, SettlementLineType
from app.modules.financial.exceptions import InvalidFinancialDataError
from app.modules.financial.repository import FinancialRepository
from app.modules.financial.schemas import (
    DailySalesBucketResponse,
    DataQualityWarning,
    PaymentMethodBreakdownResponse,
    ProductSalesSummaryResponse,
    SalesSummaryResponse,
)
from app.modules.financial.serializers import OPERATIONAL_REPORT_DISCLAIMER
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    DEFAULT_EXPIRY_WARNING_DAYS,
    to_business_date,
)
from app.modules.payments.enums import PaymentStatus, ReconciliationStatus
from app.modules.pos.enums import SaleStatus

MAX_REPORT_PERIOD_DAYS = 366


@dataclass
class ComputedSettlementLine:
    sale_id: uuid.UUID | None
    sale_item_id: uuid.UUID | None
    stock_movement_id: uuid.UUID | None
    batch_id: uuid.UUID | None
    product_id: uuid.UUID
    agreement_id: uuid.UUID | None
    agreement_version: int | None
    line_type: SettlementLineType
    product_name_snapshot: str
    quantity: int
    unit_sale_price: Decimal
    gross_amount: Decimal
    net_amount: Decimal
    sharing_scheme: str | None
    supplier_rate_pct: Decimal | None
    store_rate_pct: Decimal | None
    supplier_share_amount: Decimal
    store_commission_amount: Decimal
    note: str | None = None


@dataclass
class ComputedSupplierSettlement:
    supplier_id: uuid.UUID
    supplier_code: str | None
    supplier_name: str | None
    consignment_units_sold: int = 0
    consignment_units_returned: int = 0
    consignment_units_damaged: int = 0
    gross_consignment_sales: Decimal = Decimal("0.00")
    discount_adjustment: Decimal = Decimal("0.00")
    return_damage_adjustment: Decimal = Decimal("0.00")
    net_consignment_sales: Decimal = Decimal("0.00")
    supplier_entitlement_amount: Decimal = Decimal("0.00")
    store_commission_amount: Decimal = Decimal("0.00")
    has_unresolved_terms: bool = False
    unresolved_issues: list[dict[str, Any]] = field(default_factory=list)
    agreement_snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)
    lines: list[ComputedSettlementLine] = field(default_factory=list)


@dataclass
class FinancialCalculationResult:
    """Complete deterministic period financial & supplier settlement calculation."""

    store_id: uuid.UUID
    period_start: date
    period_end: date
    timezone: str
    currency: str
    verified_transaction_count: int
    excluded_unverified_transaction_count: int
    total_units_sold: int
    gross_sales: Decimal
    discount_total: Decimal
    returns_adjustment_total: Decimal
    net_sales: Decimal
    cash_payments_received: Decimal
    digital_payments_received: Decimal
    total_payments_received: Decimal
    store_owned_net_sales: Decimal
    consignment_net_sales: Decimal
    store_owned_cogs: Decimal
    supplier_entitlement_total: Decimal
    store_consignment_commission: Decimal
    gross_profit: Decimal
    total_operating_expenses: Decimal
    estimated_net_profit: Decimal
    cogs_completeness_status: COGSCompletenessStatus
    missing_cost_units_count: int
    has_unresolved_issues: bool
    warnings: list[DataQualityWarning]
    payment_method_breakdown: list[PaymentMethodBreakdownResponse]
    daily_breakdown: list[DailySalesBucketResponse]
    product_breakdown: list[ProductSalesSummaryResponse]
    supplier_settlements: list[ComputedSupplierSettlement]
    snapshot: dict[str, Any]


def resolve_period_utc_bounds(
    *,
    period_start: date,
    period_end: date,
    timezone_name: str,
) -> tuple[datetime, datetime]:
    """Validate period bounds and convert store-local inclusive dates into half-open UTC range."""
    if period_end < period_start:
        raise InvalidFinancialDataError("period_end tidak boleh lebih awal dari period_start.")
    span_days = (period_end - period_start).days + 1
    if span_days > MAX_REPORT_PERIOD_DAYS:
        raise InvalidFinancialDataError(
            f"Rentang periode laporan maksimal {MAX_REPORT_PERIOD_DAYS} hari."
        )
    tz = ZoneInfo(timezone_name)
    start_local = datetime.combine(period_start, time.min, tzinfo=tz)
    end_local = datetime.combine(period_end + timedelta(days=1), time.min, tzinfo=tz)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def _snapshot_agreement(agreement: ConsignmentAgreement) -> dict[str, Any]:
    return {
        "agreement_id": str(agreement.id),
        "agreement_number": agreement.agreement_number,
        "version": agreement.version,
        "status": agreement.status,
        "effective_from": agreement.effective_from.isoformat(),
        "effective_until": (
            agreement.effective_until.isoformat() if agreement.effective_until else None
        ),
        "terms_summary": agreement.terms_summary,
        "terms_data": dict(agreement.terms_data or {}),
    }


class FinancialCalculationEngine:
    """Computes deterministic sales summaries, profit estimates, and supplier profit-sharing."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = FinancialRepository(session)

    def compute(
        self,
        *,
        store_id: uuid.UUID,
        period_start: date,
        period_end: date,
    ) -> FinancialCalculationResult:
        store = self._repo.get_store(store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        warning_days = (
            store.expiry_warning_days if store is not None else DEFAULT_EXPIRY_WARNING_DAYS
        )
        start_utc, end_utc = resolve_period_utc_bounds(
            period_start=period_start,
            period_end=period_end,
            timezone_name=tz_name,
        )

        # 1. Fetch verified paid sales (by paid_at) & non-paid sales in window (for exclusion count)
        candidate_paid_sales = self._repo.list_paid_sales_by_paid_at_window(
            store_id=store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        window_sales = self._repo.list_sales_in_utc_window(
            store_id=store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        paid_ids_set = {s.id for s in candidate_paid_sales}
        non_paid_sales = [
            s
            for s in window_sales
            if s.id not in paid_ids_set and s.status != SaleStatus.PAID.value
        ]

        all_sale_ids = list({s.id for s in candidate_paid_sales})
        payments_map: dict[uuid.UUID, Payment] = self._repo.get_payments_by_sale_ids(all_sale_ids)

        warnings: list[DataQualityWarning] = []
        has_unresolved = False

        verified_sales: list[Sale] = []
        excluded_unverified_count = len(non_paid_sales)

        cash_payments_received = Decimal("0.00")
        digital_payments_received = Decimal("0.00")
        method_totals: dict[str, list[Any]] = defaultdict(lambda: [0, Decimal("0.00")])

        for sale in candidate_paid_sales:
            payment = payments_map.get(sale.id)
            if payment is not None and payment.status != PaymentStatus.PAID.value:
                excluded_unverified_count += 1
                has_unresolved = True
                warnings.append(
                    DataQualityWarning(
                        code="PAYMENT_STATUS_MISMATCH",
                        severity="blocking",
                        message=(
                            f"Transaksi {sale.transaction_number} berstatus 'paid' tetapi catatan "
                            f"pembayaran berstatus '{payment.status}'; dikecualikan dari laporan."
                        ),
                        reference_type="sale",
                        reference_id=str(sale.id),
                    )
                )
                continue

            if payment is not None:
                if (
                    payment.reconciliation_status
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
                            reference_type="sale",
                            reference_id=str(sale.id),
                        )
                    )
                pay_amount = quantize_money(Decimal(payment.amount))
                pay_method = (payment.payment_method or "qris").strip().lower()
                if pay_method == "cash":
                    cash_payments_received += pay_amount
                else:
                    digital_payments_received += pay_amount
                method_totals[pay_method][0] += 1
                method_totals[pay_method][1] += pay_amount
            elif sale.payment_method:
                pay_amount = quantize_money(Decimal(sale.grand_total))
                pay_method = sale.payment_method.strip().lower()
                if pay_method == "cash":
                    cash_payments_received += pay_amount
                else:
                    digital_payments_received += pay_amount
                method_totals[pay_method][0] += 1
                method_totals[pay_method][1] += pay_amount
                warnings.append(
                    DataQualityWarning(
                        code="MISSING_PAYMENT_RECORD",
                        severity="warning",
                        message=(
                            f"Transaksi {sale.transaction_number} berstatus 'paid' tanpa baris "
                            "Payment gateway terkait; pastikan bukti pembayaran terverifikasi."
                        ),
                        reference_type="sale",
                        reference_id=str(sale.id),
                    )
                )

            verified_sales.append(sale)

        # Also check for non-paid sales that have Payments flagged reconciliation_required
        non_paid_payments = self._repo.get_payments_by_sale_ids([s.id for s in non_paid_sales])
        for sale in non_paid_sales:
            pay = non_paid_payments.get(sale.id)
            if pay is not None and pay.status == PaymentStatus.RECONCILIATION_REQUIRED.value:
                has_unresolved = True
                warnings.append(
                    DataQualityWarning(
                        code="PAYMENT_RECONCILIATION_REQUIRED",
                        severity="warning",
                        message=(
                            f"Transaksi {sale.transaction_number or sale.id} memiliki pembayaran "
                            "yang memerlukan rekonsiliasi dan dikecualikan dari laporan final."
                        ),
                        reference_type="payment",
                        reference_id=str(pay.id),
                    )
                )

        # 2. Fetch batch-level FEFO sale_deduction movements for verified sales
        verified_sale_ids = [s.id for s in verified_sales]
        deduction_movements = self._repo.list_sale_deduction_movements(
            store_id=store_id,
            sale_ids=verified_sale_ids,
        )
        movements_by_sale_product: dict[tuple[str, uuid.UUID], list[StockMovement]] = defaultdict(
            list
        )
        for mv in deduction_movements:
            if mv.reference_id is not None:
                movements_by_sale_product[(mv.reference_id, mv.product_id)].append(mv)

        # 3. Aggregate Sales, Daily Buckets, Product Breakdown, Store-Owned COGS & Consignment
        gross_sales = Decimal("0.00")
        discount_total = Decimal("0.00")
        returns_adjustment_total = Decimal("0.00")
        total_units_sold = 0

        store_owned_net_sales = Decimal("0.00")
        consignment_net_sales = Decimal("0.00")
        store_owned_cogs = Decimal("0.00")
        missing_cost_units_count = 0
        store_owned_units_sold = 0

        daily_map: dict[date, dict[str, Any]] = {}
        product_map: dict[uuid.UUID, dict[str, Any]] = {}
        settlements_by_supplier: dict[uuid.UUID, ComputedSupplierSettlement] = {}

        for sale in verified_sales:
            assert sale.paid_at is not None
            biz_date = to_business_date(ensure_utc(sale.paid_at), tz_name)
            sale_gross = quantize_money(Decimal(sale.subtotal))
            sale_grand = quantize_money(Decimal(sale.grand_total))
            sale_discount = max(Decimal("0.00"), quantize_money(sale_gross - sale_grand))

            gross_sales += sale_gross
            discount_total += sale_discount

            if biz_date not in daily_map:
                daily_map[biz_date] = {
                    "verified_transaction_count": 0,
                    "units_sold": 0,
                    "gross_sales": Decimal("0.00"),
                    "net_sales": Decimal("0.00"),
                    "payments_received": Decimal("0.00"),
                }
            daily_map[biz_date]["verified_transaction_count"] += 1
            daily_map[biz_date]["gross_sales"] += sale_gross
            daily_map[biz_date]["net_sales"] += sale_grand
            pay = payments_map.get(sale.id)
            daily_map[biz_date]["payments_received"] += quantize_money(
                Decimal(pay.amount) if pay is not None else sale_grand
            )

            # Discount ratio per item if discount ever exists on a sale
            discount_ratio = (
                (sale_discount / sale_gross)
                if sale_gross > Decimal("0.00") and sale_discount > Decimal("0.00")
                else Decimal("0.00")
            )

            for item in sale.items:
                total_units_sold += item.quantity
                daily_map[biz_date]["units_sold"] += item.quantity
                unit_price = quantize_money(Decimal(item.unit_price_snapshot))
                item_gross = quantize_money(Decimal(item.subtotal))
                item_discount = quantize_money(item_gross * discount_ratio)
                item_net = quantize_money(item_gross - item_discount)

                if item.product_id not in product_map:
                    product_map[item.product_id] = {
                        "product_id": item.product_id,
                        "product_name": item.product_name_snapshot,
                        "units_sold": 0,
                        "store_owned_units": 0,
                        "consignment_units": 0,
                        "unallocated_units": 0,
                        "gross_sales": Decimal("0.00"),
                        "net_sales": Decimal("0.00"),
                    }
                pm = product_map[item.product_id]
                pm["units_sold"] += item.quantity
                pm["gross_sales"] += item_gross
                pm["net_sales"] += item_net

                mvs = movements_by_sale_product.get((str(sale.id), item.product_id), [])
                allocated_qty = 0
                for mv in mvs:
                    qty_sold = abs(mv.quantity_change)
                    if qty_sold <= 0:
                        continue
                    allocated_qty += qty_sold
                    slice_gross = quantize_money(unit_price * Decimal(qty_sold))
                    slice_discount = quantize_money(slice_gross * discount_ratio)
                    slice_net = quantize_money(slice_gross - slice_discount)

                    batch = mv.batch
                    if batch is None or batch.source_type == "store_owned":
                        pm["store_owned_units"] += qty_sold
                        store_owned_units_sold += qty_sold
                        store_owned_net_sales += slice_net
                        if batch is not None and batch.unit_cost is not None:
                            store_owned_cogs += quantize_money(
                                Decimal(batch.unit_cost) * Decimal(qty_sold)
                            )
                        else:
                            missing_cost_units_count += qty_sold
                    else:
                        # Consignment unit sold -> attribute to exact supplier & receipt agreement
                        pm["consignment_units"] += qty_sold
                        consignment_net_sales += slice_net
                        if batch.supplier_id is None:
                            has_unresolved = True
                            warnings.append(
                                DataQualityWarning(
                                    code="CONSIGNMENT_BATCH_MISSING_SUPPLIER",
                                    severity="blocking",
                                    message=(
                                        f"Batch konsinyasi {batch.batch_code} tidak memiliki "
                                        "identitas pemasok."
                                    ),
                                    reference_type="inventory_batch",
                                    reference_id=str(batch.id),
                                )
                            )
                            continue

                        supplier = batch.supplier
                        if batch.supplier_id not in settlements_by_supplier:
                            settlements_by_supplier[batch.supplier_id] = ComputedSupplierSettlement(
                                supplier_id=batch.supplier_id,
                                supplier_code=supplier.supplier_code if supplier else None,
                                supplier_name=supplier.name if supplier else None,
                            )
                        st = settlements_by_supplier[batch.supplier_id]
                        st.consignment_units_sold += qty_sold
                        st.gross_consignment_sales += slice_gross
                        st.discount_adjustment += slice_discount
                        st.net_consignment_sales += slice_net

                        receipt = batch.consignment_receipt
                        agreement = receipt.agreement if receipt is not None else None
                        if agreement is None:
                            st.has_unresolved_terms = True
                            has_unresolved = True
                            issue = {
                                "code": "MISSING_CONSIGNMENT_AGREEMENT",
                                "message": (
                                    f"Batch konsinyasi {batch.batch_code} tidak terhubung ke "
                                    "perjanjian konsinyasi yang sah."
                                ),
                                "batch_id": str(batch.id),
                                "sale_id": str(sale.id),
                            }
                            st.unresolved_issues.append(issue)
                            warnings.append(
                                DataQualityWarning(
                                    code="MISSING_CONSIGNMENT_AGREEMENT",
                                    severity="blocking",
                                    message=issue["message"],
                                    reference_type="inventory_batch",
                                    reference_id=str(batch.id),
                                )
                            )
                            st.lines.append(
                                ComputedSettlementLine(
                                    sale_id=sale.id,
                                    sale_item_id=item.id,
                                    stock_movement_id=mv.id,
                                    batch_id=batch.id,
                                    product_id=item.product_id,
                                    agreement_id=None,
                                    agreement_version=None,
                                    line_type=SettlementLineType.UNRESOLVED,
                                    product_name_snapshot=item.product_name_snapshot,
                                    quantity=qty_sold,
                                    unit_sale_price=unit_price,
                                    gross_amount=slice_gross,
                                    net_amount=slice_net,
                                    sharing_scheme=None,
                                    supplier_rate_pct=None,
                                    store_rate_pct=None,
                                    supplier_share_amount=Decimal("0.00"),
                                    store_commission_amount=Decimal("0.00"),
                                    note=issue["message"],
                                )
                            )
                            continue

                        st.agreement_snapshots[str(agreement.id)] = _snapshot_agreement(agreement)
                        if biz_date < agreement.effective_from or (
                            agreement.effective_until is not None
                            and biz_date > agreement.effective_until
                        ):
                            warnings.append(
                                DataQualityWarning(
                                    code="AGREEMENT_OUT_OF_EFFECTIVE_RANGE",
                                    severity="warning",
                                    message=(
                                        f"Penjualan {sale.transaction_number} ({biz_date}) berada "
                                        f"di luar tanggal berlaku perjanjian "
                                        f"{agreement.agreement_number}."
                                    ),
                                    reference_type="consignment_agreement",
                                    reference_id=str(agreement.id),
                                )
                            )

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
                            issue = {
                                "code": "UNRESOLVED_AGREEMENT_TERMS",
                                "message": share.note or "Skema bagi hasil belum terdefinisi.",
                                "agreement_id": str(agreement.id),
                                "agreement_number": agreement.agreement_number,
                                "sale_id": str(sale.id),
                            }
                            st.unresolved_issues.append(issue)
                            warnings.append(
                                DataQualityWarning(
                                    code="UNRESOLVED_AGREEMENT_TERMS",
                                    severity="blocking",
                                    message=(
                                        f"Perjanjian {agreement.agreement_number} "
                                        f"({st.supplier_name or st.supplier_id}): "
                                        f"{issue['message']}"
                                    ),
                                    reference_type="consignment_agreement",
                                    reference_id=str(agreement.id),
                                )
                            )
                            st.lines.append(
                                ComputedSettlementLine(
                                    sale_id=sale.id,
                                    sale_item_id=item.id,
                                    stock_movement_id=mv.id,
                                    batch_id=batch.id,
                                    product_id=item.product_id,
                                    agreement_id=agreement.id,
                                    agreement_version=agreement.version,
                                    line_type=SettlementLineType.UNRESOLVED,
                                    product_name_snapshot=item.product_name_snapshot,
                                    quantity=qty_sold,
                                    unit_sale_price=unit_price,
                                    gross_amount=slice_gross,
                                    net_amount=slice_net,
                                    sharing_scheme=share.sharing_scheme,
                                    supplier_rate_pct=share.supplier_rate_pct,
                                    store_rate_pct=share.store_rate_pct,
                                    supplier_share_amount=Decimal("0.00"),
                                    store_commission_amount=Decimal("0.00"),
                                    note=issue["message"],
                                )
                            )
                        else:
                            st.supplier_entitlement_amount += share.supplier_share_amount
                            st.store_commission_amount += share.store_commission_amount
                            st.lines.append(
                                ComputedSettlementLine(
                                    sale_id=sale.id,
                                    sale_item_id=item.id,
                                    stock_movement_id=mv.id,
                                    batch_id=batch.id,
                                    product_id=item.product_id,
                                    agreement_id=agreement.id,
                                    agreement_version=agreement.version,
                                    line_type=SettlementLineType.SALE,
                                    product_name_snapshot=item.product_name_snapshot,
                                    quantity=qty_sold,
                                    unit_sale_price=unit_price,
                                    gross_amount=slice_gross,
                                    net_amount=slice_net,
                                    sharing_scheme=share.sharing_scheme,
                                    supplier_rate_pct=share.supplier_rate_pct,
                                    store_rate_pct=share.store_rate_pct,
                                    supplier_share_amount=share.supplier_share_amount,
                                    store_commission_amount=share.store_commission_amount,
                                    note=share.note,
                                )
                            )

                if allocated_qty < item.quantity:
                    shortfall = item.quantity - allocated_qty
                    pm["unallocated_units"] += shortfall
                    has_unresolved = True
                    warnings.append(
                        DataQualityWarning(
                            code="MISSING_SALE_STOCK_ALLOCATION",
                            severity="blocking",
                            message=(
                                f"Transaksi {sale.transaction_number} produk "
                                f"'{item.product_name_snapshot}' memiliki {shortfall} unit tanpa "
                                "jejak batch FEFO (belum dapat dipisahkan antara milik toko dan "
                                "konsinyasi)."
                            ),
                            reference_type="sale",
                            reference_id=str(sale.id),
                        )
                    )

        # 4. Inspect damaged, supplier_return, customer_return & expired movements in period
        adj_movements = self._repo.list_period_adjustment_movements(
            store_id=store_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        for mv in adj_movements:
            batch = mv.batch
            if batch is None or batch.source_type != "consignment" or batch.supplier_id is None:
                if mv.movement_type == "customer_return":
                    warnings.append(
                        DataQualityWarning(
                            code="STORE_OWNED_CUSTOMER_RETURN_UNLINKED",
                            severity="warning",
                            message=(
                                f"Terdapat retur pelanggan (+{abs(mv.quantity_change)} unit) pada "
                                f"batch milik toko {batch.batch_code if batch else mv.batch_id} "
                                "tanpa transaksi refund terhubung; tinjau penyesuaian penjualan."
                            ),
                            reference_type="stock_movement",
                            reference_id=str(mv.id),
                        )
                    )
                continue

            supplier = batch.supplier
            if batch.supplier_id not in settlements_by_supplier:
                settlements_by_supplier[batch.supplier_id] = ComputedSupplierSettlement(
                    supplier_id=batch.supplier_id,
                    supplier_code=supplier.supplier_code if supplier else None,
                    supplier_name=supplier.name if supplier else None,
                )
            st = settlements_by_supplier[batch.supplier_id]
            qty_abs = abs(mv.quantity_change)
            receipt = batch.consignment_receipt
            agreement = receipt.agreement if receipt is not None else None
            if agreement is not None:
                st.agreement_snapshots[str(agreement.id)] = _snapshot_agreement(agreement)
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
                st.consignment_units_returned += qty_abs
            elif mv.movement_type == "customer_return":
                st.consignment_units_returned += qty_abs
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
                        st.net_consignment_sales -= ref_value
                        st.supplier_entitlement_amount -= share.supplier_share_amount
                        st.store_commission_amount -= share.store_commission_amount
                        st.lines.append(
                            ComputedSettlementLine(
                                sale_id=None,
                                sale_item_id=None,
                                stock_movement_id=mv.id,
                                batch_id=batch.id,
                                product_id=mv.product_id,
                                agreement_id=agreement.id if agreement else None,
                                agreement_version=agreement.version if agreement else None,
                                line_type=SettlementLineType.RETURN_ADJUSTMENT,
                                product_name_snapshot=batch.product_name_snapshot,
                                quantity=-qty_abs,
                                unit_sale_price=unit_ref_price,
                                gross_amount=-ref_value,
                                net_amount=-ref_value,
                                sharing_scheme=share.sharing_scheme,
                                supplier_rate_pct=share.supplier_rate_pct,
                                store_rate_pct=share.store_rate_pct,
                                supplier_share_amount=-share.supplier_share_amount,
                                store_commission_amount=-share.store_commission_amount,
                                note=(
                                    "Pengurangan retur pelanggan sesuai kebijakan perjanjian "
                                    "(return_policy=deduct_from_sales)."
                                ),
                            )
                        )
                elif parsed_terms.return_policy == "store_absorbs":
                    st.lines.append(
                        ComputedSettlementLine(
                            sale_id=None,
                            sale_item_id=None,
                            stock_movement_id=mv.id,
                            batch_id=batch.id,
                            product_id=mv.product_id,
                            agreement_id=agreement.id if agreement else None,
                            agreement_version=agreement.version if agreement else None,
                            line_type=SettlementLineType.RETURN_ADJUSTMENT,
                            product_name_snapshot=batch.product_name_snapshot,
                            quantity=qty_abs,
                            unit_sale_price=unit_ref_price,
                            gross_amount=Decimal("0.00"),
                            net_amount=Decimal("0.00"),
                            sharing_scheme=parsed_terms.scheme,
                            supplier_rate_pct=parsed_terms.supplier_rate_pct,
                            store_rate_pct=parsed_terms.store_rate_pct,
                            supplier_share_amount=Decimal("0.00"),
                            store_commission_amount=Decimal("0.00"),
                            note="Retur pelanggan ditanggung toko (return_policy=store_absorbs).",
                        )
                    )
                else:
                    st.has_unresolved_terms = True
                    has_unresolved = True
                    issue = {
                        "code": "UNSPECIFIED_CONSIGNMENT_RETURN_POLICY",
                        "message": (
                            f"Terdapat retur pelanggan ({qty_abs} unit) pada batch "
                            f"{batch.batch_code}, tetapi perjanjian belum menetapkan return_policy."
                        ),
                        "stock_movement_id": str(mv.id),
                    }
                    st.unresolved_issues.append(issue)
                    warnings.append(
                        DataQualityWarning(
                            code="UNSPECIFIED_CONSIGNMENT_RETURN_POLICY",
                            severity="blocking",
                            message=issue["message"],
                            reference_type="stock_movement",
                            reference_id=str(mv.id),
                        )
                    )
            elif mv.movement_type == "damaged":
                st.consignment_units_damaged += qty_abs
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
                        st.supplier_entitlement_amount += share.supplier_share_amount
                        st.store_commission_amount -= share.supplier_share_amount
                        st.lines.append(
                            ComputedSettlementLine(
                                sale_id=None,
                                sale_item_id=None,
                                stock_movement_id=mv.id,
                                batch_id=batch.id,
                                product_id=mv.product_id,
                                agreement_id=agreement.id if agreement else None,
                                agreement_version=agreement.version if agreement else None,
                                line_type=SettlementLineType.DAMAGE_ADJUSTMENT,
                                product_name_snapshot=batch.product_name_snapshot,
                                quantity=qty_abs,
                                unit_sale_price=unit_ref_price,
                                gross_amount=Decimal("0.00"),
                                net_amount=Decimal("0.00"),
                                sharing_scheme=share.sharing_scheme,
                                supplier_rate_pct=share.supplier_rate_pct,
                                store_rate_pct=share.store_rate_pct,
                                supplier_share_amount=share.supplier_share_amount,
                                store_commission_amount=-share.supplier_share_amount,
                                note=(
                                    "Kompensasi barang rusak ditanggung toko "
                                    "(damage_policy=store_bears_loss)."
                                ),
                            )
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
                        half_share = quantize_money(share.supplier_share_amount / Decimal("2"))
                        st.return_damage_adjustment += half_share
                        st.supplier_entitlement_amount += half_share
                        st.store_commission_amount -= half_share
                        st.lines.append(
                            ComputedSettlementLine(
                                sale_id=None,
                                sale_item_id=None,
                                stock_movement_id=mv.id,
                                batch_id=batch.id,
                                product_id=mv.product_id,
                                agreement_id=agreement.id if agreement else None,
                                agreement_version=agreement.version if agreement else None,
                                line_type=SettlementLineType.DAMAGE_ADJUSTMENT,
                                product_name_snapshot=batch.product_name_snapshot,
                                quantity=qty_abs,
                                unit_sale_price=unit_ref_price,
                                gross_amount=Decimal("0.00"),
                                net_amount=Decimal("0.00"),
                                sharing_scheme=share.sharing_scheme,
                                supplier_rate_pct=share.supplier_rate_pct,
                                store_rate_pct=share.store_rate_pct,
                                supplier_share_amount=half_share,
                                store_commission_amount=-half_share,
                                note=(
                                    "Kompensasi barang rusak ditanggung bersama 50/50 "
                                    "(damage_policy=split)."
                                ),
                            )
                        )
                elif parsed_terms.damage_policy == "supplier_bears_loss":
                    st.lines.append(
                        ComputedSettlementLine(
                            sale_id=None,
                            sale_item_id=None,
                            stock_movement_id=mv.id,
                            batch_id=batch.id,
                            product_id=mv.product_id,
                            agreement_id=agreement.id if agreement else None,
                            agreement_version=agreement.version if agreement else None,
                            line_type=SettlementLineType.DAMAGE_ADJUSTMENT,
                            product_name_snapshot=batch.product_name_snapshot,
                            quantity=qty_abs,
                            unit_sale_price=unit_ref_price,
                            gross_amount=Decimal("0.00"),
                            net_amount=Decimal("0.00"),
                            sharing_scheme=parsed_terms.scheme,
                            supplier_rate_pct=parsed_terms.supplier_rate_pct,
                            store_rate_pct=parsed_terms.store_rate_pct,
                            supplier_share_amount=Decimal("0.00"),
                            store_commission_amount=Decimal("0.00"),
                            note=(
                                "Barang rusak ditanggung pemasok "
                                "(damage_policy=supplier_bears_loss)."
                            ),
                        )
                    )
                else:
                    warnings.append(
                        DataQualityWarning(
                            code="UNSPECIFIED_CONSIGNMENT_DAMAGE_POLICY",
                            severity="warning",
                            message=(
                                f"Terdapat {qty_abs} unit barang rusak pada batch konsinyasi "
                                f"{batch.batch_code}, tetapi perjanjian belum menetapkan "
                                "damage_policy; tinjau secara manual sebelum penyelesaian."
                            ),
                            reference_type="stock_movement",
                            reference_id=str(mv.id),
                        )
                    )

        # 5. Aggregate recorded operating expenses in period (FR-029)
        recorded_expenses: list[Expense] = self._repo.list_recorded_expenses_in_period(
            store_id=store_id,
            period_start=period_start,
            period_end=period_end,
        )
        total_operating_expenses = quantize_money(
            sum((Decimal(e.amount) for e in recorded_expenses), Decimal("0.00"))
        )
        expenses_by_category: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        for exp in recorded_expenses:
            expenses_by_category[exp.category] += quantize_money(Decimal(exp.amount))

        # 6. Compute COGS completeness & PRD §16.7 Profit Equations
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
                        "batch tanpa unit_cost tercatat. Estimasi COGS dan laba kotor belum "
                        "mencakup biaya pokok unit tersebut (tidak dikarang oleh sistem)."
                    ),
                )
            )
        else:
            cogs_status = COGSCompletenessStatus.COMPLETE

        gross_sales = quantize_money(gross_sales)
        discount_total = quantize_money(discount_total)
        returns_adjustment_total = quantize_money(returns_adjustment_total)
        net_sales = quantize_money(gross_sales - discount_total - returns_adjustment_total)

        cash_payments_received = quantize_money(cash_payments_received)
        digital_payments_received = quantize_money(digital_payments_received)
        total_payments_received = quantize_money(cash_payments_received + digital_payments_received)

        store_owned_net_sales = quantize_money(store_owned_net_sales)
        consignment_net_sales = quantize_money(consignment_net_sales)
        store_owned_cogs = quantize_money(store_owned_cogs)

        supplier_entitlement_total = quantize_money(
            sum(
                (st.supplier_entitlement_amount for st in settlements_by_supplier.values()),
                Decimal("0.00"),
            )
        )
        store_consignment_commission = quantize_money(
            sum(
                (st.store_commission_amount for st in settlements_by_supplier.values()),
                Decimal("0.00"),
            )
        )

        # Gross Profit = Store-Owned Gross Margin + Store Consignment Commission
        # (= Net Sales - Store-Owned COGS - Supplier Entitlement when terms resolved)
        gross_profit = quantize_money(
            (store_owned_net_sales - store_owned_cogs) + store_consignment_commission
        )
        estimated_net_profit = quantize_money(gross_profit - total_operating_expenses)

        # 7. Operational Inventory & Expiry Context Snapshot (PRD §9.4 Step 9)
        active_batches = self._repo.list_active_store_batches(store_id)
        expiry_cutoff = period_end + timedelta(days=warning_days)
        total_remaining_stock_units = sum(b.remaining_quantity for b in active_batches)
        near_expiry_batch_count = sum(
            1
            for b in active_batches
            if b.expiry_date is not None and period_end <= b.expiry_date <= expiry_cutoff
        )
        expired_batch_count = sum(
            1 for b in active_batches if b.expiry_date is not None and b.expiry_date < period_end
        )

        payment_breakdown = [
            PaymentMethodBreakdownResponse(
                payment_method=method,
                transaction_count=int(vals[0]),
                amount_received=quantize_money(vals[1]),
            )
            for method, vals in sorted(method_totals.items())
        ]
        daily_breakdown = [
            DailySalesBucketResponse(
                business_date=d,
                verified_transaction_count=int(b["verified_transaction_count"]),
                units_sold=int(b["units_sold"]),
                gross_sales=quantize_money(b["gross_sales"]),
                net_sales=quantize_money(b["net_sales"]),
                payments_received=quantize_money(b["payments_received"]),
            )
            for d, b in sorted(daily_map.items())
        ]
        product_breakdown = [
            ProductSalesSummaryResponse(
                product_id=p["product_id"],
                product_name=p["product_name"],
                units_sold=int(p["units_sold"]),
                store_owned_units=int(p["store_owned_units"]),
                consignment_units=int(p["consignment_units"]),
                unallocated_units=int(p["unallocated_units"]),
                gross_sales=quantize_money(p["gross_sales"]),
                net_sales=quantize_money(p["net_sales"]),
            )
            for p in sorted(
                product_map.values(), key=lambda x: (-x["net_sales"], x["product_name"])
            )
        ]

        settlement_list = sorted(
            settlements_by_supplier.values(),
            key=lambda s: (s.supplier_name or "", str(s.supplier_id)),
        )
        for st in settlement_list:
            st.gross_consignment_sales = quantize_money(st.gross_consignment_sales)
            st.discount_adjustment = quantize_money(st.discount_adjustment)
            st.return_damage_adjustment = quantize_money(st.return_damage_adjustment)
            st.net_consignment_sales = quantize_money(st.net_consignment_sales)
            st.supplier_entitlement_amount = quantize_money(st.supplier_entitlement_amount)
            st.store_commission_amount = quantize_money(st.store_commission_amount)

        snapshot = {
            "operational_disclaimer": OPERATIONAL_REPORT_DISCLAIMER,
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
            "timezone": tz_name,
            "currency": "IDR",
            "payment_method_breakdown": [p.model_dump(mode="json") for p in payment_breakdown],
            "daily_breakdown": [d.model_dump(mode="json") for d in daily_breakdown],
            "product_breakdown": [p.model_dump(mode="json") for p in product_breakdown],
            "expenses_by_category": {
                k: str(quantize_money(v)) for k, v in sorted(expenses_by_category.items())
            },
            "expense_count": len(recorded_expenses),
            "source_sale_ids": [str(s.id) for s in verified_sales],
            "source_expense_ids": [str(e.id) for e in recorded_expenses],
            "inventory_snapshot": {
                "active_batch_count": len(active_batches),
                "total_remaining_stock_units": total_remaining_stock_units,
                "near_expiry_batch_count": near_expiry_batch_count,
                "expired_batch_count": expired_batch_count,
                "expiry_warning_days": warning_days,
            },
        }

        return FinancialCalculationResult(
            store_id=store_id,
            period_start=period_start,
            period_end=period_end,
            timezone=tz_name,
            currency="IDR",
            verified_transaction_count=len(verified_sales),
            excluded_unverified_transaction_count=excluded_unverified_count,
            total_units_sold=total_units_sold,
            gross_sales=gross_sales,
            discount_total=discount_total,
            returns_adjustment_total=returns_adjustment_total,
            net_sales=net_sales,
            cash_payments_received=cash_payments_received,
            digital_payments_received=digital_payments_received,
            total_payments_received=total_payments_received,
            store_owned_net_sales=store_owned_net_sales,
            consignment_net_sales=consignment_net_sales,
            store_owned_cogs=store_owned_cogs,
            supplier_entitlement_total=supplier_entitlement_total,
            store_consignment_commission=store_consignment_commission,
            gross_profit=gross_profit,
            total_operating_expenses=total_operating_expenses,
            estimated_net_profit=estimated_net_profit,
            cogs_completeness_status=cogs_status,
            missing_cost_units_count=missing_cost_units_count,
            has_unresolved_issues=has_unresolved,
            warnings=warnings,
            payment_method_breakdown=payment_breakdown,
            daily_breakdown=daily_breakdown,
            product_breakdown=product_breakdown,
            supplier_settlements=settlement_list,
            snapshot=snapshot,
        )

    def build_sales_summary(
        self,
        *,
        store_id: uuid.UUID,
        period_start: date,
        period_end: date,
    ) -> SalesSummaryResponse:
        calc = self.compute(
            store_id=store_id,
            period_start=period_start,
            period_end=period_end,
        )
        return SalesSummaryResponse(
            store_id=calc.store_id,
            period_start=calc.period_start,
            period_end=calc.period_end,
            timezone=calc.timezone,
            currency=calc.currency,
            verified_transaction_count=calc.verified_transaction_count,
            excluded_unverified_transaction_count=calc.excluded_unverified_transaction_count,
            total_units_sold=calc.total_units_sold,
            gross_sales=calc.gross_sales,
            discount_total=calc.discount_total,
            returns_adjustment_total=calc.returns_adjustment_total,
            net_sales=calc.net_sales,
            cash_payments_received=calc.cash_payments_received,
            digital_payments_received=calc.digital_payments_received,
            total_payments_received=calc.total_payments_received,
            store_owned_net_sales=calc.store_owned_net_sales,
            consignment_net_sales=calc.consignment_net_sales,
            payment_method_breakdown=calc.payment_method_breakdown,
            daily_breakdown=calc.daily_breakdown,
            product_breakdown=calc.product_breakdown,
            warnings=calc.warnings,
        )
