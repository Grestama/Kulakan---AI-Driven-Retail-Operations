"""Shared pure DTO mappers for InventoryBatch and StockMovement responses."""

from datetime import date

from sqlalchemy import inspect as sa_inspect

from app.db.models.inventory_batch import InventoryBatch
from app.db.models.stock_movement import StockMovement
from app.modules.consignment.schemas import ExpirationStatus
from app.modules.inventory.policy import (
    DEFAULT_EXPIRY_WARNING_DAYS,
    classify_expiry_state,
    classify_fefo_priority,
    is_batch_allocatable_for_sale,
)
from app.modules.inventory.schemas import (
    BatchOriginClassification,
    BatchSourceType,
    BatchStatus,
    ExpiryBucket,
    InventoryBatchDetailResponse,
    InventoryBatchResponse,
    StockMovementResponse,
    StockMovementType,
)


def to_movement_response(movement: StockMovement) -> StockMovementResponse:
    """Serialize a StockMovement ORM entity into its API schema."""
    return StockMovementResponse(
        id=movement.id,
        store_id=movement.store_id,
        batch_id=movement.batch_id,
        product_id=movement.product_id,
        supplier_id=movement.supplier_id,
        movement_type=StockMovementType(movement.movement_type),
        quantity_change=movement.quantity_change,
        quantity_before=movement.quantity_before,
        quantity_after=movement.quantity_after,
        unit_snapshot=movement.unit_snapshot,
        reference_type=movement.reference_type,
        reference_id=movement.reference_id,
        reason=movement.reason,
        description=movement.description,
        actor_id=movement.actor_id,
        operation_key=movement.operation_key,
        idempotency_key=movement.idempotency_key,
        created_at=movement.created_at,
    )


def to_batch_response(
    batch: InventoryBatch,
    *,
    reference_date: date,
    threshold_days: int = DEFAULT_EXPIRY_WARNING_DAYS,
) -> InventoryBatchResponse:
    """Serialize an InventoryBatch with deterministic expiry state and allocatability."""
    expiry_state, days_until_expiry = classify_expiry_state(
        expiry_date=batch.expiry_date,
        expiration_status=batch.expiration_status,
        reference_date=reference_date,
        threshold_days=threshold_days,
    )
    allocatable = is_batch_allocatable_for_sale(
        batch_status=batch.status,
        remaining_quantity=batch.remaining_quantity,
        expiry_date=batch.expiry_date,
        requires_expiry_inspection=batch.requires_expiry_inspection,
        reference_date=reference_date,
    )
    fefo_bucket, fefo_rank, usage_rec = classify_fefo_priority(
        expiry_date=batch.expiry_date,
        expiration_status=batch.expiration_status,
        batch_status=batch.status,
        reference_date=reference_date,
        threshold_days=threshold_days,
    )
    unloaded = sa_inspect(batch).unloaded
    purchase_number = (
        batch.purchase.purchase_number
        if "purchase" not in unloaded and batch.purchase is not None
        else None
    )
    supplier_name = (
        batch.supplier.name if "supplier" not in unloaded and batch.supplier is not None else None
    )
    origin_val = getattr(batch, "origin_classification", None) or "manual_intake"
    return InventoryBatchResponse(
        id=batch.id,
        store_id=batch.store_id,
        product_id=batch.product_id,
        supplier_id=batch.supplier_id,
        supplier_name=supplier_name,
        consignment_receipt_id=batch.consignment_receipt_id,
        consignment_receipt_item_id=batch.consignment_receipt_item_id,
        purchase_id=batch.purchase_id,
        purchase_item_id=batch.purchase_item_id,
        purchase_number=purchase_number,
        lot_sequence=batch.lot_sequence,
        origin_classification=BatchOriginClassification(origin_val),
        batch_code=batch.batch_code,
        source_type=BatchSourceType(batch.source_type),
        batch_reference=batch.batch_reference,
        product_name_snapshot=batch.product_name_snapshot,
        unit_snapshot=batch.unit_snapshot,
        transaction_quantity=batch.transaction_quantity,
        transaction_unit=batch.transaction_unit,
        unit_conversion_factor=batch.unit_conversion_factor,
        unit_cost=batch.unit_cost,
        received_at=batch.received_at,
        initial_quantity=batch.initial_quantity,
        remaining_quantity=batch.remaining_quantity,
        expiry_date=batch.expiry_date,
        expiration_status=ExpirationStatus(batch.expiration_status),
        expiry_source=getattr(batch, "expiry_source", None) or "none",
        expiry_confirmed=bool(getattr(batch, "expiry_confirmed", False)),
        requires_expiry_inspection=batch.requires_expiry_inspection,
        status=BatchStatus(batch.status),
        expiry_state=expiry_state,
        days_until_expiry=days_until_expiry,
        fefo_priority_bucket=ExpiryBucket(fefo_bucket),
        fefo_priority_rank=fefo_rank,
        usage_recommendation=usage_rec,
        is_allocatable=allocatable,
        notes=batch.notes,
        created_by=batch.created_by,
        updated_by=batch.updated_by,
        created_at=batch.created_at,
        updated_at=batch.updated_at,
    )


def to_batch_detail_response(
    batch: InventoryBatch,
    *,
    reference_date: date,
    threshold_days: int = DEFAULT_EXPIRY_WARNING_DAYS,
) -> InventoryBatchDetailResponse:
    """Serialize an InventoryBatch together with its ordered StockMovements."""
    base = to_batch_response(
        batch,
        reference_date=reference_date,
        threshold_days=threshold_days,
    )
    return InventoryBatchDetailResponse(
        **base.model_dump(),
        movements=[to_movement_response(m) for m in batch.movements],
    )
