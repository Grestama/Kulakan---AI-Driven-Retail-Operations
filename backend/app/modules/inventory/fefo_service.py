"""FEFO (First Expired, First Out) allocation planning and atomic stock consumption."""

import uuid

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.stock_movement import StockMovement
from app.modules.audit.service import AuditService
from app.modules.inventory.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidInventoryDataError,
    PaymentNotVerifiedError,
)
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, get_business_today
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import (
    BatchSourceType,
    BatchStatus,
    FEFOAllocationLine,
    FEFOConsumeRequest,
    FEFOConsumptionResponse,
    FEFOPlanRequest,
    FEFOPlanResponse,
    StockMovementType,
)
from app.modules.inventory.serializers import to_movement_response
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError


def _compute_fefo_slices(
    batches: list[InventoryBatch],
    requested_quantity: int,
) -> tuple[list[tuple[InventoryBatch, int]], int, int]:
    """Deterministically slice requested_quantity across already FEFO-ordered batches."""
    remaining_needed = requested_quantity
    total_available = 0
    chosen: list[tuple[InventoryBatch, int]] = []

    for batch in batches:
        avail = batch.remaining_quantity
        if avail <= 0:
            continue
        total_available += avail
        if remaining_needed > 0:
            take = min(avail, remaining_needed)
            chosen.append((batch, take))
            remaining_needed -= take

    return chosen, total_available, remaining_needed


