"""Authentication service implementing login, refresh rotation, replay detection, and logout."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.audit_events import emit_security_event
from app.core.security.dependencies import AuthContext
from app.core.security.password import (
    hash_password,
    needs_rehash,
    normalize_email,
    verify_dummy_password,
    verify_password,
)
from app.core.security.permissions import (
    STORE_SCOPED_ROLES,
    UserRole,
    get_permissions_for_role,
)
from app.core.security.tokens import (
    create_access_token,
    decode_access_token,
    ensure_utc,
    generate_csrf_token,
    generate_refresh_token,
    hash_refresh_token,
)
from app.db.models.user import User
from app.db.models.user_session import UserSession
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import (
    AuthenticatedUserResponse,
    AuthTokenResponse,
    LogoutResponse,
)
from app.shared.exceptions.base import UnauthorizedError

_INVALID_CREDENTIALS_MSG = "Invalid email or password."
_INVALID_REFRESH_MSG = "Invalid or expired refresh token."


class AuthService:
    """Deterministic business logic for authentication and session lifecycle."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repo = AuthRepository(session)

    @staticmethod
    def build_user_profile_from_model(user: User) -> AuthenticatedUserResponse:
        """Build a safe public profile schema from a User ORM entity."""
        role = UserRole(user.role)
        perms = sorted(perm.value for perm in get_permissions_for_role(role))
        return AuthenticatedUserResponse(
            id=user.id,
            full_name=user.full_name,
            email=user.email,
            role=role,
            store_id=user.store_id,
            is_active=user.is_active,
            permissions=perms,
        )

    @staticmethod
    def build_user_profile_from_context(context: AuthContext) -> AuthenticatedUserResponse:
        """Build a safe public profile schema from a verified AuthContext."""
        return AuthenticatedUserResponse(
            id=context.user_id,
            full_name=context.full_name,
            email=context.email,
            role=context.role,
            store_id=context.store_id,
            is_active=context.is_active,
            permissions=sorted(perm.value for perm in context.permissions),
        )

    def _validate_user_can_authenticate(self, user: User | None) -> bool:
        """Verify user active status and associated store active status."""
        if user is None or not user.is_active:
            return False
        role = UserRole(user.role)
        if role in STORE_SCOPED_ROLES and user.store_id is None:
            return False
        if user.store_id is not None:
            store = self._repo.get_store_by_id(user.store_id)
            if store is None or store.status != "active":
                return False
        return True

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

        if user is None:
            verify_dummy_password(password)
            emit_security_event(
                "auth.login_failed",
                outcome="failed",
                details={"reason": "invalid_credentials"},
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
                details={"reason": "inactive_account_or_store"},
            )
            raise UnauthorizedError(_INVALID_CREDENTIALS_MSG)

        now = datetime.now(UTC)
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        session_ttl = timedelta(days=self._settings.refresh_token_expire_days)
        session_expires_at = now + session_ttl

        user_session = self._repo.create_session(
            user_id=user.id,
            expires_at=session_expires_at,
            last_used_at=now,
            user_agent=user_agent,
            ip_address=ip_address,
        )

        raw_refresh_token = generate_refresh_token()
        self._repo.create_refresh_token(
            session_id=user_session.id,
            token_hash=hash_refresh_token(raw_refresh_token),
            expires_at=session_expires_at,
        )

        user.last_login_at = now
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
            details={"role": role.value},
        )

        response = AuthTokenResponse(
            access_token=access_token,
            expires_in=expires_in,
            user=self.build_user_profile_from_model(user),
        )
        return response, raw_refresh_token, csrf_token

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
