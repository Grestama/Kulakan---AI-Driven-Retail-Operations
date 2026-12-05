"""Canonical Phase 12 Notification enums aligned with PRD FR-035, FR-036 & §17.4."""

from enum import StrEnum


class NotificationType(StrEnum):
    """Supported operational notification categories."""

    EXPIRY_WARNING = "expiry_warning"
    LOW_STOCK = "low_stock"
    RECONCILIATION_REVIEW = "reconciliation_review"
    REPORT_APPROVAL_REQUIRED = "report_approval_required"
    TRANSACTION_STATUS = "transaction_status"


class NotificationSeverity(StrEnum):
    """Severity level guiding operational urgency without altering domain state."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class NotificationChannel(StrEnum):
    """Approved notification delivery channels (in-app prioritized for MVP/Phase 12)."""

    IN_APP = "in_app"
