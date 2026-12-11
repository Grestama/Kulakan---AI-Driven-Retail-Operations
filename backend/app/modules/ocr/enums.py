"""Canonical Phase 10 Vision OCR & Document Processing enums and lifecycle guards."""

from enum import StrEnum


class OCRDocumentType(StrEnum):
    """Business categories for scanned physical receipts aligned with PRD §8.2c & §9.3."""

    PURCHASE_RECEIPT = "purchase_receipt"
    SUPPLIER_DOCUMENT = "supplier_document"
    CONSIGNMENT_HANDOVER = "consignment_handover"
    EXPENSE_RECEIPT = "expense_receipt"
    UNKNOWN = "unknown"


class OCRDocumentStatus(StrEnum):
    """End-to-end document processing and human verification lifecycle."""

    UPLOADED = "uploaded"
    VALIDATING = "validating"
    PROCESSING = "processing"
    EXTRACTED = "extracted"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"


class ImageQualityStatus(StrEnum):
    """Computer vision readability assessment before OCR execution (FR-019)."""

    NOT_EVALUATED = "not_evaluated"
    ACCEPTABLE = "acceptable"
    WARNING = "warning"
    UNREADABLE = "unreadable"


class OCRExtractionStatus(StrEnum):
    """Processing status of an individual OCR extraction attempt."""

    PROCESSING = "processing"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class FieldValidationStatus(StrEnum):
    """Per-field or per-line validation & human verification state (FR-022)."""

    VALID = "valid"
    LOW_CONFIDENCE = "low_confidence"
    UNREADABLE = "unreadable"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"
    MISMATCH = "mismatch"
    USER_CORRECTED = "user_corrected"
    USER_VERIFIED = "user_verified"


class ConfidenceGranularity(StrEnum):
    """Granularity of confidence score supplied directly by the underlying OCR engine."""

    CHARACTER = "character"
    WORD = "word"
    LINE = "line"
    BLOCK = "block"
    NONE = "none"


class ConfidenceLevel(StrEnum):
    """Phase 4 review classification bucket (provisional thresholds until calibrated)."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    MISSING = "missing"


class HITLReviewStatus(StrEnum):
    """Explicit Human-in-the-Loop review state for a field or line item."""

    UNREVIEWED = "unreviewed"
    NEEDS_REVIEW = "needs_review"
    LOW_CONFIDENCE = "low_confidence"
    MISSING = "missing"
    USER_CORRECTED = "user_corrected"
    APPROVED = "approved"


class OCRFailureCategory(StrEnum):
    """Standardized Phase 4 Section J failure taxonomy for OCR error analysis."""

    BLURRY_IMAGE = "blurry_image"
    CROPPED_RECEIPT = "cropped_receipt"
    INCORRECT_CHARACTER_RECOGNITION = "incorrect_character_recognition"
    NUMERIC_RECOGNITION_ERROR = "numeric_recognition_error"
    TABLE_STRUCTURE_PARSING_ERROR = "table_structure_parsing_error"
    ITEM_MAPPING_ERROR = "item_mapping_error"
    MISSING_INFORMATION = "missing_information"
    INVALID_EXTRACTION = "invalid_extraction"
    PROVIDER_FAILURE = "provider_failure"


class EntityMatchStatus(StrEnum):
    """Master data matching outcome for Products and Suppliers."""

    MATCHED = "matched"
    AMBIGUOUS = "ambiguous"
    NOT_FOUND = "not_found"
    NOT_APPLICABLE = "not_applicable"


class DuplicateDocumentStatus(StrEnum):
    """Duplicate review posture on an OCRDocument (FR-023 P1)."""

    NOT_CHECKED = "not_checked"
    NONE = "none"
    SUSPECTED = "suspected"
    CONFIRMED_DUPLICATE = "confirmed_duplicate"
    CONFIRMED_DISTINCT = "confirmed_distinct"


class DuplicateMatchReviewStatus(StrEnum):
    """Review status of an individual suspected duplicate document pair."""

    SUSPECTED = "suspected"
    CONFIRMED_DUPLICATE = "confirmed_duplicate"
    CONFIRMED_DISTINCT = "confirmed_distinct"


class DownstreamPostingStatus(StrEnum):
    """Explicit bridge tracking post-approval handoff into Phase 5, 6, or 11 services."""

    NOT_POSTED = "not_posted"
    PENDING_DOWNSTREAM_ACTION = "pending_downstream_action"
    POSTED_TO_INVENTORY = "posted_to_inventory"
    POSTED_TO_CONSIGNMENT = "posted_to_consignment"
    READY_FOR_EXPENSE_PHASE11 = "ready_for_expense_phase11"
    POSTING_FAILED = "posting_failed"


EDITABLE_REVIEW_DOCUMENT_STATUSES: frozenset[OCRDocumentStatus] = frozenset(
    {
        OCRDocumentStatus.EXTRACTED,
        OCRDocumentStatus.NEEDS_REVIEW,
    }
)

REPROCESSABLE_DOCUMENT_STATUSES: frozenset[OCRDocumentStatus] = frozenset(
    {
        OCRDocumentStatus.UPLOADED,
        OCRDocumentStatus.EXTRACTED,
        OCRDocumentStatus.NEEDS_REVIEW,
        OCRDocumentStatus.FAILED,
    }
)

VALID_DOCUMENT_TRANSITIONS: dict[OCRDocumentStatus, frozenset[OCRDocumentStatus]] = {
    OCRDocumentStatus.UPLOADED: frozenset(
        {
            OCRDocumentStatus.VALIDATING,
            OCRDocumentStatus.PROCESSING,
            OCRDocumentStatus.REJECTED,
            OCRDocumentStatus.FAILED,
        }
    ),
    OCRDocumentStatus.VALIDATING: frozenset(
        {
            OCRDocumentStatus.PROCESSING,
            OCRDocumentStatus.NEEDS_REVIEW,
            OCRDocumentStatus.FAILED,
            OCRDocumentStatus.REJECTED,
        }
    ),
    OCRDocumentStatus.PROCESSING: frozenset(
        {
            OCRDocumentStatus.EXTRACTED,
            OCRDocumentStatus.NEEDS_REVIEW,
            OCRDocumentStatus.FAILED,
        }
    ),
    OCRDocumentStatus.EXTRACTED: frozenset(
        {
            OCRDocumentStatus.PROCESSING,
            OCRDocumentStatus.NEEDS_REVIEW,
            OCRDocumentStatus.APPROVED,
            OCRDocumentStatus.REJECTED,
        }
    ),
    OCRDocumentStatus.NEEDS_REVIEW: frozenset(
        {
            OCRDocumentStatus.PROCESSING,
            OCRDocumentStatus.EXTRACTED,
            OCRDocumentStatus.APPROVED,
            OCRDocumentStatus.REJECTED,
        }
    ),
    OCRDocumentStatus.FAILED: frozenset(
        {
            OCRDocumentStatus.PROCESSING,
            OCRDocumentStatus.NEEDS_REVIEW,
            OCRDocumentStatus.REJECTED,
        }
    ),
    # Terminal verification decisions — never silently reverted
    OCRDocumentStatus.APPROVED: frozenset(),
    OCRDocumentStatus.REJECTED: frozenset(),
}


def is_valid_document_transition(
    current: OCRDocumentStatus,
    target: OCRDocumentStatus,
) -> bool:
    """Return True only when transitioning OCRDocument from current -> target is valid."""
    return target in VALID_DOCUMENT_TRANSITIONS.get(current, frozenset())
