"""Strict Pydantic v2 schemas for the Financial Intelligence Dashboard & Drill-Down APIs."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.financial.enums import COGSCompletenessStatus
from app.modules.financial.schemas import DataQualityWarning


class AnalyticsPeriodMode(StrEnum):
    """Global segmented period selector modes for Financial Dashboard."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"
    CUSTOM = "custom"


class AnalyticsGranularity(StrEnum):
    """Time-series aggregation bucket granularity."""

    HOUR = "hour"
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


class StockSourceFilter(StrEnum):
    """Product inventory ownership filter."""

    STORE_OWNED = "store_owned"
    CONSIGNMENT = "consignment"


class InputSourceFilter(StrEnum):
    """POS transaction input channel filter."""

    MANUAL = "manual"
    VOICE = "voice"
    MIXED = "mixed"


class ProductSortMetric(StrEnum):
    """Ranking metric for top/lowest selling product analytics."""

    QUANTITY = "quantity"
    REVENUE = "revenue"


class KpiDeltaResponse(BaseModel):
    """Single KPI measurement with honest period-over-period comparison metadata."""

    key: str
    label: str
    value: Decimal | None = None
    previous_value: Decimal | None = None
    change_amount: Decimal | None = None
    change_pct: Decimal | None = None
    direction: Literal["up", "down", "flat", "unavailable"] = "unavailable"
    sentiment: Literal["positive", "negative", "neutral"] = "neutral"
    is_higher_better: bool = True
    unit: Literal["currency", "count", "percent"] = "currency"
    definition: str


class PeriodWindowInfo(BaseModel):
    """Resolved reporting period bounds in the store's operational timezone."""

    mode: AnalyticsPeriodMode
    granularity: AnalyticsGranularity
    period_start: date
    period_end: date
    label: str
    compare_enabled: bool
    previous_period_start: date | None = None
    previous_period_end: date | None = None
    previous_label: str | None = None


class ActiveFiltersInfo(BaseModel):
    """Echo of active global filters and whether store-level expenses are unallocated."""

    category: str | None = None
    product_id: uuid.UUID | None = None
    payment_method: str | None = None
    input_source: InputSourceFilter | None = None
    stock_source: StockSourceFilter | None = None
    supplier_id: uuid.UUID | None = None
    tx_status: str | None = None
    item_level_filtered: bool = False
    expenses_scope: Literal["store_period", "store_level_unallocated"] = "store_period"


class FilterProductOption(BaseModel):
    id: uuid.UUID
    name: str
    category: str


class FilterSupplierOption(BaseModel):
    id: uuid.UUID
    name: str
    supplier_code: str | None = None


class AnalyticsFilterOptions(BaseModel):
    """Actual database-backed filter values available for this store."""

    categories: list[str] = Field(default_factory=list)
    products: list[FilterProductOption] = Field(default_factory=list)
    payment_methods: list[str] = Field(default_factory=list)
    suppliers: list[FilterSupplierOption] = Field(default_factory=list)
    input_sources: list[str] = Field(default_factory=lambda: ["manual", "voice", "mixed"])
    stock_sources: list[str] = Field(default_factory=lambda: ["store_owned", "consignment"])
    transaction_statuses: list[str] = Field(
        default_factory=lambda: [
            "paid",
            "awaiting_payment",
            "awaiting_confirmation",
            "failed",
            "expired",
            "cancelled",
        ]
    )


class SalesTrendPoint(BaseModel):
    """Time-bucketed sales & transaction point with aligned previous-period values."""

    bucket_key: str
    label: str
    full_label: str
    gross_sales: Decimal
    net_sales: Decimal
    discount_total: Decimal
    returns_adjustment: Decimal
    transaction_count: int
    units_sold: int
    prev_gross_sales: Decimal | None = None
    prev_net_sales: Decimal | None = None
    prev_transaction_count: int | None = None


class ProductAnalyticsRow(BaseModel):
    """Product sales performance row for Top, Lowest, and Horizontal Comparison charts."""

    rank: int
    product_id: uuid.UUID
    product_name: str
    category: str
    unit: str
    units_sold: int
    store_owned_units: int
    consignment_units: int
    gross_sales: Decimal
    net_sales: Decimal
    contribution_pct: Decimal
    transaction_count: int
    is_zero_sale: bool = False


