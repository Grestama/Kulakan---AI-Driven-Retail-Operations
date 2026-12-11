"""Pydantic v2 request/response schemas and enums for the Inventory & FEFO Engine."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.consignment.schemas import ExpirationStatus
from app.modules.inventory.policy import MAX_EXPIRY_WARNING_DAYS, MIN_EXPIRY_WARNING_DAYS


class BatchOriginClassification(StrEnum):
    """Data lineage classification separating verified inflows from legacy stock."""

    VERIFIED_PURCHASE = "verified_purchase"
    VERIFIED_CONSIGNMENT = "verified_consignment"
    MANUAL_INTAKE = "manual_intake"
    LEGACY_UNCLASSIFIED = "legacy_unclassified"


class ExpiryBucket(StrEnum):
    """6-tier FEFO priority & expiry alert classification (Phase 5 Sections F & H)."""

    EXPIRED = "expired"
    EXPIRES_TODAY = "expires_today"
    NEAR_EXPIRY = "near_expiry"
    SAFE = "safe"
    UNKNOWN_EXPIRY = "unknown_expiry"
    NOT_APPLICABLE = "not_applicable"


class BatchSourceType(StrEnum):
    """Ownership/origin separation required by PRD Section 16.3 Rule #3."""

    CONSIGNMENT = "consignment"
    STORE_OWNED = "store_owned"


class BatchStatus(StrEnum):
    """Operational lifecycle status of an InventoryBatch."""

    ACTIVE = "active"
    DEPLETED = "depleted"
    EXPIRED = "expired"
    QUARANTINED = "quarantined"
    PENDING_INSPECTION = "pending_inspection"


class StockMovementType(StrEnum):
    """Immutable StockMovement ledger event types aligned with FR-027 & PRD 16.3."""

    STOCK_IN = "stock_in"
    STOCK_OUT = "stock_out"
    SALE_DEDUCTION = "sale_deduction"
    DAMAGED = "damaged"
    SUPPLIER_RETURN = "supplier_return"
    CUSTOMER_RETURN = "customer_return"
    EXPIRED = "expired"
    PHYSICAL_CORRECTION = "physical_correction"
    RECIPE_CONSUMPTION = "recipe_consumption"
    CONSUMPTION_REVERSAL = "consumption_reversal"
    CONSUMPTION_ADJUSTMENT = "consumption_adjustment"
    KITCHEN_WASTE = "kitchen_waste"
    STOCK_OPNAME = "stock_opname"


class AdjustmentReason(StrEnum):
    """Allowed human-initiated inventory adjustment reasons (FR-027 + Phase 5)."""

    DAMAGED = "damaged"
    SUPPLIER_RETURN = "supplier_return"
    CUSTOMER_RETURN = "customer_return"
    EXPIRED = "expired"
    PHYSICAL_CORRECTION = "physical_correction"
    RECIPE_CONSUMPTION = "recipe_consumption"
    CONSUMPTION_REVERSAL = "consumption_reversal"
    CONSUMPTION_ADJUSTMENT = "consumption_adjustment"
    KITCHEN_WASTE = "kitchen_waste"
    STOCK_OPNAME = "stock_opname"
    MANUAL_IN = "manual_in"
    MANUAL_OUT = "manual_out"


