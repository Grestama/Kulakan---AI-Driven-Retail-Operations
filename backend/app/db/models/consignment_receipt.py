"""ConsignmentReceipt ORM model representing digital consignment receiving notes."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.consignment_agreement import ConsignmentAgreement
    from app.db.models.consignment_receipt_item import ConsignmentReceiptItem
    from app.db.models.supplier import Supplier


class ConsignmentReceipt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Digital consignment receipt recording supplier goods intake and confirmation."""

    __tablename__ = "consignment_receipts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'confirmed', 'cancelled')",
            name="valid_receipt_status",
        ),
        CheckConstraint(
            "inventory_posting_status IN ('not_applicable', 'pending_inventory', 'posted')",
            name="valid_inventory_posting_status",
        ),
        UniqueConstraint(
            "store_id",
            "receipt_number",
            name="uq_consignment_receipts_store_id_receipt_number",
        ),
        Index(
            "ix_consignment_receipts_store_supplier_status",
            "store_id",
            "supplier_id",
            "status",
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
    agreement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_agreements.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    receipt_number: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )
    inventory_posting_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="not_applicable",
        server_default="not_applicable",
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True, default=None)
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

    supplier: Mapped["Supplier"] = relationship(back_populates="receipts")
    agreement: Mapped["ConsignmentAgreement"] = relationship(back_populates="receipts")
    items: Mapped[list["ConsignmentReceiptItem"]] = relationship(
        back_populates="receipt",
        cascade="all, delete-orphan",
        order_by="ConsignmentReceiptItem.line_number.asc()",
    )
