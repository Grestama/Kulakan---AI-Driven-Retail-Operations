"""Authentication service implementing login, refresh rotation, replay detection, and logout."""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.audit_events import emit_security_event
from app.core.security.dependencies import AuthContext
from app.core.security.password import (
    hash_password,
    needs_rehash,
    normalize_email,
    validate_password_policy,
    verify_dummy_password,
    verify_password,
)
from app.core.security.permissions import (
    STORE_SCOPED_ROLES,
    UserRole,
    resolve_effective_permissions,
)
from app.core.security.tokens import (
    create_access_token,
    decode_access_token,
    ensure_utc,
    generate_csrf_token,
    generate_refresh_token,
    hash_refresh_token,
)
from app.db.models.store import Store
from app.db.models.user import User
from app.db.models.user_session import UserSession
from app.modules.audit.service import AuditService
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import (
    AuthenticatedUserResponse,
    AuthTokenResponse,
    LogoutResponse,
    SupplierRegisterResponse,
)
from app.modules.suppliers.activation_service import (
    SupplierActivationService,
    normalize_whatsapp_e164,
)
from app.modules.suppliers.partner_token import generate_unique_store_partner_token
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    UnauthorizedError,
    ValidationAppError,
)

_INVALID_CREDENTIALS_MSG = "Invalid email or password."
_INVALID_REFRESH_MSG = "Invalid or expired refresh token."


