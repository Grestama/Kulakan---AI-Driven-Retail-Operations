"""Phase 8 Compliant WhatsApp Business Operational Channel ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.store import Store
    from app.db.models.user import User


class WhatsAppUserLink(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Verified binding between an internal Kulakan UMKM user and their WhatsApp phone."""

    __tablename__ = "whatsapp_user_links"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_verification', 'verified', 'unlinked', 'revoked')",
            name="valid_wa_link_status",
        ),
        Index(
            "uq_wa_user_links_store_verified_phone",
            "store_id",
            "phone_e164",
            unique=True,
            postgresql_where=text("status = 'verified'"),
            sqlite_where=text("status = 'verified'"),
        ),
        Index(
            "uq_wa_user_links_store_active_user",
            "store_id",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('pending_verification', 'verified')"),
            sqlite_where=text("status IN ('pending_verification', 'verified')"),
        ),
        Index("ix_wa_user_links_phone_status", "phone_e164", "status"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    phone_e164: Mapped[str] = mapped_column(String(32), nullable=False)
    verification_code_hash: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    verification_code_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending_verification",
        server_default="pending_verification",
        index=True,
    )
    opt_in_notifications: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    unlinked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    last_interaction_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    store: Mapped[Store] = relationship()
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class WhatsAppMessageTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Store-scoped registry of Meta WhatsApp Cloud API utility/service templates."""

    __tablename__ = "whatsapp_message_templates"
    __table_args__ = (
        CheckConstraint(
            "category IN ('utility', 'authentication', 'marketing', 'service')",
            name="valid_wa_template_category",
        ),
        CheckConstraint(
            "meta_approval_status IN ('draft', 'pending_meta_review', 'approved', 'rejected')",
            name="valid_wa_template_approval_status",
        ),
        UniqueConstraint(
            "store_id",
            "template_name",
            "language_code",
            name="uq_wa_templates_store_name_lang",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    template_name: Mapped[str] = mapped_column(String(128), nullable=False)
    purpose_code: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    category: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="utility",
        server_default="utility",
    )
    language_code: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="id",
        server_default="id",
    )
    body_preview: Mapped[str] = mapped_column(Text, nullable=False)
    meta_approval_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )


class WhatsAppUsageRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-message WhatsApp operational delivery, category, and estimated cost ledger."""

    __tablename__ = "whatsapp_usage_records"
    __table_args__ = (
        CheckConstraint(
            "direction IN ('inbound', 'outbound')",
            name="valid_wa_usage_direction",
        ),
        CheckConstraint(
            "channel_mode IN ('production', 'demo')",
            name="valid_wa_usage_channel_mode",
        ),
        CheckConstraint(
            "message_category IN ('service', 'utility', 'authentication', "
            "'marketing', 'inbound_free')",
            name="valid_wa_usage_category",
        ),
        CheckConstraint(
            "delivery_status IN ('received', 'queued', 'sent', 'delivered', "
            "'read', 'failed', 'simulated')",
            name="valid_wa_usage_delivery_status",
        ),
        CheckConstraint(
            "estimated_cost_idr >= 0",
            name="non_negative_wa_estimated_cost",
        ),
        Index(
            "ix_wa_usage_store_created_mode",
            "store_id",
            "created_at",
            "channel_mode",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_link_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("whatsapp_user_links.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    wamid: Mapped[str | None] = mapped_column(
        String(160),
        nullable=True,
        default=None,
        unique=True,
        index=True,
    )
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    channel_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    message_category: Mapped[str] = mapped_column(String(24), nullable=False)
    template_name: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    command_name: Mapped[str | None] = mapped_column(String(48), nullable=True, default=None)
    delivery_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="received",
        server_default="received",
        index=True,
    )
    failure_reason: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    estimated_cost_idr: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00",
    )
    billable: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    within_free_tier: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )


class WhatsAppStoreQuota(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-store monthly WhatsApp messaging quota and cost-control guardrail."""

    __tablename__ = "whatsapp_store_quotas"
    __table_args__ = (
        CheckConstraint("monthly_outbound_limit >= 0", name="non_negative_outbound_limit"),
        CheckConstraint("monthly_utility_limit >= 0", name="non_negative_utility_limit"),
        CheckConstraint("monthly_budget_cap_idr >= 0", name="non_negative_budget_cap"),
        CheckConstraint(
            "free_service_monthly_allowance >= 0",
            name="non_negative_free_service_allowance",
        ),
        CheckConstraint(
            "alert_on_quota_pct >= 10 AND alert_on_quota_pct <= 100",
            name="valid_alert_quota_pct",
        ),
        UniqueConstraint("store_id", name="uq_wa_store_quotas_store_id"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    monthly_outbound_limit: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1000,
        server_default="1000",
    )
    monthly_utility_limit: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=300,
        server_default="300",
    )
    monthly_budget_cap_idr: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("150000.00"),
        server_default="150000.00",
    )
    free_service_monthly_allowance: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1000,
        server_default="1000",
    )
    allow_proactive_alerts: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    alert_on_quota_pct: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=80,
        server_default="80",
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )


class WhatsAppReceiptIntake(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Idempotent audit record for receipt images received via official WhatsApp Cloud API."""

    __tablename__ = "whatsapp_receipt_intakes"
    __table_args__ = (
        CheckConstraint(
            "channel_mode IN ('production', 'demo')",
            name="valid_wa_receipt_channel_mode",
        ),
        CheckConstraint(
            "intake_status IN ('received', 'media_failed', 'validation_failed', "
            "'ocr_ready_for_review', 'ocr_failed', 'reply_failed', 'duplicate')",
            name="valid_wa_receipt_intake_status",
        ),
        CheckConstraint(
            "reply_delivery_status IN ('not_sent', 'queued', 'sent', 'delivered', "
            "'read', 'failed', 'simulated')",
            name="valid_wa_receipt_reply_delivery_status",
        ),
        UniqueConstraint("wamid", name="uq_wa_receipt_intakes_wamid"),
        Index("ix_wa_receipt_intakes_store_created", "store_id", "created_at"),
    )

    store_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    user_link_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("whatsapp_user_links.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    ocr_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    wamid: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    sender_phone_e164: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    channel_mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="production",
        server_default="production",
    )
    media_id: Mapped[str | None] = mapped_column(String(160), nullable=True, default=None)
    media_mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True, default=None)
    media_sha256: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    caption: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    intake_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="received",
        server_default="received",
        index=True,
    )
    review_path: Mapped[str | None] = mapped_column(String(255), nullable=True, default=None)
    reply_wamid: Mapped[str | None] = mapped_column(
        String(160), nullable=True, default=None, index=True
    )
    reply_delivery_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_sent",
        server_default="not_sent",
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
