"""Phase 6 ORM models for recipe consumption, reversals, kitchen waste, and EOD stock count."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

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
    event,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.inventory_batch import InventoryBatch
    from app.db.models.product import Product
    from app.db.models.recipe import Recipe
    from app.db.models.sale import Sale
    from app.db.models.sale_item import SaleItem
    from app.db.models.stock_movement import StockMovement


class SaleConsumption(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Idempotent consumption tracking header for a final paid POS sale."""

    __tablename__ = "sale_consumptions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'pending', 'requires_review', "
            "'partially_reversed', 'reversed', 'not_applicable')",
            name="valid_sale_consumption_status",
        ),
        UniqueConstraint("store_id", "idempotency_key", name="uq_sc_store_idempotency"),
        Index(
            "ix_sale_consumptions_store_status_date",
            "store_id",
            "status",
            "sale_transaction_date",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sale_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    sale_transaction_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    total_items_evaluated: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    total_ingredient_lines: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    completed_lines_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    pending_lines_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    review_lines_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    processed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    sale: Mapped["Sale"] = relationship()
    lines: Mapped[list["SaleConsumptionLine"]] = relationship(
        back_populates="consumption",
        cascade="all, delete-orphan",
        order_by="SaleConsumptionLine.created_at.asc(), SaleConsumptionLine.id.asc()",
    )


class SaleConsumptionLine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-menu-item ingredient requirement, conversion snapshot, and shortage status."""

    __tablename__ = "sale_consumption_lines"
    __table_args__ = (
        CheckConstraint("menu_quantity_sold > 0", name="positive_menu_qty"),
        CheckConstraint(
            "required_quantity_base_int IS NULL OR required_quantity_base_int >= 0",
            name="non_negative_req_base_int",
        ),
        CheckConstraint("deducted_quantity_base >= 0", name="non_negative_deducted"),
        CheckConstraint("reversed_quantity_base >= 0", name="non_negative_reversed"),
        CheckConstraint("available_quantity_snapshot >= 0", name="non_negative_avail"),
        CheckConstraint("shortage_quantity_base >= 0", name="non_negative_shortage"),
        CheckConstraint(
            "status IN ('completed', 'pending_insufficient_stock', 'requires_review', "
            "'recipe_not_configured', 'manually_resolved', 'partially_reversed', 'reversed')",
            name="valid_scl_status",
        ),
        Index(
            "uq_scl_item_ingredient",
            "sale_item_id",
            "ingredient_product_id",
            unique=True,
            postgresql_where=text("ingredient_product_id IS NOT NULL"),
            sqlite_where=text("ingredient_product_id IS NOT NULL"),
        ),
        Index(
            "uq_scl_item_unconfigured",
            "sale_item_id",
            unique=True,
            postgresql_where=text("ingredient_product_id IS NULL"),
            sqlite_where=text("ingredient_product_id IS NULL"),
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    consumption_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_consumptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sale_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sale_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_items.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    menu_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    menu_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    menu_quantity_sold: Mapped[int] = mapped_column(Integer, nullable=False)
    recipe_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recipes.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    recipe_version_snapshot: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )
    recipe_output_quantity_snapshot: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3), nullable=True, default=None
    )
    ingredient_product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    ingredient_name_snapshot: Mapped[str | None] = mapped_column(
        String(200), nullable=True, default=None
    )
    recipe_quantity_per_output: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 3), nullable=True, default=None
    )
    recipe_unit: Mapped[str | None] = mapped_column(String(50), nullable=True, default=None)
    conversion_factor: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 6), nullable=True, default=None
    )
    base_unit: Mapped[str | None] = mapped_column(String(50), nullable=True, default=None)
    required_quantity_recipe_unit: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 3), nullable=True, default=None
    )
    required_quantity_base_decimal: Mapped[Decimal | None] = mapped_column(
        Numeric(16, 6), nullable=True, default=None
    )
    required_quantity_base_int: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )
    deducted_quantity_base: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    reversed_quantity_base: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    available_quantity_snapshot: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    shortage_quantity_base: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    issue_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    issue_message: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    resolution_note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    consumption: Mapped["SaleConsumption"] = relationship(back_populates="lines")
    sale_item: Mapped["SaleItem"] = relationship()
    recipe: Mapped["Recipe | None"] = relationship()
    menu_product: Mapped["Product"] = relationship(foreign_keys=[menu_product_id])
    ingredient_product: Mapped["Product | None"] = relationship(
        foreign_keys=[ingredient_product_id]
    )
    allocations: Mapped[list["SaleConsumptionAllocation"]] = relationship(
        back_populates="consumption_line",
        cascade="all, delete-orphan",
        order_by="SaleConsumptionAllocation.created_at.asc()",
    )


class SaleConsumptionAllocation(UUIDPrimaryKeyMixin, Base):
    """Exact FEFO batch slice consumed for a SaleConsumptionLine and its StockMovement."""

    __tablename__ = "sale_consumption_allocations"
    __table_args__ = (
        CheckConstraint("allocated_quantity_base > 0", name="positive_allocated_qty"),
        CheckConstraint("reversed_quantity_base >= 0", name="non_negative_reversed_qty"),
        CheckConstraint(
            "reversed_quantity_base <= allocated_quantity_base",
            name="reversed_within_allocated",
        ),
        CheckConstraint(
            "allocation_source IN ('fefo_auto', 'manual_retry', 'manual_adjustment')",
            name="valid_allocation_source",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    consumption_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_consumptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    consumption_line_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_consumption_lines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sale_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_code_snapshot: Mapped[str] = mapped_column(String(64), nullable=False)
    expiry_date_snapshot: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    unit_cost_snapshot: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True, default=None
    )
    movement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )
    allocated_quantity_base: Mapped[int] = mapped_column(Integer, nullable=False)
    reversed_quantity_base: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    allocation_source: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="fefo_auto",
        server_default="fefo_auto",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    consumption_line: Mapped["SaleConsumptionLine"] = relationship(back_populates="allocations")
    batch: Mapped["InventoryBatch"] = relationship()
    movement: Mapped["StockMovement"] = relationship()


class SaleConsumptionReversal(UUIDPrimaryKeyMixin, Base):
    """Append-only compensating reversal record for paid sale cancellations & refunds."""

    __tablename__ = "sale_consumption_reversals"
    __table_args__ = (
        CheckConstraint("quantity_base > 0", name="positive_reversal_qty"),
        CheckConstraint(
            "reversal_type IN ('cancellation', 'refund', 'partial_refund')",
            name="valid_reversal_type",
        ),
        UniqueConstraint("store_id", "idempotency_key", name="uq_scr_store_idempotency"),
        Index("ix_scr_store_sale_created", "store_id", "sale_id", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    sale_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    consumption_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_consumptions.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    allocation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_consumption_allocations.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    original_movement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    compensating_movement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        unique=True,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reversal_type: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity_base: Mapped[int] = mapped_column(Integer, nullable=False)
    restocked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    skip_restock_reason: Mapped[str | None] = mapped_column(
        String(255), nullable=True, default=None
    )
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    operation_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    product: Mapped["Product"] = relationship()
    batch: Mapped["InventoryBatch | None"] = relationship()
    original_movement: Mapped["StockMovement | None"] = relationship(
        foreign_keys=[original_movement_id]
    )
    compensating_movement: Mapped["StockMovement | None"] = relationship(
        foreign_keys=[compensating_movement_id]
    )


def _block_reversal_mutation(_mapper: Any, _connection: Any, _target: Any) -> None:
    raise ValueError(
        "SaleConsumptionReversal records are append-only and cannot be updated or deleted."
    )


event.listen(SaleConsumptionReversal, "before_update", _block_reversal_mutation)
event.listen(SaleConsumptionReversal, "before_delete", _block_reversal_mutation)


class KitchenWasteRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Kitchen waste record separated cleanly from recipe sales consumption."""

    __tablename__ = "kitchen_waste_records"
    __table_args__ = (
        CheckConstraint("quantity_input > 0", name="positive_waste_qty_input"),
        CheckConstraint("quantity_base > 0", name="positive_waste_qty_base"),
        CheckConstraint("conversion_factor > 0", name="positive_waste_factor"),
        CheckConstraint("pack_size IS NULL OR pack_size > 0", name="positive_waste_pack_size"),
        CheckConstraint(
            "estimated_cost_value IS NULL OR estimated_cost_value >= 0",
            name="non_negative_waste_cost",
        ),
        CheckConstraint(
            "waste_category IN ('damaged', 'expired', 'contaminated', "
            "'prep_loss', 'cooking_error', 'unused', 'other')",
            name="valid_waste_category",
        ),
        CheckConstraint(
            "allocation_status IN ('allocated', 'unidentified_allocation')",
            name="valid_waste_allocation_status",
        ),
        CheckConstraint(
            "(allocation_status = 'allocated' AND batch_id IS NOT NULL) "
            "OR (allocation_status = 'unidentified_allocation' AND batch_id IS NULL)",
            name="waste_batch_matches_allocation_status",
        ),
        Index(
            "uq_kitchen_waste_store_idempotency_key",
            "store_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_kitchen_waste_store_recorded", "store_id", "recorded_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    ingredient_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    ingredient_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    batch_code_snapshot: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    allocation_status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    quantity_input: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_input: Mapped[str] = mapped_column(String(50), nullable=False)
    pack_size: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True, default=None)
    conversion_factor: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False)
    quantity_base: Mapped[int] = mapped_column(Integer, nullable=False)
    base_unit: Mapped[str] = mapped_column(String(50), nullable=False)
    waste_category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    unit_cost_snapshot: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True, default=None
    )
    estimated_cost_value: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True, default=None
    )
    movement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        unique=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    ingredient_product: Mapped["Product"] = relationship()
    batch: Mapped["InventoryBatch | None"] = relationship()
    movement: Mapped["StockMovement | None"] = relationship()


class StockCountSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """End-of-day (stock opname) session header with explicit approval gate."""

    __tablename__ = "stock_count_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'awaiting_approval', 'approved', 'cancelled')",
            name="valid_stock_count_status",
        ),
        UniqueConstraint("store_id", "count_number", name="uq_scs_store_count_number"),
        Index(
            "uq_scs_store_idempotency_key",
            "store_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_scs_store_date_status", "store_id", "count_date", "status"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    count_number: Mapped[str] = mapped_column(String(64), nullable=False)
    count_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    period_start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="draft", server_default="draft", index=True
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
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
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    items: Mapped[list["StockCountItem"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="StockCountItem.product_name_snapshot.asc(), StockCountItem.id.asc()",
    )


class StockCountItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Batch/product line inside a StockCountSession comparing theoretical ledger vs physical."""

    __tablename__ = "stock_count_items"
    __table_args__ = (
        CheckConstraint(
            "physical_closing_stock IS NULL OR physical_closing_stock >= 0",
            name="non_negative_physical_closing",
        ),
        Index(
            "uq_sci_session_batch",
            "session_id",
            "batch_id",
            unique=True,
            postgresql_where=text("batch_id IS NOT NULL"),
            sqlite_where=text("batch_id IS NOT NULL"),
        ),
        Index(
            "uq_sci_session_product_nobatch",
            "session_id",
            "product_id",
            unique=True,
            postgresql_where=text("batch_id IS NULL"),
            sqlite_where=text("batch_id IS NULL"),
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_count_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    batch_code_snapshot: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    unit_snapshot: Mapped[str] = mapped_column(String(50), nullable=False)
    opening_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    purchase_receipt_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    adjustment_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sales_consumption_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    waste_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    other_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    theoretical_closing_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    system_current_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    physical_closing_stock: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    variance_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    variance_reason: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    adjustment_movement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        unique=True,
    )

    session: Mapped["StockCountSession"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship()
    batch: Mapped["InventoryBatch | None"] = relationship()
    adjustment_movement: Mapped["StockMovement | None"] = relationship()
