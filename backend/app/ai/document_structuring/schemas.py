"""Structured extraction & master data matching schemas (Subphases 10.5–10.6)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.ocr.enums import (
    ConfidenceGranularity,
    EntityMatchStatus,
    FieldValidationStatus,
    OCRDocumentType,
)


class ExtractedFieldDTO(BaseModel):
    """Structured header/summary field preserving raw OCR, normalization, and separate scores."""

    field_name: str
    extracted_value: str | None = None
    normalized_value: str | None = None
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_granularity: ConfidenceGranularity = ConfidenceGranularity.NONE
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    source_text: str | None = None
    bounding_box: list[int] | None = None
    validation_status: FieldValidationStatus = FieldValidationStatus.VALID
    validation_note: str | None = None


class ProductCandidateDTO(BaseModel):
    """Master catalog candidate surfaced during OCR product matching."""

    product_id: uuid.UUID
    product_name: str
    category: str
    unit: str
    matched_term: str
    matching_method: str
    similarity_score: float


class ExtractedLineItemDTO(BaseModel):
    """Single parsed receipt line item with separate OCR, extraction & product-match scores."""

    line_number: int
    raw_line_text: str
    product_name: str | None = None
    quantity: int | None = None
    unit: str | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None
    explicit_expiry_date: date | None = None
    expiry_source: Literal["none", "ocr_explicit", "manual"] = "none"
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_granularity: ConfidenceGranularity = ConfidenceGranularity.NONE
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    bounding_box: list[int] | None = None
    arithmetic_consistent: bool | None = None
    validation_status: FieldValidationStatus = FieldValidationStatus.VALID
    validation_note: str | None = None
    matched_product_id: uuid.UUID | None = None
    product_match_status: EntityMatchStatus = EntityMatchStatus.NOT_FOUND
    product_match_score: float | None = None
    product_match_candidates: list[ProductCandidateDTO] = Field(default_factory=list)


class SupplierCandidateDTO(BaseModel):
    """Master supplier candidate surfaced during OCR supplier matching."""

    supplier_id: uuid.UUID
    supplier_code: str
    supplier_name: str
    similarity_score: float
    matching_method: str


class SupplierMatchResultDTO(BaseModel):
    """Result of matching OCR-extracted supplier identity against active store suppliers."""

    extracted_name: str | None = None
    status: EntityMatchStatus = EntityMatchStatus.NOT_APPLICABLE
    matched_supplier_id: uuid.UUID | None = None
    matched_supplier_name: str | None = None
    supplier_match_score: float | None = None
    candidates: list[SupplierCandidateDTO] = Field(default_factory=list)
    reason: str | None = None


class StructuredReceiptResult(BaseModel):
    """Complete deterministic structuring + arithmetic + master-data matching output."""

    inferred_document_type: OCRDocumentType = OCRDocumentType.UNKNOWN
    document_type_ambiguous: bool = True
    transaction_date: date | None = None
    date_ambiguous: bool = False
    date_candidates: list[date] = Field(default_factory=list)
    document_number: str | None = None
    supplier_name: str | None = None
    store_info: str | None = None
    receipt_notes: str | None = None
    discount_amount: Decimal | None = None
    tax_amount: Decimal | None = None
    additional_fee_amount: Decimal | None = None
    grand_total: Decimal | None = None
    computed_items_sum: Decimal | None = None
    expected_net_total: Decimal | None = None
    arithmetic_valid: bool | None = None
    arithmetic_warnings: list[str] = Field(default_factory=list)
    fields: list[ExtractedFieldDTO] = Field(default_factory=list)
    items: list[ExtractedLineItemDTO] = Field(default_factory=list)
    supplier_match: SupplierMatchResultDTO = Field(default_factory=SupplierMatchResultDTO)
    needs_review_reasons: list[str] = Field(default_factory=list)
    confidence_granularity: ConfidenceGranularity = ConfidenceGranularity.NONE
    confidence_available: bool = False
    thresholds_calibrated: bool = False
