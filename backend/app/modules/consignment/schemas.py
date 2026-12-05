"""Pydantic schemas and status enums for Consignment Agreements and Receipts."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AgreementStatus(StrEnum):
    """Lifecycle statuses for ConsignmentAgreement."""

    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    EXPIRED = "expired"
    TERMINATED = "terminated"


class ReceiptStatus(StrEnum):
    """Lifecycle statuses for ConsignmentReceipt."""

    DRAFT = "draft"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class ExpirationStatus(StrEnum):
    """Expiration classification preserving unknown inspection requirements per PRD."""

    KNOWN = "known"
    UNKNOWN_NEEDS_INSPECTION = "unknown_needs_inspection"
    NOT_APPLICABLE = "not_applicable"


class InventoryPostingStatus(StrEnum):
    """Explicit integration boundary state consumed by Phase 6 InventoryBatch service."""

    NOT_APPLICABLE = "not_applicable"
    PENDING_INVENTORY = "pending_inventory"
    POSTED = "posted"


def _reject_bool_int(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Value must be a positive integer, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Value must be an integer, not a float.")
    return value


class CreateAgreementRequest(BaseModel):
    """Create a consignment agreement (draft or pending_approval; never pre-approved)."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID
    agreement_number: str = Field(min_length=2, max_length=64)
    terms_summary: str = Field(min_length=1, max_length=1000)
    terms_data: dict[str, Any]
    effective_from: date
    effective_until: date | None = None
    initial_status: AgreementStatus = AgreementStatus.DRAFT
    store_id: uuid.UUID | None = None


class UpdateAgreementRequest(BaseModel):
    """Update negotiated terms or validity period while tracking version history."""

    model_config = ConfigDict(extra="forbid")

    terms_summary: str | None = Field(default=None, min_length=1, max_length=1000)
    terms_data: dict[str, Any] | None = None
    effective_from: date | None = None
    effective_until: date | None = None
    change_reason: str | None = Field(default=None, max_length=255)


class TerminateAgreementRequest(BaseModel):
    """Request to terminate a consignment agreement."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="terminated_by_store", min_length=1, max_length=500)


class AgreementResponse(BaseModel):
    """Public representation of a ConsignmentAgreement."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    supplier_id: uuid.UUID
    agreement_number: str
    terms_summary: str
    terms_data: dict[str, Any]
    effective_from: date
    effective_until: date | None
    status: AgreementStatus
    version: int
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    terminated_by: uuid.UUID | None
    terminated_at: datetime | None
    termination_reason: str | None
    created_at: datetime
    updated_at: datetime
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None


class AgreementListResponse(BaseModel):
    """Paginated list of consignment agreements."""

    items: list[AgreementResponse]
    total: int
    offset: int
    limit: int


class ReceiptItemInput(BaseModel):
    """Line item input for creating or updating a draft ConsignmentReceipt."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    quantity: int = Field(ge=1)
    batch_reference: str | None = Field(default=None, max_length=100)
    expiration_status: ExpirationStatus
    expiration_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("quantity", mode="before")
    @classmethod
    def _reject_bool_quantity(cls, value: Any) -> Any:
        return _reject_bool_int(value)


class CreateReceiptRequest(BaseModel):
    """Create a digital consignment receipt draft linked to supplier & active agreement."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID
    agreement_id: uuid.UUID
    received_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[ReceiptItemInput] = Field(min_length=1, max_length=200)
    store_id: uuid.UUID | None = None


class UpdateReceiptRequest(BaseModel):
    """Edit a draft consignment receipt prior to confirmation."""

    model_config = ConfigDict(extra="forbid")

    agreement_id: uuid.UUID | None = None
    received_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[ReceiptItemInput] | None = Field(default=None, min_length=1, max_length=200)


class CancelReceiptRequest(BaseModel):
    """Cancel a draft or unposted confirmed receipt with explicit reason."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=500)


class ReceiptItemResponse(BaseModel):
    """Verified consignment receipt line item with explicit future inventory/POS placeholders."""

    id: uuid.UUID
    receipt_id: uuid.UUID
    product_id: uuid.UUID
    line_number: int
    quantity_received: int
    product_name_snapshot: str
    unit_snapshot: str
    batch_reference: str | None
    expiration_date: date | None
    expiration_status: ExpirationStatus
    requires_expiry_inspection: bool
    inventory_batch_key: str | None
    notes: str | None
    # Explicit Phase 6/7/8 integration boundaries (never fabricated in Phase 5)
    quantity_sold: int | None = None
    quantity_returned: int | None = None
    quantity_damaged: int | None = None
    quantity_remaining: int | None = None


class ReceiptResponse(BaseModel):
    """Public digital ConsignmentReceipt representation."""

    id: uuid.UUID
    store_id: uuid.UUID
    supplier_id: uuid.UUID
    agreement_id: uuid.UUID
    receipt_number: str
    received_at: datetime
    status: ReceiptStatus
    inventory_posting_status: InventoryPostingStatus
    notes: str | None
    items: list[ReceiptItemResponse]
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None
    confirmed_by: uuid.UUID | None
    confirmed_at: datetime | None
    cancelled_by: uuid.UUID | None
    cancelled_at: datetime | None
    cancellation_reason: str | None
    created_at: datetime
    updated_at: datetime
    downstream_metrics_status: str = "unavailable_pending_phase_6_inventory_pos_and_reporting"


class ReceiptListResponse(BaseModel):
    """Paginated list of digital consignment receipts."""

    items: list[ReceiptResponse]
    total: int
    offset: int
    limit: int
