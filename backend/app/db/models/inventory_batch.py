"""InventoryBatch ORM model tracking batch-level stock, ownership, and expiry."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.consignment_receipt import ConsignmentReceipt
    from app.db.models.consignment_receipt_item import ConsignmentReceiptItem
    from app.db.models.product import Product
    from app.db.models.purchase import Purchase, PurchaseItem
    from app.db.models.stock_movement import StockMovement
    from app.db.models.store import Store
    from app.db.models.supplier import Supplier


class InventoryBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single source of truth for batch-level stock quantities, source, and expiry."""

    __tablename__ = "inventory_batches"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('consignment', 'store_owned')",
            name="valid_source_type",
        ),
        CheckConstraint(
            "source_type != 'consignment' OR supplier_id IS NOT NULL",
            name="consignment_requires_supplier",
        ),
        CheckConstraint("initial_quantity > 0", name="positive_initial_quantity"),
        CheckConstraint("remaining_quantity >= 0", name="non_negative_remaining_quantity"),
        CheckConstraint(
            "unit_cost IS NULL OR unit_cost >= 0",
            name="non_negative_unit_cost",
        ),
        CheckConstraint(
            "expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')",
            name="valid_expiration_status",
        ),
        CheckConstraint(
            "expiry_source IN ('none', 'ocr_explicit', 'manual', 'default_shelf_life_estimated')",
            name="valid_batch_expiry_source",
        ),
        CheckConstraint(
            "(expiration_status = 'known' AND expiry_date IS NOT NULL) "
            "OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') "
            "AND expiry_date IS NULL)",
            name="expiry_date_matches_status",
        ),
        CheckConstraint(
            "status IN ('active', 'depleted', 'expired', 'quarantined', 'pending_inspection')",
            name="valid_batch_status",
        ),
        CheckConstraint(
            (
                "origin_classification IN "
                "('verified_purchase', 'verified_consignment', "
                "'manual_intake', 'legacy_unclassified')"
            ),
            name="valid_origin_classification",
        ),
        CheckConstraint(
            "lot_sequence IS NULL OR lot_sequence >= 1",
            name="positive_lot_sequence",
        ),
        CheckConstraint(
            "transaction_quantity IS NULL OR transaction_quantity > 0",
            name="positive_transaction_quantity",
        ),
        CheckConstraint(
            "unit_conversion_factor IS NULL OR unit_conversion_factor > 0",
            name="positive_unit_conversion_factor",
        ),
        UniqueConstraint(
            "store_id",
            "batch_code",
            name="uq_inventory_batches_store_id_batch_code",
        ),
        Index(
            "ix_inventory_batches_store_product_fefo",
            "store_id",
            "product_id",
            "status",
            "expiry_date",
            "received_at",
        ),
        Index(
            "ix_inventory_batches_store_supplier_status",
            "store_id",
            "supplier_id",
            "status",
        ),
        Index(
            "ix_inventory_batches_store_expiry_status",
            "store_id",
            "expiry_date",
            "status",
        ),
        Index(
            "ix_inventory_batches_store_product_remaining",
            "store_id",
            "product_id",
            "remaining_quantity",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    consignment_receipt_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_receipts.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    consignment_receipt_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_receipt_items.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        unique=True,
        index=True,
    )
    purchase_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchases.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    purchase_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_items.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    lot_sequence: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    origin_classification: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="manual_intake",
        server_default="manual_intake",
        index=True,
    )
    transaction_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 3),
        nullable=True,
        default=None,
    )
    transaction_unit: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        default=None,
    )
    unit_conversion_factor: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 6),
        nullable=True,
        default=None,
    )
    batch_code: Mapped[str] = mapped_column(String(64), nullable=False)
    source_batch_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
        unique=True,
        index=True,
    )
    source_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="consignment",
        server_default="consignment",
        index=True,
    )
    batch_reference: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        default=None,
        index=True,
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    initial_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    remaining_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        nullable=True,
        default=None,
    )
    expiry_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        default=None,
        index=True,
    )
    expiration_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        index=True,
    )
    expiry_source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="none",
        server_default="none",
    )
    expiry_confirmed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    requires_expiry_inspection: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="active",
        server_default="active",
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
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

    store: Mapped["Store"] = relationship(back_populates="inventory_batches")
    product: Mapped["Product"] = relationship()
    supplier: Mapped["Supplier | None"] = relationship()
    consignment_receipt: Mapped["ConsignmentReceipt | None"] = relationship()
    consignment_receipt_item: Mapped["ConsignmentReceiptItem | None"] = relationship()
    purchase: Mapped["Purchase | None"] = relationship(foreign_keys=[purchase_id])
    purchase_item: Mapped["PurchaseItem | None"] = relationship(foreign_keys=[purchase_item_id])
    movements: Mapped[list["StockMovement"]] = relationship(
        back_populates="batch",
        order_by="StockMovement.created_at.asc()",
    )
