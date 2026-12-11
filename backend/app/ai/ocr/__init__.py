"""Image validation, quality assessment, and adaptive OpenCV preprocessing package."""

from app.ai.ocr.confidence_architecture import (
    PROVISIONAL_FIELD_THRESHOLDS,
    THRESHOLDS_CALIBRATED,
    BusinessRuleFinding,
    BusinessValidationAxis,
    ConfidencePolicyMetadata,
    DocumentReviewSummary,
    ExtractionEvaluationBundle,
    ExtractionQualityAxis,
    FieldReviewClassification,
    OCRConfidenceAxis,
    ThreeAxisFieldAssessment,
    evaluate_extraction_quality_and_validation,
)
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
    "BusinessRuleFinding",
    "BusinessValidationAxis",
    "ConfidencePolicyMetadata",
    "DocumentReviewSummary",
    "ExtractionEvaluationBundle",
    "ExtractionQualityAxis",
    "FieldReviewClassification",
    "ImagePreprocessingEngine",
    "ImageQualityAssessor",
    "ImageQualityIssue",
    "ImageQualityReport",
    "OCRConfidenceAxis",
    "PROVISIONAL_FIELD_THRESHOLDS",
    "PreprocessingResult",
    "ReceiptImageValidator",
    "THRESHOLDS_CALIBRATED",
    "ThreeAxisFieldAssessment",
    "ValidatedImagePayload",
    "decode_bytes_to_bgr",
    "detect_image_format_from_magic",
    "evaluate_extraction_quality_and_validation",
    "sanitize_original_filename",
]
