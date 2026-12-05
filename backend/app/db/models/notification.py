"""Notification ORM model supporting persistent in-app operational alerts (FR-035, FR-036)."""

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
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.store import Store
    from app.db.models.user import User


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent store-scoped, recipient-scoped notification with active-alert deduplication.

    Separates read state (``is_read`` / ``read_at``) from operational resolution
    (``resolved_at`` / ``resolved_by`` / ``resolution_reason``) so reading an alert never
    silently resolves the underlying expiry, critical stock, or reconciliation issue.
    """

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "notification_type IN ('expiry_warning', 'low_stock', "
            "'reconciliation_review', 'report_approval_required', 'transaction_status')",
            name="valid_notification_type",
        ),
        CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name="valid_severity",
        ),
        CheckConstraint(
            "channel IN ('in_app')",
            name="valid_channel",
        ),
        CheckConstraint(
            "(NOT is_read AND read_at IS NULL) OR (is_read AND read_at IS NOT NULL)",
            name="consistent_read_state",
        ),
        Index(
            "uq_notifications_store_recipient_active_dedup",
            "store_id",
            "recipient_user_id",
            "deduplication_key",
            unique=True,
            postgresql_where=text("resolved_at IS NULL"),
            sqlite_where=text("resolved_at IS NULL"),
        ),
        Index(
            "ix_notifications_recipient_read_created",
            "store_id",
            "recipient_user_id",
            "is_read",
            "created_at",
        ),
        Index(
            "ix_notifications_store_type_resolved",
            "store_id",
            "notification_type",
            "resolved_at",
        ),
        Index(
            "ix_notifications_store_entity",
            "store_id",
            "related_entity_type",
            "related_entity_id",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    recipient_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipient_role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    notification_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="warning",
        server_default="warning",
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    related_entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    related_entity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
        default=None,
    )
    deduplication_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="in_app",
        server_default="in_app",
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
        default=None,
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        index=True,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
        index=True,
    )
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    resolution_reason: Mapped[str | None] = mapped_column(String(255), nullable=True, default=None)

    store: Mapped["Store"] = relationship()
    recipient_user: Mapped["User"] = relationship(foreign_keys=[recipient_user_id])
