"""StockMovement append-only ORM model recording traceable inventory ledger entries."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    event,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.inventory_batch import InventoryBatch
    from app.db.models.product import Product
    from app.db.models.supplier import Supplier


class StockMovement(UUIDPrimaryKeyMixin, Base):
    """Immutable append-only stock movement record for every inventory quantity mutation."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint(
            (
                "movement_type IN ('stock_in', 'stock_out', 'sale_deduction', 'damaged', "
                "'supplier_return', 'customer_return', 'expired', 'physical_correction', "
                "'recipe_consumption', 'consumption_reversal', 'consumption_adjustment', "
                "'kitchen_waste', 'stock_opname')"
            ),
            name="valid_movement_type",
        ),
        CheckConstraint("quantity_change != 0", name="non_zero_change"),
        CheckConstraint("quantity_before >= 0", name="non_negative_before"),
        CheckConstraint("quantity_after >= 0", name="non_negative_after"),
        CheckConstraint(
            "quantity_after = quantity_before + quantity_change",
            name="consistent_balance",
        ),
        Index(
            "uq_stock_movements_store_idempotency_key",
            "store_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_stock_movements_store_product_created", "store_id", "product_id", "created_at"),
        Index("ix_stock_movements_store_batch_created", "store_id", "batch_id", "created_at"),
        Index("ix_stock_movements_store_supplier_created", "store_id", "supplier_id", "created_at"),
        Index("ix_stock_movements_store_operation_key", "store_id", "operation_key"),
        Index("ix_stock_movements_store_type_created", "store_id", "movement_type", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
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
    movement_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    quantity_change: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_before: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_after: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_snapshot: Mapped[str | None] = mapped_column(String(50), nullable=True, default=None)
    reference_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    reference_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
        index=True,
    )
    reason: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    operation_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
        index=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    batch: Mapped["InventoryBatch"] = relationship(back_populates="movements")
    product: Mapped["Product"] = relationship()
    supplier: Mapped["Supplier | None"] = relationship()


def _block_stock_movement_mutation(_mapper: Any, _connection: Any, _target: Any) -> None:
    raise ValueError(
        "StockMovement records are strictly append-only and cannot be updated or deleted."
    )


event.listen(StockMovement, "before_update", _block_stock_movement_mutation)
event.listen(StockMovement, "before_delete", _block_stock_movement_mutation)
