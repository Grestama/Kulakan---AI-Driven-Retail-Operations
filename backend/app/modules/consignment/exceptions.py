"""Domain exceptions for Consignment Agreement and Consignment Receipt workflows."""

from app.shared.exceptions.base import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)


class AgreementNotFoundError(NotFoundError):
    """Raised when a consignment agreement does not exist."""

    error_code = "AGREEMENT_NOT_FOUND"


class DuplicateAgreementNumberError(ConflictError):
    """Raised when an agreement number already exists within the store."""

    error_code = "DUPLICATE_AGREEMENT_NUMBER"


class AgreementExpiredOrInactiveError(ConflictError):
    """Raised when a consignment agreement is inactive, terminated, or out of valid dates."""

    error_code = "AGREEMENT_EXPIRED_OR_INACTIVE"


class InvalidAgreementStateError(ConflictError):
    """Raised when an agreement state transition is not permitted."""

    error_code = "INVALID_AGREEMENT_STATE"


class InvalidConsignmentDataError(ValidationAppError):
    """Raised when consignment terms, dates, items, or expiration rules fail validation."""

    error_code = "INVALID_CONSIGNMENT_DATA"


class ReceiptNotFoundError(NotFoundError):
    """Raised when a consignment receipt does not exist."""

    error_code = "RECEIPT_NOT_FOUND"


class ReceiptImmutableError(ConflictError):
    """Raised when trying to modify a confirmed or cancelled consignment receipt as a draft."""

    error_code = "RECEIPT_IMMUTABLE"


class DuplicateReceiptConfirmationError(ConflictError):
    """Raised when trying to confirm an already confirmed consignment receipt."""

    error_code = "RECEIPT_ALREADY_CONFIRMED"


class InvalidReceiptStateError(ConflictError):
    """Raised when a receipt state transition is invalid."""

    error_code = "INVALID_RECEIPT_STATE"
