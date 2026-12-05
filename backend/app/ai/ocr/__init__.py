"""Image validation, quality assessment, and adaptive OpenCV preprocessing package."""

from app.ai.ocr.image_validator import (
    ReceiptImageValidator,
    detect_image_format_from_magic,
    sanitize_original_filename,
)
from app.ai.ocr.preprocessor import ImagePreprocessingEngine
from app.ai.ocr.quality_assessor import ImageQualityAssessor, decode_bytes_to_bgr
from app.ai.ocr.schemas import (
    ImageQualityIssue,
    ImageQualityReport,
    PreprocessingResult,
    ValidatedImagePayload,
)

__all__ = [
    "ImagePreprocessingEngine",
    "ImageQualityAssessor",
    "ImageQualityIssue",
    "ImageQualityReport",
    "PreprocessingResult",
    "ReceiptImageValidator",
    "ValidatedImagePayload",
    "decode_bytes_to_bgr",
    "detect_image_format_from_magic",
    "sanitize_original_filename",
]
