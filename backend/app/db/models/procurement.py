"""Phase 7 Procurement Intelligence ORM models: shopping lists and price-change alerts."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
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
    from app.db.models.purchase import Purchase, PurchaseItem
    from app.db.models.store import Store
    from app.db.models.supplier import Supplier


class ShoppingList(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Store-scoped procurement planning list (never auto-creates purchases)."""

    __tablename__ = "shopping_lists"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'ready_for_review', 'approved', "
            "'partially_purchased', 'purchased', 'cancelled')",
            name="valid_shopping_list_status",
        ),
        CheckConstraint(
            "total_estimated_cost >= 0",
            name="non_negative_total_estimated_cost",
        ),
        UniqueConstraint("store_id", "list_number", name="uq_shopping_lists_store_list_number"),
        Index("ix_shopping_lists_store_status_created", "store_id", "status", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    list_number: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )
    planned_for_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    total_estimated_cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00",
    )
    linked_purchase_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchases.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    store: Mapped[Store] = relationship()
    linked_purchase: Mapped[Purchase | None] = relationship()
    items: Mapped[list[ShoppingListItem]] = relationship(
        back_populates="shopping_list",
        cascade="all, delete-orphan",
        order_by="ShoppingListItem.line_number.asc()",
    )


class ShoppingListItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Line item inside a procurement ShoppingList."""

    __tablename__ = "shopping_list_items"
    __table_args__ = (
        CheckConstraint("line_number >= 1", name="positive_line_number"),
        CheckConstraint("recommended_quantity >= 0", name="non_negative_recommended_qty"),
        CheckConstraint("planned_quantity > 0", name="positive_planned_qty"),
        CheckConstraint("purchased_quantity >= 0", name="non_negative_purchased_qty"),
        CheckConstraint(
            "estimated_unit_price IS NULL OR estimated_unit_price >= 0",
            name="non_negative_estimated_unit_price",
        ),
        CheckConstraint(
            "estimated_subtotal IS NULL OR estimated_subtotal >= 0",
            name="non_negative_estimated_subtotal",
        ),
        CheckConstraint(
            "status IN ('pending', 'partially_purchased', 'purchased', 'cancelled')",
            name="valid_shopping_list_item_status",
        ),
        UniqueConstraint(
            "shopping_list_id",
            "line_number",
            name="uq_shopping_list_items_list_line",
        ),
        Index("ix_shopping_list_items_list_status", "shopping_list_id", "status"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    shopping_list_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("shopping_lists.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    item_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    preferred_supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    recommended_quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 3),
        nullable=False,
        default=Decimal("0.000"),
        server_default="0.000",
    )
    planned_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    purchased_quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 3),
        nullable=False,
        default=Decimal("0.000"),
        server_default="0.000",
    )
    unit: Mapped[str] = mapped_column(String(50), nullable=False)
    estimated_unit_price: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    estimated_subtotal: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    reason_code: Mapped[str] = mapped_column(
        String(48),
        nullable=False,
        default="manual",
        server_default="manual",
    )
    reason_detail: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
    )
    linked_purchase_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchases.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    linked_purchase_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_items.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    shopping_list: Mapped[ShoppingList] = relationship(back_populates="items")
    product: Mapped[Product | None] = relationship()
    preferred_supplier: Mapped[Supplier | None] = relationship()
    linked_purchase: Mapped[Purchase | None] = relationship()
    linked_purchase_item: Mapped[PurchaseItem | None] = relationship()


class PriceChangeAlert(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Deduplicated comparable unit-price alert generated from confirmed purchase history."""

    __tablename__ = "price_change_alerts"
    __table_args__ = (
        CheckConstraint(
            "comparison_scope IN ('same_supplier', 'cross_supplier')",
            name="valid_comparison_scope",
        ),
        CheckConstraint(
            "direction IN ('increase', 'decrease')",
            name="valid_price_direction",
        ),
        CheckConstraint(
            "severity IN ('info', 'warning', 'high')",
            name="valid_alert_severity",
        ),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'dismissed')",
            name="valid_alert_status",
        ),
        UniqueConstraint("store_id", "dedup_key", name="uq_price_change_alerts_store_dedup"),
        Index("ix_price_change_alerts_store_status", "store_id", "status", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    comparison_scope: Mapped[str] = mapped_column(String(24), nullable=False)
    baseline_purchase_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    latest_purchase_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    normalized_unit: Mapped[str] = mapped_column(String(50), nullable=False)
    previous_unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    current_unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    price_delta: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    change_percentage: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="info",
        server_default="info",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="open",
        server_default="open",
        index=True,
    )
    dedup_key: Mapped[str] = mapped_column(String(160), nullable=False)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    product: Mapped[Product] = relationship()
    supplier: Mapped[Supplier | None] = relationship()
    baseline_purchase_item: Mapped[PurchaseItem] = relationship(
        foreign_keys=[baseline_purchase_item_id]
    )
    latest_purchase_item: Mapped[PurchaseItem] = relationship(
        foreign_keys=[latest_purchase_item_id]
    )
