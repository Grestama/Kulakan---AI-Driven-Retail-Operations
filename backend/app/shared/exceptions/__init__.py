"""Shared application exception definitions package."""

from app.shared.exceptions.base import (
    AppException,
    ConfigurationError,
    ConflictError,
    DatabaseConnectionError,
    DatabaseOperationError,
    ExternalServiceError,
    ForbiddenError,
    NotFoundError,
    RateLimitExceededError,
    UnauthorizedError,
    ValidationAppError,
)
from app.shared.exceptions.handlers import register_exception_handlers
from app.shared.exceptions.middleware import UnhandledExceptionMiddleware

__all__ = [
    "AppException",
    "ConfigurationError",
    "ConflictError",
    "DatabaseConnectionError",
    "DatabaseOperationError",
    "ExternalServiceError",
    "ForbiddenError",
    "NotFoundError",
    "RateLimitExceededError",
    "UnauthorizedError",
    "UnhandledExceptionMiddleware",
    "ValidationAppError",
    "register_exception_handlers",
]
