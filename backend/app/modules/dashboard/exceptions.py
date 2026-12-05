"""Domain exceptions for Phase 12 Operational Dashboard queries."""

from typing import Any

from app.shared.exceptions.base import AppException


class InvalidDashboardFilterError(AppException):
    """Raised when dashboard period filters or query parameters are invalid."""

    status_code = 422
    error_code = "INVALID_DASHBOARD_FILTER"

    def __init__(
        self,
        message: str = "Invalid dashboard query filter.",
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details=details)
