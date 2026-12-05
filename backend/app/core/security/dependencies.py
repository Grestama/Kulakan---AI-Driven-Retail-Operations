"""FastAPI authentication, RBAC permission, tenant isolation, and ownership dependencies."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.audit_events import emit_security_event
from app.core.security.permissions import (
    STORE_SCOPED_ROLES,
    Permission,
    UserRole,
    get_permissions_for_role,
)
from app.core.security.tokens import decode_access_token, ensure_utc
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.db.models.user_session import UserSession
from app.shared.dependencies.database import get_db_session, get_settings_dependency
from app.shared.exceptions.base import ForbiddenError, UnauthorizedError

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    """Verified server-backed identity, active session, role, and tenant context."""

    user_id: uuid.UUID
    session_id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    store_id: uuid.UUID | None
    is_active: bool
    permissions: frozenset[Permission]
    supplier_id: uuid.UUID | None = None

    def has_permission(self, permission: Permission) -> bool:
        """Return True when the authenticated context holds the given permission."""
        return permission in self.permissions


def extract_bearer_token(request: Request) -> str | None:
    """Extract raw bearer token from Authorization header if present."""
    auth_header = request.headers.get("authorization")
    if not auth_header:
        return None
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def get_current_auth_context(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> AuthContext:
    """Validate Bearer JWT, active DB session, user status, and store status."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raw_auth = request.headers.get("authorization")
        if raw_auth:
            raise UnauthorizedError("Invalid authentication credentials.")
        raise UnauthorizedError("Authentication credentials were not provided.")

    payload = decode_access_token(credentials.credentials, settings)
    now = datetime.now(UTC)

    session_record = db.get(UserSession, payload.sid)
    if session_record is None or session_record.user_id != payload.sub:
        raise UnauthorizedError("Authentication session is invalid or has expired.")
    if session_record.revoked_at is not None:
        raise UnauthorizedError("Authentication session has been revoked.")
    if ensure_utc(session_record.expires_at) <= now:
        raise UnauthorizedError("Authentication session has expired.")

    user = db.get(User, payload.sub)
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is inactive or unavailable.")

    if user.role != payload.role.value or user.store_id != payload.store_id:
        raise UnauthorizedError("Token claims no longer match account authorization state.")

    if user.password_changed_at is not None and ensure_utc(user.password_changed_at) > ensure_utc(
        session_record.created_at
    ):
        raise UnauthorizedError("Session invalidated after credential update.")

    role = UserRole(user.role)
    if role in STORE_SCOPED_ROLES and user.store_id is None:
        raise UnauthorizedError("Store-scoped account is missing store assignment.")

    if user.store_id is not None:
        store = db.get(Store, user.store_id)
        if store is None or store.status != "active":
            raise UnauthorizedError("Associated store is inactive or unavailable.")

    resolved_supplier_id: uuid.UUID | None = None
    resolved_store_id = user.store_id
    if role == UserRole.SUPPLIER:
        linked_supplier = db.scalars(select(Supplier).where(Supplier.user_id == user.id)).first()
        if linked_supplier is not None:
            supplier_store = db.get(Store, linked_supplier.store_id)
            if supplier_store is None or supplier_store.status != "active":
                raise UnauthorizedError("Associated store is inactive or unavailable.")
            resolved_supplier_id = linked_supplier.id
            if resolved_store_id is None:
                resolved_store_id = linked_supplier.store_id

    return AuthContext(
        user_id=user.id,
        session_id=session_record.id,
        email=user.email,
        full_name=user.full_name,
        role=role,
        store_id=resolved_store_id,
        is_active=user.is_active,
        permissions=get_permissions_for_role(role),
        supplier_id=resolved_supplier_id,
    )


def get_current_user(
    context: AuthContext = Depends(get_current_auth_context),
) -> AuthContext:
    """Alias dependency returning the verified authenticated AuthContext."""
    return context


def require_permissions(*required_permissions: Permission) -> Callable[..., AuthContext]:
    """Require ALL specified permissions; denies by default with HTTP 403."""

    def _dependency(
        context: AuthContext = Depends(get_current_auth_context),
    ) -> AuthContext:
        missing = [perm.value for perm in required_permissions if not context.has_permission(perm)]
        if missing:
            emit_security_event(
                "rbac.permission_denied",
                outcome="denied",
                actor_user_id=context.user_id,
                store_id=context.store_id,
                session_id=context.session_id,
                details={"role": context.role.value, "missing_permissions": missing},
            )
            raise ForbiddenError("Insufficient permissions to perform this action.")
        return context

    return _dependency


def require_any_permission(*allowed_permissions: Permission) -> Callable[..., AuthContext]:
    """Require AT LEAST ONE of the specified permissions; denies by default with HTTP 403."""

    def _dependency(
        context: AuthContext = Depends(get_current_auth_context),
    ) -> AuthContext:
        if not any(context.has_permission(perm) for perm in allowed_permissions):
            emit_security_event(
                "rbac.permission_denied",
                outcome="denied",
                actor_user_id=context.user_id,
                store_id=context.store_id,
                session_id=context.session_id,
                details={
                    "role": context.role.value,
                    "allowed_permissions": [p.value for p in allowed_permissions],
                },
            )
            raise ForbiddenError("Insufficient permissions to perform this action.")
        return context

    return _dependency


