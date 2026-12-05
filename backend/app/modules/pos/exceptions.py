"""Domain exceptions for Phase 8 POS, Cart, Pricing, Checkout, and Receipt operations."""

from app.shared.exceptions.base import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)


class SaleNotFoundError(NotFoundError):
    """Raised when a cart or sale transaction does not exist."""

    error_code = "SALE_NOT_FOUND"


class SaleItemNotFoundError(NotFoundError):
    """Raised when a specific cart or sale line item does not exist."""

    error_code = "SALE_ITEM_NOT_FOUND"


class InvalidPOSDataError(ValidationAppError):
    """Raised when POS cart/order/voice input fails deterministic validation."""

    error_code = "INVALID_POS_DATA"


class InvalidSaleStateError(ConflictError):
    """Raised when an operation or status transition violates the Sale lifecycle."""

    error_code = "INVALID_SALE_STATE"


class EmptyCartError(ValidationAppError):
    """Raised when attempting to validate or confirm an empty cart."""

    error_code = "EMPTY_CART"


class InactiveProductSaleError(ConflictError):
    """Raised when an inactive catalog product is used in a cart or checkout."""

    error_code = "INACTIVE_PRODUCT"


class InvalidCatalogPriceError(ConflictError):
    """Raised when a catalog product has an invalid or non-positive sale price for checkout."""

    error_code = "INVALID_CATALOG_PRICE"


class PriceChangedConflictError(ConflictError):
    """Raised when catalog prices changed since cart creation/review and require re-confirmation."""

    error_code = "PRICE_CHANGED"


class POSInsufficientStockError(ConflictError):
    """Raised when FEFO stock validation fails for one or more cart items."""

    error_code = "INSUFFICIENT_STOCK"


class POSIdempotencyConflictError(ConflictError):
    """Raised when an idempotency key is reused with mismatched payload parameters."""

    error_code = "POS_IDEMPOTENCY_CONFLICT"


class ReceiptNotFinalizedError(ConflictError):
    """Raised when a Final Receipt is requested for an unpaid or unverified sale."""

    error_code = "RECEIPT_NOT_FINALIZED"


class UnresolvedVoiceItemsError(ValidationAppError):
    """Raised when Voice AI items contain ambiguous, unknown, or invalid-quantity entries."""

    error_code = "UNRESOLVED_VOICE_ITEMS"
