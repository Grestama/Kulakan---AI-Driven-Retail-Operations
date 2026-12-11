"""Inventory adjustment service (FR-027) enforcing atomic StockMovement traceability."""

import uuid

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.stock_movement import StockMovement
from app.modules.audit.service import AuditService
from app.modules.inventory.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidInventoryDataError,
    InvalidInventoryStateError,
    InventoryBatchNotFoundError,
)
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    DEFAULT_EXPIRY_WARNING_DAYS,
    get_business_today,
    is_expiry_past,
)
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import (
    AdjustmentReason,
    BatchSourceType,
    BatchStatus,
    InventoryAdjustmentRequest,
    StockMovementResponse,
    StockMovementType,
)
from app.modules.inventory.serializers import to_movement_response
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError

_REASON_TO_MOVEMENT: dict[AdjustmentReason, StockMovementType] = {
    AdjustmentReason.DAMAGED: StockMovementType.DAMAGED,
    AdjustmentReason.SUPPLIER_RETURN: StockMovementType.SUPPLIER_RETURN,
    AdjustmentReason.CUSTOMER_RETURN: StockMovementType.CUSTOMER_RETURN,
    AdjustmentReason.EXPIRED: StockMovementType.EXPIRED,
    AdjustmentReason.PHYSICAL_CORRECTION: StockMovementType.PHYSICAL_CORRECTION,
    AdjustmentReason.MANUAL_IN: StockMovementType.STOCK_IN,
    AdjustmentReason.MANUAL_OUT: StockMovementType.STOCK_OUT,
}


