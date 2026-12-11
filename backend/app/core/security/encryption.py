"""AES-256-GCM authenticated encryption utilities for per-merchant payment credentials."""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config.settings import Settings
from app.modules.payments.exceptions import PaymentProviderNotConfiguredError

_PLACEHOLDER_MARKERS = ("replace-with", "your-", "changeme", "placeholder", "dummy")
_NONCE_BYTES = 12


def _is_placeholder_secret(value: str | None) -> bool:
    if not value:
        return True
    lower = value.strip().lower()
    return not lower or any(marker in lower for marker in _PLACEHOLDER_MARKERS)


def _derive_aes_256_key(raw_secret: str) -> bytes:
    """Derive a deterministic 256-bit key from any secret string via SHA-256."""
    return hashlib.sha256(raw_secret.encode("utf-8")).digest()


def mask_secret_key(raw_key: str) -> str:
    """Return a non-reversible masked preview of a Midtrans Server Key for UI display."""
    cleaned = raw_key.strip()
    if len(cleaned) <= 6:
        return "••••"
    for prefix in ("SB-Mid-server-", "Mid-server-"):
        if cleaned.startswith(prefix) and len(cleaned) > len(prefix) + 4:
            return f"{prefix}••••{cleaned[-4:]}"
    return f"{cleaned[:4]}••••{cleaned[-4:]}"


class CredentialEncryptor:
    """AES-256-GCM credential encryptor supporting key versioning and AAD binding."""

    def __init__(
        self,
        *,
        primary_key: bytes,
        key_version: str = "v1",
        previous_key: bytes | None = None,
    ) -> None:
        if len(primary_key) != 32:
            raise ValueError("AES-256-GCM primary_key must be exactly 32 bytes.")
        if previous_key is not None and len(previous_key) != 32:
            raise ValueError("AES-256-GCM previous_key must be exactly 32 bytes.")
        self._primary_key = primary_key
        self._previous_key = previous_key
        self.key_version = key_version.strip() or "v1"

    @classmethod
    def from_settings(cls, settings: Settings) -> CredentialEncryptor:
        """Construct an encryptor from Settings, failing closed in production."""
        raw_primary = (
            settings.payment_credentials_encryption_key.get_secret_value().strip()
            if settings.payment_credentials_encryption_key is not None
            else None
        )
        if _is_placeholder_secret(raw_primary):
            if settings.is_production:
                raise PaymentProviderNotConfiguredError(
                    "PAYMENT_CREDENTIALS_ENCRYPTION_KEY is required in production to protect "
                    "merchant Midtrans credentials."
                )
            # Non-production domain-separated fallback derived from app SECRET_KEY
            dev_seed = f"kulakan-dev-payment-cred-v1:{settings.secret_key.get_secret_value()}"
            primary_bytes = _derive_aes_256_key(dev_seed)
        else:
            assert raw_primary is not None
            primary_bytes = _derive_aes_256_key(raw_primary)

        raw_prev = (
            settings.payment_credentials_encryption_key_previous.get_secret_value().strip()
            if settings.payment_credentials_encryption_key_previous is not None
            else None
        )
        prev_bytes = None if _is_placeholder_secret(raw_prev) else _derive_aes_256_key(raw_prev)

        return cls(
            primary_key=primary_bytes,
            key_version=settings.payment_credentials_encryption_key_version,
            previous_key=prev_bytes,
        )

    def encrypt(self, plaintext: str, *, aad: str) -> tuple[str, str]:
        """Encrypt `plaintext` with AES-256-GCM bound to `aad`, returning (b64, key_version)."""
        cleaned = plaintext.strip()
        if not cleaned:
            raise ValueError("Cannot encrypt an empty credential.")
        nonce = os.urandom(_NONCE_BYTES)
        aad_bytes = aad.encode("utf-8")
        ciphertext = AESGCM(self._primary_key).encrypt(nonce, cleaned.encode("utf-8"), aad_bytes)
        payload_b64 = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return payload_b64, self.key_version

    def decrypt(self, ciphertext_b64: str, *, aad: str, key_version: str | None = None) -> str:
        """Decrypt `ciphertext_b64` bound to `aad`, trying primary then previous master key."""
        try:
            raw = base64.urlsafe_b64decode(ciphertext_b64.encode("ascii"))
        except Exception as exc:
            raise PaymentProviderNotConfiguredError(
                "Stored merchant payment credential is corrupted."
            ) from exc

        if len(raw) <= _NONCE_BYTES:
            raise PaymentProviderNotConfiguredError(
                "Stored merchant payment credential payload is malformed."
            )

        nonce = raw[:_NONCE_BYTES]
        ct = raw[_NONCE_BYTES:]
        aad_bytes = aad.encode("utf-8")

        keys_to_try: list[bytes]
        if key_version and key_version != self.key_version and self._previous_key is not None:
            keys_to_try = [self._previous_key, self._primary_key]
        else:
            keys_to_try = [self._primary_key]
            if self._previous_key is not None:
                keys_to_try.append(self._previous_key)

        for key in keys_to_try:
            try:
                plain_bytes = AESGCM(key).decrypt(nonce, ct, aad_bytes)
                return plain_bytes.decode("utf-8")
            except InvalidTag:
                continue

        raise PaymentProviderNotConfiguredError(
            "Unable to decrypt stored merchant payment credential with configured key."
        )