def _reject_bool_or_float_int(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Quantity must be an integer, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Quantity must be a whole integer, not a float.")
    return value


def _reject_bool_or_float_dec(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Numeric monetary/factor field must not be a boolean.")
    if isinstance(value, float):
        raise ValueError("Use exact string/Decimal/integer for decimal fields, not float.")
    return value


class CreateStoreOwnedBatchRequest(BaseModel):
    """Create a store-owned (non-consignment) inventory batch with inbound StockMovement."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    supplier_id: uuid.UUID | None = None
    quantity: int = Field(ge=1)
    unit: str | None = Field(default=None, min_length=1, max_length=50)
    pack_size: Decimal | None = Field(default=None, gt=Decimal("0"))
    unit_cost: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    batch_code: str | None = Field(default=None, min_length=2, max_length=64)
    batch_reference: str | None = Field(default=None, max_length=100)
    received_at: datetime | None = None
    expiration_status: ExpirationStatus
    expiry_date: date | None = None
    expiry_source: str | None = Field(default=None, max_length=32)
    expiry_confirmed: bool | None = None
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None
    purchase_id: uuid.UUID | None = None
    purchase_item_id: uuid.UUID | None = None
    lot_sequence: int | None = Field(default=None, ge=1)
    origin_classification: BatchOriginClassification | None = None
    reference_type: str | None = Field(default=None, min_length=1, max_length=64)
    reference_id: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("quantity", "lot_sequence", mode="before")
    @classmethod
    def _validate_quantity_type(cls, value: Any) -> Any:
        if value is None:
            return None
        return _reject_bool_or_float_int(value)

    @field_validator("unit_cost", "pack_size", mode="before")
    @classmethod
    def _validate_decimal_fields(cls, value: Any) -> Any:
        return _reject_bool_or_float_dec(value)


class InventoryAdjustmentRequest(BaseModel):
    """Adjust stock on a specific batch with mandatory reason and immutable StockMovement."""

    model_config = ConfigDict(extra="forbid")

    batch_id: uuid.UUID
    adjustment_reason: AdjustmentReason
    quantity_change: int
    description: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("quantity_change", mode="before")
    @classmethod
    def _validate_quantity_change_type(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class InspectBatchExpiryRequest(BaseModel):
    """Resolve a pending-inspection batch after physical label verification."""

    model_config = ConfigDict(extra="forbid")

    expiration_status: ExpirationStatus
    expiry_date: date | None = None
    expiry_source: str | None = Field(default=None, max_length=32)
    expiry_confirmed: bool | None = None
    notes: str | None = Field(default=None, max_length=500)


class FEFOPlanRequest(BaseModel):
    """Read-only FEFO allocation planning request (never mutates stock)."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    supplier_id: uuid.UUID | None = None
    quantity: int = Field(ge=1)
    as_of_date: date | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity_type(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class FEFOConsumeRequest(BaseModel):
    """Atomic, idempotent FEFO stock consumption for payment-verified sales."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    supplier_id: uuid.UUID | None = None
    quantity: int = Field(ge=1)
    reference_type: str = Field(default="sale", min_length=1, max_length=64)
    reference_id: str = Field(min_length=1, max_length=128)
    idempotency_key: str = Field(min_length=1, max_length=128)
    payment_verified: bool
    description: str | None = Field(default=None, max_length=500)
    as_of_date: date | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity_type(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class UpdateInventorySettingsRequest(BaseModel):
    """Configure store-level expiry monitoring threshold and business timezone."""

    model_config = ConfigDict(extra="forbid")

    expiry_warning_days: int | None = Field(
        default=None,
        ge=MIN_EXPIRY_WARNING_DAYS,
        le=MAX_EXPIRY_WARNING_DAYS,
    )
    timezone: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("expiry_warning_days", mode="before")
    @classmethod
    def _validate_days_type(cls, value: Any) -> Any:
        if value is None:
            return None
        return _reject_bool_or_float_int(value)


class InventorySettingsResponse(BaseModel):
    """Store inventory & expiry monitoring configuration."""

    store_id: uuid.UUID
    timezone: str
    expiry_warning_days: int


class InventoryBatchResponse(BaseModel):
    """Detailed batch inventory record with computed expiry classification."""

    id: uuid.UUID
    store_id: uuid.UUID
    product_id: uuid.UUID
    supplier_id: uuid.UUID | None
    supplier_name: str | None = None
    consignment_receipt_id: uuid.UUID | None
    consignment_receipt_item_id: uuid.UUID | None
    purchase_id: uuid.UUID | None = None
    purchase_item_id: uuid.UUID | None = None
    purchase_number: str | None = None
    lot_sequence: int | None = None
    origin_classification: BatchOriginClassification = BatchOriginClassification.MANUAL_INTAKE
    batch_code: str
    source_type: BatchSourceType
    batch_reference: str | None
    product_name_snapshot: str
    unit_snapshot: str
    transaction_quantity: Decimal | None = None
    transaction_unit: str | None = None
    unit_conversion_factor: Decimal | None = None
    unit_cost: Decimal | None = None
    received_at: datetime
    initial_quantity: int
    remaining_quantity: int
    expiry_date: date | None
    expiration_status: ExpirationStatus
    expiry_source: str = "none"
    expiry_confirmed: bool = False
    requires_expiry_inspection: bool
    status: BatchStatus
    expiry_state: str
    days_until_expiry: int | None
    fefo_priority_bucket: ExpiryBucket
    fefo_priority_rank: int
    usage_recommendation: str
    is_allocatable: bool
    notes: str | None
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class InventoryBatchListResponse(BaseModel):
    """Paginated list of inventory batches."""

    items: list[InventoryBatchResponse]
    total: int
    offset: int
    limit: int


class StockMovementResponse(BaseModel):
    """Immutable stock movement ledger record."""

    id: uuid.UUID
    store_id: uuid.UUID
    batch_id: uuid.UUID
    product_id: uuid.UUID
    supplier_id: uuid.UUID | None
    movement_type: StockMovementType
    quantity_change: int
    quantity_before: int
    quantity_after: int
    unit_snapshot: str | None = None
    reference_type: str
    reference_id: str | None
    reason: str | None
    description: str | None
    actor_id: uuid.UUID | None
    operation_key: str | None
    idempotency_key: str | None
    created_at: datetime


class StockMovementListResponse(BaseModel):
    """Paginated list of stock movements."""

    items: list[StockMovementResponse]
    total: int
    offset: int
    limit: int


class InventoryBatchDetailResponse(InventoryBatchResponse):
    """Single batch detail including its chronological stock movements."""

    movements: list[StockMovementResponse]


class ProductStockSummaryResponse(BaseModel):
    """Aggregated stock truth calculated dynamically from InventoryBatch rows."""

    store_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    product_unit: str
    product_status: str
    total_remaining_quantity: int
    allocatable_quantity: int
    expired_quantity: int
    pending_inspection_quantity: int
    quarantined_quantity: int
    consignment_remaining_quantity: int
    store_owned_remaining_quantity: int
    active_batch_count: int
    batches: list[InventoryBatchResponse]


class FEFOAllocationLine(BaseModel):
    """Single batch slice inside a FEFO allocation plan or consumption result."""

    batch_id: uuid.UUID
    batch_code: str
    supplier_id: uuid.UUID | None
    source_type: BatchSourceType
    expiry_date: date | None
    received_at: datetime
    available_before: int
    allocated_quantity: int
    remaining_after: int


class FEFOPlanResponse(BaseModel):
    """Non-mutating FEFO allocation plan."""

    store_id: uuid.UUID
    product_id: uuid.UUID
    as_of_date: date
    requested_quantity: int
    total_available_quantity: int
    can_fulfill: bool
    shortage_quantity: int
    allocations: list[FEFOAllocationLine]


class FEFOConsumptionResponse(BaseModel):
    """Atomic, idempotent FEFO stock consumption outcome."""

    store_id: uuid.UUID
    product_id: uuid.UUID
    reference_type: str
    reference_id: str
    idempotency_key: str
    idempotent_replay: bool
    consumed_quantity: int
    allocations: list[FEFOAllocationLine]
    movements: list[StockMovementResponse]


class ExpiryMonitorResponse(BaseModel):
    """Expiry monitoring result separated cleanly from notification delivery."""

    store_id: uuid.UUID
    as_of_date: date
    threshold_days: int
    category: str
    total: int
    items: list[InventoryBatchResponse]


class ProductBatchOverviewItem(BaseModel):
    """Per-ingredient aggregate plus ordered batch breakdown (Phase 5 Section G)."""

    product_id: uuid.UUID
    product_name: str
    base_unit: str
    product_status: str
    category: str
    total_remaining_quantity: int
    allocatable_quantity: int
    expired_quantity: int
    pending_inspection_quantity: int
    quarantined_quantity: int
    legacy_unclassified_quantity: int
    active_batch_count: int
    total_batch_count: int
    earliest_expiry_date: date | None
    earliest_expiry_bucket: ExpiryBucket | None
    batches: list[InventoryBatchResponse]


class ProductStockOverviewListResponse(BaseModel):
    """Paginated per-ingredient inventory view drilling down into batches."""

    store_id: uuid.UUID
    as_of_date: date
    threshold_days: int
    items: list[ProductBatchOverviewItem]
    total: int
    offset: int
    limit: int


class ExpiryOverviewResponse(BaseModel):
    """Structured 4-bucket expiry monitoring overview (excluding 0-stock by default)."""

    store_id: uuid.UUID
    as_of_date: date
    threshold_days: int
    expired: list[InventoryBatchResponse]
    expires_today: list[InventoryBatchResponse]
    near_expiry: list[InventoryBatchResponse]
    unknown_expiry: list[InventoryBatchResponse]
    counts: dict[str, int]


class BatchReconciliationDiscrepancy(BaseModel):
    """Single batch whose remaining_quantity differs from SUM(stock_movements.quantity_change)."""

    batch_id: uuid.UUID
    batch_code: str
    product_name: str
    batch_remaining_quantity: int
    ledger_sum_quantity: int
    delta: int
    origin_classification: BatchOriginClassification


class InventoryReconciliationResponse(BaseModel):
    """Ledger consistency & origin classification report for store inventory."""

    store_id: uuid.UUID
    checked_at: datetime
    total_batches: int
    balanced_batches: int
    discrepancies: list[BatchReconciliationDiscrepancy]
    is_balanced: bool
    origin_counts: dict[str, int]
    legacy_unclassified_batches_count: int
    legacy_unclassified_units: int
    unposted_confirmed_purchase_items_count: int
