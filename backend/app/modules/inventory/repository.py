"""SQLAlchemy repository for InventoryBatch and StockMovement queries and locking."""

import uuid
from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import get_cached_store
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.product import Product
from app.db.models.stock_movement import StockMovement
from app.db.models.store import Store
from app.db.models.supplier_product import SupplierProduct
from app.db.repositories.base import BaseRepository
from app.modules.inventory.policy import ALLOW_UNINSPECTED_ALLOCATION, TREAT_SAME_DAY_AS_EXPIRED
from app.modules.inventory.schemas import BatchSourceType, BatchStatus, StockMovementType


class InventoryRepository(BaseRepository[InventoryBatch]):
    """Data access layer for store- and supplier-scoped batches and movements."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, InventoryBatch)

    @property
    def is_postgresql(self) -> bool:
        """Return True when the active session dialect supports row-level FOR UPDATE."""
        bind = self.session.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def get_store_by_id(self, store_id: uuid.UUID) -> Store | None:
        return get_cached_store(self.session, store_id)

    def get_product_by_id(self, product_id: uuid.UUID) -> Product | None:
        return self.session.get(Product, product_id)

    def supplier_has_product_access(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> bool:
        """Return True only if the supplier supplies or holds consigned batches for this product."""
        link_stmt = select(SupplierProduct.id).where(
            SupplierProduct.store_id == store_id,
            SupplierProduct.supplier_id == supplier_id,
            SupplierProduct.product_id == product_id,
        )
        if self.session.scalar(link_stmt) is not None:
            return True
        batch_stmt = select(InventoryBatch.id).where(
            InventoryBatch.store_id == store_id,
            InventoryBatch.supplier_id == supplier_id,
            InventoryBatch.product_id == product_id,
        )
        return self.session.scalar(batch_stmt) is not None

    def get_batch_by_id(
        self,
        batch_id: uuid.UUID,
        *,
        include_movements: bool = False,
        for_update: bool = False,
    ) -> InventoryBatch | None:
        stmt = select(InventoryBatch).where(InventoryBatch.id == batch_id)
        if include_movements:
            stmt = stmt.options(selectinload(InventoryBatch.movements))
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_batch_by_code(self, store_id: uuid.UUID, batch_code: str) -> InventoryBatch | None:
        stmt = select(InventoryBatch).where(
            InventoryBatch.store_id == store_id,
            InventoryBatch.batch_code == batch_code,
        )
        return self.session.scalars(stmt).first()

    def get_batch_by_receipt_item_id(
        self,
        consignment_receipt_item_id: uuid.UUID,
    ) -> InventoryBatch | None:
        stmt = select(InventoryBatch).where(
            InventoryBatch.consignment_receipt_item_id == consignment_receipt_item_id
        )
        return self.session.scalars(stmt).first()

    def get_batch_by_source_key(self, source_batch_key: str) -> InventoryBatch | None:
        stmt = select(InventoryBatch).where(InventoryBatch.source_batch_key == source_batch_key)
        return self.session.scalars(stmt).first()

    def list_batches(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        source_type: BatchSourceType | None = None,
        status: BatchStatus | None = None,
        include_depleted: bool = True,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[InventoryBatch], int]:
        filters = [InventoryBatch.store_id == store_id]
        if product_id is not None:
            filters.append(InventoryBatch.product_id == product_id)
        if supplier_id is not None:
            filters.append(InventoryBatch.supplier_id == supplier_id)
        if source_type is not None:
            filters.append(InventoryBatch.source_type == source_type.value)
        if status is not None:
            filters.append(InventoryBatch.status == status.value)
        if not include_depleted:
            filters.append(InventoryBatch.remaining_quantity > 0)

        count_stmt = select(func.count()).select_from(InventoryBatch).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        null_expiry_rank = case((InventoryBatch.expiry_date.is_(None), 1), else_=0)
        data_stmt = (
            select(InventoryBatch)
            .where(*filters)
            .order_by(
                null_expiry_rank.asc(),
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        items = list(self.session.scalars(data_stmt).all())
        return items, total

    def list_product_batches_for_summary(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
        supplier_id: uuid.UUID | None = None,
    ) -> list[InventoryBatch]:
        filters = [
            InventoryBatch.store_id == store_id,
            InventoryBatch.product_id == product_id,
        ]
        if supplier_id is not None:
            filters.append(InventoryBatch.supplier_id == supplier_id)

        null_expiry_rank = case((InventoryBatch.expiry_date.is_(None), 1), else_=0)
        stmt = (
            select(InventoryBatch)
            .where(*filters)
            .order_by(
                null_expiry_rank.asc(),
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        return list(self.session.scalars(stmt).all())

    def list_fefo_candidates(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
        reference_date: date,
        for_update: bool = False,
    ) -> list[InventoryBatch]:
        """Return allocatable batches strictly ordered by FEFO + received_at + stable ID."""
        filters = [
            InventoryBatch.store_id == store_id,
            InventoryBatch.product_id == product_id,
            InventoryBatch.status == BatchStatus.ACTIVE.value,
            InventoryBatch.remaining_quantity > 0,
        ]
        if not ALLOW_UNINSPECTED_ALLOCATION:
            filters.append(InventoryBatch.requires_expiry_inspection.is_(False))

        if TREAT_SAME_DAY_AS_EXPIRED:
            filters.append(
                (InventoryBatch.expiry_date.is_(None))
                | (InventoryBatch.expiry_date > reference_date)
            )
        else:
            filters.append(
                (InventoryBatch.expiry_date.is_(None))
                | (InventoryBatch.expiry_date >= reference_date)
            )

        null_expiry_rank = case((InventoryBatch.expiry_date.is_(None), 1), else_=0)
        stmt = (
            select(InventoryBatch)
            .where(*filters)
            .order_by(
                null_expiry_rank.asc(),
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return list(self.session.scalars(stmt).all())

    def list_fefo_candidates_bulk(
        self,
        *,
        store_id: uuid.UUID,
        product_ids: list[uuid.UUID],
        reference_date: date,
        for_update: bool = False,
    ) -> dict[uuid.UUID, list[InventoryBatch]]:
        """Return FEFO-ordered allocatable batches grouped by product_id in one query."""
        unique_ids = list(dict.fromkeys(product_ids))
        if not unique_ids:
            return {}

        filters = [
            InventoryBatch.store_id == store_id,
            InventoryBatch.product_id.in_(unique_ids),
            InventoryBatch.status == BatchStatus.ACTIVE.value,
            InventoryBatch.remaining_quantity > 0,
        ]
        if not ALLOW_UNINSPECTED_ALLOCATION:
            filters.append(InventoryBatch.requires_expiry_inspection.is_(False))

        if TREAT_SAME_DAY_AS_EXPIRED:
            filters.append(
                (InventoryBatch.expiry_date.is_(None))
                | (InventoryBatch.expiry_date > reference_date)
            )
        else:
            filters.append(
                (InventoryBatch.expiry_date.is_(None))
                | (InventoryBatch.expiry_date >= reference_date)
            )

        null_expiry_rank = case((InventoryBatch.expiry_date.is_(None), 1), else_=0)
        stmt = (
            select(InventoryBatch)
            .where(*filters)
            .order_by(
                InventoryBatch.product_id.asc(),
                null_expiry_rank.asc(),
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()

        grouped: dict[uuid.UUID, list[InventoryBatch]] = {pid: [] for pid in unique_ids}
        for batch in self.session.scalars(stmt).all():
            grouped.setdefault(batch.product_id, []).append(batch)
        return grouped

    def list_near_expiry_batches(
        self,
        *,
        store_id: uuid.UUID,
        reference_date: date,
        threshold_days: int,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        batch_id: uuid.UUID | None = None,
        include_zero_stock: bool = False,
    ) -> list[InventoryBatch]:
        """Return non-expired dated batches expiring within [reference_date, +threshold_days]."""
        cutoff_end = reference_date + timedelta(days=threshold_days)
        lower_bound_cond = (
            InventoryBatch.expiry_date > reference_date
            if TREAT_SAME_DAY_AS_EXPIRED
            else InventoryBatch.expiry_date >= reference_date
        )
        filters = [
            InventoryBatch.store_id == store_id,
            InventoryBatch.expiry_date.is_not(None),
            lower_bound_cond,
            InventoryBatch.expiry_date <= cutoff_end,
            InventoryBatch.status.in_([BatchStatus.ACTIVE.value, BatchStatus.QUARANTINED.value]),
        ]
        if not include_zero_stock:
            filters.append(InventoryBatch.remaining_quantity > 0)
        if product_id is not None:
            filters.append(InventoryBatch.product_id == product_id)
        if supplier_id is not None:
            filters.append(InventoryBatch.supplier_id == supplier_id)
        if batch_id is not None:
            filters.append(InventoryBatch.id == batch_id)

        stmt = (
            select(InventoryBatch)
            .where(*filters)
            .order_by(
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        return list(self.session.scalars(stmt).all())

    def list_expired_batches(
        self,
        *,
        store_id: uuid.UUID,
        reference_date: date,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        batch_id: uuid.UUID | None = None,
        include_zero_stock: bool = False,
    ) -> list[InventoryBatch]:
        """Return batches past expiry boundary (or explicitly marked expired)."""
        past_cond = (
            InventoryBatch.expiry_date <= reference_date
            if TREAT_SAME_DAY_AS_EXPIRED
            else InventoryBatch.expiry_date < reference_date
        )
        filters = [
            InventoryBatch.store_id == store_id,
            (
                (InventoryBatch.expiry_date.is_not(None) & past_cond)
                | (InventoryBatch.status == BatchStatus.EXPIRED.value)
            ),
        ]
        if not include_zero_stock:
            filters.append(InventoryBatch.remaining_quantity > 0)
        if product_id is not None:
            filters.append(InventoryBatch.product_id == product_id)
        if supplier_id is not None:
            filters.append(InventoryBatch.supplier_id == supplier_id)
        if batch_id is not None:
            filters.append(InventoryBatch.id == batch_id)

        null_expiry_rank = case((InventoryBatch.expiry_date.is_(None), 1), else_=0)
        stmt = (
            select(InventoryBatch)
            .where(*filters)
            .order_by(
                null_expiry_rank.asc(),
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        return list(self.session.scalars(stmt).all())

    def get_movement_by_idempotency_key(
        self,
        store_id: uuid.UUID,
        idempotency_key: str,
    ) -> StockMovement | None:
        stmt = select(StockMovement).where(
            StockMovement.store_id == store_id,
            StockMovement.idempotency_key == idempotency_key,
        )
        return self.session.scalars(stmt).first()

    def list_movements_by_operation_key(
        self,
        store_id: uuid.UUID,
        operation_key: str,
    ) -> list[StockMovement]:
        stmt = (
            select(StockMovement)
            .options(selectinload(StockMovement.batch))
            .where(
                StockMovement.store_id == store_id,
                StockMovement.operation_key == operation_key,
            )
            .order_by(StockMovement.created_at.asc(), StockMovement.id.asc())
        )
        return list(self.session.scalars(stmt).all())

    def list_movements(
        self,
        *,
        store_id: uuid.UUID,
        batch_id: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        movement_type: StockMovementType | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[StockMovement], int]:
        filters = [StockMovement.store_id == store_id]
        if batch_id is not None:
            filters.append(StockMovement.batch_id == batch_id)
        if product_id is not None:
            filters.append(StockMovement.product_id == product_id)
        if supplier_id is not None:
            filters.append(StockMovement.supplier_id == supplier_id)
        if movement_type is not None:
            filters.append(StockMovement.movement_type == movement_type.value)

        count_stmt = select(func.count()).select_from(StockMovement).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        data_stmt = (
            select(StockMovement)
            .where(*filters)
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
            .offset(offset)
            .limit(limit)
        )
        items = list(self.session.scalars(data_stmt).all())
        return items, total
