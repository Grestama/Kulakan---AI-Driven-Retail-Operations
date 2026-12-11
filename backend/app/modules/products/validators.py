"""Deterministic normalization and domain validation helpers for Product Catalog."""

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from app.modules.products.exceptions import InvalidProductDataError

MAX_PRODUCT_NAME_LENGTH = 200
MAX_CATEGORY_LENGTH = 100
MAX_UNIT_LENGTH = 50
MAX_ALIAS_LENGTH = 200
MAX_SALE_PRICE = Decimal("9999999999.99")
MAX_SHELF_LIFE_DAYS = 3650

_WHITESPACE_PATTERN = re.compile(r"\s+")


class ProductStatus(StrEnum):
    """Lifecycle status of a product in the catalog."""

    ACTIVE = "active"
    INACTIVE = "inactive"


class ProductCatalogType(StrEnum):
    """Catalog classification separating standard sellables, recipe menus, and raw ingredients."""

    STANDARD = "standard"
    MENU = "menu"
    INGREDIENT = "ingredient"


class ProductSortField(StrEnum):
    """Allowed safe sort columns for product catalog listing."""

    NAME = "name"
    CATEGORY = "category"
    SALE_PRICE = "sale_price"
    STATUS = "status"
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"


def normalize_catalog_text(value: str) -> str:
    """Deterministically normalize product names or aliases for lookup and duplicate checks."""
    cleaned = _WHITESPACE_PATTERN.sub(" ", value.strip())
    return unicodedata.normalize("NFC", cleaned).lower()


def clean_display_text(value: str, *, field_name: str, max_length: int) -> str:
    """Validate and normalize whitespace in human-readable catalog text without altering casing."""
    if not isinstance(value, str):
        raise InvalidProductDataError(f"{field_name} must be a valid string.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise InvalidProductDataError(f"{field_name} contains disallowed control characters.")
    cleaned = _WHITESPACE_PATTERN.sub(" ", value.strip())
    cleaned = unicodedata.normalize("NFC", cleaned)
    if not cleaned:
        raise InvalidProductDataError(f"{field_name} cannot be empty or whitespace only.")
    if len(cleaned) > max_length:
        raise InvalidProductDataError(f"{field_name} must not exceed {max_length} characters.")
    return cleaned


def validate_sale_price(value: Decimal | int | str) -> Decimal:
    """Validate financial selling price strictly as exact 2-decimal Decimal (>= 0)."""
    if isinstance(value, bool):
        raise InvalidProductDataError("Sale price must be a valid numeric amount.")
    if isinstance(value, float):
        raise InvalidProductDataError("Sale price must be provided as Decimal, integer, or string.")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise InvalidProductDataError("Sale price must be a valid decimal number.") from exc

    if not dec.is_finite():
        raise InvalidProductDataError("Sale price must be a finite numeric amount.")
    if dec < Decimal("0"):
        raise InvalidProductDataError("Sale price cannot be negative.")
    if dec > MAX_SALE_PRICE:
        raise InvalidProductDataError("Sale price exceeds maximum supported catalog amount.")

    quantized = dec.quantize(Decimal("0.01"))
    if dec != quantized:
        raise InvalidProductDataError("Sale price supports at most 2 decimal places.")
    return quantized


def validate_shelf_life_days(value: int | None) -> int | None:
    """Validate optional product-level shelf life in days (nullable, > 0 if specified)."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidProductDataError("Shelf life days must be a positive integer.")
    if value < 1 or value > MAX_SHELF_LIFE_DAYS:
        raise InvalidProductDataError(
            f"Shelf life days must be between 1 and {MAX_SHELF_LIFE_DAYS}."
        )
    return value
