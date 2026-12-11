"""Shared Dual-Mode WhatsApp Delivery Chatbot service (Meta Webhook + Demo Simulator)."""

from __future__ import annotations

import hmac
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc
from app.db.models.consignment_shipment import ConsignmentShipment
from app.db.models.product import Product
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.supplier_product import SupplierProduct
from app.db.models.whatsapp import WhatsAppConversationSession, WhatsAppInboundMessage
from app.integrations.object_storage import ObjectStorageProvider
from app.integrations.ocr_provider import OCRProvider
from app.integrations.qr.codes import build_batch_delivery_qr_payload
from app.modules.audit.service import AuditService
from app.modules.shipments.schemas import ShipmentItemInput, ShipmentResponse
from app.modules.shipments.service import ShipmentService
from app.modules.suppliers.activation_service import normalize_whatsapp_e164
from app.modules.suppliers.exceptions import InvalidSupplierDataError, SupplierNotFoundError
from app.modules.whatsapp.meta_client import (
    extract_inbound_meta_images,
    extract_inbound_meta_messages,
    extract_inbound_meta_unsupported_media,
    extract_meta_status_updates,
    send_whatsapp_cloud_text,
    send_whatsapp_cloud_text_with_id,
    verify_meta_webhook_signature,
)
from app.modules.whatsapp.ops_service import WhatsAppOperationalService
from app.modules.whatsapp.parser import parse_whatsapp_message
from app.modules.whatsapp.receipt_intake_service import WhatsAppReceiptIntakeService
from app.modules.whatsapp.schemas import (
    DemoResetSessionRequest,
    DemoSimulateInboundRequest,
    DemoSimulationResponse,
    ProductionWebhookAckResponse,
    WhatsAppConfigResponse,
    WhatsAppMessageLogItem,
)
from app.modules.whatsapp.usage_service import WhatsAppUsageAndTemplateService
from app.shared.exceptions.base import ConflictError, ForbiddenError, UnauthorizedError

_DRAFT_TTL_MINUTES = 30


