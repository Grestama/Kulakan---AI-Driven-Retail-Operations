"""Read-only System Capabilities endpoint exposing non-secret module readiness metadata."""

from __future__ import annotations

import shutil
import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext, get_current_auth_context
from app.db.models.payment_config import StorePaymentConfig
from app.shared.dependencies.database import get_db_session, get_settings_dependency

router = APIRouter()

CapabilityStatus = Literal["live", "simulated", "inactive", "not_configured"]

_PLACEHOLDER_MARKERS = (
    "replace-with",
    "your-",
    "changeme",
    "placeholder",
    "dummy",
    "example",
)


def _is_usable_value(raw: str | None) -> bool:
    """Return True when a non-secret or secret-extracted config string is genuinely set."""
    if not raw:
        return False
    lower = raw.strip().lower()
    if not lower:
        return False
    return not any(marker in lower for marker in _PLACEHOLDER_MARKERS)


class ModuleCapabilityItem(BaseModel):
    """Non-secret runtime status descriptor for a single Kulakan capability."""

    status: CapabilityStatus
    label: str
    detail: str
    is_optional: bool = False


class OCRCapabilityInfo(ModuleCapabilityItem):
    """Vision OCR runtime readiness without exposing provider URLs or keys."""

    ai_inference_enabled: bool
    provider: str
    provider_configured: bool
    live_field_dataset_verified: bool = False


class VoiceCapabilityInfo(ModuleCapabilityItem):
    """Optional Voice POS capability status with explicit regional-language honesty."""

    provider: str
    nlu_provider: str
    regional_languages_supported: list[str] = Field(default_factory=list)
    live_audio_verified: bool = False
    is_optional: bool = True


class WhatsAppCapabilityInfo(ModuleCapabilityItem):
    """Optional supplier WhatsApp delivery bot status."""

    mode: str
    demo_mode_enabled: bool
    cloud_api_configured: bool
    is_optional: bool = True


class QRISCapabilityInfo(ModuleCapabilityItem):
    """Optional Midtrans QRIS gateway & server-side webhook verification status."""

    provider: str
    server_webhook_verification_configured: bool
    verification_method: Literal["server_webhook_sha512"] = "server_webhook_sha512"
    is_optional: bool = True


class GoogleAuthCapabilityInfo(ModuleCapabilityItem):
    """Google OAuth readiness status."""

    configured: bool


class StorageCapabilityInfo(BaseModel):
    """Private object storage posture metadata."""

    provider: str
    private_access_enforced: bool = True


class SystemCapabilitiesResponse(BaseModel):
    """Honest, secret-free runtime posture summary aligned with Nota Pintar focus."""

    product_focus: Literal["nota_pintar"] = "nota_pintar"
    environment: str
    ocr: OCRCapabilityInfo
    voice_ai: VoiceCapabilityInfo
    whatsapp: WhatsAppCapabilityInfo
    qris_payment: QRISCapabilityInfo
    google_auth: GoogleAuthCapabilityInfo
    storage: StorageCapabilityInfo


def _build_ocr_capability(settings: Settings) -> OCRCapabilityInfo:
    provider = settings.ocr_provider
    if provider == "paddleocr_http":
        provider_configured = _is_usable_value(settings.ocr_api_base_url)
    elif provider in {"gemini_vision", "openai_vision"}:
        ocr_key = settings.ocr_api_key.get_secret_value() if settings.ocr_api_key else None
        provider_configured = _is_usable_value(ocr_key)
    elif provider == "tesseract":
        resolved = settings.ocr_tesseract_cmd or shutil.which("tesseract")
        provider_configured = bool(resolved)
    elif provider == "mock":
        provider_configured = not settings.is_production
    else:
        provider_configured = False

    if not settings.ai_inference_enabled:
        status: CapabilityStatus = "inactive"
        label = "Belum Aktif"
        detail = (
            "Mesin OCR otomatis sedang dinonaktifkan pada konfigurasi server. "
            "Unggah foto tetap tersedia, dan pencatatan manual ke inventori siap digunakan."
        )
    elif provider == "mock" and not settings.is_production:
        status = "simulated"
        label = "Simulasi"
        detail = "Mode simulasi OCR aktif untuk pengujian; bukan ekstraksi mesin OCR produksi."
    elif provider_configured:
        status = "live"
        label = "Berjalan"
        detail = (
            "Mesin OCR aktif; pemeriksaan dan koreksi oleh pemilik tetap wajib "
            "sebelum masuk ke inventori (dataset lapangan 30 nota belum tervalidasi)."
        )
    else:
        status = "not_configured"
        label = "Belum Dikonfigurasi"
        detail = (
            "Endpoint atau binary mesin OCR belum terkonfigurasi di server. "
            "Gunakan pencatatan manual di Inventori sementara waktu."
        )

    return OCRCapabilityInfo(
        status=status,
        label=label,
        detail=detail,
        is_optional=False,
        ai_inference_enabled=settings.ai_inference_enabled,
        provider=provider,
        provider_configured=provider_configured,
        live_field_dataset_verified=False,
    )


