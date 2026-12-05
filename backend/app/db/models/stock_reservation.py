"""StockReservation ORM model holding temporary FEFO batch locks for pending QRIS payments."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.inventory_batch import InventoryBatch
    from app.db.models.payment import PaymentAttempt
    from app.db.models.product import Product
    from app.db.models.sale import Sale
    from app.db.models.sale_item import SaleItem


class StockReservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Temporary FEFO reservation linking a pending PaymentAttempt to specific InventoryBatches.

    Never decrements ``InventoryBatch.remaining_quantity`` permanently; instead, active
    reservations reduce allocatable stock for concurrent orders until committed into final
    ``StockMovement(sale_deduction)`` upon verified payment or released on expiry/failure.
    """

    __tablename__ = "stock_reservations"
    __table_args__ = (
        CheckConstraint("reserved_quantity > 0", name="positive_reserved_quantity"),
        CheckConstraint(
            "status IN ('active', 'consumed', 'released')",
            name="valid_status",
        ),
        UniqueConstraint(
            "payment_attempt_id",
            "sale_item_id",
            "batch_id",
            name="uq_stock_reservations_attempt_item_batch",
        ),
        Index(
            "ix_stock_reservations_store_product_status",
            "store_id",
            "product_id",
            "status",
        ),
        Index(
            "ix_stock_reservations_batch_status",
            "batch_id",
            "status",
        ),
        Index(
            "ix_stock_reservations_attempt_status",
            "payment_attempt_id",
            "status",
        ),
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
        index=True,
    )
    sale_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_items.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_attempt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_attempts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reserved_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="active",
        server_default="active",
        index=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    release_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        default=None,
    )

    sale: Mapped["Sale"] = relationship()
    sale_item: Mapped["SaleItem"] = relationship()
    payment_attempt: Mapped["PaymentAttempt"] = relationship(back_populates="reservations")
    batch: Mapped["InventoryBatch"] = relationship()
    product: Mapped["Product"] = relationship()