class CategoryDistributionRow(BaseModel):
    """Sales aggregation by product category snapshot."""

    category: str
    units_sold: int
    product_count: int
    gross_sales: Decimal
    net_sales: Decimal
    contribution_pct: Decimal


class PaymentMethodAnalyticsRow(BaseModel):
    """Verified payment composition by channel (cash, qris, etc.)."""

    payment_method: str
    channel_group: Literal["cash", "digital"]
    label: str
    transaction_count: int
    amount_received: Decimal
    share_pct: Decimal


class PaymentStatusAnalyticsRow(BaseModel):
    """Payment lifecycle breakdown including unverified/excluded payments."""

    status: str
    label: str
    count: int
    amount: Decimal
    included_in_revenue: bool


class PaymentAnalyticsSection(BaseModel):
    """Complete payment composition & verification separation."""

    cash_received: Decimal
    digital_received: Decimal
    total_verified_received: Decimal
    verified_count: int
    pending_count: int
    pending_amount: Decimal
    failed_count: int
    failed_amount: Decimal
    expired_count: int
    expired_amount: Decimal
    cancelled_count: int
    cancelled_amount: Decimal
    reconciliation_required_count: int
    reconciliation_required_amount: Decimal
    by_method: list[PaymentMethodAnalyticsRow] = Field(default_factory=list)
    by_status: list[PaymentStatusAnalyticsRow] = Field(default_factory=list)


class ExpenseTrendPoint(BaseModel):
    """Time-bucketed recorded operating expense point."""

    bucket_key: str
    label: str
    full_label: str
    amount: Decimal
    expense_count: int
    prev_amount: Decimal | None = None


class ExpenseCategoryComparisonRow(BaseModel):
    """Recorded expense grouped by category with previous-period delta."""

    category: str
    label: str
    expense_count: int
    amount: Decimal
    share_pct: Decimal
    previous_amount: Decimal | None = None
    change_amount: Decimal | None = None
    change_pct: Decimal | None = None


class ExpenseAnalyticsSection(BaseModel):
    """Complete operational expense analytics (recorded, non-voided only)."""

    total_expenses: Decimal
    previous_total_expenses: Decimal | None = None
    change_amount: Decimal | None = None
    change_pct: Decimal | None = None
    expense_count: int
    top_category: str | None = None
    top_category_label: str | None = None
    top_category_amount: Decimal | None = None
    trend: list[ExpenseTrendPoint] = Field(default_factory=list)
    by_category: list[ExpenseCategoryComparisonRow] = Field(default_factory=list)


class WaterfallStep(BaseModel):
    """Profitability waterfall bridge step preserving explicit consignment separation."""

    key: str
    label: str
    step_type: Literal["start", "deduction", "subtotal", "total"]
    amount: Decimal
    delta: Decimal
    running_start: Decimal
    running_end: Decimal
    note: str


class ProfitabilitySection(BaseModel):
    """PRD §16.7 profit reconciliation preserving supplier entitlement outside expenses."""

    gross_sales: Decimal
    discount_total: Decimal
    returns_adjustment_total: Decimal
    net_sales: Decimal
    store_owned_net_sales: Decimal
    consignment_net_sales: Decimal
    store_owned_cogs: Decimal
    store_owned_gross_margin: Decimal
    supplier_entitlement_total: Decimal
    store_consignment_commission: Decimal
    gross_profit: Decimal
    gross_profit_margin_pct: Decimal | None = None
    total_operating_expenses: Decimal
    estimated_net_profit: Decimal
    estimated_net_profit_margin_pct: Decimal | None = None
    cogs_completeness_status: COGSCompletenessStatus
    missing_cost_units_count: int
    waterfall: list[WaterfallStep] = Field(default_factory=list)


class ConsignmentTrendPoint(BaseModel):
    """Time-bucketed consignment sales, supplier entitlement & store commission."""

    bucket_key: str
    label: str
    full_label: str
    consignment_net_sales: Decimal
    supplier_entitlement: Decimal
    store_commission: Decimal
    units_sold: int


