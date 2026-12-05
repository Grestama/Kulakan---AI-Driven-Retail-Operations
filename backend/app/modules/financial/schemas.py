"""Strict Pydantic v2 request and response schemas for Phase 11 Financial Reporting."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.financial.enums import (
    COGSCompletenessStatus,
    ExpenseCategory,
    ExpensePaymentMethod,
    ExpenseStatus,
    FinancialReportStatus,
    FinancialReportType,
    SettlementLineType,
    SettlementMethod,
    SettlementStatus,
)


def _reject_bool_decimal(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Monetary value must be numeric, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Use exact decimal string or integer for monetary amounts, not float.")
    return value


# ---- Expense Schemas (FR-029) ----


class CreateExpenseRequest(BaseModel):
    """Record a store operational expense (FR-029)."""

    model_config = ConfigDict(extra="forbid")

    expense_date: date
    category: ExpenseCategory
    description: str = Field(min_length=2, max_length=500)
    amount: Decimal = Field(gt=Decimal("0.00"))
    payment_method: ExpensePaymentMethod = ExpensePaymentMethod.CASH
    vendor_name: str | None = Field(default=None, max_length=200)
    reference_number: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def _validate_amount(cls, value: Any) -> Any:
        return _reject_bool_decimal(value)


class CreateExpenseFromOCRRequest(BaseModel):
    """Convert an approved Phase 10 EXPENSE_RECEIPT OCR document into an official Expense."""

    model_config = ConfigDict(extra="forbid")

    category: ExpenseCategory
    payment_method: ExpensePaymentMethod = ExpensePaymentMethod.CASH
    description: str | None = Field(default=None, min_length=2, max_length=500)
    expense_date_override: date | None = None
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class UpdateExpenseRequest(BaseModel):
    """Update editable fields of a recorded operational expense."""

    model_config = ConfigDict(extra="forbid")

    expense_date: date | None = None
    category: ExpenseCategory | None = None
    description: str | None = Field(default=None, min_length=2, max_length=500)
    amount: Decimal | None = Field(default=None, gt=Decimal("0.00"))
    payment_method: ExpensePaymentMethod | None = None
    vendor_name: str | None = Field(default=None, max_length=200)
    reference_number: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)
    change_reason: str | None = Field(default=None, max_length=500)

    @field_validator("amount", mode="before")
    @classmethod
    def _validate_amount(cls, value: Any) -> Any:
        return _reject_bool_decimal(value)


class VoidExpenseRequest(BaseModel):
    """Auditably void an operational expense without deleting historical records."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class ExpenseResponse(BaseModel):
    """Operational expense record response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    expense_number: str
    expense_date: date
    category: ExpenseCategory
    description: str
    vendor_name: str | None
    amount: Decimal
    currency: str
    payment_method: ExpensePaymentMethod
    reference_number: str | None
    ocr_document_id: uuid.UUID | None
    status: ExpenseStatus
    notes: str | None
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None
    voided_by: uuid.UUID | None
    voided_at: datetime | None
    void_reason: str | None
    created_at: datetime
    updated_at: datetime


class ExpenseListResponse(BaseModel):
    """Paginated list of operational expenses."""

    items: list[ExpenseResponse]
    total: int
    total_recorded_amount: Decimal
    offset: int
    limit: int


# ---- Daily Sales & Period Summary Schemas (FR-028) ----


class DailySalesBucketResponse(BaseModel):
    """Single business-day breakdown inside a sales summary or financial report."""

    business_date: date
    verified_transaction_count: int
    units_sold: int
    gross_sales: Decimal
    net_sales: Decimal
    payments_received: Decimal


class PaymentMethodBreakdownResponse(BaseModel):
    """Verified cash/digital payment breakdown by payment method."""

    payment_method: str
    transaction_count: int
    amount_received: Decimal


class ProductSalesSummaryResponse(BaseModel):
    """Per-product verified sales summary distinguishing store-owned vs consignment units."""

    product_id: uuid.UUID
    product_name: str
    units_sold: int
    store_owned_units: int
    consignment_units: int
    unallocated_units: int
    gross_sales: Decimal
    net_sales: Decimal


class DataQualityWarning(BaseModel):
    """Explicit warning surfacing incomplete cost data, unresolved terms, or mismatches."""

    code: str
    severity: str  # "warning" | "blocking"
    message: str
    reference_type: str | None = None
    reference_id: str | None = None


class SalesSummaryResponse(BaseModel):
    """Read-only period sales summary strictly based on verified paid transactions (FR-028)."""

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
    payment_method_breakdown: list[PaymentMethodBreakdownResponse]
    daily_breakdown: list[DailySalesBucketResponse]
    product_breakdown: list[ProductSalesSummaryResponse]
    warnings: list[DataQualityWarning]


# ---- Supplier Settlement Schemas (FR-031) ----


class SettlementLineResponse(BaseModel):
    """Traceable line item tying a sold batch or adjustment to its consignment agreement."""

    id: uuid.UUID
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
    note: str | None
    created_at: datetime


class SupplierSettlementResponse(BaseModel):
    """Supplier profit-sharing reconciliation statement (PRD SettlementStatement)."""

    id: uuid.UUID
    store_id: uuid.UUID
    financial_report_id: uuid.UUID
    financial_report_status: FinancialReportStatus
    supplier_id: uuid.UUID
    supplier_code: str | None
    supplier_name: str | None
    statement_number: str
    period_start: date
    period_end: date
    currency: str
    status: SettlementStatus
    consignment_units_sold: int
    consignment_units_returned: int
    consignment_units_damaged: int
    gross_consignment_sales: Decimal
    discount_adjustment: Decimal
    return_damage_adjustment: Decimal
    net_consignment_sales: Decimal
    supplier_entitlement_amount: Decimal
    store_commission_amount: Decimal
    has_unresolved_terms: bool
    unresolved_issues: list[dict[str, Any]]
    agreement_snapshots: list[dict[str, Any]]
    settled_by: uuid.UUID | None
    settled_at: datetime | None
    settlement_method: SettlementMethod | None
    settlement_reference: str | None
    settlement_note: str | None
    lines: list[SettlementLineResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class SupplierSettlementListResponse(BaseModel):
    """Paginated list of supplier settlement statements."""

    items: list[SupplierSettlementResponse]
    total: int
    offset: int
    limit: int


class RecordSettlementRequest(BaseModel):
    """Record manual supplier payout/settlement after parent report approval (no bank transfer)."""

    model_config = ConfigDict(extra="forbid")

    settlement_method: SettlementMethod
    settlement_reference: str | None = Field(default=None, max_length=128)
    settlement_note: str | None = Field(default=None, max_length=500)


class DisputeSettlementRequest(BaseModel):
    """Flag a supplier settlement statement as disputed for reconciliation review."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


