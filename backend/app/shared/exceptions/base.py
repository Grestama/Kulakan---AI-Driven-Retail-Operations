"""Application-level exception hierarchy for centralized error handling."""

from typing import Any

from app.core.security.sanitization import redact_sensitive_text


class AppException(Exception):  # noqa: N818
    """Base application exception carrying structured HTTP error metadata."""

    status_code: int = 500
    error_code: str = "APP_ERROR"

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        details: Any = None,
    ) -> None:
        sanitized_message = redact_sensitive_text(message)
        super().__init__(sanitized_message)
        self.message = sanitized_message
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code
        self.details = details


class ConfigurationError(AppException):
    """Raised when required application configuration is invalid or missing."""

    status_code = 500
    error_code = "CONFIGURATION_ERROR"


class DatabaseConnectionError(AppException):
    """Raised when the database cannot be reached or fails connection checks."""

    status_code = 503
    error_code = "DATABASE_UNAVAILABLE"


class DatabaseOperationError(AppException):
    """Raised when a database operation fails unexpectedly."""

    status_code = 500
    error_code = "DATABASE_ERROR"


class NotFoundError(AppException):
    """Raised when a requested resource does not exist."""

    status_code = 404
    error_code = "NOT_FOUND"


class ConflictError(AppException):
    """Raised when an operation conflicts with existing resource state."""

    status_code = 409
    error_code = "CONFLICT"


class UnauthorizedError(AppException):
    """Raised when authentication is missing or invalid."""

    status_code = 401
    error_code = "UNAUTHORIZED"


class ForbiddenError(AppException):
    """Raised when the authenticated actor lacks permission."""

    status_code = 403
    error_code = "FORBIDDEN"


class ValidationAppError(AppException):
    """Raised when domain validation fails."""

    status_code = 422
    error_code = "VALIDATION_ERROR"


class ExternalServiceError(AppException):
    """Raised when an external integration fails or times out."""

    status_code = 502
    error_code = "EXTERNAL_SERVICE_ERROR"


class RateLimitExceededError(AppException):
    """Raised when a client exceeds an endpoint rate limit."""

    status_code = 429
    error_code = "RATE_LIMIT_EXCEEDED"
