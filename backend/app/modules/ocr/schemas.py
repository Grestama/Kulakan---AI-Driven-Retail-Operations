"""Strict Pydantic v2 request and response schemas for Phase 10 Vision OCR module."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai.ocr.confidence_architecture import (
    BusinessRuleFinding,
    ConfidencePolicyMetadata,
    DocumentReviewSummary,
    ThreeAxisFieldAssessment,
)
from app.modules.consignment.schemas import ExpirationStatus
from app.modules.ocr.enums import (
    ConfidenceGranularity,
    DownstreamPostingStatus,
    DuplicateDocumentStatus,
    DuplicateMatchReviewStatus,
    EntityMatchStatus,
    FieldValidationStatus,
    ImageQualityStatus,
    OCRDocumentStatus,
    OCRDocumentType,
    OCRExtractionStatus,
    OCRFailureCategory,
)
from app.modules.ocr.validation_rules import DeterministicReceiptValidationResponse


def _reject_bool_or_float_int(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Value must be an integer, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Value must be a whole integer, not a float.")
    return value


def _reject_bool_decimal(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Monetary value must be numeric, not a boolean.")
    return value


class ProcessOCRRequest(BaseModel):
    """Trigger OCR preprocessing, extraction, structuring, and matching for an uploaded document."""

    model_config = ConfigDict(extra="forbid")

    force_reprocess: bool = False


class LineItemCorrectionInput(BaseModel):
    """Human verification edit, addition, or soft-deletion of a single receipt line item."""

    model_config = ConfigDict(extra="forbid")

    line_item_id: uuid.UUID | None = None
    product_name: str | None = Field(default=None, min_length=1, max_length=255)
    quantity: int | None = Field(default=None, ge=1)
    unit: str | None = Field(default=None, max_length=50)
    unit_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    line_total: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    matched_product_id: uuid.UUID | None = None
    clear_matched_product: bool = False
    expiration_status: ExpirationStatus | None = None
    expiration_date: date | None = None
    expiry_source: str | None = Field(default=None, max_length=32)
    expiry_confirmed: bool | None = None
    save_as_alias: bool = False
    delete: bool = False
    failure_category: OCRFailureCategory | None = None
    note: str | None = Field(default=None, max_length=500)

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity(cls, value: Any) -> Any:
        return _reject_bool_or_float_int(value)

    @field_validator("unit_price", "line_total", mode="before")
    @classmethod
    def _validate_prices(cls, value: Any) -> Any:
        return _reject_bool_decimal(value)


class UpdateOCRFieldsRequest(BaseModel):
    """Human corrections on extracted header and line-item data (never mutating raw OCR)."""

    model_config = ConfigDict(extra="forbid")

    document_type: OCRDocumentType | None = None
    document_number: str | None = Field(default=None, max_length=100)
    transaction_date: date | None = None
    supplier_name: str | None = Field(default=None, max_length=200)
    matched_supplier_id: uuid.UUID | None = None
    clear_matched_supplier: bool = False
    grand_total: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    discount_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    tax_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    additional_fee_amount: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    store_info: str | None = Field(default=None, max_length=300)
    receipt_notes: str | None = Field(default=None, max_length=500)
    line_items: list[LineItemCorrectionInput] = Field(default_factory=list, max_length=200)
    failure_category: OCRFailureCategory | None = None
    reason: str | None = Field(default=None, max_length=500)

    @field_validator(
        "grand_total",
        "discount_amount",
        "tax_amount",
        "additional_fee_amount",
        mode="before",
    )
    @classmethod
    def _validate_grand_total(cls, value: Any) -> Any:
        return _reject_bool_decimal(value)


class SubmitVerificationRequest(BaseModel):
    """Mark extracted and corrected document fields as human-verified prior to approval."""

    model_config = ConfigDict(extra="forbid")

    document_type: OCRDocumentType | None = None
    notes: str | None = Field(default=None, max_length=500)


class ApproveOCRDocumentRequest(BaseModel):
    """Explicit human approval to freeze verified data and optionally post downstream."""

    model_config = ConfigDict(extra="forbid")

    document_type: OCRDocumentType | None = None
    post_to_downstream: bool = False
    create_purchase_record: bool = False
    consignment_agreement_id: uuid.UUID | None = None
    confirm_duplicate_override: bool = False
    approval_note: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    idempotent_replay_if_approved: bool = False
    save_confirmed_aliases: bool = True


class QuickCreateSupplierContactRequest(BaseModel):
    """Create a store-owned supplier contact directly from receipt review (no supplier account)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=400)
    notes: str | None = Field(default=None, max_length=500)


