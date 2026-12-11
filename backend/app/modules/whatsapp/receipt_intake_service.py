"""Phase 14 — WhatsApp Receipt Intake Channel (Official Meta Cloud API -> Existing OCRService).

Strict architectural & security guarantees:
- Reuses EXISTING OCRService.upload_document + OCRService.process_document (zero duplicate OCR).
- Validates verified UMKM owner/staff WhatsAppUserLink + Permission.OCR_PROCESS.
- Rejects unlinked numbers, supplier accounts, inactive users, and cross-tenant access.
- Idempotent by Meta `wamid` via `whatsapp_receipt_intakes.wamid` UNIQUE constraint.
- NEVER auto-approves receipts and NEVER writes stock/purchase directly from WhatsApp.
- Returns authenticated Web review link (`/ocr?document_id=<id>`) requiring normal login;
  NEVER issues public bearer-credential bypass URLs.
- Preserves received receipt on OCR failure or Meta reply API failure so the owner can
  always complete review via Web Kulakan fallback.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import httpx
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext
from app.core.security.permissions import Permission, UserRole, get_permissions_for_role
from app.db.models.user import User
from app.db.models.whatsapp_ops import WhatsAppReceiptIntake, WhatsAppUserLink
from app.integrations.object_storage import ObjectStorageProvider
from app.integrations.ocr_provider import OCRProvider
from app.modules.audit.service import AuditService
from app.modules.ocr.enums import OCRDocumentType
from app.modules.ocr.service import OCRService
from app.modules.suppliers.activation_service import normalize_whatsapp_e164
from app.modules.suppliers.exceptions import InvalidSupplierDataError
from app.modules.whatsapp.meta_client import (
    MetaInboundImageMessage,
    MetaInboundUnsupportedMedia,
    download_whatsapp_cloud_media,
)
from app.shared.exceptions.base import ForbiddenError

_SUPPORTED_IMAGE_MIMES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
_MIME_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
_ALLOWED_DELIVERY_STATUSES = {
    "not_sent",
    "queued",
    "sent",
    "delivered",
    "read",
    "failed",
    "simulated",
}


class WhatsAppReceiptIntakeItemResponse(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID | None
    user_link_id: uuid.UUID | None
    wamid: str
    sender_phone_e164: str
    channel_mode: str
    media_id: str | None
    media_mime_type: str | None
    ocr_document_id: uuid.UUID | None
    intake_status: str
    error_code: str | None
    error_message: str | None
    review_path: str | None
    review_url: str | None
    reply_wamid: str | None
    reply_delivery_status: str
    created_at: datetime


class WhatsAppReceiptIntakeListResponse(BaseModel):
    items: list[WhatsAppReceiptIntakeItemResponse]
    total: int


class WhatsAppReceiptDemoResponse(BaseModel):
    intake: WhatsAppReceiptIntakeItemResponse
    reply_text: str
    requires_web_login_to_review: bool = True
    auto_approved: bool = False


class WhatsAppReceiptIntakeService:
    """Routes verified UMKM owner/staff WhatsApp receipt photos into Kulakan Nota Pintar."""

    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        storage_provider: ObjectStorageProvider | None = None,
        ocr_provider: OCRProvider | None = None,
        http_get: Callable[[str, dict[str, str], float], httpx.Response] | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._storage_provider = storage_provider
        self._ocr_provider = ocr_provider
        self._http_get = http_get
        self._audit = AuditService(session)

    def _build_review_path(self, document_id: uuid.UUID) -> str:
        return f"/ocr?document_id={document_id}"

    def _build_review_url(self, review_path: str | None) -> str | None:
        if not review_path:
            return None
        return f"{self._settings.app_base_url.rstrip('/')}{review_path}"

    def _build_web_ocr_fallback_url(self) -> str:
        return f"{self._settings.app_base_url.rstrip('/')}/ocr"

    def _serialize(self, row: WhatsAppReceiptIntake) -> WhatsAppReceiptIntakeItemResponse:
        return WhatsAppReceiptIntakeItemResponse(
            id=row.id,
            store_id=row.store_id,
            user_link_id=row.user_link_id,
            wamid=row.wamid,
            sender_phone_e164=row.sender_phone_e164,
            channel_mode=row.channel_mode,
            media_id=row.media_id,
            media_mime_type=row.media_mime_type,
            ocr_document_id=row.ocr_document_id,
            intake_status=row.intake_status,
            error_code=row.error_code,
            error_message=row.error_message,
            review_path=row.review_path,
            review_url=self._build_review_url(row.review_path),
            reply_wamid=row.reply_wamid,
            reply_delivery_status=row.reply_delivery_status,
            created_at=row.created_at,
        )

    def _resolve_verified_umkm_actor(
        self,
        sender_e164: str,
    ) -> tuple[AuthContext | None, WhatsAppUserLink | None, str | None]:
        """Resolve a verified UMKM owner/staff actor from WhatsAppUserLink (rejects suppliers)."""
        link = self._session.scalars(
            select(WhatsAppUserLink).where(
                WhatsAppUserLink.phone_e164 == sender_e164,
                WhatsAppUserLink.status == "verified",
            )
        ).first()
        if link is None:
            return (
                None,
                None,
                "Nomor WhatsApp belum tertaut dan terverifikasi pada akun UMKM Kulakan.",
            )

        user = self._session.get(User, link.user_id)
        if user is None or not user.is_active or user.account_status != "active":
            return None, link, "Akun pengguna Kulakan tidak aktif."
        if user.store_id is None or user.store_id != link.store_id:
            return None, link, "Akses ditolak: relasi toko pengguna tidak sesuai."

        try:
            role_enum = UserRole(user.role)
        except ValueError:
            return None, link, "Peran akun tidak valid."
        if role_enum == UserRole.SUPPLIER:
            return (
                None,
                link,
                "Kanal foto nota WhatsApp hanya untuk pemilik/staf UMKM, bukan akun pemasok.",
            )

        perms = get_permissions_for_role(role_enum)
        if Permission.OCR_PROCESS not in perms:
            return (
                None,
                link,
                "Akun Anda tidak memiliki izin memproses nota belanja (OCR_PROCESS).",
            )

        actor = AuthContext(
            user_id=user.id,
            session_id=uuid.uuid4(),
            email=user.email,
            full_name=user.full_name,
            role=role_enum,
            store_id=user.store_id,
            is_active=True,
            permissions=perms,
            supplier_id=None,
        )
        return actor, link, None

    def handle_inbound_meta_image(
        self,
        image_msg: MetaInboundImageMessage,
    ) -> tuple[str, str, WhatsAppReceiptIntake]:
        """Process one inbound Meta Cloud API receipt photo idempotently."""
        existing = self._session.scalars(
            select(WhatsAppReceiptIntake).where(
                WhatsAppReceiptIntake.wamid == image_msg.provider_message_id
            )
        ).first()
        if existing is not None:
            review_url = self._build_review_url(existing.review_path)
            dup_reply = (
                f"Foto nota ini sudah pernah diterima sebelumnya. "
                f"Tinjau di Web Kulakan (perlu login): {review_url}"
                if review_url
                else "Pesan foto nota ini sudah pernah diproses sebelumnya."
            )
            return "duplicate", dup_reply, existing

        try:
            sender_e164 = (
                normalize_whatsapp_e164(image_msg.sender_raw) or image_msg.sender_raw.strip()
            )
        except InvalidSupplierDataError:
            sender_e164 = image_msg.sender_raw.strip()[:32] or "unknown"

        actor, link, deny_reason = self._resolve_verified_umkm_actor(sender_e164)
        if actor is None:
            row = WhatsAppReceiptIntake(
                store_id=link.store_id if link else None,
                user_link_id=link.id if link else None,
                wamid=image_msg.provider_message_id,
                sender_phone_e164=sender_e164,
                channel_mode="production",
                media_id=image_msg.media_id,
                media_mime_type=image_msg.mime_type,
                media_sha256=image_msg.sha256,
                caption=image_msg.caption,
                intake_status="validation_failed",
                reply_delivery_status="not_sent",
                error_code="UNVERIFIED_OR_FORBIDDEN_SENDER",
                error_message=deny_reason,
            )
            self._session.add(row)
            self._session.flush()
            return (
                "unverified",
                (
                    f"Maaf, foto nota tidak dapat diproses. {deny_reason} "
                    f"Silakan tautkan nomor WhatsApp Anda di Pengaturan Web Kulakan: "
                    f"{self._build_web_ocr_fallback_url()}"
                ),
                row,
            )

        if image_msg.mime_type and image_msg.mime_type.lower() not in _SUPPORTED_IMAGE_MIMES:
            row = WhatsAppReceiptIntake(
                store_id=actor.store_id,
                user_link_id=link.id if link else None,
                wamid=image_msg.provider_message_id,
                sender_phone_e164=sender_e164,
                channel_mode="production",
                media_id=image_msg.media_id,
                media_mime_type=image_msg.mime_type,
                caption=image_msg.caption,
                intake_status="validation_failed",
                reply_delivery_status="not_sent",
                error_code="UNSUPPORTED_MIME",
                error_message=f"Format berkas '{image_msg.mime_type}' tidak didukung.",
            )
            self._session.add(row)
            self._session.flush()
            return (
                "validation_failed",
                (
                    f"Format berkas '{image_msg.mime_type}' tidak didukung untuk Nota Pintar. "
                    "Kirim foto nota JPG, PNG, atau WebP, atau unggah lewat Web Kulakan."
                ),
                row,
            )

        # Official 2-step Meta Graph API media download
        file_bytes, detected_mime, dl_status = download_whatsapp_cloud_media(
            self._settings,
            media_id=image_msg.media_id,
            http_get=self._http_get,
        )
        effective_mime = (detected_mime or image_msg.mime_type or "image/jpeg").lower()
        if file_bytes is None:
            row = WhatsAppReceiptIntake(
                store_id=actor.store_id,
                user_link_id=link.id if link else None,
                wamid=image_msg.provider_message_id,
                sender_phone_e164=sender_e164,
                channel_mode="production",
                media_id=image_msg.media_id,
                media_mime_type=effective_mime,
                caption=image_msg.caption,
                intake_status="media_failed",
                reply_delivery_status="not_sent",
                error_code="MEDIA_DOWNLOAD_FAILED",
                error_message=dl_status,
            )
            self._session.add(row)
            self._session.flush()
            return (
                "media_failed",
                (
                    "Foto nota gagal diunduh dari server WhatsApp. "
                    "Silakan kirim ulang foto yang lebih jelas atau unggah di Web Kulakan: "
                    f"{self._build_web_ocr_fallback_url()}"
                ),
                row,
            )

        if effective_mime not in _SUPPORTED_IMAGE_MIMES:
            row = WhatsAppReceiptIntake(
                store_id=actor.store_id,
                user_link_id=link.id if link else None,
                wamid=image_msg.provider_message_id,
                sender_phone_e164=sender_e164,
                channel_mode="production",
                media_id=image_msg.media_id,
                media_mime_type=effective_mime,
                caption=image_msg.caption,
                intake_status="validation_failed",
                reply_delivery_status="not_sent",
                error_code="UNSUPPORTED_MIME",
                error_message=f"MIME terdeteksi '{effective_mime}' tidak didukung.",
            )
            self._session.add(row)
            self._session.flush()
            return (
                "validation_failed",
                "Berkas yang dikirim bukan gambar nota (JPG/PNG/WebP). Silakan kirim foto nota.",
                row,
            )

        ext = _MIME_TO_EXT.get(effective_mime, ".jpg")
        return self._ingest_receipt_bytes_into_ocr(
            actor=actor,
            user_link_id=link.id if link else None,
            channel_mode="production",
            wamid=image_msg.provider_message_id,
            sender_e164=sender_e164,
            media_id=image_msg.media_id,
            media_sha256=image_msg.sha256,
            file_bytes=file_bytes,
            mime_type=effective_mime,
            filename=f"wa_receipt_{image_msg.media_id[:16]}{ext}",
            caption=image_msg.caption,
        )

    def handle_unsupported_media(
        self,
        media_msg: MetaInboundUnsupportedMedia,
    ) -> tuple[str, str, WhatsAppReceiptIntake]:
        """Politely reject non-image files (PDF/video/audio/sticker) without crashing."""
        existing = self._session.scalars(
            select(WhatsAppReceiptIntake).where(
                WhatsAppReceiptIntake.wamid == media_msg.provider_message_id
            )
        ).first()
        if existing is not None:
            return "duplicate", "Pesan media ini sudah pernah diproses sebelumnya.", existing

        try:
            sender_e164 = (
                normalize_whatsapp_e164(media_msg.sender_raw) or media_msg.sender_raw.strip()
            )
        except InvalidSupplierDataError:
            sender_e164 = media_msg.sender_raw.strip()[:32] or "unknown"

        actor, link, _ = self._resolve_verified_umkm_actor(sender_e164)
        row = WhatsAppReceiptIntake(
            store_id=actor.store_id if actor else (link.store_id if link else None),
            user_link_id=link.id if link else None,
            wamid=media_msg.provider_message_id,
            sender_phone_e164=sender_e164,
            channel_mode="production",
            media_mime_type=media_msg.mime_type or media_msg.message_type,
            intake_status="validation_failed",
            reply_delivery_status="not_sent",
            error_code="UNSUPPORTED_MEDIA_TYPE",
            error_message=f"Tipe pesan '{media_msg.message_type}' tidak didukung untuk foto nota.",
        )
        self._session.add(row)
        self._session.flush()
        return (
            "validation_failed",
            (
                f"Berkas bertipe '{media_msg.message_type}' tidak dapat diproses "
                "sebagai Nota Pintar. Mohon kirimkan FOTO nota (JPG/PNG/WebP), "
                "atau unggah manual melalui Web Kulakan: "
                f"{self._build_web_ocr_fallback_url()}"
            ),
            row,
        )

    def _ingest_receipt_bytes_into_ocr(
        self,
        *,
        actor: AuthContext,
        user_link_id: uuid.UUID | None,
        channel_mode: str,
        wamid: str,
        sender_e164: str,
        media_id: str | None,
        media_sha256: str | None,
        file_bytes: bytes,
        mime_type: str,
        filename: str,
        caption: str | None = None,
    ) -> tuple[str, str, WhatsAppReceiptIntake]:
        """Delegate validated receipt bytes into EXISTING OCRService (never duplicates OCR)."""
        ocr_service = OCRService(
            self._session,
            settings=self._settings,
            storage_provider=self._storage_provider,
            ocr_provider=self._ocr_provider,
        )
        notes = f"Diterima melalui WhatsApp ({sender_e164})" + (
            f" — Catatan: {caption[:200]}" if caption else ""
        )
        try:
            uploaded_doc = ocr_service.upload_document(
                actor,
                file_bytes=file_bytes,
                filename=filename,
                declared_mime_type=mime_type,
                document_type=OCRDocumentType.PURCHASE_RECEIPT,
                notes=notes[:500],
                idempotency_key=f"wa_receipt:{wamid}",
                store_id=actor.store_id,
            )
        except Exception as exc:
            row = WhatsAppReceiptIntake(
                store_id=actor.store_id,
                user_link_id=user_link_id,
                wamid=wamid,
                sender_phone_e164=sender_e164,
                channel_mode=channel_mode,
                media_id=media_id,
                media_mime_type=mime_type,
                media_sha256=media_sha256,
                caption=caption,
                intake_status="validation_failed",
                reply_delivery_status="not_sent",
                error_code="OCR_UPLOAD_REJECTED",
                error_message=str(exc)[:500],
            )
            self._session.add(row)
            self._session.flush()
            return (
                "validation_failed",
                (
                    f"Foto nota tidak dapat diterima: {exc}. "
                    f"Silakan unggah foto nota yang valid di Web Kulakan: "
                    f"{self._build_web_ocr_fallback_url()}"
                ),
                row,
            )

        review_path = self._build_review_path(uploaded_doc.id)
        review_url = self._build_review_url(review_path) or self._build_web_ocr_fallback_url()
        try:
            structured = ocr_service.process_document(actor, uploaded_doc.id)
            item_count = len([i for i in structured.line_items if not i.is_deleted_by_user])
            sup_name = structured.effective_supplier_name or "Belum terbaca"
            val_status = (
                structured.deterministic_validation.overall_status.value
                if structured.deterministic_validation
                else "needs_review"
            )
            row = WhatsAppReceiptIntake(
                store_id=actor.store_id,
                user_link_id=user_link_id,
                ocr_document_id=uploaded_doc.id,
                wamid=wamid,
                sender_phone_e164=sender_e164,
                channel_mode=channel_mode,
                media_id=media_id,
                media_mime_type=mime_type,
                media_sha256=media_sha256,
                caption=caption,
                intake_status="ocr_ready_for_review",
                review_path=review_path,
                reply_delivery_status="queued",
            )
            self._session.add(row)
            self._session.flush()
            self._audit.record_event(
                store_id=actor.store_id,
                actor_id=actor.user_id,
                action="whatsapp.receipt_intake_received",
                entity_type="ocr_document",
                entity_id=uploaded_doc.id,
                metadata={
                    "wamid": wamid,
                    "intake_status": "ocr_ready_for_review",
                    "item_count": item_count,
                    "validation_status": val_status,
                },
            )
            reply_text = (
                f"Foto nota berhasil diterima & dibaca oleh Nota Pintar Kulakan.\n"
                f"• Pemasok: {sup_name}\n"
                f"• Jumlah baris terbaca: {item_count}\n"
                f"• Status pemeriksaan: {val_status}\n\n"
                f"Stok BELUM berubah sebelum Anda memeriksa & menyetujui nota ini.\n"
                f"Tinjau di Web Kulakan (wajib login): {review_url}"
            )
            return "ocr_ready_for_review", reply_text, row
        except Exception as exc:
            # Receipt file is PRESERVED so owner can complete manual review on Web!
            row = WhatsAppReceiptIntake(
                store_id=actor.store_id,
                user_link_id=user_link_id,
                ocr_document_id=uploaded_doc.id,
                wamid=wamid,
                sender_phone_e164=sender_e164,
                channel_mode=channel_mode,
                media_id=media_id,
                media_mime_type=mime_type,
                media_sha256=media_sha256,
                caption=caption,
                intake_status="ocr_failed",
                review_path=review_path,
                reply_delivery_status="queued",
                error_code="OCR_PROCESSING_FAILED",
                error_message=str(exc)[:500],
            )
            self._session.add(row)
            self._session.flush()
            self._audit.record_event(
                store_id=actor.store_id,
                actor_id=actor.user_id,
                action="whatsapp.receipt_intake_received",
                entity_type="ocr_document",
                entity_id=uploaded_doc.id,
                metadata={
                    "wamid": wamid,
                    "intake_status": "ocr_failed",
                    "failure_reason": str(exc)[:300],
                },
            )
            reply_text = (
                "Foto nota berhasil disimpan di Kulakan, tetapi pembacaan OCR otomatis gagal.\n"
                "Anda dapat langsung melengkapi data secara manual berdampingan foto asli "
                f"di Web Kulakan (wajib login): {review_url}"
            )
            return "ocr_failed", reply_text, row

    def record_reply_delivery_result(
        self,
        intake_id: uuid.UUID,
        *,
        sent_ok: bool,
        delivery_reason: str,
        reply_wamid: str | None,
    ) -> None:
        """Persist outbound reply delivery status without losing the already-saved receipt."""
        row = self._session.get(WhatsAppReceiptIntake, intake_id)
        if row is None:
            return
        row.reply_wamid = reply_wamid
        if sent_ok:
            row.reply_delivery_status = "sent"
        else:
            row.reply_delivery_status = "failed"
            row.error_code = row.error_code or "META_REPLY_FAILED"
            row.error_message = (row.error_message or delivery_reason)[:500]
        self._session.commit()

    def apply_reply_delivery_status(
        self,
        *,
        wamid: str,
        status: str,
        failure_reason: str | None = None,
    ) -> bool:
        row = self._session.scalars(
            select(WhatsAppReceiptIntake).where(WhatsAppReceiptIntake.reply_wamid == wamid)
        ).first()
        if row is None:
            return False
        norm_status = status.strip().lower()
        if norm_status in _ALLOWED_DELIVERY_STATUSES:
            row.reply_delivery_status = norm_status
        if failure_reason:
            row.error_message = failure_reason[:500]
        return True

    def intake_receipt_demo(
        self,
        actor: AuthContext,
        *,
        file_bytes: bytes,
        filename: str,
        mime_type: str,
        caption: str | None = None,
    ) -> WhatsAppReceiptDemoResponse:
        """Authenticated sandbox/demo receipt intake exercising the exact Nota Pintar OCR path."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to submit receipt intake.")
        wamid = f"demo-wa-receipt-{uuid.uuid4().hex}"
        _tag, reply_text, row = self._ingest_receipt_bytes_into_ocr(
            actor=actor,
            user_link_id=None,
            channel_mode="demo",
            wamid=wamid,
            sender_e164="+620000000000",
            media_id=f"demo-media-{uuid.uuid4().hex[:12]}",
            media_sha256=None,
            file_bytes=file_bytes,
            mime_type=mime_type,
            filename=filename,
            caption=caption,
        )
        row.reply_delivery_status = "simulated"
        self._session.commit()
        self._audit.emit_committed_events()
        return WhatsAppReceiptDemoResponse(
            intake=self._serialize(row),
            reply_text=reply_text,
            requires_web_login_to_review=True,
            auto_approved=False,
        )

    def list_intakes(
        self,
        store_id: uuid.UUID,
        *,
        limit: int = 50,
    ) -> WhatsAppReceiptIntakeListResponse:
        rows = list(
            self._session.scalars(
                select(WhatsAppReceiptIntake)
                .where(WhatsAppReceiptIntake.store_id == store_id)
                .order_by(WhatsAppReceiptIntake.created_at.desc())
                .limit(limit)
            ).all()
        )
        return WhatsAppReceiptIntakeListResponse(
            items=[self._serialize(r) for r in rows],
            total=len(rows),
        )
