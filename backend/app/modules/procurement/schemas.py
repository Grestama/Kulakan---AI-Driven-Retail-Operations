"""Pydantic schemas for Phase 7 Procurement Intelligence, Shopping Lists & Price Analytics."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ShoppingListStatus(StrEnum):
    DRAFT = "draft"
    READY_FOR_REVIEW = "ready_for_review"
    APPROVED = "approved"
    PARTIALLY_PURCHASED = "partially_purchased"
    PURCHASED = "purchased"
    CANCELLED = "cancelled"


class ShoppingListItemStatus(StrEnum):
    PENDING = "pending"
    PARTIALLY_PURCHASED = "partially_purchased"
    PURCHASED = "purchased"
    CANCELLED = "cancelled"


class PriceAlertStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    DISMISSED = "dismissed"


class StockSnapshotItemResponse(BaseModel):
    product_id: uuid.UUID
    product_name: str
    category: str
    catalog_type: str
    base_unit: str
    total_physical_stock: int
    usable_stock: int
    expired_stock: int
    quarantined_stock: int
    needs_inspection_stock: int
    reserved_stock: int
    confirmed_incoming_stock: int
    projected_available_stock: int
    min_stock_threshold: int | None
    target_stock_level: int | None
    preferred_supplier_id: uuid.UUID | None
    preferred_supplier_name: str | None
    reorder_lead_time_days: int | None
    default_purchase_unit: str | None
    default_purchase_pack_size: Decimal | None


class StockSnapshotResponse(BaseModel):
    store_id: uuid.UUID
    as_of: datetime
    items: list[StockSnapshotItemResponse]


class RestockRecommendationItemResponse(BaseModel):
    product_id: uuid.UUID
    product_name: str
    category: str
    base_unit: str
    purchase_unit: str
    purchase_pack_size: Decimal | None
    total_physical_stock: int
    usable_stock: int
    expired_stock: int
    quarantined_stock: int
    needs_inspection_stock: int
    reserved_stock: int
    confirmed_incoming_stock: int
    projected_available_stock: int
    min_stock_threshold: int | None
    target_stock_level: int | None
    recommended_base_quantity: int
    recommended_purchase_quantity: Decimal
    priority: str  # "critical" | "warning" | "ok"
    reason_code: str
    reason_detail: str
    preferred_supplier_id: uuid.UUID | None
    preferred_supplier_name: str | None
    estimated_unit_price: Decimal | None
    estimated_total_cost: Decimal | None
    price_basis: str | None
    available_suppliers: list[dict[str, str | None]]


class RestockRecommendationsResponse(BaseModel):
    store_id: uuid.UUID
    generated_at: datetime
    total_evaluated: int
    needs_restock_count: int
    estimated_total_procurement_cost: Decimal
    items: list[RestockRecommendationItemResponse]


class CreateShoppingListItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID | None = None
    item_name: str | None = Field(default=None, max_length=200)
    preferred_supplier_id: uuid.UUID | None = None
    recommended_quantity: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    planned_quantity: Decimal = Field(gt=Decimal("0"))
    unit: str = Field(min_length=1, max_length=50)
    estimated_unit_price: Decimal | None = Field(default=None, ge=Decimal("0"))
    reason_code: str = Field(default="manual", max_length=48)
    reason_detail: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=500)


class CreateShoppingListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    planned_for_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)
    from_recommendations: bool = False
    items: list[CreateShoppingListItemInput] = Field(default_factory=list, max_length=200)


class UpdateShoppingListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    planned_for_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)
    status: ShoppingListStatus | None = None


class UpdateShoppingListItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    planned_quantity: Decimal | None = Field(default=None, gt=Decimal("0"))
    purchased_quantity: Decimal | None = Field(default=None, ge=Decimal("0"))
    preferred_supplier_id: uuid.UUID | None = None
    estimated_unit_price: Decimal | None = Field(default=None, ge=Decimal("0"))
    status: ShoppingListItemStatus | None = None
    linked_purchase_id: uuid.UUID | None = None
    linked_purchase_item_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)


class LinkPurchaseToShoppingListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_id: uuid.UUID
    item_id: uuid.UUID | None = None
    purchased_quantity: Decimal | None = Field(default=None, gt=Decimal("0"))


class ShoppingListItemResponse(BaseModel):
    id: uuid.UUID
    line_number: int
    product_id: uuid.UUID | None
    item_name_snapshot: str
    preferred_supplier_id: uuid.UUID | None
    preferred_supplier_name: str | None
    recommended_quantity: Decimal
    planned_quantity: Decimal
    purchased_quantity: Decimal
    unit: str
    estimated_unit_price: Decimal | None
    estimated_subtotal: Decimal | None
    reason_code: str
    reason_detail: str | None
    status: ShoppingListItemStatus
    linked_purchase_id: uuid.UUID | None
    linked_purchase_item_id: uuid.UUID | None
    notes: str | None


class ShoppingListResponse(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    list_number: str
    title: str
    status: ShoppingListStatus
    planned_for_date: date | None
    notes: str | None
    total_estimated_cost: Decimal
    linked_purchase_id: uuid.UUID | None
    created_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    items: list[ShoppingListItemResponse]


class ShoppingListSummaryListResponse(BaseModel):
    items: list[ShoppingListResponse]
    total: int


class PriceHistoryPointResponse(BaseModel):
    purchase_id: uuid.UUID
    purchase_item_id: uuid.UUID
    purchase_number: str
    transaction_date: date | None
    confirmed_at: datetime | None
    supplier_id: uuid.UUID | None
    supplier_name: str | None
    raw_unit: str
    raw_quantity: int
    pack_size: Decimal | None
    raw_unit_price: Decimal
    normalized_unit: str
    normalized_unit_price: Decimal | None
    comparable: bool
    incomparable_reason: str | None


class ProductPriceHistoryResponse(BaseModel):
    product_id: uuid.UUID
    product_name: str
    base_unit: str
    latest_normalized_price: Decimal | None
    previous_same_supplier_price: Decimal | None
    same_supplier_delta: Decimal | None
    same_supplier_change_pct: Decimal | None
    previous_cross_supplier_price: Decimal | None
    cross_supplier_delta: Decimal | None
    cross_supplier_change_pct: Decimal | None
    insufficient_comparison_data: bool = False
    comparison_note: str | None = None
    points: list[PriceHistoryPointResponse]


class SupplierPriceComparisonRow(BaseModel):
    supplier_id: uuid.UUID | None
    supplier_name: str
    sample_count: int
    latest_normalized_price: Decimal
    min_normalized_price: Decimal
    max_normalized_price: Decimal
    avg_normalized_price: Decimal
    last_purchase_date: date | None
    delivery_reliability: str = "unknown"
    quality_rating: str = "unknown"
    payment_terms: str = "unknown"


class SupplierComparisonResponse(BaseModel):
    product_id: uuid.UUID
    product_name: str
    base_unit: str
    note: str
    suppliers: list[SupplierPriceComparisonRow]


class PriceChangeAlertResponse(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    supplier_id: uuid.UUID | None
    supplier_name: str | None
    comparison_scope: str
    baseline_purchase_item_id: uuid.UUID
    latest_purchase_item_id: uuid.UUID
    normalized_unit: str
    previous_unit_price: Decimal
    current_unit_price: Decimal
    price_delta: Decimal
    change_percentage: Decimal
    direction: str
    severity: str
    status: PriceAlertStatus
    acknowledged_at: datetime | None
    note: str | None
    created_at: datetime


class PriceAlertUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: PriceAlertStatus
    note: str | None = Field(default=None, max_length=500)


class PriceAlertListResponse(BaseModel):
    items: list[PriceChangeAlertResponse]
    total: int
    open_count: int


class LimitingIngredientCapacityResponse(BaseModel):
    ingredient_product_id: uuid.UUID
    ingredient_name: str
    base_unit: str
    usable_stock: int
    required_per_menu_output: Decimal
    max_producible_outputs: int


class MenuCapacityItemResponse(BaseModel):
    menu_product_id: uuid.UUID
    menu_name: str
    recipe_id: uuid.UUID
    recipe_version: int
    output_unit: str
    max_producible_portions: int
    limiting_ingredient: LimitingIngredientCapacityResponse | None
    ingredients: list[LimitingIngredientCapacityResponse]


class BelanjaBesokCapacityResponse(BaseModel):
    store_id: uuid.UUID
    generated_at: datetime
    disclaimer: str
    menus: list[MenuCapacityItemResponse]
    unconfigured_menu_count: int


class ForecastingReadinessResponse(BaseModel):
    store_id: uuid.UUID
    readiness_status: str  # "not_ready_insufficient_data" | "preliminary_baseline_only"
    active_sales_days: int
    minimum_required_sales_days: int
    confirmed_purchase_count: int
    minimum_required_purchases: int
    active_recipe_count: int
    explanation: str
    recommendations: list[str]


class ProcurementDashboardSummaryResponse(BaseModel):
    store_id: uuid.UUID
    generated_at: datetime
    below_min_stock_count: int
    expired_stock_product_count: int
    open_price_alert_count: int
    active_shopping_list_count: int
    estimated_restock_cost: Decimal
    top_restock_items: list[RestockRecommendationItemResponse]
    recent_price_alerts: list[PriceChangeAlertResponse]
    forecasting_readiness: ForecastingReadinessResponse


class PakaiDuluItemResponse(BaseModel):
    """Explainable daily kitchen usage priority item (ordered deterministically)."""

    batch_id: uuid.UUID
    batch_code: str
    product_id: uuid.UUID
    product_name: str
    remaining_quantity: int
    unit: str
    expiry_date: date | None = None
    expiration_status: str
    expiry_source: str = "none"
    expiry_confirmed: bool = False
    remaining_days: int | None = None
    expiry_status_label: (
        str  # expired | confirmed_urgent | confirmed_near | estimated_near | unknown_expiry | safe
    )
    is_usable_normally: bool
    estimated_value_at_risk: Decimal | None = None
    priority_rank: int
    reason: str
    recommended_action: str
    source_reference: str
    trace_endpoint: str


class BeliDuluBatchDetail(BaseModel):
    """Batch-level transparency showing why each batch is included or excluded for target_date."""

    batch_id: uuid.UUID
    batch_code: str
    remaining_quantity: int
    expiry_date: date | None = None
    expiry_source: str = "none"
    expiry_confirmed: bool = False
    included_for_target_date: bool
    exclusion_reason: str | None = None


class BeliDuluItemResponse(BaseModel):
    """Expiry-aware procurement priority for target_date (default: tomorrow)."""

    product_id: uuid.UUID
    product_name: str
    base_unit: str
    purchase_unit: str
    usable_stock_for_target_date: int
    confirmed_incoming_stock: int
    projected_available_for_target_date: int
    min_stock_threshold: int | None = None
    target_stock_level: int | None = None
    recommended_base_quantity: int
    recommended_purchase_quantity: Decimal
    estimated_unit_price: Decimal | None = None
    estimated_total_cost: Decimal | None = None
    preferred_supplier_id: uuid.UUID | None = None
    preferred_supplier_name: str | None = None
    has_unverified_expiry_uncertainty: bool = False
    requires_threshold_configuration: bool = False
    reason: str
    recommended_action: str
    batches_evaluated: list[BeliDuluBatchDetail] = Field(default_factory=list)


class DailyPrioritiesResponse(BaseModel):
    """Phase 13 Prioritas Hari Ini: Pakai Dulu + Beli Dulu + Harga Naik."""

    store_id: uuid.UUID
    as_of_date: date
    target_date: date
    expiry_usable_until_policy: str
    pakai_dulu: list[PakaiDuluItemResponse]
    beli_dulu: list[BeliDuluItemResponse]
    harga_naik: list[PriceChangeAlertResponse]
    unconfigured_threshold_products_count: int
    explanation_note: str


class DailySummaryTemplateResponse(BaseModel):
    """Deterministic zero-LLM daily summary generated from actual kitchen & procurement rules."""

    store_id: uuid.UUID
    as_of_date: date
    target_date: date
    generated_by: str = "deterministic_template_engine"
    summary_text: str
    pakai_dulu_count: int
    beli_dulu_count: int
    harga_naik_count: int


class ShoppingListWhatsAppShareResponse(BaseModel):
    """Manual wa.me click-to-chat sharing payload (no auto-send, no paid WhatsApp API)."""

    shopping_list_id: uuid.UUID
    list_number: str
    title: str
    target_phone: str | None = None
    message_text: str
    whatsapp_url: str
    item_count: int
    has_missing_prices: bool
    auto_sent: bool = False
    uses_whatsapp_api: bool = False
    manual_share_note: str