class RejectOCRDocumentRequest(BaseModel):
    """Explicit human rejection preventing any downstream inventory/consignment/expense write."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)
    failure_category: OCRFailureCategory | None = None


class ReviewDuplicateMatchRequest(BaseModel):
    """Human confirmation resolving a suspected duplicate warning (FR-023)."""

    model_config = ConfigDict(extra="forbid")

    decision: DuplicateMatchReviewStatus
    note: str | None = Field(default=None, max_length=500)

    @field_validator("decision")
    @classmethod
    def _must_be_resolved_decision(
        cls, value: DuplicateMatchReviewStatus
    ) -> DuplicateMatchReviewStatus:
        if value == DuplicateMatchReviewStatus.SUSPECTED:
            raise ValueError(
                "Duplicate review decision must be 'confirmed_duplicate' or 'confirmed_distinct'."
            )
        return value


class OCRDocumentResponse(BaseModel):
    """Store-scoped document metadata and verification lifecycle summary."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    uploaded_by: uuid.UUID | None
    document_type: OCRDocumentType
    document_type_confirmed: bool
    original_filename: str
    storage_provider: str
    mime_type: str
    file_size_bytes: int
    sha256_checksum: str
    image_width: int | None
    image_height: int | None
    image_quality_status: ImageQualityStatus
    image_quality_report: dict[str, Any] | None
    processing_status: OCRDocumentStatus
    duplicate_status: DuplicateDocumentStatus
    active_extraction_id: uuid.UUID | None
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    rejected_by: uuid.UUID | None
    rejected_at: datetime | None
    rejection_reason: str | None
    downstream_posting_status: DownstreamPostingStatus
    downstream_reference_type: str | None
    downstream_reference_id: str | None
    downstream_posted_at: datetime | None
    retention_policy_code: str | None
    notes: str | None
    raw_file_endpoint: str
    created_at: datetime
    updated_at: datetime


class OCRDocumentListResponse(BaseModel):
    """Paginated store-scoped OCR document listing."""

    items: list[OCRDocumentResponse]
    total: int
    offset: int
    limit: int


class OCRDocumentStatusResponse(BaseModel):
    """Focused processing, quality, verification, duplicate, and downstream status payload."""

    document_id: uuid.UUID
    store_id: uuid.UUID
    document_type: OCRDocumentType
    document_type_confirmed: bool
    processing_status: OCRDocumentStatus
    image_quality_status: ImageQualityStatus
    duplicate_status: DuplicateDocumentStatus
    downstream_posting_status: DownstreamPostingStatus
    downstream_reference_type: str | None
    downstream_reference_id: str | None
    active_extraction_id: uuid.UUID | None
    active_extraction_status: OCRExtractionStatus | None
    attempt_count: int
    requires_human_verification: bool
    is_verified: bool
    is_approved: bool
    is_rejected: bool
    suspected_duplicate_count: int
    last_error_code: str | None
    last_error_message: str | None
    updated_at: datetime


class OCRExtractionRawResponse(BaseModel):
    """Layer 2: Immutable raw OCR output, bounding boxes, and provider metadata."""

    extraction_id: uuid.UUID
    document_id: uuid.UUID
    attempt_number: int
    ocr_provider: str
    ocr_model_version: str | None
    processing_status: OCRExtractionStatus
    raw_extracted_text: str | None
    raw_regions: list[dict[str, Any]]
    preprocessing_metadata: dict[str, Any] | None
    overall_ocr_confidence: Decimal | None
    processing_duration_ms: int | None
    error_code: str | None
    error_message: str | None
    created_at: datetime


