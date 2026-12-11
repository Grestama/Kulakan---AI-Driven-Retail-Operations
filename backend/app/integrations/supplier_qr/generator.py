"""Supplier Identity QR token generator and SVG/PNG rendering helpers."""

from __future__ import annotations

from app.integrations.qr.codes import (
    QR_TOKEN_VERSION,
    generate_opaque_qr_token,
)
from app.integrations.qr.codes import (
    generate_qr_image_data_uri as _generate_qr_image_data_uri,
)
from app.integrations.qr.codes import (
    generate_qr_svg as _generate_qr_svg,
)

SUPPLIER_QR_VERSION = QR_TOKEN_VERSION


def generate_supplier_qr_identifier() -> str:
    """Generate a high-entropy URL-safe opaque Supplier Identity QR code."""
    return generate_opaque_qr_token(24)


def generate_qr_svg(
    qr_code_id: str,
    *,
    version: str = SUPPLIER_QR_VERSION,
    scale: int = 4,
) -> str:
    """Render a Supplier Identity QR code as an inline UTF-8 SVG string."""
    return _generate_qr_svg(
        qr_code_id,
        kind="supplier_identity",
        version=version,
        scale=scale,
    )


def generate_qr_image_data_uri(
    qr_code_id: str,
    *,
    version: str = SUPPLIER_QR_VERSION,
    scale: int = 6,
) -> str:
    """Render a Supplier Identity QR code as a PNG data URI."""
    return _generate_qr_image_data_uri(
        qr_code_id,
        kind="supplier_identity",
        version=version,
        scale=scale,
    )