class AuthService:
    """Deterministic business logic for authentication and session lifecycle."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repo = AuthRepository(session)

    @staticmethod
    def resolve_auth_providers(user: User, linked_providers: list[str] | None = None) -> list[str]:
        """Build sorted provider list (`google`, `local`) without exposing credential fields."""
        providers: set[str] = set()
        if linked_providers is not None:
            providers.update(linked_providers)
        else:
            for identity in user.auth_identities:
                providers.add(identity.provider)
        if user.password_hash:
            providers.add("local")
        return sorted(providers)

    @staticmethod
    def build_user_profile_from_model(
        user: User,
        *,
        linked_providers: list[str] | None = None,
    ) -> AuthenticatedUserResponse:
        """Build a safe public profile schema from a User ORM entity."""
        role = UserRole(user.role)
        perms = sorted(
            perm.value
            for perm in resolve_effective_permissions(role, user.permission_overrides_json)
        )
        return AuthenticatedUserResponse(
            id=user.id,
            full_name=user.full_name,
            email=user.email,
            role=role,
            store_id=user.store_id,
            is_active=user.is_active,
            account_status=user.effective_account_status,  # type: ignore[arg-type]
            email_verified=bool(user.email_verified),
            avatar_url=user.avatar_url,
            auth_providers=AuthService.resolve_auth_providers(
                user, linked_providers=linked_providers
            ),
            permissions=perms,
        )

    @staticmethod
    def build_user_profile_from_context(
        context: AuthContext,
        *,
        user: User | None = None,
        linked_providers: list[str] | None = None,
    ) -> AuthenticatedUserResponse:
        """Build a safe public profile schema from a verified AuthContext."""
        if user is not None:
            return AuthenticatedUserResponse(
                id=context.user_id,
                full_name=user.full_name,
                email=user.email,
                role=context.role,
                store_id=context.store_id,
                is_active=context.is_active,
                account_status=user.effective_account_status,  # type: ignore[arg-type]
                email_verified=bool(user.email_verified),
                avatar_url=user.avatar_url,
                auth_providers=AuthService.resolve_auth_providers(
                    user, linked_providers=linked_providers
                ),
                permissions=sorted(perm.value for perm in context.permissions),
            )
        return AuthenticatedUserResponse(
            id=context.user_id,
            full_name=context.full_name,
            email=context.email,
            role=context.role,
            store_id=context.store_id,
            is_active=context.is_active,
            account_status="active" if context.is_active else "disabled",
            permissions=sorted(perm.value for perm in context.permissions),
        )

    def _validate_user_can_authenticate(self, user: User | None) -> bool:
        """Verify user active status, account lifecycle status, and associated store status."""
        if user is None or not user.is_active or user.effective_account_status != "active":
            return False
        role = UserRole(user.role)
        if role in STORE_SCOPED_ROLES and user.store_id is None:
            return False
        if user.store_id is not None:
            store = self._repo.get_store_by_id(user.store_id)
            if store is None or store.status != "active":
                return False
        return True

    def issue_session_for_user(
        self,
        user: User,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
        auth_method: str = "local",
        commit: bool = True,
        known_linked_providers: list[str] | None = None,
    ) -> tuple[AuthTokenResponse, str, str, UserSession]:
        """Create a persisted UserSession, hashed refresh token, JWT access token & CSRF token."""
        now = datetime.now(UTC)
        session_ttl = timedelta(days=self._settings.refresh_token_expire_days)
        session_expires_at = now + session_ttl
        session_id = uuid.uuid4()

        # Defer intermediate flushes when committing in this call so remote DBs execute in one RTT.
        flush_immediately = not commit
        user_session = self._repo.create_session(
            user_id=user.id,
            expires_at=session_expires_at,
            last_used_at=now,
            user_agent=user_agent,
            ip_address=ip_address,
            session_id=session_id,
            flush=flush_immediately,
        )

        raw_refresh_token = generate_refresh_token()
        self._repo.create_refresh_token(
            session_id=session_id,
            token_hash=hash_refresh_token(raw_refresh_token),
            expires_at=session_expires_at,
            flush=flush_immediately,
        )

        user.last_login_at = now
        linked_providers = (
            list(known_linked_providers)
            if known_linked_providers is not None
            else [identity.provider for identity in self._repo.get_identities_for_user(user.id)]
        )
        if commit:
            self._session.commit()

        role = UserRole(user.role)
        access_token, expires_in = create_access_token(
            user_id=user.id,
            session_id=user_session.id,
            role=role,
            store_id=user.store_id,
            settings=self._settings,
        )
        csrf_token = generate_csrf_token()

        emit_security_event(
            "auth.login_succeeded",
            outcome="success",
            actor_user_id=user.id,
            store_id=user.store_id,
            session_id=user_session.id,
            details={"role": role.value, "method": auth_method},
        )

        response = AuthTokenResponse(
            access_token=access_token,
            expires_in=expires_in,
            user=self.build_user_profile_from_model(user, linked_providers=linked_providers),
        )
        return response, raw_refresh_token, csrf_token, user_session

    def login(
        self,
        *,
        email: str,
        password: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[AuthTokenResponse, str, str]:
        """Authenticate credentials and return (token_response, raw_refresh_token, csrf_token)."""
        normalized_email = normalize_email(email)
        user = self._repo.get_user_by_email(normalized_email)

        if user is None or not user.password_hash:
            verify_dummy_password(password)
            emit_security_event(
                "auth.login_failed",
                outcome="failed",
                target_user_id=user.id if user else None,
                store_id=user.store_id if user else None,
                details={
                    "reason": "no_local_credentials" if user is not None else "invalid_credentials"
                },
            )
            raise UnauthorizedError(_INVALID_CREDENTIALS_MSG)

        if not verify_password(password, user.password_hash):
            emit_security_event(
                "auth.login_failed",
                outcome="failed",
                target_user_id=user.id,
                store_id=user.store_id,
                details={"reason": "invalid_credentials"},
            )
            raise UnauthorizedError(_INVALID_CREDENTIALS_MSG)

        if not self._validate_user_can_authenticate(user):
            emit_security_event(
                "auth.login_rejected_inactive",
                outcome="denied",
                target_user_id=user.id,
                store_id=user.store_id,
                details={
                    "reason": "inactive_account_or_store",
                    "account_status": user.effective_account_status,
                },
            )
            raise UnauthorizedError(_INVALID_CREDENTIALS_MSG)

        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        response, raw_refresh_token, csrf_token, _ = self.issue_session_for_user(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
            auth_method="local",
        )
        return response, raw_refresh_token, csrf_token

    def register_umkm_owner(
        self,
        *,
        full_name: str,
        email: str,
        password: str,
        store_name: str,
        business_type: str = "culinary",
        timezone: str = "Asia/Jakarta",
        consignment_enabled: bool | None = None,
        expiry_warning_days: int = 3,
        expiry_usable_until_policy: str = "inclusive_expiry_date",
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[AuthTokenResponse, str, str]:
        """Atomically provision a new UMKM Store and `store_owner` account with password auth."""
        normalized_email = normalize_email(email)
        validated_password = validate_password_policy(password)
        clean_tz = timezone.strip()
        try:
            ZoneInfo(clean_tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValidationAppError(f"Zona waktu IANA tidak valid: '{clean_tz}'.") from exc

        if self._repo.get_user_by_email(normalized_email) is not None:
            raise ConflictError(
                "Email ini sudah terdaftar di Kulakan. Silakan masuk atau gunakan email lain.",
                error_code="EMAIL_ALREADY_REGISTERED",
            )

        effective_consignment = (
            consignment_enabled
            if consignment_enabled is not None
            else (business_type != "culinary")
        )
        store_id = uuid.uuid4()
        user_id = uuid.uuid4()
        store = Store(
            id=store_id,
            name=store_name.strip(),
            status="active",
            timezone=clean_tz,
            business_type=business_type,
            consignment_enabled=effective_consignment,
            expiry_warning_days=expiry_warning_days,
            expiry_usable_until_policy=expiry_usable_until_policy,
            partner_token=generate_unique_store_partner_token(self._session),
            partner_token_updated_at=datetime.now(UTC),
        )
        self._session.add(store)

        # Role is ALWAYS server-assigned as `store_owner` on public UMKM registration.
        user = User(
            id=user_id,
            store_id=store_id,
            email=normalized_email,
            email_verified=False,
            full_name=full_name.strip(),
            password_hash=hash_password(validated_password),
            role=UserRole.STORE_OWNER.value,
            account_status="active",
            is_active=True,
        )
        self._session.add(user)
        self._session.flush()

        AuditService(self._session).record_event(
            store_id=store_id,
            actor_id=user_id,
            actor_role=UserRole.STORE_OWNER.value,
            action="auth.umkm_registered",
            entity_type="store",
            entity_id=store_id,
            metadata={
                "business_type": business_type,
                "consignment_enabled": effective_consignment,
                "expiry_warning_days": expiry_warning_days,
                "expiry_usable_until_policy": expiry_usable_until_policy,
                "timezone": clean_tz,
            },
            flush=False,
        )
        emit_security_event(
            "auth.umkm_registered",
            outcome="success",
            actor_user_id=user_id,
            store_id=store_id,
            details={"business_type": business_type, "timezone": clean_tz},
        )

        response, raw_refresh_token, csrf_token, _ = self.issue_session_for_user(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
            auth_method="local_register",
            commit=True,
            known_linked_providers=[],
        )
        return response, raw_refresh_token, csrf_token

    def register_supplier_via_invitation(
        self,
        *,
        activation_token: str,
        full_name: str,
        email: str,
        password: str,
        whatsapp_phone: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[SupplierRegisterResponse, str | None, str | None]:
        """Create a password-based Supplier account strictly bound to a single-use UMKM invite."""
        normalized_email = normalize_email(email)
        validated_password = validate_password_policy(password)
        normalized_wa = normalize_whatsapp_e164(whatsapp_phone) if whatsapp_phone else None

        if self._repo.get_user_by_email(normalized_email) is not None:
            raise ConflictError(
                "Email ini sudah terdaftar di Kulakan. Silakan masuk atau gunakan email lain.",
                error_code="EMAIL_ALREADY_REGISTERED",
            )

        inv, supplier, store = SupplierActivationService(
            self._session, self._settings
        ).load_valid_invitation_by_token(activation_token.strip())

        expected_email = (
            normalize_email(inv.invited_email)
            if inv.invited_email
            else (normalize_email(supplier.email) if supplier.email else None)
        )
        if expected_email is not None and expected_email != normalized_email:
            emit_security_event(
                "auth.local_supplier_register_rejected_email_mismatch",
                outcome="denied",
                store_id=supplier.store_id,
                details={
                    "supplier_id": str(supplier.id),
                    "invitation_id": str(inv.id),
                },
            )
            raise ForbiddenError(
                "Email tidak cocok dengan email undangan mitra yang didaftarkan oleh Pemilik Toko.",
                error_code="SUPPLIER_EMAIL_VERIFICATION_REQUIRED",
            )

        now = datetime.now(UTC)
        immediate_activation = expected_email is not None and expected_email == normalized_email

        # Role, store_id, and supplier binding are strictly derived from the signed invitation.
        user_id = uuid.uuid4()
        user = User(
            id=user_id,
            store_id=supplier.store_id,
            email=normalized_email,
            email_verified=False,
            full_name=full_name.strip()[:255],
            password_hash=hash_password(validated_password),
            role=UserRole.SUPPLIER.value,
            account_status="active" if immediate_activation else "pending",
            is_active=immediate_activation,
            pending_supplier_id=None if immediate_activation else supplier.id,
        )
        self._session.add(user)
        self._session.flush()

        inv.status = "used"
        inv.used_at = now
        inv.used_by_user_id = user_id
        if immediate_activation:
            supplier.user_id = user_id
        if normalized_wa and not supplier.whatsapp_phone_e164:
            supplier.whatsapp_phone_e164 = normalized_wa

        AuditService(self._session).record_event(
            store_id=supplier.store_id,
            actor_id=user_id,
            actor_role=UserRole.SUPPLIER.value,
            action="auth.supplier_registered_via_invitation",
            entity_type="supplier",
            entity_id=supplier.id,
            metadata={
                "invitation_id": str(inv.id),
                "immediate_activation": immediate_activation,
            },
            flush=False,
        )
        emit_security_event(
            "auth.supplier_registered_via_invitation",
            outcome="success",
            actor_user_id=user_id,
            store_id=supplier.store_id,
            details={"immediate_activation": immediate_activation},
        )

        if not immediate_activation:
            self._session.commit()
            return (
                SupplierRegisterResponse(
                    outcome="account_pending",
                    message=(
                        f"Akun pemasok untuk {supplier.name} di {store.name} berhasil dibuat "
                        "dan menunggu persetujuan Pemilik Toko sebelum dapat masuk."
                    ),
                    store_name=store.name,
                    supplier_name=supplier.name,
                    supplier_code=supplier.supplier_code,
                ),
                None,
                None,
            )

        token_resp, raw_refresh, csrf_token, _ = self.issue_session_for_user(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
            auth_method="local_supplier_invitation",
            commit=True,
            known_linked_providers=[],
        )
        return (
            SupplierRegisterResponse(
                outcome="authenticated",
                message=f"Akun pemasok {supplier.name} di {store.name} berhasil diaktifkan.",
                access_token=token_resp.access_token,
                expires_in=token_resp.expires_in,
                user=token_resp.user,
                store_name=store.name,
                supplier_name=supplier.name,
                supplier_code=supplier.supplier_code,
            ),
            raw_refresh,
            csrf_token,
        )

    def refresh(self, *, raw_refresh_token: str | None) -> tuple[AuthTokenResponse, str, str]:
        """Validate and rotate an opaque refresh token; revoke session on reuse."""
        if not raw_refresh_token or not raw_refresh_token.strip():
            raise UnauthorizedError(_INVALID_REFRESH_MSG)

        token_digest = hash_refresh_token(raw_refresh_token.strip())
        token_record = self._repo.get_refresh_token_by_hash(token_digest)
        if token_record is None:
            raise UnauthorizedError(_INVALID_REFRESH_MSG)

        user_session = self._repo.get_session_by_id(token_record.session_id)
        if user_session is None:
            raise UnauthorizedError(_INVALID_REFRESH_MSG)

        now = datetime.now(UTC)

        # Replay detection: a consumed refresh token presented again indicates theft/replay.
        if token_record.consumed_at is not None:
            self._repo.revoke_session_and_tokens(
                user_session,
                now=now,
                reason="refresh_token_reuse_detected",
            )
            self._session.commit()
            emit_security_event(
                "auth.refresh_token_reuse_detected",
                outcome="security_alert",
                actor_user_id=user_session.user_id,
                session_id=user_session.id,
                details={"reason": "session_family_revoked"},
            )
            raise UnauthorizedError(_INVALID_REFRESH_MSG)

        if token_record.revoked_at is not None or user_session.revoked_at is not None:
            raise UnauthorizedError(_INVALID_REFRESH_MSG)

        if ensure_utc(token_record.expires_at) <= now or ensure_utc(user_session.expires_at) <= now:
            raise UnauthorizedError(_INVALID_REFRESH_MSG)

        user = self._repo.get_user_by_id(user_session.user_id)
        if not self._validate_user_can_authenticate(user):
            self._repo.revoke_session_and_tokens(
                user_session,
                now=now,
                reason="inactive_account_or_store",
            )
            self._session.commit()
            raise UnauthorizedError(_INVALID_REFRESH_MSG)
        assert user is not None

        if user.password_changed_at is not None and ensure_utc(
            user.password_changed_at
        ) > ensure_utc(user_session.created_at):
            self._repo.revoke_session_and_tokens(
                user_session,
                now=now,
                reason="password_changed",
            )
            self._session.commit()
            raise UnauthorizedError(_INVALID_REFRESH_MSG)

        new_raw_refresh = generate_refresh_token()
        new_expires_at = min(
            ensure_utc(user_session.expires_at),
            now + timedelta(days=self._settings.refresh_token_expire_days),
        )
        new_token_record = self._repo.create_refresh_token(
            session_id=user_session.id,
            token_hash=hash_refresh_token(new_raw_refresh),
            expires_at=new_expires_at,
        )
        token_record.consumed_at = now
        token_record.replaced_by_id = new_token_record.id
        user_session.last_used_at = now
        self._session.commit()

        role = UserRole(user.role)
        access_token, expires_in = create_access_token(
            user_id=user.id,
            session_id=user_session.id,
            role=role,
            store_id=user.store_id,
            settings=self._settings,
        )
        csrf_token = generate_csrf_token()

        emit_security_event(
            "auth.token_refreshed",
            outcome="success",
            actor_user_id=user.id,
            store_id=user.store_id,
            session_id=user_session.id,
        )

        response = AuthTokenResponse(
            access_token=access_token,
            expires_in=expires_in,
            user=self.build_user_profile_from_model(user),
        )
        return response, new_raw_refresh, csrf_token

    def logout(
        self,
        *,
        raw_refresh_token: str | None,
        bearer_token: str | None,
    ) -> LogoutResponse:
        """Revoke the current UserSession and its refresh tokens."""
        target_session: UserSession | None = None

        if raw_refresh_token and raw_refresh_token.strip():
            token_record = self._repo.get_refresh_token_by_hash(
                hash_refresh_token(raw_refresh_token.strip())
            )
            if token_record is not None:
                target_session = self._repo.get_session_by_id(token_record.session_id)

        if target_session is None and bearer_token:
            payload = decode_access_token(bearer_token, self._settings)
            candidate = self._repo.get_session_by_id(payload.sid)
            if candidate is not None and candidate.user_id == payload.sub:
                target_session = candidate

        if target_session is None or target_session.revoked_at is not None:
            raise UnauthorizedError("Authentication session is missing or already revoked.")

        now = datetime.now(UTC)
        self._repo.revoke_session_and_tokens(target_session, now=now, reason="logout")
        self._session.commit()

        emit_security_event(
            "auth.logout_succeeded",
            outcome="success",
            actor_user_id=target_session.user_id,
            session_id=target_session.id,
        )
        return LogoutResponse()
