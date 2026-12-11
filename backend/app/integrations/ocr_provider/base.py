"""OCRProvider abstraction and normalized Raw OCR response schemas (Subphase 10.4)."""

from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field


class OCRWordToken(BaseModel):
    """Word-level OCR token retaining native provider probability without synthesis."""

    text: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    bounding_box: list[int] | None = None


class OCRTextRegion(BaseModel):
    """Single detected text region with optional bounding box and provider confidence.

    ``confidence`` MUST stay ``None`` when the underlying OCR engine does not supply one —
    never fabricate synthetic confidence scores.
    """

    text: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    bounding_box: list[int] | None = None  # [x, y, width, height]
    polygon: list[list[float]] | None = None
    line_index: int | None = None
    words: list[OCRWordToken] = Field(default_factory=list)
    confidence_granularity: Literal["character", "word", "line", "block", "none"] = "none"


class OCRProviderResult(BaseModel):
    """Normalized raw OCR extraction response returned by any OCRProvider adapter."""

    provider_name: str
    model_version: str | None = None
    raw_text: str
    regions: list[OCRTextRegion] = Field(default_factory=list)
    overall_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_granularity: Literal["character", "word", "line", "block", "none"] = "none"
    confidence_available: bool = False
    language: str = "id"
    processing_duration_ms: int = 0
    provider_status: Literal["ok", "partial", "empty"] = "ok"
    metadata: dict[str, Any] = Field(default_factory=dict)


class OCRProvider(ABC):
    """Swappable OCR engine interface isolating domain structuring from vendor specifics."""

    provider_name: str = "ocr"
    model_version: str | None = None

    @abstractmethod
    def extract_text(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        language: str = "id",
    ) -> OCRProviderResult:
        """Execute OCR on preprocessed receipt image bytes and return normalized raw output."""
