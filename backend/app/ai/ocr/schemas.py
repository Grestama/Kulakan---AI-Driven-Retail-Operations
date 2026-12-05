"""Typed schemas for Phase 10 Receipt Image Validation, Quality Assessment & Preprocessing."""

from pydantic import BaseModel, ConfigDict, Field

from app.modules.ocr.enums import ImageQualityStatus


class ValidatedImagePayload(BaseModel):
    """Result of strict binary image validation before storage or CV processing."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    data: bytes
    detected_format: str
    mime_type: str
    extension: str
    size_bytes: int
    width: int
    height: int
    sha256_checksum: str
    exif_orientation: int | None = None
    sanitized_filename: str


class ImageQualityIssue(BaseModel):
    """Single actionable image quality diagnostic for the user."""

    code: str
    severity: str  # "warning" | "blocking"
    message: str
    recommended_action: str


class ImageQualityReport(BaseModel):
    """Computer vision readability assessment produced prior to OCR (FR-019)."""

    status: ImageQualityStatus
    blur_score: float
    mean_brightness: float
    contrast_std: float
    estimated_skew_degrees: float
    border_clip_edges: list[str] = Field(default_factory=list)
    exif_orientation: int | None = None
    width: int
    height: int
    issues: list[ImageQualityIssue] = Field(default_factory=list)
    metrics_are_heuristic: bool = True


class PreprocessingResult(BaseModel):
    """Output of adaptive OpenCV preprocessing keeping the original document untouched."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    image_bytes: bytes
    mime_type: str = "image/png"
    width: int
    height: int
    applied_steps: list[str] = Field(default_factory=list)
    skipped_steps: list[str] = Field(default_factory=list)
    used_original: bool = False
    duration_ms: int
    memory_estimate_bytes: int
    detected_document_bounds: list[int] | None = None
