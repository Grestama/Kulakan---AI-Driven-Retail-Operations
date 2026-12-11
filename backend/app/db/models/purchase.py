"""Phase 3 Purchase & PurchaseItem ORM models linking OCR, suppliers & inventory batches."""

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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.inventory_batch import InventoryBatch
    from app.db.models.ocr_document import OCRDocument, OCRExtractionLineItem
    from app.db.models.product import Product
    from app.db.models.supplier import Supplier


class Purchase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Store-scoped purchase header linking receipt capture, OCR review, supplier & stock."""

    __tablename__ = "purchases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'awaiting_review', 'confirmed', 'cancelled')",
            name="valid_purchase_status",
        ),
        CheckConstraint(
            "source_type IN ('ocr_receipt', 'manual')",
            name="valid_purchase_source_type",
        ),
        CheckConstraint(
            "inventory_posting_status IN "
            "('not_posted', 'partially_posted', 'posted_to_inventory', 'cancelled')",
            name="valid_inventory_posting_status",
        ),
        CheckConstraint(
            "discount_amount IS NULL OR discount_amount >= 0",
            name="non_negative_discount_amount",
        ),
        CheckConstraint(
            "tax_amount IS NULL OR tax_amount >= 0",
            name="non_negative_tax_amount",
        ),
        CheckConstraint(
            "additional_fee_amount IS NULL OR additional_fee_amount >= 0",
            name="non_negative_additional_fee_amount",
        ),
        CheckConstraint(
            "total_amount IS NULL OR total_amount >= 0",
            name="non_negative_total_amount",
        ),
        UniqueConstraint("store_id", "purchase_number", name="uq_purchases_store_purchase_number"),
        Index(
            "uq_purchases_store_idempotency_key",
            "store_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "uq_purchases_store_active_ocr_doc",
            "store_id",
            "ocr_document_id",
            unique=True,
            postgresql_where=text("ocr_document_id IS NOT NULL AND status != 'cancelled'"),
            sqlite_where=text("ocr_document_id IS NOT NULL AND status != 'cancelled'"),
        ),
        Index("ix_purchases_store_status_created", "store_id", "status", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    ocr_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    ocr_extraction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_extractions.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    purchase_number: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_name_snapshot: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        default=None,
    )
    invoice_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        default=None,
    )
    transaction_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    subtotal_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    discount_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=Decimal("0.00"),
        server_default="0.00",
    )
    tax_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=Decimal("0.00"),
        server_default="0.00",
    )
    additional_fee_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=Decimal("0.00"),
        server_default="0.00",
    )
    total_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="IDR",
        server_default="IDR",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="confirmed",
        server_default="confirmed",
        index=True,
    )
    source_type: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="ocr_receipt",
        server_default="ocr_receipt",
    )
    inventory_posting_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="not_posted",
        server_default="not_posted",
        index=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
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
    cancel_reason: Mapped[str | None] = mapped_column(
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

    items: Mapped[list["PurchaseItem"]] = relationship(
        back_populates="purchase",
        cascade="all, delete-orphan",
        order_by="PurchaseItem.line_number.asc()",
    )
    supplier: Mapped["Supplier | None"] = relationship()
    ocr_document: Mapped["OCRDocument | None"] = relationship()


class PurchaseItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single confirmed or draft purchase line separating raw OCR text, unit & expiry source."""

    __tablename__ = "purchase_items"
    __table_args__ = (
        CheckConstraint("line_number >= 1", name="positive_purchase_line_number"),
        CheckConstraint("quantity > 0", name="positive_purchase_item_quantity"),
        CheckConstraint("pack_size IS NULL OR pack_size > 0", name="positive_purchase_pack_size"),
        CheckConstraint(
            "unit_price IS NULL OR unit_price >= 0",
            name="non_negative_purchase_unit_price",
        ),
        CheckConstraint(
            "subtotal IS NULL OR subtotal >= 0",
            name="non_negative_purchase_subtotal",
        ),
        CheckConstraint(
            "expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')",
            name="valid_purchase_expiration_status",
        ),
        CheckConstraint(
            "(expiration_status = 'known' AND expiration_date IS NOT NULL) "
            "OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') "
            "AND expiration_date IS NULL)",
            name="purchase_expiry_date_matches_status",
        ),
        CheckConstraint(
            "expiry_source IN ('none', 'ocr_explicit', 'manual', 'default_shelf_life_estimated')",
            name="valid_purchase_expiry_source",
        ),
        CheckConstraint(
            "entry_source IN ('ocr', 'ocr_corrected', 'manual')",
            name="valid_purchase_entry_source",
        ),
        CheckConstraint(
            "mapping_status IN ('mapped', 'unmapped')",
            name="valid_purchase_mapping_status",
        ),
        UniqueConstraint("purchase_id", "line_number", name="uq_purchase_items_purchase_line"),
        Index(
            "ix_purchase_items_store_product_mapping",
            "store_id",
            "product_id",
            "mapping_status",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    purchase_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ocr_line_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_extraction_line_items.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    inventory_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("inventory_batches.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_item_name: Mapped[str | None] = mapped_column(String(255), nullable=True, default=None)
    normalized_item_name: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="pcs",
        server_default="pcs",
    )
    pack_size: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 3),
        nullable=True,
        default=None,
    )
    unit_price: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    subtotal: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    expiration_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unknown_needs_inspection",
        server_default="unknown_needs_inspection",
    )
    expiration_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    expiry_source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="none",
        server_default="none",
    )
    entry_source: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="ocr",
        server_default="ocr",
    )
    mapping_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unmapped",
        server_default="unmapped",
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    purchase: Mapped["Purchase"] = relationship(back_populates="items")
    product: Mapped["Product | None"] = relationship()
    inventory_batch: Mapped["InventoryBatch | None"] = relationship(
        foreign_keys=[inventory_batch_id]
    )
    batches: Mapped[list["InventoryBatch"]] = relationship(
        foreign_keys="InventoryBatch.purchase_item_id",
        viewonly=True,
        order_by="InventoryBatch.lot_sequence.asc(), InventoryBatch.created_at.asc()",
    )
    ocr_line_item: Mapped["OCRExtractionLineItem | None"] = relationship()
