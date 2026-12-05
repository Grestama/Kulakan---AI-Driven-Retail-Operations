"""Serializers converting Phase 11 ORM models into fixed-point API response DTOs."""

from app.db.models.financial import (
    Expense,
    FinancialReport,
    FinancialReportRevision,
    SupplierSettlementLine,
    SupplierSettlementStatement,
)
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
from app.modules.financial.schemas import (
    ExpenseResponse,
    FinancialReportDetailResponse,
    FinancialReportRevisionResponse,
    FinancialReportSummaryResponse,
    SettlementLineResponse,
    SupplierSettlementResponse,
)

OPERATIONAL_REPORT_DISCLAIMER = (
    "Laporan ini merupakan laporan operasional manajemen Kulakan berdasarkan transaksi "
    "tervalidasi dan pengeluaran tercatat, bukan laporan akuntansi formal atau pelaporan pajak."
)


def to_expense_response(expense: Expense) -> ExpenseResponse:
    return ExpenseResponse(
        id=expense.id,
        store_id=expense.store_id,
        expense_number=expense.expense_number,
        expense_date=expense.expense_date,
        category=ExpenseCategory(expense.category),
        description=expense.description,
        vendor_name=expense.vendor_name,
        amount=expense.amount,
        currency=expense.currency,
        payment_method=ExpensePaymentMethod(expense.payment_method),
        reference_number=expense.reference_number,
        ocr_document_id=expense.ocr_document_id,
        status=ExpenseStatus(expense.status),
        notes=expense.notes,
        created_by=expense.created_by,
        updated_by=expense.updated_by,
        voided_by=expense.voided_by,
        voided_at=expense.voided_at,
        void_reason=expense.void_reason,
        created_at=expense.created_at,
        updated_at=expense.updated_at,
    )


def to_settlement_line_response(line: SupplierSettlementLine) -> SettlementLineResponse:
    return SettlementLineResponse(
        id=line.id,
        sale_id=line.sale_id,
        sale_item_id=line.sale_item_id,
        stock_movement_id=line.stock_movement_id,
        batch_id=line.batch_id,
        product_id=line.product_id,
        agreement_id=line.agreement_id,
        agreement_version=line.agreement_version,
        line_type=SettlementLineType(line.line_type),
        product_name_snapshot=line.product_name_snapshot,
        quantity=line.quantity,
        unit_sale_price=line.unit_sale_price,
        gross_amount=line.gross_amount,
        net_amount=line.net_amount,
        sharing_scheme=line.sharing_scheme,
        supplier_rate_pct=line.supplier_rate_pct,
        store_rate_pct=line.store_rate_pct,
        supplier_share_amount=line.supplier_share_amount,
        store_commission_amount=line.store_commission_amount,
        note=line.note,
        created_at=line.created_at,
    )


def to_settlement_response(
    statement: SupplierSettlementStatement,
    *,
    include_lines: bool = True,
) -> SupplierSettlementResponse:
    report_status = (
        FinancialReportStatus(statement.financial_report.status)
        if statement.financial_report is not None
        else FinancialReportStatus.DRAFT
    )
    supplier = statement.supplier
    return SupplierSettlementResponse(
        id=statement.id,
        store_id=statement.store_id,
        financial_report_id=statement.financial_report_id,
        financial_report_status=report_status,
        supplier_id=statement.supplier_id,
        supplier_code=supplier.supplier_code if supplier is not None else None,
        supplier_name=supplier.name if supplier is not None else None,
        statement_number=statement.statement_number,
        period_start=statement.period_start,
        period_end=statement.period_end,
        currency=statement.currency,
        status=SettlementStatus(statement.status),
        consignment_units_sold=statement.consignment_units_sold,
        consignment_units_returned=statement.consignment_units_returned,
        consignment_units_damaged=statement.consignment_units_damaged,
        gross_consignment_sales=statement.gross_consignment_sales,
        discount_adjustment=statement.discount_adjustment,
        return_damage_adjustment=statement.return_damage_adjustment,
        net_consignment_sales=statement.net_consignment_sales,
        supplier_entitlement_amount=statement.supplier_entitlement_amount,
        store_commission_amount=statement.store_commission_amount,
        has_unresolved_terms=statement.has_unresolved_terms,
        unresolved_issues=list(statement.unresolved_issues_json or []),
        agreement_snapshots=list(statement.agreement_snapshots_json or []),
        settled_by=statement.settled_by,
        settled_at=statement.settled_at,
        settlement_method=(
            SettlementMethod(statement.settlement_method)
            if statement.settlement_method is not None
            else None
        ),
        settlement_reference=statement.settlement_reference,
        settlement_note=statement.settlement_note,
        lines=(
            [to_settlement_line_response(line) for line in statement.lines] if include_lines else []
        ),
        created_at=statement.created_at,
        updated_at=statement.updated_at,
    )