def _build_voice_capability(settings: Settings) -> VoiceCapabilityInfo:
    provider = settings.speech_provider
    speech_key = settings.speech_api_key.get_secret_value() if settings.speech_api_key else None
    speech_configured = _is_usable_value(settings.speech_api_base_url) and _is_usable_value(
        speech_key
    )

    if not settings.ai_inference_enabled:
        status: CapabilityStatus = "inactive"
        label = "Belum Aktif (Opsional)"
        detail = (
            "Kasir suara bersifat opsional dan saat ini dinonaktifkan pada server. "
            "Mendukung Bahasa Indonesia; bahasa daerah termasuk roadmap."
        )
    elif provider == "mock" and not settings.is_production:
        status = "simulated"
        label = "Simulasi (Opsional)"
        detail = (
            "Pengenalan suara berjalan dalam mode simulasi Bahasa Indonesia; "
            "pengujian 50 rekaman nyata dan bahasa daerah berada di roadmap."
        )
    elif speech_configured:
        status = "live"
        label = "Berjalan (Opsional)"
        detail = (
            "Layanan suara kasir aktif untuk Bahasa Indonesia dengan konfirmasi manual; "
            "bahasa daerah belum didukung."
        )
    else:
        status = "not_configured"
        label = "Belum Dikonfigurasi (Opsional)"
        detail = (
            "Konfigurasi API suara belum lengkap. Pilih produk dari katalog kasir secara manual."
        )

    return VoiceCapabilityInfo(
        status=status,
        label=label,
        detail=detail,
        is_optional=True,
        provider=provider,
        nlu_provider=settings.nlu_provider,
        regional_languages_supported=[],
        live_audio_verified=False,
    )


def _build_whatsapp_capability(settings: Settings) -> WhatsAppCapabilityInfo:
    cloud_configured = settings.is_whatsapp_cloud_configured
    if settings.whatsapp_mode == "production" and cloud_configured:
        status: CapabilityStatus = "live"
        label = "Cloud API Aktif (Opsional)"
        detail = (
            "Integrasi WhatsApp Cloud API aktif sebagai jalur opsional pemasok tetap; "
            "pencatatan utama tetap di kendali pemilik melalui Scan Nota."
        )
    elif settings.whatsapp_demo_mode_enabled or settings.whatsapp_mode == "demo":
        status = "simulated"
        label = "Mode Demo / Simulasi (Opsional)"
        detail = (
            "Chatbot WhatsApp pemasok berjalan pada Simulator Demo terisolasi dan bersifat "
            "opsional — bukan jalur pembelian utama."
        )
    else:
        status = "inactive"
        label = "Belum Aktif (Opsional)"
        detail = "Jalur WhatsApp pemasok tidak diaktifkan; gunakan antarmuka Web."

    return WhatsAppCapabilityInfo(
        status=status,
        label=label,
        detail=detail,
        is_optional=True,
        mode=settings.whatsapp_mode,
        demo_mode_enabled=settings.whatsapp_demo_mode_enabled,
        cloud_api_configured=cloud_configured,
    )