def require_roles(*allowed_roles: UserRole) -> Callable[..., AuthContext]:
    """Require the authenticated user to hold one of the explicitly allowed roles."""
    allowed_set = frozenset(allowed_roles)

    def _dependency(
        context: AuthContext = Depends(get_current_auth_context),
    ) -> AuthContext:
        if context.role not in allowed_set:
            emit_security_event(
                "rbac.role_denied",
                outcome="denied",
                actor_user_id=context.user_id,
                store_id=context.store_id,
                session_id=context.session_id,
                details={"role": context.role.value},
            )
            raise ForbiddenError("Your role is not authorized to access this resource.")
        return context

    return _dependency


def require_store_scope(
    context: AuthContext = Depends(get_current_auth_context),
) -> uuid.UUID:
    """Resolve and return the verified tenant store_id; denies non-store or system roles."""
    if context.role not in STORE_SCOPED_ROLES or context.store_id is None:
        emit_security_event(
            "rbac.store_scope_denied",
            outcome="denied",
            actor_user_id=context.user_id,
            store_id=context.store_id,
            session_id=context.session_id,
            details={"role": context.role.value},
        )
        raise ForbiddenError("A verified store-scoped role is required for this resource.")
    return context.store_id


def assert_same_store(
    context: AuthContext,
    resource_store_id: uuid.UUID | None,
) -> None:
    """Enforce strict store tenant isolation without system_admin auto-bypass."""
    if context.role not in STORE_SCOPED_ROLES or context.store_id is None:
        emit_security_event(
            "rbac.tenant_isolation_denied",
            outcome="denied",
            actor_user_id=context.user_id,
            store_id=context.store_id,
            session_id=context.session_id,
            details={
                "role": context.role.value,
                "target_store_id": str(resource_store_id) if resource_store_id else None,
            },
        )
        raise ForbiddenError("Cross-tenant or unscoped store access is forbidden.")

    if resource_store_id is None or resource_store_id != context.store_id:
        emit_security_event(
            "rbac.tenant_isolation_denied",
            outcome="denied",
            actor_user_id=context.user_id,
            store_id=context.store_id,
            session_id=context.session_id,
            details={
                "role": context.role.value,
                "target_store_id": str(resource_store_id) if resource_store_id else None,
            },
        )
        raise ForbiddenError("Access to resources belonging to another store is forbidden.")


def assert_store_parameter_matches_scope(
    context: AuthContext,
    requested_store_id: uuid.UUID | None,
) -> uuid.UUID:
    """Ensure client-supplied store_id (if any) cannot override the actor's store scope."""
    if context.role not in STORE_SCOPED_ROLES or context.store_id is None:
        raise ForbiddenError("A verified store-scoped role is required.")
    if requested_store_id is not None and requested_store_id != context.store_id:
        emit_security_event(
            "rbac.store_parameter_spoof_blocked",
            outcome="denied",
            actor_user_id=context.user_id,
            store_id=context.store_id,
            session_id=context.session_id,
            details={"requested_store_id": str(requested_store_id)},
        )
        raise ForbiddenError("Client-supplied store_id does not match authenticated store context.")
    return context.store_id


def assert_supplier_ownership(
    context: AuthContext,
    *,
    resource_supplier_user_id: uuid.UUID | None = None,
    resource_supplier_id: uuid.UUID | None = None,
) -> None:
    """Enforce verified ownership for supplier-scoped resources (Phase 5 ready)."""
    if context.role != UserRole.SUPPLIER or not context.has_permission(
        Permission.CONSIGNMENT_READ_OWN
    ):
        raise ForbiddenError("Only authorized supplier accounts may access supplier records.")

    if resource_supplier_user_id is not None and resource_supplier_user_id != context.user_id:
        emit_security_event(
            "rbac.supplier_ownership_denied",
            outcome="denied",
            actor_user_id=context.user_id,
            session_id=context.session_id,
            details={"reason": "supplier_user_mismatch"},
        )
        raise ForbiddenError("Access to another supplier's records is forbidden.")

    if resource_supplier_id is not None and (
        context.supplier_id is None or context.supplier_id != resource_supplier_id
    ):
        emit_security_event(
            "rbac.supplier_ownership_denied",
            outcome="denied",
            actor_user_id=context.user_id,
            session_id=context.session_id,
            details={"reason": "supplier_profile_unlinked_or_mismatch"},
        )
        raise ForbiddenError("Supplier account is not linked to the requested supplier record.")

    if resource_supplier_user_id is None and resource_supplier_id is None:
        raise ForbiddenError("Supplier ownership cannot be verified without a supplier binding.")
