"""Domain exceptions for Product Catalog and Product Alias operations."""

from app.shared.exceptions.base import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)


class ProductNotFoundError(NotFoundError):
    """Raised when a product does not exist."""

    error_code = "PRODUCT_NOT_FOUND"


class DuplicateProductError(ConflictError):
    """Raised when a store already has a product with the same normalized name."""

    error_code = "DUPLICATE_PRODUCT"


class ProductAliasNotFoundError(NotFoundError):
    """Raised when an alias does not exist on the target product."""

    error_code = "PRODUCT_ALIAS_NOT_FOUND"


class DuplicateProductAliasError(ConflictError):
    """Raised when the same normalized alias already exists for a product."""

    error_code = "DUPLICATE_PRODUCT_ALIAS"


class InvalidProductDataError(ValidationAppError):
    """Raised when product catalog or alias domain validation fails."""

    error_code = "INVALID_PRODUCT_DATA"