class SupplierAnalyticsRow(BaseModel):
    """Per-supplier consignment sales & profit-sharing breakdown."""

    rank: int
    supplier_id: uuid.UUID
    supplier_code: str | None = None
    supplier_name: str
    units_sold: int
    units_returned: int
    units_damaged: int
    gross_sales: Decimal
    discount_adjustment: Decimal
    return_damage_adjustment: Decimal
    net_sales: Decimal
    contribution_pct: Decimal
    effective_supplier_share_pct: Decimal | None = None
    effective_store_share_pct: Decimal | None = None
    sharing_scheme: str | None = None
    supplier_entitlement: Decimal
    store_commission: Decimal
    has_unresolved_terms: bool
    reconciliation_status: Literal[
        "settled",
        "ready_for_settlement",
        "disputed",
        "draft",
        "unreported",
    ] = "unreported"
    latest_statement_number: str | None = None


class ConsignmentAnalyticsSection(BaseModel):
    """End-to-end consignment financial analytics connected to active supplier agreements."""

    total_consignment_sales: Decimal
    total_consignment_units_sold: int
    total_supplier_entitlement: Decimal
    total_store_commission: Decimal
    share_of_store_net_sales_pct: Decimal | None = None
    active_suppliers_with_sales: int
    has_unresolved_terms: bool
    settlement_status_counts: dict[str, int] = Field(default_factory=dict)
    trend: list[ConsignmentTrendPoint] = Field(default_factory=list)
    suppliers: list[SupplierAnalyticsRow] = Field(default_factory=list)


class FinancialAnalyticsResponse(BaseModel):
    """Unified Financial Intelligence Dashboard payload (single round-trip)."""

    store_id: uuid.UUID
    timezone: str
    currency: str = "IDR"
    generated_at: datetime
    period: PeriodWindowInfo
    filters: ActiveFiltersInfo
    filter_options: AnalyticsFilterOptions

    verified_transaction_count: int
    excluded_unverified_transaction_count: int
    total_units_sold: int
    zero_sale_products_count: int
    active_catalog_products_count: int

    kpis: list[KpiDeltaResponse] = Field(default_factory=list)
    gross_profit_margin_pct: Decimal | None = None
    estimated_net_profit_margin_pct: Decimal | None = None
    prev_gross_profit_margin_pct: Decimal | None = None
    prev_estimated_net_profit_margin_pct: Decimal | None = None

    sales_trend: list[SalesTrendPoint] = Field(default_factory=list)
    product_sort: ProductSortMetric = ProductSortMetric.QUANTITY
    top_products: list[ProductAnalyticsRow] = Field(default_factory=list)
    lowest_products: list[ProductAnalyticsRow] = Field(default_factory=list)
    product_comparison: list[ProductAnalyticsRow] = Field(default_factory=list)
    category_distribution: list[CategoryDistributionRow] = Field(default_factory=list)

    payments: PaymentAnalyticsSection
    expenses: ExpenseAnalyticsSection
    profitability: ProfitabilitySection
    consignment: ConsignmentAnalyticsSection

    has_unresolved_issues: bool = False
    warnings: list[DataQualityWarning] = Field(default_factory=list)
    operational_disclaimer: str


class TransactionDrilldownItemRow(BaseModel):
    """Line-item breakdown inside a transaction drill-down row."""

    product_id: uuid.UUID
    product_name: str
    category: str
    unit: str
    quantity: int
    unit_price: Decimal
    gross_amount: Decimal
    net_amount: Decimal
    item_source: str
    store_owned_units: int
    consignment_units: int


class TransactionDrilldownRow(BaseModel):
    """Single transaction row for Detailed Financial Table & BI drill-down."""

    sale_id: uuid.UUID
    transaction_number: str
    timestamp: datetime
    business_date: date
    item_count: int
    total_units: int
    gross_sales: Decimal
    discount_amount: Decimal
    return_adjustment: Decimal
    net_sales: Decimal
    payment_method: str
    payment_method_label: str
    payment_status: str
    transaction_status: str
    input_source: str
    included_in_revenue: bool
    stock_sources: list[str] = Field(default_factory=list)
    supplier_names: list[str] = Field(default_factory=list)
    items: list[TransactionDrilldownItemRow] = Field(default_factory=list)


class TransactionDrilldownListResponse(BaseModel):
    """Paginated detailed transaction list aligned with active period & BI filters."""

    period_start: date
    period_end: date
    timezone: str
    total: int
    offset: int
    limit: int
    filtered_verified_net_sales: Decimal
    filtered_verified_gross_sales: Decimal
    filtered_verified_count: int
    items: list[TransactionDrilldownRow] = Field(default_factory=list)
