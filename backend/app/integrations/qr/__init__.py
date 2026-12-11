"""Strict 4-way QR token separation & Segno rendering for Kulakan.

Separates four non-interchangeable QR domains:
1. Supplier Identity QR (`KULAKAN:SUPPLIER:V1:<opaque_id>`)
2. Supplier Activation QR (`KULAKAN:ACTIVATE:V1:<token>`)
3. Batch Delivery QR (`KULAKAN:BATCH:V1:<batch_qr_code>`)
4. Payment QRIS (EMVCo `000201...` / `QRIS:*` / `*MIDTRANS*`)
"""

from app.integrations.qr.codes import (
    BATCH_DELIVERY_QR_PREFIX,
    QR_TOKEN_VERSION,
    SUPPLIER_ACTIVATION_QR_PREFIX,
    SUPPLIER_QR_PREFIX,
    InvalidQRPayloadError,
    ParsedQRCodePayload,
    QRCodeKind,
    QRKindMismatchError,
    build_activation_qr_payload,
    build_batch_delivery_qr_payload,
    build_qr_payload,
    build_supplier_qr_payload,
    classify_qr_payload,
    detect_qr_kind,
    generate_activation_token,
    generate_batch_qr_code,
    generate_opaque_qr_token,
    generate_qr_image_data_uri,
    generate_qr_svg,
    is_qris_payment_payload,
    mask_qr_code_id,
    parse_activation_qr_payload,
    parse_batch_delivery_qr_payload,
    parse_qr_payload,
)

__all__ = [
    "BATCH_DELIVERY_QR_PREFIX",
    "InvalidQRPayloadError",
    "ParsedQRCodePayload",
    "QRCodeKind",
    "QRKindMismatchError",
    "QR_TOKEN_VERSION",
    "SUPPLIER_ACTIVATION_QR_PREFIX",
    "SUPPLIER_QR_PREFIX",
    "build_activation_qr_payload",
    "build_batch_delivery_qr_payload",
    "build_qr_payload",
    "build_supplier_qr_payload",
    "classify_qr_payload",
    "detect_qr_kind",
    "generate_activation_token",
    "generate_batch_qr_code",
    "generate_opaque_qr_token",
    "generate_qr_image_data_uri",
    "generate_qr_svg",
    "is_qris_payment_payload",
    "mask_qr_code_id",
    "parse_activation_qr_payload",
    "parse_batch_delivery_qr_payload",
    "parse_qr_payload",
]
