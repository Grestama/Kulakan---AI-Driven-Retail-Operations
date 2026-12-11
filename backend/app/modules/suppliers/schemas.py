"""Pydantic schemas for Supplier, SupplierProduct, Supplier Account Link, and Supplier QR APIs."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.suppliers.validators import (
    MAX_ADDRESS_LENGTH,
    MAX_CONTACT_PERSON_LENGTH,
    MAX_LOCATION_LENGTH,
    MAX_SUPPLIER_CODE_LENGTH,
    MAX_SUPPLIER_NAME_LENGTH,
    CooperationStatus,
    RelationshipStatus,
)


class CreateSupplierRequest(BaseModel):
    """Request schema to register a new supplier in the authenticated store."""

    model_config = ConfigDict(extra="forbid")

    supplier_code: str = Field(min_length=2, max_length=MAX_SUPPLIER_CODE_LENGTH)
    name: str = Field(min_length=1, max_length=MAX_SUPPLIER_NAME_LENGTH)
    contact_person: str | None = Field(default=None, max_length=MAX_CONTACT_PERSON_LENGTH)
    phone: str | None = Field(default=None, max_length=32)
    whatsapp_phone: str | None = Field(default=None, max_length=32)
    confirm_whatsapp_phone: bool = False
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=MAX_ADDRESS_LENGTH)
    business_location: str | None = Field(default=None, max_length=MAX_LOCATION_LENGTH)
    cooperation_status: CooperationStatus = CooperationStatus.ACTIVE
    store_id: uuid.UUID | None = None


class UpdateSupplierRequest(BaseModel):
    """Partial update schema for permitted supplier profile fields."""

    model_config = ConfigDict(extra="forbid")

    supplier_code: str | None = Field(
        default=None,
        min_length=2,
        max_length=MAX_SUPPLIER_CODE_LENGTH,
    )
    name: str | None = Field(default=None, min_length=1, max_length=MAX_SUPPLIER_NAME_LENGTH)
    contact_person: str | None = Field(default=None, max_length=MAX_CONTACT_PERSON_LENGTH)
    phone: str | None = Field(default=None, max_length=32)
    whatsapp_phone: str | None = Field(default=None, max_length=32)
    confirm_whatsapp_phone: bool | None = None
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=MAX_ADDRESS_LENGTH)
    business_location: str | None = Field(default=None, max_length=MAX_LOCATION_LENGTH)
    cooperation_status: CooperationStatus | None = None


class SupplierResponse(BaseModel):
    """Detailed store supplier representation (authorized store & own supplier only)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    user_id: uuid.UUID | None
    supplier_code: str
    name: str
    contact_person: str | None
    phone: str | None
    email: str | None
    address: str | None
    business_location: str | None
    cooperation_status: CooperationStatus
    qr_code_id: str | None
    qr_is_active: bool
    whatsapp_phone_e164: str | None = None
    whatsapp_phone_verified: bool = False
    whatsapp_verified_at: datetime | None = None
    whatsapp_web_url: str | None = None
    created_at: datetime
    updated_at: datetime
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None


class SupplierSummaryResponse(BaseModel):
    """Minimal safe supplier identity returned during QR scan (hides private contact info)."""

    id: uuid.UUID
    store_id: uuid.UUID
    supplier_code: str
    name: str
    cooperation_status: CooperationStatus
    qr_is_active: bool


class SupplierListResponse(BaseModel):
    """Paginated list of store suppliers."""

    items: list[SupplierResponse]
    total: int
    offset: int
    limit: int


class LinkSupplierAccountRequest(BaseModel):
    """Controlled linkage of a supplier profile to an active `supplier` role login account."""

    model_config = ConfigDict(extra="forbid")

    existing_user_id: uuid.UUID | None = None
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class SupplierAccountLinkResponse(BaseModel):
    """Result of linking or provisioning a supplier login account."""

    supplier_id: uuid.UUID
    store_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool


class AddSupplierProductRequest(BaseModel):
    """Payload to associate an existing store catalog product with a supplier."""

    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    notes: str | None = Field(default=None, max_length=255)


class SupplierProductResponse(BaseModel):
    """Supplier-product relationship view enriched with catalog metadata."""

    id: uuid.UUID
    store_id: uuid.UUID
    supplier_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    product_category: str
    product_unit: str
    product_status: str
    relationship_status: RelationshipStatus
    notes: str | None
    created_at: datetime
    updated_at: datetime
    created_by: uuid.UUID | None


class SupplierProductListResponse(BaseModel):
    """List of catalog products supplied by a supplier."""

    supplier_id: uuid.UUID
    items: list[SupplierProductResponse]
    total: int


class GenerateSupplierQRRequest(BaseModel):
    """Request to generate or explicitly regenerate a supplier QR identity."""

    model_config = ConfigDict(extra="forbid")

    force_regenerate: bool = False


class RevokeSupplierQRRequest(BaseModel):
    """Request to revoke the currently active QR identity of a supplier."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="revoked_by_store", min_length=1, max_length=64)


class SupplierQRResponse(BaseModel):
    """Generated Supplier QR identity and on-demand SVG / PNG data URI renderings."""

    supplier_id: uuid.UUID
    store_id: uuid.UUID
    supplier_code: str
    supplier_name: str
    qr_code_id: str
    payload: str
    payload_version: str
    is_active: bool
    issued_at: datetime
    svg_image: str
    png_data_uri: str


class ScanSupplierQRRequest(BaseModel):
    """Payload received from scanning a Supplier QR code."""

    model_config = ConfigDict(extra="forbid")

    payload: str = Field(min_length=1, max_length=200)


class ScanSupplierQRResponse(BaseModel):
    """Validated supplier identity resolved from an active Supplier QR scan."""

    valid: bool = True
    payload_version: str
    supplier: SupplierSummaryResponse
