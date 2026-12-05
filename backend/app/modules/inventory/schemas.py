"""Pydantic v2 request/response schemas and enums for the Inventory & FEFO Engine."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.consignment.schemas import ExpirationStatus
from app.modules.inventory.policy import MAX_EXPIRY_WARNING_DAYS, MIN_EXPIRY_WARNING_DAYS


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


class AdjustmentReason(StrEnum):
    """Allowed human-initiated inventory adjustment reasons (FR-027)."""

    DAMAGED = "damaged"
    SUPPLIER_RETURN = "supplier_return"
    CUSTOMER_RETURN = "customer_return"
    EXPIRED = "expired"
    PHYSICAL_CORRECTION = "physical_correction"


def _reject_bool_or_float_int(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Quantity must be an integer, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Quantity must be a whole integer, not a float.")
    return value


class CreateStoreOwnedBatchRequest(BaseModel):
    """Create a store-owned (non-consignment) inventory batch with inbound StockMovement."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    quantity: int = Field(ge=1)
    unit_cost: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    batch_code: str | None = Field(default=None, min_length=2, max_length=64)
    batch_reference: str | None = Field(default=None, max_length=100)
    received_at: datetime | None = None
    expiration_status: ExpirationStatus
    expiry_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity_type(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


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
    notes: str | None = Field(default=None, max_length=500)


class FEFOPlanRequest(BaseModel):
    """Read-only FEFO allocation planning request (never mutates stock)."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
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
    consignment_receipt_id: uuid.UUID | None
    consignment_receipt_item_id: uuid.UUID | None
    batch_code: str
    source_type: BatchSourceType
    batch_reference: str | None
    product_name_snapshot: str
    unit_snapshot: str
    received_at: datetime
    initial_quantity: int
    remaining_quantity: int
    expiry_date: date | None
    expiration_status: ExpirationStatus
    requires_expiry_inspection: bool
    status: BatchStatus
    expiry_state: str
    days_until_expiry: int | None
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
