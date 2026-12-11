"""Phase 3 PurchaseService managing OCR-confirmed & manual purchases and stock handoff."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.db.models.ocr_document import OCRDocument, OCRExtraction
from app.db.models.product import Product
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.supplier import Supplier
from app.modules.audit.service import AuditService
from app.modules.consignment.schemas import ExpirationStatus
from app.modules.inventory.receiving_service import InventoryReceivingService
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import (
    BatchOriginClassification,
    CreateStoreOwnedBatchRequest,
)
from app.modules.ocr.serializers import (
    compute_active_items_sum,
    effective_header_charges,
    effective_header_values,
    line_effective_line_total,
    line_effective_product_name,
    line_effective_quantity,
    line_effective_unit,
    line_effective_unit_price,
)
from app.modules.products.validators import clean_display_text
from app.modules.purchases.schemas import (
    CreateManualPurchaseRequest,
    PostPurchaseToInventoryRequest,
    PurchaseInventoryPostingStatus,
    PurchaseItemResponse,
    PurchaseListResponse,
    PurchaseResponse,
    PurchaseSourceType,
    PurchaseStatus,
)
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)


def _generate_purchase_number() -> str:
    return f"PO-{datetime.now(UTC):%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def _has_purchase_read(actor: AuthContext) -> bool:
    return actor.has_permission(Permission.OCR_PROCESS) or actor.has_permission(
        Permission.INVENTORY_READ
    )


def _has_purchase_write(actor: AuthContext) -> bool:
    return actor.has_permission(Permission.OCR_PROCESS) or actor.has_permission(
        Permission.INVENTORY_MANAGE
    )


def _serialize_purchase_item(item: PurchaseItem) -> PurchaseItemResponse:
    base = PurchaseItemResponse.model_validate(item)
    batch_ids = [b.id for b in item.batches]
    if not batch_ids and item.inventory_batch_id is not None:
        batch_ids = [item.inventory_batch_id]
    return base.model_copy(update={"batch_ids": batch_ids})


def to_purchase_response(purchase: Purchase) -> PurchaseResponse:
    return PurchaseResponse(
        id=purchase.id,
        store_id=purchase.store_id,
        ocr_document_id=purchase.ocr_document_id,
        ocr_extraction_id=purchase.ocr_extraction_id,
        supplier_id=purchase.supplier_id,
        purchase_number=purchase.purchase_number,
        supplier_name_snapshot=purchase.supplier_name_snapshot,
        invoice_number=purchase.invoice_number,
        transaction_date=purchase.transaction_date,
        subtotal_amount=purchase.subtotal_amount,
        discount_amount=purchase.discount_amount,
        tax_amount=purchase.tax_amount,
        additional_fee_amount=purchase.additional_fee_amount,
        total_amount=purchase.total_amount,
        currency=purchase.currency,
        status=PurchaseStatus(purchase.status),
        source_type=PurchaseSourceType(purchase.source_type),
        inventory_posting_status=PurchaseInventoryPostingStatus(purchase.inventory_posting_status),
        notes=purchase.notes,
        confirmed_by=purchase.confirmed_by,
        confirmed_at=purchase.confirmed_at,
        cancelled_by=purchase.cancelled_by,
        cancelled_at=purchase.cancelled_at,
        cancel_reason=purchase.cancel_reason,
        created_at=purchase.created_at,
        updated_at=purchase.updated_at,
        items=[_serialize_purchase_item(item) for item in purchase.items],
    )


class PurchaseService:
    """Handles store-scoped Purchase records created from approved OCR receipts or manual input."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._audit = AuditService(session)

    def _get_purchase_model(self, purchase_id: uuid.UUID) -> Purchase | None:
        stmt = (
            select(Purchase)
            .options(selectinload(Purchase.items).selectinload(PurchaseItem.batches))
            .where(Purchase.id == purchase_id)
        )
        return self._session.scalars(stmt).first()

    def _get_active_purchase_by_ocr_doc(
        self,
        store_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> Purchase | None:
        stmt = (
            select(Purchase)
            .options(selectinload(Purchase.items).selectinload(PurchaseItem.batches))
            .where(
                Purchase.store_id == store_id,
                Purchase.ocr_document_id == document_id,
                Purchase.status != PurchaseStatus.CANCELLED.value,
            )
        )
        return self._session.scalars(stmt).first()

    def create_purchase_from_ocr_in_tx(
        self,
        actor: AuthContext,
        document: OCRDocument,
        extraction: OCRExtraction,
        *,
        audit: AuditService,
    ) -> Purchase:
        """Idempotently create or return a confirmed Purchase record inside an active TX."""
        existing = self._get_active_purchase_by_ocr_doc(document.store_id, document.id)
        if existing is not None:
            return existing

        active_items = [item for item in extraction.line_items if not item.is_deleted_by_user]
        if not active_items:
            raise ValidationAppError(
                "Minimal satu item aktif diperlukan untuk menyimpan transaksi pembelian."
            )

        eff_doc_num, eff_date, eff_supplier, eff_total = effective_header_values(extraction)
        eff_disc, eff_tax, eff_fee, _store_info, eff_notes = effective_header_charges(extraction)
        subtotal_amount = compute_active_items_sum(extraction.line_items)
        now = datetime.now(UTC)

        supplier_snapshot = eff_supplier
        if extraction.matched_supplier_id is not None and not supplier_snapshot:
            sup = self._session.get(Supplier, extraction.matched_supplier_id)
            if sup is not None:
                supplier_snapshot = sup.name

        purchase = Purchase(
            store_id=document.store_id,
            ocr_document_id=document.id,
            ocr_extraction_id=extraction.id,
            supplier_id=extraction.matched_supplier_id,
            purchase_number=_generate_purchase_number(),
            supplier_name_snapshot=supplier_snapshot,
            invoice_number=eff_doc_num,
            transaction_date=eff_date,
            subtotal_amount=subtotal_amount,
            discount_amount=eff_disc if eff_disc is not None else Decimal("0.00"),
            tax_amount=eff_tax if eff_tax is not None else Decimal("0.00"),
            additional_fee_amount=eff_fee if eff_fee is not None else Decimal("0.00"),
            total_amount=eff_total,
            currency="IDR",
            status=PurchaseStatus.CONFIRMED.value,
            source_type=PurchaseSourceType.OCR_RECEIPT.value,
            inventory_posting_status=PurchaseInventoryPostingStatus.NOT_POSTED.value,
            idempotency_key=f"ocr-purchase:{document.id}",
            notes=eff_notes,
            confirmed_by=actor.user_id,
            confirmed_at=now,
            created_by=actor.user_id,
        )
        self._session.add(purchase)
        self._session.flush()

        for idx, src in enumerate(active_items, start=1):
            eff_name = line_effective_product_name(src)
            qty = line_effective_quantity(src)
            if not eff_name:
                raise ValidationAppError(f"Baris #{src.line_number} harus memiliki nama barang.")
            if qty is None or qty <= 0:
                raise ValidationAppError(
                    f"Baris #{src.line_number} harus memiliki jumlah bulat positif."
                )

            exp_status = (
                ExpirationStatus(src.expiration_status)
                if src.expiration_status is not None
                else ExpirationStatus.UNKNOWN_NEEDS_INSPECTION
            )
            exp_date = src.expiration_date if exp_status == ExpirationStatus.KNOWN else None
            expiry_src = src.expiry_source
            if exp_date is None and expiry_src == "ocr_explicit":
                expiry_src = "none"

            unit_price = line_effective_unit_price(src)
            line_total = line_effective_line_total(src)
            eff_unit = line_effective_unit(src)
            if not eff_unit and src.matched_product_id is not None:
                matched_prod = self._session.get(Product, src.matched_product_id)
                if matched_prod is not None:
                    eff_unit = matched_prod.unit
            p_item = PurchaseItem(
                store_id=document.store_id,
                purchase_id=purchase.id,
                ocr_line_item_id=src.id,
                product_id=src.matched_product_id,
                inventory_batch_id=None,
                line_number=idx,
                raw_item_name=src.extracted_product_name,
                normalized_item_name=eff_name,
                quantity=qty,
                unit=(eff_unit or "pcs")[:50],
                unit_price=unit_price,
                subtotal=line_total,
                expiration_status=exp_status.value,
                expiration_date=exp_date,
                expiry_source=expiry_src,
                entry_source=src.entry_source,
                mapping_status="mapped" if src.matched_product_id is not None else "unmapped",
                notes=src.validation_note,
            )
            self._session.add(p_item)

        self._session.flush()
        loaded = self._get_purchase_model(purchase.id)
        assert loaded is not None

        audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="purchase.confirmed_from_ocr",
            entity_type="purchase",
            entity_id=loaded.id,
            metadata={
                "purchase_number": loaded.purchase_number,
                "ocr_document_id": str(document.id),
                "item_count": len(loaded.items),
                "total_amount": str(loaded.total_amount) if loaded.total_amount else None,
            },
        )
        return loaded

    def _post_mapped_items_in_tx(
        self,
        actor: AuthContext,
        purchase: Purchase,
        *,
        audit: AuditService,
        payload: PostPurchaseToInventoryRequest | None = None,
    ) -> None:
        if purchase.status != PurchaseStatus.CONFIRMED.value:
            raise ConflictError(
                "Hanya transaksi pembelian berstatus terkonfirmasi (confirmed) "
                "yang dapat menghasilkan batch stok."
            )

        receiving = InventoryReceivingService(self._session)
        inv_repo = InventoryRepository(self._session)
        received_at = (
            datetime.combine(purchase.transaction_date, time(12, 0), tzinfo=UTC)
            if purchase.transaction_date is not None
            else datetime.now(UTC)
        )
        now = datetime.now(UTC)
        if received_at > now:
            received_at = now

        mapped_items = [item for item in purchase.items if item.product_id is not None]
        if not mapped_items:
            raise ValidationAppError(
                "Belum ada item yang terhubung ke katalog produk/bahan untuk dimasukkan ke stok."
            )

        items_by_id = {item.id: item for item in purchase.items}
        splits_by_item = {sp.purchase_item_id: sp for sp in payload.item_splits} if payload else {}
        pack_sizes = payload.item_pack_sizes if payload else {}

        for target_id in splits_by_item:
            target_item = items_by_id.get(target_id)
            if target_item is None:
                raise ValidationAppError(
                    f"Item pembelian '{target_id}' tidak ditemukan pada transaksi ini."
                )
            if target_item.product_id is None:
                raise ValidationAppError(
                    f"Item '{target_item.normalized_item_name}' belum dipetakan ke katalog."
                )

        for item in mapped_items:
            assert item.product_id is not None
            existing_lots = inv_repo.list_batches_for_purchase_item(item.id)
            split_req = splits_by_item.get(item.id)
            if item.inventory_batch_id is not None or existing_lots:
                if split_req is not None:
                    existing_sig = [
                        (
                            int(b.transaction_quantity or b.initial_quantity),
                            ExpirationStatus(b.expiration_status),
                            b.expiry_date,
                        )
                        for b in existing_lots
                    ]
                    req_sig = [
                        (lot.quantity, lot.expiration_status, lot.expiration_date)
                        for lot in split_req.lots
                    ]
                    if existing_sig != req_sig:
                        raise ConflictError(
                            f"Item '{item.normalized_item_name}' sudah diposting ke stok "
                            "dan tidak dapat dipecah ulang secara berbeda."
                        )
                continue

            if split_req is not None:
                lot_sum = sum(lot.quantity for lot in split_req.lots)
                if lot_sum != item.quantity:
                    raise ValidationAppError(
                        f"Total kuantitas split lot ({lot_sum}) untuk "
                        f"'{item.normalized_item_name}' harus sama dengan kuantitas "
                        f"pembelian ({item.quantity})."
                    )
                pack_size = split_req.pack_size or pack_sizes.get(item.id)
                created_lots = []
                for lot_idx, lot in enumerate(split_req.lots, start=1):
                    lot_ref = (
                        clean_display_text(
                            lot.batch_reference,
                            field_name="Batch reference",
                            max_length=100,
                        )
                        if lot.batch_reference
                        else f"{purchase.purchase_number}-L{item.line_number}.{lot_idx}"[:100]
                    )
                    lot_notes = (
                        clean_display_text(lot.notes, field_name="Notes", max_length=500)
                        if lot.notes
                        else f"Pembelian {purchase.purchase_number} (Lot {lot_idx})"
                    )
                    batch = receiving.create_store_owned_batch(
                        actor,
                        CreateStoreOwnedBatchRequest(
                            product_id=item.product_id,
                            supplier_id=purchase.supplier_id,
                            quantity=lot.quantity,
                            unit=item.unit,
                            pack_size=pack_size,
                            unit_cost=item.unit_price,
                            batch_reference=lot_ref,
                            received_at=received_at,
                            expiration_status=lot.expiration_status,
                            expiry_date=lot.expiration_date,
                            notes=lot_notes,
                            idempotency_key=(
                                f"purchase:{purchase.id}:item:{item.id}:lot:{lot_idx}"
                            ),
                            store_id=purchase.store_id,
                            purchase_id=purchase.id,
                            purchase_item_id=item.id,
                            lot_sequence=lot_idx,
                            origin_classification=BatchOriginClassification.VERIFIED_PURCHASE,
                            reference_type="purchase_receipt",
                            reference_id=str(purchase.id),
                        ),
                        commit=False,
                        audit=audit,
                    )
                    created_lots.append(batch)
                if created_lots:
                    item.inventory_batch_id = created_lots[0].id
                if pack_size is not None and item.pack_size is None:
                    item.pack_size = Decimal(pack_size).quantize(Decimal("0.001"))
            else:
                eff_pack = pack_sizes.get(item.id) or (
                    Decimal(item.pack_size) if item.pack_size is not None else None
                )
                batch = receiving.create_store_owned_batch(
                    actor,
                    CreateStoreOwnedBatchRequest(
                        product_id=item.product_id,
                        supplier_id=purchase.supplier_id,
                        quantity=item.quantity,
                        unit=item.unit,
                        pack_size=eff_pack,
                        unit_cost=item.unit_price,
                        batch_reference=(f"{purchase.purchase_number}-L{item.line_number}"[:100]),
                        received_at=received_at,
                        expiration_status=ExpirationStatus(item.expiration_status),
                        expiry_date=item.expiration_date,
                        notes=f"Pembelian {purchase.purchase_number}",
                        idempotency_key=f"purchase:{purchase.id}:item:{item.id}",
                        store_id=purchase.store_id,
                        purchase_id=purchase.id,
                        purchase_item_id=item.id,
                        lot_sequence=1,
                        origin_classification=BatchOriginClassification.VERIFIED_PURCHASE,
                        reference_type="purchase_receipt",
                        reference_id=str(purchase.id),
                    ),
                    commit=False,
                    audit=audit,
                )
                item.inventory_batch_id = batch.id
                if eff_pack is not None and item.pack_size is None:
                    item.pack_size = Decimal(eff_pack).quantize(Decimal("0.001"))

        all_posted = all(item.inventory_batch_id is not None for item in purchase.items)
        any_posted = any(item.inventory_batch_id is not None for item in purchase.items)
        if all_posted:
            purchase.inventory_posting_status = (
                PurchaseInventoryPostingStatus.POSTED_TO_INVENTORY.value
            )
        elif any_posted:
            purchase.inventory_posting_status = (
                PurchaseInventoryPostingStatus.PARTIALLY_POSTED.value
            )

    def create_manual_purchase(
        self,
        actor: AuthContext,
        payload: CreateManualPurchaseRequest,
        *,
        idempotency_key: str | None = None,
    ) -> PurchaseResponse:
        """Create a manual confirmed Purchase fallback without requiring OCR."""
        if not _has_purchase_write(actor):
            raise ForbiddenError("Insufficient permissions to create purchase records.")
        if payload.post_to_inventory and not actor.has_permission(Permission.PURCHASES_APPROVE):
            raise ForbiddenError(
                "Persetujuan akhir dan posting pembelian ke stok memerlukan izin Pemilik Toko."
            )
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)

        effective_idem = (idempotency_key or payload.idempotency_key or "").strip() or None
        if effective_idem is not None:
            existing = self._session.scalars(
                select(Purchase)
                .options(selectinload(Purchase.items))
                .where(
                    Purchase.store_id == store_id,
                    Purchase.idempotency_key == effective_idem,
                )
            ).first()
            if existing is not None:
                return to_purchase_response(existing)

        supplier_snapshot = (
            clean_display_text(payload.supplier_name, field_name="Supplier name", max_length=200)
            if payload.supplier_name is not None
            else None
        )
        if payload.supplier_id is not None:
            sup = self._session.get(Supplier, payload.supplier_id)
            if sup is None:
                raise ValidationAppError("Selected supplier was not found.")
            assert_same_store(actor, sup.store_id)
            if not supplier_snapshot:
                supplier_snapshot = sup.name

        invoice_number = (
            clean_display_text(payload.invoice_number, field_name="Invoice number", max_length=100)
            if payload.invoice_number is not None
            else None
        )
        notes = (
            clean_display_text(payload.notes, field_name="Notes", max_length=500)
            if payload.notes is not None
            else None
        )

        # Validate items & expiry strictly
        item_subtotals: list[Decimal] = []
        validated_rows: list[
            tuple[CreateManualPurchaseRequest, int, str, Product | None, Decimal | None]
        ] = []
        for idx, item_in in enumerate(payload.items, start=1):
            if (
                item_in.expiration_status == ExpirationStatus.KNOWN
                and item_in.expiration_date is None
            ):
                raise ValidationAppError(
                    f"Baris #{idx}: tanggal kedaluwarsa wajib diisi jika status tanggal diketahui."
                )
            if (
                item_in.expiration_status != ExpirationStatus.KNOWN
                and item_in.expiration_date is not None
            ):
                raise ValidationAppError(
                    f"Baris #{idx}: tanggal kedaluwarsa harus kosong bila status bukan 'known'."
                )
            matched_prod: Product | None = None
            if item_in.product_id is not None:
                matched_prod = self._session.get(Product, item_in.product_id)
                if matched_prod is None:
                    raise ValidationAppError(f"Baris #{idx}: produk katalog tidak ditemukan.")
                assert_same_store(actor, matched_prod.store_id)

            unit_price = (
                item_in.unit_price.quantize(Decimal("0.01"))
                if item_in.unit_price is not None
                else None
            )
            subtotal = (
                item_in.subtotal.quantize(Decimal("0.01"))
                if item_in.subtotal is not None
                else (
                    (Decimal(item_in.quantity) * unit_price).quantize(Decimal("0.01"))
                    if unit_price is not None
                    else None
                )
            )
            if subtotal is not None:
                item_subtotals.append(subtotal)
            cleaned_name = clean_display_text(
                item_in.product_name, field_name="Item name", max_length=255
            )
            validated_rows.append((payload, idx, cleaned_name, matched_prod, subtotal))

        if payload.post_to_inventory and any(row[3] is None for row in validated_rows):
            raise ValidationAppError(
                "Seluruh item harus terhubung ke produk katalog untuk posting langsung ke stok."
            )

        items_sum = (
            sum(item_subtotals, Decimal("0.00")).quantize(Decimal("0.01"))
            if item_subtotals
            else None
        )
        computed_total = (
            payload.total_amount.quantize(Decimal("0.01"))
            if payload.total_amount is not None
            else (
                max(
                    Decimal("0.00"),
                    (items_sum or Decimal("0.00"))
                    - payload.discount_amount
                    + payload.tax_amount
                    + payload.additional_fee_amount,
                ).quantize(Decimal("0.01"))
                if items_sum is not None
                else None
            )
        )
        now = datetime.now(UTC)

        purchase = Purchase(
            store_id=store_id,
            ocr_document_id=None,
            ocr_extraction_id=None,
            supplier_id=payload.supplier_id,
            purchase_number=_generate_purchase_number(),
            supplier_name_snapshot=supplier_snapshot,
            invoice_number=invoice_number,
            transaction_date=payload.transaction_date,
            subtotal_amount=items_sum,
            discount_amount=payload.discount_amount.quantize(Decimal("0.01")),
            tax_amount=payload.tax_amount.quantize(Decimal("0.01")),
            additional_fee_amount=payload.additional_fee_amount.quantize(Decimal("0.01")),
            total_amount=computed_total,
            currency="IDR",
            status=PurchaseStatus.CONFIRMED.value,
            source_type=PurchaseSourceType.MANUAL.value,
            inventory_posting_status=PurchaseInventoryPostingStatus.NOT_POSTED.value,
            idempotency_key=effective_idem,
            notes=notes,
            confirmed_by=actor.user_id,
            confirmed_at=now,
            created_by=actor.user_id,
        )
        self._session.add(purchase)
        self._session.flush()

        for (_p, idx, cleaned_name, matched_prod, subtotal), item_in in zip(
            validated_rows, payload.items, strict=True
        ):
            unit_price = (
                item_in.unit_price.quantize(Decimal("0.01"))
                if item_in.unit_price is not None
                else None
            )
            self._session.add(
                PurchaseItem(
                    store_id=store_id,
                    purchase_id=purchase.id,
                    ocr_line_item_id=None,
                    product_id=matched_prod.id if matched_prod is not None else None,
                    inventory_batch_id=None,
                    line_number=idx,
                    raw_item_name=None,
                    normalized_item_name=cleaned_name,
                    quantity=item_in.quantity,
                    unit=item_in.unit.strip().lower()[:50],
                    pack_size=(
                        Decimal(item_in.pack_size).quantize(Decimal("0.001"))
                        if item_in.pack_size is not None
                        else None
                    ),
                    unit_price=unit_price,
                    subtotal=subtotal,
                    expiration_status=item_in.expiration_status.value,
                    expiration_date=(
                        item_in.expiration_date
                        if item_in.expiration_status == ExpirationStatus.KNOWN
                        else None
                    ),
                    expiry_source=(
                        "manual" if item_in.expiration_status == ExpirationStatus.KNOWN else "none"
                    ),
                    entry_source="manual",
                    mapping_status="mapped" if matched_prod is not None else "unmapped",
                    notes=(
                        clean_display_text(item_in.notes, field_name="Item note", max_length=500)
                        if item_in.notes is not None
                        else None
                    ),
                )
            )
        self._session.flush()

        loaded = self._get_purchase_model(purchase.id)
        assert loaded is not None

        if payload.post_to_inventory:
            if not actor.has_permission(Permission.INVENTORY_MANAGE):
                raise ForbiddenError("Insufficient permissions to post purchase items to stock.")
            self._post_mapped_items_in_tx(actor, loaded, audit=self._audit)

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            action="purchase.created_manual",
            entity_type="purchase",
            entity_id=loaded.id,
            metadata={
                "purchase_number": loaded.purchase_number,
                "item_count": len(loaded.items),
                "inventory_posting_status": loaded.inventory_posting_status,
            },
        )
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise ConflictError("Duplicate purchase idempotency key or record.") from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.expire_all()

        refreshed = self._get_purchase_model(loaded.id)
        assert refreshed is not None
        return to_purchase_response(refreshed)

    def list_purchases(
        self,
        actor: AuthContext,
        *,
        status: PurchaseStatus | None = None,
        supplier_id: uuid.UUID | None = None,
        store_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> PurchaseListResponse:
        if not _has_purchase_read(actor):
            raise ForbiddenError("Insufficient permissions to view purchases.")
        scoped_store = assert_store_parameter_matches_scope(actor, store_id)
        filters = [Purchase.store_id == scoped_store]
        if status is not None:
            filters.append(Purchase.status == status.value)
        if supplier_id is not None:
            filters.append(Purchase.supplier_id == supplier_id)

        total = int(
            self._session.scalar(select(func.count()).select_from(Purchase).where(*filters)) or 0
        )
        rows = list(
            self._session.scalars(
                select(Purchase)
                .options(selectinload(Purchase.items).selectinload(PurchaseItem.batches))
                .where(*filters)
                .order_by(Purchase.created_at.desc(), Purchase.id.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return PurchaseListResponse(
            items=[to_purchase_response(row) for row in rows],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_purchase(self, actor: AuthContext, purchase_id: uuid.UUID) -> PurchaseResponse:
        if not _has_purchase_read(actor):
            raise ForbiddenError("Insufficient permissions to view purchase details.")
        purchase = self._get_purchase_model(purchase_id)
        if purchase is None:
            raise NotFoundError("Purchase record was not found.")
        assert_same_store(actor, purchase.store_id)
        return to_purchase_response(purchase)

    def post_purchase_to_inventory(
        self,
        actor: AuthContext,
        purchase_id: uuid.UUID,
        payload: PostPurchaseToInventoryRequest | None = None,
    ) -> PurchaseResponse:
        """Post mapped unposted PurchaseItem rows into inventory batches idempotently."""
        if not (
            actor.has_permission(Permission.INVENTORY_MANAGE)
            and actor.has_permission(Permission.PURCHASES_APPROVE)
        ):
            raise ForbiddenError(
                "Persetujuan akhir untuk memposting pembelian ke stok memerlukan izin Pemilik Toko."
            )
        purchase = self._get_purchase_model(purchase_id)
        if purchase is None:
            raise NotFoundError("Purchase record was not found.")
        assert_same_store(actor, purchase.store_id)
        if purchase.status != PurchaseStatus.CONFIRMED.value:
            raise ConflictError(
                "Hanya transaksi pembelian berstatus terkonfirmasi (confirmed) "
                "yang dapat menghasilkan batch stok."
            )

        self._post_mapped_items_in_tx(actor, purchase, audit=self._audit, payload=payload)
        self._audit.record_event(
            store_id=purchase.store_id,
            actor_id=actor.user_id,
            action="purchase.posted_to_inventory",
            entity_type="purchase",
            entity_id=purchase.id,
            metadata={
                "purchase_number": purchase.purchase_number,
                "inventory_posting_status": purchase.inventory_posting_status,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.expire_all()

        refreshed = self._get_purchase_model(purchase.id)
        assert refreshed is not None
        return to_purchase_response(refreshed)

    def cancel_purchase(
        self,
        actor: AuthContext,
        purchase_id: uuid.UUID,
        reason: str,
    ) -> PurchaseResponse:
        if not _has_purchase_write(actor):
            raise ForbiddenError("Insufficient permissions to cancel purchase records.")
        purchase = self._get_purchase_model(purchase_id)
        if purchase is None:
            raise NotFoundError("Purchase record was not found.")
        assert_same_store(actor, purchase.store_id)
        if purchase.status == PurchaseStatus.CANCELLED.value:
            raise ConflictError("Pembelian ini sudah dibatalkan sebelumnya.")
        if purchase.inventory_posting_status != PurchaseInventoryPostingStatus.NOT_POSTED.value:
            raise ConflictError(
                "Pembelian yang sudah masuk ke stok batch tidak dapat dibatalkan langsung; "
                "gunakan penyesuaian stok beraudit."
            )
        cleaned_reason = clean_display_text(reason, field_name="Cancel reason", max_length=500)
        now = datetime.now(UTC)
        purchase.status = PurchaseStatus.CANCELLED.value
        purchase.inventory_posting_status = PurchaseInventoryPostingStatus.CANCELLED.value
        purchase.cancelled_by = actor.user_id
        purchase.cancelled_at = now
        purchase.cancel_reason = cleaned_reason

        self._audit.record_event(
            store_id=purchase.store_id,
            actor_id=actor.user_id,
            action="purchase.cancelled",
            entity_type="purchase",
            entity_id=purchase.id,
            metadata={"purchase_number": purchase.purchase_number, "reason": cleaned_reason},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.expire_all()

        refreshed = self._get_purchase_model(purchase.id)
        assert refreshed is not None
        return to_purchase_response(refreshed)
