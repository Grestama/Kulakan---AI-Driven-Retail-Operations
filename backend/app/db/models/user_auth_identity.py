"""External authentication identity and single-use OAuth challenge ORM models (Phase 14)."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.user import User


class UserAuthIdentity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """External OIDC provider identity (e.g. Google `sub`) linked 1-to-1 to an internal User.

    Strictly separates provider-sourced profile attributes from internal Kulakan account data
    and prevents duplicate accounts even if a user later changes their Google email address.
    """

    __tablename__ = "user_auth_identities"
    __table_args__ = (
        CheckConstraint("provider IN ('google')", name="valid_provider"),
        UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_user_auth_identities_provider_subject",
        ),
        UniqueConstraint(
            "user_id",
            "provider",
            name="uq_user_auth_identities_user_provider",
        ),
        Index("ix_user_auth_identities_provider_email", "provider", "provider_email"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_subject: Mapped[str] = mapped_column(String(255), nullable=False)
    provider_email: Mapped[str | None] = mapped_column(String(320), nullable=True, default=None)
    provider_email_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    provider_display_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        default=None,
    )
    provider_avatar_url: Mapped[str | None] = mapped_column(
        String(1024),
        nullable=True,
        default=None,
    )
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_authenticated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    user: Mapped["User"] = relationship(back_populates="auth_identities")


class OAuthAuthChallenge(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Server-side hashed single-use OAuth states, continuation tokens, and ID-token replay keys."""

    __tablename__ = "oauth_auth_challenges"
    __table_args__ = (
        CheckConstraint(
            "challenge_type IN ('oauth_state', 'google_onboarding', "
            "'google_account_link', 'id_token_jti')",
            name="valid_challenge_type",
        ),
        Index("ix_oauth_auth_challenges_type_expires", "challenge_type", "expires_at"),
    )

    challenge_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
        default=None,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
