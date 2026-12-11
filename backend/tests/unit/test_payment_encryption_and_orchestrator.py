"""Unit tests for AES-256-GCM credential encryption, order ID uniqueness, and Midtrans hardening."""

from decimal import Decimal

import httpx
import pytest

from app.core.config.settings import Settings
from app.core.security.encryption import CredentialEncryptor, mask_secret_key
from app.integrations.midtrans import (
    GatewayQRISChargeRequest,
    MerchantCircuitBreaker,
    MidtransCoreAPIClient,
    MidtransRequestBuilder,
    normalize_midtrans_idempotency_key,
)
from app.modules.payments.creation_service import build_gateway_order_id
from app.modules.payments.exceptions import (
    InvalidPaymentDataError,
    PaymentProviderError,
    PaymentProviderNotConfiguredError,
)


@pytest.mark.unit
def test_credential_encryptor_roundtrip_aad_binding_and_rotation() -> None:
    s1 = Settings(
        _env_file=None,
        app_env="production",
        debug=False,
        database_url="sqlite:///:memory:",
        storage_provider="s3",
        secret_key="prod-jwt-secret-key-distinct-with-strong-entropy-32b",
        payment_credentials_encryption_key="primary-enc-key-v1-distinct-strong-32chars",
        payment_credentials_encryption_key_version="v1",
    )
    enc1 = CredentialEncryptor.from_settings(s1)
    aad = "store-1:midtrans:production:1"
    raw_secret = "Mid-server-TestRealSecret987654321"

    ciphertext, key_ver = enc1.encrypt(raw_secret, aad=aad)
    assert key_ver == "v1"
    assert raw_secret not in ciphertext
    assert enc1.decrypt(ciphertext, aad=aad, key_version="v1") == raw_secret

    # Wrong AAD (e.g. cross-tenant or cross-environment replay) MUST fail tag verification
    with pytest.raises(PaymentProviderNotConfiguredError):
        enc1.decrypt(ciphertext, aad="store-2:midtrans:production:1", key_version="v1")

    # Master key rotation: previous key decrypts v1 rows cleanly
    s2 = Settings(
        _env_file=None,
        app_env="production",
        debug=False,
        database_url="sqlite:///:memory:",
        storage_provider="s3",
        secret_key="prod-jwt-secret-key-distinct-with-strong-entropy-32b",
        payment_credentials_encryption_key="primary-enc-key-v2-rotated-strong-32chars",
        payment_credentials_encryption_key_previous="primary-enc-key-v1-distinct-strong-32chars",
        payment_credentials_encryption_key_version="v2",
    )
    enc2 = CredentialEncryptor.from_settings(s2)
    assert enc2.decrypt(ciphertext, aad=aad, key_version="v1") == raw_secret


@pytest.mark.unit
def test_credential_encryptor_fails_closed_in_production_without_key() -> None:
    prod_missing = Settings(
        _env_file=None,
        app_env="production",
        debug=False,
        database_url="sqlite:///:memory:",
        storage_provider="s3",
        secret_key="prod-jwt-secret-key-distinct-with-strong-entropy-32b",
        payment_credentials_encryption_key=None,
    )
    with pytest.raises(
        PaymentProviderNotConfiguredError,
        match="PAYMENT_CREDENTIALS_ENCRYPTION_KEY",
    ):
        CredentialEncryptor.from_settings(prod_missing)


@pytest.mark.unit
def test_mask_secret_key_never_exposes_secret_core() -> None:
    assert mask_secret_key("SB-Mid-server-AbCdEf1234567890") == "SB-Mid-server-••••7890"
    assert mask_secret_key("Mid-server-ZyXwVu9876543210") == "Mid-server-••••3210"
    assert "123456" not in mask_secret_key("SB-Mid-server-AbCdEf1234567890")


@pytest.mark.unit
def test_gateway_order_id_globally_unique_and_length_safe() -> None:
    ids = {build_gateway_order_id("POS-20261212-0001", 1) for _ in range(50)}
    assert len(ids) == 50
    for oid in ids:
        assert len(oid) <= 50
        assert oid.startswith("KLK-")
        assert oid.endswith("-P01")


@pytest.mark.unit
def test_midtrans_client_idempotency_key_custom_expiry_and_verify() -> None:
    assert len(normalize_midtrans_idempotency_key("x" * 100)) <= 46
    assert normalize_midtrans_idempotency_key("short-key-123") == "short-key-123"

    payload = MidtransRequestBuilder.build_qris_charge_payload(
        GatewayQRISChargeRequest(
            gateway_order_id="KLK-TEST-001-P01",
            amount=Decimal("25000.00"),
            expiry_minutes=20,
        )
    )
    assert payload["custom_expiry"] == {"expiry_duration": 20, "unit": "minute"}

    with pytest.raises(InvalidPaymentDataError, match="at least 15"):
        MidtransRequestBuilder.build_qris_charge_payload(
            GatewayQRISChargeRequest(
                gateway_order_id="KLK-TEST-001-P01",
                amount=Decimal("25000.00"),
                expiry_minutes=5,
            )
        )

    captured_headers: dict[str, str] = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/charge":
            captured_headers.update(dict(request.headers))
            return httpx.Response(
                200,
                json={
                    "status_code": "201",
                    "order_id": "KLK-TEST-001-P01",
                    "transaction_id": "tx-123",
                    "transaction_status": "pending",
                    "gross_amount": "25000.00",
                    "currency": "IDR",
                    "payment_type": "qris",
                    "qr_string": "000201010212TEST",
                },
            )
        if request.url.path.endswith("/status"):
            auth = request.headers.get("authorization", "")
            if "valid-key" in auth or auth == "Basic c2ItdmFsaWQ6":
                return httpx.Response(200, json={"status_code": "404"})
            return httpx.Response(401, json={"status_code": "401", "status_message": "Denied"})
        return httpx.Response(500)

    transport = httpx.MockTransport(_handler)
    valid_client = MidtransCoreAPIClient(
        server_key="sb-valid",
        api_base_url="https://api.sandbox.midtrans.com",
        transport=transport,
    )
    ok, _msg = valid_client.verify_credentials()
    assert ok is True

    valid_client.create_qris_charge(
        GatewayQRISChargeRequest(
            gateway_order_id="KLK-TEST-001-P01",
            amount=Decimal("25000.00"),
            idempotency_key="very-long-idempotency-key-" + ("9" * 60),
            expiry_minutes=15,
        )
    )
    assert "idempotency-key" in {k.lower() for k in captured_headers}
    assert len(captured_headers["idempotency-key"]) <= 46

    invalid_client = MidtransCoreAPIClient(
        server_key="sb-invalid",
        api_base_url="https://api.sandbox.midtrans.com",
        transport=transport,
    )
    bad_ok, _bad_msg = invalid_client.verify_credentials()
    assert bad_ok is False


@pytest.mark.unit
def test_merchant_circuit_breaker_opens_and_recovers() -> None:
    breaker = MerchantCircuitBreaker(failure_threshold=2, recovery_seconds=30.0)
    breaker.allow_request("store-a:sandbox")
    breaker.record_failure("store-a:sandbox")
    assert breaker.is_open("store-a:sandbox") is False
    breaker.record_failure("store-a:sandbox")
    assert breaker.is_open("store-a:sandbox") is True
    with pytest.raises(PaymentProviderError, match="gangguan sementara"):
        breaker.allow_request("store-a:sandbox")

    # Isolated per merchant/environment
    breaker.allow_request("store-b:production")
    breaker.record_success("store-a:sandbox")
    assert breaker.is_open("store-a:sandbox") is False
