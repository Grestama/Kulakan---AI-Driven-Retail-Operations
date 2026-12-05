"""Cryptographic opaque Supplier QR ID generation and on-demand Segno rendering."""

import base64
import io
import secrets

import segno

from app.integrations.supplier_qr.validator import (
    SUPPLIER_QR_VERSION,
    build_supplier_qr_payload,
)


def generate_supplier_qr_identifier() -> str:
    """Generate a cryptographically random, opaque URL-safe Supplier QR identifier."""
    return secrets.token_urlsafe(24)


def generate_qr_svg(
    qr_code_id: str,
    *,
    version: str = SUPPLIER_QR_VERSION,
    scale: int = 4,
) -> str:
    """Render a versioned Supplier QR payload on demand as an inline UTF-8 SVG document."""
    payload = build_supplier_qr_payload(qr_code_id, version=version)
    qr = segno.make(payload, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="svg", scale=scale, xmldecl=False)
    return buffer.getvalue().decode("utf-8")


def generate_qr_image_data_uri(
    qr_code_id: str,
    *,
    version: str = SUPPLIER_QR_VERSION,
    scale: int = 6,
) -> str:
    """Render a versioned Supplier QR payload on demand as a PNG base64 data URI."""
    payload = build_supplier_qr_payload(qr_code_id, version=version)
    qr = segno.make(payload, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="png", scale=scale)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
