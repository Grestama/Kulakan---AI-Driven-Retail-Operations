"""Pydantic schemas for Phase 8 Compliant WhatsApp Business Operational Channel."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class WhatsAppLinkStatus(StrEnum):
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    UNLINKED = "unlinked"
    REVOKED = "revoked"


class WhatsAppTemplateCategory(StrEnum):
    UTILITY = "utility"
    AUTHENTICATION = "authentication"
    MARKETING = "marketing"
    SERVICE = "service"


class WhatsAppTemplateApprovalStatus(StrEnum):
    DRAFT = "draft"
    PENDING_META_REVIEW = "pending_meta_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class InitiateWhatsAppLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_number: str = Field(min_length=8, max_length=32)
    opt_in_notifications: bool = True
    user_id: uuid.UUID | None = None


class VerifyWhatsAppLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    link_id: uuid.UUID
    verification_code: str = Field(min_length=4, max_length=16)


class WhatsAppUserLinkResponse(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    user_role: str
    phone_e164: str
    status: WhatsAppLinkStatus
    opt_in_notifications: bool
    verified_at: datetime | None
    unlinked_at: datetime | None
    last_interaction_at: datetime | None
    verification_code_expires_at: datetime | None
    created_at: datetime


class InitiateWhatsAppLinkResponse(BaseModel):
    link: WhatsAppUserLinkResponse
    verification_code: str
    expires_in_minutes: int
    instructions: str


class WhatsAppUserLinkListResponse(BaseModel):
    items: list[WhatsAppUserLinkResponse]
    total: int


class CreateWhatsAppTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_name: str = Field(min_length=2, max_length=128)
    purpose_code: str = Field(min_length=2, max_length=48)
    category: WhatsAppTemplateCategory = WhatsAppTemplateCategory.UTILITY
    language_code: str = Field(default="id", min_length=2, max_length=16)
    body_preview: str = Field(min_length=5, max_length=1024)
    meta_approval_status: WhatsAppTemplateApprovalStatus = WhatsAppTemplateApprovalStatus.DRAFT


class UpdateWhatsAppTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body_preview: str | None = Field(default=None, min_length=5, max_length=1024)
    meta_approval_status: WhatsAppTemplateApprovalStatus | None = None
    is_active: bool | None = None


class WhatsAppTemplateResponse(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    template_name: str
    purpose_code: str
    category: WhatsAppTemplateCategory
    language_code: str
    body_preview: str
    meta_approval_status: WhatsAppTemplateApprovalStatus
    is_active: bool
    created_at: datetime
    updated_at: datetime


class WhatsAppTemplateListResponse(BaseModel):
    items: list[WhatsAppTemplateResponse]
    total: int


class UpdateWhatsAppQuotaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monthly_outbound_limit: int | None = Field(default=None, ge=0, le=100_000)
    monthly_utility_limit: int | None = Field(default=None, ge=0, le=100_000)
    monthly_budget_cap_idr: Decimal | None = Field(default=None, ge=Decimal("0"))
    allow_proactive_alerts: bool | None = None
    alert_on_quota_pct: int | None = Field(default=None, ge=10, le=100)


class WhatsAppQuotaResponse(BaseModel):
    store_id: uuid.UUID
    monthly_outbound_limit: int
    monthly_utility_limit: int
    monthly_budget_cap_idr: Decimal
    free_service_monthly_allowance: int
    allow_proactive_alerts: bool
    alert_on_quota_pct: int


class WhatsAppRateCardResponse(BaseModel):
    region: str = "Indonesia (+62)"
    source_note: str
    inbound_idr: Decimal
    service_idr: Decimal
    utility_idr: Decimal
    authentication_idr: Decimal
    marketing_idr: Decimal
    free_service_monthly_allowance: int
    ppn_rate_pct: Decimal


class WhatsAppUsageSummaryResponse(BaseModel):
    store_id: uuid.UUID
    period_month: str
    inbound_count: int
    outbound_production_count: int
    outbound_demo_count: int
    service_count: int
    utility_count: int
    failed_count: int
    free_service_remaining: int
    estimated_cost_before_tax_idr: Decimal
    estimated_ppn_idr: Decimal
    estimated_total_cost_idr: Decimal
    quota: WhatsAppQuotaResponse
    quota_utilization_pct: Decimal
    quota_warning_triggered: bool
    rate_card: WhatsAppRateCardResponse


class SimulateOperationalCommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_text: str = Field(min_length=1, max_length=500)


class OperationalCommandResponse(BaseModel):
    matched_command: str
    allowed: bool
    is_demo: bool
    reply_text: str
    web_fallback_path: str
    rate_category: str
    estimated_cost_idr: Decimal
    within_free_tier: bool


class WhatsAppCompliancePolicyResponse(BaseModel):
    channel_role: str
    web_is_primary_source_of_truth: bool = True
    official_api_only: bool = True
    api_provider: str = "Meta WhatsApp Cloud API (Official Graph API v21.0)"
    general_purpose_ai_chatbot_enabled: bool = False
    allowed_commands: list[str]
    meta_policy_note: str
    customer_service_window_hours: int = 24
    requires_verified_account_link: bool = True
    supplier_wa_is_optional: bool = True
    qr_separation_note: str


class SupplierWhatsAppTemplateKey(StrEnum):
    """Canonical WhatsApp Web chat template keys editable per UMKM store."""

    CONFIRM = "wa_web_supplier_confirm"
    RECEIPT = "wa_web_supplier_receipt"
    RESTOCK = "wa_web_supplier_restock"
    ACTIVATION = "wa_web_supplier_activation"


class SupplierWhatsAppTemplateItem(BaseModel):
    """Single editable WhatsApp Web chat format template for supplier communication."""

    key: SupplierWhatsAppTemplateKey
    label: str
    body: str
    is_custom: bool = False
    updated_at: datetime | None = None


class SupplierWhatsAppTemplatesResponse(BaseModel):
    """Store-scoped supplier WhatsApp Web templates & supported placeholder tokens."""

    store_id: uuid.UUID
    store_name: str
    placeholders: list[str]
    items: list[SupplierWhatsAppTemplateItem]


class UpdateSupplierWhatsAppTemplateEntry(BaseModel):
    """Payload item to customize a single supplier WhatsApp Web template."""

    model_config = ConfigDict(extra="forbid")

    key: SupplierWhatsAppTemplateKey
    body: str = Field(min_length=5, max_length=1024)


class UpdateSupplierWhatsAppTemplatesRequest(BaseModel):
    """Batch upsert store-customized supplier WhatsApp Web message formats."""

    model_config = ConfigDict(extra="forbid")

    templates: list[UpdateSupplierWhatsAppTemplateEntry] = Field(min_length=1, max_length=10)


class ResetSupplierWhatsAppTemplatesRequest(BaseModel):
    """Reset one or all supplier WhatsApp Web templates back to default Kulakan copy."""

    model_config = ConfigDict(extra="forbid")

    key: SupplierWhatsAppTemplateKey | None = None


class BuildSupplierWhatsAppLinkRequest(BaseModel):
    """Generate a ready-to-open WhatsApp Web URL for a specific store supplier."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID
    template_key: SupplierWhatsAppTemplateKey = SupplierWhatsAppTemplateKey.CONFIRM
    detail: str | None = Field(default=None, max_length=500)
    link: str | None = Field(default=None, max_length=500)
    message_override: str | None = Field(default=None, max_length=1024)


class BuildSupplierWhatsAppLinkResponse(BaseModel):
    """Resolved WhatsApp Web confirmation URL and rendered message for a supplier."""

    supplier_id: uuid.UUID
    supplier_name: str
    phone_e164: str
    whatsapp_phone_verified: bool
    template_key: SupplierWhatsAppTemplateKey
    rendered_message: str
    whatsapp_web_url: str
