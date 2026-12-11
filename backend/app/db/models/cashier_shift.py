"""CashierShift ORM model tracking cashier shift lifecycles and physical cash counts."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.store import Store
    from app.db.models.user import User


class CashierShift(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Store-scoped cashier shift session for cash drawer reconciliation and POS tracking."""

    __tablename__ = "cashier_shifts"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed')", name="valid_status"),
        CheckConstraint("opening_cash >= 0", name="non_negative_opening_cash"),
        CheckConstraint(
            "actual_cash IS NULL OR actual_cash >= 0",
            name="non_negative_actual_cash",
        ),
        Index(
            "uq_cashier_shifts_one_open_per_cashier",
            "store_id",
            "cashier_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
            sqlite_where=text("status = 'open'"),
        ),
        Index("ix_cashier_shifts_store_status", "store_id", "status", "opened_at"),
        Index("ix_cashier_shifts_store_cashier", "store_id", "cashier_id", "opened_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    cashier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    shift_number: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="open",
        server_default="open",
        index=True,
    )
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    opening_cash: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    expected_cash: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        nullable=True,
        default=None,
    )
    actual_cash: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        nullable=True,
        default=None,
    )
    cash_variance: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        nullable=True,
        default=None,
    )
    cash_sales_total: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    qris_sales_total: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    total_transactions_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    opening_notes: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )
    closing_notes: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )

    store: Mapped["Store"] = relationship()
    cashier: Mapped["User"] = relationship()