class FEFOAllocationService:
    """Implements FR-026 FEFO planning (read-only) and atomic idempotent stock deduction."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = InventoryRepository(session)
        self._audit = AuditService(session)

    def _resolve_store_tz(self, store_id: uuid.UUID) -> str:
        store = self._repo.get_store_by_id(store_id)
        return store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE

    def plan_allocation(
        self,
        actor: AuthContext,
        payload: FEFOPlanRequest,
    ) -> FEFOPlanResponse:
        """Compute a deterministic FEFO allocation plan without mutating any batch."""
        if not (
            actor.has_permission(Permission.INVENTORY_READ)
            or actor.has_permission(Permission.SALES_CREATE)
        ):
            raise ForbiddenError("Insufficient permissions to plan FEFO stock allocation.")

        store_id = assert_store_parameter_matches_scope(actor, None)
        product = self._repo.get_product_by_id(payload.product_id)
        if product is None:
            raise ProductNotFoundError("Product was not found.")
        assert_same_store(actor, product.store_id)

        as_of_date = payload.as_of_date or get_business_today(self._resolve_store_tz(store_id))
        candidates = self._repo.list_fefo_candidates(
            store_id=store_id,
            product_id=product.id,
            reference_date=as_of_date,
            for_update=False,
        )

        chosen, total_available, shortage = _compute_fefo_slices(candidates, payload.quantity)
        lines = [
            FEFOAllocationLine(
                batch_id=batch.id,
                batch_code=batch.batch_code,
                supplier_id=batch.supplier_id,
                source_type=BatchSourceType(batch.source_type),
                expiry_date=batch.expiry_date,
                received_at=batch.received_at,
                available_before=batch.remaining_quantity,
                allocated_quantity=take,
                remaining_after=batch.remaining_quantity - take,
            )
            for batch, take in chosen
        ]
        return FEFOPlanResponse(
            store_id=store_id,
            product_id=product.id,
            as_of_date=as_of_date,
            requested_quantity=payload.quantity,
            total_available_quantity=total_available,
            can_fulfill=(shortage == 0),
            shortage_quantity=shortage,
            allocations=lines,
        )

    def consume_allocation(
        self,
        actor: AuthContext,
        payload: FEFOConsumeRequest,
    ) -> FEFOConsumptionResponse:
        """Atomically deduct stock using FEFO order with strict idempotency & payment gate."""
        if not (
            actor.has_permission(Permission.INVENTORY_MANAGE)
            or actor.has_permission(Permission.SALES_CREATE)
        ):
            raise ForbiddenError("Insufficient permissions to consume inventory via FEFO.")

        if not payload.payment_verified:
            raise PaymentNotVerifiedError(
                "Final FEFO stock deduction requires verified payment status."
            )

        store_id = assert_store_parameter_matches_scope(actor, None)
        op_key = payload.idempotency_key.strip()
        ref_id = payload.reference_id.strip()
        ref_type = payload.reference_type.strip()
        if not op_key or not ref_id or not ref_type:
            raise InvalidInventoryDataError(
                "idempotency_key, reference_id, and reference_type must be non-empty."
            )

        product = self._repo.get_product_by_id(payload.product_id)
        if product is None:
            raise ProductNotFoundError("Product was not found.")
        assert_same_store(actor, product.store_id)

        # Idempotent replay detection (FR-038: repeated requests never deduct stock twice)
        existing_movements = self._repo.list_movements_by_operation_key(store_id, op_key)
        if existing_movements:
            recorded_product_ids = {m.product_id for m in existing_movements}
            recorded_total = sum(-m.quantity_change for m in existing_movements)
            recorded_ref_ids = {m.reference_id for m in existing_movements}
            recorded_ref_types = {m.reference_type for m in existing_movements}
            recorded_types = {m.movement_type for m in existing_movements}
            if (
                recorded_product_ids != {product.id}
                or recorded_total != payload.quantity
                or recorded_ref_ids != {ref_id}
                or recorded_ref_types != {ref_type}
                or recorded_types != {StockMovementType.SALE_DEDUCTION.value}
            ):
                raise IdempotencyConflictError(
                    "idempotency_key was already consumed for a different FEFO request."
                )
            replay_lines = [
                FEFOAllocationLine(
                    batch_id=m.batch_id,
                    batch_code=m.batch.batch_code,
                    supplier_id=m.supplier_id,
                    source_type=BatchSourceType(m.batch.source_type),
                    expiry_date=m.batch.expiry_date,
                    received_at=m.batch.received_at,
                    available_before=m.quantity_before,
                    allocated_quantity=-m.quantity_change,
                    remaining_after=m.quantity_after,
                )
                for m in existing_movements
            ]
            return FEFOConsumptionResponse(
                store_id=store_id,
                product_id=product.id,
                reference_type=existing_movements[0].reference_type,
                reference_id=ref_id,
                idempotency_key=op_key,
                idempotent_replay=True,
                consumed_quantity=recorded_total,
                allocations=replay_lines,
                movements=[to_movement_response(m) for m in existing_movements],
            )

        as_of_date = payload.as_of_date or get_business_today(self._resolve_store_tz(store_id))
        candidates = self._repo.list_fefo_candidates(
            store_id=store_id,
            product_id=product.id,
            reference_date=as_of_date,
            for_update=True,
        )
        chosen, total_available, shortage = _compute_fefo_slices(candidates, payload.quantity)
        if shortage > 0:
            raise InsufficientStockError(
                f"Insufficient allocatable stock for '{product.name}': "
                f"requested {payload.quantity}, available {total_available}."
            )

        cleaned_desc = (
            clean_display_text(payload.description, field_name="Description", max_length=500)
            if payload.description is not None
            else f"FEFO stock deduction for {ref_type}:{ref_id}"
        )

        created_movements: list[StockMovement] = []
        allocation_lines: list[FEFOAllocationLine] = []
        try:
            for batch, take in chosen:
                qty_before = batch.remaining_quantity
                qty_after = qty_before - take
                new_status = BatchStatus.DEPLETED.value if qty_after == 0 else batch.status

                # Guarded atomic UPDATE guarantees zero overselling even without FOR UPDATE.
                update_stmt = (
                    update(InventoryBatch)
                    .where(
                        InventoryBatch.id == batch.id,
                        InventoryBatch.status == BatchStatus.ACTIVE.value,
                        InventoryBatch.remaining_quantity == qty_before,
                        InventoryBatch.remaining_quantity >= take,
                    )
                    .values(
                        remaining_quantity=InventoryBatch.remaining_quantity - take,
                        status=new_status,
                        updated_by=actor.user_id,
                    )
                )
                result = self._session.execute(update_stmt)
                if result.rowcount != 1:
                    raise InsufficientStockError(
                        "Concurrent stock change prevented FEFO allocation. Please retry."
                    )

                movement = StockMovement(
                    store_id=store_id,
                    batch_id=batch.id,
                    product_id=product.id,
                    supplier_id=batch.supplier_id,
                    movement_type=StockMovementType.SALE_DEDUCTION.value,
                    quantity_change=-take,
                    quantity_before=qty_before,
                    quantity_after=qty_after,
                    unit_snapshot=batch.unit_snapshot,
                    reference_type=ref_type,
                    reference_id=ref_id,
                    reason="fefo_sale_allocation",
                    description=cleaned_desc,
                    actor_id=actor.user_id,
                    operation_key=op_key,
                    idempotency_key=f"fefo:{op_key}:batch:{batch.id}",
                )
                self._session.add(movement)
                self._session.flush()
                created_movements.append(movement)
                allocation_lines.append(
                    FEFOAllocationLine(
                        batch_id=batch.id,
                        batch_code=batch.batch_code,
                        supplier_id=batch.supplier_id,
                        source_type=BatchSourceType(batch.source_type),
                        expiry_date=batch.expiry_date,
                        received_at=batch.received_at,
                        available_before=qty_before,
                        allocated_quantity=take,
                        remaining_after=qty_after,
                    )
                )

            self._audit.record_event(
                store_id=store_id,
                actor_id=actor.user_id,
                action="inventory_fefo.consumed",
                entity_type="product",
                entity_id=product.id,
                metadata={
                    "reference_type": ref_type,
                    "reference_id": ref_id,
                    "operation_key": op_key,
                    "consumed_quantity": payload.quantity,
                    "batch_count": len(created_movements),
                    "allocations": [
                        {"batch_id": str(line.batch_id), "quantity": line.allocated_quantity}
                        for line in allocation_lines
                    ],
                },
            )
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise IdempotencyConflictError(
                "Duplicate FEFO consumption idempotency key conflict."
            ) from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        return FEFOConsumptionResponse(
            store_id=store_id,
            product_id=product.id,
            reference_type=ref_type,
            reference_id=ref_id,
            idempotency_key=op_key,
            idempotent_replay=False,
            consumed_quantity=payload.quantity,
            allocations=allocation_lines,
            movements=[to_movement_response(m) for m in created_movements],
        )