class OCRExtractionFieldResponse(BaseModel):
    """Header field separating immutable OCR value from user-corrected effective value."""

    id: uuid.UUID
    field_name: str
    extracted_value: str | None
    normalized_value: str | None
    corrected_value: str | None
    effective_value: str | None
    ocr_confidence: Decimal | None
    confidence_granularity: ConfidenceGranularity = ConfidenceGranularity.NONE
    extraction_confidence: Decimal | None
    source_text: str | None
    bounding_box: dict[str, Any] | None
    validation_status: FieldValidationStatus
    validation_note: str | None
    corrected_by: uuid.UUID | None
    corrected_at: datetime | None


class OCRExtractionLineItemResponse(BaseModel):
    """Receipt line item separating raw OCR values, product match scores, and user edits."""

    id: uuid.UUID
    line_number: int
    raw_line_text: str | None
    extracted_product_name: str | None
    extracted_quantity: int | None
    extracted_unit: str | None = None
    extracted_unit_price: Decimal | None
    extracted_line_total: Decimal | None
    corrected_product_name: str | None
    corrected_quantity: int | None
    corrected_unit: str | None = None
    corrected_unit_price: Decimal | None
    corrected_line_total: Decimal | None
    effective_product_name: str | None
    effective_quantity: int | None
    effective_unit: str | None = None
    effective_unit_price: Decimal | None
    effective_line_total: Decimal | None
    extracted_expiry_date: date | None = None
    expiry_source: str = "none"
    expiry_confirmed: bool = False
    entry_source: str = "ocr"
    expiration_status: ExpirationStatus | None
    expiration_date: date | None
    matched_product_id: uuid.UUID | None
    catalog_product_unit: str | None = None
    product_match_status: EntityMatchStatus
    product_match_score: Decimal | None
    product_match_candidates: list[dict[str, Any]]
    ocr_confidence: Decimal | None
    confidence_granularity: ConfidenceGranularity = ConfidenceGranularity.NONE
    extraction_confidence: Decimal | None
    bounding_box: dict[str, Any] | None
    arithmetic_consistent: bool | None
    validation_status: FieldValidationStatus
    validation_note: str | None
    field_assessments: dict[str, ThreeAxisFieldAssessment] = Field(default_factory=dict)
    is_deleted_by_user: bool
    corrected_by: uuid.UUID | None
    corrected_at: datetime | None


class OCRDuplicateMatchResponse(BaseModel):
    """Single suspected or resolved duplicate document pair with transparent evidence."""

    id: uuid.UUID
    document_id: uuid.UUID
    matched_document_id: uuid.UUID
    matched_original_filename: str | None
    matched_document_status: OCRDocumentStatus | None
    similarity_score: Decimal
    match_reasons: list[str]
    evidence: dict[str, Any] | None
    review_status: DuplicateMatchReviewStatus
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime


class OCRDuplicateListResponse(BaseModel):
    """Duplicate warnings attached to an OCR document."""

    document_id: uuid.UUID
    duplicate_status: DuplicateDocumentStatus
    matches: list[OCRDuplicateMatchResponse]


