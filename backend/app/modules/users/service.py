"""User management business logic enforcing RBAC, tenant isolation, quotas, and invariants."""

import secrets
import string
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
from app.core.security.permissions import (
    DELEGATABLE_ROLE_PERMISSIONS,
    REVOCABLE_ROLE_PERMISSIONS,
    STORE_SCOPED_ROLES,
    Permission,
    UserRole,
    resolve_effective_permissions,
)
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.modules.audit.service import AuditService
from app.modules.auth.repository import AuthRepository
from app.modules.auth.service import AuthService
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import (
    CreateUserRequest,
    ResetUserPasswordRequest,
    ResetUserPasswordResponse,
    RoleQuotaItem,
    StoreAccountQuotaSummary,
    UpdateUserPermissionsRequest,
    UpdateUserRequest,
    UpdateUserRoleRequest,
    UserAccountStatus,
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


def _generate_temporary_password(length: int = 12) -> str:
    """Generate a policy-compliant temporary password using cryptographically random choices."""
    upper = secrets.choice(string.ascii_uppercase)
    lower = secrets.choice(string.ascii_lowercase)
    digit = secrets.choice(string.digits)
    symbol = secrets.choice("!@#$%^&*")
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    rest = [secrets.choice(alphabet) for _ in range(max(4, length - 4))]
    chars = [upper, lower, digit, symbol, *rest]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


class UserService:
    """Controlled account management service for Store Owners, delegated Admins & System Admins."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = UserRepository(session)
        self._auth_repo = AuthRepository(session)

    @staticmethod
    def _is_delegated_cashier_manager(actor: AuthContext) -> bool:
        return (
            actor.role == UserRole.STORE_ADMIN
            and actor.has_permission(Permission.USERS_MANAGE_CASHIERS)
            and not actor.has_permission(Permission.USERS_MANAGE)
        )

    def _to_response(self, user: User) -> UserResponse:
        linked = [
            identity.provider for identity in self._auth_repo.get_identities_for_user(user.id)
        ]
        role = UserRole(user.role)
        overrides = user.permission_overrides_json if user.permission_overrides_json else None
        effective = sorted(
            perm.value for perm in resolve_effective_permissions(role, overrides)
        )
        return UserResponse(
            id=user.id,
            store_id=user.store_id,
            email=user.email,
            email_verified=bool(user.email_verified),
            full_name=user.full_name,
            avatar_url=user.avatar_url,
            role=role,
            account_status=user.effective_account_status,  # type: ignore[arg-type]
            is_active=user.is_active,
            pending_supplier_id=user.pending_supplier_id,
            auth_providers=AuthService.resolve_auth_providers(user, linked_providers=linked),
            permission_overrides=overrides,
            effective_permissions=effective,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )

    def _build_store_quota_summary(self, store_id: uuid.UUID) -> StoreAccountQuotaSummary | None:
        store = self._repo.get_store_by_id(store_id)
        if store is None:
            return None
        admin_active = self._repo.count_by_store_and_role(
            store_id, UserRole.STORE_ADMIN, active_only=True
        )
        admin_total = self._repo.count_by_store_and_role(
            store_id, UserRole.STORE_ADMIN, active_only=False
        )
        cashier_active = self._repo.count_by_store_and_role(
            store_id, UserRole.CASHIER, active_only=True
        )
        cashier_total = self._repo.count_by_store_and_role(
            store_id, UserRole.CASHIER, active_only=False
        )
        admin_limit = int(getattr(store, "max_store_admins", 1) or 1)
        cashier_limit = int(getattr(store, "max_cashiers", 3) or 3)
        return StoreAccountQuotaSummary(
            store_admin=RoleQuotaItem(
                active=admin_active,
                total=admin_total,
                limit=admin_limit,
                remaining=max(0, admin_limit - admin_active),
            ),
            cashier=RoleQuotaItem(
                active=cashier_active,
                total=cashier_total,
                limit=cashier_limit,
                remaining=max(0, cashier_limit - cashier_active),
            ),
        )

    def _assert_role_quota_available(
        self,
        store: Store,
        role: UserRole,
        *,
        exclude_user_id: uuid.UUID | None = None,
    ) -> None:
        if role not in {UserRole.STORE_ADMIN, UserRole.CASHIER}:
            return
        limit = (
            int(getattr(store, "max_store_admins", 1) or 1)
            if role == UserRole.STORE_ADMIN
            else int(getattr(store, "max_cashiers", 3) or 3)
        )
        current_active = self._repo.count_by_store_and_role(
            store.id,
            role,
            active_only=True,
            exclude_user_id=exclude_user_id,
        )
        if current_active >= limit:
            role_label = "Administrator Toko" if role == UserRole.STORE_ADMIN else "Kasir"
            raise ConflictError(
                f"Kuota akun aktif untuk peran {role_label} telah mencapai batas maksimal "
                f"({current_active}/{limit}). Nonaktifkan akun yang tidak dipakai sebelum "
                "membuat atau mengaktifkan akun baru."
            )

    @staticmethod
    def _validate_permission_overrides(
        role: UserRole,
        payload: UpdateUserPermissionsRequest,
    ) -> dict[str, list[str]] | None:
        if role not in {UserRole.STORE_ADMIN, UserRole.CASHIER}:
            raise ForbiddenError(
                "Override izin hanya berlaku untuk akun Administrator Toko atau Kasir."
            )
        allowed_grants = DELEGATABLE_ROLE_PERMISSIONS.get(role, frozenset())
        allowed_revokes = REVOCABLE_ROLE_PERMISSIONS.get(role, frozenset())

        grants: list[str] = []
        for perm in payload.grant:
            if perm not in allowed_grants:
                raise ForbiddenError(
                    f"Izin '{perm.value}' tidak boleh didelegasikan ke peran '{role.value}'."
                )
            if perm.value not in grants:
                grants.append(perm.value)

        revokes: list[str] = []
        for perm in payload.revoke:
            if perm not in allowed_revokes:
                raise ForbiddenError(
                    f"Izin '{perm.value}' tidak termasuk izin yang dapat dicabut "
                    f"untuk '{role.value}'."
                )
            if perm.value not in revokes:
                revokes.append(perm.value)

        overlap = set(grants) & set(revokes)
        if overlap:
            raise ValidationAppError(
                "Izin yang sama tidak dapat diberikan dan dicabut secara bersamaan."
            )

        if not grants and not revokes:
            return None
        return {"grant": sorted(grants), "revoke": sorted(revokes)}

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
        effective_role_filter = role_filter
        quota_summary: StoreAccountQuotaSummary | None = None
        if actor.role == UserRole.STORE_OWNER:
            effective_store_id: uuid.UUID | None = assert_store_parameter_matches_scope(
                actor, store_id_filter
            )
            quota_summary = self._build_store_quota_summary(effective_store_id)
        elif self._is_delegated_cashier_manager(actor):
            effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
            if role_filter is not None and role_filter != UserRole.CASHIER:
                raise ForbiddenError(
                    "Administrator hanya diizinkan mengelola daftar akun Kasir."
                )
            effective_role_filter = UserRole.CASHIER
            quota_summary = self._build_store_quota_summary(effective_store_id)
        elif actor.role == UserRole.SYSTEM_ADMIN:
            effective_store_id = store_id_filter
        else:
            raise ForbiddenError("Insufficient permissions to list user accounts.")

        items, total = self._repo.list_users(
            store_id=effective_store_id,
            role=effective_role_filter,
            is_active=is_active_filter,
            offset=offset,
            limit=limit,
        )
        return UserListResponse(
            items=[self._to_response(item) for item in items],
            total=total,
            offset=offset,
            limit=limit,
            quota=quota_summary,
        )

    def get_user(self, actor: AuthContext, target_user_id: uuid.UUID) -> UserResponse:
        """Retrieve a single user profile after verifying tenant authorization."""
        target = self._repo.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User account was not found.")

        if actor.role == UserRole.STORE_OWNER:
            assert_same_store(actor, target.store_id)
        elif self._is_delegated_cashier_manager(actor):
            assert_same_store(actor, target.store_id)
            if target.role != UserRole.CASHIER.value:
                raise ForbiddenError(
                    "Administrator hanya dapat melihat detail akun Kasir."
                )
        elif actor.role != UserRole.SYSTEM_ADMIN:
            raise ForbiddenError("Insufficient permissions to inspect this user account.")

        return self._to_response(target)

    def create_user(self, actor: AuthContext, payload: CreateUserRequest) -> UserResponse:
        """Provision a controlled account within strict role, quota, and tenant boundaries."""
        validate_password_policy(payload.password)
        normalized_email = normalize_email(str(payload.email))

        target_store_id: uuid.UUID | None
        if actor.role == UserRole.STORE_OWNER:
            if payload.role not in _STORE_OWNER_CREATABLE_ROLES:
                raise ForbiddenError(
                    "Store owners may only create cashier or store_admin accounts."
                )
            target_store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        elif self._is_delegated_cashier_manager(actor):
            if payload.role != UserRole.CASHIER:
                raise ForbiddenError(
                    "Administrator hanya diizinkan membuat akun Kasir."
                )
            if payload.permission_overrides is not None:
                raise ForbiddenError(
                    "Hanya Pemilik Toko yang dapat mengatur override izin akses."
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
            if payload.permission_overrides is not None:
                raise ForbiddenError("Platform admins cannot configure store permission overrides.")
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

        store: Store | None = None
        if target_store_id is not None:
            store = self._repo.get_store_by_id(target_store_id)
            if store is None:
                raise NotFoundError("Target store was not found.")
            if store.status != "active":
                raise ConflictError("Cannot create user accounts for an inactive store.")
            self._assert_role_quota_available(store, payload.role)

        if self._repo.get_by_email(normalized_email) is not None:
            raise ConflictError("An account with this email address already exists.")

        validated_overrides: dict[str, list[str]] | None = None
        if payload.permission_overrides is not None and actor.role == UserRole.STORE_OWNER:
            validated_overrides = self._validate_permission_overrides(
                payload.role, payload.permission_overrides
            )

        user = User(
            store_id=target_store_id,
            email=normalized_email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
            role=payload.role.value,
            is_active=True,
            permission_overrides_json=validated_overrides,
        )
        self._repo.add(user)
        self._session.flush()

        audit = AuditService(self._session)
        if target_store_id is not None:
            audit.record_event(
                store_id=target_store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="user.created",
                entity_type="user",
                entity_id=user.id,
                new_value={"role": user.role, "is_active": True},
                metadata={
                    "assigned_role": user.role,
                    "has_permission_overrides": validated_overrides is not None,
                },
            )
        self._session.commit()
        audit.emit_committed_events()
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
        elif self._is_delegated_cashier_manager(actor):
            assert_same_store(actor, target.store_id)
            if target.role != UserRole.CASHIER.value:
                raise ForbiddenError("Administrator hanya dapat mengubah profil akun Kasir.")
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
        """Change a user's role with anti-escalation, self-modification, quota & owner guards."""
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
            if target.is_active and target.store_id is not None:
                store = self._repo.get_store_by_id(target.store_id)
                if store is not None:
                    self._assert_role_quota_available(
                        store, new_role, exclude_user_id=target.id
                    )

            now = datetime.now(UTC)
            target.role = new_role.value
            # Clear previous permission overrides on role change so old delegations do not leak.
            target.permission_overrides_json = None
            self._auth_repo.revoke_all_user_sessions(
                target.id,
                now=now,
                reason="role_changed",
            )
            audit = AuditService(self._session)
            if target.store_id is not None:
                audit.record_event(
                    store_id=target.store_id,
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    action="user.role_updated",
                    entity_type="user",
                    entity_id=target.id,
                    previous_value={"role": current_role.value},
                    new_value={"role": new_role.value},
                    metadata={"old_role": current_role.value, "new_role": new_role.value},
                )
            self._session.commit()
            audit.emit_committed_events()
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

    def update_user_permissions(
        self,
        actor: AuthContext,
        target_user_id: uuid.UUID,
        payload: UpdateUserPermissionsRequest,
    ) -> UserResponse:
        """Allow Store Owner to delegate or revoke permitted role permissions with audit trail."""
        if actor.role != UserRole.STORE_OWNER or not actor.has_permission(Permission.USERS_MANAGE):
            raise ForbiddenError("Hanya Pemilik Toko yang dapat mengatur izin akses akun internal.")

        target = self._repo.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User account was not found.")
        assert_same_store(actor, target.store_id)

        if target.id == actor.user_id:
            raise ForbiddenError("Pemilik Toko tidak dapat mengubah izin akunnya sendiri.")

        target_role = UserRole(target.role)
        validated = self._validate_permission_overrides(target_role, payload)
        previous_overrides = target.permission_overrides_json
        target.permission_overrides_json = validated

        audit = AuditService(self._session)
        if target.store_id is not None:
            audit.record_event(
                store_id=target.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="user.permissions_updated",
                entity_type="user",
                entity_id=target.id,
                previous_value=previous_overrides,
                new_value=validated,
                metadata={
                    "target_role": target_role.value,
                    "grant": validated.get("grant", []) if validated else [],
                    "revoke": validated.get("revoke", []) if validated else [],
                },
            )
        self._session.commit()
        audit.emit_committed_events()
        self._repo.refresh(target)
        emit_security_event(
            "user.permissions_updated",
            outcome="success",
            actor_user_id=actor.user_id,
            target_user_id=target.id,
            store_id=target.store_id,
            session_id=actor.session_id,
            details={"role": target_role.value},
        )
        return self._to_response(target)

    def reset_user_password(
        self,
        actor: AuthContext,
        target_user_id: uuid.UUID,
        payload: ResetUserPasswordRequest,
    ) -> ResetUserPasswordResponse:
        """Reset password for an internal staff account and revoke active sessions."""
        target = self._repo.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User account was not found.")

        if actor.role == UserRole.STORE_OWNER:
            assert_same_store(actor, target.store_id)
            if target.role not in {UserRole.STORE_ADMIN.value, UserRole.CASHIER.value}:
                raise ForbiddenError(
                    "Pemilik Toko hanya dapat mereset sandi akun Administrator atau Kasir."
                )
        elif self._is_delegated_cashier_manager(actor):
            assert_same_store(actor, target.store_id)
            if target.role != UserRole.CASHIER.value:
                raise ForbiddenError("Administrator hanya dapat mereset sandi akun Kasir.")
        elif actor.role != UserRole.SYSTEM_ADMIN:
            raise ForbiddenError("Insufficient permissions to reset user password.")

        if payload.new_password is not None:
            validate_password_policy(payload.new_password)
            plain_password = payload.new_password
            generated_password: str | None = None
        else:
            plain_password = _generate_temporary_password()
            generated_password = plain_password

        now = datetime.now(UTC)
        target.password_hash = hash_password(plain_password)
        target.password_changed_at = now
        revoked_count = self._auth_repo.revoke_all_user_sessions(
            target.id,
            now=now,
            reason="password_reset_by_admin",
        )

        audit = AuditService(self._session)
        if target.store_id is not None:
            audit.record_event(
                store_id=target.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="user.password_reset",
                entity_type="user",
                entity_id=target.id,
                metadata={
                    "target_role": target.role,
                    "auto_generated": generated_password is not None,
                    "revoked_sessions": revoked_count,
                },
            )
        self._session.commit()
        audit.emit_committed_events()
        self._repo.refresh(target)

        emit_security_event(
            "user.password_reset",
            outcome="success",
            actor_user_id=actor.user_id,
            target_user_id=target.id,
            store_id=target.store_id,
            session_id=actor.session_id,
            details={"revoked_sessions": revoked_count},
        )
        return ResetUserPasswordResponse(
            user=self._to_response(target),
            generated_password=generated_password,
            revoked_sessions=revoked_count,
        )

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
        elif self._is_delegated_cashier_manager(actor):
            assert_same_store(actor, target.store_id)
            if target.role != UserRole.CASHIER.value:
                raise ForbiddenError("Administrator hanya dapat menonaktifkan akun Kasir.")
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
            target.account_status = "disabled"
            revoked_count = self._auth_repo.revoke_all_user_sessions(
                target.id,
                now=now,
                reason="account_deactivated",
            )
            audit = AuditService(self._session)
            if target.store_id is not None:
                audit.record_event(
                    store_id=target.store_id,
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    action="user.deactivated",
                    entity_type="user",
                    entity_id=target.id,
                    previous_value={"is_active": True},
                    new_value={"is_active": False, "account_status": "disabled"},
                    metadata={"revoked_sessions": revoked_count, "target_role": target.role},
                )
            self._session.commit()
            audit.emit_committed_events()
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

    def update_user_status(
        self,
        actor: AuthContext,
        target_user_id: uuid.UUID,
        *,
        account_status: UserAccountStatus,
        link_supplier_id: uuid.UUID | None = None,
    ) -> UserResponse:
        """Transition lifecycle status (`active`/`pending`/`suspended`/`disabled`) safely."""
        target = self._repo.get_by_id(target_user_id)
        if target is None:
            raise NotFoundError("User account was not found.")

        if actor.role == UserRole.STORE_OWNER:
            assert_same_store(actor, target.store_id)
            if target.role == UserRole.SYSTEM_ADMIN.value:
                raise ForbiddenError("Store owners cannot modify platform administrators.")
        elif self._is_delegated_cashier_manager(actor):
            assert_same_store(actor, target.store_id)
            if target.role != UserRole.CASHIER.value:
                raise ForbiddenError("Administrator hanya dapat mengubah status akun Kasir.")
        elif actor.role != UserRole.SYSTEM_ADMIN:
            raise ForbiddenError("Insufficient permissions to update account status.")

        if target.id == actor.user_id and account_status != "active":
            raise ForbiddenError("Anda tidak dapat menonaktifkan akun Anda sendiri.")

        new_is_active = account_status == "active"
        target_role = UserRole(target.role)

        if not target.is_active and new_is_active and target.store_id is not None:
            store = self._repo.get_store_by_id(target.store_id)
            if store is not None:
                self._assert_role_quota_available(
                    store, target_role, exclude_user_id=target.id
                )

        if target.is_active and not new_is_active:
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
        linked_supplier_id_for_audit: uuid.UUID | None = None

        if new_is_active and target_role == UserRole.SUPPLIER:
            candidate_supplier_id = link_supplier_id or target.pending_supplier_id
            if candidate_supplier_id is not None:
                supplier = self._session.get(Supplier, candidate_supplier_id)
                if supplier is None:
                    raise NotFoundError("Profil mitra pemasok target tidak ditemukan.")
                if target.store_id is not None and supplier.store_id != target.store_id:
                    raise ForbiddenError("Pemasok tidak berada pada toko yang sama.")
                if supplier.user_id is not None and supplier.user_id != target.id:
                    raise ConflictError(
                        "Profil pemasok tersebut sudah terhubung ke akun pengguna lain."
                    )
                supplier.user_id = target.id
                if not supplier.email:
                    supplier.email = target.email
                target.pending_supplier_id = None
                linked_supplier_id_for_audit = supplier.id

        previous_status = target.effective_account_status
        target.account_status = account_status
        target.is_active = new_is_active

        revoked_count = 0
        if not new_is_active:
            revoked_count = self._auth_repo.revoke_all_user_sessions(
                target.id,
                now=now,
                reason=f"account_{account_status}",
            )

        audit = AuditService(self._session)
        if target.store_id is not None:
            audit.record_event(
                store_id=target.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="user.status_updated",
                entity_type="user",
                entity_id=target.id,
                metadata={
                    "previous_status": previous_status,
                    "new_status": account_status,
                    "revoked_sessions": revoked_count,
                    "linked_supplier_id": (
                        str(linked_supplier_id_for_audit)
                        if linked_supplier_id_for_audit is not None
                        else None
                    ),
                },
            )

        self._session.commit()
        audit.emit_committed_events()
        self._repo.refresh(target)
        emit_security_event(
            "user.status_updated",
            outcome="success",
            actor_user_id=actor.user_id,
            target_user_id=target.id,
            store_id=target.store_id,
            session_id=actor.session_id,
            details={"old_status": previous_status, "new_status": account_status},
        )
        return self._to_response(target)
