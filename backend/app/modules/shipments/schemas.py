"""Pydantic schemas for Consignment Shipments, Batch QR intake, and Supplier tracking."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ShipmentStatus = Literal[
    "draft",
    "awaiting_receipt",
    "received_full",
    "received_partial",
    "pending_inspection",
    "rejected",
    "cancelled",
]
ShipmentSourceChannel = Literal["whatsapp", "whatsapp_demo", "manual"]
ShipmentExpirationStatus = Literal["known", "unknown_needs_inspection", "no_expiry"]
ShipmentItemInspectionStatus = Literal[
    "pending",
    "accepted",
    "partial",
    "substituted",
    "rejected",
    "pending_inspection",
]


class ShipmentItemInput(BaseModel):
    """Line item declared by a supplier (or manual draft) in a consignment shipment."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID | None = None
    product_name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(gt=0, le=1_000_000)
    unit: str = Field(default="pcs", min_length=1, max_length=40)


class CreateShipmentRequest(BaseModel):
    """Store-authorized manual request to create an awaiting-receipt shipment."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID
    agreement_id: uuid.UUID | None = None
    items: list[ShipmentItemInput] = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)


class CreateSupplierPortalShipmentRequest(BaseModel):
    """Supplier-scoped web fallback request to submit a consignment shipment (Phase R5.1)."""

    model_config = ConfigDict(extra="forbid")

    agreement_id: uuid.UUID | None = None
    items: list[ShipmentItemInput] = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)


class ShipmentScanRequest(BaseModel):
    """Payload scanned by UMKM staff from a Batch Delivery QR."""

    model_config = ConfigDict(extra="forbid")

    payload: str = Field(min_length=10, max_length=256)


class AcceptShipmentItemInput(BaseModel):
    """Physical intake inspection record per declared shipment line item."""

    model_config = ConfigDict(extra="forbid")

    shipment_item_id: uuid.UUID
    accepted_quantity: int = Field(ge=0, le=1_000_000)
    damaged_quantity: int = Field(default=0, ge=0, le=1_000_000)
    rejected_quantity: int = Field(default=0, ge=0, le=1_000_000)
    received_product_id: uuid.UUID | None = None
    expiration_status: ShipmentExpirationStatus = "unknown_needs_inspection"
    expiration_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)


class AcceptShipmentRequest(BaseModel):
    """Physical goods acceptance confirmation posting real inventory batches."""

    model_config = ConfigDict(extra="forbid")

    agreement_id: uuid.UUID | None = None
    received_at: datetime | None = None
    items: list[AcceptShipmentItemInput] = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)


class RejectShipmentRequest(BaseModel):
    """Rejection payload when an entire incoming batch shipment is refused."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class ShipmentItemResponse(BaseModel):
    """Serialized shipment line item with declared vs physically accepted quantities."""

    id: uuid.UUID
    shipment_id: uuid.UUID
    line_number: int
    declared_product_id: uuid.UUID | None
    declared_product_name: str
    declared_quantity: int
    declared_unit: str
    received_product_id: uuid.UUID | None
    received_product_name_snapshot: str | None
    accepted_quantity: int
    damaged_quantity: int
    rejected_quantity: int
    expiration_date: date | None
    expiration_status: ShipmentExpirationStatus
    inspection_status: ShipmentItemInspectionStatus
    notes: str | None
    consignment_receipt_item_id: uuid.UUID | None


class ShipmentRevisionResponse(BaseModel):
    """Timeline/audit entry attached to a shipment."""

    id: uuid.UUID
    actor_type: str
    event_type: str
    previous_status: str | None
    new_status: str
    changes_json: dict[str, Any]
    reason: str | None
    created_at: datetime


class ShipmentResponse(BaseModel):
    """Full consignment shipment record for UMKM management & Batch QR intake."""

    id: uuid.UUID
    store_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str
    supplier_code: str
    agreement_id: uuid.UUID | None
    shipment_number: str
    batch_qr_code: str
    batch_qr_payload: str
    tracking_url: str
    batch_qr_svg: str | None = None
    batch_qr_png_data_uri: str | None = None
    source_channel: ShipmentSourceChannel
    is_demo: bool
    status: ShipmentStatus
    whatsapp_sender_e164: str | None
    confirmed_by_supplier_at: datetime | None
    received_receipt_id: uuid.UUID | None
    accepted_by_user_id: uuid.UUID | None
    accepted_at: datetime | None
    rejected_reason: str | None
    notes: str | None
    demo_inventory_preview_json: dict[str, Any] | None = None
    items: list[ShipmentItemResponse]
    revisions: list[ShipmentRevisionResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ShipmentListResponse(BaseModel):
    """Paginated consignment shipments list."""

    items: list[ShipmentResponse]
    total: int
    offset: int
    limit: int