class OCRStructuredExtractionResponse(BaseModel):
    """Complete structured, user-corrected, and approved data view (Layers 3, 4 & 5)."""

    document: OCRDocumentResponse
    extraction_id: uuid.UUID
    attempt_number: int
    ocr_provider: str
    processing_status: OCRExtractionStatus
    overall_ocr_confidence: Decimal | None
    extracted_document_number: str | None
    extracted_transaction_date: date | None
    extracted_supplier_name: str | None
    matched_supplier_id: uuid.UUID | None
    supplier_match_status: EntityMatchStatus
    supplier_match_score: Decimal | None
    supplier_match_candidates: list[dict[str, Any]]
    extracted_grand_total: Decimal | None
    extracted_discount_amount: Decimal | None = None
    extracted_tax_amount: Decimal | None = None
    extracted_additional_fee: Decimal | None = None
    extracted_store_info: str | None = None
    extracted_notes: str | None = None
    effective_document_number: str | None
    effective_transaction_date: date | None
    effective_supplier_name: str | None
    effective_grand_total: Decimal | None
    effective_discount_amount: Decimal | None = None
    effective_tax_amount: Decimal | None = None
    effective_additional_fee: Decimal | None = None
    effective_store_info: str | None = None
    effective_notes: str | None = None
    computed_active_items_sum: Decimal | None
    expected_net_total: Decimal | None = None
    arithmetic_valid: bool | None
    arithmetic_warnings: list[str]
    thresholds_calibrated: bool = False
    confidence_granularity: ConfidenceGranularity = ConfidenceGranularity.NONE
    confidence_available: bool = False
    confidence_policy: ConfidencePolicyMetadata | None = None
    review_summary: DocumentReviewSummary | None = None
    deterministic_validation: DeterministicReceiptValidationResponse | None = None
    idempotent_replay: bool = False
    header_assessments: dict[str, ThreeAxisFieldAssessment] = Field(default_factory=dict)
    business_rule_findings: list[BusinessRuleFinding] = Field(default_factory=list)
    structured_extraction_snapshot: dict[str, Any] | None
    verified_data_snapshot: dict[str, Any] | None
    fields: list[OCRExtractionFieldResponse]
    line_items: list[OCRExtractionLineItemResponse]
    duplicate_matches: list[OCRDuplicateMatchResponse]


class OCRRevisionHistoryResponse(BaseModel):
    """Append-only audit/revision record for human edits and lifecycle transitions."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    extraction_id: uuid.UUID | None
    action: str
    previous_status: str | None
    new_status: str | None
    changed_fields: dict[str, Any] | None
    reason: str | None
    actor_id: uuid.UUID | None
    created_at: datetime


class OCRProcessingHistoryResponse(BaseModel):
    """Full audit timeline combining extraction attempts and revision history."""

    document_id: uuid.UUID
    extractions: list[OCRExtractionRawResponse]
    revisions: list[OCRRevisionHistoryResponse]


class OCRFieldCorrectionResponse(BaseModel):
    """Immutable append-only field correction audit entry separating raw vs corrected values."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    document_id: uuid.UUID
    extraction_id: uuid.UUID
    line_item_id: uuid.UUID | None
    field_name: str
    original_ocr_value: str | None
    previous_value: str | None
    corrected_value: str | None
    validation_status: FieldValidationStatus
    failure_category: OCRFailureCategory | None
    ocr_confidence_at_edit: Decimal | None
    reason: str | None
    training_consent_status: str
    corrected_by: uuid.UUID | None
    created_at: datetime


class OCRFieldCorrectionListResponse(BaseModel):
    """Store-scoped correction audit log for one OCR receipt document."""

    document_id: uuid.UUID
    corrections: list[OCRFieldCorrectionResponse]


class OCRFailureSummaryItem(BaseModel):
    category: OCRFailureCategory
    label: str
    count: int


class OCRFieldCorrectionStat(BaseModel):
    field_name: str
    correction_count: int


class OCRQualityAnalyticsResponse(BaseModel):
    """Store-scoped Phase 4 HITL quality metrics, failure breakdown & manual fallback telemetry."""

    store_id: uuid.UUID
    total_documents: int
    status_breakdown: dict[str, int]
    approved_count: int
    rejected_count: int
    failed_count: int
    manual_entry_count: int
    manual_entry_rate: float
    total_field_corrections: int
    top_corrected_fields: list[OCRFieldCorrectionStat]
    failure_taxonomy: list[OCRFailureSummaryItem]
    average_review_seconds: float | None
    thresholds_calibrated: bool = False
    privacy_retraining_notice: str
