"""Version 1 Store Notification & Alert Threshold Settings endpoints (/api/v1/settings/*)."""

import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_store_parameter_matches_scope,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.db.models.store import Store
from app.modules.notifications.schemas import (
    NotificationSettingsResponse,
    UpdateNotificationSettingsRequest,
)
from app.modules.notifications.service import NotificationService
from app.modules.suppliers.partner_token import (
    StorePartnerTokenResponse,
    StorePartnerTokenService,
)
from app.shared.dependencies.database import get_db_session
from app.shared.exceptions.base import NotFoundError, ValidationAppError

router = APIRouter()

_require_settings_read = require_any_permission(
    Permission.SETTINGS_MANAGE,
    Permission.NOTIFICATIONS_MANAGE,
    Permission.DASHBOARD_READ,
)
_require_settings_manage = require_permissions(Permission.SETTINGS_MANAGE)
_require_partner_token_read = require_any_permission(
    Permission.SETTINGS_MANAGE,
    Permission.SUPPLIERS_MANAGE,
    Permission.SUPPLIERS_READ,
)
_require_partner_token_refresh = require_any_permission(
    Permission.SETTINGS_MANAGE,
    Permission.SUPPLIERS_MANAGE,
)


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


_ALLOWED_BUSINESS_TYPES = {"culinary", "retail_consignment", "hybrid"}
_ALLOWED_EXPIRY_POLICIES = {"inclusive_expiry_date", "strict_before_expiry"}


class StoreBusinessProfileResponse(BaseModel):
    """Store operational profile controlling business mode, consignment visibility & FEFO policy."""

    store_id: uuid.UUID
    store_name: str
    business_type: str
    consignment_enabled: bool
    expiry_usable_until_policy: str
    expiry_warning_days: int
    timezone: str


class UpdateStoreBusinessProfileRequest(BaseModel):
    """Update store business profile without deleting historical consignment or batch records."""

    model_config = ConfigDict(extra="forbid")

    store_id: uuid.UUID | None = None
    business_type: str | None = None
    consignment_enabled: bool | None = None
    expiry_usable_until_policy: str | None = None


@router.get(
    "/profile",
    response_model=StoreBusinessProfileResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_store_business_profile(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_settings_read),
    db: Session = Depends(get_db_session),
) -> StoreBusinessProfileResponse:
    """Return store business type, consignment module flag & expiry usability policy."""
    scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
    store = db.get(Store, scoped_store_id)
    if store is None:
        raise NotFoundError("Store was not found.")
    return StoreBusinessProfileResponse(
        store_id=store.id,
        store_name=store.name,
        business_type=store.business_type,
        consignment_enabled=store.consignment_enabled,
        expiry_usable_until_policy=store.expiry_usable_until_policy,
        expiry_warning_days=store.expiry_warning_days,
        timezone=store.timezone,
    )


@router.put(
    "/profile",
    response_model=StoreBusinessProfileResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_store_business_profile(
    payload: UpdateStoreBusinessProfileRequest,
    actor: AuthContext = Depends(_require_settings_manage),
    db: Session = Depends(get_db_session),
) -> StoreBusinessProfileResponse:
    """Update store business mode, consignment menu visibility & expiry usability policy."""
    scoped_store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
    store = db.get(Store, scoped_store_id)
    if store is None:
        raise NotFoundError("Store was not found.")

    if payload.business_type is not None:
        if payload.business_type not in _ALLOWED_BUSINESS_TYPES:
            raise ValidationAppError(
                f"business_type must be one of {sorted(_ALLOWED_BUSINESS_TYPES)}."
            )
        store.business_type = payload.business_type
    if payload.consignment_enabled is not None:
        store.consignment_enabled = payload.consignment_enabled
    if payload.expiry_usable_until_policy is not None:
        if payload.expiry_usable_until_policy not in _ALLOWED_EXPIRY_POLICIES:
            raise ValidationAppError(
                f"expiry_usable_until_policy must be one of {sorted(_ALLOWED_EXPIRY_POLICIES)}."
            )
        store.expiry_usable_until_policy = payload.expiry_usable_until_policy

    db.commit()
    db.refresh(store)
    return StoreBusinessProfileResponse(
        store_id=store.id,
        store_name=store.name,
        business_type=store.business_type,
        consignment_enabled=store.consignment_enabled,
        expiry_usable_until_policy=store.expiry_usable_until_policy,
        expiry_warning_days=store.expiry_warning_days,
        timezone=store.timezone,
    )


@router.get(
    "/partner-token",
    response_model=StorePartnerTokenResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_store_partner_token(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_partner_token_read),
    db: Session = Depends(get_db_session),
) -> StorePartnerTokenResponse:
    """Return or auto-generate the store's unique 6-char UMKM Partner Token."""
    return StorePartnerTokenService(db).get_or_create_store_token(actor, store_id=store_id)


@router.post(
    "/partner-token/refresh",
    response_model=StorePartnerTokenResponse,
    dependencies=[Depends(require_store_scope)],
)
def refresh_store_partner_token(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_partner_token_refresh),
    db: Session = Depends(get_db_session),
) -> StorePartnerTokenResponse:
    """Regenerate a new unique 6-char UMKM Partner Token, immediately invalidating the old one."""
    return StorePartnerTokenService(db).refresh_store_token(actor, store_id=store_id)
