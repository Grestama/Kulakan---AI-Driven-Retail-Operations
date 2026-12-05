"""ConsignmentReceiptItem ORM model capturing consigned lots, batch codes, and expiry state."""

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.consignment_receipt import ConsignmentReceipt
    from app.db.models.product import Product


class ConsignmentReceiptItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Line item on a ConsignmentReceipt ready for Phase 6 InventoryBatch posting."""

    __tablename__ = "consignment_receipt_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="positive_quantity"),
        CheckConstraint(
            "expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')",
            name="valid_expiration_status",
        ),
        CheckConstraint(
            "(expiration_status = 'known' AND expiration_date IS NOT NULL) "
            "OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') "
            "AND expiration_date IS NULL)",
            name="expiration_date_matches_status",
        ),
        UniqueConstraint(
            "receipt_id",
            "line_number",
            name="uq_receipt_items_receipt_id_line_number",
        ),
    )

    receipt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_receipts.id", ondelete="CASCADE"),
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
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    batch_reference: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        default=None,
        index=True,
    )
    expiration_date: Mapped[date | None] = mapped_column(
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
    requires_expiry_inspection: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    inventory_batch_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
        unique=True,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    receipt: Mapped["ConsignmentReceipt"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship()
