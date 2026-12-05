"""Minimal Store ORM model required for multi-tenant user and session scoping."""

from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, CheckConstraint, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.inventory_batch import InventoryBatch
    from app.db.models.product import Product
    from app.db.models.sale import Sale
    from app.db.models.supplier import Supplier
    from app.db.models.user import User


class Store(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Minimal store tenant entity aligned with Kulakan PRD."""

    __tablename__ = "stores"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive')", name="valid_status"),
        CheckConstraint(
            "expiry_warning_days >= 1 AND expiry_warning_days <= 365",
            name="valid_expiry_warning_days",
        ),
        CheckConstraint(
            "default_min_stock_threshold IS NULL OR default_min_stock_threshold >= 0",
            name="non_negative_default_min_stock_threshold",
        ),
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="active",
        server_default="active",
        index=True,
    )
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Jakarta",
        server_default="Asia/Jakarta",
    )
    expiry_warning_days: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        server_default="3",
    )
    default_min_stock_threshold: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    notification_preferences_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
        default=None,
    )

    users: Mapped[list["User"]] = relationship(back_populates="store")
    products: Mapped[list["Product"]] = relationship(back_populates="store")
    suppliers: Mapped[list["Supplier"]] = relationship(back_populates="store")
    inventory_batches: Mapped[list["InventoryBatch"]] = relationship(back_populates="store")
    sales: Mapped[list["Sale"]] = relationship(back_populates="store")
