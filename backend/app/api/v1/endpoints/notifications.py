"""Version 1 Notification & Operational Alert endpoints (/api/v1/notifications/* — Phase 12)."""

import uuid
from datetime import date

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.core.security.rate_limit import rate_limit_notifications
from app.modules.notifications.alert_engine import OperationalAlertEngine
from app.modules.notifications.daily_expiry_scheduler import (
    DailyExpiryMonitoringScheduler,
    DailyExpirySchedulerStatusResponse,
)
from app.modules.notifications.enums import NotificationSeverity, NotificationType
from app.modules.notifications.schemas import (
    AlertEvaluationRequest,
    AlertEvaluationResultResponse,
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationResponse,
    ResolveNotificationRequest,
    UnreadNotificationCountResponse,
)
from app.modules.notifications.service import NotificationService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_notifications_read = require_permissions(Permission.NOTIFICATIONS_READ)
_require_notifications_manage = require_permissions(Permission.NOTIFICATIONS_MANAGE)


@router.get(
    "",
    response_model=NotificationListResponse,
)
def list_notifications(
    notification_type: NotificationType | None = Query(default=None, alias="type"),
    severity: NotificationSeverity | None = Query(default=None),
    is_read: bool | None = Query(default=None),
    is_resolved: bool | None = Query(default=None),
    period_start: date | None = Query(default=None),
    period_end: date | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_notifications_read),
    db: Session = Depends(get_db_session),
) -> NotificationListResponse:
    """List in-app notifications addressed strictly to the authenticated user."""
    service = NotificationService(db)
    return service.list_notifications(
        actor,
        notification_type=notification_type,
        severity=severity,
        is_read=is_read,
        is_resolved=is_resolved,
        period_start=period_start,
        period_end=period_end,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/unread-count",
    response_model=UnreadNotificationCountResponse,
)
def get_unread_notification_count(
    actor: AuthContext = Depends(_require_notifications_read),
    db: Session = Depends(get_db_session),
) -> UnreadNotificationCountResponse:
    """Return unread and unresolved notification counters for the current user."""
    service = NotificationService(db)
    return service.get_unread_count(actor)


@router.patch(
    "/read-all",
    response_model=MarkAllReadResponse,
)
def mark_all_notifications_read(
    actor: AuthContext = Depends(_require_notifications_read),
    db: Session = Depends(get_db_session),
) -> MarkAllReadResponse:
    """Mark all unread notifications of the authenticated user as read (keeps resolution state)."""
    service = NotificationService(db)
    return service.mark_all_as_read(actor)


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationResponse,
)
def mark_notification_read(
    notification_id: uuid.UUID,
    actor: AuthContext = Depends(_require_notifications_read),
    db: Session = Depends(get_db_session),
) -> NotificationResponse:
    """Mark a single notification belonging to the current user as read."""
    service = NotificationService(db)
    return service.mark_as_read(actor, notification_id)


@router.patch(
    "/{notification_id}/resolve",
    response_model=NotificationResponse,
    dependencies=[Depends(require_store_scope)],
)
def resolve_notification(
    notification_id: uuid.UUID,
    payload: ResolveNotificationRequest,
    actor: AuthContext = Depends(_require_notifications_manage),
    db: Session = Depends(get_db_session),
) -> NotificationResponse:
    """Explicitly mark a store operational alert as resolved (distinct from read status)."""
    service = NotificationService(db)
    return service.resolve_notification(actor, notification_id, payload)


@router.post(
    "/evaluate",
    response_model=AlertEvaluationResultResponse,
    dependencies=[Depends(require_store_scope), Depends(rate_limit_notifications)],
)
def evaluate_store_alerts(
    payload: AlertEvaluationRequest = Body(default_factory=AlertEvaluationRequest),
    actor: AuthContext = Depends(_require_notifications_manage),
    db: Session = Depends(get_db_session),
) -> AlertEvaluationResultResponse:
    """Run an idempotent expiry, critical-stock, and reconciliation alert sweep for the store."""
    engine = OperationalAlertEngine(db)
    return engine.evaluate_store_alerts_for_actor(
        actor,
        as_of_date=payload.as_of_date,
        store_id=payload.store_id,
    )


@router.get(
    "/scheduler-status",
    response_model=DailyExpirySchedulerStatusResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_daily_expiry_scheduler_status(
    request: Request,
    actor: AuthContext = Depends(_require_notifications_read),
) -> DailyExpirySchedulerStatusResponse:
    """Return status of the single Daily Expiry Monitoring scheduler & manual fallback info."""
    _ = actor
    scheduler: DailyExpiryMonitoringScheduler | None = getattr(
        request.app.state, "daily_expiry_scheduler", None
    )
    if scheduler is None:
        return DailyExpirySchedulerStatusResponse(
            running=False,
            enabled=False,
            interval_seconds=86400,
            last_run_status="never_run",
        )
    return scheduler.get_status()
