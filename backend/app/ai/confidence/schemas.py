"""Schemas for Subphase 7.5 Confidence Evaluation & Human Confirmation readiness."""

import uuid
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.ai.nlu.schemas import QuantityValidationStatus
from app.ai.product_matching.schemas import (
    MatchingMethod,
    MatchStatus,
    ProductMatchCandidate,
)


class VoiceProcessingStatus(StrEnum):
    """Lifecycle and review status of a Voice AI processing result."""

    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
    FAILED = "FAILED"


class ConfidenceAvailability(StrEnum):
    """Explicit indicator whether a component confidence metric is actually provided."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class ASRConfidenceReport(BaseModel):
    """Speech-to-Text confidence separated cleanly from NLU and matching scores."""

    model_config = ConfigDict(extra="forbid")

    score: float | None = Field(default=None, ge=0.0, le=1.0)
    availability: ConfidenceAvailability
    note: str


class ItemConfidenceReport(BaseModel):
    """Distinct confidence & uncalibrated score signals for a single extracted item."""

    model_config = ConfigDict(extra="forbid")

    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    extraction_confidence_availability: ConfidenceAvailability
    matching_score: float | None = Field(default=None, ge=0.0, le=1.0)
    matching_score_calibrated: bool = False
    needs_attention: bool
    attention_reasons: list[str] = Field(default_factory=list)


class CorrectionSuggestion(BaseModel):
    """Structured guidance enabling cashier review & correction in Phase 8/14 UI."""

    model_config = ConfigDict(extra="forbid")

    action: str
    message: str
    editable_fields: list[str] = Field(default_factory=list)


class EvaluatedVoiceItem(BaseModel):
    """Confirmation-ready voice item (intentionally excludes price/subtotal/total)."""

    model_config = ConfigDict(extra="forbid")

    product_mention: str
    original_phrase: str
    quantity: int | None = Field(default=None, ge=1)
    quantity_raw: str | None = None
    quantity_status: QuantityValidationStatus
    unit_mention: str | None = None
    match_status: MatchStatus
    matched_product_id: uuid.UUID | None = None
    matched_product_name: str | None = None
    matched_product_unit: str | None = None
    matched_product_category: str | None = None
    matching_method: MatchingMethod
    candidates: list[ProductMatchCandidate] = Field(default_factory=list)
    confidence: ItemConfidenceReport
    correction: CorrectionSuggestion
    ready_for_cart_draft: bool


class VoiceEvaluationSummary(BaseModel):
    """Aggregated confidence evaluation and confirmation decision for cashier review."""

    model_config = ConfigDict(extra="forbid")

    status: VoiceProcessingStatus
    requires_human_confirmation: bool = True
    thresholds_calibrated: bool = False
    calibration_note: str
    asr_confidence: ASRConfidenceReport
    total_items: int = Field(ge=0)
    matched_items: int = Field(ge=0)
    ambiguous_items: int = Field(ge=0)
    not_found_items: int = Field(ge=0)
    invalid_quantity_items: int = Field(ge=0)
    items: list[EvaluatedVoiceItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)
