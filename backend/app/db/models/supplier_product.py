"""SupplierProduct association ORM model linking store suppliers to catalog products."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.product import Product
    from app.db.models.supplier import Supplier


class SupplierProduct(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Many-to-many association allowing multiple suppliers per catalog product."""

    __tablename__ = "supplier_products"
    __table_args__ = (
        CheckConstraint(
            "relationship_status IN ('active', 'inactive')",
            name="valid_relationship_status",
        ),
        UniqueConstraint(
            "supplier_id",
            "product_id",
            name="uq_supplier_products_supplier_id_product_id",
        ),
        Index(
            "ix_supplier_products_store_supplier_status",
            "store_id",
            "supplier_id",
            "relationship_status",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    relationship_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="active",
        server_default="active",
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True, default=None)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    supplier: Mapped["Supplier"] = relationship(back_populates="supplier_products")
    product: Mapped["Product"] = relationship()
