"""Pydantic v2 schemas & enums for Phase 6 Recipes, Consumption, Waste, and EOD Opname."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.dashboard.enums import DashboardPeriodPreset


def _reject_bool_or_float_int(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Kuantitas bulat harus berupa integer, bukan boolean.")
    if isinstance(value, float):
        raise ValueError("Kuantitas bulat harus berupa integer, bukan float.")
    return value


def _reject_bool_or_float_dec(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Nilai numerik tidak boleh berupa boolean.")
    if isinstance(value, float):
        raise ValueError("Gunakan angka bulat atau string desimal eksak (bukan float).")
    return value


class RecipeStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"


class MenuRecipeOverviewStatus(StrEnum):
    ACTIVE = "active"
    DRAFT_INCOMPLETE = "draft_incomplete"
    RECIPE_NOT_CONFIGURED = "recipe_not_configured"
    ARCHIVED = "archived"


class SaleConsumptionStatus(StrEnum):
    COMPLETED = "completed"
    PENDING = "pending"
    REQUIRES_REVIEW = "requires_review"
    PARTIALLY_REVERSED = "partially_reversed"
    REVERSED = "reversed"
    NOT_APPLICABLE = "not_applicable"


class SaleConsumptionLineStatus(StrEnum):
    COMPLETED = "completed"
    PENDING_INSUFFICIENT_STOCK = "pending_insufficient_stock"
    REQUIRES_REVIEW = "requires_review"
    RECIPE_NOT_CONFIGURED = "recipe_not_configured"
    MANUALLY_RESOLVED = "manually_resolved"
    PARTIALLY_REVERSED = "partially_reversed"
    REVERSED = "reversed"


class AllocationSource(StrEnum):
    FEFO_AUTO = "fefo_auto"
    MANUAL_RETRY = "manual_retry"
    MANUAL_ADJUSTMENT = "manual_adjustment"


class ReversalType(StrEnum):
    CANCELLATION = "cancellation"
    REFUND = "refund"
    PARTIAL_REFUND = "partial_refund"


class WasteCategory(StrEnum):
    DAMAGED = "damaged"
    EXPIRED = "expired"
    CONTAMINATED = "contaminated"
    PREP_LOSS = "prep_loss"
    COOKING_ERROR = "cooking_error"
    UNUSED = "unused"
    OTHER = "other"


class WasteAllocationStatus(StrEnum):
    ALLOCATED = "allocated"
    UNIDENTIFIED_ALLOCATION = "unidentified_allocation"


class StockCountStatus(StrEnum):
    DRAFT = "draft"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    CANCELLED = "cancelled"


# ---------------------------------------------------------------------------
# Recipe Schemas
# ---------------------------------------------------------------------------


class RecipeIngredientInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ingredient_product_id: uuid.UUID
    quantity: Decimal = Field(gt=Decimal("0"))
    unit: str = Field(min_length=1, max_length=50)
    pack_size: Decimal | None = Field(default=None, gt=Decimal("0"))
    preparation_notes: str | None = Field(default=None, max_length=500)

    @field_validator("quantity", "pack_size", mode="before")
    @classmethod
    def _val_dec(cls, value: Any) -> Any:
        return _reject_bool_or_float_dec(value)


class CreateRecipeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    menu_product_id: uuid.UUID
    output_quantity: Decimal = Field(default=Decimal("1.000"), gt=Decimal("0"))
    output_unit: str = Field(default="porsi", min_length=1, max_length=50)
    effective_from: datetime | None = None
    change_note: str | None = Field(default=None, max_length=500)
    activate_immediately: bool = False
    ingredients: list[RecipeIngredientInput] = Field(default_factory=list, max_length=100)
    store_id: uuid.UUID | None = None

    @field_validator("output_quantity", mode="before")
    @classmethod
    def _val_out_qty(cls, value: Any) -> Any:
        return _reject_bool_or_float_dec(value)


class UpdateDraftRecipeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    output_unit: str | None = Field(default=None, min_length=1, max_length=50)
    effective_from: datetime | None = None
    change_note: str | None = Field(default=None, max_length=500)
    ingredients: list[RecipeIngredientInput] | None = Field(default=None, max_length=100)

    @field_validator("output_quantity", mode="before")
    @classmethod
    def _val_out_qty(cls, value: Any) -> Any:
        return _reject_bool_or_float_dec(value)


class CreateRecipeVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    output_quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    output_unit: str | None = Field(default=None, min_length=1, max_length=50)
    effective_from: datetime | None = None
    change_note: str | None = Field(default=None, max_length=500)
    activate_immediately: bool = False
    ingredients: list[RecipeIngredientInput] | None = Field(default=None, max_length=100)

    @field_validator("output_quantity", mode="before")
    @classmethod
    def _val_out_qty(cls, value: Any) -> Any:
        return _reject_bool_or_float_dec(value)


class ActivateRecipeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_from: datetime | None = None
    change_note: str | None = Field(default=None, max_length=500)


class ArchiveRecipeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)


class RecipeIngredientResponse(BaseModel):
    id: uuid.UUID
    recipe_id: uuid.UUID
    ingredient_product_id: uuid.UUID
    ingredient_name: str
    ingredient_base_unit: str
    ingredient_status: str
    line_number: int
    quantity: Decimal
    unit: str
    pack_size: Decimal | None = None
    conversion_factor: Decimal | None = None
    is_unit_compatible: bool
    unit_warning: str | None = None
    is_fractional_per_single_output: bool = False
    preparation_notes: str | None = None


class RecipeResponse(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    menu_product_id: uuid.UUID
    menu_name: str
    menu_catalog_type: str
    menu_unit: str
    recipe_version: int
    output_quantity: Decimal
    output_unit: str
    effective_from: datetime
    effective_until: datetime | None
    status: RecipeStatus
    change_note: str | None
    is_complete: bool
    validation_errors: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)
    ingredients: list[RecipeIngredientResponse]
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None
    activated_by: uuid.UUID | None
    activated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RecipeValidationResponse(BaseModel):
    recipe_id: uuid.UUID
    is_valid: bool
    is_complete: bool
    errors: list[str]
    warnings: list[str]
    recipe: RecipeResponse


class RecipeListResponse(BaseModel):
    items: list[RecipeResponse]
    total: int
    offset: int
    limit: int


class MenuRecipeStatusItem(BaseModel):
    menu_product_id: uuid.UUID
    menu_name: str
    category: str
    catalog_type: str
    product_status: str
    recipe_status: MenuRecipeOverviewStatus
    active_recipe_id: uuid.UUID | None = None
    active_version: int | None = None
    draft_recipe_id: uuid.UUID | None = None
    ingredient_count: int = 0
    total_versions: int = 0
    is_ready_for_consumption: bool = False
    warnings: list[str] = Field(default_factory=list)


class MenuRecipeOverviewResponse(BaseModel):
    items: list[MenuRecipeStatusItem]
    total: int
    configured_active_count: int
    unconfigured_count: int
    incomplete_draft_count: int


# ---------------------------------------------------------------------------
# Consumption & Reversal Schemas
# ---------------------------------------------------------------------------


class SaleConsumptionAllocationResponse(BaseModel):
    id: uuid.UUID
    batch_id: uuid.UUID
    batch_code_snapshot: str
    expiry_date_snapshot: date | None
    unit_cost_snapshot: Decimal | None
    movement_id: uuid.UUID
    allocated_quantity_base: int
    reversed_quantity_base: int
    remaining_reversible_base: int
    allocation_source: AllocationSource
    created_at: datetime


class SaleConsumptionLineResponse(BaseModel):
    id: uuid.UUID
    sale_item_id: uuid.UUID
    menu_product_id: uuid.UUID
    menu_name_snapshot: str
    menu_quantity_sold: int
    recipe_id: uuid.UUID | None
    recipe_version_snapshot: int | None
    recipe_output_quantity_snapshot: Decimal | None
    ingredient_product_id: uuid.UUID | None
    ingredient_name_snapshot: str | None
    recipe_quantity_per_output: Decimal | None
    recipe_unit: str | None
    conversion_factor: Decimal | None
    base_unit: str | None
    required_quantity_recipe_unit: Decimal | None
    required_quantity_base_decimal: Decimal | None
    required_quantity_base_int: int | None
    deducted_quantity_base: int
    reversed_quantity_base: int
    available_quantity_snapshot: int
    shortage_quantity_base: int
    status: SaleConsumptionLineStatus
    issue_code: str | None
    issue_message: str | None
    resolution_note: str | None
    resolved_by: uuid.UUID | None
    resolved_at: datetime | None
    allocations: list[SaleConsumptionAllocationResponse] = Field(default_factory=list)


class SaleConsumptionResponse(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    sale_id: uuid.UUID
    transaction_number: str | None = None
    sale_status: str | None = None
    ingredient_deduction_status: str | None = None
    refund_status: str | None = None
    status: SaleConsumptionStatus
    idempotency_key: str
    idempotent_replay: bool = False
    sale_transaction_date: datetime
    total_items_evaluated: int
    total_ingredient_lines: int
    completed_lines_count: int
    pending_lines_count: int
    review_lines_count: int
    notes: str | None
    processed_by: uuid.UUID | None
    processed_at: datetime | None
    lines: list[SaleConsumptionLineResponse]
    created_at: datetime
    updated_at: datetime


class SaleConsumptionListResponse(BaseModel):
    items: list[SaleConsumptionResponse]
    total: int
    offset: int
    limit: int


class ConsumptionPreviewBatchSlice(BaseModel):
    batch_id: uuid.UUID
    batch_code: str
    expiry_date: date | None
    allocated_quantity_base: int


class ConsumptionPreviewLine(BaseModel):
    sale_item_id: uuid.UUID
    menu_product_id: uuid.UUID
    menu_name: str
    menu_quantity_sold: int
    recipe_id: uuid.UUID | None = None
    recipe_version: int | None = None
    ingredient_product_id: uuid.UUID | None = None
    ingredient_name: str | None = None
    required_quantity_recipe_unit: Decimal | None = None
    recipe_unit: str | None = None
    required_quantity_base_decimal: Decimal | None = None
    required_quantity_base_int: int | None = None
    base_unit: str | None = None
    available_quantity_base: int = 0
    shortage_quantity_base: int = 0
    projected_status: SaleConsumptionLineStatus
    issue_code: str | None = None
    issue_message: str | None = None
    planned_batches: list[ConsumptionPreviewBatchSlice] = Field(default_factory=list)


class PreviewConsumptionResponse(BaseModel):
    sale_id: uuid.UUID
    store_id: uuid.UUID
    sale_status: str
    has_recipe_backed_items: bool
    can_fully_deduct: bool
    lines: list[ConsumptionPreviewLine]


class ManualConsumptionAdjustmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: uuid.UUID
    quantity_change: int
    unit: str | None = Field(default=None, min_length=1, max_length=50)
    pack_size: Decimal | None = Field(default=None, gt=Decimal("0"))
    reason: str = Field(min_length=3, max_length=500)
    sale_id: uuid.UUID | None = None
    consumption_line_id: uuid.UUID | None = None
    mark_line_resolved: bool = False
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("quantity_change", mode="before")
    @classmethod
    def _val_delta(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)

    @field_validator("pack_size", mode="before")
    @classmethod
    def _val_pack(cls, value: Any) -> Any:
        return _reject_bool_or_float_dec(value)


class ManualConsumptionAdjustmentResponse(BaseModel):
    movement_id: uuid.UUID
    batch_id: uuid.UUID
    batch_code: str
    product_id: uuid.UUID
    quantity_change_base: int
    quantity_before: int
    quantity_after: int
    unit_snapshot: str
    sale_id: uuid.UUID | None = None
    consumption_line_id: uuid.UUID | None = None
    line_status: SaleConsumptionLineStatus | None = None
    idempotent_replay: bool = False
    created_at: datetime


class PartialReversalItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sale_item_id: uuid.UUID
    quantity: int = Field(ge=1)

    @field_validator("quantity", mode="before")
    @classmethod
    def _val_qty(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class PartialReversalAllocationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allocation_id: uuid.UUID
    quantity_base: int = Field(ge=1)

    @field_validator("quantity_base", mode="before")
    @classmethod
    def _val_qty(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class ReverseSaleConsumptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reversal_type: ReversalType
    reason: str = Field(min_length=3, max_length=500)
    restock_ingredients: bool = True
    skip_expired_restock: bool = False
    items: list[PartialReversalItemInput] | None = None
    allocations: list[PartialReversalAllocationInput] | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class SaleConsumptionReversalItemResponse(BaseModel):
    id: uuid.UUID
    sale_id: uuid.UUID
    allocation_id: uuid.UUID | None
    original_movement_id: uuid.UUID | None
    compensating_movement_id: uuid.UUID | None
    batch_id: uuid.UUID | None
    product_id: uuid.UUID
    product_name: str | None = None
    reversal_type: ReversalType
    quantity_base: int
    restocked: bool
    skip_restock_reason: str | None
    reason: str
    actor_id: uuid.UUID | None
    created_at: datetime


class SaleConsumptionReversalResponse(BaseModel):
    sale_id: uuid.UUID
    reversal_type: ReversalType
    refund_status: str
    ingredient_deduction_status: str
    idempotency_key: str
    idempotent_replay: bool = False
    total_units_reversed: int
    total_units_restocked: int
    reversals: list[SaleConsumptionReversalItemResponse]


# ---------------------------------------------------------------------------
# Kitchen Waste Schemas
# ---------------------------------------------------------------------------


class RecordWasteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ingredient_product_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=Decimal("0"))
    unit: str = Field(min_length=1, max_length=50)
    pack_size: Decimal | None = Field(default=None, gt=Decimal("0"))
    waste_category: WasteCategory
    reason: str = Field(min_length=3, max_length=500)
    recorded_at: datetime | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None

    @field_validator("quantity", "pack_size", mode="before")
    @classmethod
    def _val_dec(cls, value: Any) -> Any:
        return _reject_bool_or_float_dec(value)


class ResolveWasteBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)


class KitchenWasteResponse(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    ingredient_product_id: uuid.UUID
    ingredient_name_snapshot: str
    batch_id: uuid.UUID | None
    batch_code_snapshot: str | None
    allocation_status: WasteAllocationStatus
    quantity_input: Decimal
    unit_input: str
    pack_size: Decimal | None
    conversion_factor: Decimal
    quantity_base: int
    base_unit: str
    waste_category: WasteCategory
    reason: str
    unit_cost_snapshot: Decimal | None
    estimated_cost_value: Decimal | None
    cost_valuation_note: str
    movement_id: uuid.UUID | None
    idempotency_key: str | None
    idempotent_replay: bool = False
    recorded_at: datetime
    recorded_by: uuid.UUID | None
    resolved_by: uuid.UUID | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class KitchenWasteListResponse(BaseModel):
    items: list[KitchenWasteResponse]
    total: int
    offset: int
    limit: int


class WasteCategoryBucket(BaseModel):
    waste_category: WasteCategory
    record_count: int
    total_quantity_base: int
    total_estimated_cost_value: Decimal | None = None


class WasteIngredientBucket(BaseModel):
    ingredient_product_id: uuid.UUID
    ingredient_name: str
    base_unit: str
    record_count: int
    total_quantity_base: int
    unidentified_records_count: int
    total_estimated_cost_value: Decimal | None = None


class WasteBatchBucket(BaseModel):
    batch_id: uuid.UUID | None
    batch_code: str | None
    ingredient_name: str
    base_unit: str
    record_count: int
    total_quantity_base: int
    total_estimated_cost_value: Decimal | None = None


class WasteDailyBucket(BaseModel):
    waste_date: date
    record_count: int
    total_quantity_base: int
    total_estimated_cost_value: Decimal | None = None


class WasteSummaryResponse(BaseModel):
    store_id: uuid.UUID
    total_records: int
    allocated_records_count: int
    unidentified_records_count: int
    total_estimated_cost_value: Decimal
    missing_cost_records_count: int
    cost_basis_note: str
    by_category: list[WasteCategoryBucket]
    by_ingredient: list[WasteIngredientBucket]
    by_batch: list[WasteBatchBucket]
    by_date: list[WasteDailyBucket]


# ---------------------------------------------------------------------------
# End-of-Day Stock Count (Opname) Schemas
# ---------------------------------------------------------------------------


class CreateStockCountSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count_date: date | None = None
    product_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    batch_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    include_zero_stock: bool = False
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None


class StockCountItemPhysicalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    physical_closing_stock: int = Field(ge=0)
    variance_reason: str | None = Field(default=None, max_length=500)

    @field_validator("physical_closing_stock", mode="before")
    @classmethod
    def _val_int(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class UpdateStockCountItemsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[StockCountItemPhysicalInput] = Field(min_length=1, max_length=500)


class ApproveStockCountSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acknowledge_stock_drift: bool = False
    notes: str | None = Field(default=None, max_length=500)


class CancelStockCountSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class StockCountItemResponse(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    product_name_snapshot: str
    batch_code_snapshot: str | None
    unit_snapshot: str
    opening_stock: int
    purchase_receipt_in: int
    adjustment_in: int
    sales_consumption_out: int
    waste_out: int
    other_out: int
    theoretical_closing_stock: int
    system_current_stock: int
    physical_closing_stock: int | None
    variance_quantity: int | None
    variance_reason: str | None
    adjustment_movement_id: uuid.UUID | None


class StockCountSessionResponse(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    count_number: str
    count_date: date
    period_start_utc: datetime
    period_end_utc: datetime
    status: StockCountStatus
    notes: str | None
    idempotency_key: str | None
    idempotent_replay: bool = False
    total_items: int
    counted_items_count: int
    variance_items_count: int
    net_variance_quantity: int
    created_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    cancelled_by: uuid.UUID | None
    approved_at: datetime | None
    cancelled_at: datetime | None
    items: list[StockCountItemResponse]
    created_at: datetime
    updated_at: datetime


class StockCountSessionListResponse(BaseModel):
    items: list[StockCountSessionResponse]
    total: int
    offset: int
    limit: int


# ---------------------------------------------------------------------------
# Kitchen Operational Dashboard Schemas (Section L)
# ---------------------------------------------------------------------------


class DashboardConsumedIngredientItem(BaseModel):
    ingredient_product_id: uuid.UUID
    ingredient_name: str
    base_unit: str
    gross_consumed_quantity: int
    reversed_quantity: int
    net_consumed_quantity: int


class DashboardMenuConsumptionItem(BaseModel):
    menu_product_id: uuid.UUID
    menu_name: str
    portions_sold: int
    ingredient_lines_count: int
    pending_lines_count: int


class DashboardTopConsumedBatchItem(BaseModel):
    batch_id: uuid.UUID
    batch_code: str
    ingredient_name: str
    base_unit: str
    allocation_count: int
    total_consumed_quantity: int


class DashboardVarianceItemSummary(BaseModel):
    session_id: uuid.UUID
    count_number: str
    count_date: date
    product_id: uuid.UUID
    product_name: str
    batch_id: uuid.UUID | None
    batch_code: str | None
    unit_snapshot: str
    theoretical_closing_stock: int
    physical_closing_stock: int
    variance_quantity: int
    variance_reason: str | None


class DashboardPendingConsumptionSaleItem(BaseModel):
    sale_id: uuid.UUID
    transaction_number: str | None
    sale_transaction_date: datetime
    consumption_status: SaleConsumptionStatus
    pending_lines_count: int
    review_lines_count: int


class KitchenOperationalSummaryResponse(BaseModel):
    store_id: uuid.UUID
    timezone: str
    currency: str
    period_preset: DashboardPeriodPreset
    period_start: date
    period_end: date
    generated_at: datetime
    consumed_ingredients: list[DashboardConsumedIngredientItem]
    consumption_by_menu: list[DashboardMenuConsumptionItem]
    waste_summary: WasteSummaryResponse
    top_variance_items: list[DashboardVarianceItemSummary]
    top_consumed_batches: list[DashboardTopConsumedBatchItem]
    incomplete_recipes_count: int
    menus_without_recipe_count: int
    incomplete_recipes: list[MenuRecipeStatusItem]
    menus_without_recipe: list[MenuRecipeStatusItem]
    pending_deduction_sales_count: int
    requires_review_sales_count: int
    pending_sales: list[DashboardPendingConsumptionSaleItem]
    data_disclaimer: str
