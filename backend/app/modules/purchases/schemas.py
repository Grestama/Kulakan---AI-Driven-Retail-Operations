"""Strict Pydantic v2 schemas for Phase 3 Purchase Header & Item records."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.consignment.schemas import ExpirationStatus


class PurchaseStatus(StrEnum):
    DRAFT = "draft"
    AWAITING_REVIEW = "awaiting_review"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class PurchaseSourceType(StrEnum):
    OCR_RECEIPT = "ocr_receipt"
    MANUAL = "manual"


class PurchaseInventoryPostingStatus(StrEnum):
    NOT_POSTED = "not_posted"
    PARTIALLY_POSTED = "partially_posted"
    POSTED_TO_INVENTORY = "posted_to_inventory"
    CANCELLED = "cancelled"


def _reject_bool_int(value: Any) -> Any:
    if isinstance(value, (bool, float)):
        raise ValueError("Quantity must be a positive whole integer.")
    return value


def _reject_bool_dec(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Monetary value must be numeric, not a boolean.")
    return value


class CreateManualPurchaseItemInput(BaseModel):
    """Single item in a manual purchase record (fallback or unmapped receipt entry)."""

    model_config = ConfigDict(extra="forbid")

    product_name: str = Field(min_length=1, max_length=255)
    product_id: uuid.UUID | None = None
    quantity: int = Field(ge=1)
    unit: str = Field(default="pcs", min_length=1, max_length=50)
    pack_size: Decimal | None = Field(default=None, gt=Decimal("0"))
    unit_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    subtotal: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    expiration_status: ExpirationStatus = ExpirationStatus.UNKNOWN_NEEDS_INSPECTION
    expiration_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("quantity", mode="before")
    @classmethod
    def _val_qty(cls, value: Any) -> Any:
        return _reject_bool_int(value)

    @field_validator("unit_price", "subtotal", "pack_size", mode="before")
    @classmethod
    def _val_money(cls, value: Any) -> Any:
        return _reject_bool_dec(value)


class CreateManualPurchaseRequest(BaseModel):
    """Create a confirmed manual purchase transaction (with optional immediate stock posting)."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID | None = None
    supplier_name: str | None = Field(default=None, max_length=200)
    invoice_number: str | None = Field(default=None, max_length=100)
    transaction_date: date | None = None
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    tax_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    additional_fee_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    total_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    notes: str | None = Field(default=None, max_length=500)
    post_to_inventory: bool = False
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    store_id: uuid.UUID | None = None
    items: list[CreateManualPurchaseItemInput] = Field(min_length=1, max_length=200)

    @field_validator(
        "discount_amount",
        "tax_amount",
        "additional_fee_amount",
        "total_amount",
        mode="before",
    )
    @classmethod
    def _val_money(cls, value: Any) -> Any:
        return _reject_bool_dec(value)


class PurchaseLotSplitInput(BaseModel):
    """Single expiry lot within a split purchase item."""

    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1)
    expiration_status: ExpirationStatus = ExpirationStatus.UNKNOWN_NEEDS_INSPECTION
    expiration_date: date | None = None
    batch_reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("quantity", mode="before")
    @classmethod
    def _val_qty(cls, value: Any) -> Any:
        return _reject_bool_int(value)

    @model_validator(mode="after")
    def _validate_expiry(self) -> PurchaseLotSplitInput:
        if self.expiration_status == ExpirationStatus.KNOWN and self.expiration_date is None:
            raise ValueError("Tanggal kedaluwarsa wajib diisi bila status tanggal diketahui.")
        if self.expiration_status != ExpirationStatus.KNOWN and self.expiration_date is not None:
            raise ValueError("Tanggal kedaluwarsa harus kosong bila status bukan 'known'.")
        return self


class PurchaseItemSplitInput(BaseModel):
    """Per-item lot split and optional packaging conversion config during inventory posting."""

    model_config = ConfigDict(extra="forbid")

    purchase_item_id: uuid.UUID
    pack_size: Decimal | None = Field(default=None, gt=Decimal("0"))
    lots: list[PurchaseLotSplitInput] = Field(min_length=1, max_length=50)

    @field_validator("pack_size", mode="before")
    @classmethod
    def _val_pack(cls, value: Any) -> Any:
        if isinstance(value, float):
            raise ValueError("pack_size harus menggunakan integer atau Decimal string.")
        return _reject_bool_dec(value)


class PostPurchaseToInventoryRequest(BaseModel):
    """Optional lot splits and pack-size settings when posting a confirmed purchase."""

    model_config = ConfigDict(extra="forbid")

    item_splits: list[PurchaseItemSplitInput] = Field(default_factory=list)
    item_pack_sizes: dict[uuid.UUID, Decimal] = Field(default_factory=dict)


class CancelPurchaseRequest(BaseModel):
    """Cancel an unposted purchase record with a mandatory operational reason."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class PurchaseItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    purchase_id: uuid.UUID
    ocr_line_item_id: uuid.UUID | None
    product_id: uuid.UUID | None
    inventory_batch_id: uuid.UUID | None
    batch_ids: list[uuid.UUID] = Field(default_factory=list)
    line_number: int
    raw_item_name: str | None
    normalized_item_name: str
    quantity: int
    unit: str
    pack_size: Decimal | None = None
    unit_price: Decimal | None
    subtotal: Decimal | None
    expiration_status: ExpirationStatus
    expiration_date: date | None
    expiry_source: Literal["none", "ocr_explicit", "manual"]
    entry_source: Literal["ocr", "ocr_corrected", "manual"]
    mapping_status: Literal["mapped", "unmapped"]
    notes: str | None
    created_at: datetime
    updated_at: datetime


class PurchaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    ocr_document_id: uuid.UUID | None
    ocr_extraction_id: uuid.UUID | None
    supplier_id: uuid.UUID | None
    purchase_number: str
    supplier_name_snapshot: str | None
    invoice_number: str | None
    transaction_date: date | None
    subtotal_amount: Decimal | None
    discount_amount: Decimal | None
    tax_amount: Decimal | None
    additional_fee_amount: Decimal | None
    total_amount: Decimal | None
    currency: str
    status: PurchaseStatus
    source_type: PurchaseSourceType
    inventory_posting_status: PurchaseInventoryPostingStatus
    notes: str | None
    confirmed_by: uuid.UUID | None
    confirmed_at: datetime | None
    cancelled_by: uuid.UUID | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    created_at: datetime
    updated_at: datetime
    items: list[PurchaseItemResponse]


class PurchaseListResponse(BaseModel):
    items: list[PurchaseResponse]
    total: int
    offset: int
    limit: int
