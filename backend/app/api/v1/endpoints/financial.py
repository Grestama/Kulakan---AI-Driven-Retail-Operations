"""Version 1 Financial Reporting, Expenses & Supplier Settlement endpoints (/api/v1/financial/*).

Covers Phase 11 functional requirements:
- FR-028: Daily Sales Summary & Operational Financial Reports
- FR-029: Operational Expense Recording (manual & verified Phase 10 OCR conversion)
- FR-030: Operational Profit Estimation (store-owned COGS + consignment split + expenses)
- FR-031: Supplier Profit-Sharing Reconciliation & Settlement Tracking (no auto bank transfer)
- FR-032: Store-Owner Report Approval & Auditable Post-Approval Revisions
- FR-033: Report Export (CSV spreadsheet with formula neutralization & PDF 1.4)
"""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, Depends, Header, Query, Response, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.financial.analytics_schemas import (
    AnalyticsPeriodMode,
    FinancialAnalyticsResponse,
    InputSourceFilter,
    ProductSortMetric,
    StockSourceFilter,
    TransactionDrilldownListResponse,
)
from app.modules.financial.enums import (
    ExpenseCategory,
    ExpenseStatus,
    FinancialReportStatus,
    FinancialReportType,
    ReportExportFormat,
    SettlementStatus,
)
from app.modules.financial.exceptions import InvalidFinancialDataError
from app.modules.financial.schemas import (
    ApproveFinancialReportRequest,
    CreateExpenseFromOCRRequest,
    CreateExpenseRequest,
    DisputeSettlementRequest,
    ExpenseListResponse,
    ExpenseResponse,
    FinancialReportDetailResponse,
    FinancialReportHistoryResponse,
    FinancialReportListResponse,
    PrepareFinancialReportRequest,
    RecordSettlementRequest,
    ReviseApprovedReportRequest,
    SalesSummaryResponse,
    SubmitReportForApprovalRequest,
    SupplierSettlementListResponse,
    SupplierSettlementResponse,
    UpdateExpenseRequest,
    VoidExpenseRequest,
)
from app.modules.financial.service import FinancialService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_expenses_manage = require_permissions(Permission.EXPENSES_MANAGE)
_require_expenses_read = require_any_permission(
    Permission.EXPENSES_MANAGE,
    Permission.REPORTS_READ,
)
_require_reports_read = require_permissions(Permission.REPORTS_READ)
_require_reports_approve = require_permissions(Permission.REPORTS_APPROVE)
_require_settlements_read_or_own = require_any_permission(
    Permission.REPORTS_READ,
    Permission.CONSIGNMENT_READ_OWN,
)


def _merge_idempotency_key(
    header_key: str | None,
    body_key: str | None,
) -> str | None:
    """Resolve Idempotency-Key header vs payload field without silent overrides."""
    cleaned_header = header_key.strip() if header_key is not None and header_key.strip() else None
    cleaned_body = body_key.strip() if body_key is not None and body_key.strip() else None
    if cleaned_header and cleaned_body and cleaned_header != cleaned_body:
        raise InvalidFinancialDataError(
            "Idempotency-Key header does not match payload idempotency_key."
        )
    return cleaned_body or cleaned_header


# ---- FR-029 Operational Expenses ----


@router.post(
    "/expenses",
    response_model=ExpenseResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_expense(
    payload: CreateExpenseRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_expenses_manage),
    db: Session = Depends(get_db_session),
) -> ExpenseResponse:
    """Record a store operational expense with optional idempotency replay protection."""
    resolved_key = _merge_idempotency_key(idempotency_key, payload.idempotency_key)
    effective_payload = (
        payload.model_copy(update={"idempotency_key": resolved_key})
        if resolved_key != payload.idempotency_key
        else payload
    )
    service = FinancialService(db)
    return service.create_expense(actor, effective_payload)


@router.post(
    "/expenses/from-ocr/{ocr_document_id}",
    response_model=ExpenseResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_expense_from_ocr(
    ocr_document_id: uuid.UUID,
    payload: CreateExpenseFromOCRRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_expenses_manage),
    db: Session = Depends(get_db_session),
) -> ExpenseResponse:
    """Convert an approved Phase 10 EXPENSE_RECEIPT OCR document into an official Expense."""
    resolved_key = _merge_idempotency_key(idempotency_key, payload.idempotency_key)
    effective_payload = (
        payload.model_copy(update={"idempotency_key": resolved_key})
        if resolved_key != payload.idempotency_key
        else payload
    )
    service = FinancialService(db)
    return service.create_expense_from_ocr(actor, ocr_document_id, effective_payload)


