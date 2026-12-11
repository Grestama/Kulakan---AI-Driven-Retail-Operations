"""4-way QR token parser, validator, generator, and Segno renderer."""

from __future__ import annotations

import base64
import io
import re
import secrets
from dataclasses import dataclass
from typing import Literal

import segno

QRCodeKind = Literal[
    "supplier_identity",
    "supplier_activation",
    "batch_delivery",
    "qris_payment",
]

SUPPLIER_QR_PREFIX = "KULAKAN:SUPPLIER"
SUPPLIER_ACTIVATION_QR_PREFIX = "KULAKAN:ACTIVATE"
BATCH_DELIVERY_QR_PREFIX = "KULAKAN:BATCH"
QR_TOKEN_VERSION = "V1"

_SUPPLIER_CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{24,80}$")
_ACTIVATION_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,96}$")
_BATCH_CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{24,80}$")

_SUPPLIER_PAYLOAD_PATTERN = re.compile(r"^KULAKAN:SUPPLIER:(V\d+):([A-Za-z0-9_-]{24,80})$")
_ACTIVATION_PAYLOAD_PATTERN = re.compile(r"^KULAKAN:ACTIVATE:(V\d+):([A-Za-z0-9_-]{32,96})$")
_BATCH_PAYLOAD_PATTERN = re.compile(r"^KULAKAN:BATCH:(V\d+):([A-Za-z0-9_-]{24,80})$")

_KIND_LABELS: dict[QRCodeKind, str] = {
    "supplier_identity": "Supplier Identity QR",
    "supplier_activation": "Supplier Activation QR",
    "batch_delivery": "Batch Delivery QR",
    "qris_payment": "QRIS Pembayaran",
}


class InvalidQRPayloadError(ValueError):
    """Raised when a scanned or provided QR payload is empty or malformed."""


class QRKindMismatchError(InvalidQRPayloadError):
    """Raised when a valid QR belongs to a different domain than the requested action."""

    def __init__(
        self,
        message: str,
        *,
        actual_kind: QRCodeKind,
        expected_kind: QRCodeKind | None = None,
    ) -> None:
        super().__init__(message)
        self.actual_kind = actual_kind
        self.expected_kind = expected_kind


@dataclass(frozen=True, slots=True)
class ParsedQRCodePayload:
    """Normalized representation of a verified Kulakan QR payload."""

    kind: QRCodeKind
    version: str
    code_id: str
    raw_payload: str


def generate_opaque_qr_token(num_bytes: int = 24) -> str:
    """Generate a high-entropy URL-safe opaque token without internal IDs."""
    return secrets.token_urlsafe(num_bytes)


def generate_activation_token() -> str:
    """Generate a single-use Supplier Activation token (48 URL-safe chars)."""
    return secrets.token_urlsafe(36)


def generate_batch_qr_code() -> str:
    """Generate an opaque Batch Delivery QR identifier (32 URL-safe chars)."""
    return secrets.token_urlsafe(24)


def is_qris_payment_payload(raw_payload: str) -> bool:
    """Return True if payload looks like an EMVCo QRIS / Midtrans payment code."""
    cleaned = raw_payload.strip()
    if not cleaned:
        return False
    upper = cleaned.upper()
    if cleaned.startswith("000201") and ("ID.CO" in upper or "QRIS" in upper or "5802ID" in upper):
        return True
    return upper.startswith("QRIS:") or "MIDTRANS" in upper


def build_qr_payload(
    kind: QRCodeKind,
    code_id: str,
    *,
    version: str = QR_TOKEN_VERSION,
) -> str:
    """Format an opaque token into its strict prefixed payload string."""
    cleaned = code_id.strip()
    if version != QR_TOKEN_VERSION:
        raise InvalidQRPayloadError(f"Versi QR '{version}' tidak didukung.")
    if kind == "supplier_identity":
        if not _SUPPLIER_CODE_PATTERN.fullmatch(cleaned):
            raise InvalidQRPayloadError("Format identifier Supplier Identity QR tidak valid.")
        return f"{SUPPLIER_QR_PREFIX}:{version}:{cleaned}"
    if kind == "supplier_activation":
        if not _ACTIVATION_TOKEN_PATTERN.fullmatch(cleaned):
            raise InvalidQRPayloadError("Format token Supplier Activation QR tidak valid.")
        return f"{SUPPLIER_ACTIVATION_QR_PREFIX}:{version}:{cleaned}"
    if kind == "batch_delivery":
        if not _BATCH_CODE_PATTERN.fullmatch(cleaned):
            raise InvalidQRPayloadError("Format identifier Batch Delivery QR tidak valid.")
        return f"{BATCH_DELIVERY_QR_PREFIX}:{version}:{cleaned}"
    raise InvalidQRPayloadError(f"Jenis QR '{kind}' tidak dapat dibangun sebagai QR Kulakan.")


