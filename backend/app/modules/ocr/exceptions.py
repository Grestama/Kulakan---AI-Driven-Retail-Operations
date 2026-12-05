"""Typed domain, storage, image validation, and OCR provider exceptions for Phase 10."""

from app.shared.exceptions.base import (
    ConflictError,
    ExternalServiceError,
    NotFoundError,
    ValidationAppError,
)


class OCRDocumentNotFoundError(NotFoundError):
    """Raised when an OCRDocument, extraction, line item, or duplicate match does not exist."""

    error_code = "OCR_DOCUMENT_NOT_FOUND"


class InvalidOCRDataError(ValidationAppError):
    """Raised when uploaded file, image metadata, or correction payload is invalid."""

    error_code = "INVALID_OCR_DATA"


class UnsupportedImageFormatError(ValidationAppError):
    """Raised when file MIME type or binary magic signature is not a supported image format."""

    error_code = "UNSUPPORTED_IMAGE_FORMAT"


class ImageTooLargeError(ValidationAppError):
    """Raised when uploaded image file exceeds configured byte size or pixel dimensions."""

    status_code = 413
    error_code = "IMAGE_TOO_LARGE"


class CorruptedImageError(ValidationAppError):
    """Raised when an uploaded file is empty, truncated, or fails image decoding."""

    error_code = "CORRUPTED_IMAGE"


class UnreadableImageError(ValidationAppError):
    """Raised when image quality fails mandatory readability criteria (too blurry/dark/cropped)."""

    error_code = "UNREADABLE_IMAGE"


class InvalidOCRStateError(ConflictError):
    """Raised when an operation violates OCR document verification or approval lifecycle."""

    error_code = "INVALID_OCR_STATE"


class OCRIdempotencyConflictError(ConflictError):
    """Raised when an OCR upload idempotency key is reused for a different file/checksum."""

    error_code = "OCR_IDEMPOTENCY_CONFLICT"


class OCRStorageError(ExternalServiceError):
    """Raised when private object storage fails to store, retrieve, or sign a document object."""

    status_code = 503
    error_code = "OCR_STORAGE_UNAVAILABLE"


class OCRProviderNotConfiguredError(ExternalServiceError):
    """Raised when the configured OCR provider lacks required credentials or runtime binaries."""

    status_code = 503
    error_code = "OCR_PROVIDER_UNAVAILABLE"


class OCRInferenceDisabledError(OCRProviderNotConfiguredError):
    """Raised when OCR AI inference is requested while AI_INFERENCE_ENABLED is false."""

    status_code = 503
    error_code = "AI_INFERENCE_DISABLED"


class OCRProviderTimeoutError(ExternalServiceError):
    """Raised when an external or local OCR engine times out."""

    status_code = 504
    error_code = "OCR_PROVIDER_TIMEOUT"


class OCRProviderError(ExternalServiceError):
    """Raised when an OCR provider returns an invalid response or execution failure."""

    status_code = 502
    error_code = "OCR_PROVIDER_ERROR"
