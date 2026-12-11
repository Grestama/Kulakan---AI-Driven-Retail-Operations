"""Product ORM model representing store-owned catalog items."""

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
    from app.db.models.product_alias import ProductAlias
    from app.db.models.store import Store


class Product(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Store-owned product catalog record (source of truth for names, units, prices)."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive')", name="valid_status"),
        CheckConstraint(
            "catalog_type IN ('standard', 'menu', 'ingredient')",
            name="valid_catalog_type",
        ),
        CheckConstraint("sale_price >= 0", name="non_negative_sale_price"),
        CheckConstraint(
            "shelf_life_days IS NULL OR shelf_life_days > 0",
            name="positive_shelf_life_days",
        ),
        CheckConstraint(
            "min_stock_threshold IS NULL OR min_stock_threshold >= 0",
            name="non_negative_min_stock_threshold",
        ),
        CheckConstraint(
            "target_stock_level IS NULL OR target_stock_level >= 0",
            name="non_negative_target_stock_level",
        ),
        CheckConstraint(
            "target_stock_level IS NULL OR min_stock_threshold IS NULL "
            "OR target_stock_level >= min_stock_threshold",
            name="valid_target_vs_min_stock",
        ),
        CheckConstraint(
            "reorder_lead_time_days IS NULL OR reorder_lead_time_days >= 0",
            name="non_negative_lead_time",
        ),
        CheckConstraint(
            "default_purchase_pack_size IS NULL OR default_purchase_pack_size > 0",
            name="positive_default_purchase_pack_size",
        ),
        UniqueConstraint(
            "store_id",
            "normalized_name",
            name="uq_products_store_id_normalized_name",
        ),
        Index("ix_products_store_id_status", "store_id", "status"),
        Index("ix_products_store_id_category", "store_id", "category"),
        Index("ix_products_store_id_normalized_name", "store_id", "normalized_name"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    unit: Mapped[str] = mapped_column(String(50), nullable=False)
    sale_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
        server_default="active",
        index=True,
    )
    catalog_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="standard",
        server_default="standard",
        index=True,
    )
    shelf_life_days: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    min_stock_threshold: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    target_stock_level: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    preferred_supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    reorder_lead_time_days: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    default_purchase_unit: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        default=None,
    )
    default_purchase_pack_size: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 3),
        nullable=True,
        default=None,
    )
    reorder_notes: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    store: Mapped["Store"] = relationship(back_populates="products")
    aliases: Mapped[list["ProductAlias"]] = relationship(
        back_populates="product",
        order_by="ProductAlias.created_at.asc()",
    )
