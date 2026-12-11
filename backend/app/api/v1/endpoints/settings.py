"""Version 1 Store Notification & Alert Threshold Settings endpoints (/api/v1/settings/*)."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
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
from app.modules.payments.config_service import (
    MidtransEnvironment,
    SetActivePaymentEnvironmentRequest,
    StorePaymentConfigService,
    StorePaymentGatewaySettingsResponse,
    TestMidtransConnectionResponse,
    UpsertMidtransConfigRequest,
)
from app.modules.suppliers.partner_token import (
    StorePartnerTokenResponse,
    StorePartnerTokenService,
)
from app.shared.dependencies.database import get_db_session, get_settings_dependency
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


@router.get(
    "/payment-gateway",
    response_model=StorePaymentGatewaySettingsResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_payment_gateway_settings(
    request: Request,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_settings_manage),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> StorePaymentGatewaySettingsResponse:
    """Return Owner-only secret-free status & masked keys for Midtrans Sandbox/Production."""
    return StorePaymentConfigService(
        db,
        settings,
        transport=getattr(request.app.state, "payment_transport", None),
    ).get_gateway_settings(actor, store_id=store_id)


@router.put(
    "/payment-gateway/{environment}",
    response_model=StorePaymentGatewaySettingsResponse,
    dependencies=[Depends(require_store_scope)],
)
def upsert_payment_gateway_config(
    request: Request,
    environment: MidtransEnvironment,
    payload: UpsertMidtransConfigRequest,
    actor: AuthContext = Depends(_require_settings_manage),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> StorePaymentGatewaySettingsResponse:
    """Connect or rotate Owner-owned Midtrans Server Key for `sandbox` or `production`."""
    return StorePaymentConfigService(
        db,
        settings,
        transport=getattr(request.app.state, "payment_transport", None),
    ).upsert_environment_config(actor, environment, payload)


@router.post(
    "/payment-gateway/{environment}/test",
    response_model=TestMidtransConnectionResponse,
    dependencies=[Depends(require_store_scope)],
)
def test_payment_gateway_connection(
    request: Request,
    environment: MidtransEnvironment,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_settings_manage),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> TestMidtransConnectionResponse:
    """Verify stored Midtrans Server Key & environment via lightweight Core API status check."""
    return StorePaymentConfigService(
        db,
        settings,
        transport=getattr(request.app.state, "payment_transport", None),
    ).test_connection(actor, environment, store_id=store_id)


@router.post(
    "/payment-gateway/active-environment",
    response_model=StorePaymentGatewaySettingsResponse,
    dependencies=[Depends(require_store_scope)],
)
def set_active_payment_gateway_environment(
    request: Request,
    payload: SetActivePaymentEnvironmentRequest,
    actor: AuthContext = Depends(_require_settings_manage),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> StorePaymentGatewaySettingsResponse:
    """Switch active QRIS slot (`sandbox` | `production`) or set null for Cash-only POS."""
    return StorePaymentConfigService(
        db,
        settings,
        transport=getattr(request.app.state, "payment_transport", None),
    ).set_active_environment(actor, payload)


@router.delete(
    "/payment-gateway/{environment}",
    response_model=StorePaymentGatewaySettingsResponse,
    dependencies=[Depends(require_store_scope)],
)
def revoke_payment_gateway_config(
    request: Request,
    environment: MidtransEnvironment,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_settings_manage),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> StorePaymentGatewaySettingsResponse:
    """Revoke stored Midtrans credential for `environment` (POS Cash remains active)."""
    return StorePaymentConfigService(
        db,
        settings,
        transport=getattr(request.app.state, "payment_transport", None),
    ).revoke_environment_config(actor, environment, store_id=store_id)
