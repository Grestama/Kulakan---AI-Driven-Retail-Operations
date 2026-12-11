"""Pydantic v2 request and response schemas for Phase 8 POS & Transaction Engine."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai.confidence.schemas import VoiceProcessingStatus
from app.ai.nlu.schemas import QuantityValidationStatus, VoiceIntent
from app.ai.product_matching.schemas import MatchStatus
from app.modules.inventory.schemas import FEFOAllocationLine
from app.modules.pos.enums import (
    IngredientDeductionStatus,
    SaleInputSource,
    SaleItemSource,
    SaleRefundStatus,
    SaleStatus,
    StockDeductionStatus,
)


def _reject_bool_or_float_int(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Quantity must be an integer, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Quantity must be a whole integer, not a float.")
    return value


def _reject_bool_or_float_money(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Monetary amount must be a Decimal or numeric string, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Monetary amount must be provided as Decimal, integer, or string.")
    return value


class CartItemInput(BaseModel):
    """Manual POS cart line item request (never accepts client-supplied prices or totals)."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    quantity: int = Field(ge=1, le=100_000)

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class VoiceCartItemInput(BaseModel):
    """Structured Voice AI item fed into POS cart ingestion (strictly re-validated in backend).

    Ambiguous or unmatched items cannot enter the cart unless the cashier supplies an explicit
    ``resolved_product_id`` and valid positive ``quantity``. Price fields are strictly forbidden.
    """

    model_config = ConfigDict(extra="forbid")

    product_mention: str = Field(min_length=1, max_length=250)
    match_status: MatchStatus
    matched_product_id: uuid.UUID | None = None
    resolved_product_id: uuid.UUID | None = None
    quantity: int | None = Field(default=None, ge=1, le=100_000)
    quantity_status: QuantityValidationStatus = QuantityValidationStatus.VALID
    ready_for_cart_draft: bool = False

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity(cls, value: Any) -> Any:
        if value is None:
            return None
        return _reject_bool_or_float_int(value)


class CreateCartRequest(BaseModel):
    """Create a new editable POS cart (backed by Sale in draft status)."""

    model_config = ConfigDict(extra="forbid")

    items: list[CartItemInput] = Field(default_factory=list, max_length=100)
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None


class CreateCartFromVoiceRequest(BaseModel):
    """Generate a draft POS cart from Phase 7 Voice AI output after strict backend re-validation."""

    model_config = ConfigDict(extra="forbid")

    voice_status: VoiceProcessingStatus = VoiceProcessingStatus.COMPLETED
    intent: VoiceIntent = VoiceIntent.ADD_TO_CART
    transcript: str | None = Field(default=None, max_length=2000)
    items: list[VoiceCartItemInput] = Field(min_length=1, max_length=100)
    allow_partial_valid: bool = False
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None


class AddCartItemRequest(BaseModel):
    """Add a product (or increment quantity if already in cart) via manual or resolved input."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    quantity: int = Field(ge=1, le=100_000)
    item_source: SaleItemSource = SaleItemSource.MANUAL

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class UpdateCartItemRequest(BaseModel):
    """Set exact positive integer quantity for an existing cart item."""

    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1, le=100_000)

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)


class ConfirmCheckoutRequest(BaseModel):
    """Explicit cashier confirmation request converting a validated cart into an order."""

    model_config = ConfigDict(extra="forbid")

    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    expected_grand_total: Decimal | None = Field(default=None, ge=Decimal("0.01"))
    accept_price_changes: bool = False
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("expected_grand_total", mode="before")
    @classmethod
    def _validate_expected_total(cls, value: Any) -> Any:
        if value is None:
            return None
        return _reject_bool_or_float_money(value)


class CancelSaleRequest(BaseModel):
    """Audited cancellation request for an editable cart or unpaid awaiting_payment order."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class PriceDriftItem(BaseModel):
    """Catalog price drift detected between a cart's stored snapshot and current Product price."""

    sale_item_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    quantity: int
    previous_unit_price: Decimal
    current_unit_price: Decimal
    previous_subtotal: Decimal
    current_subtotal: Decimal


class CartPricingSummary(BaseModel):
    """Deterministic server-calculated cart totals and catalog price drift disclosure."""

    currency: str = "IDR"
    subtotal: Decimal
    grand_total: Decimal
    has_price_changes: bool = False
    price_changes: list[PriceDriftItem] = Field(default_factory=list)


class StockValidationItemResult(BaseModel):
    """Per-item read-only FEFO stock validation outcome."""

    sale_item_id: uuid.UUID | None = None
    product_id: uuid.UUID
    product_name: str
    product_status: str
    requested_quantity: int
    total_available_quantity: int
    can_fulfill: bool
    shortage_quantity: int
    issue_code: str | None = None
    message: str | None = None
    as_of_date: date | None = None
    planned_allocations: list[FEFOAllocationLine] = Field(default_factory=list)


