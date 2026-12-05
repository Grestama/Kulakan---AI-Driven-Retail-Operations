"""Unit tests for Subphase 9.2 Midtrans Core API QRIS client, builder, mapper, and signature."""

import base64
import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest

from app.core.config.settings import Settings
from app.integrations.midtrans import (
    GatewayQRISChargeRequest,
    GatewayQRISItemDetail,
    MidtransCoreAPIClient,
    MidtransRequestBuilder,
    MidtransSignatureVerifier,
    MockPaymentProvider,
    compute_midtrans_signature,
    create_payment_provider,
    create_signature_verifier,
    parse_midtrans_timestamp,
)
from app.modules.payments.exceptions import (
    InvalidPaymentDataError,
    PaymentProviderError,
    PaymentProviderNotConfiguredError,
    PaymentProviderRateLimitError,
    PaymentProviderRejectedError,
    PaymentProviderTimeoutError,
    PaymentSignatureInvalidError,
)


@pytest.mark.unit
def test_signature_verifier_uses_dedicated_signature_secret_and_supports_rotation() -> None:
    sig_primary = "sig-secret-primary-2026"
    sig_previous = "sig-secret-previous-2025"
    server_key = "SB-Mid-server-should-not-verify-webhooks"

    verifier = MidtransSignatureVerifier([sig_primary, sig_previous])
    assert verifier.configured_key_count == 2

    valid_primary = compute_midtrans_signature(
        order_id="KUL-ORD-20261205-ABCD1234-P01",
        status_code="200",
        gross_amount="50000.00",
        signature_secret_key=sig_primary,
    )
    valid_previous = compute_midtrans_signature(
        order_id="KUL-ORD-20261205-ABCD1234-P01",
        status_code="200",
        gross_amount="50000.00",
        signature_secret_key=sig_previous,
    )
    wrong_server_key_sig = compute_midtrans_signature(
        order_id="KUL-ORD-20261205-ABCD1234-P01",
        status_code="200",
        gross_amount="50000.00",
        signature_secret_key=server_key,
    )

    assert verifier.verify(
        order_id="KUL-ORD-20261205-ABCD1234-P01",
        status_code="200",
        gross_amount="50000.00",
        provided_signature=valid_primary,
    )
    assert verifier.verify(
        order_id="KUL-ORD-20261205-ABCD1234-P01",
        status_code="200",
        gross_amount="50000.00",
        provided_signature=valid_previous,
    )
    # Server key must NOT verify webhooks when Signature Secret Key is configured
    assert not verifier.verify(
        order_id="KUL-ORD-20261205-ABCD1234-P01",
        status_code="200",
        gross_amount="50000.00",
        provided_signature=wrong_server_key_sig,
    )
    # Tampered amount must fail
    with pytest.raises(PaymentSignatureInvalidError):
        verifier.verify_or_raise(
            order_id="KUL-ORD-20261205-ABCD1234-P01",
            status_code="200",
            gross_amount="50001.00",
            provided_signature=valid_primary,
        )


@pytest.mark.unit
def test_midtrans_request_builder_validates_currency_whole_idr_and_item_totals() -> None:
    payload = MidtransRequestBuilder.build_qris_charge_payload(
        GatewayQRISChargeRequest(
            gateway_order_id="KUL-ORD-20261205-AA11BB22-P01",
            amount=Decimal("75000.00"),
            currency="IDR",
            acquirer="gopay",
            items=(
                GatewayQRISItemDetail(
                    item_id="prod-1",
                    name="Bakpia Pathok Original",
                    unit_price=Decimal("25000.00"),
                    quantity=3,
                ),
            ),
        )
    )
    assert payload == {
        "payment_type": "qris",
        "transaction_details": {
            "order_id": "KUL-ORD-20261205-AA11BB22-P01",
            "gross_amount": 75000,
        },
        "item_details": [
            {
                "id": "prod-1",
                "price": 25000,
                "quantity": 3,
                "name": "Bakpia Pathok Original",
            }
        ],
        "qris": {"acquirer": "gopay"},
    }

    with pytest.raises(InvalidPaymentDataError):
        MidtransRequestBuilder.build_qris_charge_payload(
            GatewayQRISChargeRequest(
                gateway_order_id="ORD-USD",
                amount=Decimal("100.00"),
                currency="USD",
            )
        )

    with pytest.raises(InvalidPaymentDataError):
        MidtransRequestBuilder.build_qris_charge_payload(
            GatewayQRISChargeRequest(
                gateway_order_id="ORD-FRAC",
                amount=Decimal("25000.50"),
                currency="IDR",
            )
        )

    with pytest.raises(InvalidPaymentDataError):
        MidtransRequestBuilder.build_qris_charge_payload(
            GatewayQRISChargeRequest(
                gateway_order_id="ORD-MISMATCH",
                amount=Decimal("75000.00"),
                currency="IDR",
                items=(
                    GatewayQRISItemDetail(
                        item_id="prod-1",
                        name="Bakpia",
                        unit_price=Decimal("20000.00"),
                        quantity=2,
                    ),
                ),
            )
        )


