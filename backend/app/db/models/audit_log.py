"""AuditLog ORM model recording traceable domain changes (FR-037)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Uuid, event, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class AuditLog(UUIDPrimaryKeyMixin, Base):
    """Append-only audit trail entry for critical domain mutations (FR-037)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_store_entity", "store_id", "entity_type", "entity_id"),
        Index("ix_audit_logs_store_created_at", "store_id", "created_at"),
        Index("ix_audit_logs_store_action_created", "store_id", "action", "created_at"),
        Index("ix_audit_logs_store_actor_created", "store_id", "actor_id", "created_at"),
    )

    store_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_role: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        default=None,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    previous_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
        default=None,
    )
    new_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
        default=None,
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True, default=None)
    correlation_id: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )


def _block_audit_log_mutation(_mapper: Any, _connection: Any, _target: Any) -> None:
    raise ValueError(
        "AuditLog / Decision Log records are strictly append-only "
        "and cannot be modified or deleted."
    )


event.listen(AuditLog, "before_update", _block_audit_log_mutation)
event.listen(AuditLog, "before_delete", _block_audit_log_mutation)