class CartStockValidationResponse(BaseModel):
    """Aggregated read-only FEFO stock validation result for all items in a cart."""

    sale_id: uuid.UUID
    store_id: uuid.UUID
    is_valid: bool
    stock_deducted: bool = False
    reservation_policy_status: str = "not_implemented_deferred_to_phase_9"
    items: list[StockValidationItemResult]
    errors: list[str] = Field(default_factory=list)


class UnresolvedVoiceItemReport(BaseModel):
    """Voice item intentionally excluded from cart until resolved manually by the cashier."""

    product_mention: str
    match_status: MatchStatus
    quantity: int | None
    quantity_status: QuantityValidationStatus
    reason: str


class CartValidationIssue(BaseModel):
    """Structured issue preventing checkout confirmation until fixed."""

    code: str
    message: str
    product_id: uuid.UUID | None = None
    sale_item_id: uuid.UUID | None = None


class SaleItemResponse(BaseModel):
    """Serialized POS cart/sale item with immutable catalog snapshots."""

    id: uuid.UUID
    sale_id: uuid.UUID
    product_id: uuid.UUID
    line_number: int
    product_name_snapshot: str
    product_category_snapshot: str
    unit_snapshot: str
    quantity: int
    unit_price_snapshot: Decimal
    subtotal: Decimal
    item_source: SaleItemSource
    created_at: datetime
    updated_at: datetime


class SaleResponse(BaseModel):
    """Serialized POS cart (draft/awaiting_confirmation) or confirmed Sale order."""

    id: uuid.UUID
    store_id: uuid.UUID
    cashier_id: uuid.UUID
    shift_id: uuid.UUID | None = None
    transaction_number: str | None
    status: SaleStatus
    input_source: SaleInputSource
    transaction_date: datetime
    subtotal: Decimal
    grand_total: Decimal
    currency: str
    pricing_snapshot_at: datetime | None
    confirmed_by: uuid.UUID | None
    confirmed_at: datetime | None
    cancelled_by: uuid.UUID | None
    cancelled_at: datetime | None
    cancellation_reason: str | None
    stock_deduction_status: StockDeductionStatus
    stock_deducted_at: datetime | None
    ingredient_deduction_status: IngredientDeductionStatus = (
        IngredientDeductionStatus.NOT_APPLICABLE
    )
    refund_status: SaleRefundStatus = SaleRefundStatus.NONE
    paid_at: datetime | None
    payment_reference: str | None
    payment_method: str | None
    notes: str | None
    items: list[SaleItemResponse]
    pricing_summary: CartPricingSummary | None = None
    unresolved_voice_items: list[UnresolvedVoiceItemReport] = Field(default_factory=list)
    idempotent_replay: bool = False
    created_at: datetime
    updated_at: datetime


class SaleListResponse(BaseModel):
    """Paginated list of store-scoped POS sales or draft carts."""

    items: list[SaleResponse]
    total: int
    offset: int
    limit: int


class CartValidationResponse(BaseModel):
    """Comprehensive pre-checkout validation report (products, pricing drift, FEFO stock)."""

    sale_id: uuid.UUID
    status: SaleStatus
    is_ready_for_confirmation: bool
    pricing: CartPricingSummary
    stock_validation: CartStockValidationResponse
    issues: list[CartValidationIssue] = Field(default_factory=list)
    sale: SaleResponse


class ReceiptStoreInfo(BaseModel):
    """Store identity section rendered on transaction receipts."""

    store_id: uuid.UUID
    store_name: str
    timezone: str


class ReceiptCashierInfo(BaseModel):
    """Cashier identity section rendered on transaction receipts."""

    cashier_id: uuid.UUID
    cashier_name: str


class ReceiptLineItem(BaseModel):
    """Single traceable product line sourced directly from SaleItem snapshots."""

    line_number: int
    product_id: uuid.UUID
    product_name: str
    unit: str
    quantity: int
    unit_price: Decimal
    subtotal: Decimal


class ReceiptResponse(BaseModel):
    """Structured transaction receipt explicitly distinguishing Preview vs. Final Paid proof."""

    receipt_type: str  # "preview" | "final"
    is_final_payment_proof: bool
    sale_id: uuid.UUID
    transaction_number: str | None
    transaction_date: datetime
    transaction_status: SaleStatus
    store: ReceiptStoreInfo
    cashier: ReceiptCashierInfo
    items: list[ReceiptLineItem]
    subtotal: Decimal
    grand_total: Decimal
    currency: str
    stock_deduction_status: StockDeductionStatus
    confirmed_at: datetime | None
    paid_at: datetime | None
    payment_method: str | None
    payment_reference: str | None
    notice: str
