"""Phase 8 Compliant WhatsApp Operational Channel Service (Account Linking, Policy & Commands)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.tokens import ensure_utc
from app.db.models.store import Store
from app.db.models.user import User
from app.db.models.whatsapp_ops import WhatsAppUserLink
from app.modules.suppliers.activation_service import normalize_whatsapp_e164
from app.modules.whatsapp.command_router import (
    ALLOWED_OPERATIONAL_COMMANDS,
    WhatsAppOperationalCommandRouter,
)
from app.modules.whatsapp.ops_schemas import (
    InitiateWhatsAppLinkRequest,
    InitiateWhatsAppLinkResponse,
    OperationalCommandResponse,
    SimulateOperationalCommandRequest,
    VerifyWhatsAppLinkRequest,
    WhatsAppCompliancePolicyResponse,
    WhatsAppLinkStatus,
    WhatsAppUserLinkListResponse,
    WhatsAppUserLinkResponse,
)
from app.modules.whatsapp.usage_service import WhatsAppUsageAndTemplateService
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)

_LINK_CODE_TTL_MINUTES = 15
_LINK_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode("utf-8")).hexdigest()


def _generate_link_code() -> str:
    return "".join(secrets.choice(_LINK_CODE_ALPHABET) for _ in range(6))


class WhatsAppOperationalService:
    """Manages verified UMKM WhatsApp account links, operational commands & policy compliance."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._usage = WhatsAppUsageAndTemplateService(session)
        self._router = WhatsAppOperationalCommandRouter(
            session,
            web_base_url=settings.app_base_url,
        )

    def get_compliance_policy(self) -> WhatsAppCompliancePolicyResponse:
        return WhatsAppCompliancePolicyResponse(
            channel_role=(
                "Kanal tambahan berbasis perintah operasional untuk pemilik/staf UMKM. "
                "Aplikasi web Kulakan tetap menjadi sumber utama operasional (OCR nota, "
                "resep, opname, persetujuan pembelian, dan laporan keuangan)."
            ),
            allowed_commands=list(ALLOWED_OPERATIONAL_COMMANDS),
            meta_policy_note=(
                "Sesuai Meta WhatsApp Business Solution Terms (Section 4.7 AI Providers, efektif "
                "15 Jan 2026): Kulakan TIDAK menyediakan chatbot AI umum/open-domain di WhatsApp. "
                "Hanya perintah operasional spesifik Kulakan yang diproses; notifikasi proaktif "
                "di luar jendela layanan 24 jam wajib memakai template Utility yang disetujui Meta."
            ),
            qr_separation_note=(
                "Terpisah tegas dari Supplier Identity QR, Supplier Activation QR, Batch QR, "
                "dan QRIS pembayaran pelanggan. Nomor WhatsApp tidak pernah menjadi satu-satunya "
                "dasar otorisasi tanpa verifikasi akun & RBAC backend."
            ),
        )

    def initiate_link(
        self,
        actor: AuthContext,
        store_id: uuid.UUID,
        payload: InitiateWhatsAppLinkRequest,
    ) -> InitiateWhatsAppLinkResponse:
        target_user_id = payload.user_id or actor.user_id
        if target_user_id != actor.user_id and actor.role not in (
            "store_owner",
            "store_admin",
            "system_admin",
        ):
            raise ForbiddenError(
                "Hanya pemilik/admin toko yang dapat menautkan akun pengguna lain."
            )

        target_user = self._session.scalar(
            select(User).where(
                User.id == target_user_id,
                User.store_id == store_id,
                User.is_active.is_(True),
                User.account_status == "active",
            )
        )
        if target_user is None:
            raise NotFoundError("Pengguna aktif pada toko ini tidak ditemukan.")
        if target_user.role == "supplier":
            raise ForbiddenError(
                "Akun supplier menggunakan alur kemitraan & aktivasi QR terpisah, "
                "bukan tautan staf UMKM."
            )

        phone_e164 = normalize_whatsapp_e164(payload.phone_number)
        if not phone_e164:
            raise ValidationAppError(
                "Nomor WhatsApp tidak valid (gunakan format +628... atau 08...)."
            )

        # Check if phone is already verified by another active link in this store
        conflict_phone = self._session.scalar(
            select(WhatsAppUserLink).where(
                WhatsAppUserLink.store_id == store_id,
                WhatsAppUserLink.phone_e164 == phone_e164,
                WhatsAppUserLink.status == "verified",
                WhatsAppUserLink.user_id != target_user_id,
            )
        )
        if conflict_phone is not None:
            raise ConflictError("Nomor WhatsApp ini sudah terverifikasi pada akun pengguna lain.")

        # Supersede any previous active/pending link for this user
        prev_links = list(
            self._session.scalars(
                select(WhatsAppUserLink).where(
                    WhatsAppUserLink.store_id == store_id,
                    WhatsAppUserLink.user_id == target_user_id,
                    WhatsAppUserLink.status.in_(("pending_verification", "verified")),
                )
            ).all()
        )
        now = datetime.now(UTC)
        for prev in prev_links:
            prev.status = "unlinked"
            prev.unlinked_at = now
            prev.verification_code_hash = None
        self._session.flush()

        code = _generate_link_code()
        expires_at = now + timedelta(minutes=_LINK_CODE_TTL_MINUTES)
        link = WhatsAppUserLink(
            store_id=store_id,
            user_id=target_user_id,
            phone_e164=phone_e164,
            verification_code_hash=_hash_code(code),
            verification_code_expires_at=expires_at,
            status=WhatsAppLinkStatus.PENDING_VERIFICATION.value,
            opt_in_notifications=payload.opt_in_notifications,
            created_by=actor.user_id,
        )
        self._session.add(link)
        self._session.commit()
        self._session.expire_all()

        refreshed = self._load_link(store_id, link.id)
        return InitiateWhatsAppLinkResponse(
            link=self._serialize_link(refreshed),
            verification_code=code,
            expires_in_minutes=_LINK_CODE_TTL_MINUTES,
            instructions=(
                f"Masukkan kode verifikasi satu kali '{code}' sebelum "
                f"{_LINK_CODE_TTL_MINUTES} menit untuk mengaktifkan kanal WhatsApp operasional."
            ),
        )

    def verify_link(
        self,
        actor: AuthContext,
        store_id: uuid.UUID,
        payload: VerifyWhatsAppLinkRequest,
    ) -> WhatsAppUserLinkResponse:
        link = self._load_link(store_id, payload.link_id)
        if link.user_id != actor.user_id and actor.role not in (
            "store_owner",
            "store_admin",
            "system_admin",
        ):
            raise ForbiddenError(
                "Anda tidak berwenang memverifikasi tautan WhatsApp pengguna lain."
            )
        if link.status != WhatsAppLinkStatus.PENDING_VERIFICATION.value:
            raise ConflictError("Tautan WhatsApp ini tidak dalam status menunggu verifikasi.")

        now = datetime.now(UTC)
        if (
            link.verification_code_expires_at is None
            or ensure_utc(link.verification_code_expires_at) < now
        ):
            link.status = WhatsAppLinkStatus.REVOKED.value
            link.verification_code_hash = None
            self._session.commit()
            raise ConflictError("Kode verifikasi telah kedaluwarsa. Buat permintaan tautan baru.")

        if not link.verification_code_hash:
            raise ConflictError("Kode verifikasi tidak tersedia.")

        candidate_hash = _hash_code(payload.verification_code)
        if not hmac.compare_digest(link.verification_code_hash, candidate_hash):
            raise ValidationAppError("Kode verifikasi WhatsApp tidak cocok.")

        link.status = WhatsAppLinkStatus.VERIFIED.value
        link.verified_at = now
        link.verification_code_hash = None
        link.verification_code_expires_at = None
        self._session.commit()
        self._session.expire_all()
        return self._serialize_link(self._load_link(store_id, link.id))

    def unlink(
        self,
        actor: AuthContext,
        store_id: uuid.UUID,
        link_id: uuid.UUID,
    ) -> WhatsAppUserLinkResponse:
        link = self._load_link(store_id, link_id)
        if link.user_id != actor.user_id and actor.role not in (
            "store_owner",
            "store_admin",
            "system_admin",
        ):
            raise ForbiddenError("Anda tidak berwenang memutus tautan WhatsApp pengguna lain.")

        link.status = WhatsAppLinkStatus.UNLINKED.value
        link.unlinked_at = datetime.now(UTC)
        link.verification_code_hash = None
        link.verification_code_expires_at = None
        self._session.commit()
        self._session.expire_all()
        return self._serialize_link(self._load_link(store_id, link.id))

    def list_links(self, store_id: uuid.UUID) -> WhatsAppUserLinkListResponse:
        rows = list(
            self._session.scalars(
                select(WhatsAppUserLink)
                .options(selectinload(WhatsAppUserLink.user))
                .where(WhatsAppUserLink.store_id == store_id)
                .order_by(WhatsAppUserLink.created_at.desc())
            ).all()
        )
        return WhatsAppUserLinkListResponse(
            items=[self._serialize_link(r) for r in rows],
            total=len(rows),
        )

    def simulate_operational_command(
        self,
        actor: AuthContext,
        store_id: uuid.UUID,
        payload: SimulateOperationalCommandRequest,
    ) -> OperationalCommandResponse:
        """Execute an operational WhatsApp command in isolated Web Demo mode (shared router)."""
        assert_same_store(actor, store_id)
        user = self._session.get(User, actor.user_id)
        if user is None or not user.is_active or user.account_status != "active":
            raise ForbiddenError("Akun pengguna tidak aktif.")

        res = self._router.execute_for_user(
            store_id=store_id,
            user=user,
            raw_message=payload.message_text,
        )
        self._usage.record_usage(
            store_id=store_id,
            user_link_id=None,
            direction="inbound",
            channel_mode="demo",
            message_category="inbound_free",
            delivery_status="received",
            estimated_cost_idr=Decimal("0.00"),
            within_free_tier=True,
            command_name=res.matched_command,
        )
        self._usage.record_usage(
            store_id=store_id,
            user_link_id=None,
            direction="outbound",
            channel_mode="demo",
            message_category="service",
            delivery_status="simulated",
            estimated_cost_idr=Decimal("0.00"),
            within_free_tier=True,
            command_name=res.matched_command,
        )
        self._session.commit()
        return OperationalCommandResponse(
            matched_command=res.matched_command,
            allowed=res.allowed,
            is_demo=True,
            reply_text=res.reply_text,
            web_fallback_path=res.web_fallback_path,
            rate_category="service",
            estimated_cost_idr=Decimal("0.00"),
            within_free_tier=True,
        )

    def handle_verified_production_command(
        self,
        *,
        sender_e164: str,
        provider_message_id: str,
        message_text: str,
    ) -> tuple[bool, str | None, uuid.UUID | None]:
        """Try to route a verified Meta webhook message to a verified UMKM user link.

        Returns `(handled, reply_text, store_id)`. Returns `(False, None, None)` if the sender
        is not a verified UMKM operational user (allowing supplier delivery routing fallback).
        """
        link = self._session.scalar(
            select(WhatsAppUserLink)
            .options(selectinload(WhatsAppUserLink.user))
            .join(Store, Store.id == WhatsAppUserLink.store_id)
            .where(
                WhatsAppUserLink.phone_e164 == sender_e164,
                WhatsAppUserLink.status == WhatsAppLinkStatus.VERIFIED.value,
                Store.status == "active",
            )
            .order_by(WhatsAppUserLink.verified_at.desc())
        )
        if (
            link is None
            or link.user is None
            or not link.user.is_active
            or link.user.account_status != "active"
        ):
            return False, None, None

        # Record inbound free message
        self._usage.record_usage(
            store_id=link.store_id,
            user_link_id=link.id,
            wamid=provider_message_id,
            direction="inbound",
            channel_mode="production",
            message_category="inbound_free",
            delivery_status="received",
            estimated_cost_idr=Decimal("0.00"),
            within_free_tier=True,
        )

        # Enforce monthly quota & budget cap
        est_cost, within_free = self._usage.check_outbound_quota(
            link.store_id,
            category="service",
            channel_mode="production",
        )
        res = self._router.execute_for_user(
            store_id=link.store_id,
            user=link.user,
            raw_message=message_text,
        )
        link.last_interaction_at = datetime.now(UTC)
        self._usage.record_usage(
            store_id=link.store_id,
            user_link_id=link.id,
            direction="outbound",
            channel_mode="production",
            message_category="service",
            delivery_status="sent",
            estimated_cost_idr=est_cost,
            within_free_tier=within_free,
            command_name=res.matched_command,
        )
        self._session.commit()
        return True, res.reply_text, link.store_id

    def _load_link(self, store_id: uuid.UUID, link_id: uuid.UUID) -> WhatsAppUserLink:
        link = self._session.scalar(
            select(WhatsAppUserLink)
            .options(selectinload(WhatsAppUserLink.user))
            .where(
                WhatsAppUserLink.store_id == store_id,
                WhatsAppUserLink.id == link_id,
            )
        )
        if link is None:
            raise NotFoundError("Tautan akun WhatsApp tidak ditemukan.")
        return link

    @staticmethod
    def _serialize_link(link: WhatsAppUserLink) -> WhatsAppUserLinkResponse:
        return WhatsAppUserLinkResponse(
            id=link.id,
            store_id=link.store_id,
            user_id=link.user_id,
            user_name=link.user.full_name if link.user else "-",
            user_role=link.user.role if link.user else "-",
            phone_e164=link.phone_e164,
            status=WhatsAppLinkStatus(link.status),
            opt_in_notifications=link.opt_in_notifications,
            verified_at=link.verified_at,
            unlinked_at=link.unlinked_at,
            last_interaction_at=link.last_interaction_at,
            verification_code_expires_at=link.verification_code_expires_at,
            created_at=link.created_at,
        )
