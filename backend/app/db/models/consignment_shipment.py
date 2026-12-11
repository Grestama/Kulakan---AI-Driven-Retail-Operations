"""Consignment Shipment, Line Item, and Audit Revision ORM models (Phase 15)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.supplier import Supplier


def _json_variant() -> JSON:
    return JSON().with_variant(JSONB(astext_type=Text()), "postgresql")


class ConsignmentShipment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Supplier-declared batch shipment awaiting physical UMKM acceptance."""

    __tablename__ = "consignment_shipments"
    __table_args__ = (
        CheckConstraint(
            "source_channel IN ('whatsapp', 'whatsapp_demo', 'manual')",
            name="valid_shipment_source_channel",
        ),
        CheckConstraint(
            "status IN ('draft', 'awaiting_receipt', 'received_full', "
            "'received_partial', 'pending_inspection', 'rejected', 'cancelled')",
            name="valid_shipment_status",
        ),
        CheckConstraint(
            "NOT (is_demo AND received_receipt_id IS NOT NULL)",
            name="demo_shipment_never_posts_real_receipt",
        ),
        Index("ix_consignment_shipments_store_status", "store_id", "status"),
        Index("ix_consignment_shipments_supplier_status", "supplier_id", "status"),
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
    agreement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_agreements.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    shipment_number: Mapped[str] = mapped_column(
        String(48),
        nullable=False,
        unique=True,
        index=True,
    )
    batch_qr_code: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        unique=True,
        index=True,
    )
    source_channel: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="whatsapp",
        server_default="whatsapp",
    )
    is_demo: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="awaiting_receipt",
        server_default="awaiting_receipt",
        index=True,
    )
    whatsapp_sender_e164: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        default=None,
    )
    raw_message_text: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    confirmation_message_text: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    confirmed_by_supplier_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    received_receipt_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_receipts.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    accepted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    rejected_reason: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    demo_inventory_preview_json: Mapped[dict[str, Any] | None] = mapped_column(
        _json_variant(),
        nullable=True,
        default=None,
    )

    supplier: Mapped[Supplier] = relationship()
    items: Mapped[list[ConsignmentShipmentItem]] = relationship(
        back_populates="shipment",
        cascade="all, delete-orphan",
        order_by="ConsignmentShipmentItem.line_number.asc()",
    )
    revisions: Mapped[list[ConsignmentShipmentRevision]] = relationship(
        back_populates="shipment",
        cascade="all, delete-orphan",
        order_by="ConsignmentShipmentRevision.created_at.asc()",
    )


class ConsignmentShipmentItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Line item inside a batch shipment tracking declared vs physically accepted qty."""

    __tablename__ = "consignment_shipment_items"
    __table_args__ = (
        CheckConstraint("declared_quantity > 0", name="shipment_item_declared_qty_positive"),
        CheckConstraint("accepted_quantity >= 0", name="shipment_item_accepted_qty_nonneg"),
        CheckConstraint("damaged_quantity >= 0", name="shipment_item_damaged_qty_nonneg"),
        CheckConstraint("rejected_quantity >= 0", name="shipment_item_rejected_qty_nonneg"),
        CheckConstraint(
            "expiration_status IN ('known', 'unknown_needs_inspection', 'no_expiry')",
            name="valid_shipment_item_expiration_status",
        ),
        CheckConstraint(
            "inspection_status IN ('pending', 'accepted', 'partial', "
            "'substituted', 'rejected', 'pending_inspection')",
            name="valid_shipment_item_inspection_status",
        ),
        UniqueConstraint(
            "shipment_id",
            "line_number",
            name="uq_consignment_shipment_items_line",
        ),
    )

    shipment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_shipments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    declared_product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    declared_product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    declared_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    declared_unit: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="pcs",
        server_default="pcs",
    )
    received_product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    received_product_name_snapshot: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        default=None,
    )
    accepted_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    damaged_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    rejected_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    expiration_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    expiration_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unknown_needs_inspection",
        server_default="unknown_needs_inspection",
    )
    inspection_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    consignment_receipt_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_receipt_items.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    shipment: Mapped[ConsignmentShipment] = relationship(back_populates="items")


class ConsignmentShipmentRevision(UUIDPrimaryKeyMixin, Base):
    """Immutable audit revision entry for shipment confirmation, mismatch, and intake."""

    __tablename__ = "consignment_shipment_revisions"
    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('supplier_whatsapp', 'supplier_portal', 'umkm_user', 'system')",
            name="valid_shipment_revision_actor_type",
        ),
        Index("ix_shipment_revisions_shipment_created", "shipment_id", "created_at"),
    )

    shipment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_shipments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    actor_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="umkm_user",
        server_default="umkm_user",
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changes_json: Mapped[dict[str, Any]] = mapped_column(
        _json_variant(),
        nullable=False,
        default=dict,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    shipment: Mapped[ConsignmentShipment] = relationship(back_populates="revisions")