@router.get(
    "/expenses",
    response_model=ExpenseListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_expenses(
    period_start: date | None = Query(default=None),
    period_end: date | None = Query(default=None),
    category: ExpenseCategory | None = Query(default=None),
    expense_status: ExpenseStatus | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_expenses_read),
    db: Session = Depends(get_db_session),
) -> ExpenseListResponse:
    """List store operational expenses with period, category, and status filtering."""
    service = FinancialService(db)
    return service.list_expenses(
        actor,
        period_start=period_start,
        period_end=period_end,
        category=category,
        status=expense_status,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/expenses/{expense_id}",
    response_model=ExpenseResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_expense(
    expense_id: uuid.UUID,
    actor: AuthContext = Depends(_require_expenses_read),
    db: Session = Depends(get_db_session),
) -> ExpenseResponse:
    """Retrieve a single operational expense enforcing tenant store isolation."""
    service = FinancialService(db)
    return service.get_expense(actor, expense_id)


@router.patch(
    "/expenses/{expense_id}",
    response_model=ExpenseResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_expense(
    expense_id: uuid.UUID,
    payload: UpdateExpenseRequest,
    actor: AuthContext = Depends(_require_expenses_manage),
    db: Session = Depends(get_db_session),
) -> ExpenseResponse:
    """Update editable fields of a recorded operational expense with audit logging."""
    service = FinancialService(db)
    return service.update_expense(actor, expense_id, payload)


@router.post(
    "/expenses/{expense_id}/void",
    response_model=ExpenseResponse,
    dependencies=[Depends(require_store_scope)],
)
def void_expense(
    expense_id: uuid.UUID,
    payload: VoidExpenseRequest,
    actor: AuthContext = Depends(_require_expenses_manage),
    db: Session = Depends(get_db_session),
) -> ExpenseResponse:
    """Auditably void an operational expense without physically deleting historical records."""
    service = FinancialService(db)
    return service.void_expense(actor, expense_id, payload)


# ---- FR-028 Daily Sales & Period Summary ----


@router.get(
    "/sales-summary",
    response_model=SalesSummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_sales_summary(
    period_start: date = Query(...),
    period_end: date = Query(...),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> SalesSummaryResponse:
    """Compute a read-only period sales summary strictly from verified paid transactions."""
    service = FinancialService(db)
    return service.get_sales_summary(
        actor,
        period_start=period_start,
        period_end=period_end,
        store_id=store_id,
    )


# ---- Financial Intelligence Dashboard & BI Analytics ----


@router.get(
    "/analytics",
    response_model=FinancialAnalyticsResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_financial_analytics(
    mode: AnalyticsPeriodMode = Query(default=AnalyticsPeriodMode.MONTHLY),
    anchor_date: date | None = Query(default=None),
    period_start: date | None = Query(default=None),
    period_end: date | None = Query(default=None),
    monthly_granularity: Literal["day", "week"] = Query(default="day"),
    compare: bool = Query(default=True),
    category: str | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    input_source: InputSourceFilter | None = Query(default=None),
    stock_source: StockSourceFilter | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    tx_status: str | None = Query(default=None),
    product_sort: ProductSortMetric = Query(default=ProductSortMetric.QUANTITY),
    include_zero_sales: bool = Query(default=True),
    top_limit: int = Query(default=8, ge=1, le=50),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> FinancialAnalyticsResponse:
    """Compute unified read-only Financial BI analytics strictly from verified actual data."""
    service = FinancialService(db)
    return service.get_analytics(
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
        tx_status=tx_status,
        product_sort=product_sort,
        include_zero_sales=include_zero_sales,
        top_limit=top_limit,
        store_id=store_id,
    )


@router.get(
    "/analytics/transactions",
    response_model=TransactionDrilldownListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_financial_analytics_transactions(
    mode: AnalyticsPeriodMode = Query(default=AnalyticsPeriodMode.MONTHLY),
    anchor_date: date | None = Query(default=None),
    period_start: date | None = Query(default=None),
    period_end: date | None = Query(default=None),
    monthly_granularity: Literal["day", "week"] = Query(default="day"),
    bucket_key: str | None = Query(default=None),
    category: str | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    input_source: InputSourceFilter | None = Query(default=None),
    stock_source: StockSourceFilter | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    tx_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    sort_by: Literal["date", "net_sales", "gross_sales", "items"] = Query(default="date"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> TransactionDrilldownListResponse:
    """List paginated, searchable, sortable transactions backing the active BI analytics view."""
    service = FinancialService(db)
    return service.list_drilldown_transactions(
        actor,
        mode=mode,
        anchor_date=anchor_date,
        period_start=period_start,
        period_end=period_end,
        monthly_granularity=monthly_granularity,
        bucket_key=bucket_key,
        category=category,
        product_id=product_id,
        payment_method=payment_method,
        input_source=input_source,
        stock_source=stock_source,
        supplier_id=supplier_id,
        tx_status=tx_status,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/analytics/export",
    dependencies=[Depends(require_store_scope)],
)
def export_financial_analytics(
    export_format: ReportExportFormat = Query(..., alias="format"),
    mode: AnalyticsPeriodMode = Query(default=AnalyticsPeriodMode.MONTHLY),
    anchor_date: date | None = Query(default=None),
    period_start: date | None = Query(default=None),
    period_end: date | None = Query(default=None),
    monthly_granularity: Literal["day", "week"] = Query(default="day"),
    compare: bool = Query(default=True),
    category: str | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    input_source: InputSourceFilter | None = Query(default=None),
    stock_source: StockSourceFilter | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    product_sort: ProductSortMetric = Query(default=ProductSortMetric.QUANTITY),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> Response:
    """Export the exact active filtered Financial BI view as UTF-8-BOM CSV or PDF 1.4."""
    service = FinancialService(db)
    content, media_type, filename = service.export_analytics(
        actor,
        export_format=export_format,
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
        store_id=store_id,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---- FR-028, FR-030, FR-032, FR-033 Financial Reports, Approval & Exports ----


@router.post(
    "/reports",
    response_model=FinancialReportDetailResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def prepare_report(
    payload: PrepareFinancialReportRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> FinancialReportDetailResponse:
    """Prepare a deterministic draft operational financial report & supplier statements."""
    resolved_key = _merge_idempotency_key(idempotency_key, payload.idempotency_key)
    effective_payload = (
        payload.model_copy(update={"idempotency_key": resolved_key})
        if resolved_key != payload.idempotency_key
        else payload
    )
    service = FinancialService(db)
    return service.prepare_report(actor, effective_payload)


@router.get(
    "/reports",
    response_model=FinancialReportListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_reports(
    report_type: FinancialReportType | None = Query(default=None),
    report_status: FinancialReportStatus | None = Query(default=None, alias="status"),
    period_start: date | None = Query(default=None),
    period_end: date | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> FinancialReportListResponse:
    """List prepared, approved, and superseded operational financial reports for the store."""
    service = FinancialService(db)
    return service.list_reports(
        actor,
        report_type=report_type,
        status=report_status,
        period_start=period_start,
        period_end=period_end,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/reports/{report_id}",
    response_model=FinancialReportDetailResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_report(
    report_id: uuid.UUID,
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> FinancialReportDetailResponse:
    """Inspect a full operational financial report with snapshot, settlements & audit trail."""
    service = FinancialService(db)
    return service.get_report(actor, report_id)


@router.post(
    "/reports/{report_id}/refresh",
    response_model=FinancialReportDetailResponse,
    dependencies=[Depends(require_store_scope)],
)
def refresh_draft_report(
    report_id: uuid.UUID,
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> FinancialReportDetailResponse:
    """Recalculate an unapproved draft/pending report; strictly rejects approved/superseded."""
    service = FinancialService(db)
    return service.refresh_draft_report(actor, report_id)


@router.post(
    "/reports/{report_id}/submit",
    response_model=FinancialReportDetailResponse,
    dependencies=[Depends(require_store_scope)],
)
def submit_report_for_approval(
    report_id: uuid.UUID,
    payload: SubmitReportForApprovalRequest = Body(default_factory=SubmitReportForApprovalRequest),
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> FinancialReportDetailResponse:
    """Transition a draft operational financial report to pending_approval."""
    service = FinancialService(db)
    return service.submit_for_approval(actor, report_id, payload)


@router.post(
    "/reports/{report_id}/approve",
    response_model=FinancialReportDetailResponse,
    dependencies=[Depends(require_store_scope)],
)
def approve_report(
    report_id: uuid.UUID,
    payload: ApproveFinancialReportRequest = Body(default_factory=ApproveFinancialReportRequest),
    actor: AuthContext = Depends(_require_reports_approve),
    db: Session = Depends(get_db_session),
) -> FinancialReportDetailResponse:
    """Formally approve an operational financial report (store_owner only, FR-032)."""
    service = FinancialService(db)
    return service.approve_report(actor, report_id, payload)


@router.post(
    "/reports/{report_id}/revise",
    response_model=FinancialReportDetailResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def revise_approved_report(
    report_id: uuid.UUID,
    payload: ReviseApprovedReportRequest,
    actor: AuthContext = Depends(_require_reports_approve),
    db: Session = Depends(get_db_session),
) -> FinancialReportDetailResponse:
    """Create an auditable v+1 revision superseding an approved report (store_owner only)."""
    service = FinancialService(db)
    return service.revise_approved_report(actor, report_id, payload)


@router.get(
    "/reports/{report_id}/history",
    response_model=FinancialReportHistoryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_report_history(
    report_id: uuid.UUID,
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> FinancialReportHistoryResponse:
    """Retrieve append-only revision, approval, settlement, and export audit history."""
    service = FinancialService(db)
    return service.get_report_history(actor, report_id)


@router.get(
    "/reports/{report_id}/export",
    dependencies=[Depends(require_store_scope)],
)
def export_report(
    report_id: uuid.UUID,
    export_format: ReportExportFormat = Query(..., alias="format"),
    actor: AuthContext = Depends(_require_reports_read),
    db: Session = Depends(get_db_session),
) -> Response:
    """Export an operational financial report as UTF-8-BOM CSV or PDF 1.4 (FR-033)."""
    service = FinancialService(db)
    content, media_type, filename = service.export_report(
        actor,
        report_id,
        export_format=export_format,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---- FR-031 Supplier Profit-Sharing Reconciliation & Settlements ----


@router.get(
    "/settlements",
    response_model=SupplierSettlementListResponse,
)
def list_settlements(
    supplier_id: uuid.UUID | None = Query(default=None),
    financial_report_id: uuid.UUID | None = Query(default=None),
    settlement_status: SettlementStatus | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_settlements_read_or_own),
    db: Session = Depends(get_db_session),
) -> SupplierSettlementListResponse:
    """List supplier settlement statements (suppliers see own approved-report statements only)."""
    service = FinancialService(db)
    return service.list_settlements(
        actor,
        supplier_id=supplier_id,
        financial_report_id=financial_report_id,
        status=settlement_status,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/settlements/{statement_id}",
    response_model=SupplierSettlementResponse,
)
def get_settlement(
    statement_id: uuid.UUID,
    actor: AuthContext = Depends(_require_settlements_read_or_own),
    db: Session = Depends(get_db_session),
) -> SupplierSettlementResponse:
    """Inspect a supplier settlement statement with line-level sale/batch/agreement provenance."""
    service = FinancialService(db)
    return service.get_settlement(actor, statement_id)


@router.post(
    "/settlements/{statement_id}/settle",
    response_model=SupplierSettlementResponse,
    dependencies=[Depends(require_store_scope)],
)
def record_settlement(
    statement_id: uuid.UUID,
    payload: RecordSettlementRequest,
    actor: AuthContext = Depends(_require_reports_approve),
    db: Session = Depends(get_db_session),
) -> SupplierSettlementResponse:
    """Record manual settlement completion for an approved report's supplier statement."""
    service = FinancialService(db)
    return service.record_settlement(actor, statement_id, payload)


@router.post(
    "/settlements/{statement_id}/dispute",
    response_model=SupplierSettlementResponse,
    dependencies=[Depends(require_store_scope)],
)
def dispute_settlement(
    statement_id: uuid.UUID,
    payload: DisputeSettlementRequest,
    actor: AuthContext = Depends(_require_reports_approve),
    db: Session = Depends(get_db_session),
) -> SupplierSettlementResponse:
    """Mark a supplier settlement statement as disputed for reconciliation review."""
    service = FinancialService(db)
    return service.dispute_settlement(actor, statement_id, payload)
