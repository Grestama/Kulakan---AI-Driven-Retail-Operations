"""Pydantic v2 schemas for Phase 12I Jejak Nota (Evidence Traceability)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class TraceBatchSummary(BaseModel):
    batch_id: uuid.UUID
    batch_code: str
    product_id: uuid.UUID
    product_name: str
    supplier_id: uuid.UUID | None = None
    supplier_name: str | None = None
    initial_quantity: int
    remaining_quantity: int
    unit_snapshot: str
    unit_cost: Decimal | None = None
    expiry_date: date | None = None
    expiration_status: str
    expiry_source: str = "none"
    expiry_confirmed: bool = False
    status: str
    origin_classification: str
    received_at: datetime


class TracePurchaseSummary(BaseModel):
    purchase_id: uuid.UUID
    purchase_number: str
    invoice_number: str | None = None
    transaction_date: date | None = None
    supplier_id: uuid.UUID | None = None
    supplier_name: str | None = None
    total_amount: Decimal | None = None
    status: str
    source_type: str
    confirmed_by: uuid.UUID | None = None
    confirmed_at: datetime | None = None


class TracePurchaseItemSummary(BaseModel):
    purchase_item_id: uuid.UUID
    line_number: int
    raw_item_name: str | None = None
    normalized_item_name: str
    quantity: Decimal
    unit: str
    unit_price: Decimal | None = None
    subtotal: Decimal | None = None
    expiry_date: date | None = None
    expiry_source: str = "none"


class TraceReceiptSummary(BaseModel):
    document_id: uuid.UUID
    original_filename: str
    mime_type: str
    raw_file_endpoint: str
    processing_status: str
    ocr_provider: str | None = None
    raw_extracted_text: str | None = None
    uploaded_by: uuid.UUID | None = None
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    created_at: datetime


class TraceReceiptLineSummary(BaseModel):
    line_item_id: uuid.UUID
    line_number: int
    raw_line_text: str | None = None
    extracted_product_name: str | None = None
    corrected_product_name: str | None = None
    extracted_quantity: int | None = None
    corrected_quantity: int | None = None
    extracted_unit: str | None = None
    corrected_unit: str | None = None
    extracted_unit_price: Decimal | None = None
    corrected_unit_price: Decimal | None = None
    extracted_expiry_date: date | None = None
    expiration_date: date | None = None
    expiry_source: str = "none"
    expiry_confirmed: bool = False
    entry_source: str = "ocr"


class TraceCorrectionItem(BaseModel):
    id: uuid.UUID
    field_name: str
    original_ocr_value: str | None = None
    previous_value: str | None = None
    corrected_value: str | None = None
    reason: str | None = None
    corrected_by: uuid.UUID | None = None
    created_at: datetime


class TraceAuditEntry(BaseModel):
    id: uuid.UUID
    action: str
    entity_type: str
    entity_id: uuid.UUID
    actor_id: uuid.UUID | None = None
    actor_role: str | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime


class TracePriceComparisonEvidence(BaseModel):
    alert_id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    supplier_id: uuid.UUID | None = None
    supplier_name: str | None = None
    comparison_basis: str
    previous_unit_price: Decimal
    current_unit_price: Decimal
    delta_amount: Decimal
    delta_pct: Decimal
    unit: str
    previous_purchase: TracePurchaseSummary | None = None
    previous_receipt: TraceReceiptSummary | None = None


class EvidenceTraceResponse(BaseModel):
    """Unified Jejak Nota (Evidence Traceability) response behind every 'Dasar' button."""

    source_type: str  # batch | notification | price_alert | purchase
    source_id: uuid.UUID
    store_id: uuid.UUID
    title: str
    summary: str
    rule_explanation: str
    evidence_complete: bool
    missing_evidence_notes: list[str] = Field(default_factory=list)
    batch: TraceBatchSummary | None = None
    purchase: TracePurchaseSummary | None = None
    purchase_item: TracePurchaseItemSummary | None = None
    receipt: TraceReceiptSummary | None = None
    receipt_line: TraceReceiptLineSummary | None = None
    price_comparison: TracePriceComparisonEvidence | None = None
    related_batches: list[TraceBatchSummary] = Field(default_factory=list)
    corrections: list[TraceCorrectionItem] = Field(default_factory=list)
    approval_logs: list[TraceAuditEntry] = Field(default_factory=list)
