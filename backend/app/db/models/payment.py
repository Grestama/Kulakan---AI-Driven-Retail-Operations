"""Payment, PaymentAttempt, PaymentNotificationEvent & PaymentStatusHistory ORM models."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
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
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.sale import Sale
    from app.db.models.stock_reservation import StockReservation


class Payment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Primary payment record 1-to-1 with a confirmed Sale order."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'reconciliation_required', 'paid', "
            "'failed', 'expired', 'cancelled')",
            name="valid_status",
        ),
        CheckConstraint(
            "reconciliation_status IN ('none', 'reconciliation_required', "
            "'reconciled', 'manual_stock_reconciliation_required')",
            name="valid_reconciliation_status",
        ),
        CheckConstraint("amount > 0", name="positive_amount"),
        CheckConstraint("status != 'paid' OR paid_at IS NOT NULL", name="paid_requires_paid_at"),
        Index("ix_payments_store_status_created", "store_id", "status", "created_at"),
        Index("ix_payments_store_reconciliation", "store_id", "reconciliation_status"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sale_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="midtrans")
    payment_method: Mapped[str] = mapped_column(String(32), nullable=False, default="qris")
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="IDR",
        server_default="IDR",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
    )
    reconciliation_status: Mapped[str] = mapped_column(
        String(48),
        nullable=False,
        default="none",
        server_default="none",
        index=True,
    )
    active_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
        default=None,
        index=True,
    )
    gateway_order_id: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
        index=True,
    )
    gateway_transaction_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
        index=True,
    )
    paid_at: Mapped[datetime | None] = mapped_column(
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

    sale: Mapped["Sale"] = relationship()
    attempts: Mapped[list["PaymentAttempt"]] = relationship(
        back_populates="payment",
        order_by="PaymentAttempt.attempt_number.asc()",
    )
    status_histories: Mapped[list["PaymentStatusHistory"]] = relationship(
        back_populates="payment",
        order_by="PaymentStatusHistory.created_at.asc()",
    )


class PaymentAttempt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable-history payment attempt supporting safe QRIS retries and gateway tracking."""

    __tablename__ = "payment_attempts"
    __table_args__ = (
        CheckConstraint("attempt_number >= 1", name="positive_attempt_number"),
        CheckConstraint("amount > 0", name="positive_amount"),
        CheckConstraint(
            "status IN ('initiating', 'pending', 'reconciliation_required', "
            "'paid', 'failed', 'expired', 'cancelled')",
            name="valid_status",
        ),
        UniqueConstraint(
            "payment_id",
            "attempt_number",
            name="uq_payment_attempts_payment_id_attempt_number",
        ),
        UniqueConstraint(
            "store_id",
            "idempotency_key",
            name="uq_payment_attempts_store_id_idempotency_key",
        ),
        Index(
            "uq_payment_attempts_gateway_transaction_id",
            "gateway_transaction_id",
            unique=True,
            postgresql_where=text("gateway_transaction_id IS NOT NULL"),
            sqlite_where=text("gateway_transaction_id IS NOT NULL"),
        ),
        Index(
            "uq_payment_attempts_one_active_per_payment",
            "payment_id",
            unique=True,
            postgresql_where=text("status IN ('initiating', 'pending', 'reconciliation_required')"),
            sqlite_where=text("status IN ('initiating', 'pending', 'reconciliation_required')"),
        ),
        Index("ix_payment_attempts_store_status", "store_id", "status", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sale_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="midtrans")
    payment_method: Mapped[str] = mapped_column(String(32), nullable=False, default="qris")
    acquirer: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="IDR",
        server_default="IDR",
    )
    gateway_order_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )
    gateway_transaction_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="initiating",
        server_default="initiating",
        index=True,
    )
    gateway_transaction_status: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        default=None,
    )
    fraud_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    qr_string: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    qr_code_url: Mapped[str | None] = mapped_column(String(1000), nullable=True, default=None)
    qris_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    gateway_status_code: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
        default=None,
    )
    gateway_status_message: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    paid_at: Mapped[datetime | None] = mapped_column(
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
    payment_config_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("store_payment_configs.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    gateway_environment: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
        default=None,
    )

    payment: Mapped["Payment"] = relationship(back_populates="attempts")
    sale: Mapped["Sale"] = relationship()
    reservations: Mapped[list["StockReservation"]] = relationship(
        back_populates="payment_attempt",
        order_by="StockReservation.created_at.asc()",
    )


class PaymentNotificationEvent(UUIDPrimaryKeyMixin, Base):
    """Durable webhook inbox persisting sanitized Midtrans events with deduplication key."""

    __tablename__ = "payment_notification_events"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('verified', 'rejected_invalid_signature', "
            "'rejected_mismatch')",
            name="valid_verification_status",
        ),
        CheckConstraint(
            "processing_status IN ('received', 'processed', 'ignored_duplicate', "
            "'ignored_out_of_order', 'failed')",
            name="valid_processing_status",
        ),
        Index(
            "ix_payment_notifications_order_received",
            "gateway_order_id",
            "received_at",
        ),
    )

    store_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    payment_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_attempts.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="midtrans")
    event_dedup_key: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
        index=True,
    )
    gateway_order_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    gateway_transaction_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
        index=True,
    )
    notification_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="transaction_status_update",
    )
    gateway_transaction_status: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        default=None,
    )
    gateway_status_code: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
        default=None,
    )
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    processing_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="received",
        server_default="received",
        index=True,
    )
    processing_note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    minimal_payload_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )


class PaymentStatusHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only transition audit trail for Payment & PaymentAttempt lifecycle changes."""

    __tablename__ = "payment_status_histories"
    __table_args__ = (
        Index(
            "ix_payment_status_histories_payment_created",
            "payment_id",
            "created_at",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_attempt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_attempts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    gateway_transaction_status: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        default=None,
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    payment: Mapped["Payment"] = relationship(back_populates="status_histories")
