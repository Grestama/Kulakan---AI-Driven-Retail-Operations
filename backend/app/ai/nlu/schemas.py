"""Pydantic schemas for Subphase 7.3 Natural Language Understanding (NLU)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class VoiceIntent(StrEnum):
    """Recognized cashier voice intents for Phase 7 Voice-to-Transaction."""

    ADD_TO_CART = "ADD_TO_CART"
    UNKNOWN = "UNKNOWN"


class QuantityValidationStatus(StrEnum):
    """Explicit validation state for extracted item quantities (never guessed)."""

    VALID = "valid"
    MISSING = "missing"
    INVALID_ZERO = "invalid_zero"
    INVALID_NEGATIVE = "invalid_negative"
    FRACTIONAL_UNSUPPORTED = "fractional_unsupported"
    AMBIGUOUS = "ambiguous"
    INVALID_OUT_OF_RANGE = "invalid_out_of_range"


class ExtractedVoiceItem(BaseModel):
    """Single extracted product mention and validated quantity before catalog matching.

    Intentionally excludes product_id, price, subtotal, and total (PRD Section 12.2d & 16.1).
    """

    model_config = ConfigDict(extra="forbid")

    product_mention: str
    original_phrase: str
    quantity: int | None = Field(default=None, ge=1)
    quantity_raw: str | None = None
    quantity_status: QuantityValidationStatus
    unit_mention: str | None = None
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    validation_issues: list[str] = Field(default_factory=list)


class NLUResult(BaseModel):
    """Structured NLU extraction output ready for Product Entity Matching (Subphase 7.4)."""

    model_config = ConfigDict(extra="forbid")

    raw_transcript: str
    normalized_transcript: str
    intent: VoiceIntent
    items: list[ExtractedVoiceItem] = Field(default_factory=list)
    provider_name: str
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)
