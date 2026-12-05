"""Database repository for authentication users, sessions, and refresh tokens."""

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models.refresh_token import RefreshToken
from app.db.models.store import Store
from app.db.models.user import User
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
    ) -> UserSession:
        """Create and stage a new UserSession."""
        session_record = UserSession(
            user_id=user_id,
            expires_at=expires_at,
            last_used_at=last_used_at,
            user_agent=user_agent[:512] if user_agent else None,
            ip_address=ip_address[:64] if ip_address else None,
        )
        self.session.add(session_record)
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
    ) -> RefreshToken:
        """Create and stage a new hashed RefreshToken."""
        record = RefreshToken(
            session_id=session_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self.session.add(record)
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
