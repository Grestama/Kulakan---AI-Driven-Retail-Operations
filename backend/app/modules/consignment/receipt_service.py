"""Consignment Receipt workflow enforcing human verification, atomic confirm & inventory prep."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
    assert_supplier_ownership,
)
from app.core.security.permissions import Permission, UserRole
from app.core.security.tokens import ensure_utc
from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.consignment_receipt import ConsignmentReceipt
from app.db.models.consignment_receipt_item import ConsignmentReceiptItem
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.stock_movement import StockMovement
from app.db.models.store import Store
from app.modules.audit.service import AuditService
from app.modules.consignment.exceptions import (
    AgreementExpiredOrInactiveError,
    AgreementNotFoundError,
    DuplicateReceiptConfirmationError,
    InvalidConsignmentDataError,
    InvalidReceiptStateError,
    ReceiptImmutableError,
    ReceiptNotFoundError,
)
from app.modules.consignment.repository import ConsignmentRepository
from app.modules.consignment.schemas import (
    AgreementStatus,
    CancelReceiptRequest,
    CreateReceiptRequest,
    ExpirationStatus,
    InventoryPostingStatus,
    ReceiptItemInput,
    ReceiptItemResponse,
    ReceiptListResponse,
    ReceiptResponse,
    ReceiptStatus,
    UpdateReceiptRequest,
)
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, to_business_date
from app.modules.inventory.receiving_service import InventoryReceivingService
from app.modules.inventory.schemas import StockMovementType
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.validators import clean_display_text
from app.modules.suppliers.exceptions import SupplierInactiveError, SupplierNotFoundError
from app.shared.exceptions.base import ConflictError, ForbiddenError


class ConsignmentReceiptService:
    """Service managing digital consignment receipts and Phase 6 inventory boundary."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = ConsignmentRepository(session)
        self._audit = AuditService(session)

    def _commit_with_audit(self, *, conflict_error: Exception | None = None) -> None:
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            if conflict_error is not None:
                raise conflict_error from exc
            raise
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

    def _get_store_timezone(self, store_id: uuid.UUID) -> str:
        store = self._session.get(Store, store_id)
        return store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE

    @staticmethod
    def _to_item_response(
        item: ConsignmentReceiptItem,
        *,
        batch_remaining: int | None = None,
        damaged_qty: int | None = None,
        returned_qty: int | None = None,
    ) -> ReceiptItemResponse:
        return ReceiptItemResponse(
            id=item.id,
            receipt_id=item.receipt_id,
            product_id=item.product_id,
            line_number=item.line_number,
            quantity_received=item.quantity,
            product_name_snapshot=item.product_name_snapshot,
            unit_snapshot=item.unit_snapshot,
            batch_reference=item.batch_reference,
            expiration_date=item.expiration_date,
            expiration_status=ExpirationStatus(item.expiration_status),
            requires_expiry_inspection=item.requires_expiry_inspection,
            inventory_batch_key=item.inventory_batch_key,
            notes=item.notes,
            quantity_sold=None,
            quantity_returned=returned_qty,
            quantity_damaged=damaged_qty,
            quantity_remaining=batch_remaining,
        )

    def _to_responses(self, receipts: list[ConsignmentReceipt]) -> list[ReceiptResponse]:
        """Serialize multiple receipts with O(1) bulk batch/movement queries (no N+1)."""
        posted_ids = [
            r.id
            for r in receipts
            if r.inventory_posting_status == InventoryPostingStatus.POSTED.value and r.items
        ]
        batch_by_item: dict[uuid.UUID, InventoryBatch] = {}
        damaged_by_batch: dict[uuid.UUID, int] = {}
        returned_by_batch: dict[uuid.UUID, int] = {}

        if posted_ids:
            batches = list(
                self._session.scalars(
                    select(InventoryBatch).where(
                        InventoryBatch.consignment_receipt_id.in_(posted_ids)
                    )
                ).all()
            )
            batch_by_item = {
                b.consignment_receipt_item_id: b
                for b in batches
                if b.consignment_receipt_item_id is not None
            }
            batch_ids = [b.id for b in batches]
            if batch_ids:
                movements = list(
                    self._session.scalars(
                        select(StockMovement).where(
                            StockMovement.batch_id.in_(batch_ids),
                            StockMovement.movement_type.in_(
                                [
                                    StockMovementType.DAMAGED.value,
                                    StockMovementType.SUPPLIER_RETURN.value,
                                ]
                            ),
                        )
                    ).all()
                )
                for m in movements:
                    if m.movement_type == StockMovementType.DAMAGED.value:
                        damaged_by_batch[m.batch_id] = damaged_by_batch.get(m.batch_id, 0) + abs(
                            m.quantity_change
                        )
                    elif m.movement_type == StockMovementType.SUPPLIER_RETURN.value:
                        returned_by_batch[m.batch_id] = returned_by_batch.get(m.batch_id, 0) + abs(
                            m.quantity_change
                        )

        responses: list[ReceiptResponse] = []
        for receipt in receipts:
            is_posted = receipt.inventory_posting_status == InventoryPostingStatus.POSTED.value
            item_responses = []
            for item in receipt.items:
                batch = batch_by_item.get(item.id) if is_posted else None
                item_responses.append(
                    self._to_item_response(
                        item,
                        batch_remaining=batch.remaining_quantity if batch is not None else None,
                        damaged_qty=(
                            damaged_by_batch.get(batch.id, 0) if batch is not None else None
                        ),
                        returned_qty=(
                            returned_by_batch.get(batch.id, 0) if batch is not None else None
                        ),
                    )
                )
            metrics_status = (
                "inventory_posted_sales_and_settlement_pending_phase_7_8"
                if is_posted
                else "unavailable_pending_phase_6_inventory_pos_and_reporting"
            )
            responses.append(
                ReceiptResponse(
                    id=receipt.id,
                    store_id=receipt.store_id,
                    supplier_id=receipt.supplier_id,
                    agreement_id=receipt.agreement_id,
                    receipt_number=receipt.receipt_number,
                    received_at=receipt.received_at,
                    status=ReceiptStatus(receipt.status),
                    inventory_posting_status=InventoryPostingStatus(
                        receipt.inventory_posting_status
                    ),
                    notes=receipt.notes,
                    items=item_responses,
                    created_by=receipt.created_by,
                    updated_by=receipt.updated_by,
                    confirmed_by=receipt.confirmed_by,
                    confirmed_at=receipt.confirmed_at,
                    cancelled_by=receipt.cancelled_by,
                    cancelled_at=receipt.cancelled_at,
                    cancellation_reason=receipt.cancellation_reason,
                    created_at=receipt.created_at,
                    updated_at=receipt.updated_at,
                    downstream_metrics_status=metrics_status,
                )
            )
        return responses

    def _to_response(self, receipt: ConsignmentReceipt) -> ReceiptResponse:
        return self._to_responses([receipt])[0]

    def _generate_receipt_number(self, received_at: datetime, store_id: uuid.UUID) -> str:
        biz_date = to_business_date(received_at, self._get_store_timezone(store_id))
        return f"RCP-{biz_date:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"

    def _assert_items_not_expired_at(
        self,
        items: list[ConsignmentReceiptItem],
        received_at: datetime,
        *,
        store_id: uuid.UUID,
    ) -> None:
        receipt_date = to_business_date(received_at, self._get_store_timezone(store_id))
        for item in items:
            if item.expiration_date is not None and item.expiration_date < receipt_date:
                raise InvalidConsignmentDataError(
                    f"expiration_date for '{item.product_name_snapshot}' precedes the "
                    "receiving date."
                )

    def _validate_supplier_and_agreement(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID,
        agreement_id: uuid.UUID,
        received_at: datetime,
    ) -> ConsignmentAgreement:
        supplier = self._repo.get_supplier_by_id(supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Supplier was not found.")
        assert_same_store(actor, supplier.store_id)
        if supplier.cooperation_status != "active":
            raise SupplierInactiveError(
                "Inactive or suspended suppliers cannot be used for consignment receipts."
            )

        agreement = self._repo.get_agreement_by_id(agreement_id)
        if agreement is None:
            raise AgreementNotFoundError("Consignment agreement was not found.")
        assert_same_store(actor, agreement.store_id)

        if agreement.store_id != store_id or agreement.supplier_id != supplier.id:
            raise InvalidConsignmentDataError(
                "Consignment agreement does not belong to the specified supplier and store."
            )
        if agreement.status != AgreementStatus.ACTIVE.value:
            raise AgreementExpiredOrInactiveError(
                "Consignment receipt requires an active, approved consignment agreement."
            )

        receipt_date = to_business_date(received_at, self._get_store_timezone(store_id))
        if receipt_date < agreement.effective_from:
            raise AgreementExpiredOrInactiveError(
                "Receipt date precedes the consignment agreement effective_from date."
            )
        if agreement.effective_until is not None and receipt_date > agreement.effective_until:
            raise AgreementExpiredOrInactiveError(
                "Consignment agreement has expired for the specified receipt date."
            )
        if ensure_utc(received_at) > datetime.now(UTC) + timedelta(hours=24):
            raise InvalidConsignmentDataError(
                "Receiving date cannot be in the future; receipts record goods already received."
            )
        return agreement

    def _validate_and_build_items(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID,
        received_at: datetime,
        raw_items: list[ReceiptItemInput],
    ) -> list[ConsignmentReceiptItem]:
        if not raw_items:
            raise InvalidConsignmentDataError("Consignment receipt must contain at least one item.")

        receipt_date = to_business_date(received_at, self._get_store_timezone(store_id))
        seen_lines: set[tuple[uuid.UUID, str | None]] = set()
        product_ids = list({item.product_id for item in raw_items})
        products_map = self._repo.get_products_by_ids(product_ids)
        links_map = self._repo.get_supplier_product_links(supplier_id, product_ids)

        built_items: list[ConsignmentReceiptItem] = []
        for idx, item in enumerate(raw_items, start=1):
            if isinstance(item.quantity, bool) or item.quantity <= 0:
                raise InvalidConsignmentDataError(
                    "Receipt item quantity must be a positive integer."
                )

            product = products_map.get(item.product_id)
            if product is None:
                raise ProductNotFoundError(f"Catalog product '{item.product_id}' was not found.")
            if product.store_id != store_id:
                raise ForbiddenError("Product does not belong to the authorized store.")
            assert_same_store(actor, product.store_id)
            if product.status != "active":
                raise ConflictError(
                    f"Inactive product '{product.name}' cannot be received in new receipts."
                )

            link = links_map.get(item.product_id)
            if link is None or link.relationship_status != "active":
                raise ConflictError(
                    f"Product '{product.name}' has no active supplier-product relationship "
                    "with this supplier."
                )

            batch_key = (
                item.batch_reference.strip().lower() if item.batch_reference is not None else None
            )
            line_key = (item.product_id, batch_key)
            if line_key in seen_lines:
                raise InvalidConsignmentDataError(
                    f"Duplicate receipt line for product '{product.name}' and batch reference. "
                    "Merge quantities or use a distinct batch reference."
                )
            seen_lines.add(line_key)

            if (
                item.expiration_status == ExpirationStatus.KNOWN
                and item.expiration_date is not None
                and item.expiration_date < receipt_date
            ):
                raise InvalidConsignmentDataError(
                    f"expiration_date for '{product.name}' precedes the receiving date; "
                    "expired goods cannot be received as sellable consignment."
                )

            if item.expiration_status == ExpirationStatus.KNOWN:
                if item.expiration_date is None:
                    raise InvalidConsignmentDataError(
                        "expiration_date is required when expiration_status is 'known'."
                    )
            elif item.expiration_date is not None:
                raise InvalidConsignmentDataError(
                    "expiration_date must be omitted when expiration_status is "
                    "'unknown_needs_inspection' or 'not_applicable'."
                )

            batch_ref = (
                clean_display_text(
                    item.batch_reference,
                    field_name="Batch reference",
                    max_length=100,
                )
                if item.batch_reference is not None
                else None
            )
            notes = (
                clean_display_text(item.notes, field_name="Item notes", max_length=500)
                if item.notes is not None
                else None
            )

            built_items.append(
                ConsignmentReceiptItem(
                    product_id=product.id,
                    line_number=idx,
                    quantity=item.quantity,
                    product_name_snapshot=product.name,
                    unit_snapshot=product.unit,
                    batch_reference=batch_ref,
                    expiration_date=item.expiration_date,
                    expiration_status=item.expiration_status.value,
                    requires_expiry_inspection=(
                        item.expiration_status == ExpirationStatus.UNKNOWN_NEEDS_INSPECTION
                    ),
                    notes=notes,
                )
            )
        return built_items

    def create_receipt(
        self,
        actor: AuthContext,
        payload: CreateReceiptRequest,
        *,
        commit: bool = True,
        audit: AuditService | None = None,
    ) -> ReceiptResponse:
        """Create a draft ConsignmentReceipt with validated items (no auto-confirmation)."""
        if not actor.has_permission(Permission.CONSIGNMENT_CREATE):
            raise ForbiddenError("Insufficient permissions to create consignment receipts.")
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        received_at = ensure_utc(payload.received_at) if payload.received_at else datetime.now(UTC)

        self._validate_supplier_and_agreement(
            actor,
            store_id=store_id,
            supplier_id=payload.supplier_id,
            agreement_id=payload.agreement_id,
            received_at=received_at,
        )
        items = self._validate_and_build_items(
            actor,
            store_id=store_id,
            supplier_id=payload.supplier_id,
            received_at=received_at,
            raw_items=payload.items,
        )
        cleaned_notes = (
            clean_display_text(payload.notes, field_name="Notes", max_length=1000)
            if payload.notes is not None
            else None
        )

        # Retry up to 3 times if concurrent receipt_number collision ever occurs.
        receipt: ConsignmentReceipt | None = None
        for attempt in range(3):
            candidate_number = self._generate_receipt_number(received_at, store_id)
            receipt = ConsignmentReceipt(
                store_id=store_id,
                supplier_id=payload.supplier_id,
                agreement_id=payload.agreement_id,
                receipt_number=candidate_number,
                received_at=received_at,
                status=ReceiptStatus.DRAFT.value,
                inventory_posting_status=InventoryPostingStatus.NOT_APPLICABLE.value,
                notes=cleaned_notes,
                created_by=actor.user_id,
                updated_by=actor.user_id,
                items=items,
            )
            self._session.add(receipt)
            try:
                if commit:
                    self._session.flush()
                else:
                    with self._session.begin_nested():
                        self._session.flush()
                break
            except IntegrityError as exc:
                if commit:
                    self._session.rollback()
                if attempt == 2:
                    raise ConflictError(
                        "Failed to allocate a unique receipt number. Please retry."
                    ) from exc

        assert receipt is not None
        audit_target = audit or self._audit
        audit_target.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            action="consignment_receipt.created",
            entity_type="consignment_receipt",
            entity_id=receipt.id,
            metadata={
                "supplier_id": str(receipt.supplier_id),
                "agreement_id": str(receipt.agreement_id),
                "receipt_number": receipt.receipt_number,
                "status": receipt.status,
                "item_count": len(items),
            },
        )
        if commit:
            self._commit_with_audit()
        loaded = self._repo.get_receipt_by_id(receipt.id)
        assert loaded is not None
        return self._to_response(loaded)

    def list_receipts(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        supplier_id_filter: uuid.UUID | None = None,
        agreement_id_filter: uuid.UUID | None = None,
        status: ReceiptStatus | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> ReceiptListResponse:
        """List consignment receipts strictly scoped to store or own confirmed supplier records."""
        if actor.role == UserRole.SUPPLIER:
            if actor.supplier_id is None or actor.store_id is None:
                raise ForbiddenError(
                    "Supplier account is not linked to an active supplier profile."
                )
            if supplier_id_filter is not None and supplier_id_filter != actor.supplier_id:
                raise ForbiddenError(
                    "Cannot access consignment receipts belonging to another supplier."
                )
            if store_id_filter is not None and store_id_filter != actor.store_id:
                raise ForbiddenError("Client-supplied store_id does not match authorized store.")
            if status is not None and status != ReceiptStatus.CONFIRMED:
                raise ForbiddenError("Supplier portal accounts may only view confirmed receipts.")
            effective_store_id = actor.store_id
            effective_supplier_id: uuid.UUID | None = actor.supplier_id
            effective_status: ReceiptStatus | None = ReceiptStatus.CONFIRMED
        else:
            if not actor.has_permission(Permission.CONSIGNMENT_READ):
                raise ForbiddenError("Insufficient permissions to view consignment receipts.")
            effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
            effective_supplier_id = supplier_id_filter
            effective_status = status

        items, total = self._repo.list_receipts(
            store_id=effective_store_id,
            supplier_id=effective_supplier_id,
            agreement_id=agreement_id_filter,
            status=effective_status,
            offset=offset,
            limit=limit,
        )
        return ReceiptListResponse(
            items=self._to_responses(items),
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_receipt(
        self,
        actor: AuthContext,
        receipt_id: uuid.UUID,
    ) -> ReceiptResponse:
        """Retrieve a digital consignment receipt enforcing store or linked supplier ownership."""
        receipt = self._repo.get_receipt_by_id(receipt_id)
        if receipt is None:
            raise ReceiptNotFoundError("Consignment receipt was not found.")

        if actor.role == UserRole.SUPPLIER:
            assert_supplier_ownership(actor, resource_supplier_id=receipt.supplier_id)
            if receipt.status != ReceiptStatus.CONFIRMED.value:
                raise ForbiddenError("Supplier accounts may only view confirmed receipts.")
            return self._to_response(receipt)

        if not actor.has_permission(Permission.CONSIGNMENT_READ):
            raise ForbiddenError("Insufficient permissions to view consignment receipts.")
        assert_same_store(actor, receipt.store_id)
        return self._to_response(receipt)

    def update_receipt(
        self,
        actor: AuthContext,
        receipt_id: uuid.UUID,
        payload: UpdateReceiptRequest,
    ) -> ReceiptResponse:
        """Modify a draft receipt; strictly rejects edits after confirmation or cancellation."""
        if not actor.has_permission(Permission.CONSIGNMENT_CREATE):
            raise ForbiddenError("Insufficient permissions to modify consignment receipts.")
        receipt = self._repo.get_receipt_by_id(receipt_id)
        if receipt is None:
            raise ReceiptNotFoundError("Consignment receipt was not found.")
        assert_same_store(actor, receipt.store_id)

        if receipt.status != ReceiptStatus.DRAFT.value:
            raise ReceiptImmutableError(
                f"Receipt in '{receipt.status}' status cannot be edited via draft update."
            )

        fields_set = payload.model_fields_set
        for req_field, label in (
            ("agreement_id", "Agreement ID"),
            ("received_at", "Received timestamp"),
            ("items", "Receipt items"),
        ):
            if req_field in fields_set and getattr(payload, req_field) is None:
                raise InvalidConsignmentDataError(f"{label} cannot be null.")

        target_agreement_id = (
            payload.agreement_id
            if ("agreement_id" in fields_set and payload.agreement_id is not None)
            else receipt.agreement_id
        )
        target_received_at = (
            ensure_utc(payload.received_at)
            if ("received_at" in fields_set and payload.received_at is not None)
            else ensure_utc(receipt.received_at)
        )

        self._validate_supplier_and_agreement(
            actor,
            store_id=receipt.store_id,
            supplier_id=receipt.supplier_id,
            agreement_id=target_agreement_id,
            received_at=target_received_at,
        )

        receipt.agreement_id = target_agreement_id
        receipt.received_at = target_received_at

        if "notes" in fields_set:
            receipt.notes = (
                clean_display_text(payload.notes, field_name="Notes", max_length=1000)
                if payload.notes is not None
                else None
            )

        if "items" in fields_set and payload.items is not None:
            new_items = self._validate_and_build_items(
                actor,
                store_id=receipt.store_id,
                supplier_id=receipt.supplier_id,
                received_at=target_received_at,
                raw_items=payload.items,
            )
            receipt.items.clear()
            self._session.flush()
            receipt.items.extend(new_items)
        else:
            self._assert_items_not_expired_at(
                receipt.items,
                target_received_at,
                store_id=receipt.store_id,
            )

        receipt.updated_by = actor.user_id
        self._audit.record_event(
            store_id=receipt.store_id,
            actor_id=actor.user_id,
            action="consignment_receipt.updated",
            entity_type="consignment_receipt",
            entity_id=receipt.id,
            metadata={
                "supplier_id": str(receipt.supplier_id),
                "receipt_number": receipt.receipt_number,
                "changed_fields": sorted(fields_set),
                "item_count": len(receipt.items),
            },
        )
        self._commit_with_audit()
        loaded = self._repo.get_receipt_by_id(receipt.id)
        assert loaded is not None
        return self._to_response(loaded)

    def confirm_receipt(
        self,
        actor: AuthContext,
        receipt_id: uuid.UUID,
    ) -> ReceiptResponse:
        """Atomically verify & confirm a draft receipt, preparing Phase 6 batch keys."""
        if not actor.has_permission(Permission.CONSIGNMENT_CONFIRM):
            raise ForbiddenError("Insufficient permissions to confirm consignment receipts.")
        receipt = self._repo.get_receipt_by_id(receipt_id)
        if receipt is None:
            raise ReceiptNotFoundError("Consignment receipt was not found.")
        assert_same_store(actor, receipt.store_id)

        if receipt.status == ReceiptStatus.CONFIRMED.value:
            raise DuplicateReceiptConfirmationError(
                "Consignment receipt has already been confirmed."
            )
        if receipt.status != ReceiptStatus.DRAFT.value:
            raise InvalidReceiptStateError(
                f"Cannot confirm a consignment receipt in '{receipt.status}' status."
            )
        if not receipt.items:
            raise InvalidConsignmentDataError("Cannot confirm an empty consignment receipt.")

        self._validate_supplier_and_agreement(
            actor,
            store_id=receipt.store_id,
            supplier_id=receipt.supplier_id,
            agreement_id=receipt.agreement_id,
            received_at=receipt.received_at,
        )

        # Re-verify every product & link status prior to atomic confirmation.
        product_ids = list({item.product_id for item in receipt.items})
        products_map = self._repo.get_products_by_ids(product_ids)
        links_map = self._repo.get_supplier_product_links(receipt.supplier_id, product_ids)
        for item in receipt.items:
            product = products_map.get(item.product_id)
            if product is None or product.status != "active":
                raise ConflictError(
                    f"Product '{item.product_name_snapshot}' is no longer active for confirmation."
                )
            link = links_map.get(item.product_id)
            if link is None or link.relationship_status != "active":
                raise ConflictError(
                    f"Supplier link for '{item.product_name_snapshot}' is inactive or missing."
                )
        self._assert_items_not_expired_at(
            list(receipt.items),
            receipt.received_at,
            store_id=receipt.store_id,
        )

        now = datetime.now(UTC)
        try:
            # Atomic compare-and-set transition prevents duplicate concurrent confirmations.
            update_stmt = (
                update(ConsignmentReceipt)
                .where(
                    ConsignmentReceipt.id == receipt.id,
                    ConsignmentReceipt.status == ReceiptStatus.DRAFT.value,
                )
                .values(
                    status=ReceiptStatus.CONFIRMED.value,
                    inventory_posting_status=InventoryPostingStatus.PENDING_INVENTORY.value,
                    confirmed_by=actor.user_id,
                    confirmed_at=now,
                    updated_by=actor.user_id,
                )
            )
            result = self._session.execute(update_stmt)
            if result.rowcount != 1:
                self._session.rollback()
                self._audit.discard_pending_events()
                raise DuplicateReceiptConfirmationError(
                    "Consignment receipt is no longer in draft status."
                )

            receipt.status = ReceiptStatus.CONFIRMED.value
            receipt.confirmed_by = actor.user_id
            receipt.confirmed_at = now
            for item in receipt.items:
                if item.inventory_batch_key is None:
                    item.inventory_batch_key = f"RCP:{receipt.id}:ITEM:{item.id}"

            # Phase 6.2 atomic batch receiving integration inside the exact same DB transaction.
            created_batches = InventoryReceivingService(self._session).post_confirmed_receipt_in_tx(
                actor,
                receipt,
                audit=self._audit,
            )

            self._audit.record_event(
                store_id=receipt.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="consignment_receipt.confirmed",
                entity_type="consignment_receipt",
                entity_id=receipt.id,
                previous_value={"status": ReceiptStatus.DRAFT.value},
                new_value={
                    "status": receipt.status,
                    "supplier_id": str(receipt.supplier_id),
                    "receipt_number": receipt.receipt_number,
                    "total_quantity": sum(item.quantity for item in receipt.items),
                    "batch_count": len(created_batches),
                },
                metadata={
                    "supplier_id": str(receipt.supplier_id),
                    "agreement_id": str(receipt.agreement_id),
                    "receipt_number": receipt.receipt_number,
                    "item_count": len(receipt.items),
                    "total_quantity": sum(item.quantity for item in receipt.items),
                    "batch_count": len(created_batches),
                    "inventory_posting_status": receipt.inventory_posting_status,
                },
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        self._session.expire(receipt)
        loaded = self._repo.get_receipt_by_id(receipt.id)
        assert loaded is not None
        return self._to_response(loaded)

    def cancel_receipt(
        self,
        actor: AuthContext,
        receipt_id: uuid.UUID,
        payload: CancelReceiptRequest,
    ) -> ReceiptResponse:
        """Explicitly cancel a draft or unposted confirmed receipt without deleting history."""
        if not actor.has_permission(Permission.CONSIGNMENT_MANAGE):
            raise ForbiddenError("Insufficient permissions to cancel consignment receipts.")
        receipt = self._repo.get_receipt_by_id(receipt_id)
        if receipt is None:
            raise ReceiptNotFoundError("Consignment receipt was not found.")
        assert_same_store(actor, receipt.store_id)

        if receipt.status == ReceiptStatus.CANCELLED.value:
            raise InvalidReceiptStateError("Consignment receipt is already cancelled.")
        if receipt.inventory_posting_status == InventoryPostingStatus.POSTED.value:
            raise InvalidReceiptStateError(
                "Receipts already posted to Inventory cannot be cancelled directly."
            )

        reason = clean_display_text(payload.reason, field_name="Reason", max_length=500)
        now = datetime.now(UTC)
        previous_status = receipt.status

        receipt.status = ReceiptStatus.CANCELLED.value
        receipt.inventory_posting_status = InventoryPostingStatus.NOT_APPLICABLE.value
        receipt.cancelled_by = actor.user_id
        receipt.cancelled_at = now
        receipt.cancellation_reason = reason
        receipt.updated_by = actor.user_id

        self._audit.record_event(
            store_id=receipt.store_id,
            actor_id=actor.user_id,
            action="consignment_receipt.cancelled",
            entity_type="consignment_receipt",
            entity_id=receipt.id,
            metadata={
                "supplier_id": str(receipt.supplier_id),
                "receipt_number": receipt.receipt_number,
                "previous_status": previous_status,
                "new_status": receipt.status,
                "reason": reason,
            },
        )
        self._commit_with_audit()
        loaded = self._repo.get_receipt_by_id(receipt.id)
        assert loaded is not None
        return self._to_response(loaded)
