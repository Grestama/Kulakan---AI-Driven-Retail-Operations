"""Pydantic schemas for the Phase 13 Isolated Supplier Tracking Portal & QR Identity Gate."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.modules.suppliers.validators import CooperationStatus, RelationshipStatus


class SupplierPortalPeriodPreset(StrEnum):
    """Supported period presets strictly scoped to the authenticated supplier's activity."""

    TODAY = "today"
    LAST_7_DAYS = "last_7_days"
    CURRENT_MONTH = "current_month"
    CURRENT_YEAR = "current_year"
    CUSTOM = "custom"


class PublicSupplierQRIdentityResponse(BaseModel):
    """Non-sensitive identity card returned before authentication when scanning a Supplier QR.

    Security contract (Subphase 13.3):
    - NEVER exposes raw database UUIDs, sequential IDs, contact PII, or financial numbers.
    - Explicitly signals ``requires_authentication=True`` so QR scanning alone never grants
      unauthorized access to consignment sales or profit-sharing records.
    """

    model_config = ConfigDict(from_attributes=True)

    valid: bool
    status: Literal["active", "revoked", "inactive", "not_found"]
    platform_name: str = "Kulakan"
    payload_version: str | None = None
    store_name: str | None = None
    supplier_name: str | None = None
    supplier_code: str | None = None
    cooperation_status: CooperationStatus | None = None
    has_portal_account: bool = False
    requires_authentication: Literal[True] = True
    message: str


class VerifyMySupplierQRResponse(BaseModel):
    """Confirmation that a scanned Supplier QR belongs to the authenticated supplier session."""

    verified: Literal[True] = True
    supplier_code: str
    supplier_name: str
    store_name: str
    qr_is_active: bool
    message: str


class SupplierPortalHeaderResponse(BaseModel):
    """Authenticated supplier profile enriched with partner store display name."""

    supplier_id: uuid.UUID
    supplier_code: str
    name: str
    contact_person: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    business_location: str | None = None
    cooperation_status: CooperationStatus
    qr_is_active: bool
    has_qr_identity: bool
    store_name: str
    store_timezone: str


class SupplierPortalKPIResponse(BaseModel):
    """Five primary supplier indicators plus transparent movement & settlement breakdown."""

    units_received_in_period: int
    units_received_total: int
    units_sold_in_period: int
    units_remaining_active: int
    units_returned_in_period: int
    units_damaged_in_period: int
    units_expired_in_period: int
    units_returned_or_damaged_in_period: int
    live_gross_consignment_sales: Decimal
    live_discount_adjustment: Decimal
    live_return_damage_adjustment: Decimal
    live_net_consignment_sales: Decimal
    live_estimated_entitlement: Decimal
    approved_settlement_entitlement: Decimal
    paid_settlement_entitlement: Decimal
    pending_settlement_count: int
    paid_settlement_count: int
    disputed_settlement_count: int
    has_unresolved_terms: bool
    unresolved_terms_notes: list[str]


class SupplierPortalBatchItem(BaseModel):
    """Own consignment batch snapshot with FEFO expiry classification (no store unit_cost)."""

    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    unit: str
    batch_code: str
    batch_reference: str | None = None
    receipt_number: str | None = None
    received_at: datetime
    initial_quantity: int
    remaining_quantity: int
    sold_quantity: int
    returned_quantity: int
    damaged_quantity: int
    expired_quantity: int
    expiry_date: date | None = None
    expiration_status: str
    expiry_state: str
    days_until_expiry: int | None = None
    status: str


class SupplierPortalProductItem(BaseModel):
    """Per-product consignment tracking summary scoped strictly to the supplier."""

    product_id: uuid.UUID
    product_name: str
    category: str
    unit: str
    product_status: str
    relationship_status: RelationshipStatus
    first_received_at: datetime | None = None
    last_received_at: datetime | None = None
    units_received_total: int
    units_received_in_period: int
    units_sold_total: int
    units_sold_in_period: int
    units_remaining_active: int
    units_returned_total: int
    units_returned_in_period: int
    units_damaged_total: int
    units_damaged_in_period: int
    units_expired_total: int
    units_expired_in_period: int
    active_batch_count: int
    nearest_expiry_date: date | None = None
    nearest_expiry_state: str | None = None
    days_until_nearest_expiry: int | None = None
    estimated_net_sales_in_period: Decimal
    estimated_entitlement_in_period: Decimal


class SupplierPortalSaleLineItem(BaseModel):
    """Own verified paid consignment sale slice (no other basket items or store totals)."""

    id: str
    sold_at: datetime | None = None
    transaction_number: str | None = None
    product_id: uuid.UUID
    product_name: str
    batch_code: str | None = None
    quantity: int
    unit_sale_price: Decimal
    gross_amount: Decimal
    net_amount: Decimal
    sharing_scheme: str | None = None
    supplier_rate_pct: Decimal | None = None
    supplier_share_amount: Decimal
    line_type: str
    note: str | None = None


