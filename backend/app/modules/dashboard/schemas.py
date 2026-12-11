"""Strict Pydantic v2 schemas for Phase 12 Operational Dashboard APIs (FR-034)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.modules.dashboard.enums import DashboardPeriodPreset
from app.modules.financial.enums import COGSCompletenessStatus
from app.modules.financial.schemas import DataQualityWarning
from app.modules.inventory.schemas import InventoryBatchResponse


class DashboardStatusCount(BaseModel):
    """Aggregated count and monetary amount for a single status bucket."""

    status: str
    count: int
    amount: Decimal


class DashboardPaymentMethodStat(BaseModel):
    """Aggregated payment count and verified amount per payment method."""

    payment_method: str
    transaction_count: int
    amount_received: Decimal


class DashboardRevenueSummary(BaseModel):
    """Revenue & profit metrics sourced directly from Phase 11 FinancialCalculationEngine."""

    gross_sales: Decimal
    discount_total: Decimal
    returns_adjustment_total: Decimal
    net_sales: Decimal
    store_owned_net_sales: Decimal
    consignment_net_sales: Decimal
    store_owned_cogs: Decimal
    gross_profit: Decimal
    estimated_net_profit: Decimal
    cogs_completeness_status: COGSCompletenessStatus
    missing_cost_units_count: int


class DashboardTransactionSummary(BaseModel):
    """Transaction counts grouped by actual Phase 8 SaleStatus values."""

    total_transactions: int
    paid_count: int
    awaiting_payment_count: int
    awaiting_confirmation_count: int
    draft_count: int
    failed_count: int
    expired_count: int
    cancelled_count: int
    status_breakdown: list[DashboardStatusCount]


class DashboardPaymentMetrics(BaseModel):
    """Validated payment summary sourced from Phase 9 Payment records."""

    cash_payments_received: Decimal
    digital_payments_received: Decimal
    total_payments_received: Decimal
    paid_count: int
    pending_count: int
    failed_count: int
    expired_count: int
    cancelled_count: int
    reconciliation_required_count: int
    status_breakdown: list[DashboardStatusCount]
    method_breakdown: list[DashboardPaymentMethodStat]


class DashboardInventoryMetrics(BaseModel):
    """Batch-based stock availability summary respecting expiry & active reservations."""

    active_products_count: int
    total_on_hand_units: int
    total_reserved_units: int
    total_available_sellable_units: int
    store_owned_available_units: int
    consignment_available_units: int
    expired_stock_units: int
    pending_inspection_units: int
    low_stock_products_count: int
    out_of_stock_products_count: int
    configured_threshold_products_count: int
    unconfigured_threshold_products_count: int
    default_min_stock_threshold: int | None


class DashboardExpiryMetrics(BaseModel):
    """Batch expiry monitoring counts sourced from Phase 6 expiry policy."""

    expiry_warning_days: int
    near_expiry_batches_count: int
    near_expiry_units: int
    expiring_today_batches_count: int
    expired_batches_count: int
    expired_units: int
    unknown_expiry_batches_count: int


class DashboardConsignmentMetrics(BaseModel):
    """Consignment sales & supplier entitlement summary sourced from Phase 11."""

    consignment_units_sold: int
    consignment_net_sales: Decimal
    estimated_supplier_entitlement: Decimal
    store_consignment_commission: Decimal
    active_suppliers_count: int
    pending_approval_reports_count: int
    ready_settlement_statements_count: int
    disputed_settlement_statements_count: int
    has_unresolved_consignment_terms: bool


class DashboardExpenseMetrics(BaseModel):
    """Operational expenses summary sourced strictly from recorded Phase 11 Expense rows."""

    total_operating_expenses: Decimal
    today_operating_expenses: Decimal
    recorded_expense_count: int
    by_category: dict[str, Decimal] = Field(default_factory=dict)


class DashboardActionableAlertsSummary(BaseModel):
    """Unread and unresolved operational notification counters for the current actor."""

    unread_notifications_count: int
    unresolved_alerts_count: int
    critical_unresolved_count: int
    by_type: dict[str, int] = Field(default_factory=dict)


class DashboardOverviewResponse(BaseModel):
    """Centralized operational overview exposing all 8 FR-034 core metrics."""

    store_id: uuid.UUID
    timezone: str
    currency: str
    period_preset: DashboardPeriodPreset
    period_start: date
    period_end: date
    generated_at: datetime
    revenue: DashboardRevenueSummary
    transactions: DashboardTransactionSummary
    payments: DashboardPaymentMetrics
    inventory: DashboardInventoryMetrics
    expiry: DashboardExpiryMetrics
    consignment: DashboardConsignmentMetrics
    expenses: DashboardExpenseMetrics
    alerts: DashboardActionableAlertsSummary
    data_quality_warnings: list[DataQualityWarning]
    operational_disclaimer: str


class DashboardProductStockItem(BaseModel):
    """Per-product sellable stock and critical-threshold status."""

    product_id: uuid.UUID
    product_name: str
    category: str
    unit: str
    on_hand_units: int
    reserved_units: int
    available_sellable_units: int
    expired_units: int
    pending_inspection_units: int
    active_batch_count: int
    effective_min_stock_threshold: int | None
    threshold_source: str  # "product" | "store_default" | "unconfigured"
    is_low_stock: bool
    is_out_of_stock: bool


class DashboardInventorySummaryResponse(BaseModel):
    """Detailed operational inventory & critical stock dashboard view."""

    store_id: uuid.UUID
    timezone: str
    as_of_date: date
    generated_at: datetime
    metrics: DashboardInventoryMetrics
    low_stock_items: list[DashboardProductStockItem]
    items: list[DashboardProductStockItem]
    total_items: int
    offset: int
    limit: int


class DashboardExpirySummaryResponse(BaseModel):
    """Detailed near-expiry and expired batch dashboard view (FR-025 / FR-034)."""

    store_id: uuid.UUID
    timezone: str
    as_of_date: date
    generated_at: datetime
    metrics: DashboardExpiryMetrics
    near_expiry_batches: list[InventoryBatchResponse]
    near_expiry_total: int
    expired_batches: list[InventoryBatchResponse]
    expired_total: int
    offset: int
    limit: int


class DashboardSupplierConsignmentItem(BaseModel):
    """Per-supplier consignment inventory and settlement reconciliation overview."""

    supplier_id: uuid.UUID
    supplier_code: str | None
    supplier_name: str | None
    units_received_total: int
    units_remaining_active: int
    units_sold_in_period: int
    units_returned_in_period: int
    units_damaged_in_period: int
    net_consignment_sales: Decimal
    estimated_supplier_entitlement: Decimal
    store_commission_amount: Decimal | None = None
    has_unresolved_terms: bool = False
    approved_statements_count: int = 0
    settled_statements_count: int = 0


class DashboardConsignmentSummaryResponse(BaseModel):
    """Consignment performance & supplier entitlement summary (store-wide or supplier-own)."""

    store_id: uuid.UUID
    timezone: str
    currency: str
    scope: str  # "store" | "supplier_own"
    period_preset: DashboardPeriodPreset
    period_start: date
    period_end: date
    generated_at: datetime
    consignment_units_sold: int
    consignment_net_sales: Decimal
    estimated_supplier_entitlement: Decimal
    store_consignment_commission: Decimal | None = None
    pending_approval_reports_count: int | None = None
    ready_settlement_statements_count: int = 0
    disputed_settlement_statements_count: int = 0
    has_unresolved_consignment_terms: bool = False
    items: list[DashboardSupplierConsignmentItem]
    total_suppliers: int
    offset: int
    limit: int
    operational_disclaimer: str


class DashboardPaymentSummaryResponse(BaseModel):
    """Validated payment & transaction status summary for POS/store monitoring."""

    store_id: uuid.UUID
    timezone: str
    currency: str
    period_preset: DashboardPeriodPreset
    period_start: date
    period_end: date
    generated_at: datetime
    transactions: DashboardTransactionSummary
    payments: DashboardPaymentMetrics


class AdminActionTask(BaseModel):
    """Actionable operational task item surfaced on the Administrator workspace."""

    id: str
    severity: str  # "critical" | "warning" | "info"
    title: str
    description: str
    href: str
    count: int


class AdminRecentMovementItem(BaseModel):
    """Recent operational stock movement item (no sensitive purchase cost/margin)."""

    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    unit: str
    movement_type: str
    quantity_change: int
    reason: str | None = None
    created_at: datetime


class AdminActiveShiftItem(BaseModel):
    """Currently open cashier shift visible to Store Administrators."""

    shift_id: uuid.UUID
    shift_number: str
    cashier_id: uuid.UUID
    cashier_name: str
    opened_at: datetime
    total_transactions_count: int


class AdminDashboardOverviewResponse(BaseModel):
    """Operational-only Administrator workspace overview (zero profit/margin/COGS/capital)."""

    store_id: uuid.UUID
    store_name: str
    timezone: str
    as_of_date: date
    generated_at: datetime
    transactions: DashboardTransactionSummary
    inventory: DashboardInventoryMetrics
    expiry: DashboardExpiryMetrics
    urgent_expiry_batches: list[InventoryBatchResponse]
    recent_movements: list[AdminRecentMovementItem]
    pending_ocr_count: int
    open_stock_counts_count: int
    active_shifts: list[AdminActiveShiftItem]
    alerts: DashboardActionableAlertsSummary
    action_tasks: list[AdminActionTask]


class CashierActiveShiftSummary(BaseModel):
    """Active open shift snapshot for the signed-in Cashier."""

    shift_id: uuid.UUID
    shift_number: str
    opened_at: datetime
    opening_cash: Decimal
    cash_sales_total: Decimal
    qris_sales_total: Decimal
    expected_cash: Decimal
    transactions_count: int
    pending_transactions_count: int


class CashierTodaySummary(BaseModel):
    """Today's transaction summary scoped strictly to the signed-in Cashier."""

    total_orders: int
    paid_count: int
    awaiting_payment_count: int
    cancelled_count: int
    cash_total: Decimal
    qris_total: Decimal
    total_collected: Decimal


class CashierRecentSaleItem(BaseModel):
    """Lightweight transaction item for Cashier quick-resume and receipt lookup."""

    id: uuid.UUID
    transaction_number: str | None
    status: str
    payment_method: str | None
    grand_total: Decimal
    currency: str
    item_count: int
    transaction_date: datetime


class CashierDashboardOverviewResponse(BaseModel):
    """Minimal, fast, shift-focused Cashier workspace overview."""

    store_id: uuid.UUID
    store_name: str
    cashier_id: uuid.UUID
    cashier_name: str
    timezone: str
    currency: str
    as_of_date: date
    generated_at: datetime
    active_shift: CashierActiveShiftSummary | None
    today_summary: CashierTodaySummary
    unfinished_sales: list[CashierRecentSaleItem]
    recent_sales: list[CashierRecentSaleItem]
