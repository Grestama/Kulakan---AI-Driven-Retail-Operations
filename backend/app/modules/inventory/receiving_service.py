"""Batch receiving service integrating Phase 5 ConsignmentReceipt & store-owned intake."""

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc
from app.db.models.consignment_receipt import ConsignmentReceipt
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.stock_movement import StockMovement
from app.db.models.supplier import Supplier
from app.modules.audit.service import AuditService
from app.modules.consignment.exceptions import ReceiptNotFoundError
from app.modules.consignment.schemas import (
    ExpirationStatus,
    InventoryPostingStatus,
    ReceiptStatus,
)
from app.modules.inventory.exceptions import (
    DuplicateBatchError,
    IdempotencyConflictError,
    InvalidInventoryDataError,
    InvalidInventoryStateError,
    InventoryBatchNotFoundError,
)
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    DEFAULT_EXPIRY_WARNING_DAYS,
    get_business_today,
    is_expiry_past,
    to_business_date,
)
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import (
    BatchOriginClassification,
    BatchSourceType,
    BatchStatus,
    CreateStoreOwnedBatchRequest,
    InspectBatchExpiryRequest,
    InventoryBatchResponse,
    StockMovementType,
)
from app.modules.inventory.serializers import to_batch_response
from app.modules.inventory.units import convert_to_base_unit
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ConflictError, ForbiddenError

_BATCH_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._-]{1,62}$")


def _normalize_batch_code(raw_code: str) -> str:
    cleaned = raw_code.strip().upper()
    if not _BATCH_CODE_PATTERN.fullmatch(cleaned):
        raise InvalidInventoryDataError(
            "Batch code must be 2-63 characters using A-Z, 0-9, '.', '_', or '-'."
        )
    return cleaned


def _generate_batch_code(received_at: datetime, tz_name: str) -> str:
    biz_date = to_business_date(received_at, tz_name)
    return f"BTH-{biz_date:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def _validate_expiry_pair(
    *,
    expiration_status: ExpirationStatus,
    expiry_date: date | None,
    reference_date: date,
    allow_past_expiry: bool = False,
) -> None:
    if expiration_status == ExpirationStatus.KNOWN:
        if expiry_date is None:
            raise InvalidInventoryDataError(
                "expiry_date is required when expiration_status is 'known'."
            )
        if not allow_past_expiry and is_expiry_past(expiry_date, reference_date):
            raise InvalidInventoryDataError(
                "expiry_date precedes the receiving date; expired goods cannot enter active stock."
            )
    elif expiry_date is not None:
        raise InvalidInventoryDataError(
            "expiry_date must be omitted when expiration_status is "
            "'unknown_needs_inspection' or 'not_applicable'."
        )


