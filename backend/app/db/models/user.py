"""User ORM model supporting Kulakan authentication and role-based access control."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.store import Store
    from app.db.models.user_session import UserSession


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Authenticated platform, store, or supplier account."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('store_owner', 'cashier', 'store_admin', 'supplier', 'system_admin')",
            name="valid_role",
        ),
        CheckConstraint(
            "(role IN ('store_owner', 'cashier', 'store_admin') AND store_id IS NOT NULL) "
            "OR (role = 'system_admin' AND store_id IS NULL) "
            "OR (role = 'supplier')",
            name="role_store_scope",
        ),
        Index("ix_users_store_id_role_is_active", "store_id", "role", "is_active"),
    )

    store_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        index=True,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    store: Mapped["Store | None"] = relationship(back_populates="users")
    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
