"""SaleItem ORM model storing immutable catalog price and product snapshots per line."""

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.product import Product
    from app.db.models.sale import Sale


class SaleItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single product line inside a POS cart or confirmed Sale with catalog price snapshot."""

    __tablename__ = "sale_items"
    __table_args__ = (
        CheckConstraint("line_number >= 1", name="positive_line_number"),
        CheckConstraint("quantity > 0", name="positive_quantity"),
        CheckConstraint("unit_price_snapshot >= 0", name="non_negative_unit_price"),
        CheckConstraint("subtotal >= 0", name="non_negative_subtotal"),
        CheckConstraint("item_source IN ('manual', 'voice')", name="valid_item_source"),
        UniqueConstraint("sale_id", "product_id", name="uq_sale_items_sale_id_product_id"),
        UniqueConstraint("sale_id", "line_number", name="uq_sale_items_sale_id_line_number"),
        Index("ix_sale_items_sale_id_line_number", "sale_id", "line_number"),
    )

    sale_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    product_category_snapshot: Mapped[str] = mapped_column(String(100), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    item_source: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="manual",
        server_default="manual",
    )

    sale: Mapped["Sale"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship()