def _build_qris_capability(
    settings: Settings,
    *,
    db: Session | None = None,
    store_id: uuid.UUID | None = None,
) -> QRISCapabilityInfo:
    if db is not None and store_id is not None:
        enabled_cfg: StorePaymentConfig | None = None
        try:
            enabled_cfg = db.scalars(
                select(StorePaymentConfig).where(
                    StorePaymentConfig.store_id == store_id,
                    StorePaymentConfig.provider == "midtrans",
                    StorePaymentConfig.is_enabled.is_(True),
                    StorePaymentConfig.is_active_version.is_(True),
                    StorePaymentConfig.revoked_at.is_(None),
                )
            ).first()
        except SQLAlchemyError:
            enabled_cfg = None
        if enabled_cfg is not None:
            if enabled_cfg.verification_status == "verified":
                is_prod = enabled_cfg.environment == "production"
                return QRISCapabilityInfo(
                    status="live" if is_prod else "simulated",
                    label="Berjalan (Production)" if is_prod else "Mode Sandbox (Uji Coba)",
                    detail=(
                        "Akun Midtrans merchant toko ini aktif dengan verifikasi webhook SHA-512."
                        if is_prod
                        else "Slot Midtrans Sandbox toko ini aktif untuk uji coba QRIS Dinamis."
                    ),
                    is_optional=True,
                    provider="midtrans",
                    server_webhook_verification_configured=True,
                    verification_method="server_webhook_sha512",
                )
            return QRISCapabilityInfo(
                status="not_configured",
                label="Perlu Uji Koneksi",
                detail=(
                    "Kredensial Midtrans toko belum terverifikasi; "
                    "pembayaran tunai POS tetap aktif sepenuhnya."
                ),
                is_optional=True,
                provider="midtrans",
                server_webhook_verification_configured=False,
                verification_method="server_webhook_sha512",
            )

    webhook_ok = any(_is_usable_value(key) for key in settings.midtrans_signature_secret_keys)
    server_key_raw = (
        settings.midtrans_server_key.get_secret_value() if settings.midtrans_server_key else None
    )
    server_key_ok = _is_usable_value(server_key_raw)

    if settings.midtrans_provider == "mock" and not settings.is_production:
        status: CapabilityStatus = "simulated"
        label = "Simulasi (Opsional)"
        detail = (
            "Provider QRIS berjalan pada mode simulasi dev; status bayar resmi diverifikasi "
            "via webhook server SHA-512, bukan AI atau nominal dinamis."
        )
    elif server_key_ok and webhook_ok:
        status = "live"
        label = "Berjalan (Opsional)"
        detail = (
            "Gateway QRIS Midtrans terkonfigurasi dengan verifikasi notifikasi webhook server "
            "SHA-512 dan terpisah dari QR identitas pemasok maupun inti stok."
        )
    else:
        status = "not_configured"
        label = "Belum Dikonfigurasi (Opsional)"
        detail = (
            "Kredensial Midtrans QRIS atau kunci webhook SHA-512 belum dikonfigurasi; "
            "pembayaran tunai POS tetap dapat digunakan secara terpisah dari manajemen stok."
        )

    return QRISCapabilityInfo(
        status=status,
        label=label,
        detail=detail,
        is_optional=True,
        provider=settings.midtrans_provider,
        server_webhook_verification_configured=webhook_ok,
        verification_method="server_webhook_sha512",
    )


def _build_google_auth_capability(settings: Settings) -> GoogleAuthCapabilityInfo:
    configured = bool(settings.google_oauth_enabled and _is_usable_value(settings.google_client_id))
    if configured:
        return GoogleAuthCapabilityInfo(
            status="live",
            label="Berjalan",
            detail="Masuk dengan akun Google aktif sesuai otorisasi akun internal.",
            configured=True,
        )
    return GoogleAuthCapabilityInfo(
        status="not_configured",
        label="Belum Dikonfigurasi",
        detail="Client ID Google OAuth belum diatur di server; gunakan email dan kata sandi.",
        configured=False,
    )