@pytest.mark.unit
def test_midtrans_core_api_client_charge_status_cancel_and_error_mapping() -> None:
    server_key = "SB-Mid-server-TestKey12345"
    expected_auth = "Basic " + base64.b64encode(f"{server_key}:".encode()).decode("ascii")
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        assert request.headers["Authorization"] == expected_auth

        if request.method == "POST" and request.url.path == "/v2/charge":
            body = json.loads(request.content.decode("utf-8"))
            order_id = body["transaction_details"]["order_id"]
            if order_id.endswith("REJECT"):
                return httpx.Response(
                    200,
                    json={
                        "status_code": "406",
                        "status_message": "Duplicate order ID",
                    },
                )
            if order_id.endswith("TIMEOUT"):
                raise httpx.ReadTimeout("Simulated sandbox timeout")
            if order_id.endswith("RATE"):
                return httpx.Response(429, json={"status_code": "429", "status_message": "Slow"})
            return httpx.Response(
                200,
                json={
                    "status_code": "201",
                    "status_message": "QRIS transaction is created",
                    "transaction_id": "midtrans-tx-001",
                    "order_id": order_id,
                    "merchant_id": "G123456789",
                    "gross_amount": "50000.00",
                    "currency": "IDR",
                    "payment_type": "qris",
                    "transaction_time": "2026-12-05 10:00:00",
                    "transaction_status": "pending",
                    "fraud_status": "accept",
                    "acquirer": "gopay",
                    "qr_string": "00020101021226660014ID.TEST.QRIS",
                    "expiry_time": "2026-12-05 10:15:00",
                    "actions": [
                        {
                            "name": "generate-qr-code",
                            "method": "GET",
                            "url": "https://api.sandbox.midtrans.com/v2/qris/midtrans-tx-001/qr-code",
                        }
                    ],
                },
            )

        if request.method == "GET" and request.url.path == "/v2/ORD-OK-P01/status":
            return httpx.Response(
                200,
                json={
                    "status_code": "200",
                    "status_message": "Success, transaction is found",
                    "transaction_id": "midtrans-tx-001",
                    "order_id": "ORD-OK-P01",
                    "merchant_id": "G123456789",
                    "gross_amount": "50000.00",
                    "currency": "IDR",
                    "payment_type": "qris",
                    "transaction_status": "settlement",
                    "fraud_status": "accept",
                    "settlement_time": "2026-12-05 10:02:00",
                },
            )

        if request.method == "GET" and request.url.path == "/v2/ORD-MISSING/status":
            return httpx.Response(
                200,
                json={
                    "status_code": "404",
                    "status_message": "Transaction doesn't exist.",
                },
            )

        if request.method == "POST" and request.url.path == "/v2/ORD-OK-P01/cancel":
            return httpx.Response(
                200,
                json={
                    "status_code": "200",
                    "status_message": "Success, transaction is canceled",
                    "transaction_id": "midtrans-tx-001",
                    "order_id": "ORD-OK-P01",
                    "transaction_status": "cancel",
                },
            )

        return httpx.Response(500, json={"status_code": "500", "status_message": "Server error"})

    client = MidtransCoreAPIClient(
        server_key=server_key,
        api_base_url="https://api.sandbox.midtrans.com",
        default_notification_url="https://api.kulakan.id/api/v1/payments/webhooks/midtrans",
        transport=httpx.MockTransport(handler),
    )

    charge = client.create_qris_charge(
        GatewayQRISChargeRequest(gateway_order_id="ORD-OK-P01", amount=Decimal("50000.00"))
    )
    assert charge.gateway_transaction_id == "midtrans-tx-001"
    assert charge.qr_string == "00020101021226660014ID.TEST.QRIS"
    assert charge.qr_code_url == "https://api.sandbox.midtrans.com/v2/qris/midtrans-tx-001/qr-code"
    assert charge.expiry_time == datetime(2026, 12, 5, 3, 15, 0, tzinfo=UTC)  # WIB -> UTC
    assert (
        captured_requests[0].headers["X-Override-Notification"]
        == "https://api.kulakan.id/api/v1/payments/webhooks/midtrans"
    )

    status = client.get_transaction_status("ORD-OK-P01")
    assert status.found is True
    assert status.transaction_status == "settlement"
    assert status.settlement_time == datetime(2026, 12, 5, 3, 2, 0, tzinfo=UTC)

    missing = client.get_transaction_status("ORD-MISSING")
    assert missing.found is False
    assert missing.status_code == "404"

    cancelled = client.cancel_transaction("ORD-OK-P01")
    assert cancelled.transaction_status == "cancel"

    with pytest.raises(PaymentProviderRejectedError):
        client.create_qris_charge(
            GatewayQRISChargeRequest(gateway_order_id="ORD-REJECT", amount=Decimal("50000.00"))
        )

    with pytest.raises(PaymentProviderTimeoutError):
        client.create_qris_charge(
            GatewayQRISChargeRequest(gateway_order_id="ORD-TIMEOUT", amount=Decimal("50000.00"))
        )

    with pytest.raises(PaymentProviderRateLimitError):
        client.create_qris_charge(
            GatewayQRISChargeRequest(gateway_order_id="ORD-RATE", amount=Decimal("50000.00"))
        )

    with pytest.raises(PaymentProviderError):
        client.get_transaction_status("ORD-500")


@pytest.mark.unit
def test_provider_and_verifier_factories_fail_closed_when_unconfigured() -> None:
    unconfigured = Settings(_env_file=None, app_env="test", database_url="sqlite:///:memory:")
    with pytest.raises(PaymentProviderNotConfiguredError):
        create_payment_provider(unconfigured)
    with pytest.raises(PaymentProviderNotConfiguredError):
        create_signature_verifier(unconfigured)

    mock_settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        midtrans_provider="mock",
    )
    provider = create_payment_provider(mock_settings)
    assert isinstance(provider, MockPaymentProvider)
    assert parse_midtrans_timestamp(None) is None
    assert parse_midtrans_timestamp("") is None