def build_supplier_qr_payload(qr_code_id: str, *, version: str = QR_TOKEN_VERSION) -> str:
    """Build canonical Supplier Identity QR payload."""
    return build_qr_payload("supplier_identity", qr_code_id, version=version)


def build_activation_qr_payload(token: str, *, version: str = QR_TOKEN_VERSION) -> str:
    """Build canonical Supplier Activation QR payload."""
    return build_qr_payload("supplier_activation", token, version=version)


def build_batch_delivery_qr_payload(batch_qr_code: str, *, version: str = QR_TOKEN_VERSION) -> str:
    """Build canonical Batch Delivery QR payload."""
    return build_qr_payload("batch_delivery", batch_qr_code, version=version)


def detect_qr_kind(raw_payload: str) -> QRCodeKind | None:
    """Best-effort detection of which of the 4 QR domains a payload belongs to."""
    cleaned = raw_payload.strip()
    if not cleaned:
        return None
    if is_qris_payment_payload(cleaned):
        return "qris_payment"
    if cleaned.startswith(f"{SUPPLIER_QR_PREFIX}:"):
        return "supplier_identity"
    if cleaned.startswith(f"{SUPPLIER_ACTIVATION_QR_PREFIX}:"):
        return "supplier_activation"
    if cleaned.startswith(f"{BATCH_DELIVERY_QR_PREFIX}:"):
        return "batch_delivery"
    return None


def classify_qr_payload(raw_payload: str) -> ParsedQRCodePayload:
    """Parse and classify any prefixed Kulakan QR or detect QRIS rejection."""
    cleaned = raw_payload.strip()
    if not cleaned:
        raise InvalidQRPayloadError("Payload QR Code wajib diisi.")

    if is_qris_payment_payload(cleaned):
        raise QRKindMismatchError(
            "Payload merupakan kode pembayaran QRIS dan tidak dapat digunakan sebagai QR Kulakan.",
            actual_kind="qris_payment",
        )

    for kind, pattern in (
        ("supplier_identity", _SUPPLIER_PAYLOAD_PATTERN),
        ("supplier_activation", _ACTIVATION_PAYLOAD_PATTERN),
        ("batch_delivery", _BATCH_PAYLOAD_PATTERN),
    ):
        matched = pattern.fullmatch(cleaned)
        if matched:
            version, code_id = matched.groups()
            if version != QR_TOKEN_VERSION:
                raise InvalidQRPayloadError(f"Versi QR '{version}' tidak didukung.")
            return ParsedQRCodePayload(
                kind=kind,
                version=version,
                code_id=code_id,
                raw_payload=cleaned,
            )

    raise InvalidQRPayloadError(
        "Format QR Code tidak valid. Gunakan format resmi "
        "KULAKAN:SUPPLIER, KULAKAN:ACTIVATE, atau KULAKAN:BATCH."
    )


