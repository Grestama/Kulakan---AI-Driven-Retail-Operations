"""Domain exceptions for Phase 6 Inventory, Movement, FEFO, and Expiry operations."""

from app.shared.exceptions.base import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)


class InventoryBatchNotFoundError(NotFoundError):
    """Raised when an inventory batch does not exist."""

    error_code = "INVENTORY_BATCH_NOT_FOUND"


class DuplicateBatchError(ConflictError):
    """Raised when attempting to create a duplicate batch code or source key."""

    error_code = "DUPLICATE_INVENTORY_BATCH"


class InsufficientStockError(ConflictError):
    """Raised when available allocatable stock cannot satisfy a deduction or adjustment."""

    error_code = "INSUFFICIENT_STOCK"


class InvalidInventoryDataError(ValidationAppError):
    """Raised when inventory input values, dates, reasons, or settings fail validation."""

    error_code = "INVALID_INVENTORY_DATA"


class InvalidInventoryStateError(ConflictError):
    """Raised when a batch or receipt state prohibits the requested inventory transition."""

    error_code = "INVALID_INVENTORY_STATE"


class IdempotencyConflictError(ConflictError):
    """Raised when an idempotency key is reused with mismatched request parameters."""

    error_code = "IDEMPOTENCY_KEY_CONFLICT"


class PaymentNotVerifiedError(ConflictError):
    """Raised when FEFO stock consumption is attempted without verified payment."""

    error_code = "PAYMENT_NOT_VERIFIED"
