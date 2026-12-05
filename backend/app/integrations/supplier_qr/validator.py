"""Strict parser and validator separating Kulakan Supplier QR from payment QRIS."""

import re
from dataclasses import dataclass

from app.shared.exceptions.base import ValidationAppError

SUPPLIER_QR_PREFIX = "KULAKAN:SUPPLIER"
SUPPLIER_QR_VERSION = "V1"

_OPAQUE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{24,80}$")
_FULL_PAYLOAD_PATTERN = re.compile(r"^KULAKAN:SUPPLIER:(V\d+):([A-Za-z0-9_-]{24,80})$")


class InvalidSupplierQRPayloadError(ValidationAppError):
    """Raised when a scanned QR string is malformed, unsupported, or a QRIS payload."""

    error_code = "INVALID_SUPPLIER_QR_PAYLOAD"


@dataclass(frozen=True)
class ParsedSupplierQRPayload:
    """Validated structured fields parsed from a Kulakan Supplier QR payload."""

    version: str
    qr_code_id: str
    raw_payload: str


def build_supplier_qr_payload(
    qr_code_id: str,
    *,
    version: str = SUPPLIER_QR_VERSION,
) -> str:
    """Format an opaque QR identifier into a versioned Kulakan Supplier QR payload."""
    cleaned_id = qr_code_id.strip()
    if not _OPAQUE_ID_PATTERN.fullmatch(cleaned_id):
        raise InvalidSupplierQRPayloadError("Supplier QR identifier format is invalid.")
    if version != SUPPLIER_QR_VERSION:
        raise InvalidSupplierQRPayloadError(f"Unsupported Supplier QR version '{version}'.")
    return f"{SUPPLIER_QR_PREFIX}:{version}:{cleaned_id}"


def is_qris_payment_payload(raw_payload: str) -> bool:
    """Detect common EMVCo / Indonesian QRIS payment payload signatures."""
    cleaned = raw_payload.strip().upper()
    if cleaned.startswith("000201") and (
        "ID.CO" in cleaned or "QRIS" in cleaned or "5802ID" in cleaned
    ):
        return True
    return bool(cleaned.startswith("QRIS:") or "MIDTRANS" in cleaned)


def parse_supplier_qr_payload(raw_payload: str) -> ParsedSupplierQRPayload:
    """Validate and extract version and opaque qr_code_id from a scanned QR payload."""
    if not isinstance(raw_payload, str) or not raw_payload.strip():
        raise InvalidSupplierQRPayloadError("QR payload cannot be empty.")

    cleaned = raw_payload.strip()
    if len(cleaned) > 200 or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise InvalidSupplierQRPayloadError("QR payload contains invalid characters or length.")

    if is_qris_payment_payload(cleaned):
        raise InvalidSupplierQRPayloadError(
            "Payment QRIS codes are not accepted as Supplier QR identities."
        )

    if cleaned.startswith("KULAKAN:") and not cleaned.startswith(f"{SUPPLIER_QR_PREFIX}:"):
        raise InvalidSupplierQRPayloadError("QR code is not a Supplier QR identity type.")

    match = _FULL_PAYLOAD_PATTERN.fullmatch(cleaned)
    if match is None:
        raise InvalidSupplierQRPayloadError(
            "Invalid Supplier QR payload format. Expected KULAKAN:SUPPLIER:V1:<identifier>."
        )

    version, qr_code_id = match.groups()
    if version != SUPPLIER_QR_VERSION:
        raise InvalidSupplierQRPayloadError(f"Unsupported Supplier QR version '{version}'.")

    return ParsedSupplierQRPayload(
        version=version,
        qr_code_id=qr_code_id,
        raw_payload=cleaned,
    )


def mask_qr_code_id(qr_code_id: str | None) -> str | None:
    """Mask an opaque QR identifier for safe non-credential audit logging."""
    if not qr_code_id:
        return None
    if len(qr_code_id) <= 8:
        return "***"
    return f"{qr_code_id[:6]}...{qr_code_id[-4:]}"
