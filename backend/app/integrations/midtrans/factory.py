"""Factory helpers constructing PaymentProvider & MidtransSignatureVerifier from Settings."""

import httpx

from app.core.config.settings import Settings
from app.integrations.midtrans.base import PaymentProvider
from app.integrations.midtrans.client import MidtransCoreAPIClient
from app.integrations.midtrans.mock import MockPaymentProvider
from app.integrations.midtrans.signature import MidtransSignatureVerifier
from app.modules.payments.exceptions import PaymentProviderNotConfiguredError

_PLACEHOLDER_MARKERS = ("replace-with", "your-", "changeme", "placeholder", "dummy")


def _is_placeholder_secret(value: str) -> bool:
    lower = value.strip().lower()
    return not lower or any(marker in lower for marker in _PLACEHOLDER_MARKERS)


def create_payment_provider(
    settings: Settings,
    *,
    transport: httpx.BaseTransport | None = None,
) -> PaymentProvider:
    """Create the configured PaymentProvider, failing closed when credentials are absent.

    NEVER silently falls back from ``midtrans`` to ``mock``.
    """
    if settings.midtrans_provider == "mock":
        if settings.is_production:
            raise PaymentProviderNotConfiguredError(
                "Mock payment provider is strictly forbidden in production."
            )
        return MockPaymentProvider(
            merchant_id=settings.midtrans_merchant_id or "G000000000",
        )

    if settings.midtrans_server_key is None:
        raise PaymentProviderNotConfiguredError(
            "Midtrans payment gateway is not configured (MIDTRANS_SERVER_KEY is missing)."
        )
    server_key = settings.midtrans_server_key.get_secret_value().strip()
    if _is_placeholder_secret(server_key):
        raise PaymentProviderNotConfiguredError(
            "Midtrans payment gateway has a placeholder or empty MIDTRANS_SERVER_KEY."
        )

    return MidtransCoreAPIClient(
        server_key=server_key,
        api_base_url=settings.effective_midtrans_api_base_url,
        timeout_seconds=settings.midtrans_timeout_seconds,
        default_notification_url=settings.midtrans_notification_url,
        default_acquirer=settings.midtrans_qris_acquirer,
        transport=transport,
    )


def create_signature_verifier(settings: Settings) -> MidtransSignatureVerifier:
    """Create MidtransSignatureVerifier using dedicated Signature Secret Key(s).

    Fails closed (HTTP 503) if ``MIDTRANS_SIGNATURE_SECRET_KEY`` is missing or placeholder.
    """
    valid_keys = [
        key for key in settings.midtrans_signature_secret_keys if not _is_placeholder_secret(key)
    ]
    if not valid_keys:
        raise PaymentProviderNotConfiguredError(
            "Midtrans webhook verification is not configured "
            "(MIDTRANS_SIGNATURE_SECRET_KEY is missing)."
        )
    return MidtransSignatureVerifier(valid_keys)