class InventoryReceivingService:
    """Posts confirmed consignment receipts and store-owned intakes into InventoryBatch."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = InventoryRepository(session)
        self._audit = AuditService(session)

    def _get_store_policy_values(self, store_id: uuid.UUID) -> tuple[str, int]:
        store = self._repo.get_store_by_id(store_id)
        if store is None:
            return DEFAULT_BUSINESS_TIMEZONE, DEFAULT_EXPIRY_WARNING_DAYS
        return store.timezone, store.expiry_warning_days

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

    def post_confirmed_receipt_in_tx(
        self,
        actor: AuthContext,
        receipt: ConsignmentReceipt,
        *,
        audit: AuditService,
    ) -> list[InventoryBatch]:
        """Atomically create InventoryBatch + inbound StockMovement inside an active TX.

        Strictly idempotent per ConsignmentReceiptItem: never creates duplicate batches or
        duplicate inbound movements if invoked repeatedly for an already-posted receipt.
        """
        if receipt.status != ReceiptStatus.CONFIRMED.value:
            raise InvalidInventoryStateError(
                "Inventory batches can only be created from confirmed consignment receipts."
            )

        tz_name, _warning_days = self._get_store_policy_values(receipt.store_id)
        created_or_existing: list[InventoryBatch] = []

        for item in receipt.items:
            existing = self._repo.get_batch_by_receipt_item_id(item.id)
            if existing is not None:
                created_or_existing.append(existing)
                continue

            if item.quantity <= 0:
                raise InvalidInventoryDataError("Confirmed receipt item quantity must be positive.")

            batch_key = item.inventory_batch_key or f"RCP:{receipt.id}:ITEM:{item.id}"
            item.inventory_batch_key = batch_key

            initial_status = (
                BatchStatus.PENDING_INSPECTION.value
                if item.requires_expiry_inspection
                else BatchStatus.ACTIVE.value
            )

            batch = InventoryBatch(
                store_id=receipt.store_id,
                product_id=item.product_id,
                supplier_id=receipt.supplier_id,
                consignment_receipt_id=receipt.id,
                consignment_receipt_item_id=item.id,
                batch_code=_generate_batch_code(receipt.received_at, tz_name),
                source_batch_key=batch_key,
                source_type=BatchSourceType.CONSIGNMENT.value,
                origin_classification=BatchOriginClassification.VERIFIED_CONSIGNMENT.value,
                batch_reference=item.batch_reference,
                product_name_snapshot=item.product_name_snapshot,
                unit_snapshot=item.unit_snapshot,
                transaction_quantity=Decimal(item.quantity),
                transaction_unit=item.unit_snapshot,
                unit_conversion_factor=Decimal("1"),
                received_at=ensure_utc(receipt.received_at),
                initial_quantity=item.quantity,
                remaining_quantity=item.quantity,
                expiry_date=item.expiration_date,
                expiration_status=item.expiration_status,
                requires_expiry_inspection=item.requires_expiry_inspection,
                status=initial_status,
                notes=item.notes,
                created_by=actor.user_id,
                updated_by=actor.user_id,
            )
            self._session.add(batch)
            self._session.flush()

            movement = StockMovement(
                store_id=receipt.store_id,
                batch_id=batch.id,
                product_id=item.product_id,
                supplier_id=receipt.supplier_id,
                movement_type=StockMovementType.STOCK_IN.value,
                quantity_change=item.quantity,
                quantity_before=0,
                quantity_after=item.quantity,
                unit_snapshot=item.unit_snapshot,
                reference_type="consignment_receipt",
                reference_id=str(receipt.id),
                reason="consignment_receipt_confirmed",
                description=(
                    f"Inbound stock from consignment receipt {receipt.receipt_number} "
                    f"(line {item.line_number})"
                ),
                actor_id=actor.user_id,
                operation_key=f"receipt_post:{receipt.id}",
                idempotency_key=f"receipt_in:{item.id}",
            )
            self._session.add(movement)
            self._session.flush()

            audit.record_event(
                store_id=receipt.store_id,
                actor_id=actor.user_id,
                action="inventory_batch.created",
                entity_type="inventory_batch",
                entity_id=batch.id,
                metadata={
                    "batch_code": batch.batch_code,
                    "product_id": str(batch.product_id),
                    "supplier_id": str(batch.supplier_id),
                    "consignment_receipt_id": str(receipt.id),
                    "consignment_receipt_item_id": str(item.id),
                    "source_type": batch.source_type,
                    "initial_quantity": batch.initial_quantity,
                    "expiry_date": batch.expiry_date.isoformat() if batch.expiry_date else None,
                    "expiration_status": batch.expiration_status,
                    "status": batch.status,
                },
            )
            created_or_existing.append(batch)

        receipt.inventory_posting_status = InventoryPostingStatus.POSTED.value
        receipt.updated_by = actor.user_id
        return created_or_existing

    def post_confirmed_receipt(
        self,
        actor: AuthContext,
        receipt_id: uuid.UUID,
    ) -> list[InventoryBatchResponse]:
        """Idempotently post an already-confirmed consignment receipt into InventoryBatch."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to post consignment receipts to stock.")

        stmt = (
            select(ConsignmentReceipt)
            .options(selectinload(ConsignmentReceipt.items))
            .where(ConsignmentReceipt.id == receipt_id)
        )
        receipt = self._session.scalars(stmt).first()
        if receipt is None:
            raise ReceiptNotFoundError("Consignment receipt was not found.")
        assert_same_store(actor, receipt.store_id)

        if receipt.status != ReceiptStatus.CONFIRMED.value:
            raise InvalidInventoryStateError(
                "Only confirmed consignment receipts can be posted to inventory."
            )

        batches = self.post_confirmed_receipt_in_tx(actor, receipt, audit=self._audit)
        self._commit_with_audit(
            conflict_error=DuplicateBatchError(
                "Inventory batch already exists for this consignment receipt item."
            )
        )
        tz_name, warning_days = self._get_store_policy_values(receipt.store_id)
        today = get_business_today(tz_name)
        return [
            to_batch_response(batch, reference_date=today, threshold_days=warning_days)
            for batch in batches
        ]

    def create_store_owned_batch(
        self,
        actor: AuthContext,
        payload: CreateStoreOwnedBatchRequest,
        *,
        commit: bool = True,
        audit: AuditService | None = None,
    ) -> InventoryBatchResponse:
        """Record a non-consignment (store-owned) batch with inbound StockMovement."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to create inventory batches.")
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        tz_name, warning_days = self._get_store_policy_values(store_id)

        product = self._repo.get_product_by_id(payload.product_id)
        if product is None:
            raise ProductNotFoundError("Product was not found.")
        assert_same_store(actor, product.store_id)
        if product.status != "active":
            raise ConflictError("Inactive products cannot receive new inventory batches.")

        conv = convert_to_base_unit(
            payload.quantity,
            payload.unit,
            product.unit,
            unit_cost=payload.unit_cost,
            pack_size=payload.pack_size,
        )

        # Idempotent replay check when caller supplies an idempotency_key.
        source_key: str | None = None
        if payload.idempotency_key is not None:
            cleaned_idem = payload.idempotency_key.strip()
            if not cleaned_idem:
                raise InvalidInventoryDataError("idempotency_key cannot be blank whitespace.")
            source_key = f"store_in:{store_id}:{cleaned_idem}"
            existing = self._repo.get_batch_by_source_key(source_key)
            if existing is not None:
                expected_code = (
                    _normalize_batch_code(payload.batch_code)
                    if payload.batch_code is not None
                    else None
                )
                if (
                    existing.product_id != payload.product_id
                    or existing.initial_quantity != conv.base_quantity
                    or existing.expiration_status != payload.expiration_status.value
                    or existing.expiry_date != payload.expiry_date
                    or (expected_code is not None and existing.batch_code != expected_code)
                ):
                    raise IdempotencyConflictError(
                        "idempotency_key was already used for a different batch payload."
                    )
                today = get_business_today(tz_name)
                return to_batch_response(
                    existing,
                    reference_date=today,
                    threshold_days=warning_days,
                )

        resolved_supplier_id: uuid.UUID | None = None
        if payload.supplier_id is not None:
            supplier = self._session.get(Supplier, payload.supplier_id)
            if supplier is None:
                raise InvalidInventoryDataError("Selected supplier was not found.")
            assert_same_store(actor, supplier.store_id)
            resolved_supplier_id = supplier.id

        received_at = ensure_utc(payload.received_at) if payload.received_at else datetime.now(UTC)
        if received_at > datetime.now(UTC) + timedelta(hours=24):
            raise InvalidInventoryDataError("Receiving date cannot be in the future.")

        receiving_biz_date = to_business_date(received_at, tz_name)
        _validate_expiry_pair(
            expiration_status=payload.expiration_status,
            expiry_date=payload.expiry_date,
            reference_date=receiving_biz_date,
        )

        if payload.batch_code is not None:
            batch_code = _normalize_batch_code(payload.batch_code)
            if self._repo.get_batch_by_code(store_id, batch_code) is not None:
                raise DuplicateBatchError(
                    f"Batch code '{batch_code}' already exists in this store."
                )
        else:
            batch_code = _generate_batch_code(received_at, tz_name)

        batch_reference = (
            clean_display_text(
                payload.batch_reference, field_name="Batch reference", max_length=100
            )
            if payload.batch_reference is not None
            else None
        )
        notes = (
            clean_display_text(payload.notes, field_name="Notes", max_length=500)
            if payload.notes is not None
            else None
        )

        requires_inspection = payload.expiration_status == ExpirationStatus.UNKNOWN_NEEDS_INSPECTION
        initial_status = (
            BatchStatus.PENDING_INSPECTION.value
            if requires_inspection
            else BatchStatus.ACTIVE.value
        )

        origin_class = (
            payload.origin_classification.value
            if payload.origin_classification is not None
            else (
                BatchOriginClassification.VERIFIED_PURCHASE.value
                if payload.purchase_id is not None
                else BatchOriginClassification.MANUAL_INTAKE.value
            )
        )
        batch = InventoryBatch(
            store_id=store_id,
            product_id=product.id,
            supplier_id=resolved_supplier_id,
            consignment_receipt_id=None,
            consignment_receipt_item_id=None,
            purchase_id=payload.purchase_id,
            purchase_item_id=payload.purchase_item_id,
            lot_sequence=payload.lot_sequence,
            origin_classification=origin_class,
            batch_code=batch_code,
            source_batch_key=source_key,
            source_type=BatchSourceType.STORE_OWNED.value,
            batch_reference=batch_reference,
            product_name_snapshot=product.name,
            unit_snapshot=product.unit,
            transaction_quantity=conv.source_quantity,
            transaction_unit=conv.source_unit,
            unit_conversion_factor=conv.conversion_factor,
            received_at=received_at,
            initial_quantity=conv.base_quantity,
            remaining_quantity=conv.base_quantity,
            unit_cost=conv.base_unit_cost,
            expiry_date=payload.expiry_date,
            expiration_status=payload.expiration_status.value,
            expiry_source=(
                payload.expiry_source
                if payload.expiry_source is not None
                else ("manual" if payload.expiration_status == ExpirationStatus.KNOWN else "none")
            ),
            expiry_confirmed=(
                payload.expiry_confirmed
                if payload.expiry_confirmed is not None
                else (
                    payload.expiration_status == ExpirationStatus.KNOWN
                    and (payload.expiry_source or "manual") != "default_shelf_life_estimated"
                )
            ),
            requires_expiry_inspection=requires_inspection,
            status=initial_status,
            notes=notes,
            created_by=actor.user_id,
            updated_by=actor.user_id,
        )
        self._session.add(batch)
        try:
            if commit:
                self._session.flush()
            else:
                with self._session.begin_nested():
                    self._session.flush()
        except IntegrityError as exc:
            if commit:
                self._session.rollback()
                self._audit.discard_pending_events()
            raise DuplicateBatchError(
                "A batch with the same batch_code or idempotency key already exists."
            ) from exc

        mv_ref_type = payload.reference_type or (
            "purchase_receipt" if payload.purchase_id is not None else "manual_intake"
        )
        mv_ref_id = payload.reference_id or (
            str(payload.purchase_id) if payload.purchase_id is not None else str(batch.id)
        )
        movement = StockMovement(
            store_id=store_id,
            batch_id=batch.id,
            product_id=product.id,
            supplier_id=resolved_supplier_id,
            movement_type=StockMovementType.STOCK_IN.value,
            quantity_change=conv.base_quantity,
            quantity_before=0,
            quantity_after=conv.base_quantity,
            unit_snapshot=product.unit,
            reference_type=mv_ref_type,
            reference_id=mv_ref_id,
            reason="purchase_confirmed" if payload.purchase_id else "store_owned_intake",
            description=notes or f"Store-owned batch intake {batch.batch_code}",
            actor_id=actor.user_id,
            operation_key=source_key,
            idempotency_key=f"batch_in:{batch.id}" if source_key is None else source_key,
        )
        self._session.add(movement)
        self._session.flush()

        audit_target = audit or self._audit
        audit_target.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            action="inventory_batch.created",
            entity_type="inventory_batch",
            entity_id=batch.id,
            metadata={
                "batch_code": batch.batch_code,
                "product_id": str(batch.product_id),
                "source_type": batch.source_type,
                "initial_quantity": batch.initial_quantity,
                "expiry_date": batch.expiry_date.isoformat() if batch.expiry_date else None,
                "expiration_status": batch.expiration_status,
                "status": batch.status,
            },
        )
        if commit:
            self._commit_with_audit(
                conflict_error=DuplicateBatchError(
                    "A batch with the same batch_code or idempotency key already exists."
                )
            )
        today = get_business_today(tz_name)
        return to_batch_response(batch, reference_date=today, threshold_days=warning_days)

    def inspect_batch_expiry(
        self,
        actor: AuthContext,
        batch_id: uuid.UUID,
        payload: InspectBatchExpiryRequest,
    ) -> InventoryBatchResponse:
        """Complete physical inspection of a pending_inspection batch without guessing dates."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to update batch expiry inspection.")

        batch = self._repo.get_batch_by_id(batch_id, for_update=True)
        if batch is None:
            raise InventoryBatchNotFoundError("Inventory batch was not found.")
        assert_same_store(actor, batch.store_id)

        if payload.expiration_status == ExpirationStatus.UNKNOWN_NEEDS_INSPECTION:
            raise InvalidInventoryDataError(
                "Inspection must resolve expiration_status to 'known' or 'not_applicable'."
            )

        tz_name, warning_days = self._get_store_policy_values(batch.store_id)
        today = get_business_today(tz_name)
        _validate_expiry_pair(
            expiration_status=payload.expiration_status,
            expiry_date=payload.expiry_date,
            reference_date=today,
            allow_past_expiry=True,
        )

        previous_status = batch.status
        batch.expiration_status = payload.expiration_status.value
        batch.expiry_date = payload.expiry_date
        batch.expiry_source = (
            "manual" if payload.expiration_status == ExpirationStatus.KNOWN else "none"
        )
        batch.expiry_confirmed = payload.expiration_status == ExpirationStatus.KNOWN
        batch.requires_expiry_inspection = False
        if payload.notes is not None:
            batch.notes = clean_display_text(payload.notes, field_name="Notes", max_length=500)

        if batch.remaining_quantity == 0:
            batch.status = BatchStatus.DEPLETED.value
        elif is_expiry_past(batch.expiry_date, today):
            batch.status = BatchStatus.EXPIRED.value
        elif batch.status == BatchStatus.PENDING_INSPECTION.value:
            batch.status = BatchStatus.ACTIVE.value

        batch.updated_by = actor.user_id

        self._audit.record_event(
            store_id=batch.store_id,
            actor_id=actor.user_id,
            action="inventory_batch.expiry_inspected",
            entity_type="inventory_batch",
            entity_id=batch.id,
            metadata={
                "batch_code": batch.batch_code,
                "previous_status": previous_status,
                "new_status": batch.status,
                "expiration_status": batch.expiration_status,
                "expiry_date": batch.expiry_date.isoformat() if batch.expiry_date else None,
            },
        )
        self._commit_with_audit()
        return to_batch_response(batch, reference_date=today, threshold_days=warning_days)
