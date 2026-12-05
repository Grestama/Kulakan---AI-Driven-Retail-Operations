"""Typed domain exceptions for Phase 11 Financial Reporting, Expenses & Settlement."""

from app.shared.exceptions.base import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)


class ExpenseNotFoundError(NotFoundError):
    """Raised when an operational Expense record cannot be found."""

    error_code = "EXPENSE_NOT_FOUND"


class FinancialReportNotFoundError(NotFoundError):
    """Raised when a FinancialReport record cannot be found."""

    error_code = "FINANCIAL_REPORT_NOT_FOUND"


class SettlementStatementNotFoundError(NotFoundError):
    """Raised when a SupplierSettlementStatement record cannot be found."""

    error_code = "SETTLEMENT_STATEMENT_NOT_FOUND"


class InvalidFinancialDataError(ValidationAppError):
    """Raised when financial period, monetary amount, category, or export input is invalid."""

    error_code = "INVALID_FINANCIAL_DATA"


class InvalidFinancialStateError(ConflictError):
    """Raised when a report, expense, or settlement lifecycle transition is disallowed."""

    error_code = "INVALID_FINANCIAL_STATE"


class ReportImmutableError(ConflictError):
    """Raised when attempting to silently modify an approved or superseded report."""

    error_code = "REPORT_IMMUTABLE"


class SettlementRequiresApprovedReportError(ConflictError):
    """Raised when attempting to finalize supplier settlement from an unapproved report."""

    error_code = "SETTLEMENT_REQUIRES_APPROVED_REPORT"


class FinancialIdempotencyConflictError(ConflictError):
    """Raised when an idempotency key is reused for a different financial payload."""

    error_code = "FINANCIAL_IDEMPOTENCY_CONFLICT"


class DuplicateOCRFinanceRecordError(ConflictError):
    """Raised when an OCR document was already converted into an official Expense record."""

    error_code = "DUPLICATE_OCR_EXPENSE"
