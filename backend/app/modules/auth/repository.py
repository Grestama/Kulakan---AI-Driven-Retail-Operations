"""Database repository for authentication users, sessions, and refresh tokens."""

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models.refresh_token import RefreshToken
from app.db.models.store import Store
from app.db.models.user import User
from app.db.models.user_auth_identity import OAuthAuthChallenge, UserAuthIdentity
from app.db.models.user_session import UserSession
from app.db.repositories.base import BaseRepository


class AuthRepository(BaseRepository[UserSession]):
    """Data access operations for authentication sessions and refresh tokens."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, UserSession)

    def get_user_by_email(self, normalized_email: str) -> User | None:
        """Fetch a user by normalized email address."""
        stmt = select(User).where(User.email == normalized_email)
        return self.session.scalars(stmt).first()

    def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        """Fetch a user by UUID primary key."""
        return self.session.get(User, user_id)

    def get_store_by_id(self, store_id: uuid.UUID) -> Store | None:
        """Fetch a store by UUID primary key."""
        return self.session.get(Store, store_id)

    def create_session(
        self,
        *,
        user_id: uuid.UUID,
        expires_at: datetime,
        last_used_at: datetime,
        user_agent: str | None = None,
        ip_address: str | None = None,
        session_id: uuid.UUID | None = None,
        flush: bool = True,
    ) -> UserSession:
        """Create and stage a new UserSession."""
        session_record = UserSession(
            id=session_id or uuid.uuid4(),
            user_id=user_id,
            expires_at=expires_at,
            last_used_at=last_used_at,
            user_agent=user_agent[:512] if user_agent else None,
            ip_address=ip_address[:64] if ip_address else None,
        )
        self.session.add(session_record)
        if flush:
            self.session.flush()
        return session_record

    def get_session_by_id(self, session_id: uuid.UUID) -> UserSession | None:
        """Fetch a UserSession by its UUID."""
        return self.session.get(UserSession, session_id)

    def create_refresh_token(
        self,
        *,
        session_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
        flush: bool = True,
    ) -> RefreshToken:
        """Create and stage a new hashed RefreshToken."""
        record = RefreshToken(
            session_id=session_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self.session.add(record)
        if flush:
            self.session.flush()
        return record

    def get_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Look up a RefreshToken record by its SHA-256 hex digest."""
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        return self.session.scalars(stmt).first()

    def revoke_session_and_tokens(
        self,
        user_session: UserSession,
        *,
        now: datetime,
        reason: str,
    ) -> None:
        """Revoke a session and all unrevoked refresh tokens belonging to it."""
        if user_session.revoked_at is None:
            user_session.revoked_at = now
            user_session.revoked_reason = reason

        self.session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.session_id == user_session.id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        self.session.flush()

    def revoke_all_user_sessions(
        self,
        user_id: uuid.UUID,
        *,
        now: datetime,
        reason: str,
    ) -> int:
        """Revoke every active session and active refresh token for a user."""
        stmt = select(UserSession).where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
        active_sessions = list(self.session.scalars(stmt).all())
        if not active_sessions:
            return 0

        session_ids = [s.id for s in active_sessions]
        for active_session in active_sessions:
            active_session.revoked_at = now
            active_session.revoked_reason = reason

        self.session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.session_id.in_(session_ids),
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        self.session.flush()
        return len(active_sessions)

    def list_active_sessions_for_user(
        self,
        user_id: uuid.UUID,
        *,
        now: datetime,
    ) -> list[UserSession]:
        """Return unrevoked, unexpired sessions belonging to `user_id` ordered by recency."""
        stmt = (
            select(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .order_by(UserSession.last_used_at.desc())
        )
        return list(self.session.scalars(stmt).all())

    def get_identity_by_provider_subject(
        self,
        *,
        provider: str,
        provider_subject: str,
    ) -> UserAuthIdentity | None:
        """Fetch an external auth identity by `(provider, provider_subject)`."""
        stmt = select(UserAuthIdentity).where(
            UserAuthIdentity.provider == provider,
            UserAuthIdentity.provider_subject == provider_subject,
        )
        return self.session.scalars(stmt).first()

    def get_user_identity(
        self,
        *,
        user_id: uuid.UUID,
        provider: str,
    ) -> UserAuthIdentity | None:
        """Fetch a user's linked identity for a specific provider (e.g. `google`)."""
        stmt = select(UserAuthIdentity).where(
            UserAuthIdentity.user_id == user_id,
            UserAuthIdentity.provider == provider,
        )
        return self.session.scalars(stmt).first()

    def get_identities_for_user(self, user_id: uuid.UUID) -> list[UserAuthIdentity]:
        """Fetch all external auth identities linked to `user_id`."""
        stmt = (
            select(UserAuthIdentity)
            .where(UserAuthIdentity.user_id == user_id)
            .order_by(UserAuthIdentity.linked_at.asc())
        )
        return list(self.session.scalars(stmt).all())

    def create_identity(
        self,
        *,
        user_id: uuid.UUID,
        provider: str,
        provider_subject: str,
        provider_email: str | None,
        provider_email_verified: bool,
        provider_display_name: str | None,
        provider_avatar_url: str | None,
        now: datetime,
    ) -> UserAuthIdentity:
        """Stage a new external provider identity link."""
        identity = UserAuthIdentity(
            user_id=user_id,
            provider=provider,
            provider_subject=provider_subject,
            provider_email=provider_email,
            provider_email_verified=provider_email_verified,
            provider_display_name=provider_display_name,
            provider_avatar_url=provider_avatar_url,
            linked_at=now,
            last_authenticated_at=now,
        )
        self.session.add(identity)
        self.session.flush()
        return identity

    def create_challenge(
        self,
        *,
        challenge_type: str,
        token_hash: str,
        expires_at: datetime,
        payload_json: dict[str, object] | None = None,
        consumed_at: datetime | None = None,
    ) -> OAuthAuthChallenge:
        """Stage a hashed single-use OAuth state, continuation token, or replay guard entry."""
        challenge = OAuthAuthChallenge(
            challenge_type=challenge_type,
            token_hash=token_hash,
            payload_json=payload_json,
            expires_at=expires_at,
            consumed_at=consumed_at,
        )
        self.session.add(challenge)
        self.session.flush()
        return challenge

    def get_challenge_by_hash(
        self,
        *,
        token_hash: str,
        challenge_type: str | None = None,
    ) -> OAuthAuthChallenge | None:
        """Look up a hashed challenge record."""
        stmt = select(OAuthAuthChallenge).where(OAuthAuthChallenge.token_hash == token_hash)
        if challenge_type is not None:
            stmt = stmt.where(OAuthAuthChallenge.challenge_type == challenge_type)
        return self.session.scalars(stmt).first()
