"""Strict Pydantic v2 schemas for Phase 12 Notifications, Alerts & Settings."""

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.notifications.enums import (
    NotificationChannel,
    NotificationSeverity,
    NotificationType,
)


def _reject_bool_int(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Integer setting cannot be a boolean.")
    if isinstance(value, float):
        raise ValueError("Integer setting must be a whole integer.")
    return value


class NotificationResponse(BaseModel):
    """Serialized in-app notification record separating read state from resolution state."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    recipient_user_id: uuid.UUID
    recipient_role: str
    notification_type: NotificationType
    severity: NotificationSeverity
    title: str
    message: str
    related_entity_type: str | None
    related_entity_id: uuid.UUID | None
    deduplication_key: str
    channel: NotificationChannel
    metadata: dict[str, Any] = Field(default_factory=dict)
    is_read: bool
    read_at: datetime | None
    is_resolved: bool
    resolved_at: datetime | None
    resolved_by: uuid.UUID | None
    resolution_reason: str | None
    created_at: datetime
    updated_at: datetime


class NotificationListResponse(BaseModel):
    """Paginated notification inbox list for the authenticated recipient."""

    items: list[NotificationResponse]
    total: int
    unread_count: int
    offset: int
    limit: int


class UnreadNotificationCountResponse(BaseModel):
    """Unread notification counters grouped by type and severity."""

    unread_count: int
    unresolved_count: int
    by_type: dict[str, int] = Field(default_factory=dict)
    by_severity: dict[str, int] = Field(default_factory=dict)


class MarkAllReadResponse(BaseModel):
    """Result summary for marking all notifications of the current user as read."""

    marked_read_count: int
    unread_count: int


class ResolveNotificationRequest(BaseModel):
    """Request payload for manually resolving an active notification."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=255)


class NotificationPreferencesSchema(BaseModel):
    """Non-secret store alert preferences (in-app channel prioritized per PRD §17.4)."""

    model_config = ConfigDict(extra="forbid")

    in_app_enabled: bool = True
    expiry_alerts_enabled: bool = True
    low_stock_alerts_enabled: bool = True
    reconciliation_alerts_enabled: bool = True
    transaction_alerts_enabled: bool = True


class NotificationSettingsResponse(BaseModel):
    """Store alert thresholds & notification preferences (never exposes secrets)."""

    store_id: uuid.UUID
    timezone: str
    expiry_warning_days: int
    default_min_stock_threshold: int | None
    is_default_min_stock_configured: bool
    supported_channels: list[str]
    preferences: NotificationPreferencesSchema
    updated_at: datetime


class UpdateNotificationSettingsRequest(BaseModel):
    """Update configurable expiry threshold, optional default min stock, and preferences."""

    model_config = ConfigDict(extra="forbid")

    expiry_warning_days: int | None = Field(default=None, ge=1, le=365)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    default_min_stock_threshold: int | None = Field(default=None, ge=0, le=1_000_000)
    preferences: NotificationPreferencesSchema | None = None
    store_id: uuid.UUID | None = None

    @field_validator("expiry_warning_days", "default_min_stock_threshold", mode="before")
    @classmethod
    def _validate_int_fields(cls, value: Any) -> Any:
        return _reject_bool_int(value)


class AlertEvaluationRequest(BaseModel):
    """Optional parameters for on-demand store alert evaluation."""

    model_config = ConfigDict(extra="forbid")

    as_of_date: date | None = None
    store_id: uuid.UUID | None = None


class AlertEvaluationResultResponse(BaseModel):
    """Deterministic summary of an idempotent alert evaluation sweep."""

    store_id: uuid.UUID
    evaluated_at: datetime
    as_of_date: date
    created_count: int
    deduplicated_existing_count: int
    auto_resolved_count: int
    expiry_alerts_active: int
    low_stock_alerts_active: int
    reconciliation_alerts_active: int
    unconfigured_min_stock_products_count: int
