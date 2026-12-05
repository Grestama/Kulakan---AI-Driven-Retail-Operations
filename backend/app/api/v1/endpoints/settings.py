"""Version 1 Store Notification & Alert Threshold Settings endpoints (/api/v1/settings/*)."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.notifications.schemas import (
    NotificationSettingsResponse,
    UpdateNotificationSettingsRequest,
)
from app.modules.notifications.service import NotificationService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_settings_read = require_any_permission(
    Permission.NOTIFICATIONS_MANAGE,
    Permission.DASHBOARD_READ,
)
_require_settings_manage = require_permissions(Permission.NOTIFICATIONS_MANAGE)


@router.get(
    "/notification",
    response_model=NotificationSettingsResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_notification_settings(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_settings_read),
    db: Session = Depends(get_db_session),
) -> NotificationSettingsResponse:
    """Return store expiry warning threshold, optional min-stock threshold & in-app preferences."""
    service = NotificationService(db)
    return service.get_notification_settings(actor, store_id=store_id)


@router.put(
    "/notification",
    response_model=NotificationSettingsResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_notification_settings(
    payload: UpdateNotificationSettingsRequest,
    actor: AuthContext = Depends(_require_settings_manage),
    db: Session = Depends(get_db_session),
) -> NotificationSettingsResponse:
    """Update configurable store expiry threshold, min-stock threshold & in-app preferences."""
    service = NotificationService(db)
    return service.update_notification_settings(actor, payload)