def to_revision_response(revision: FinancialReportRevision) -> FinancialReportRevisionResponse:
    return FinancialReportRevisionResponse(
        id=revision.id,
        financial_report_id=revision.financial_report_id,
        action=revision.action,
        previous_status=revision.previous_status,
        new_status=revision.new_status,
        changed_data=revision.changed_data_json,
        reason=revision.reason,
        actor_id=revision.actor_id,
        created_at=revision.created_at,
    )


def to_report_summary_response(report: FinancialReport) -> FinancialReportSummaryResponse:
    return FinancialReportSummaryResponse(
        id=report.id,
        store_id=report.store_id,
        report_number=report.report_number,
        report_type=FinancialReportType(report.report_type),
        period_start=report.period_start,
        period_end=report.period_end,
        timezone=report.timezone,
        currency=report.currency,
        status=FinancialReportStatus(report.status),
        version=report.version,
        parent_report_id=report.parent_report_id,
        revision_reason=report.revision_reason,
        verified_transaction_count=report.verified_transaction_count,
        excluded_unverified_transaction_count=report.excluded_unverified_transaction_count,
        total_units_sold=report.total_units_sold,
        gross_sales=report.gross_sales,
        discount_total=report.discount_total,
        returns_adjustment_total=report.returns_adjustment_total,
        net_sales=report.net_sales,
        cash_payments_received=report.cash_payments_received,
        digital_payments_received=report.digital_payments_received,
        total_payments_received=report.total_payments_received,
        store_owned_net_sales=report.store_owned_net_sales,
        consignment_net_sales=report.consignment_net_sales,
        store_owned_cogs=report.store_owned_cogs,
        supplier_entitlement_total=report.supplier_entitlement_total,
        store_consignment_commission=report.store_consignment_commission,
        gross_profit=report.gross_profit,
        total_operating_expenses=report.total_operating_expenses,
        estimated_net_profit=report.estimated_net_profit,
        cogs_completeness_status=COGSCompletenessStatus(report.cogs_completeness_status),
        missing_cost_units_count=report.missing_cost_units_count,
        has_unresolved_issues=report.has_unresolved_issues,
        data_quality_warnings=list(report.data_quality_warnings_json or []),
        prepared_by=report.prepared_by,
        prepared_at=report.prepared_at,
        approved_by=report.approved_by,
        approved_at=report.approved_at,
        approval_note=report.approval_note,
        superseded_by_report_id=report.superseded_by_report_id,
        superseded_at=report.superseded_at,
        operational_disclaimer=OPERATIONAL_REPORT_DISCLAIMER,
        created_at=report.created_at,
        updated_at=report.updated_at,
    )


def to_report_detail_response(report: FinancialReport) -> FinancialReportDetailResponse:
    summary = to_report_summary_response(report)
    return FinancialReportDetailResponse(
        **summary.model_dump(),
        report_snapshot=dict(report.report_snapshot_json or {}),
        settlement_statements=[
            to_settlement_response(st, include_lines=True) for st in report.settlement_statements
        ],
        revisions=[to_revision_response(rev) for rev in report.revisions],
    )
