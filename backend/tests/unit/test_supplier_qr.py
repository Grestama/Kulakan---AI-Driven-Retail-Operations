"""Unit tests for Supplier QR payload validation, QRIS separation, and Segno rendering."""

import pytest

from app.integrations.supplier_qr import (
    SUPPLIER_QR_PREFIX,
    SUPPLIER_QR_VERSION,
    InvalidSupplierQRPayloadError,
    build_supplier_qr_payload,
    generate_qr_image_data_uri,
    generate_qr_svg,
    generate_supplier_qr_identifier,
    is_qris_payment_payload,
    mask_qr_code_id,
    parse_supplier_qr_payload,
)


@pytest.mark.unit
def test_supplier_qr_identifier_uniqueness_and_payload_roundtrip() -> None:
    generated = {generate_supplier_qr_identifier() for _ in range(25)}
    assert len(generated) == 25

    token = next(iter(generated))
    payload = build_supplier_qr_payload(token)
    assert payload == f"{SUPPLIER_QR_PREFIX}:{SUPPLIER_QR_VERSION}:{token}"

    parsed = parse_supplier_qr_payload(f"  {payload}  ")
    assert parsed.version == SUPPLIER_QR_VERSION
    assert parsed.qr_code_id == token
    assert parsed.raw_payload == payload


@pytest.mark.unit
def test_supplier_qr_renders_svg_and_png_data_uri_on_demand() -> None:
    qr_id = generate_supplier_qr_identifier()
    svg = generate_qr_svg(qr_id)
    png_uri = generate_qr_image_data_uri(qr_id)

    assert "<svg" in svg
    assert "</svg>" in svg
    assert png_uri.startswith("data:image/png;base64,")
    assert len(png_uri) > 100


@pytest.mark.unit
def test_qris_payment_payloads_and_malformed_inputs_are_strictly_rejected() -> None:
    qris_emvco = (
        "00020101021126670016ID.CO.GOPAY.WWW01189360091431234567890215"
        "ID10200123456785802ID5912Toko Kulakan6010Yogyakarta6304ABCD"
    )
    assert is_qris_payment_payload(qris_emvco) is True
    assert is_qris_payment_payload("midtrans://qris/txn-123") is True

    invalid_samples = [
        "",
        "   ",
        "KULAKAN:PRODUCT:V1:someopaqueidentifier1234567890",
        "KULAKAN:SUPPLIER:V99:someopaqueidentifier1234567890",
        "KULAKAN:SUPPLIER:V1:short",
        "KULAKAN:SUPPLIER:V1:has spaces and invalid chars!",
        qris_emvco,
        "QRIS:000201:123456",
        "MIDTRANS:ORDER-999",
        "https://evil.example.com/qr?id=123",
    ]
    for sample in invalid_samples:
        with pytest.raises(InvalidSupplierQRPayloadError):
            parse_supplier_qr_payload(sample)


@pytest.mark.unit
def test_qr_masking_never_exposes_full_opaque_identifier() -> None:
    qr_id = "AbCdEf1234567890XyZwVu9876543210"
    masked = mask_qr_code_id(qr_id)
    assert masked == "AbCdEf...3210"
    assert qr_id not in masked
    assert mask_qr_code_id("short") == "***"
    assert mask_qr_code_id(None) is None
