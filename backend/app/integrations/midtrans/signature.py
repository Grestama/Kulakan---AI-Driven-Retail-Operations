"""Midtrans HTTP notification SHA-512 signature verification (Access Keys Oct 28, 2026)."""

import hashlib
import hmac
from collections.abc import Sequence

from app.modules.payments.exceptions import (
    PaymentProviderNotConfiguredError,
    PaymentSignatureInvalidError,
)


def compute_midtrans_signature(
    *,
    order_id: str,
    status_code: str,
    gross_amount: str,
    signature_secret_key: str,
) -> str:
    """Compute Midtrans webhook SHA-512 hex digest: SHA512(order_id+status_code+gross_amount+key).

    IMPORTANT: ``gross_amount`` MUST be the exact raw string sent by Midtrans in the webhook JSON
    (e.g., ``"50000.00"``) without reformatting, while ``signature_secret_key`` MUST be the
    dedicated Signature Secret Key configured on the backend.
    """
    raw = f"{order_id}{status_code}{gross_amount}{signature_secret_key}"
    return hashlib.sha512(raw.encode("utf-8")).hexdigest()


class MidtransSignatureVerifier:
    """Constant-time SHA-512 webhook verifier supporting zero-downtime secret key rotation."""

    def __init__(self, secret_keys: Sequence[str]) -> None:
        cleaned = tuple(k.strip() for k in secret_keys if isinstance(k, str) and k.strip())
        if not cleaned:
            raise PaymentProviderNotConfiguredError(
                "Midtrans webhook Signature Secret Key is not configured."
            )
        self._secret_keys = cleaned

    @property
    def configured_key_count(self) -> int:
        """Return count of active/rotation signature keys without exposing secret values."""
        return len(self._secret_keys)

    def verify(
        self,
        *,
        order_id: str,
        status_code: str,
        gross_amount: str,
        provided_signature: str | None,
    ) -> bool:
        """Return True iff ``provided_signature`` matches any configured Signature Secret Key."""
        if not provided_signature or not isinstance(provided_signature, str):
            return False
        normalized_provided = provided_signature.strip().lower()
        if len(normalized_provided) != 128:
            return False

        matched = False
        for key in self._secret_keys:
            expected = compute_midtrans_signature(
                order_id=order_id,
                status_code=status_code,
                gross_amount=gross_amount,
                signature_secret_key=key,
            )
            if hmac.compare_digest(expected, normalized_provided):
                matched = True
        return matched

    def verify_or_raise(
        self,
        *,
        order_id: str,
        status_code: str,
        gross_amount: str,
        provided_signature: str | None,
    ) -> None:
        """Verify signature in constant time or raise PaymentSignatureInvalidError (HTTP 401)."""
        if not self.verify(
            order_id=order_id,
            status_code=status_code,
            gross_amount=gross_amount,
            provided_signature=provided_signature,
        ):
            raise PaymentSignatureInvalidError("Invalid Midtrans notification signature.")
