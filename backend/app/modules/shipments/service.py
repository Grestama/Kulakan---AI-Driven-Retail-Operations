"""Consignment Shipment creation, Batch QR scanning & physical goods acceptance service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission, UserRole
from app.core.security.tokens import ensure_utc
from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.consignment_receipt import ConsignmentReceipt
from app.db.models.consignment_receipt_item import ConsignmentReceiptItem
from app.db.models.consignment_shipment import (
    ConsignmentShipment,
    ConsignmentShipmentItem,
    ConsignmentShipmentRevision,
)
from app.db.models.product import Product
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.supplier_product import SupplierProduct
from app.db.models.user import User
from app.integrations.qr.codes import (
    InvalidQRPayloadError,
    build_batch_delivery_qr_payload,
    generate_batch_qr_code,
    generate_qr_image_data_uri,
    generate_qr_svg,
    parse_batch_delivery_qr_payload,
)
from app.modules.audit.service import AuditService
from app.modules.consignment.exceptions import (
    AgreementExpiredOrInactiveError,
    AgreementNotFoundError,
    InvalidConsignmentDataError,
)
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, to_business_date
from app.modules.inventory.receiving_service import InventoryReceivingService
from app.modules.notifications.enums import NotificationSeverity, NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.validators import normalize_catalog_text
from app.modules.shipments.schemas import (
    AcceptShipmentRequest,
    CreateShipmentRequest,
    CreateSupplierPortalShipmentRequest,
    RejectShipmentRequest,
    ShipmentItemInput,
    ShipmentItemResponse,
    ShipmentListResponse,
    ShipmentResponse,
    ShipmentRevisionResponse,
    ShipmentSourceChannel,
    ShipmentStatus,
)
from app.modules.suppliers.exceptions import SupplierInactiveError, SupplierNotFoundError
from app.shared.exceptions.base import ConflictError, ForbiddenError, NotFoundError


class ShipmentService:
    """Orchestrates Batch Delivery QR shipments & physical UMKM acceptance into inventory."""

    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        audit: AuditService | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._audit = audit or AuditService(session)

    def _get_store_timezone(self, store_id: uuid.UUID) -> str:
        store = self._session.get(Store, store_id)
        return store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE

    def _to_response(
        self,
        shipment: ConsignmentShipment,
        *,
        include_qr_images: bool = False,
        include_revisions: bool = True,
    ) -> ShipmentResponse:
        supplier = shipment.supplier or self._session.get(Supplier, shipment.supplier_id)
        batch_payload = build_batch_delivery_qr_payload(shipment.batch_qr_code)
        tracking_url = (
            f"{self._settings.app_base_url.rstrip('/')}/supplier-portal/shipments/"
            f"{shipment.batch_qr_code}"
        )
        return ShipmentResponse(
            id=shipment.id,
            store_id=shipment.store_id,
            supplier_id=shipment.supplier_id,
            supplier_name=supplier.name if supplier else "Mitra Pemasok",
            supplier_code=supplier.supplier_code if supplier else "-",
            agreement_id=shipment.agreement_id,
            shipment_number=shipment.shipment_number,
            batch_qr_code=shipment.batch_qr_code,
            batch_qr_payload=batch_payload,
            tracking_url=tracking_url,
            batch_qr_svg=(
                generate_qr_svg(shipment.batch_qr_code, kind="batch_delivery")
                if include_qr_images
                else None
            ),
            batch_qr_png_data_uri=(
                generate_qr_image_data_uri(shipment.batch_qr_code, kind="batch_delivery")
                if include_qr_images
                else None
            ),
            source_channel=shipment.source_channel,  # type: ignore[arg-type]
            is_demo=shipment.is_demo,
            status=shipment.status,  # type: ignore[arg-type]
            whatsapp_sender_e164=shipment.whatsapp_sender_e164,
            confirmed_by_supplier_at=(
                ensure_utc(shipment.confirmed_by_supplier_at)
                if shipment.confirmed_by_supplier_at
                else None
            ),
            received_receipt_id=shipment.received_receipt_id,
            accepted_by_user_id=shipment.accepted_by_user_id,
            accepted_at=ensure_utc(shipment.accepted_at) if shipment.accepted_at else None,
            rejected_reason=shipment.rejected_reason,
            notes=shipment.notes,
            demo_inventory_preview_json=shipment.demo_inventory_preview_json,
            items=[
                ShipmentItemResponse(
                    id=item.id,
                    shipment_id=item.shipment_id,
                    line_number=item.line_number,
                    declared_product_id=item.declared_product_id,
                    declared_product_name=item.declared_product_name,
                    declared_quantity=item.declared_quantity,
                    declared_unit=item.declared_unit,
                    received_product_id=item.received_product_id,
                    received_product_name_snapshot=item.received_product_name_snapshot,
                    accepted_quantity=item.accepted_quantity,
                    damaged_quantity=item.damaged_quantity,
                    rejected_quantity=item.rejected_quantity,
                    expiration_date=item.expiration_date,
                    expiration_status=item.expiration_status,  # type: ignore[arg-type]
                    inspection_status=item.inspection_status,  # type: ignore[arg-type]
                    notes=item.notes,
                    consignment_receipt_item_id=item.consignment_receipt_item_id,
                )
                for item in shipment.items
            ],
            revisions=(
                [
                    ShipmentRevisionResponse(
                        id=rev.id,
                        actor_type=rev.actor_type,
                        event_type=rev.event_type,
                        previous_status=rev.previous_status,
                        new_status=rev.new_status,
                        changes_json=rev.changes_json or {},
                        reason=rev.reason,
                        created_at=ensure_utc(rev.created_at),
                    )
                    for rev in shipment.revisions
                ]
                if include_revisions
                else []
            ),
            created_at=ensure_utc(shipment.created_at),
            updated_at=ensure_utc(shipment.updated_at),
        )

    def _load_shipment_with_details(self, shipment_id: uuid.UUID) -> ConsignmentShipment:
        stmt = (
            select(ConsignmentShipment)
            .where(ConsignmentShipment.id == shipment_id)
            .options(
                selectinload(ConsignmentShipment.supplier),
                selectinload(ConsignmentShipment.items),
                selectinload(ConsignmentShipment.revisions),
            )
        )
        shipment = self._session.scalars(stmt).first()
        if shipment is None:
            raise NotFoundError(
                "Pengiriman batch tidak ditemukan.", error_code="SHIPMENT_NOT_FOUND"
            )
        return shipment

    def get_shipment_response_in_tx(
        self,
        shipment_id: uuid.UUID,
        *,
        include_qr_images: bool = True,
    ) -> ShipmentResponse:
        """Load and serialize a shipment within the current transaction."""
        loaded = self._load_shipment_with_details(shipment_id)
        return self._to_response(loaded, include_qr_images=include_qr_images)

    def _find_active_agreement(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID,
        preferred_agreement_id: uuid.UUID | None,
        received_at: datetime,
    ) -> ConsignmentAgreement:
        biz_date = to_business_date(received_at, self._get_store_timezone(store_id))
        if preferred_agreement_id is not None:
            agreement = self._session.get(ConsignmentAgreement, preferred_agreement_id)
            if (
                agreement is None
                or agreement.store_id != store_id
                or agreement.supplier_id != supplier_id
            ):
                raise AgreementNotFoundError(
                    "Perjanjian konsinyasi tidak ditemukan untuk pemasok & toko ini."
                )
        else:
            agreement = self._session.scalars(
                select(ConsignmentAgreement)
                .where(
                    ConsignmentAgreement.store_id == store_id,
                    ConsignmentAgreement.supplier_id == supplier_id,
                    ConsignmentAgreement.status == "active",
                )
                .order_by(ConsignmentAgreement.effective_from.desc())
            ).first()
            if agreement is None:
                raise AgreementNotFoundError(
                    "Mitra pemasok belum memiliki perjanjian konsinyasi aktif untuk menerima stok."
                )

        if agreement.status != "active":
            raise AgreementExpiredOrInactiveError("Perjanjian konsinyasi sedang tidak aktif.")
        if biz_date < agreement.effective_from or (
            agreement.effective_until is not None and biz_date > agreement.effective_until
        ):
            raise AgreementExpiredOrInactiveError(
                "Tanggal penerimaan berada di luar masa berlaku perjanjian konsinyasi."
            )
        return agreement

    def create_confirmed_shipment_in_tx(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID,
        items: list[ShipmentItemInput],
        source_channel: ShipmentSourceChannel,
        is_demo: bool,
        actor_user_id: uuid.UUID | None = None,
        actor_type: str = "supplier_whatsapp",
        agreement_id: uuid.UUID | None = None,
        whatsapp_sender_e164: str | None = None,
        raw_message_text: str | None = None,
        confirmation_message_text: str | None = None,
        notes: str | None = None,
    ) -> ConsignmentShipment:
        """Create an `awaiting_receipt` shipment + Batch Delivery QR inside current transaction."""
        now = datetime.now(UTC)
        prefix = "DEMO-SHP" if is_demo else "SHP"
        shipment_number = f"{prefix}-{now:%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        batch_qr_code = generate_batch_qr_code()

        resolved_agreement_id = agreement_id
        if resolved_agreement_id is None:
            active_ag = self._session.scalars(
                select(ConsignmentAgreement)
                .where(
                    ConsignmentAgreement.store_id == store_id,
                    ConsignmentAgreement.supplier_id == supplier_id,
                    ConsignmentAgreement.status == "active",
                )
                .order_by(ConsignmentAgreement.effective_from.desc())
            ).first()
            if active_ag is not None:
                resolved_agreement_id = active_ag.id

        shipment = ConsignmentShipment(
            store_id=store_id,
            supplier_id=supplier_id,
            agreement_id=resolved_agreement_id,
            shipment_number=shipment_number,
            batch_qr_code=batch_qr_code,
            source_channel=source_channel,
            is_demo=is_demo,
            status="awaiting_receipt",
            whatsapp_sender_e164=whatsapp_sender_e164,
            raw_message_text=raw_message_text,
            confirmation_message_text=confirmation_message_text,
            confirmed_by_supplier_at=now,
            notes=notes,
        )
        self._session.add(shipment)
        self._session.flush()

        for line_no, item in enumerate(items, start=1):
            self._session.add(
                ConsignmentShipmentItem(
                    shipment_id=shipment.id,
                    line_number=line_no,
                    declared_product_id=item.product_id,
                    declared_product_name=item.product_name.strip(),
                    declared_quantity=item.quantity,
                    declared_unit=item.unit.strip(),
                    accepted_quantity=0,
                    damaged_quantity=0,
                    rejected_quantity=0,
                    expiration_status="unknown_needs_inspection",
                    inspection_status="pending",
                )
            )

        self._session.add(
            ConsignmentShipmentRevision(
                shipment_id=shipment.id,
                store_id=store_id,
                actor_user_id=actor_user_id,
                actor_type=actor_type,
                event_type="shipment_created_awaiting_receipt",
                previous_status=None,
                new_status="awaiting_receipt",
                changes_json={
                    "is_demo": is_demo,
                    "source_channel": source_channel,
                    "item_count": len(items),
                    "total_declared_qty": sum(i.quantity for i in items),
                },
                reason=notes,
            )
        )
        self._audit.record_event(
            store_id=store_id,
            actor_id=actor_user_id,
            action="shipment.demo_created" if is_demo else "shipment.created",
            entity_type="consignment_shipment",
            entity_id=shipment.id,
            metadata={
                "shipment_number": shipment.shipment_number,
                "supplier_id": str(supplier_id),
                "source_channel": source_channel,
                "is_demo": is_demo,
            },
        )
        self._session.flush()
        return shipment

    def create_manual_shipment(
        self,
        actor: AuthContext,
        payload: CreateShipmentRequest,
    ) -> ShipmentResponse:
        """Store Owner/Admin manually creates a Batch Delivery QR shipment awaiting receipt."""
        if not actor.has_permission(Permission.CONSIGNMENT_CREATE):
            raise ForbiddenError("Tidak memiliki izin membuat pengajuan pengiriman konsinyasi.")
        supplier = self._session.get(Supplier, payload.supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Mitra pemasok tidak ditemukan.")
        assert_same_store(actor, supplier.store_id)
        if supplier.cooperation_status != "active":
            raise SupplierInactiveError("Mitra pemasok sedang nonaktif.")

        product_ids = [i.product_id for i in payload.items if i.product_id is not None]
        if product_ids:
            products = {
                p.id: p
                for p in self._session.scalars(
                    select(Product).where(Product.id.in_(product_ids))
                ).all()
            }
            for item in payload.items:
                if item.product_id is not None:
                    prod = products.get(item.product_id)
                    if prod is None:
                        raise ProductNotFoundError(f"Produk '{item.product_id}' tidak ditemukan.")
                    if prod.store_id != supplier.store_id:
                        raise ForbiddenError("Produk bukan milik toko yang bersangkutan.")

        shipment = self.create_confirmed_shipment_in_tx(
            store_id=supplier.store_id,
            supplier_id=supplier.id,
            items=payload.items,
            source_channel="manual",
            is_demo=False,
            actor_user_id=actor.user_id,
            actor_type="umkm_user",
            agreement_id=payload.agreement_id,
            notes=payload.notes,
        )
        self._session.commit()
        self._audit.emit_committed_events()
        loaded = self._load_shipment_with_details(shipment.id)
        return self._to_response(loaded, include_qr_images=True)

    def create_supplier_portal_shipment(
        self,
        actor: AuthContext,
        payload: CreateSupplierPortalShipmentRequest,
    ) -> ShipmentResponse:
        """Allow an authenticated supplier to submit a shipment draft via Web Portal."""
        if (
            actor.role != UserRole.SUPPLIER
            or not actor.has_permission(Permission.CONSIGNMENT_READ_OWN)
            or actor.supplier_id is None
            or actor.store_id is None
        ):
            raise ForbiddenError(
                "Hanya akun mitra pemasok yang terhubung yang dapat mengajukan pengiriman."
            )

        supplier = self._session.get(Supplier, actor.supplier_id)
        if (
            supplier is None
            or supplier.user_id != actor.user_id
            or supplier.store_id != actor.store_id
        ):
            raise ForbiddenError(
                "Profil pemasok untuk akun Anda tidak ditemukan atau tidak sesuai."
            )
        if supplier.cooperation_status != "active":
            raise SupplierInactiveError("Status kemitraan Anda sedang nonaktif atau ditangguhkan.")

        store = self._session.get(Store, supplier.store_id)
        if store is None or store.status != "active":
            raise ForbiddenError("Toko mitra terkait sedang tidak aktif.")

        if payload.agreement_id is not None:
            self._find_active_agreement(
                store_id=supplier.store_id,
                supplier_id=supplier.id,
                preferred_agreement_id=payload.agreement_id,
                received_at=datetime.now(UTC),
            )

        # Load supplier's active linked products cleanly (1 bulk query)
        linked_rows = list(
            self._session.execute(
                select(SupplierProduct, Product)
                .join(Product, Product.id == SupplierProduct.product_id)
                .where(
                    SupplierProduct.supplier_id == supplier.id,
                    SupplierProduct.store_id == supplier.store_id,
                    SupplierProduct.relationship_status == "active",
                    Product.store_id == supplier.store_id,
                    Product.status == "active",
                )
            ).all()
        )
        linked_by_pid = {prod.id: prod for _sp, prod in linked_rows}
        linked_by_norm = {prod.normalized_name: prod for _sp, prod in linked_rows}

        resolved_items: list[ShipmentItemInput] = []
        for item in payload.items:
            if item.product_id is not None:
                linked_prod = linked_by_pid.get(item.product_id)
                if linked_prod is None:
                    raise ForbiddenError(
                        "Produk yang dipilih tidak terdaftar atau tidak aktif dalam "
                        "kemitraan konsinyasi Anda."
                    )
                resolved_items.append(
                    ShipmentItemInput(
                        product_id=linked_prod.id,
                        product_name=linked_prod.name,
                        quantity=item.quantity,
                        unit=item.unit.strip() or linked_prod.unit,
                    )
                )
            else:
                norm_name = normalize_catalog_text(item.product_name)
                matched_prod = linked_by_norm.get(norm_name)
                resolved_items.append(
                    ShipmentItemInput(
                        product_id=matched_prod.id if matched_prod is not None else None,
                        product_name=item.product_name.strip(),
                        quantity=item.quantity,
                        unit=item.unit.strip() or (matched_prod.unit if matched_prod else "pcs"),
                    )
                )

        shipment = self.create_confirmed_shipment_in_tx(
            store_id=supplier.store_id,
            supplier_id=supplier.id,
            items=resolved_items,
            source_channel="manual",
            is_demo=False,
            actor_user_id=actor.user_id,
            actor_type="supplier_portal",
            agreement_id=payload.agreement_id,
            notes=payload.notes,
        )

        # Notify active store owners/admins for physical inspection upon arrival
        recipients = list(
            self._session.scalars(
                select(User).where(
                    User.store_id == supplier.store_id,
                    User.role.in_((UserRole.STORE_OWNER.value, UserRole.STORE_ADMIN.value)),
                    User.is_active.is_(True),
                    User.account_status == "active",
                )
            ).all()
        )
        notif_svc = NotificationService(self._session)
        total_qty = sum(i.quantity for i in resolved_items)
        for rec_user in recipients:
            notif_svc.create_or_keep_alert(
                store_id=supplier.store_id,
                recipient_user_id=rec_user.id,
                recipient_role=rec_user.role,
                notification_type=NotificationType.RECONCILIATION_REVIEW,
                severity=NotificationSeverity.INFO,
                title=f"Pengajuan Kirim Baru ({shipment.shipment_number})",
                message=(
                    f"Pemasok {supplier.name} mengajukan pengiriman {len(resolved_items)} item "
                    f"({total_qty} unit) via Portal Web dan menunggu penerimaan fisik."
                ),
                deduplication_key=f"shipment_submitted:{shipment.id}",
                related_entity_type="consignment_shipment",
                related_entity_id=shipment.id,
                metadata={
                    "shipment_number": shipment.shipment_number,
                    "supplier_id": str(supplier.id),
                    "source_channel": "supplier_portal",
                },
            )

        self._session.commit()
        self._audit.emit_committed_events()
        return self.get_shipment_response_in_tx(shipment.id, include_qr_images=True)

    def list_shipments(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        status: ShipmentStatus | None = None,
        include_demo: bool = True,
        offset: int = 0,
        limit: int = 50,
    ) -> ShipmentListResponse:
        """List consignment shipments scoped to the authenticated UMKM store."""
        if not actor.has_permission(Permission.CONSIGNMENT_READ):
            raise ForbiddenError("Tidak memiliki izin melihat daftar pengiriman konsinyasi.")
        store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
        conditions = [ConsignmentShipment.store_id == store_id]
        if status is not None:
            conditions.append(ConsignmentShipment.status == status)
        if not include_demo:
            conditions.append(ConsignmentShipment.is_demo.is_(False))

        total = int(
            self._session.scalar(
                select(func.count()).select_from(ConsignmentShipment).where(*conditions)
            )
            or 0
        )
        rows = list(
            self._session.scalars(
                select(ConsignmentShipment)
                .where(*conditions)
                .options(
                    selectinload(ConsignmentShipment.supplier),
                    selectinload(ConsignmentShipment.items),
                    selectinload(ConsignmentShipment.revisions),
                )
                .order_by(ConsignmentShipment.created_at.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return ShipmentListResponse(
            items=[self._to_response(row, include_qr_images=False) for row in rows],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_shipment(self, actor: AuthContext, shipment_id: uuid.UUID) -> ShipmentResponse:
        """Return full shipment details + Batch QR SVGs for UMKM inspection."""
        if not actor.has_permission(Permission.CONSIGNMENT_READ):
            raise ForbiddenError("Tidak memiliki izin melihat detail pengiriman.")
        shipment = self._load_shipment_with_details(shipment_id)
        assert_same_store(actor, shipment.store_id)
        return self._to_response(shipment, include_qr_images=True)

    def scan_batch_qr(self, actor: AuthContext, raw_payload: str) -> ShipmentResponse:
        """Parse Batch Delivery QR strictly (rejecting Identity/Activation/QRIS) for intake."""
        if not actor.has_permission(Permission.CONSIGNMENT_READ):
            raise ForbiddenError("Tidak memiliki izin memindai QR pengiriman batch.")
        try:
            parsed = parse_batch_delivery_qr_payload(raw_payload)
        except InvalidQRPayloadError as exc:
            raise ForbiddenError(str(exc), error_code="INVALID_BATCH_QR") from exc

        stmt = (
            select(ConsignmentShipment)
            .where(ConsignmentShipment.batch_qr_code == parsed.code_id)
            .options(
                selectinload(ConsignmentShipment.supplier),
                selectinload(ConsignmentShipment.items),
                selectinload(ConsignmentShipment.revisions),
            )
        )
        shipment = self._session.scalars(stmt).first()
        if shipment is None:
            raise NotFoundError(
                "Batch Delivery QR tidak ditemukan pada sistem Kulakan.",
                error_code="SHIPMENT_NOT_FOUND",
            )
        assert_same_store(actor, shipment.store_id)
        return self._to_response(shipment, include_qr_images=True)

    def accept_shipment(
        self,
        actor: AuthContext,
        shipment_id: uuid.UUID,
        payload: AcceptShipmentRequest,
    ) -> ShipmentResponse:
        """Inspect & confirm physical goods intake, creating real InventoryBatch iff not is_demo."""
        if not actor.has_permission(Permission.CONSIGNMENT_CONFIRM):
            raise ForbiddenError(
                "Hanya Pemilik Toko atau Admin yang dapat mengonfirmasi penerimaan barang."
            )

        shipment = self._load_shipment_with_details(shipment_id)
        assert_same_store(actor, shipment.store_id)

        if shipment.status != "awaiting_receipt":
            raise ConflictError(
                f"Pengiriman {shipment.shipment_number} sudah berstatus '{shipment.status}' "
                "dan tidak dapat dikonfirmasi ulang.",
                error_code="SHIPMENT_ALREADY_PROCESSED",
            )

        now = datetime.now(UTC)
        received_at = ensure_utc(payload.received_at) if payload.received_at else now
        biz_date = to_business_date(received_at, self._get_store_timezone(shipment.store_id))

        items_by_id = {item.id: item for item in shipment.items}
        if len(payload.items) != len(items_by_id):
            raise InvalidConsignmentDataError(
                "Semua baris barang dalam pengiriman harus diisi hasil inspeksi fisiknya."
            )

        seen_ids: set[uuid.UUID] = set()
        total_accepted = 0
        any_mismatch = False
        any_pending_expiry = False
        changes_summary: list[dict[str, Any]] = []

        # Collect candidate catalog products to verify store ownership & active status
        product_ids_to_check: set[uuid.UUID] = set()
        for entry in payload.items:
            if entry.shipment_item_id not in items_by_id:
                raise InvalidConsignmentDataError("Item pengiriman tidak sesuai dengan batch ini.")
            if entry.shipment_item_id in seen_ids:
                raise InvalidConsignmentDataError(
                    "Terdapat duplikasi item pengiriman dalam permintaan."
                )
            seen_ids.add(entry.shipment_item_id)
            line = items_by_id[entry.shipment_item_id]
            target_pid = entry.received_product_id or line.declared_product_id
            if target_pid is not None:
                product_ids_to_check.add(target_pid)

        products_map: dict[uuid.UUID, Product] = {}
        if product_ids_to_check:
            products_map = {
                p.id: p
                for p in self._session.scalars(
                    select(Product).where(Product.id.in_(list(product_ids_to_check)))
                ).all()
            }

        receipt_item_specs: list[tuple[ConsignmentShipmentItem, Product | None, str, Any]] = []

        for entry in payload.items:
            line = items_by_id[entry.shipment_item_id]
            target_pid = entry.received_product_id or line.declared_product_id
            target_product = products_map.get(target_pid) if target_pid is not None else None

            if entry.accepted_quantity > 0:
                if target_pid is None or target_product is None:
                    raise InvalidConsignmentDataError(
                        f"Produk katalog untuk '{line.declared_product_name}' "
                        "wajib dipilih sebelum menerima stok."
                    )
                if target_product.store_id != shipment.store_id:
                    raise ForbiddenError("Produk pengganti bukan milik toko yang sama.")
                if target_product.status != "active":
                    raise ConflictError(
                        f"Produk '{target_product.name}' sedang nonaktif dan tidak dapat diterima."
                    )

            if entry.expiration_status == "known":
                if entry.expiration_date is None:
                    raise InvalidConsignmentDataError(
                        f"Tanggal kedaluwarsa wajib diisi untuk '{line.declared_product_name}'."
                    )
                if entry.expiration_date < biz_date:
                    raise InvalidConsignmentDataError(
                        f"Tanggal kedaluwarsa '{line.declared_product_name}' sudah lewat dan tidak "
                        "boleh masuk sebagai stok layak jual."
                    )
            else:
                if entry.expiration_date is not None:
                    raise InvalidConsignmentDataError(
                        "expiration_date harus kosong bila status kedaluwarsa bukan 'known'."
                    )

            is_substituted = (
                entry.accepted_quantity > 0
                and line.declared_product_id is not None
                and target_pid != line.declared_product_id
            )
            has_qty_diff = (
                entry.accepted_quantity != line.declared_quantity
                or entry.damaged_quantity > 0
                or entry.rejected_quantity > 0
            )
            if is_substituted or has_qty_diff:
                any_mismatch = True

            needs_expiry = (
                entry.accepted_quantity > 0
                and entry.expiration_status == "unknown_needs_inspection"
            )
            if needs_expiry:
                any_pending_expiry = True

            if entry.accepted_quantity == 0:
                line_status = "rejected"
            elif is_substituted:
                line_status = "substituted"
            elif needs_expiry:
                line_status = "pending_inspection"
            elif entry.accepted_quantity < line.declared_quantity or entry.damaged_quantity > 0:
                line_status = "partial"
            else:
                line_status = "accepted"

            line.received_product_id = target_pid if entry.accepted_quantity > 0 else None
            line.received_product_name_snapshot = (
                target_product.name if target_product and entry.accepted_quantity > 0 else None
            )
            line.accepted_quantity = entry.accepted_quantity
            line.damaged_quantity = entry.damaged_quantity
            line.rejected_quantity = entry.rejected_quantity
            line.expiration_date = entry.expiration_date
            line.expiration_status = entry.expiration_status
            line.inspection_status = line_status
            line.notes = entry.notes.strip() if entry.notes and entry.notes.strip() else None

            total_accepted += entry.accepted_quantity
            changes_summary.append(
                {
                    "line_number": line.line_number,
                    "declared_product_name": line.declared_product_name,
                    "declared_quantity": line.declared_quantity,
                    "received_product_name": line.received_product_name_snapshot,
                    "accepted_quantity": entry.accepted_quantity,
                    "damaged_quantity": entry.damaged_quantity,
                    "rejected_quantity": entry.rejected_quantity,
                    "inspection_status": line_status,
                }
            )
            if entry.accepted_quantity > 0:
                receipt_item_specs.append((line, target_product, line_status, entry))

        if total_accepted <= 0:
            raise InvalidConsignmentDataError(
                "Total barang diterima adalah 0. Gunakan aksi Tolak Pengiriman "
                "(Reject) jika seluruh barang ditolak."
            )

        new_status = (
            "pending_inspection"
            if any_pending_expiry
            else ("received_partial" if any_mismatch else "received_full")
        )

        # CRITICAL ISOLATION: Demo shipments NEVER create real ConsignmentReceipt or InventoryBatch!
        if shipment.is_demo:
            demo_rcp = f"DEMO-RCP-{biz_date:%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
            shipment.status = new_status
            shipment.accepted_by_user_id = actor.user_id
            shipment.accepted_at = now
            shipment.demo_inventory_preview_json = {
                "isolated_demo": True,
                "would_create_receipt_number": demo_rcp,
                "total_accepted_units": total_accepted,
                "lines": changes_summary,
                "note": (
                    "Simulasi mode demo — tidak menulis stok, batch FEFO, atau bagi hasil produksi."
                ),
            }
        else:
            agreement = self._find_active_agreement(
                store_id=shipment.store_id,
                supplier_id=shipment.supplier_id,
                preferred_agreement_id=payload.agreement_id or shipment.agreement_id,
                received_at=received_at,
            )
            shipment.agreement_id = agreement.id

            receipt_number = f"RCP-{biz_date:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"
            receipt = ConsignmentReceipt(
                store_id=shipment.store_id,
                supplier_id=shipment.supplier_id,
                agreement_id=agreement.id,
                receipt_number=receipt_number,
                received_at=received_at,
                status="confirmed",
                inventory_posting_status="pending_inventory",
                notes=(
                    payload.notes.strip()
                    if payload.notes and payload.notes.strip()
                    else f"Penerimaan fisik dari batch {shipment.shipment_number}"
                ),
                created_by=actor.user_id,
                updated_by=actor.user_id,
                confirmed_by=actor.user_id,
                confirmed_at=now,
            )
            self._session.add(receipt)
            self._session.flush()

            created_receipt_items: list[tuple[ConsignmentShipmentItem, ConsignmentReceiptItem]] = []
            for r_line_no, (s_item, target_product, _, entry) in enumerate(
                receipt_item_specs, start=1
            ):
                assert target_product is not None
                mapped_exp_status = (
                    "not_applicable"
                    if entry.expiration_status == "no_expiry"
                    else entry.expiration_status
                )
                r_item = ConsignmentReceiptItem(
                    receipt_id=receipt.id,
                    product_id=target_product.id,
                    line_number=r_line_no,
                    quantity=entry.accepted_quantity,
                    product_name_snapshot=target_product.name,
                    unit_snapshot=target_product.unit,
                    batch_reference=shipment.shipment_number,
                    expiration_date=entry.expiration_date,
                    expiration_status=mapped_exp_status,
                    requires_expiry_inspection=(mapped_exp_status == "unknown_needs_inspection"),
                    notes=entry.notes.strip() if entry.notes and entry.notes.strip() else None,
                )
                self._session.add(r_item)
                created_receipt_items.append((s_item, r_item))

            self._session.flush()
            for s_item, r_item in created_receipt_items:
                s_item.consignment_receipt_item_id = r_item.id

            self._session.refresh(receipt, attribute_names=["items"])
            InventoryReceivingService(self._session).post_confirmed_receipt_in_tx(
                actor,
                receipt,
                audit=self._audit,
            )
            shipment.received_receipt_id = receipt.id
            shipment.status = new_status
            shipment.accepted_by_user_id = actor.user_id
            shipment.accepted_at = now

        self._session.add(
            ConsignmentShipmentRevision(
                shipment_id=shipment.id,
                store_id=shipment.store_id,
                actor_user_id=actor.user_id,
                actor_type="umkm_user",
                event_type="shipment_accepted",
                previous_status="awaiting_receipt",
                new_status=new_status,
                changes_json={
                    "is_demo": shipment.is_demo,
                    "received_receipt_id": (
                        str(shipment.received_receipt_id) if shipment.received_receipt_id else None
                    ),
                    "total_accepted_units": total_accepted,
                    "items": changes_summary,
                },
                reason=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
            )
        )
        self._audit.record_event(
            store_id=shipment.store_id,
            actor_id=actor.user_id,
            action="shipment.demo_accepted" if shipment.is_demo else "shipment.accepted",
            entity_type="consignment_shipment",
            entity_id=shipment.id,
            metadata={
                "shipment_number": shipment.shipment_number,
                "new_status": new_status,
                "total_accepted": total_accepted,
                "received_receipt_id": (
                    str(shipment.received_receipt_id) if shipment.received_receipt_id else None
                ),
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        return self._to_response(
            self._load_shipment_with_details(shipment.id),
            include_qr_images=True,
        )

    def reject_shipment(
        self,
        actor: AuthContext,
        shipment_id: uuid.UUID,
        payload: RejectShipmentRequest,
    ) -> ShipmentResponse:
        """Reject an entire awaiting-receipt batch without writing any inventory batches."""
        if not actor.has_permission(Permission.CONSIGNMENT_CONFIRM):
            raise ForbiddenError("Hanya Pemilik Toko atau Admin yang dapat menolak pengiriman.")

        shipment = self._load_shipment_with_details(shipment_id)
        assert_same_store(actor, shipment.store_id)
        if shipment.status != "awaiting_receipt":
            raise ConflictError(
                f"Pengiriman {shipment.shipment_number} sudah berstatus '{shipment.status}'.",
                error_code="SHIPMENT_ALREADY_PROCESSED",
            )

        now = datetime.now(UTC)
        shipment.status = "rejected"
        shipment.rejected_reason = payload.reason.strip()
        shipment.accepted_by_user_id = actor.user_id
        shipment.accepted_at = now
        for item in shipment.items:
            item.accepted_quantity = 0
            item.rejected_quantity = item.declared_quantity
            item.inspection_status = "rejected"

        self._session.add(
            ConsignmentShipmentRevision(
                shipment_id=shipment.id,
                store_id=shipment.store_id,
                actor_user_id=actor.user_id,
                actor_type="umkm_user",
                event_type="shipment_rejected",
                previous_status="awaiting_receipt",
                new_status="rejected",
                changes_json={"reason": shipment.rejected_reason},
                reason=shipment.rejected_reason,
            )
        )
        self._audit.record_event(
            store_id=shipment.store_id,
            actor_id=actor.user_id,
            action="shipment.rejected",
            entity_type="consignment_shipment",
            entity_id=shipment.id,
            metadata={
                "shipment_number": shipment.shipment_number,
                "reason": shipment.rejected_reason,
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        return self._to_response(
            self._load_shipment_with_details(shipment.id),
            include_qr_images=True,
        )

    def list_my_shipments(
        self,
        actor: AuthContext,
        *,
        include_demo: bool = True,
        offset: int = 0,
        limit: int = 50,
    ) -> ShipmentListResponse:
        """Supplier-scoped list of own incoming/processed shipments."""
        if actor.role != UserRole.SUPPLIER or actor.supplier_id is None:
            raise ForbiddenError(
                "Hanya akun pemasok terhubung yang dapat mengakses pengiriman miliknya."
            )
        conditions = [ConsignmentShipment.supplier_id == actor.supplier_id]
        if not include_demo:
            conditions.append(ConsignmentShipment.is_demo.is_(False))

        total = int(
            self._session.scalar(
                select(func.count()).select_from(ConsignmentShipment).where(*conditions)
            )
            or 0
        )
        rows = list(
            self._session.scalars(
                select(ConsignmentShipment)
                .where(*conditions)
                .options(
                    selectinload(ConsignmentShipment.supplier),
                    selectinload(ConsignmentShipment.items),
                    selectinload(ConsignmentShipment.revisions),
                )
                .order_by(ConsignmentShipment.created_at.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return ShipmentListResponse(
            items=[self._to_response(row, include_qr_images=False) for row in rows],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_my_shipment_by_batch_code(
        self,
        actor: AuthContext,
        batch_qr_code: str,
    ) -> ShipmentResponse:
        """Return supplier-owned shipment tracking page details (enforces ownership!)."""
        if actor.role != UserRole.SUPPLIER or actor.supplier_id is None:
            raise ForbiddenError(
                "Silakan login dengan akun Google pemasok untuk melacak batch ini."
            )

        try:
            parsed = parse_batch_delivery_qr_payload(batch_qr_code)
        except InvalidQRPayloadError as exc:
            raise NotFoundError("Kode batch tidak valid.", error_code="INVALID_BATCH_CODE") from exc

        stmt = (
            select(ConsignmentShipment)
            .where(ConsignmentShipment.batch_qr_code == parsed.code_id)
            .options(
                selectinload(ConsignmentShipment.supplier),
                selectinload(ConsignmentShipment.items),
                selectinload(ConsignmentShipment.revisions),
            )
        )
        shipment = self._session.scalars(stmt).first()
        if shipment is None:
            raise NotFoundError(
                "Pengiriman batch tidak ditemukan.", error_code="SHIPMENT_NOT_FOUND"
            )
        if shipment.supplier_id != actor.supplier_id:
            raise ForbiddenError(
                "Batch pengiriman ini bukan milik akun pemasok Anda.",
                error_code="SUPPLIER_SHIPMENT_FORBIDDEN",
            )
        return self._to_response(shipment, include_qr_images=True)
