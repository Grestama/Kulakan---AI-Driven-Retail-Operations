"""Version 1 user management endpoints (/api/v1/users/*)."""

import uuid

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
)
from app.core.security.permissions import Permission, UserRole
from app.modules.users.schemas import (
    CreateUserRequest,
    ResetUserPasswordRequest,
    ResetUserPasswordResponse,
    UpdateUserPermissionsRequest,
    UpdateUserRequest,
    UpdateUserRoleRequest,
    UpdateUserStatusRequest,
    UserListResponse,
    UserResponse,
)
from app.modules.users.service import UserService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_user_admin = require_any_permission(
    Permission.USERS_MANAGE,
    Permission.USERS_MANAGE_CASHIERS,
    Permission.PLATFORM_MANAGE,
)
_require_owner_user_manage = require_permissions(Permission.USERS_MANAGE)


@router.get("", response_model=UserListResponse)
def list_users(
    store_id: uuid.UUID | None = Query(default=None),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_user_admin),
    db: Session = Depends(get_db_session),
) -> UserListResponse:
    """List user accounts within the authenticated actor's authorized scope."""
    service = UserService(db)
    return service.list_users(
        actor,
        store_id_filter=store_id,
        role_filter=role,
        is_active_filter=is_active,
        offset=offset,
        limit=limit,
    )


@router.get("/{user_id}", response_model=UserResponse)
def get_user(
    user_id: uuid.UUID,
    actor: AuthContext = Depends(_require_user_admin),
    db: Session = Depends(get_db_session),
) -> UserResponse:
    """Retrieve a user profile within the authenticated actor's authorized scope."""
    service = UserService(db)
    return service.get_user(actor, user_id)


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: CreateUserRequest,
    actor: AuthContext = Depends(_require_user_admin),
    db: Session = Depends(get_db_session),
) -> UserResponse:
    """Create a controlled user account permitted for the actor's role."""
    service = UserService(db)
    return service.create_user(actor, payload)


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: uuid.UUID,
    payload: UpdateUserRequest,
    actor: AuthContext = Depends(_require_user_admin),
    db: Session = Depends(get_db_session),
) -> UserResponse:
    """Update permitted user profile fields without exposing mass assignment."""
    service = UserService(db)
    return service.update_user(actor, user_id, payload)


@router.patch("/{user_id}/role", response_model=UserResponse)
def update_user_role(
    user_id: uuid.UUID,
    payload: UpdateUserRoleRequest,
    actor: AuthContext = Depends(_require_user_admin),
    db: Session = Depends(get_db_session),
) -> UserResponse:
    """Reassign a target user's role within strict authorization boundaries."""
    service = UserService(db)
    return service.update_user_role(actor, user_id, payload)


@router.patch("/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: uuid.UUID,
    payload: UpdateUserStatusRequest,
    actor: AuthContext = Depends(_require_user_admin),
    db: Session = Depends(get_db_session),
) -> UserResponse:
    """Update a user's lifecycle status (active/pending/suspended/disabled) within scope."""
    service = UserService(db)
    return service.update_user_status(
        actor,
        user_id,
        account_status=payload.account_status,
        link_supplier_id=payload.link_supplier_id,
    )


@router.patch("/{user_id}/permissions", response_model=UserResponse)
def update_user_permissions(
    user_id: uuid.UUID,
    payload: UpdateUserPermissionsRequest,
    actor: AuthContext = Depends(_require_owner_user_manage),
    db: Session = Depends(get_db_session),
) -> UserResponse:
    """Delegate or revoke allowed role permissions for an internal account (Store Owner only)."""
    service = UserService(db)
    return service.update_user_permissions(actor, user_id, payload)


@router.post("/{user_id}/reset-password", response_model=ResetUserPasswordResponse)
def reset_user_password(
    user_id: uuid.UUID,
    payload: ResetUserPasswordRequest = Body(default_factory=ResetUserPasswordRequest),
    actor: AuthContext = Depends(_require_user_admin),
    db: Session = Depends(get_db_session),
) -> ResetUserPasswordResponse:
    """Reset password for an internal staff account and revoke active sessions."""
    service = UserService(db)
    return service.reset_user_password(actor, user_id, payload)


@router.post("/{user_id}/deactivate", response_model=UserResponse)
def deactivate_user(
    user_id: uuid.UUID,
    actor: AuthContext = Depends(_require_user_admin),
    db: Session = Depends(get_db_session),
) -> UserResponse:
    """Deactivate a user account and revoke all active sessions immediately."""
    service = UserService(db)
    return service.deactivate_user(actor, user_id)