@router.get(
    "/capabilities",
    response_model=SystemCapabilitiesResponse,
    summary="Read non-secret runtime capability & maturity posture",
)
def get_system_capabilities(
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> SystemCapabilitiesResponse:
    """Expose honest module readiness metadata without secrets or credential exposure."""
    return SystemCapabilitiesResponse(
        product_focus="nota_pintar",
        environment=settings.app_env,
        ocr=_build_ocr_capability(settings),
        voice_ai=_build_voice_capability(settings),
        whatsapp=_build_whatsapp_capability(settings),
        qris_payment=_build_qris_capability(settings, db=db, store_id=actor.store_id),
        google_auth=_build_google_auth_capability(settings),
        storage=StorageCapabilityInfo(
            provider=settings.storage_provider,
            private_access_enforced=True,
        ),
    )


class PrivacyDataCategory(BaseModel):
    category: str
    purpose: str
    retention_policy: str
    shared_externally: bool
    external_processor: str | None = None


class PrivacyDisclosureResponse(BaseModel):
    """Structured privacy & data protection disclosure aligned with UU PDP."""

    legal_framework: str
    controller_role: str
    tenant_isolation_guarantee: str
    payment_verification_policy: str
    whatsapp_policy_compliance: str
    data_categories: list[PrivacyDataCategory]
    data_subject_rights: list[str]
    security_controls: list[str]


@router.get(
    "/privacy-disclosure",
    response_model=PrivacyDisclosureResponse,
    summary="Read Kulakan data protection & privacy disclosure (UU PDP)",
)
def get_privacy_disclosure(
    settings: Settings = Depends(get_settings_dependency),
) -> PrivacyDisclosureResponse:
    """Public, secret-free data privacy, retention, and payment-separation disclosure."""
    return PrivacyDisclosureResponse(
        legal_framework="UU No. 27 Tahun 2022 tentang Pelindungan Data Pribadi (UU PDP Indonesia)",
        controller_role=(
            "Pemilik UMKM bertindak sebagai Pengendali Data operasional toko masing-masing; "
            "Kulakan bertindak sebagai Pemroses Data dengan isolasi ketat per store_id."
        ),
        tenant_isolation_guarantee=(
            "Setiap permintaan API yang terautentikasi memverifikasi store_id dari sesi/token "
            "backend (bukan hanya parameter frontend) serta dilengkapi kebijakan PostgreSQL RLS."
        ),
        payment_verification_policy=(
            "Status transaksi pembayaran QRIS (opsional) hanya dinyatakan lunas berdasarkan "
            "notifikasi webhook server-to-server penyedia pembayaran yang lolos verifikasi "
            "tanda tangan SHA-512 (Midtrans), bukan dari pembacaan gambar/AI atau nominal dinamis."
        ),
        whatsapp_policy_compliance=(
            "Kanal WhatsApp menggunakan Meta WhatsApp Cloud API resmi dengan verifikasi "
            "HMAC-SHA256 dan daftar perintah operasional spesifik (tanpa chatbot AI umum). "
            "Pesan WhatsApp tidak digunakan untuk melatih model AI eksternal."
        ),
        data_categories=[
            PrivacyDataCategory(
                category="Identitas Akun (Nama, Email, Peran, Google OIDC Subject)",
                purpose="Autentikasi, otorisasi RBAC, dan jejak audit operasional toko.",
                retention_policy="Selama akun aktif + log audit operasional sesuai kebijakan toko.",
                shared_externally=bool(settings.google_oauth_enabled),
                external_processor=(
                    "Google OAuth / OpenID Connect (scope minimal: openid, email, profile)"
                )
                if settings.google_oauth_enabled
                else None,
            ),
            PrivacyDataCategory(
                category="Foto Nota Pembelian & Hasil Ekstraksi OCR",
                purpose=(
                    "Transformasi nota belanja menjadi data pembelian, batch stok, "
                    "dan riwayat harga."
                ),
                retention_policy=(
                    "Disimpan di penyimpanan objek privat (private access); "
                    "retensi mengikuti kebijakan arsip toko."
                ),
                shared_externally=bool(settings.ai_inference_enabled),
                external_processor=f"OCR Engine ({settings.ocr_provider})"
                if settings.ai_inference_enabled
                else "Pemrosesan lokal / tidak mengirim ke pihak ketiga",
            ),
            PrivacyDataCategory(
                category="Data Inventaris, Batch FEFO, Resep, Konsumsi, Waste & Pengadaan",
                purpose=(
                    "Pengelolaan stok berbasis batch, urutan FEFO, stock opname, "
                    "dan perencanaan belanja."
                ),
                retention_policy=(
                    "Ledger pergerakan stok bersifat append-only untuk integritas audit."
                ),
                shared_externally=False,
                external_processor=None,
            ),
            PrivacyDataCategory(
                category="Nomor WhatsApp Terverifikasi (Opsional)",
                purpose=(
                    "Koneksi akun staf/pemilik untuk perintah operasional & "
                    "notifikasi stok/kedaluwarsa."
                ),
                retention_policy="Dapat diputus (unlink) kapan saja oleh pemilik/pengguna terkait.",
                shared_externally=(settings.whatsapp_mode == "production"),
                external_processor="Meta WhatsApp Cloud API (Official Graph API v21.0)"
                if settings.whatsapp_mode == "production"
                else "Mode simulator demo lokal (tidak mengirim ke Meta)",
            ),
            PrivacyDataCategory(
                category="Data Transaksi Pembayaran QRIS (Opsional)",
                purpose="Pencatatan pembayaran POS terpisah dari fitur inti manajemen stok.",
                retention_policy=(
                    "Riwayat webhook & status pembayaran disimpan append-only untuk rekonsiliasi."
                ),
                shared_externally=(settings.midtrans_provider == "midtrans"),
                external_processor="Midtrans Payment Gateway (server-to-server SHA-512 webhook)"
                if settings.midtrans_provider == "midtrans"
                else "Simulator sandbox lokal",
            ),
        ],
        data_subject_rights=[
            "Hak mengakses dan meninjau data pribadi & jejak audit akun sendiri.",
            "Hak memperbaiki ketidakakuratan data (termasuk koreksi Human-in-the-Loop hasil OCR).",
            "Hak mencabut persetujuan dan memutus tautan WhatsApp / sesi login aktif kapan saja.",
            "Hak membatasi akses pemasok hanya pada data produk & pengiriman konsinyasi miliknya.",
        ],
        security_controls=[
            "Password hashing PBKDF2/Argon2/bcrypt via backend (tidak pernah plain-text).",
            (
                "Sesi cookie HttpOnly + proteksi CSRF + header keamanan HTTP "
                "(nosniff, DENY, no-store)."
            ),
            "Verifikasi HMAC-SHA256 pada webhook Meta WhatsApp & SHA-512 pada webhook Midtrans.",
            "Append-only StockMovement, SaleConsumptionReversal, OCRFieldCorrection, dan AuditLog.",
        ],
    )
