"""BYO-Merchant Midtrans configuration management & dynamic credential resolution."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext, assert_store_parameter_matches_scope
from app.core.security.encryption import CredentialEncryptor, mask_secret_key
from app.core.security.permissions import Permission, UserRole
from app.db.models.payment import PaymentAttempt
from app.db.models.payment_config import StorePaymentConfig
from app.integrations.midtrans.base import PaymentProvider
from app.integrations.midtrans.circuit_breaker import (
    MerchantCircuitBreaker,
    get_merchant_circuit_breaker,
)
from app.integrations.midtrans.client import MidtransCoreAPIClient
from app.integrations.midtrans.factory import (
    create_payment_provider,
    create_signature_verifier,
)
from app.integrations.midtrans.signature import MidtransSignatureVerifier
from app.modules.audit.service import AuditService
from app.modules.payments.exceptions import PaymentProviderNotConfiguredError
from app.shared.exceptions.base import ForbiddenError, NotFoundError, ValidationAppError

MidtransEnvironment = Literal["sandbox", "production"]
VerificationStatus = Literal["unverified", "verified", "invalid"]
QRISStatus = Literal["production", "sandbox", "not_configured", "invalid"]

_PLACEHOLDER_MARKERS = ("replace-with", "your-", "changeme", "placeholder", "dummy", "example")
_SANDBOX_BASE_URL = "https://api.sandbox.midtrans.com"
_PRODUCTION_BASE_URL = "https://api.midtrans.com"


def _is_usable_secret(value: str | None) -> bool:
    if not value:
        return False
    lower = value.strip().lower()
    return bool(lower) and not any(marker in lower for marker in _PLACEHOLDER_MARKERS)


def _midtrans_base_url_for_env(settings: Settings, environment: str) -> str:
    if environment == "production":
        return _PRODUCTION_BASE_URL
    if settings.midtrans_api_base_url and settings.midtrans_environment == "sandbox":
        return settings.midtrans_api_base_url.rstrip("/")
    return _SANDBOX_BASE_URL


def _build_aad(store_id: uuid.UUID, provider: str, environment: str, version: int) -> str:
    return f"{store_id}:{provider}:{environment}:{version}"


def _build_central_webhook_url(settings: Settings) -> str:
    if settings.midtrans_notification_url:
        return settings.midtrans_notification_url
    base = settings.app_base_url.rstrip("/")
    prefix = settings.api_v1_prefix.rstrip("/")
    return f"{base}{prefix}/payments/webhooks/midtrans"


class PaymentEnvironmentSlotResponse(BaseModel):
    """Secret-free status & masked metadata for one Midtrans environment slot."""

    environment: MidtransEnvironment
    is_configured: bool
    is_enabled: bool
    merchant_id: str | None = None
    server_key_masked: str | None = None
    credential_version: int | None = None
    qris_acquirer: str | None = None
    qris_expiry_minutes: int = 15
    verification_status: VerificationStatus = "unverified"
    last_verified_at: datetime | None = None
    last_verification_message: str | None = None
    updated_at: datetime | None = None


class StorePaymentGatewaySettingsResponse(BaseModel):
    """Owner-facing summary of Cash & BYO-Merchant Midtrans QRIS slots."""

    store_id: uuid.UUID
    cash_enabled: bool = True
    active_environment: MidtransEnvironment | None = None
    webhook_url: str
    sandbox: PaymentEnvironmentSlotResponse
    production: PaymentEnvironmentSlotResponse


class UpsertMidtransConfigRequest(BaseModel):
    """Write-only payload to save/rotate BYO-Merchant Midtrans credentials for one slot."""

    model_config = ConfigDict(extra="forbid")

    store_id: uuid.UUID | None = None
    merchant_id: str = Field(min_length=2, max_length=64)
    server_key: str | None = Field(default=None, max_length=255)
    qris_acquirer: str | None = Field(default=None, max_length=32)
    qris_expiry_minutes: int = Field(default=15, ge=15, le=1440)
    verify_connection: bool = True
    enable_after_verify: bool = False


class SetActivePaymentEnvironmentRequest(BaseModel):
    """Switch active QRIS environment (sandbox / production) or disable QRIS (Cash only)."""

    model_config = ConfigDict(extra="forbid")

    store_id: uuid.UUID | None = None
    active_environment: MidtransEnvironment | None = None


class TestMidtransConnectionResponse(BaseModel):
    """Live credential check response from Midtrans Core API."""

    environment: MidtransEnvironment
    verified: bool
    verification_status: VerificationStatus
    message: str
    checked_at: datetime


class POSPaymentCapabilitiesResponse(BaseModel):
    """POS-facing non-secret payment readiness summary (safe for Owner, Admin & Kasir)."""

    cash_enabled: bool = True
    qris_enabled: bool
    qris_environment: MidtransEnvironment | None = None
    qris_status: QRISStatus
    qris_message: str
    qris_expiry_minutes: int = 15
    provider: str = "midtrans"


@dataclass(frozen=True)
class ResolvedMerchantPaymentContext:
    """Resolved backend provider & credential metadata for a single merchant/attempt."""

    provider: PaymentProvider
    merchant_id: str | None
    environment: str
    payment_config_id: uuid.UUID | None
    qris_expiry_minutes: int


class StorePaymentConfigService:
    """Owner-only BYO-Merchant Midtrans credential management & POS capability query service."""

    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        circuit_breaker: MerchantCircuitBreaker | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._transport = transport
        self._circuit_breaker = circuit_breaker or get_merchant_circuit_breaker()
        self._encryptor = CredentialEncryptor.from_settings(settings)
        self._audit = AuditService(session)

    @staticmethod
    def _require_owner(actor: AuthContext) -> None:
        if actor.role != UserRole.STORE_OWNER or not actor.has_permission(
            Permission.SETTINGS_MANAGE
        ):
            raise ForbiddenError(
                "Hanya Pemilik UMKM (Owner) yang dapat melihat atau mengubah konfigurasi "
                "payment gateway Midtrans."
            )

    @staticmethod
    def _require_pos_or_settings_read(actor: AuthContext) -> None:
        if not (
            actor.has_permission(Permission.POS_ACCESS)
            or actor.has_permission(Permission.SETTINGS_MANAGE)
            or actor.has_permission(Permission.SALES_READ)
        ):
            raise ForbiddenError("Anda tidak memiliki akses ke status pembayaran POS toko ini.")

    def _get_active_slot(
        self,
        store_id: uuid.UUID,
        environment: MidtransEnvironment,
    ) -> StorePaymentConfig | None:
        stmt = (
            select(StorePaymentConfig)
            .where(
                StorePaymentConfig.store_id == store_id,
                StorePaymentConfig.provider == "midtrans",
                StorePaymentConfig.environment == environment,
                StorePaymentConfig.is_active_version.is_(True),
                StorePaymentConfig.revoked_at.is_(None),
            )
            .order_by(StorePaymentConfig.credential_version.desc())
        )
        return self._session.scalars(stmt).first()

    def _get_latest_version_number(
        self,
        store_id: uuid.UUID,
        environment: MidtransEnvironment,
    ) -> int:
        stmt = (
            select(StorePaymentConfig.credential_version)
            .where(
                StorePaymentConfig.store_id == store_id,
                StorePaymentConfig.provider == "midtrans",
                StorePaymentConfig.environment == environment,
            )
            .order_by(StorePaymentConfig.credential_version.desc())
        )
        latest = self._session.scalar(stmt)
        return int(latest) if latest is not None else 0

    def _get_enabled_slot(self, store_id: uuid.UUID) -> StorePaymentConfig | None:
        stmt = select(StorePaymentConfig).where(
            StorePaymentConfig.store_id == store_id,
            StorePaymentConfig.provider == "midtrans",
            StorePaymentConfig.is_enabled.is_(True),
            StorePaymentConfig.is_active_version.is_(True),
            StorePaymentConfig.revoked_at.is_(None),
        )
        return self._session.scalars(stmt).first()

    @staticmethod
    def _to_slot_response(
        environment: MidtransEnvironment,
        cfg: StorePaymentConfig | None,
        *,
        default_expiry: int,
    ) -> PaymentEnvironmentSlotResponse:
        if cfg is None:
            return PaymentEnvironmentSlotResponse(
                environment=environment,
                is_configured=False,
                is_enabled=False,
                qris_expiry_minutes=default_expiry,
            )
        return PaymentEnvironmentSlotResponse(
            environment=environment,
            is_configured=True,
            is_enabled=cfg.is_enabled,
            merchant_id=cfg.merchant_id,
            server_key_masked=cfg.server_key_masked,
            credential_version=cfg.credential_version,
            qris_acquirer=cfg.qris_acquirer,
            qris_expiry_minutes=cfg.qris_expiry_minutes,
            verification_status=cfg.verification_status,  # type: ignore[arg-type]
            last_verified_at=cfg.last_verified_at,
            last_verification_message=cfg.last_verification_message,
            updated_at=cfg.updated_at,
        )

    def _build_gateway_settings_response(
        self,
        store_id: uuid.UUID,
    ) -> StorePaymentGatewaySettingsResponse:
        sandbox_cfg = self._get_active_slot(store_id, "sandbox")
        prod_cfg = self._get_active_slot(store_id, "production")
        active_env: MidtransEnvironment | None = None
        if prod_cfg is not None and prod_cfg.is_enabled:
            active_env = "production"
        elif sandbox_cfg is not None and sandbox_cfg.is_enabled:
            active_env = "sandbox"

        return StorePaymentGatewaySettingsResponse(
            store_id=store_id,
            cash_enabled=True,
            active_environment=active_env,
            webhook_url=_build_central_webhook_url(self._settings),
            sandbox=self._to_slot_response(
                "sandbox",
                sandbox_cfg,
                default_expiry=self._settings.midtrans_default_qris_expiry_minutes,
            ),
            production=self._to_slot_response(
                "production",
                prod_cfg,
                default_expiry=self._settings.midtrans_default_qris_expiry_minutes,
            ),
        )

    @staticmethod
    def _validate_merchant_inputs(
        *,
        environment: MidtransEnvironment,
        merchant_id: str,
        server_key: str | None,
        require_server_key: bool,
    ) -> tuple[str, str | None]:
        cleaned_merchant = merchant_id.strip()
        if not cleaned_merchant or not _is_usable_secret(cleaned_merchant):
            raise ValidationAppError("Merchant ID Midtrans wajib diisi dengan nilai yang valid.")

        if server_key is None or not server_key.strip():
            if require_server_key:
                raise ValidationAppError("Server Key Midtrans wajib diisi saat pertama kali setup.")
            return cleaned_merchant, None

        cleaned_key = server_key.strip()
        if not _is_usable_secret(cleaned_key):
            raise ValidationAppError("Server Key Midtrans tidak boleh berisi nilai placeholder.")
        if environment == "sandbox" and cleaned_key.startswith("Mid-server-"):
            raise ValidationAppError(
                "Server Key Production (Mid-server-...) tidak boleh disimpan pada slot Sandbox."
            )
        if environment == "production" and cleaned_key.startswith("SB-Mid-server-"):
            raise ValidationAppError(
                "Server Key Sandbox (SB-Mid-server-...) tidak boleh disimpan pada slot Production."
            )
        return cleaned_merchant, cleaned_key

    def _build_client_for_key(
        self,
        *,
        store_id: uuid.UUID,
        environment: str,
        server_key: str,
        acquirer: str | None,
    ) -> MidtransCoreAPIClient:
        return MidtransCoreAPIClient(
            server_key=server_key,
            api_base_url=_midtrans_base_url_for_env(self._settings, environment),
            timeout_seconds=self._settings.midtrans_timeout_seconds,
            default_acquirer=acquirer or self._settings.midtrans_qris_acquirer,
            transport=self._transport,
            circuit_breaker=self._circuit_breaker,
            circuit_key=f"{store_id}:{environment}",
        )

    def get_gateway_settings(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID | None = None,
    ) -> StorePaymentGatewaySettingsResponse:
        """Return Owner-only secret-free Midtrans Sandbox & Production slot status."""
        self._require_owner(actor)
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        return self._build_gateway_settings_response(scoped_store_id)

    def upsert_environment_config(
        self,
        actor: AuthContext,
        environment: MidtransEnvironment,
        payload: UpsertMidtransConfigRequest,
    ) -> StorePaymentGatewaySettingsResponse:
        """Create or rotate an encrypted Midtrans credential slot for the store."""
        self._require_owner(actor)
        scoped_store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        existing = self._get_active_slot(scoped_store_id, environment)

        cleaned_merchant, cleaned_key = self._validate_merchant_inputs(
            environment=environment,
            merchant_id=payload.merchant_id,
            server_key=payload.server_key,
            require_server_key=(existing is None),
        )
        cleaned_acquirer = payload.qris_acquirer.strip() if payload.qris_acquirer else None
        if cleaned_acquirer == "":
            cleaned_acquirer = None

        now = datetime.now(UTC)
        is_key_rotation = cleaned_key is not None and existing is not None

        if cleaned_key is not None:
            next_version = self._get_latest_version_number(scoped_store_id, environment) + 1
            aad = _build_aad(scoped_store_id, "midtrans", environment, next_version)
            ciphertext, enc_version = self._encryptor.encrypt(cleaned_key, aad=aad)
            masked = mask_secret_key(cleaned_key)

            # Deactivate previous active slot version cleanly while preserving history
            if existing is not None:
                existing.is_active_version = False
                existing.is_enabled = False
                self._session.flush()

            target = StorePaymentConfig(
                store_id=scoped_store_id,
                merchant_account_id=scoped_store_id,
                provider="midtrans",
                environment=environment,
                credential_version=next_version,
                merchant_id=cleaned_merchant,
                server_key_encrypted=ciphertext,
                server_key_masked=masked,
                encryption_key_version=enc_version,
                qris_acquirer=cleaned_acquirer,
                qris_expiry_minutes=payload.qris_expiry_minutes,
                is_active_version=True,
                is_enabled=False,
                verification_status="unverified",
                created_by=actor.user_id,
            )
            self._session.add(target)
            plaintext_key_for_verify = cleaned_key
        else:
            assert existing is not None
            target = existing
            target.merchant_id = cleaned_merchant
            target.qris_acquirer = cleaned_acquirer
            target.qris_expiry_minutes = payload.qris_expiry_minutes
            aad = _build_aad(
                scoped_store_id,
                "midtrans",
                environment,
                target.credential_version,
            )
            plaintext_key_for_verify = self._encryptor.decrypt(
                target.server_key_encrypted,
                aad=aad,
                key_version=target.encryption_key_version,
            )

        if payload.verify_connection:
            client = self._build_client_for_key(
                store_id=scoped_store_id,
                environment=environment,
                server_key=plaintext_key_for_verify,
                acquirer=target.qris_acquirer,
            )
            ok, msg = client.verify_credentials()
            target.verification_status = "verified" if ok else "invalid"
            target.last_verified_at = now
            target.last_verification_message = msg[:255]
        elif is_key_rotation:
            target.verification_status = "unverified"
            target.last_verified_at = None
            target.last_verification_message = "Menunggu uji koneksi."

        if payload.enable_after_verify:
            if target.verification_status != "verified":
                target.is_enabled = False
            else:
                other_env: MidtransEnvironment = (
                    "production" if environment == "sandbox" else "sandbox"
                )
                other_slot = self._get_active_slot(scoped_store_id, other_env)
                if other_slot is not None and other_slot.is_enabled:
                    other_slot.is_enabled = False
                    self._session.flush()
                target.is_enabled = True

        self._session.flush()
        self._audit.record_event(
            store_id=scoped_store_id,
            actor_id=actor.user_id,
            action="payment_config.rotated" if is_key_rotation else "payment_config.configured",
            entity_type="store_payment_config",
            entity_id=target.id,
            metadata={
                "environment": environment,
                "merchant_id": target.merchant_id,
                "credential_version": target.credential_version,
                "verification_status": target.verification_status,
                "is_enabled": target.is_enabled,
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        return self._build_gateway_settings_response(scoped_store_id)

    def test_connection(
        self,
        actor: AuthContext,
        environment: MidtransEnvironment,
        *,
        store_id: uuid.UUID | None = None,
    ) -> TestMidtransConnectionResponse:
        """Verify stored Server Key & environment directly against Midtrans Core API."""
        self._require_owner(actor)
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        slot = self._get_active_slot(scoped_store_id, environment)
        if slot is None:
            raise NotFoundError(
                f"Konfigurasi Midtrans untuk slot '{environment}' belum tersimpan di toko ini."
            )

        aad = _build_aad(scoped_store_id, "midtrans", environment, slot.credential_version)
        plaintext_key = self._encryptor.decrypt(
            slot.server_key_encrypted,
            aad=aad,
            key_version=slot.encryption_key_version,
        )
        client = self._build_client_for_key(
            store_id=scoped_store_id,
            environment=environment,
            server_key=plaintext_key,
            acquirer=slot.qris_acquirer,
        )
        ok, msg = client.verify_credentials()
        checked_at = datetime.now(UTC)
        slot.verification_status = "verified" if ok else "invalid"
        slot.last_verified_at = checked_at
        slot.last_verification_message = msg[:255]
        if not ok and slot.is_enabled:
            slot.is_enabled = False

        self._audit.record_event(
            store_id=scoped_store_id,
            actor_id=actor.user_id,
            action="payment_config.verified",
            entity_type="store_payment_config",
            entity_id=slot.id,
            metadata={
                "environment": environment,
                "verified": ok,
                "credential_version": slot.credential_version,
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        return TestMidtransConnectionResponse(
            environment=environment,
            verified=ok,
            verification_status=slot.verification_status,  # type: ignore[arg-type]
            message=msg,
            checked_at=checked_at,
        )

    def set_active_environment(
        self,
        actor: AuthContext,
        payload: SetActivePaymentEnvironmentRequest,
    ) -> StorePaymentGatewaySettingsResponse:
        """Enable either sandbox or production QRIS slot, or set None for Cash-only POS."""
        self._require_owner(actor)
        scoped_store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        sandbox_slot = self._get_active_slot(scoped_store_id, "sandbox")
        prod_slot = self._get_active_slot(scoped_store_id, "production")

        if payload.active_environment is None:
            for slot in (sandbox_slot, prod_slot):
                if slot is not None and slot.is_enabled:
                    slot.is_enabled = False
            self._audit.record_event(
                store_id=scoped_store_id,
                actor_id=actor.user_id,
                action="payment_config.disabled",
                entity_type="store",
                entity_id=scoped_store_id,
                metadata={"active_environment": None},
            )
            self._session.commit()
            self._audit.emit_committed_events()
            return self._build_gateway_settings_response(scoped_store_id)

        target = prod_slot if payload.active_environment == "production" else sandbox_slot
        other = sandbox_slot if payload.active_environment == "production" else prod_slot
        if target is None:
            raise ValidationAppError(
                f"Slot Midtrans '{payload.active_environment}' belum dikonfigurasi."
            )
        if target.verification_status != "verified":
            raise ValidationAppError(
                f"Uji koneksi slot '{payload.active_environment}' harus berhasil sebelum "
                "diaktifkan untuk kasir."
            )

        if other is not None and other.is_enabled:
            other.is_enabled = False
            self._session.flush()
        target.is_enabled = True

        self._audit.record_event(
            store_id=scoped_store_id,
            actor_id=actor.user_id,
            action="payment_config.environment_switched",
            entity_type="store_payment_config",
            entity_id=target.id,
            metadata={
                "active_environment": payload.active_environment,
                "credential_version": target.credential_version,
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        return self._build_gateway_settings_response(scoped_store_id)

    def revoke_environment_config(
        self,
        actor: AuthContext,
        environment: MidtransEnvironment,
        *,
        store_id: uuid.UUID | None = None,
    ) -> StorePaymentGatewaySettingsResponse:
        """Revoke the active Midtrans credential version for one slot (POS Cash stays active)."""
        self._require_owner(actor)
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        slot = self._get_active_slot(scoped_store_id, environment)
        if slot is None:
            raise NotFoundError(f"Slot Midtrans '{environment}' tidak aktif atau belum ada.")

        slot.revoked_at = datetime.now(UTC)
        slot.is_enabled = False
        slot.is_active_version = False
        self._audit.record_event(
            store_id=scoped_store_id,
            actor_id=actor.user_id,
            action="payment_config.revoked",
            entity_type="store_payment_config",
            entity_id=slot.id,
            metadata={
                "environment": environment,
                "credential_version": slot.credential_version,
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        return self._build_gateway_settings_response(scoped_store_id)

    def get_pos_capabilities(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID | None = None,
    ) -> POSPaymentCapabilitiesResponse:
        """Return safe cash/QRIS availability for POS screens without leaking keys."""
        self._require_pos_or_settings_read(actor)
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)

        enabled_cfg = self._get_enabled_slot(scoped_store_id)
        if enabled_cfg is not None:
            if enabled_cfg.verification_status == "verified":
                env_val: MidtransEnvironment = (
                    "production" if enabled_cfg.environment == "production" else "sandbox"
                )
                return POSPaymentCapabilitiesResponse(
                    cash_enabled=True,
                    qris_enabled=True,
                    qris_environment=env_val,
                    qris_status=env_val,
                    qris_message=(
                        "QRIS Dinamis Midtrans aktif (Production)."
                        if env_val == "production"
                        else "QRIS Dinamis aktif pada mode Sandbox (Uji Coba)."
                    ),
                    qris_expiry_minutes=enabled_cfg.qris_expiry_minutes,
                    provider="midtrans",
                )
            return POSPaymentCapabilitiesResponse(
                cash_enabled=True,
                qris_enabled=False,
                qris_environment=(
                    "production" if enabled_cfg.environment == "production" else "sandbox"
                ),
                qris_status="invalid",
                qris_message=(
                    "Kredensial Midtrans belum terverifikasi. Pembayaran Tunai tetap aktif."
                ),
                qris_expiry_minutes=enabled_cfg.qris_expiry_minutes,
                provider="midtrans",
            )

        # Non-production global dev/test compatibility when store hasn't stored BYO config yet
        if not self._settings.is_production:
            if self._settings.midtrans_provider == "mock":
                return POSPaymentCapabilitiesResponse(
                    cash_enabled=True,
                    qris_enabled=True,
                    qris_environment="sandbox",
                    qris_status="sandbox",
                    qris_message="Simulator pembayaran lokal aktif untuk pengujian dev.",
                    qris_expiry_minutes=self._settings.midtrans_default_qris_expiry_minutes,
                    provider="mock",
                )
            env_key = (
                self._settings.midtrans_server_key.get_secret_value()
                if self._settings.midtrans_server_key
                else None
            )
            if _is_usable_secret(env_key):
                return POSPaymentCapabilitiesResponse(
                    cash_enabled=True,
                    qris_enabled=True,
                    qris_environment="sandbox",
                    qris_status="sandbox",
                    qris_message="QRIS Sandbox fallback dev aktif.",
                    qris_expiry_minutes=self._settings.midtrans_default_qris_expiry_minutes,
                    provider="midtrans",
                )

        return POSPaymentCapabilitiesResponse(
            cash_enabled=True,
            qris_enabled=False,
            qris_environment=None,
            qris_status="not_configured",
            qris_message=(
                "Midtrans QRIS belum dihubungkan oleh Pemilik UMKM. "
                "POS berjalan penuh dalam mode Tunai."
            ),
            qris_expiry_minutes=self._settings.midtrans_default_qris_expiry_minutes,
            provider="midtrans",
        )


class MerchantCredentialResolver:
    """Resolves the exact PaymentProvider & webhook signature verifier per store or attempt."""

    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        circuit_breaker: MerchantCircuitBreaker | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._transport = transport
        self._circuit_breaker = circuit_breaker or get_merchant_circuit_breaker()

    def _decrypt_and_build_client(self, cfg: StorePaymentConfig) -> MidtransCoreAPIClient:
        encryptor = CredentialEncryptor.from_settings(self._settings)
        aad = _build_aad(cfg.store_id, cfg.provider, cfg.environment, cfg.credential_version)
        server_key = encryptor.decrypt(
            cfg.server_key_encrypted,
            aad=aad,
            key_version=cfg.encryption_key_version,
        )
        return MidtransCoreAPIClient(
            server_key=server_key,
            api_base_url=_midtrans_base_url_for_env(self._settings, cfg.environment),
            timeout_seconds=self._settings.midtrans_timeout_seconds,
            default_acquirer=cfg.qris_acquirer or self._settings.midtrans_qris_acquirer,
            transport=self._transport,
            circuit_breaker=self._circuit_breaker,
            circuit_key=f"{cfg.store_id}:{cfg.environment}",
        )

    def resolve_for_store(
        self,
        store_id: uuid.UUID,
        *,
        injected_provider: PaymentProvider | None = None,
    ) -> ResolvedMerchantPaymentContext:
        """Resolve the enabled & verified Midtrans provider for a new QRIS charge."""
        stmt = select(StorePaymentConfig).where(
            StorePaymentConfig.store_id == store_id,
            StorePaymentConfig.provider == "midtrans",
            StorePaymentConfig.is_enabled.is_(True),
            StorePaymentConfig.is_active_version.is_(True),
            StorePaymentConfig.revoked_at.is_(None),
        )
        cfg = self._session.scalars(stmt).first()
        if cfg is not None:
            if cfg.verification_status != "verified":
                raise PaymentProviderNotConfiguredError(
                    "Kredensial Midtrans toko ini belum terverifikasi. "
                    "Minta Pemilik UMKM untuk menguji koneksi di Pengaturan Pembayaran; "
                    "pembayaran Tunai tetap dapat digunakan."
                )
            if isinstance(injected_provider, PaymentProvider):
                return ResolvedMerchantPaymentContext(
                    provider=injected_provider,
                    merchant_id=cfg.merchant_id,
                    environment=cfg.environment,
                    payment_config_id=cfg.id,
                    qris_expiry_minutes=cfg.qris_expiry_minutes,
                )
            client = self._decrypt_and_build_client(cfg)
            return ResolvedMerchantPaymentContext(
                provider=client,
                merchant_id=cfg.merchant_id,
                environment=cfg.environment,
                payment_config_id=cfg.id,
                qris_expiry_minutes=cfg.qris_expiry_minutes,
            )

        if isinstance(injected_provider, PaymentProvider):
            return ResolvedMerchantPaymentContext(
                provider=injected_provider,
                merchant_id=self._settings.midtrans_merchant_id,
                environment=self._settings.midtrans_environment,
                payment_config_id=None,
                qris_expiry_minutes=self._settings.midtrans_default_qris_expiry_minutes,
            )

        if not self._settings.is_production:
            return ResolvedMerchantPaymentContext(
                provider=create_payment_provider(self._settings, transport=self._transport),
                merchant_id=self._settings.midtrans_merchant_id,
                environment=self._settings.midtrans_environment,
                payment_config_id=None,
                qris_expiry_minutes=self._settings.midtrans_default_qris_expiry_minutes,
            )

        raise PaymentProviderNotConfiguredError(
            "Midtrans QRIS belum dihubungkan oleh Pemilik UMKM untuk toko ini. "
            "Pembayaran Tunai tetap aktif dan siap digunakan."
        )

    def resolve_for_attempt(
        self,
        attempt: PaymentAttempt,
        *,
        injected_provider: PaymentProvider | None = None,
    ) -> ResolvedMerchantPaymentContext:
        """Resolve the exact credential version originally used to create `attempt`."""
        if attempt.payment_config_id is not None:
            cfg = self._session.get(StorePaymentConfig, attempt.payment_config_id)
            if cfg is not None:
                if isinstance(injected_provider, PaymentProvider):
                    return ResolvedMerchantPaymentContext(
                        provider=injected_provider,
                        merchant_id=cfg.merchant_id,
                        environment=cfg.environment,
                        payment_config_id=cfg.id,
                        qris_expiry_minutes=cfg.qris_expiry_minutes,
                    )
                client = self._decrypt_and_build_client(cfg)
                return ResolvedMerchantPaymentContext(
                    provider=client,
                    merchant_id=cfg.merchant_id,
                    environment=cfg.environment,
                    payment_config_id=cfg.id,
                    qris_expiry_minutes=cfg.qris_expiry_minutes,
                )
        return self.resolve_for_store(attempt.store_id, injected_provider=injected_provider)

    def resolve_webhook_verifier_for_order(
        self,
        gateway_order_id: str,
        *,
        injected_verifier: MidtransSignatureVerifier | None = None,
    ) -> tuple[MidtransSignatureVerifier | None, str | None]:
        """Resolve SHA-512 verifier & expected merchant_id for an incoming central webhook."""
        cleaned_order_id = gateway_order_id.strip()
        attempt = self._session.scalars(
            select(PaymentAttempt).where(PaymentAttempt.gateway_order_id == cleaned_order_id)
        ).first()

        if attempt is not None and attempt.payment_config_id is not None:
            cfg = self._session.get(StorePaymentConfig, attempt.payment_config_id)
            if cfg is not None:
                encryptor = CredentialEncryptor.from_settings(self._settings)
                aad = _build_aad(
                    cfg.store_id,
                    cfg.provider,
                    cfg.environment,
                    cfg.credential_version,
                )
                server_key = encryptor.decrypt(
                    cfg.server_key_encrypted,
                    aad=aad,
                    key_version=cfg.encryption_key_version,
                )
                return MidtransSignatureVerifier([server_key]), cfg.merchant_id

        if isinstance(injected_verifier, MidtransSignatureVerifier):
            return injected_verifier, self._settings.midtrans_merchant_id

        try:
            fallback_verifier = create_signature_verifier(self._settings)
            return fallback_verifier, self._settings.midtrans_merchant_id
        except PaymentProviderNotConfiguredError:
            has_any_byo_config = self._session.scalars(
                select(StorePaymentConfig.id).where(
                    StorePaymentConfig.is_active_version.is_(True),
                    StorePaymentConfig.revoked_at.is_(None),
                )
            ).first()
            if has_any_byo_config is not None:
                return None, None
            raise
