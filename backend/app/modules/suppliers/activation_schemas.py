"""Pydantic schemas for Invite-Only Supplier Activation QR & WhatsApp verification (Phase 15)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

ActivationStatus = Literal["pending", "used", "revoked", "expired"]


class CreateActivationInvitationRequest(BaseModel):
    """Store Owner/Admin payload to mint a single-use Supplier Activation QR & link."""

    model_config = ConfigDict(extra="forbid")

    invited_email: EmailStr | None = None
    invited_whatsapp_phone: str | None = Field(default=None, max_length=32)
    expires_in_hours: int | None = Field(default=None, ge=1, le=720)
    notes: str | None = Field(default=None, max_length=255)


class RevokeActivationInvitationRequest(BaseModel):
    """Payload to revoke an unused Supplier Activation invitation."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="revoked_by_store", min_length=1, max_length=120)


class ActivationInvitationResponse(BaseModel):
    """Supplier Activation invitation status (raw secret token returned ONLY once on create)."""

    id: uuid.UUID
    supplier_id: uuid.UUID
    store_id: uuid.UUID
    status: ActivationStatus
    token_preview: str
    invited_email: str | None
    invited_whatsapp_e164: str | None
    expires_at: datetime
    used_at: datetime | None
    revoked_at: datetime | None
    revoke_reason: str | None
    created_at: datetime
    notes: str | None
    # One-time credentials populated solely in create response:
    activation_payload: str | None = None
    activation_url: str | None = None
    svg_image: str | None = None
    png_data_uri: str | None = None


class ActivationInvitationListResponse(BaseModel):
    """History of activation invitations issued for a supplier."""

    supplier_id: uuid.UUID
    items: list[ActivationInvitationResponse]
    total: int


class PublicActivationResolveRequest(BaseModel):
    """Request to verify a Supplier Activation QR/token before Google Sign-In."""

    model_config = ConfigDict(extra="forbid")

    payload: str = Field(min_length=10, max_length=256)


class PublicActivationResolveResponse(BaseModel):
    """Non-sensitive preview of a valid Supplier Activation invitation."""

    valid: bool
    status: str
    store_name: str
    supplier_name: str
    supplier_code: str
    requires_email_match: bool
    requires_owner_approval: bool
    expires_at: datetime
    message: str


class VerifySupplierWhatsAppRequest(BaseModel):
    """UMKM Store Owner/Admin payload to register and verify a supplier's WhatsApp number."""

    model_config = ConfigDict(extra="forbid")

    whatsapp_phone: str = Field(min_length=8, max_length=32)
    mark_verified: bool = True


class VerifySupplierWhatsAppResponse(BaseModel):
    """Updated WhatsApp verification state for a supplier."""

    supplier_id: uuid.UUID
    store_id: uuid.UUID
    whatsapp_phone_e164: str | None
    whatsapp_phone_verified: bool
    whatsapp_verified_at: datetime | None