# ---- Financial Report Lifecycle & Approval Schemas (FR-028, FR-030, FR-032) ----


class PrepareFinancialReportRequest(BaseModel):
    """Prepare a deterministic draft operational financial report for a date period."""

    model_config = ConfigDict(extra="forbid")

    report_type: FinancialReportType = FinancialReportType.DAILY
    period_start: date
    period_end: date
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None


class SubmitReportForApprovalRequest(BaseModel):
    """Submit a prepared draft report for store owner review & approval."""

    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=500)


class ApproveFinancialReportRequest(BaseModel):
    """Explicit store-owner approval finalizing an operational financial report (FR-032)."""

    model_config = ConfigDict(extra="forbid")

    approval_note: str | None = Field(default=None, max_length=500)
    acknowledge_unresolved_warnings: bool = False


class ReviseApprovedReportRequest(BaseModel):
    """Create an auditable post-approval revision superseding an approved report."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=5, max_length=500)


class FinancialReportRevisionResponse(BaseModel):
    """Append-only revision/audit event for a financial report."""

    id: uuid.UUID
    financial_report_id: uuid.UUID
    action: str
    previous_status: str | None
    new_status: str | None
    changed_data: dict[str, Any] | None
    reason: str | None
    actor_id: uuid.UUID | None
    created_at: datetime


class FinancialReportSummaryResponse(BaseModel):
    """Summary view of a prepared or approved operational financial report."""

    id: uuid.UUID
    store_id: uuid.UUID
    report_number: str
    report_type: FinancialReportType
    period_start: date
    period_end: date
    timezone: str
    currency: str
    status: FinancialReportStatus
    version: int
    parent_report_id: uuid.UUID | None
    revision_reason: str | None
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
    data_quality_warnings: list[dict[str, Any]]
    prepared_by: uuid.UUID | None
    prepared_at: datetime
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    approval_note: str | None
    superseded_by_report_id: uuid.UUID | None
    superseded_at: datetime | None
    operational_disclaimer: str
    created_at: datetime
    updated_at: datetime


class FinancialReportDetailResponse(FinancialReportSummaryResponse):
    """Full operational report view including snapshot details, settlements & revisions."""

    report_snapshot: dict[str, Any]
    settlement_statements: list[SupplierSettlementResponse]
    revisions: list[FinancialReportRevisionResponse]


class FinancialReportListResponse(BaseModel):
    """Paginated list of store financial reports."""

    items: list[FinancialReportSummaryResponse]
    total: int
    offset: int
    limit: int


class FinancialReportHistoryResponse(BaseModel):
    """Revision and approval audit history for a single financial report."""

    report_id: uuid.UUID
    report_number: str
    status: FinancialReportStatus
    version: int
    revisions: list[FinancialReportRevisionResponse]