class SupplierPortalActivityItem(BaseModel):
    """Unified chronological activity entry for supplier consignment tracking."""

    id: str
    event_type: Literal[
        "receipt_confirmed",
        "sale_verified",
        "supplier_return",
        "damaged",
        "expired",
        "stock_adjustment",
        "settlement_approved",
        "settlement_paid",
        "settlement_disputed",
    ]
    occurred_at: datetime
    title: str
    description: str
    product_name: str | None = None
    batch_code: str | None = None
    reference_code: str | None = None
    quantity_delta: int | None = None
    amount: Decimal | None = None


class SupplierPortalAgreementItem(BaseModel):
    """Relevant recorded consignment agreement terms for the supplier (no draft leakage)."""

    id: uuid.UUID
    agreement_number: str
    version: int
    status: str
    effective_from: date
    effective_until: date | None = None
    terms_summary: str
    sharing_scheme: Literal["percentage", "fixed_unit_price", "unresolved"]
    supplier_rate_pct: Decimal | None = None
    store_rate_pct: Decimal | None = None
    default_supplier_unit_price: Decimal | None = None
    damage_policy: str
    return_policy: str
    discount_policy: str
    is_terms_valid: bool
    terms_validation_error: str | None = None


class SupplierPortalSettlementItem(BaseModel):
    """Own profit-sharing settlement statement from approved store reports only."""

    id: uuid.UUID
    statement_number: str
    period_start: date
    period_end: date
    currency: str
    status: str
    consignment_units_sold: int
    consignment_units_returned: int
    consignment_units_damaged: int
    gross_consignment_sales: Decimal
    discount_adjustment: Decimal
    return_damage_adjustment: Decimal
    net_consignment_sales: Decimal
    supplier_entitlement_amount: Decimal
    has_unresolved_terms: bool
    settled_at: datetime | None = None
    settlement_method: str | None = None
    settlement_reference: str | None = None
    settlement_note: str | None = None
    created_at: datetime


class SupplierPortalReceiptLineItem(BaseModel):
    """Single item line inside a confirmed digital consignment receipt."""

    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    unit: str
    batch_reference: str | None = None
    quantity_received: int
    quantity_sold: int
    quantity_returned: int
    quantity_damaged: int
    quantity_expired: int
    quantity_remaining: int
    expiration_date: date | None = None
    expiration_status: str


class SupplierPortalReceiptItem(BaseModel):
    """Confirmed digital consignment receipt belonging strictly to the supplier."""

    id: uuid.UUID
    receipt_number: str
    agreement_number: str | None = None
    received_at: datetime
    confirmed_at: datetime | None = None
    inventory_posting_status: str
    notes: str | None = None
    total_units_received: int
    items: list[SupplierPortalReceiptLineItem]


class SupplierPortalMovementItem(BaseModel):
    """Immutable stock movement ledger record for a supplier's own consignment batch."""

    id: uuid.UUID
    occurred_at: datetime
    batch_id: uuid.UUID
    batch_code: str
    movement_type: str
    quantity_change: int
    quantity_before: int
    quantity_after: int
    reference_type: str
    reference_code: str | None = None
    reason: str | None = None
    description: str | None = None


class SupplierPortalOverviewResponse(BaseModel):
    """Complete read-only payload powering all 6 views of the isolated Supplier Portal."""

    currency: str
    period_preset: SupplierPortalPeriodPreset
    period_start: date
    period_end: date
    generated_at: datetime
    expiry_warning_days: int
    unread_notifications_count: int
    profile: SupplierPortalHeaderResponse
    kpis: SupplierPortalKPIResponse
    products: list[SupplierPortalProductItem]
    batches: list[SupplierPortalBatchItem]
    receipts: list[SupplierPortalReceiptItem]
    sales_history: list[SupplierPortalSaleLineItem]
    agreements: list[SupplierPortalAgreementItem]
    settlements: list[SupplierPortalSettlementItem]
    activities: list[SupplierPortalActivityItem]
    operational_disclaimer: str


class SupplierPortalProductLifecycleResponse(BaseModel):
    """Stage counters for Barang Diterima -> Tersedia -> Terjual / Retur / Rusak."""

    received_total: int
    available_active: int
    sold_total: int
    returned_total: int
    damaged_total: int
    expired_total: int
    other_adjustment_net: int


class SupplierPortalProductDetailResponse(BaseModel):
    """Detailed traceability view for a single consigned product owned by the supplier."""

    currency: str
    period_preset: SupplierPortalPeriodPreset
    period_start: date
    period_end: date
    generated_at: datetime
    product: SupplierPortalProductItem
    lifecycle: SupplierPortalProductLifecycleResponse
    batches: list[SupplierPortalBatchItem]
    receipts: list[SupplierPortalReceiptItem]
    sales_history: list[SupplierPortalSaleLineItem]
    movements: list[SupplierPortalMovementItem]
    operational_disclaimer: str
