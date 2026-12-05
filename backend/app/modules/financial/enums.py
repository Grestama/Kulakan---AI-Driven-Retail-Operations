"""Canonical Phase 11 Financial Reporting & Supplier Settlement enums and lifecycle guards."""

from enum import StrEnum


class ExpenseCategory(StrEnum):
    """Operational expense categories aligned with MSME souvenir store operations (FR-029)."""

    UTILITIES = "utilities"
    PACKAGING = "packaging"
    SUPPLIES = "supplies"
    RENT = "rent"
    TRANSPORT = "transport"
    LABOR = "labor"
    MAINTENANCE = "maintenance"
    MARKETING = "marketing"
    STORE_PURCHASE = "store_purchase"
    OTHER = "other"


class ExpensePaymentMethod(StrEnum):
    """Payment channel used to pay an operational expense."""

    CASH = "cash"
    BANK_TRANSFER = "bank_transfer"
    QRIS = "qris"
    E_WALLET = "e_wallet"
    OTHER = "other"


class ExpenseStatus(StrEnum):
    """Lifecycle status of an operational Expense record (voided rows remain auditable)."""

    RECORDED = "recorded"
    VOIDED = "voided"


class FinancialReportType(StrEnum):
    """Reporting period classification aligned with FR-028."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    CUSTOM = "custom"


class FinancialReportStatus(StrEnum):
    """Explicit traceable lifecycle of a FinancialReport (FR-032)."""

    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    SUPERSEDED = "superseded"


class COGSCompletenessStatus(StrEnum):
    """Honest disclosure of whether every sold store-owned unit has a recorded unit_cost."""

    COMPLETE = "complete"
    INCOMPLETE_MISSING_UNIT_COST = "incomplete_missing_unit_cost"
    NOT_APPLICABLE = "not_applicable"


class SettlementStatus(StrEnum):
    """Supplier settlement statement lifecycle (cannot reach settled before report approval)."""

    DRAFT = "draft"
    READY_FOR_SETTLEMENT = "ready_for_settlement"
    SETTLED = "settled"
    DISPUTED = "disputed"
    SUPERSEDED = "superseded"


class SettlementMethod(StrEnum):
    """Manual settlement record method (Kulakan does NOT initiate automatic bank transfers)."""

    CASH = "cash"
    BANK_TRANSFER_MANUAL = "bank_transfer_manual"
    OTHER = "other"


class SettlementLineType(StrEnum):
    """Line item classification inside a SupplierSettlementStatement."""

    SALE = "sale"
    DAMAGE_ADJUSTMENT = "damage_adjustment"
    RETURN_ADJUSTMENT = "return_adjustment"
    UNRESOLVED = "unresolved"


class ReportExportFormat(StrEnum):
    """Supported export formats for FR-033."""

    CSV = "csv"
    PDF = "pdf"


VALID_REPORT_TRANSITIONS: dict[FinancialReportStatus, frozenset[FinancialReportStatus]] = {
    FinancialReportStatus.DRAFT: frozenset(
        {
            FinancialReportStatus.PENDING_APPROVAL,
            FinancialReportStatus.APPROVED,
            FinancialReportStatus.SUPERSEDED,
        }
    ),
    FinancialReportStatus.PENDING_APPROVAL: frozenset(
        {
            FinancialReportStatus.DRAFT,
            FinancialReportStatus.APPROVED,
            FinancialReportStatus.SUPERSEDED,
        }
    ),
    # Approved reports are immutable in place; post-approval changes create a new revision
    # that transitions the prior approved report strictly to SUPERSEDED.
    FinancialReportStatus.APPROVED: frozenset({FinancialReportStatus.SUPERSEDED}),
    FinancialReportStatus.SUPERSEDED: frozenset(),
}


def is_valid_report_transition(
    current: FinancialReportStatus,
    target: FinancialReportStatus,
) -> bool:
    """Return True only when a FinancialReport status transition is legally permitted."""
    return target in VALID_REPORT_TRANSITIONS.get(current, frozenset())
