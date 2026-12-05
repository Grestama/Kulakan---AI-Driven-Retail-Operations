"""Domain exceptions for Supplier, SupplierProduct, and Supplier QR operations."""

from app.shared.exceptions.base import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)


class SupplierNotFoundError(NotFoundError):
    """Raised when a supplier does not exist."""

    error_code = "SUPPLIER_NOT_FOUND"


class DuplicateSupplierCodeError(ConflictError):
    """Raised when a store already has a supplier with the same supplier_code."""

    error_code = "DUPLICATE_SUPPLIER_CODE"


class SupplierInactiveError(ConflictError):
    """Raised when an operation requires an active supplier."""

    error_code = "SUPPLIER_INACTIVE"


class SupplierProductNotFoundError(NotFoundError):
    """Raised when a supplier-product relationship does not exist."""

    error_code = "SUPPLIER_PRODUCT_NOT_FOUND"


class DuplicateSupplierProductError(ConflictError):
    """Raised when a product is already actively mapped to the supplier."""

    error_code = "DUPLICATE_SUPPLIER_PRODUCT"


class SupplierQRNotFoundError(NotFoundError):
    """Raised when no QR identity exists for the requested supplier or token."""

    error_code = "SUPPLIER_QR_NOT_FOUND"


class RevokedSupplierQRError(ConflictError):
    """Raised when attempting to use or retrieve a revoked/inactive Supplier QR code."""

    error_code = "SUPPLIER_QR_REVOKED"


class SupplierAccountAlreadyLinkedError(ConflictError):
    """Raised when a supplier or user account already has a supplier linkage."""

    error_code = "SUPPLIER_ACCOUNT_ALREADY_LINKED"


class InvalidSupplierDataError(ValidationAppError):
    """Raised when supplier profile or contact validation fails."""

    error_code = "INVALID_SUPPLIER_DATA"
