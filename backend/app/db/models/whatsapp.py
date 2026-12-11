"""WhatsApp conversation session & inbound/outbound message ledger ORM models (Phase 15)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _json_variant() -> JSON:
    return JSON().with_variant(JSONB(astext_type=Text()), "postgresql")


class WhatsAppConversationSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Stateful two-step WhatsApp delivery confirmation session per verified sender & mode."""

    __tablename__ = "whatsapp_conversation_sessions"
    __table_args__ = (
        CheckConstraint(
            "channel_mode IN ('demo', 'production')",
            name="valid_wa_session_channel_mode",
        ),
        CheckConstraint(
            "state IN ('idle', 'awaiting_confirmation', 'completed', 'cancelled', 'unverified')",
            name="valid_wa_session_state",
        ),
        Index("ix_wa_sessions_sender_mode", "sender_phone_e164", "channel_mode"),
    )

    session_key: Mapped[str] = mapped_column(
        String(140),
        nullable=False,
        unique=True,
        index=True,
    )
    store_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    sender_phone_e164: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    channel_mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="demo",
        server_default="demo",
    )
    state: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="idle",
        server_default="idle",
    )
    draft_payload_json: Mapped[dict[str, Any] | None] = mapped_column(
        _json_variant(),
        nullable=True,
        default=None,
    )
    last_shipment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_shipments.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    last_inbound_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )


class WhatsAppInboundMessage(UUIDPrimaryKeyMixin, Base):
    """Idempotent inbound/outbound WhatsApp webhook & demo simulator message log."""

    __tablename__ = "whatsapp_inbound_messages"
    __table_args__ = (
        CheckConstraint(
            "channel_mode IN ('demo', 'production')",
            name="valid_wa_msg_channel_mode",
        ),
        CheckConstraint(
            "direction IN ('inbound', 'outbound')",
            name="valid_wa_msg_direction",
        ),
        CheckConstraint(
            "NOT (channel_mode = 'demo' AND signature_verified)",
            name="demo_message_never_marked_signature_verified",
        ),
        UniqueConstraint(
            "channel_mode",
            "direction",
            "provider_message_id",
            name="uq_wa_inbound_messages_mode_dir_provider",
        ),
        Index("ix_wa_messages_store_mode_created", "store_id", "channel_mode", "created_at"),
    )

    store_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    channel_mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="demo",
        server_default="demo",
    )
    provider_message_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    sender_phone_e164: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="inbound",
        server_default="inbound",
    )
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    raw_payload_json: Mapped[dict[str, Any] | None] = mapped_column(
        _json_variant(),
        nullable=True,
        default=None,
    )
    signature_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    processing_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="processed",
        server_default="processed",
    )
    shipment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_shipments.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
