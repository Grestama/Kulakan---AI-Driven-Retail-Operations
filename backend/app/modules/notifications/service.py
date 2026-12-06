"""Notification lifecycle, inbox management, deduplication, and settings service (Phase 12)."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission, UserRole
from app.db.models.notification import Notification
from app.integrations.notification_provider import (
    InAppNotificationProvider,
    NotificationDeliveryProvider,
)
from app.modules.audit.service import AuditService
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    MAX_EXPIRY_WARNING_DAYS,
    MIN_EXPIRY_WARNING_DAYS,
    resolve_timezone,
    validate_timezone_name,
)
from app.modules.notifications.enums import (
    NotificationChannel,
    NotificationSeverity,
    NotificationType,
)
from app.modules.notifications.exceptions import (
    InvalidNotificationDataError,
    NotificationNotFoundError,
)
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.schemas import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationPreferencesSchema,
    NotificationResponse,
    NotificationSettingsResponse,
    ResolveNotificationRequest,
    UnreadNotificationCountResponse,
    UpdateNotificationSettingsRequest,
)
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError, NotFoundError


def to_notification_response(record: Notification) -> NotificationResponse:
    """Serialize ORM Notification into a safe API response DTO."""
    return NotificationResponse(
        id=record.id,
        store_id=record.store_id,
        recipient_user_id=record.recipient_user_id,
        recipient_role=record.recipient_role,
        notification_type=NotificationType(record.notification_type),
        severity=NotificationSeverity(record.severity),
        title=record.title,
        message=record.message,
        related_entity_type=record.related_entity_type,
        related_entity_id=record.related_entity_id,
        deduplication_key=record.deduplication_key,
        channel=NotificationChannel(record.channel),
        metadata=dict(record.metadata_json or {}),
        is_read=record.is_read,
        read_at=record.read_at,
        is_resolved=record.resolved_at is not None,
        resolved_at=record.resolved_at,
        resolved_by=record.resolved_by,
        resolution_reason=record.resolution_reason,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def parse_store_preferences(raw: dict[str, Any] | None) -> NotificationPreferencesSchema:
    """Return validated store notification preferences with safe in-app defaults."""
    if not raw:
        return NotificationPreferencesSchema()
    allowed = {
        k: v
        for k, v in raw.items()
        if k
        in {
            "in_app_enabled",
            "expiry_alerts_enabled",
            "low_stock_alerts_enabled",
            "reconciliation_alerts_enabled",
            "transaction_alerts_enabled",
        }
    }
    return NotificationPreferencesSchema(**allowed)


class NotificationService:
    """Manages persistent in-app notifications, deduplication, and store alert settings."""

    def __init__(
        self,
        session: Session,
        *,
        provider: NotificationDeliveryProvider | None = None,
    ) -> None:
        self._session = session
        self._repo = NotificationRepository(session)
        self._audit = AuditService(session)
        self._provider = provider or InAppNotificationProvider()

    def _resolve_actor_store_id(self, actor: AuthContext) -> uuid.UUID:
        if actor.store_id is None:
            raise ForbiddenError("Account is not associated with an active store.")
        return actor.store_id

    # ---- Idempotent Internal Creation & Resolution Helpers ----

    def create_or_keep_alert(
        self,
        *,
        store_id: uuid.UUID,
        recipient_user_id: uuid.UUID,
        recipient_role: str,
        notification_type: NotificationType,
        severity: NotificationSeverity,
        title: str,
        message: str,
        deduplication_key: str,
        related_entity_type: str | None = None,
        related_entity_id: uuid.UUID | None = None,
        metadata: dict[str, Any] | None = None,
        existing_active_map: dict[tuple[uuid.UUID, str], Notification] | None = None,
    ) -> tuple[Notification, bool]:
        """Idempotently persist an active notification; never duplicates an unresolved alert.

        When ``existing_active_map`` is provided by a batch evaluator, active
        deduplication keys are checked in-memory first while keeping the
        ``begin_nested()`` + ``IntegrityError`` race guard intact.

        Returns ``(notification, created_new)``.
        """
        normalized_dedup_key = deduplication_key[:255]
        map_key = (recipient_user_id, normalized_dedup_key)
        if existing_active_map is not None:
            existing = existing_active_map.get(map_key)
        else:
            existing = self._repo.get_active_by_dedup_key(
                store_id=store_id,
                recipient_user_id=recipient_user_id,
                deduplication_key=deduplication_key,
            )
        if existing is not None:
            # Update live metadata/severity in-place if escalated, preserving read status & ID
            if severity == NotificationSeverity.CRITICAL and existing.severity != "critical":
                existing.severity = severity.value
                existing.title = title[:200]
                existing.message = message[:1000]
            if metadata is not None and existing.metadata_json != metadata:
                existing.metadata_json = metadata
            return existing, False

        notification = Notification(
            store_id=store_id,
            recipient_user_id=recipient_user_id,
            recipient_role=recipient_role,
            notification_type=notification_type.value,
            severity=severity.value,
            title=title[:200],
            message=message[:1000],
            related_entity_type=related_entity_type,
            related_entity_id=related_entity_id,
            deduplication_key=normalized_dedup_key,
            channel=NotificationChannel.IN_APP.value,
            metadata_json=metadata,
            is_read=False,
            read_at=None,
            resolved_at=None,
        )
        try:
            with self._session.begin_nested():
                self._session.add(notification)
                self._session.flush()
        except IntegrityError:
            raced = self._repo.get_active_by_dedup_key(
                store_id=store_id,
                recipient_user_id=recipient_user_id,
                deduplication_key=normalized_dedup_key,
            )
            if raced is not None:
                if existing_active_map is not None:
                    existing_active_map[map_key] = raced
                return raced, False
            raise

        if existing_active_map is not None:
            existing_active_map[map_key] = notification

        self._provider.deliver(
            recipient_user_id=str(recipient_user_id),
            title=notification.title,
            message=notification.message,
            metadata=metadata,
        )
        return notification, True

    def resolve_stale_alerts(
        self,
        *,
        store_id: uuid.UUID,
        notification_types: tuple[NotificationType, ...],
        active_recipient_keys: set[tuple[uuid.UUID, str]],
        reason: str,
        key_prefix: str | None = None,
        preloaded_active_rows: list[Notification] | None = None,
    ) -> int:
        """Auto-resolve active alerts whose underlying condition no longer holds."""
        now = datetime.now(UTC)
        active_rows = (
            preloaded_active_rows
            if preloaded_active_rows is not None
            else self._repo.list_active_for_store_types(
                store_id=store_id,
                notification_types=notification_types,
            )
        )
        resolved = 0
        for row in active_rows:
            if row.resolved_at is not None:
                continue
            if key_prefix is not None and not row.deduplication_key.startswith(key_prefix):
                continue
            if (row.recipient_user_id, row.deduplication_key) not in active_recipient_keys:
                row.resolved_at = now
                row.resolution_reason = reason[:255]
                resolved += 1
        return resolved

    # ---- Recipient Inbox APIs ----

    def list_notifications(
        self,
        actor: AuthContext,
        *,
        notification_type: NotificationType | None = None,
        severity: NotificationSeverity | None = None,
        is_read: bool | None = None,
        is_resolved: bool | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> NotificationListResponse:
        """List notifications strictly belonging to the authenticated recipient in their store."""
        if not actor.has_permission(Permission.NOTIFICATIONS_READ):
            raise ForbiddenError("Insufficient permissions to access notifications.")
        store_id = self._resolve_actor_store_id(actor)
        store = self._repo.get_store_by_id(store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE

        start_utc: datetime | None = None
        end_utc: datetime | None = None
        if period_start is not None and period_end is not None and period_end < period_start:
            raise InvalidNotificationDataError(
                "period_end tidak boleh lebih awal dari period_start."
            )
        if period_start is not None:
            tz = resolve_timezone(tz_name)
            start_utc = datetime.combine(period_start, time.min, tzinfo=tz).astimezone(UTC)
        if period_end is not None:
            tz = resolve_timezone(tz_name)
            end_utc = datetime.combine(
                period_end + timedelta(days=1), time.min, tzinfo=tz
            ).astimezone(UTC)

        items, total, unread_count = self._repo.list_recipient_notifications(
            store_id=store_id,
            recipient_user_id=actor.user_id,
            notification_type=notification_type,
            severity=severity,
            is_read=is_read,
            is_resolved=is_resolved,
            start_utc=start_utc,
            end_utc=end_utc,
            offset=offset,
            limit=limit,
        )
        return NotificationListResponse(
            items=[to_notification_response(item) for item in items],
            total=total,
            unread_count=unread_count,
            offset=offset,
            limit=limit,
        )

    def get_unread_count(self, actor: AuthContext) -> UnreadNotificationCountResponse:
        """Return unread and unresolved notification counts for the current recipient."""
        if not actor.has_permission(Permission.NOTIFICATIONS_READ):
            raise ForbiddenError("Insufficient permissions to view notification counts.")
        store_id = self._resolve_actor_store_id(actor)
        unread, unresolved, by_type, by_severity = self._repo.get_unread_breakdown(
            store_id=store_id,
            recipient_user_id=actor.user_id,
        )
        return UnreadNotificationCountResponse(
            unread_count=unread,
            unresolved_count=unresolved,
            by_type=by_type,
            by_severity=by_severity,
        )

    def mark_as_read(
        self,
        actor: AuthContext,
        notification_id: uuid.UUID,
    ) -> NotificationResponse:
        """Mark a single notification as read without resolving the underlying operational alert."""
        if not actor.has_permission(Permission.NOTIFICATIONS_READ):
            raise ForbiddenError("Insufficient permissions to update notifications.")
        store_id = self._resolve_actor_store_id(actor)
        record = self._repo.get_by_id(notification_id)
        if record is None:
            raise NotificationNotFoundError("Notification was not found.")
        if record.store_id != store_id or record.recipient_user_id != actor.user_id:
            raise ForbiddenError("You can only mark your own store notifications as read.")

        if not record.is_read:
            now = datetime.now(UTC)
            record.is_read = True
            record.read_at = now
            self._session.commit()
            self._session.refresh(record)
        return to_notification_response(record)

    def mark_all_as_read(self, actor: AuthContext) -> MarkAllReadResponse:
        """Mark all unread notifications belonging to the authenticated recipient as read."""
        if not actor.has_permission(Permission.NOTIFICATIONS_READ):
            raise ForbiddenError("Insufficient permissions to update notifications.")
        store_id = self._resolve_actor_store_id(actor)
        now = datetime.now(UTC)
        updated = self._repo.mark_all_as_read(
            store_id=store_id,
            recipient_user_id=actor.user_id,
            read_at=now,
        )
        self._session.commit()
        return MarkAllReadResponse(marked_read_count=updated, unread_count=0)

    def resolve_notification(
        self,
        actor: AuthContext,
        notification_id: uuid.UUID,
        payload: ResolveNotificationRequest,
    ) -> NotificationResponse:
        """Explicitly mark an active store notification as resolved (separate from read state)."""
        if not actor.has_permission(Permission.NOTIFICATIONS_MANAGE):
            raise ForbiddenError("Insufficient permissions to resolve operational alerts.")
        record = self._repo.get_by_id(notification_id)
        if record is None:
            raise NotificationNotFoundError("Notification was not found.")
        assert_same_store(actor, record.store_id)

        cleaned_reason = clean_display_text(
            payload.reason,
            field_name="Resolution reason",
            max_length=255,
        )
        if record.resolved_at is None:
            now = datetime.now(UTC)
            record.resolved_at = now
            record.resolved_by = actor.user_id
            record.resolution_reason = cleaned_reason
            self._audit.record_event(
                store_id=record.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="notification.resolved",
                entity_type="notification",
                entity_id=record.id,
                previous_value={"resolved_at": None},
                new_value={"resolved_at": now.isoformat(), "reason": cleaned_reason},
                metadata={
                    "notification_type": record.notification_type,
                    "deduplication_key": record.deduplication_key,
                },
            )
            self._session.commit()
            self._audit.emit_committed_events()
            self._session.refresh(record)
        return to_notification_response(record)

    # ---- Notification & Alert Threshold Settings (Step 7.5) ----

    def get_notification_settings(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID | None = None,
    ) -> NotificationSettingsResponse:
        """Read configurable store alert thresholds and in-app notification preferences."""
        if not (
            actor.has_permission(Permission.NOTIFICATIONS_MANAGE)
            or actor.has_permission(Permission.DASHBOARD_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view notification settings.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        store = self._repo.get_store_by_id(scoped_store_id)
        if store is None:
            raise NotFoundError("Store was not found.")
        prefs = parse_store_preferences(store.notification_preferences_json)
        return NotificationSettingsResponse(
            store_id=store.id,
            timezone=store.timezone,
            expiry_warning_days=store.expiry_warning_days,
            default_min_stock_threshold=store.default_min_stock_threshold,
            is_default_min_stock_configured=store.default_min_stock_threshold is not None,
            supported_channels=[NotificationChannel.IN_APP.value],
            preferences=prefs,
            updated_at=store.updated_at,
        )

    def update_notification_settings(
        self,
        actor: AuthContext,
        payload: UpdateNotificationSettingsRequest,
    ) -> NotificationSettingsResponse:
        """Update configurable expiry threshold, default critical stock threshold & preferences."""
        if not actor.has_permission(Permission.NOTIFICATIONS_MANAGE):
            raise ForbiddenError("Insufficient permissions to update notification settings.")
        if actor.role == UserRole.SUPPLIER:
            raise ForbiddenError("Suppliers cannot modify store notification settings.")

        scoped_store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        store = self._repo.get_store_by_id(scoped_store_id)
        if store is None:
            raise NotFoundError("Store was not found.")

        fields_set = payload.model_fields_set
        previous_snapshot = {
            "expiry_warning_days": store.expiry_warning_days,
            "timezone": store.timezone,
            "default_min_stock_threshold": store.default_min_stock_threshold,
            "preferences": parse_store_preferences(
                store.notification_preferences_json
            ).model_dump(),
        }
        changed = False

        if "expiry_warning_days" in fields_set and payload.expiry_warning_days is not None:
            if (
                payload.expiry_warning_days < MIN_EXPIRY_WARNING_DAYS
                or payload.expiry_warning_days > MAX_EXPIRY_WARNING_DAYS
            ):
                raise InvalidNotificationDataError(
                    f"expiry_warning_days harus di antara {MIN_EXPIRY_WARNING_DAYS} dan "
                    f"{MAX_EXPIRY_WARNING_DAYS}."
                )
            if payload.expiry_warning_days != store.expiry_warning_days:
                store.expiry_warning_days = payload.expiry_warning_days
                changed = True

        if "timezone" in fields_set and payload.timezone is not None:
            validated_tz = validate_timezone_name(payload.timezone)
            if validated_tz != store.timezone:
                store.timezone = validated_tz
                changed = True

        # Explicit null clears storewide threshold cleanly (returns to unconfigured)
        if (
            "default_min_stock_threshold" in fields_set
            and payload.default_min_stock_threshold != store.default_min_stock_threshold
        ):
            store.default_min_stock_threshold = payload.default_min_stock_threshold
            changed = True

        if "preferences" in fields_set and payload.preferences is not None:
            new_prefs = payload.preferences.model_dump()
            if new_prefs != previous_snapshot["preferences"]:
                store.notification_preferences_json = new_prefs
                changed = True

        if changed:
            new_snapshot = {
                "expiry_warning_days": store.expiry_warning_days,
                "timezone": store.timezone,
                "default_min_stock_threshold": store.default_min_stock_threshold,
                "preferences": parse_store_preferences(
                    store.notification_preferences_json
                ).model_dump(),
            }
            self._audit.record_event(
                store_id=store.id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="notification_settings.updated",
                entity_type="store",
                entity_id=store.id,
                previous_value=previous_snapshot,
                new_value=new_snapshot,
                metadata={"updated_fields": sorted(fields_set)},
            )
            self._session.commit()
            self._audit.emit_committed_events()
            self._session.refresh(store)

        return NotificationSettingsResponse(
            store_id=store.id,
            timezone=store.timezone,
            expiry_warning_days=store.expiry_warning_days,
            default_min_stock_threshold=store.default_min_stock_threshold,
            is_default_min_stock_configured=store.default_min_stock_threshold is not None,
            supported_channels=[NotificationChannel.IN_APP.value],
            preferences=parse_store_preferences(store.notification_preferences_json),
            updated_at=store.updated_at,
        )
