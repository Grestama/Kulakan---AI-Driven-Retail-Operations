"""Sale ORM model representing both editable POS draft carts and confirmed sales orders."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.sale_item import SaleItem
    from app.db.models.store import Store
    from app.db.models.user import User


class Sale(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """POS transaction header unifying draft cart lifecycle and confirmed order records.

    Draft/Awaiting-Confirmation rows hold ``transaction_number = NULL`` so carts are strictly
    separated from confirmed orders (which receive a globally unique transaction number upon
    explicit cashier confirmation). Stock deduction and payment verification remain strictly
    gated for Phase 9 integration.
    """

    __tablename__ = "sales"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'awaiting_confirmation', 'awaiting_payment', "
            "'paid', 'failed', 'expired', 'cancelled')",
            name="valid_status",
        ),
        CheckConstraint(
            "input_source IN ('manual', 'voice', 'mixed')",
            name="valid_input_source",
        ),
        CheckConstraint(
            "stock_deduction_status IN ('not_deducted', 'deducted')",
            name="valid_stock_deduction_status",
        ),
        CheckConstraint(
            "ingredient_deduction_status IN ('not_applicable', 'pending', 'completed', "
            "'requires_review', 'partially_reversed', 'reversed')",
            name="valid_ingredient_deduction_status",
        ),
        CheckConstraint(
            "refund_status IN ('none', 'partially_refunded', 'refunded', 'cancelled_post_sale')",
            name="valid_refund_status",
        ),
        CheckConstraint("subtotal >= 0", name="non_negative_subtotal"),
        CheckConstraint("grand_total >= 0", name="non_negative_grand_total"),
        CheckConstraint(
            "(status IN ('draft', 'awaiting_confirmation') AND transaction_number IS NULL) "
            "OR (status IN ('awaiting_payment', 'paid', 'failed', 'expired') "
            "AND transaction_number IS NOT NULL) "
            "OR (status = 'cancelled')",
            name="transaction_number_matches_lifecycle",
        ),
        CheckConstraint(
            "status != 'paid' OR paid_at IS NOT NULL",
            name="paid_requires_paid_at",
        ),
        CheckConstraint(
            "stock_deduction_status != 'deducted' OR status = 'paid'",
            name="stock_deduction_requires_paid",
        ),
        Index(
            "uq_sales_transaction_number",
            "transaction_number",
            unique=True,
            postgresql_where=text("transaction_number IS NOT NULL"),
            sqlite_where=text("transaction_number IS NOT NULL"),
        ),
        Index(
            "uq_sales_store_cart_idempotency_key",
            "store_id",
            "cart_idempotency_key",
            unique=True,
            postgresql_where=text("cart_idempotency_key IS NOT NULL"),
            sqlite_where=text("cart_idempotency_key IS NOT NULL"),
        ),
        Index(
            "uq_sales_store_checkout_idempotency_key",
            "store_id",
            "checkout_idempotency_key",
            unique=True,
            postgresql_where=text("checkout_idempotency_key IS NOT NULL"),
            sqlite_where=text("checkout_idempotency_key IS NOT NULL"),
        ),
        Index("ix_sales_store_status_created", "store_id", "status", "created_at"),
        Index("ix_sales_store_cashier_status", "store_id", "cashier_id", "status"),
        Index("ix_sales_store_transaction_date", "store_id", "transaction_date"),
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
    shift_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cashier_shifts.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    transaction_number: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )
    input_source: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="manual",
        server_default="manual",
    )
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    grand_total: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="IDR",
        server_default="IDR",
    )
    pricing_snapshot_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    cancellation_reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )
    cart_idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    checkout_idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    stock_deduction_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_deducted",
        server_default="not_deducted",
    )
    ingredient_deduction_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_applicable",
        server_default="not_applicable",
        index=True,
    )
    refund_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="none",
        server_default="none",
        index=True,
    )
    stock_deducted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    payment_reference: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    payment_method: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        default=None,
    )
    notes: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )

    store: Mapped["Store"] = relationship(back_populates="sales")
    cashier: Mapped["User"] = relationship(foreign_keys=[cashier_id])
    items: Mapped[list["SaleItem"]] = relationship(
        back_populates="sale",
        cascade="all, delete-orphan",
        order_by="SaleItem.line_number.asc()",
    )