class WhatsAppBotService:
    """Two-step confirmed consignment delivery bot shared by Production Webhook & Demo Simulator."""

    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        http_post: Callable[[str, dict[str, Any], dict[str, str], float], httpx.Response]
        | None = None,
        http_get: Callable[[str, dict[str, str], float], httpx.Response] | None = None,
        storage_provider: ObjectStorageProvider | None = None,
        ocr_provider: OCRProvider | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._http_post = http_post
        self._http_get = http_get
        self._storage_provider = storage_provider
        self._ocr_provider = ocr_provider
        self._audit = AuditService(session)
        self._shipments = ShipmentService(session, settings, audit=self._audit)

    def get_config(self) -> WhatsAppConfigResponse:
        """Expose non-secret WhatsApp mode metadata to authenticated UMKM dashboards."""
        return WhatsAppConfigResponse(
            mode=self._settings.whatsapp_mode,
            demo_mode_enabled=self._settings.whatsapp_demo_mode_enabled,
            production_webhook_configured=self._settings.is_whatsapp_cloud_configured,
        )

    def verify_webhook_challenge(
        self,
        *,
        mode: str | None,
        verify_token: str | None,
        challenge: str | None,
    ) -> str:
        """Verify Meta Cloud API GET webhook subscription challenge."""
        expected = (
            self._settings.whatsapp_verify_token.get_secret_value().strip()
            if self._settings.whatsapp_verify_token is not None
            else None
        )
        if (
            mode == "subscribe"
            and expected
            and verify_token
            and hmac.compare_digest(verify_token.strip(), expected)
            and challenge is not None
        ):
            return challenge
        raise UnauthorizedError(
            "Verifikasi webhook Meta WhatsApp gagal.",
            error_code="WHATSAPP_VERIFY_TOKEN_INVALID",
        )

    def _get_supplier_catalog_products(self, supplier: Supplier) -> list[Product]:
        stmt = (
            select(Product)
            .join(SupplierProduct, SupplierProduct.product_id == Product.id)
            .where(
                SupplierProduct.supplier_id == supplier.id,
                SupplierProduct.relationship_status == "active",
                Product.store_id == supplier.store_id,
                Product.status == "active",
            )
            .order_by(Product.name.asc())
        )
        return list(self._session.scalars(stmt).all())

    @staticmethod
    def _format_catalog_hint(products: list[Product]) -> str:
        if not products:
            return "(Belum ada produk aktif yang ditautkan ke profil pemasok Anda oleh UMKM.)"
        sample = "\n".join(f"• {p.name} ({p.unit})" for p in products[:10])
        return f"Produk terdaftar:\n{sample}\n\nContoh format pesan:\n12 {products[0].name}"

    def _process_single_inbound_turn(
        self,
        *,
        channel_mode: str,
        provider_message_id: str,
        raw_sender_phone: str,
        message_text: str,
        signature_verified: bool,
        raw_payload_json: dict[str, Any] | None = None,
        scoped_supplier: Supplier | None = None,
        actor_user_id: uuid.UUID | None = None,
    ) -> tuple[str, str, list[dict[str, Any]], ShipmentResponse | None, str, Supplier | None]:
        """Execute shared chatbot state machine for one inbound message.

        Returns `(status_tag, reply_text, draft_items, shipment_resp, session_state, supplier)`.
        """
        is_demo = channel_mode == "demo"
        # DB invariant: demo records are NEVER marked signature_verified
        effective_sig_verified = False if is_demo else bool(signature_verified)
        now = datetime.now(UTC)
        try:
            sender_e164 = normalize_whatsapp_e164(raw_sender_phone) or raw_sender_phone.strip()
        except InvalidSupplierDataError:
            sender_e164 = raw_sender_phone.strip()[:32] or "unknown"

        # Idempotency check on provider_message_id within mode + direction
        existing_msg = self._session.scalars(
            select(WhatsAppInboundMessage).where(
                WhatsAppInboundMessage.channel_mode == channel_mode,
                WhatsAppInboundMessage.direction == "inbound",
                WhatsAppInboundMessage.provider_message_id == provider_message_id,
            )
        ).first()
        if existing_msg is not None:
            return (
                "duplicate",
                "Pesan ini sudah pernah diproses sebelumnya.",
                [],
                None,
                "idle",
                scoped_supplier,
            )

        # Resolve verified supplier STRICTLY from webhook sender E.164 (never text-claimed ID)
        supplier: Supplier | None = None
        if scoped_supplier is not None:
            if (
                scoped_supplier.whatsapp_phone_verified
                and scoped_supplier.whatsapp_phone_e164 == sender_e164
                and scoped_supplier.cooperation_status == "active"
            ):
                supplier = scoped_supplier
        else:
            supplier = self._session.scalars(
                select(Supplier)
                .join(Store, Store.id == Supplier.store_id)
                .where(
                    Supplier.whatsapp_phone_e164 == sender_e164,
                    Supplier.whatsapp_phone_verified.is_(True),
                    Supplier.cooperation_status == "active",
                    Store.status == "active",
                )
                .order_by(Supplier.whatsapp_verified_at.desc())
            ).first()

        # Record inbound message first
        inbound_row = WhatsAppInboundMessage(
            store_id=supplier.store_id
            if supplier
            else (scoped_supplier.store_id if scoped_supplier else None),
            supplier_id=supplier.id if supplier else None,
            channel_mode=channel_mode,
            provider_message_id=provider_message_id,
            sender_phone_e164=sender_e164,
            direction="inbound",
            message_text=message_text.strip(),
            raw_payload_json=raw_payload_json,
            signature_verified=effective_sig_verified,
            processing_status="processed" if supplier is not None else "unverified_sender",
        )
        self._session.add(inbound_row)

        if supplier is None:
            reply_text = (
                f"Nomor WhatsApp {sender_e164} belum terdaftar atau belum diverifikasi "
                "oleh toko UMKM. Hubungi Pemilik Toko untuk memverifikasi nomor "
                "WhatsApp mitra Anda terlebih dahulu."
            )
            self._session.add(
                WhatsAppInboundMessage(
                    store_id=scoped_supplier.store_id if scoped_supplier else None,
                    supplier_id=None,
                    channel_mode=channel_mode,
                    provider_message_id=f"out-{uuid.uuid4().hex}",
                    sender_phone_e164=sender_e164,
                    direction="outbound",
                    message_text=reply_text,
                    signature_verified=False,
                    processing_status="unverified_sender",
                )
            )
            return "unverified", reply_text, [], None, "unverified", None

        session_key = f"{channel_mode}:{supplier.store_id}:{sender_e164}"
        wa_session = self._session.scalars(
            select(WhatsAppConversationSession).where(
                WhatsAppConversationSession.session_key == session_key
            )
        ).first()
        if wa_session is None:
            wa_session = WhatsAppConversationSession(
                session_key=session_key,
                store_id=supplier.store_id,
                supplier_id=supplier.id,
                sender_phone_e164=sender_e164,
                channel_mode=channel_mode,
                state="idle",
            )
            self._session.add(wa_session)
            self._session.flush()

        # Expire stale draft if TTL passed
        if (
            wa_session.state == "awaiting_confirmation"
            and wa_session.expires_at is not None
            and ensure_utc(wa_session.expires_at) <= now
        ):
            wa_session.state = "idle"
            wa_session.draft_payload_json = None

        wa_session.last_inbound_at = now
        catalog = self._get_supplier_catalog_products(supplier)
        parsed = parse_whatsapp_message(message_text, catalog)

        shipment_resp: ShipmentResponse | None = None
        draft_items: list[dict[str, Any]] = []
        reply_text = ""

        if wa_session.state == "awaiting_confirmation":
            existing_draft = wa_session.draft_payload_json or {}
            existing_items = list(existing_draft.get("items") or [])

            if parsed.intent == "confirm" and existing_items:
                item_inputs = [
                    ShipmentItemInput(
                        product_id=uuid.UUID(str(entry["product_id"])),
                        product_name=str(entry["product_name"]),
                        quantity=int(entry["quantity"]),
                        unit=str(entry["unit"]),
                    )
                    for entry in existing_items
                ]
                created_shipment = self._shipments.create_confirmed_shipment_in_tx(
                    store_id=supplier.store_id,
                    supplier_id=supplier.id,
                    items=item_inputs,
                    source_channel="whatsapp_demo" if is_demo else "whatsapp",
                    is_demo=is_demo,
                    actor_user_id=actor_user_id,
                    actor_type="supplier_whatsapp",
                    whatsapp_sender_e164=sender_e164,
                    raw_message_text=str(existing_draft.get("raw_message_text") or ""),
                    confirmation_message_text=message_text.strip(),
                    notes=(
                        "Simulasi WhatsApp Demo (terisolasi)"
                        if is_demo
                        else "Diajukan via WhatsApp Cloud API resmi"
                    ),
                )
                shipment_resp = self._shipments.get_shipment_response_in_tx(
                    created_shipment.id,
                    include_qr_images=True,
                )
                batch_payload = build_batch_delivery_qr_payload(created_shipment.batch_qr_code)
                lines_str = "\n".join(
                    f"• {entry['product_name']}: {entry['quantity']} {entry['unit']}"
                    for entry in existing_items
                )
                demo_tag = "[MODE DEMO] " if is_demo else ""
                reply_text = (
                    f"{demo_tag}Pengiriman dikonfirmasi!\n"
                    f"Nomor Batch: {created_shipment.shipment_number}\n"
                    f"Status: Menunggu Diterima oleh Toko UMKM\n\n"
                    f"{lines_str}\n\n"
                    f"Kode QR Batch: {batch_payload}\n"
                    f"Link Pantau (wajib login Google pemasok): {shipment_resp.tracking_url}\n"
                    "Catatan: Stok toko baru bertambah setelah UMKM memindai QR & menerima fisik."
                )
                wa_session.state = "completed"
                wa_session.draft_payload_json = None
                wa_session.last_shipment_id = created_shipment.id
                wa_session.expires_at = None
                inbound_row.shipment_id = created_shipment.id
            elif parsed.intent == "cancel":
                wa_session.state = "cancelled"
                wa_session.draft_payload_json = None
                wa_session.expires_at = None
                reply_text = (
                    "Pengajuan draft pengiriman dibatalkan. "
                    "Kirim daftar produk baru kapan saja saat siap mengirim barang."
                )
            elif (
                parsed.intent == "delivery_items"
                and parsed.matched_items
                and not parsed.unmatched_lines
                and not parsed.ambiguous_lines
            ):
                # Replace draft with clear new list and still require explicit confirmation!
                draft_items = [
                    {
                        "product_id": str(item.product_id),
                        "product_name": item.product_name,
                        "quantity": item.quantity,
                        "unit": item.unit,
                    }
                    for item in parsed.matched_items
                ]
                wa_session.draft_payload_json = {
                    "items": draft_items,
                    "raw_message_text": message_text.strip(),
                }
                wa_session.expires_at = now + timedelta(minutes=_DRAFT_TTL_MINUTES)
                summary_lines = "\n".join(
                    f"• {item.product_name}: {item.quantity} {item.unit}"
                    for item in parsed.matched_items
                )
                reply_text = (
                    f"Ringkasan Pengiriman Diperbarui ({supplier.name}):\n{summary_lines}\n\n"
                    "Balas YA untuk mengonfirmasi & menerbitkan QR Batch, "
                    "atau BATAL untuk membatalkan."
                )
            else:
                draft_items = existing_items
                reply_text = (
                    "Konfirmasi diperlukan sebelum membuat QR Batch. "
                    "Balas YA untuk menyetujui ringkasan sebelumnya, atau BATAL untuk mengulang."
                )
        else:
            # idle / completed / cancelled
            if parsed.intent == "help":
                reply_text = (
                    f"Halo {supplier.name}! Kirim daftar barang dan jumlah yang dititipkan.\n\n"
                    f"{self._format_catalog_hint(catalog)}"
                )
            elif (
                parsed.intent == "delivery_items"
                and parsed.matched_items
                and not parsed.unmatched_lines
                and not parsed.ambiguous_lines
            ):
                draft_items = [
                    {
                        "product_id": str(item.product_id),
                        "product_name": item.product_name,
                        "quantity": item.quantity,
                        "unit": item.unit,
                    }
                    for item in parsed.matched_items
                ]
                wa_session.state = "awaiting_confirmation"
                wa_session.draft_payload_json = {
                    "items": draft_items,
                    "raw_message_text": message_text.strip(),
                }
                wa_session.expires_at = now + timedelta(minutes=_DRAFT_TTL_MINUTES)
                summary_lines = "\n".join(
                    f"• {item.product_name}: {item.quantity} {item.unit}"
                    for item in parsed.matched_items
                )
                reply_text = (
                    f"Ringkasan Pengiriman untuk {supplier.name}:\n"
                    f"{summary_lines}\n\n"
                    "Balas YA untuk mengonfirmasi pengajuan pengiriman & membuat QR Batch, "
                    "atau BATAL untuk membatalkan."
                )
            else:
                issues: list[str] = []
                if parsed.ambiguous_lines:
                    issues.append("Produk ambigu: " + "; ".join(parsed.ambiguous_lines))
                if parsed.unmatched_lines:
                    issues.append("Tidak dikenali: " + "; ".join(parsed.unmatched_lines))
                detail_err = ("\n".join(issues) + "\n\n") if issues else ""
                reply_text = (
                    f"Pesan pengiriman belum dapat diproses otomatis.\n{detail_err}"
                    f"{self._format_catalog_hint(catalog)}"
                )

        self._session.add(
            WhatsAppInboundMessage(
                store_id=supplier.store_id,
                supplier_id=supplier.id,
                channel_mode=channel_mode,
                provider_message_id=f"out-{uuid.uuid4().hex}",
                sender_phone_e164=sender_e164,
                direction="outbound",
                message_text=reply_text,
                signature_verified=False,
                processing_status="replied",
                shipment_id=shipment_resp.id if shipment_resp else None,
            )
        )
        return "processed", reply_text, draft_items, shipment_resp, wa_session.state, supplier

    def handle_production_webhook(
        self,
        *,
        raw_body: bytes,
        signature_header: str | None,
        payload: dict[str, Any],
    ) -> ProductionWebhookAckResponse:
        """Process official Meta WhatsApp Cloud API POST webhook with strict HMAC verification."""
        if self._settings.whatsapp_mode != "production":
            raise ForbiddenError(
                "Webhook WhatsApp produksi dinonaktifkan saat WHATSAPP_MODE bukan 'production'.",
                error_code="WHATSAPP_PRODUCTION_DISABLED",
            )
        app_secret = (
            self._settings.whatsapp_app_secret.get_secret_value()
            if self._settings.whatsapp_app_secret is not None
            else None
        )
        if not verify_meta_webhook_signature(raw_body, signature_header, app_secret):
            raise UnauthorizedError(
                "Signature X-Hub-Signature-256 webhook Meta tidak valid.",
                error_code="WHATSAPP_SIGNATURE_INVALID",
            )

        # Process Meta outbound delivery status updates (sent/delivered/read/failed)
        usage_svc = WhatsAppUsageAndTemplateService(self._session)
        intake_svc = WhatsAppReceiptIntakeService(
            self._session,
            self._settings,
            storage_provider=self._storage_provider,
            ocr_provider=self._ocr_provider,
            http_get=self._http_get,
        )
        for st_update in extract_meta_status_updates(payload):
            usage_svc.apply_delivery_status_update(
                wamid=st_update.wamid,
                status=st_update.status,
                failure_reason=st_update.failure_reason,
            )
            intake_svc.apply_reply_delivery_status(
                wamid=st_update.wamid,
                status=st_update.status,
                failure_reason=st_update.failure_reason,
            )

        ops_svc = WhatsAppOperationalService(self._session, self._settings)
        messages = extract_inbound_meta_messages(payload)
        image_messages = extract_inbound_meta_images(payload)
        unsupported_media = extract_inbound_meta_unsupported_media(payload)
        processed = 0
        duplicates = 0
        unverified = 0
        replies_to_send: list[tuple[str, str]] = []
        intake_replies_to_send: list[tuple[uuid.UUID, str, str]] = []

        for msg in messages:
            # First check if sender is a verified internal UMKM operational user
            try:
                norm_e164 = normalize_whatsapp_e164(msg.sender_raw) or msg.sender_raw
            except InvalidSupplierDataError:
                norm_e164 = msg.sender_raw
            handled_ops, ops_reply, _ = ops_svc.handle_verified_production_command(
                sender_e164=norm_e164,
                provider_message_id=msg.provider_message_id,
                message_text=msg.text_body,
            )
            if handled_ops:
                processed += 1
                if ops_reply:
                    replies_to_send.append((norm_e164, ops_reply))
                continue

            status_tag, reply_text, _, _, _, supplier = self._process_single_inbound_turn(
                channel_mode="production",
                provider_message_id=msg.provider_message_id,
                raw_sender_phone=msg.sender_raw,
                message_text=msg.text_body,
                signature_verified=True,
                raw_payload_json=payload,
            )
            if status_tag == "duplicate":
                duplicates += 1
            elif status_tag == "unverified":
                unverified += 1
                sender_e164 = normalize_whatsapp_e164(msg.sender_raw) or msg.sender_raw
                replies_to_send.append((sender_e164, reply_text))
            else:
                processed += 1
                if supplier and supplier.whatsapp_phone_e164:
                    replies_to_send.append((supplier.whatsapp_phone_e164, reply_text))

        # Phase 14 — Inbound receipt photo intake (routes into existing OCRService)
        for img_msg in image_messages:
            status_tag, reply_text, intake_row = intake_svc.handle_inbound_meta_image(img_msg)
            if status_tag == "duplicate":
                duplicates += 1
            elif status_tag == "unverified":
                unverified += 1
                intake_replies_to_send.append(
                    (intake_row.id, intake_row.sender_phone_e164, reply_text)
                )
            else:
                processed += 1
                intake_replies_to_send.append(
                    (intake_row.id, intake_row.sender_phone_e164, reply_text)
                )

        # Polite rejection for non-image media attachments (video/audio/document/sticker)
        for media_msg in unsupported_media:
            status_tag, reply_text, intake_row = intake_svc.handle_unsupported_media(media_msg)
            if status_tag == "duplicate":
                duplicates += 1
            else:
                processed += 1
                intake_replies_to_send.append(
                    (intake_row.id, intake_row.sender_phone_e164, reply_text)
                )

        self._session.commit()
        self._audit.emit_committed_events()

        for to_e164, text_body in replies_to_send:
            send_whatsapp_cloud_text(
                self._settings,
                to_phone_e164=to_e164,
                body_text=text_body,
                http_post=self._http_post,
            )

        for intake_id, to_e164, text_body in intake_replies_to_send:
            sent_ok, reason, reply_wamid = send_whatsapp_cloud_text_with_id(
                self._settings,
                to_phone_e164=to_e164,
                body_text=text_body,
                http_post=self._http_post,
            )
            intake_svc.record_reply_delivery_result(
                intake_id,
                sent_ok=sent_ok,
                delivery_reason=reason,
                reply_wamid=reply_wamid,
            )

        return ProductionWebhookAckResponse(
            processed_count=processed,
            duplicate_count=duplicates,
            unverified_count=unverified,
        )

    def _load_demo_history_items(
        self,
        *,
        store_id: uuid.UUID,
        supplier: Supplier,
    ) -> list[WhatsAppMessageLogItem]:
        identity_filter = (
            or_(
                WhatsAppInboundMessage.supplier_id == supplier.id,
                WhatsAppInboundMessage.sender_phone_e164 == supplier.whatsapp_phone_e164,
            )
            if supplier.whatsapp_phone_e164
            else WhatsAppInboundMessage.supplier_id == supplier.id
        )
        rows = list(
            self._session.scalars(
                select(WhatsAppInboundMessage)
                .where(
                    WhatsAppInboundMessage.channel_mode == "demo",
                    WhatsAppInboundMessage.store_id == store_id,
                    identity_filter,
                )
                .order_by(WhatsAppInboundMessage.created_at.asc())
            ).all()
        )
        return [
            WhatsAppMessageLogItem(
                id=r.id,
                direction=r.direction,  # type: ignore[arg-type]
                sender_phone_e164=r.sender_phone_e164,
                message_text=r.message_text,
                channel_mode=r.channel_mode,  # type: ignore[arg-type]
                signature_verified=r.signature_verified,
                processing_status=r.processing_status,
                shipment_id=r.shipment_id,
                created_at=ensure_utc(r.created_at),
            )
            for r in rows
        ]

    def simulate_demo_inbound(
        self,
        actor: AuthContext,
        payload: DemoSimulateInboundRequest,
    ) -> DemoSimulationResponse:
        """Run one turn of the isolated interactive Demo WhatsApp Chatbot for a store supplier."""
        if not self._settings.whatsapp_demo_mode_enabled:
            raise ForbiddenError("Mode Simulator Demo WhatsApp sedang dinonaktifkan.")
        if not actor.has_permission(Permission.CONSIGNMENT_READ):
            raise ForbiddenError("Tidak memiliki izin mengakses Simulator WhatsApp.")

        supplier = self._session.get(Supplier, payload.supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Mitra supplier tidak ditemukan.")
        assert_same_store(actor, supplier.store_id)

        sender_e164 = (
            normalize_whatsapp_e164(payload.sender_phone)
            if payload.sender_phone
            else supplier.whatsapp_phone_e164
        )
        if not sender_e164:
            raise ConflictError(
                f"Mitra {supplier.name} belum memiliki nomor WhatsApp terverifikasi. "
                "Tambahkan & verifikasi nomor WhatsApp mitra terlebih dahulu.",
                error_code="SUPPLIER_WHATSAPP_UNVERIFIED",
            )

        status_tag, reply_text, draft_items, shipment_resp, session_state, _ = (
            self._process_single_inbound_turn(
                channel_mode="demo",
                provider_message_id=f"demo-{uuid.uuid4().hex}",
                raw_sender_phone=sender_e164,
                message_text=payload.message_text,
                signature_verified=False,
                raw_payload_json={"demo": True, "text": payload.message_text},
                scoped_supplier=supplier,
                actor_user_id=actor.user_id,
            )
        )
        if status_tag == "unverified":
            # Ensure demo failure still commits unverified trace or raises cleanly
            self._session.commit()
        else:
            self._session.commit()
            self._audit.emit_committed_events()

        return DemoSimulationResponse(
            session_state=session_state,
            is_demo=True,
            supplier_id=supplier.id,
            supplier_name=supplier.name,
            sender_phone_e164=sender_e164,
            reply_text=reply_text,
            draft_items=draft_items,
            shipment=shipment_resp,
            messages=self._load_demo_history_items(
                store_id=supplier.store_id,
                supplier=supplier,
            ),
        )

    def get_demo_history(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
    ) -> DemoSimulationResponse:
        """Fetch existing isolated Demo simulator chat log and current state for a supplier."""
        if not actor.has_permission(Permission.CONSIGNMENT_READ):
            raise ForbiddenError("Tidak memiliki izin mengakses Simulator WhatsApp.")
        supplier = self._session.get(Supplier, supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Mitra supplier tidak ditemukan.")
        assert_same_store(actor, supplier.store_id)

        sender_e164 = supplier.whatsapp_phone_e164 or "-"
        session_state = "idle"
        draft_items: list[dict[str, Any]] = []
        last_shipment: ShipmentResponse | None = None

        if supplier.whatsapp_phone_e164:
            session_key = f"demo:{supplier.store_id}:{supplier.whatsapp_phone_e164}"
            wa_session = self._session.scalars(
                select(WhatsAppConversationSession).where(
                    WhatsAppConversationSession.session_key == session_key
                )
            ).first()
            if wa_session is not None:
                session_state = wa_session.state
                if isinstance(wa_session.draft_payload_json, dict):
                    draft_items = list(wa_session.draft_payload_json.get("items") or [])
                if wa_session.last_shipment_id is not None:
                    shp = self._session.get(ConsignmentShipment, wa_session.last_shipment_id)
                    if shp is not None:
                        last_shipment = self._shipments.get_shipment_response_in_tx(
                            shp.id,
                            include_qr_images=True,
                        )

        return DemoSimulationResponse(
            session_state=session_state,
            is_demo=True,
            supplier_id=supplier.id,
            supplier_name=supplier.name,
            sender_phone_e164=sender_e164,
            reply_text="",
            draft_items=draft_items,
            shipment=last_shipment,
            messages=self._load_demo_history_items(
                store_id=supplier.store_id,
                supplier=supplier,
            ),
        )

    def reset_demo_session(
        self,
        actor: AuthContext,
        payload: DemoResetSessionRequest,
    ) -> DemoSimulationResponse:
        """Reset Demo chatbot conversation state & clear demo draft (preserves audit trail)."""
        if not actor.has_permission(Permission.CONSIGNMENT_READ):
            raise ForbiddenError("Tidak memiliki izin mereset Simulator WhatsApp.")
        supplier = self._session.get(Supplier, payload.supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Mitra supplier tidak ditemukan.")
        assert_same_store(actor, supplier.store_id)

        if supplier.whatsapp_phone_e164:
            session_key = f"demo:{supplier.store_id}:{supplier.whatsapp_phone_e164}"
            wa_session = self._session.scalars(
                select(WhatsAppConversationSession).where(
                    WhatsAppConversationSession.session_key == session_key
                )
            ).first()
            if wa_session is not None:
                wa_session.state = "idle"
                wa_session.draft_payload_json = None
                wa_session.expires_at = None
                self._session.commit()

        return self.get_demo_history(actor, supplier.id)
