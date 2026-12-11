"""FastAPI authentication, RBAC permission, tenant isolation, and ownership dependencies."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.core.config.settings import Settings
from app.core.security.audit_events import emit_security_event
from app.core.security.permissions import (
    STORE_SCOPED_ROLES,
    Permission,
    UserRole,
    resolve_effective_permissions,
)
from app.core.security.tokens import decode_access_token, ensure_utc
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.db.models.user_session import UserSession
from app.shared.dependencies.database import get_db_session, get_settings_dependency
from app.shared.exceptions.base import ForbiddenError, UnauthorizedError

_bearer_scheme = HTTPBearer(auto_error=False)
_STORE_CACHE_KEY = "_kulakan_store_cache"


def cache_store_in_session(session: Session, store: Store | None) -> None:
    """Keep a strong request-scoped reference to Store in ``session.info``.

    SQLAlchemy's ``Session.identity_map`` is a ``WeakInstanceDict``; pinning the
    loaded ``Store`` avoids GC eviction and repeated ``SELECT stores`` lookups
    within the same transaction while still honoring native SQLAlchemy expiration.
    """
    if store is None:
        return
    cache: dict[uuid.UUID, Store] = session.info.setdefault(_STORE_CACHE_KEY, {})
    cache[store.id] = store


def get_cached_store(session: Session, store_id: uuid.UUID) -> Store | None:
    """Load ``Store`` via ``session.get`` and pin it strongly in ``session.info``."""
    store = session.get(Store, store_id)
    if store is not None:
        cache_store_in_session(session, store)
    else:
        cache: dict[uuid.UUID, Store] | None = session.info.get(_STORE_CACHE_KEY)
        if cache is not None:
            cache.pop(store_id, None)
    return store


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

    supplier_store_alias = aliased(Store, name="supplier_store")
    auth_stmt = (
        select(UserSession, User, Store, Supplier, supplier_store_alias)
        .outerjoin(User, User.id == UserSession.user_id)
        .outerjoin(Store, Store.id == User.store_id)
        .outerjoin(
            Supplier,
            (Supplier.user_id == User.id)
            & (User.role == UserRole.SUPPLIER.value)
            & ((User.store_id.is_(None)) | (Supplier.store_id == User.store_id)),
        )
        .outerjoin(supplier_store_alias, supplier_store_alias.id == Supplier.store_id)
        .where(UserSession.id == payload.sid)
    )
    row = db.execute(auth_stmt).first()
    if row is None:
        raise UnauthorizedError("Authentication session is invalid or has expired.")

    session_record, user, store, linked_supplier, supplier_store = row
    if session_record.user_id != payload.sub:
        raise UnauthorizedError("Authentication session is invalid or has expired.")
    if session_record.revoked_at is not None:
        raise UnauthorizedError("Authentication session has been revoked.")
    if ensure_utc(session_record.expires_at) <= now:
        raise UnauthorizedError("Authentication session has expired.")

    if user is None or not user.is_active or user.effective_account_status != "active":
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
        if store is None or store.status != "active":
            raise UnauthorizedError("Associated store is inactive or unavailable.")
        cache_store_in_session(db, store)

    resolved_supplier_id: uuid.UUID | None = None
    resolved_store_id = user.store_id
    if role == UserRole.SUPPLIER and linked_supplier is not None:
        if supplier_store is None or supplier_store.status != "active":
            raise UnauthorizedError("Associated store is inactive or unavailable.")
        cache_store_in_session(db, supplier_store)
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
        permissions=resolve_effective_permissions(role, user.permission_overrides_json),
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
