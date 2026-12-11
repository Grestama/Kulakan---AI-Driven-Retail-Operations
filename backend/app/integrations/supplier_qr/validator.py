"""Strict Supplier Identity QR payload parsing (delegates to shared 4-way QR module)."""

from __future__ import annotations

from dataclasses import dataclass

from app.integrations.qr.codes import (
    QR_TOKEN_VERSION,
    SUPPLIER_QR_PREFIX,
    InvalidQRPayloadError,
    build_supplier_qr_payload,
    is_qris_payment_payload,
    mask_qr_code_id,
    parse_qr_payload,
)
from app.shared.exceptions.base import ValidationAppError

SUPPLIER_QR_VERSION = QR_TOKEN_VERSION


class InvalidSupplierQRPayloadError(ValidationAppError, InvalidQRPayloadError):
    """Raised when a Supplier Identity QR payload is malformed or belongs to another domain."""

    status_code = 422
    error_code = "INVALID_SUPPLIER_QR_PAYLOAD"


@dataclass(frozen=True, slots=True)
class ParsedSupplierQRPayload:
    """Normalized parsed representation of a scanned Supplier Identity QR."""

    version: str
    qr_code_id: str
    raw_payload: str


def parse_supplier_qr_payload(raw_payload: str) -> ParsedSupplierQRPayload:
    """Parse and validate a canonical Supplier Identity QR payload string."""
    try:
        parsed = parse_qr_payload(
            raw_payload,
            expected_kind="supplier_identity",
            allow_bare_code=False,
        )
    except InvalidQRPayloadError as exc:
        raise InvalidSupplierQRPayloadError(str(exc)) from exc
    return ParsedSupplierQRPayload(
        version=parsed.version,
        qr_code_id=parsed.code_id,
        raw_payload=parsed.raw_payload,
    )


__all__ = [
    "InvalidSupplierQRPayloadError",
    "ParsedSupplierQRPayload",
    "SUPPLIER_QR_PREFIX",
    "SUPPLIER_QR_VERSION",
    "build_supplier_qr_payload",
    "is_qris_payment_payload",
    "mask_qr_code_id",
    "parse_supplier_qr_payload",
]
