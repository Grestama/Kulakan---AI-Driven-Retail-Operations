"""Per-merchant encrypted payment gateway configuration ORM model (BYO-Merchant Midtrans)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class StorePaymentConfig(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Encrypted BYO-Merchant Midtrans configuration per store/merchant and environment slot."""

    __tablename__ = "store_payment_configs"
    __table_args__ = (
        CheckConstraint("provider IN ('midtrans')", name="valid_provider"),
        CheckConstraint("environment IN ('sandbox', 'production')", name="valid_environment"),
        CheckConstraint("credential_version >= 1", name="positive_credential_version"),
        CheckConstraint(
            "qris_expiry_minutes >= 15 AND qris_expiry_minutes <= 1440",
            name="valid_qris_expiry_minutes",
        ),
        CheckConstraint(
            "verification_status IN ('unverified', 'verified', 'invalid')",
            name="valid_verification_status",
        ),
        UniqueConstraint(
            "store_id",
            "provider",
            "environment",
            "credential_version",
            name="uq_store_payment_configs_version",
        ),
        Index(
            "uq_store_payment_configs_active_slot",
            "store_id",
            "provider",
            "environment",
            unique=True,
            postgresql_where=text("is_active_version = true AND revoked_at IS NULL"),
            sqlite_where=text("is_active_version = 1 AND revoked_at IS NULL"),
        ),
        Index(
            "uq_store_payment_configs_one_enabled_env",
            "store_id",
            "provider",
            unique=True,
            postgresql_where=text(
                "is_enabled = true AND is_active_version = true AND revoked_at IS NULL"
            ),
            sqlite_where=text("is_enabled = 1 AND is_active_version = 1 AND revoked_at IS NULL"),
        ),
        Index("ix_store_payment_configs_store_env", "store_id", "environment"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    merchant_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
        default=None,
        index=True,
    )
    provider: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="midtrans",
        server_default="midtrans",
    )
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    credential_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    merchant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    server_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    server_key_masked: Mapped[str] = mapped_column(String(64), nullable=False)
    encryption_key_version: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="v1",
        server_default="v1",
    )
    qris_acquirer: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    qris_expiry_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=15,
        server_default="15",
    )
    is_active_version: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    verification_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unverified",
        server_default="unverified",
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    last_verification_message: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        default=None,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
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
