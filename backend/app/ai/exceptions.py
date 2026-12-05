"""Domain-specific exceptions for Phase 7 Voice AI, Audio, ASR, and NLU pipelines."""

from app.shared.exceptions.base import AppException, ExternalServiceError, ValidationAppError


class EmptyAudioError(ValidationAppError):
    """Raised when an uploaded audio payload contains zero bytes or silent/empty data."""

    status_code = 422
    error_code = "EMPTY_AUDIO"


class AudioTooLargeError(AppException):
    """Raised when an uploaded audio payload exceeds the configured maximum byte size."""

    status_code = 413
    error_code = "AUDIO_TOO_LARGE"


class UnsupportedAudioFormatError(AppException):
    """Raised when an uploaded file is not a supported audio format based on file content."""

    status_code = 415
    error_code = "UNSUPPORTED_AUDIO_FORMAT"


class InvalidAudioError(ValidationAppError):
    """Raised when an audio file is corrupted, truncated, or violates duration constraints."""

    status_code = 422
    error_code = "INVALID_AUDIO"


class ASRTimeoutError(ExternalServiceError):
    """Raised when the configured ASR provider exceeds its configured timeout."""

    status_code = 504
    error_code = "ASR_TIMEOUT"


class ASRProviderUnavailableError(ExternalServiceError):
    """Raised when the ASR provider is unconfigured, unreachable, or temporarily unavailable."""

    status_code = 503
    error_code = "ASR_PROVIDER_UNAVAILABLE"


class AIInferenceDisabledError(ASRProviderUnavailableError):
    """Raised when AI inference is requested while AI_INFERENCE_ENABLED is false."""

    status_code = 503
    error_code = "AI_INFERENCE_DISABLED"


class ASRTranscriptionError(ExternalServiceError):
    """Raised when the ASR provider returns an invalid response or transcription failure."""

    status_code = 502
    error_code = "ASR_TRANSCRIPTION_FAILED"


class NLUProviderError(ExternalServiceError):
    """Raised when an external NLU provider fails, times out, or is unavailable."""

    status_code = 502
    error_code = "NLU_PROCESSING_FAILED"


class NLUInvalidOutputError(ExternalServiceError):
    """Raised when an LLM/NLU provider produces malformed JSON or schema-invalid output."""

    status_code = 502
    error_code = "NLU_INVALID_OUTPUT"
