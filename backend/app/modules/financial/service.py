"""Unified FinancialService facade coordinating expenses, summaries, reports & exports."""

import uuid
from datetime import date
from typing import Literal

from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext
from app.modules.financial.analytics_schemas import (
    AnalyticsPeriodMode,
    FinancialAnalyticsResponse,
    InputSourceFilter,
    ProductSortMetric,
    StockSourceFilter,
    TransactionDrilldownListResponse,
)
from app.modules.financial.analytics_service import FinancialAnalyticsService
from app.modules.financial.enums import (
    ExpenseCategory,
    ExpenseStatus,
    FinancialReportStatus,
    FinancialReportType,
    ReportExportFormat,
    SettlementStatus,
)
from app.modules.financial.expense_service import ExpenseService
from app.modules.financial.export_service import FinancialExportService
from app.modules.financial.report_service import FinancialReportService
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


class FinancialService:
    """Application facade for Phase 11 Financial Reporting, Expenses & Supplier Settlement."""

    def __init__(self, session: Session) -> None:
        self._expenses = ExpenseService(session)
        self._reports = FinancialReportService(session)
        self._exports = FinancialExportService(session)
        self._analytics = FinancialAnalyticsService(session)

    # Expenses (FR-029)
    def create_expense(
        self,
        actor: AuthContext,
        payload: CreateExpenseRequest,
    ) -> ExpenseResponse:
        return self._expenses.create_expense(actor, payload)

    def create_expense_from_ocr(
        self,
        actor: AuthContext,
        ocr_document_id: uuid.UUID,
        payload: CreateExpenseFromOCRRequest,
    ) -> ExpenseResponse:
        return self._expenses.create_expense_from_ocr(actor, ocr_document_id, payload)

    def update_expense(
        self,
        actor: AuthContext,
        expense_id: uuid.UUID,
        payload: UpdateExpenseRequest,
    ) -> ExpenseResponse:
        return self._expenses.update_expense(actor, expense_id, payload)

    def void_expense(
        self,
        actor: AuthContext,
        expense_id: uuid.UUID,
        payload: VoidExpenseRequest,
    ) -> ExpenseResponse:
        return self._expenses.void_expense(actor, expense_id, payload)

    def get_expense(self, actor: AuthContext, expense_id: uuid.UUID) -> ExpenseResponse:
        return self._expenses.get_expense(actor, expense_id)

    def list_expenses(
        self,
        actor: AuthContext,
        *,
        period_start: date | None = None,
        period_end: date | None = None,
        category: ExpenseCategory | None = None,
        status: ExpenseStatus | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
    ) -> ExpenseListResponse:
        return self._expenses.list_expenses(
            actor,
            period_start=period_start,
            period_end=period_end,
            category=category,
            status=status,
            offset=offset,
            limit=limit,
            store_id=store_id,
        )

    # Sales Summary (FR-028)
    def get_sales_summary(
        self,
        actor: AuthContext,
        *,
        period_start: date,
        period_end: date,
        store_id: uuid.UUID | None = None,
    ) -> SalesSummaryResponse:
        return self._reports.get_sales_summary(
            actor,
            period_start=period_start,
            period_end=period_end,
            store_id=store_id,
        )

    # Financial Reports & Approval (FR-028, FR-030, FR-032)
    def prepare_report(
        self,
        actor: AuthContext,
        payload: PrepareFinancialReportRequest,
    ) -> FinancialReportDetailResponse:
        return self._reports.prepare_report(actor, payload)

    def refresh_draft_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
    ) -> FinancialReportDetailResponse:
        return self._reports.refresh_draft_report(actor, report_id)

    def submit_for_approval(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
        payload: SubmitReportForApprovalRequest,
    ) -> FinancialReportDetailResponse:
        return self._reports.submit_for_approval(actor, report_id, payload)

    def approve_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
        payload: ApproveFinancialReportRequest,
    ) -> FinancialReportDetailResponse:
        return self._reports.approve_report(actor, report_id, payload)

    def revise_approved_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
        payload: ReviseApprovedReportRequest,
    ) -> FinancialReportDetailResponse:
        return self._reports.revise_approved_report(actor, report_id, payload)

    def get_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
    ) -> FinancialReportDetailResponse:
        return self._reports.get_report(actor, report_id)

    def list_reports(
        self,
        actor: AuthContext,
        *,
        report_type: FinancialReportType | None = None,
        status: FinancialReportStatus | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
    ) -> FinancialReportListResponse:
        return self._reports.list_reports(
            actor,
            report_type=report_type,
            status=status,
            period_start=period_start,
            period_end=period_end,
            offset=offset,
            limit=limit,
            store_id=store_id,
        )

    def get_report_history(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
    ) -> FinancialReportHistoryResponse:
        return self._reports.get_report_history(actor, report_id)

    # Supplier Settlements (FR-031)
    def list_settlements(
        self,
        actor: AuthContext,
        *,
        supplier_id: uuid.UUID | None = None,
        financial_report_id: uuid.UUID | None = None,
        status: SettlementStatus | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
    ) -> SupplierSettlementListResponse:
        return self._reports.list_settlements(
            actor,
            supplier_id=supplier_id,
            financial_report_id=financial_report_id,
            status=status,
            offset=offset,
            limit=limit,
            store_id=store_id,
        )

    def get_settlement(
        self,
        actor: AuthContext,
        statement_id: uuid.UUID,
    ) -> SupplierSettlementResponse:
        return self._reports.get_settlement(actor, statement_id)

    def record_settlement(
        self,
        actor: AuthContext,
        statement_id: uuid.UUID,
        payload: RecordSettlementRequest,
    ) -> SupplierSettlementResponse:
        return self._reports.record_settlement(actor, statement_id, payload)

    def dispute_settlement(
        self,
        actor: AuthContext,
        statement_id: uuid.UUID,
        payload: DisputeSettlementRequest,
    ) -> SupplierSettlementResponse:
        return self._reports.dispute_settlement(actor, statement_id, payload)

    # Exports (FR-033)
    def export_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
        *,
        export_format: ReportExportFormat,
    ) -> tuple[bytes, str, str]:
        return self._exports.export_report(actor, report_id, export_format=export_format)

    # Financial Intelligence Dashboard & BI Analytics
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
        return self._analytics.get_analytics(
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
        return self._analytics.list_drilldown_transactions(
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
        return self._analytics.export_analytics(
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