class InventoryAdjustmentService:
    """Applies validated stock adjustments with mandatory append-only StockMovements."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = InventoryRepository(session)
        self._audit = AuditService(session)

    def _get_store_tz(self, store_id: uuid.UUID) -> tuple[str, int]:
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

    def adjust_stock(
        self,
        actor: AuthContext,
        payload: InventoryAdjustmentRequest,
    ) -> StockMovementResponse:
        """Atomically adjust remaining_quantity on a single batch and append StockMovement."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to perform inventory adjustments.")

        if payload.quantity_change == 0:
            raise InvalidInventoryDataError("quantity_change must be non-zero.")

        batch = self._repo.get_batch_by_id(payload.batch_id, for_update=True)
        if batch is None:
            raise InventoryBatchNotFoundError("Inventory batch was not found.")
        assert_same_store(actor, batch.store_id)

        reason = payload.adjustment_reason
        movement_type = _REASON_TO_MOVEMENT[reason]
        delta = payload.quantity_change

        # Idempotent replay handling
        idem_key: str | None = None
        if payload.idempotency_key is not None:
            cleaned = payload.idempotency_key.strip()
            if not cleaned:
                raise InvalidInventoryDataError("idempotency_key cannot be blank whitespace.")
            idem_key = f"adj:{cleaned}"
            existing = self._repo.get_movement_by_idempotency_key(batch.store_id, idem_key)
            if existing is not None:
                if (
                    existing.batch_id != batch.id
                    or existing.movement_type != movement_type.value
                    or existing.quantity_change != delta
                ):
                    raise IdempotencyConflictError(
                        "idempotency_key was already used for a different adjustment."
                    )
                return to_movement_response(existing)

        # Enforce directional business rules per adjustment reason (FR-027 + INV-POL-005)
        if (
            reason
            in {
                AdjustmentReason.DAMAGED,
                AdjustmentReason.SUPPLIER_RETURN,
                AdjustmentReason.EXPIRED,
                AdjustmentReason.MANUAL_OUT,
            }
            and delta >= 0
        ):
            raise InvalidInventoryDataError(
                f"Adjustment reason '{reason.value}' must deduct stock (negative quantity_change)."
            )
        if reason in {AdjustmentReason.CUSTOMER_RETURN, AdjustmentReason.MANUAL_IN} and delta <= 0:
            raise InvalidInventoryDataError(
                f"Adjustment reason '{reason.value}' must add stock (positive quantity_change)."
            )
        if reason in {AdjustmentReason.MANUAL_IN, AdjustmentReason.MANUAL_OUT} and (
            payload.description is None or len(payload.description.strip()) < 3
        ):
            raise InvalidInventoryDataError(
                "Alasan/keterangan penyesuaian minimal 3 karakter wajib diisi untuk "
                "penyesuaian manual."
            )
        if (
            reason == AdjustmentReason.SUPPLIER_RETURN
            and batch.source_type != BatchSourceType.CONSIGNMENT.value
        ):
            raise InvalidInventoryStateError(
                "Supplier returns apply only to consignment batches linked to a supplier."
            )

        tz_name, _warning_days = self._get_store_tz(batch.store_id)
        today = get_business_today(tz_name)
        if reason in {AdjustmentReason.CUSTOMER_RETURN, AdjustmentReason.MANUAL_IN} and (
            batch.status in {BatchStatus.EXPIRED.value, BatchStatus.QUARANTINED.value}
            or is_expiry_past(batch.expiry_date, today)
        ):
            raise InvalidInventoryStateError("Cannot restock into an expired or quarantined batch.")

        qty_before = batch.remaining_quantity
        qty_after = qty_before + delta
        if qty_after < 0:
            raise InsufficientStockError(
                f"Adjustment of {delta} exceeds remaining batch quantity ({qty_before})."
            )

        # Determine resulting batch status cleanly
        new_status = batch.status
        if reason == AdjustmentReason.EXPIRED and qty_after == 0:
            new_status = BatchStatus.EXPIRED.value
        elif qty_after == 0:
            if batch.status not in {BatchStatus.EXPIRED.value, BatchStatus.QUARANTINED.value}:
                new_status = BatchStatus.DEPLETED.value
        elif batch.status == BatchStatus.DEPLETED.value and not is_expiry_past(
            batch.expiry_date, today
        ):
            new_status = (
                BatchStatus.PENDING_INSPECTION.value
                if batch.requires_expiry_inspection
                else BatchStatus.ACTIVE.value
            )

        # Atomic guarded UPDATE prevents concurrent negative balances on both PG & SQLite
        where_clauses = [
            InventoryBatch.id == batch.id,
            InventoryBatch.remaining_quantity == qty_before,
        ]
        if delta < 0:
            where_clauses.append(InventoryBatch.remaining_quantity >= abs(delta))

        update_stmt = (
            update(InventoryBatch)
            .where(*where_clauses)
            .values(
                remaining_quantity=InventoryBatch.remaining_quantity + delta,
                status=new_status,
                updated_by=actor.user_id,
            )
        )
        result = self._session.execute(update_stmt)
        if result.rowcount != 1:
            self._session.rollback()
            raise InsufficientStockError(
                "Batch stock was modified concurrently. Please retry the adjustment."
            )

        cleaned_desc = (
            clean_display_text(payload.description, field_name="Description", max_length=500)
            if payload.description is not None
            else None
        )
        movement = StockMovement(
            store_id=batch.store_id,
            batch_id=batch.id,
            product_id=batch.product_id,
            supplier_id=batch.supplier_id,
            movement_type=movement_type.value,
            quantity_change=delta,
            quantity_before=qty_before,
            quantity_after=qty_after,
            unit_snapshot=batch.unit_snapshot,
            reference_type="inventory_adjustment",
            reference_id=str(batch.id),
            reason=reason.value,
            description=cleaned_desc,
            actor_id=actor.user_id,
            operation_key=idem_key,
            idempotency_key=idem_key,
        )
        self._session.add(movement)
        self._session.flush()

        self._audit.record_event(
            store_id=batch.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="inventory_adjustment.recorded",
            entity_type="inventory_batch",
            entity_id=batch.id,
            previous_value={
                "remaining_quantity": qty_before,
                "status": batch.status,
            },
            new_value={
                "remaining_quantity": qty_after,
                "status": new_status,
                "quantity_change": delta,
                "reason": reason.value,
            },
            metadata={
                "movement_id": str(movement.id),
                "batch_code": batch.batch_code,
                "product_id": str(batch.product_id),
                "supplier_id": str(batch.supplier_id) if batch.supplier_id else None,
                "movement_type": movement.movement_type,
                "reason": reason.value,
                "quantity_change": delta,
                "quantity_before": qty_before,
                "quantity_after": qty_after,
                "new_status": new_status,
            },
        )
        self._commit_with_audit(
            conflict_error=IdempotencyConflictError(
                "Duplicate adjustment idempotency key detected."
            )
        )
        return to_movement_response(movement)
