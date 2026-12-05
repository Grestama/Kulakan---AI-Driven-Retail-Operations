"""User management business logic enforcing RBAC, tenant isolation, and invariants."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.security.audit_events import emit_security_event
from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.password import hash_password, normalize_email, validate_password_policy
from app.core.security.permissions import STORE_SCOPED_ROLES, UserRole
from app.db.models.user import User
from app.modules.auth.repository import AuthRepository
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import (
    CreateUserRequest,
    UpdateUserRequest,
    UpdateUserRoleRequest,
    UserListResponse,
    UserResponse,
)
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)

_STORE_OWNER_CREATABLE_ROLES: frozenset[UserRole] = frozenset(
    {UserRole.CASHIER, UserRole.STORE_ADMIN}
)
_SYSTEM_ADMIN_CREATABLE_ROLES: frozenset[UserRole] = frozenset(
    {UserRole.SYSTEM_ADMIN, UserRole.STORE_OWNER}
)


class UserService:
    """Controlled account management service for Store Owners and System Admins."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = UserRepository(session)
        self._auth_repo = AuthRepository(session)

    @staticmethod
    def _to_response(user: User) -> UserResponse:
        return UserResponse(
            id=user.id,
            store_id=user.store_id,
            email=user.email,
            full_name=user.full_name,
            role=UserRole(user.role),
            is_active=user.is_active,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )

    def list_users(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        role_filter: UserRole | None = None,
        is_active_filter: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> UserListResponse:
        """List users strictly within the actor's authorized tenant/platform scope."""
        if actor.role == UserRole.STORE_OWNER:
            effective_store_id: uuid.UUID | None = assert_store_parameter_matches_scope(
                actor, store_id_filter
            )
        elif actor.role == UserRole.SYSTEM_ADMIN:
            effective_store_id = store_id_filter
        else:
            raise ForbiddenError("Insufficient permissions to list user accounts.")

        items, total = self._repo.list_users(
            store_id=effective_store_id,
            role=role_filter,
            is_active=is_active_filter,
            offset=offset,
            limit=limit,
        )
        return UserListResponse(
            items=[self._to_response(item) for item in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_user(self, actor: AuthContext, target_user_id: uuid.UUID) -> UserResponse:
        """Retrieve a single user profile after verifying tenant authorization."""
        target = self._repo.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User account was not found.")

        if actor.role == UserRole.STORE_OWNER:
            assert_same_store(actor, target.store_id)
        elif actor.role != UserRole.SYSTEM_ADMIN:
            raise ForbiddenError("Insufficient permissions to inspect this user account.")

        return self._to_response(target)

    def create_user(self, actor: AuthContext, payload: CreateUserRequest) -> UserResponse:
        """Provision a controlled account within strict role and tenant boundaries."""
        validate_password_policy(payload.password)
        normalized_email = normalize_email(str(payload.email))

        target_store_id: uuid.UUID | None
        if actor.role == UserRole.STORE_OWNER:
            if payload.role not in _STORE_OWNER_CREATABLE_ROLES:
                raise ForbiddenError(
                    "Store owners may only create cashier or store_admin accounts."
                )
            target_store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        elif actor.role == UserRole.SYSTEM_ADMIN:
            if payload.role == UserRole.SUPPLIER:
                raise ForbiddenError(
                    "Supplier account provisioning requires Supplier entity integration (Phase 5)."
                )
            if payload.role not in _SYSTEM_ADMIN_CREATABLE_ROLES:
                raise ForbiddenError(
                    "System administrators may only provision system_admin or store_owner accounts."
                )
            if payload.role == UserRole.SYSTEM_ADMIN:
                if payload.store_id is not None:
                    raise ValidationAppError("system_admin accounts must not belong to a store.")
                target_store_id = None
            else:
                if payload.store_id is None:
                    raise ValidationAppError(
                        "store_id is required when creating a store_owner account."
                    )
                target_store_id = payload.store_id
        else:
            raise ForbiddenError("Insufficient permissions to create user accounts.")

        if target_store_id is not None:
            store = self._repo.get_store_by_id(target_store_id)
            if store is None:
                raise NotFoundError("Target store was not found.")
            if store.status != "active":
                raise ConflictError("Cannot create user accounts for an inactive store.")

        if self._repo.get_by_email(normalized_email) is not None:
            raise ConflictError("An account with this email address already exists.")

        user = User(
            store_id=target_store_id,
            email=normalized_email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
            role=payload.role.value,
            is_active=True,
        )
        self._repo.add(user)
        self._session.commit()
        self._repo.refresh(user)

        emit_security_event(
            "user.created",
            outcome="success",
            actor_user_id=actor.user_id,
            target_user_id=user.id,
            store_id=user.store_id,
            session_id=actor.session_id,
            details={"assigned_role": user.role},
        )
        return self._to_response(user)

    def update_user(
        self,
        actor: AuthContext,
        target_user_id: uuid.UUID,
        payload: UpdateUserRequest,
    ) -> UserResponse:
        """Update permitted profile attributes (full_name, email) within authorized scope."""
        target = self._repo.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User account was not found.")

        if actor.role == UserRole.STORE_OWNER:
            assert_same_store(actor, target.store_id)
            if target.role == UserRole.SYSTEM_ADMIN.value:
                raise ForbiddenError("Store owners cannot modify platform administrators.")
        elif actor.role != UserRole.SYSTEM_ADMIN:
            raise ForbiddenError("Insufficient permissions to update this user account.")

        changed = False
        if payload.full_name is not None and payload.full_name != target.full_name:
            target.full_name = payload.full_name
            changed = True

        if payload.email is not None:
            normalized_email = normalize_email(str(payload.email))
            if normalized_email != target.email:
                existing = self._repo.get_by_email(normalized_email)
                if existing is not None and existing.id != target.id:
                    raise ConflictError("An account with this email address already exists.")
                target.email = normalized_email
                changed = True

        if changed:
            self._session.commit()
            self._repo.refresh(target)
            emit_security_event(
                "user.updated",
                outcome="success",
                actor_user_id=actor.user_id,
                target_user_id=target.id,
                store_id=target.store_id,
                session_id=actor.session_id,
            )

        return self._to_response(target)

    def update_user_role(
        self,
        actor: AuthContext,
        target_user_id: uuid.UUID,
        payload: UpdateUserRoleRequest,
    ) -> UserResponse:
        """Change a user's role with anti-escalation, self-modification, and owner guards."""
        target = self._repo.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User account was not found.")

        if target.id == actor.user_id:
            emit_security_event(
                "user.self_role_change_blocked",
                outcome="denied",
                actor_user_id=actor.user_id,
                target_user_id=target.id,
                store_id=actor.store_id,
                session_id=actor.session_id,
                details={"attempted_role": payload.role.value},
            )
            raise ForbiddenError("Users cannot modify their own role or elevate privileges.")

        current_role = UserRole(target.role)
        new_role = payload.role

        if actor.role == UserRole.STORE_OWNER:
            assert_same_store(actor, target.store_id)
            if current_role in {UserRole.SYSTEM_ADMIN, UserRole.SUPPLIER}:
                raise ForbiddenError("Store owners cannot reassign this account's role.")
            if new_role not in _STORE_OWNER_CREATABLE_ROLES:
                raise ForbiddenError("Store owners may only assign cashier or store_admin roles.")
        elif actor.role == UserRole.SYSTEM_ADMIN:
            if new_role == UserRole.SUPPLIER:
                raise ForbiddenError(
                    "Assigning supplier role requires Supplier entity linkage (Phase 5)."
                )
            if new_role == UserRole.SYSTEM_ADMIN and target.store_id is not None:
                raise ValidationAppError(
                    "Cannot assign system_admin role to a store-bound user account."
                )
            if new_role in STORE_SCOPED_ROLES and target.store_id is None:
                raise ValidationAppError("Store-scoped roles require an account bound to a store.")
        else:
            raise ForbiddenError("Insufficient permissions to modify user roles.")

        if (
            current_role == UserRole.STORE_OWNER
            and new_role != UserRole.STORE_OWNER
            and target.store_id is not None
            and target.is_active
            and self._repo.count_active_store_owners(target.store_id) <= 1
        ):
            raise ConflictError("Cannot demote the last active store_owner for this store.")

        if (
            current_role == UserRole.SYSTEM_ADMIN
            and new_role != UserRole.SYSTEM_ADMIN
            and target.is_active
            and self._repo.count_active_system_admins() <= 1
        ):
            raise ConflictError("Cannot demote the last active system_admin account.")

        if new_role != current_role:
            now = datetime.now(UTC)
            target.role = new_role.value
            self._auth_repo.revoke_all_user_sessions(
                target.id,
                now=now,
                reason="role_changed",
            )
            self._session.commit()
            self._repo.refresh(target)
            emit_security_event(
                "user.role_updated",
                outcome="success",
                actor_user_id=actor.user_id,
                target_user_id=target.id,
                store_id=target.store_id,
                session_id=actor.session_id,
                details={"old_role": current_role.value, "new_role": new_role.value},
            )

        return self._to_response(target)

    def deactivate_user(
        self,
        actor: AuthContext,
        target_user_id: uuid.UUID,
    ) -> UserResponse:
        """Deactivate a user account and revoke all active sessions immediately."""
        target = self._repo.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User account was not found.")

        if actor.role == UserRole.STORE_OWNER:
            assert_same_store(actor, target.store_id)
            if target.role == UserRole.SYSTEM_ADMIN.value:
                raise ForbiddenError("Store owners cannot deactivate platform administrators.")
        elif actor.role != UserRole.SYSTEM_ADMIN:
            raise ForbiddenError("Insufficient permissions to deactivate this user account.")

        if target.is_active:
            target_role = UserRole(target.role)
            if (
                target_role == UserRole.STORE_OWNER
                and target.store_id is not None
                and self._repo.count_active_store_owners(target.store_id) <= 1
            ):
                raise ConflictError("Cannot deactivate the last active store_owner for this store.")
            if (
                target_role == UserRole.SYSTEM_ADMIN
                and self._repo.count_active_system_admins() <= 1
            ):
                raise ConflictError("Cannot deactivate the last active system_admin account.")

            now = datetime.now(UTC)
            target.is_active = False
            revoked_count = self._auth_repo.revoke_all_user_sessions(
                target.id,
                now=now,
                reason="account_deactivated",
            )
            self._session.commit()
            self._repo.refresh(target)
            emit_security_event(
                "user.deactivated",
                outcome="success",
                actor_user_id=actor.user_id,
                target_user_id=target.id,
                store_id=target.store_id,
                session_id=actor.session_id,
                details={"revoked_sessions": revoked_count},
            )

        return self._to_response(target)
