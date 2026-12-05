"""Domain exceptions for Phase 12 Notification & Alert Settings."""

from typing import Any

from app.shared.exceptions.base import AppException


class NotificationNotFoundError(AppException):
    """Raised when a requested notification record does not exist."""

    status_code = 404
    error_code = "NOTIFICATION_NOT_FOUND"

    def __init__(
        self,
        message: str = "Notification was not found.",
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details=details)


class InvalidNotificationDataError(AppException):
    """Raised when notification filter or alert configuration inputs are invalid."""

    status_code = 422
    error_code = "INVALID_NOTIFICATION_DATA"

    def __init__(
        self,
        message: str = "Invalid notification configuration or query parameters.",
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details=details)