def parse_qr_payload(
    raw_payload: str,
    *,
    expected_kind: QRCodeKind,
    allow_bare_code: bool = False,
) -> ParsedQRCodePayload:
    """Parse a QR payload and enforce strict separation for expected_kind."""
    cleaned = raw_payload.strip()
    if not cleaned:
        raise InvalidQRPayloadError("Payload QR Code wajib diisi.")

    if is_qris_payment_payload(cleaned):
        if expected_kind == "qris_payment":
            return ParsedQRCodePayload(
                kind="qris_payment",
                version="EMV",
                code_id=cleaned,
                raw_payload=cleaned,
            )
        raise QRKindMismatchError(
            f"QR yang dipindai adalah QRIS Pembayaran, bukan {_KIND_LABELS[expected_kind]}.",
            actual_kind="qris_payment",
            expected_kind=expected_kind,
        )

    detected = detect_qr_kind(cleaned)
    if detected is not None:
        parsed = classify_qr_payload(cleaned)
        if parsed.kind != expected_kind:
            raise QRKindMismatchError(
                f"Jenis QR tidak sesuai: terdeteksi {_KIND_LABELS[parsed.kind]}, "
                f"tetapi alur ini hanya menerima {_KIND_LABELS[expected_kind]}.",
                actual_kind=parsed.kind,
                expected_kind=expected_kind,
            )
        return parsed

    if allow_bare_code:
        if expected_kind == "supplier_identity" and _SUPPLIER_CODE_PATTERN.fullmatch(cleaned):
            return ParsedQRCodePayload(
                kind="supplier_identity",
                version=QR_TOKEN_VERSION,
                code_id=cleaned,
                raw_payload=build_supplier_qr_payload(cleaned),
            )
        if expected_kind == "supplier_activation" and _ACTIVATION_TOKEN_PATTERN.fullmatch(cleaned):
            return ParsedQRCodePayload(
                kind="supplier_activation",
                version=QR_TOKEN_VERSION,
                code_id=cleaned,
                raw_payload=build_activation_qr_payload(cleaned),
            )
        if expected_kind == "batch_delivery" and _BATCH_CODE_PATTERN.fullmatch(cleaned):
            return ParsedQRCodePayload(
                kind="batch_delivery",
                version=QR_TOKEN_VERSION,
                code_id=cleaned,
                raw_payload=build_batch_delivery_qr_payload(cleaned),
            )

    raise InvalidQRPayloadError(
        f"Format {_KIND_LABELS[expected_kind]} tidak valid atau bukan QR Kulakan yang dikenali."
    )


def parse_activation_qr_payload(raw_payload: str) -> ParsedQRCodePayload:
    """Parse a Supplier Activation QR payload or bare opaque activation token."""
    return parse_qr_payload(
        raw_payload,
        expected_kind="supplier_activation",
        allow_bare_code=True,
    )


def parse_batch_delivery_qr_payload(raw_payload: str) -> ParsedQRCodePayload:
    """Parse a Batch Delivery QR payload or bare opaque batch identifier."""
    return parse_qr_payload(
        raw_payload,
        expected_kind="batch_delivery",
        allow_bare_code=True,
    )


def mask_qr_code_id(qr_code_id: str | None) -> str | None:
    """Mask an opaque token/identifier so full credentials are never exposed in logs."""
    if not qr_code_id:
        return None
    cleaned = qr_code_id.strip()
    if len(cleaned) <= 10:
        return "***"
    return f"{cleaned[:6]}...{cleaned[-4:]}"


def generate_qr_svg(
    code_id_or_payload: str,
    *,
    kind: QRCodeKind = "supplier_identity",
    version: str = QR_TOKEN_VERSION,
    scale: int = 4,
    already_formatted: bool = False,
) -> str:
    """Render any Kulakan QR token/payload as an inline UTF-8 SVG string."""
    payload = (
        code_id_or_payload.strip()
        if already_formatted
        else build_qr_payload(kind, code_id_or_payload, version=version)
    )
    qr = segno.make(payload, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="svg", scale=scale, xmldecl=False, dark="#0f172a", light="#ffffff")
    return buffer.getvalue().decode("utf-8")


def generate_qr_image_data_uri(
    code_id_or_payload: str,
    *,
    kind: QRCodeKind = "supplier_identity",
    version: str = QR_TOKEN_VERSION,
    scale: int = 6,
    already_formatted: bool = False,
) -> str:
    """Render any Kulakan QR token/payload as a PNG data URI."""
    payload = (
        code_id_or_payload.strip()
        if already_formatted
        else build_qr_payload(kind, code_id_or_payload, version=version)
    )
    qr = segno.make(payload, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="png", scale=scale, dark="#0f172a", light="#ffffff")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
