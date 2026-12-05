"""Validation and normalization helpers for Supplier profiles and contacts."""

import re
from enum import StrEnum

from app.modules.products.validators import clean_display_text, normalize_catalog_text
from app.modules.suppliers.exceptions import InvalidSupplierDataError

MAX_SUPPLIER_NAME_LENGTH = 200
MAX_SUPPLIER_CODE_LENGTH = 64
MAX_CONTACT_PERSON_LENGTH = 200
MAX_ADDRESS_LENGTH = 500
MAX_LOCATION_LENGTH = 255

_SUPPLIER_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._-]{1,62}$")
_PHONE_ALLOWED_PATTERN = re.compile(r"^[+]?[0-9][0-9\s().-]{5,30}$")


class CooperationStatus(StrEnum):
    """Cooperation status between a Store and a Supplier."""

    ACTIVE = "active"
    SUSPENDED = "suspended"
    INACTIVE = "inactive"


class RelationshipStatus(StrEnum):
    """Status of a Supplier-Product catalog link."""

    ACTIVE = "active"
    INACTIVE = "inactive"


def validate_supplier_code(raw_code: str) -> str:
    """Validate and normalize a store-scoped supplier code (uppercase alphanumeric/._-)."""
    if not isinstance(raw_code, str) or not raw_code.strip():
        raise InvalidSupplierDataError("Supplier code cannot be empty.")
    cleaned = raw_code.strip().upper()
    if len(cleaned) > MAX_SUPPLIER_CODE_LENGTH or not _SUPPLIER_CODE_PATTERN.fullmatch(cleaned):
        raise InvalidSupplierDataError(
            "Supplier code must be 2-63 characters using A-Z, 0-9, '.', '_', or '-'."
        )
    return cleaned


def validate_phone(raw_phone: str | None) -> str | None:
    """Validate optional contact telephone number safely."""
    if raw_phone is None:
        return None
    if not isinstance(raw_phone, str):
        raise InvalidSupplierDataError("Phone number must be a string.")
    cleaned = re.sub(r"\s+", " ", raw_phone.strip())
    if not cleaned:
        raise InvalidSupplierDataError("Phone number cannot be empty whitespace.")
    if not _PHONE_ALLOWED_PATTERN.fullmatch(cleaned):
        raise InvalidSupplierDataError("Phone number format is invalid.")
    digits = [ch for ch in cleaned if ch.isdigit()]
    if len(digits) < 7 or len(digits) > 18:
        raise InvalidSupplierDataError("Phone number must contain between 7 and 18 digits.")
    return cleaned


def clean_optional_supplier_text(
    value: str | None,
    *,
    field_name: str,
    max_length: int,
) -> str | None:
    """Validate optional non-empty text fields on Supplier profiles."""
    if value is None:
        return None
    return clean_display_text(value, field_name=field_name, max_length=max_length)


__all__ = [
    "CooperationStatus",
    "MAX_ADDRESS_LENGTH",
    "MAX_CONTACT_PERSON_LENGTH",
    "MAX_LOCATION_LENGTH",
    "MAX_SUPPLIER_CODE_LENGTH",
    "MAX_SUPPLIER_NAME_LENGTH",
    "RelationshipStatus",
    "clean_display_text",
    "clean_optional_supplier_text",
    "normalize_catalog_text",
    "validate_phone",
    "validate_supplier_code",
]
