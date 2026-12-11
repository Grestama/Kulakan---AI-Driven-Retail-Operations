"""SQLAlchemy repository for InventoryBatch and StockMovement queries and locking."""

import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import get_cached_store
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.product import Product
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.stock_movement import StockMovement
from app.db.models.store import Store
from app.db.models.supplier_product import SupplierProduct
from app.db.repositories.base import BaseRepository
from app.modules.consignment.schemas import ExpirationStatus
from app.modules.inventory.policy import (
    ALLOW_UNINSPECTED_ALLOCATION,
    DEFAULT_BUSINESS_TIMEZONE,
    DEFAULT_EXPIRY_WARNING_DAYS,
    TREAT_SAME_DAY_AS_EXPIRED,
    get_business_today,
    resolve_timezone,
)
from app.modules.inventory.schemas import (
    BatchOriginClassification,
    BatchSourceType,
    BatchStatus,
    ExpiryBucket,
    StockMovementType,
)


def _fefo_bucket_order_expr(reference_date: date, threshold_days: int):
    cutoff_end = reference_date + timedelta(days=threshold_days)
    past_expr = (
        InventoryBatch.expiry_date <= reference_date
        if TREAT_SAME_DAY_AS_EXPIRED
        else InventoryBatch.expiry_date < reference_date
    )
    return case(
        (
            or_(
                InventoryBatch.status == BatchStatus.EXPIRED.value,
                and_(InventoryBatch.expiry_date.is_not(None), past_expr),
            ),
            1,
        ),
        (InventoryBatch.expiry_date == reference_date, 2),
        (
            and_(
                InventoryBatch.expiry_date.is_not(None),
                InventoryBatch.expiry_date > reference_date,
                InventoryBatch.expiry_date <= cutoff_end,
            ),
            3,
        ),
        (
            and_(
                InventoryBatch.expiry_date.is_not(None),
                InventoryBatch.expiry_date > cutoff_end,
            ),
            4,
        ),
        (
            and_(
                InventoryBatch.expiry_date.is_(None),
                InventoryBatch.expiration_status == ExpirationStatus.UNKNOWN_NEEDS_INSPECTION.value,
            ),
            5,
        ),
        else_=6,
    )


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
        stmt = (
            select(InventoryBatch)
            .options(
                selectinload(InventoryBatch.purchase),
                selectinload(InventoryBatch.supplier),
            )
            .where(InventoryBatch.id == batch_id)
        )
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

    def list_batches_for_purchase_item(
        self,
        purchase_item_id: uuid.UUID,
    ) -> list[InventoryBatch]:
        stmt = (
            select(InventoryBatch)
            .where(InventoryBatch.purchase_item_id == purchase_item_id)
            .order_by(InventoryBatch.lot_sequence.asc(), InventoryBatch.created_at.asc())
        )
        return list(self.session.scalars(stmt).all())

    def list_batches(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        source_type: BatchSourceType | None = None,
        status: BatchStatus | None = None,
        origin_classification: BatchOriginClassification | None = None,
        expiry_bucket: ExpiryBucket | None = None,
        received_from: date | None = None,
        received_to: date | None = None,
        reference_date: date | None = None,
        threshold_days: int = DEFAULT_EXPIRY_WARNING_DAYS,
        tz_name: str = DEFAULT_BUSINESS_TIMEZONE,
        include_depleted: bool = True,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[InventoryBatch], int]:
        ref_date = reference_date or get_business_today(tz_name)
        cutoff_end = ref_date + timedelta(days=threshold_days)
        past_expr = (
            InventoryBatch.expiry_date <= ref_date
            if TREAT_SAME_DAY_AS_EXPIRED
            else InventoryBatch.expiry_date < ref_date
        )
        filters = [InventoryBatch.store_id == store_id]
        if product_id is not None:
            filters.append(InventoryBatch.product_id == product_id)
        if supplier_id is not None:
            filters.append(InventoryBatch.supplier_id == supplier_id)
        if source_type is not None:
            filters.append(InventoryBatch.source_type == source_type.value)
        if status is not None:
            filters.append(InventoryBatch.status == status.value)
        if origin_classification is not None:
            filters.append(InventoryBatch.origin_classification == origin_classification.value)
        if not include_depleted:
            filters.append(InventoryBatch.remaining_quantity > 0)

        if received_from is not None:
            tz = resolve_timezone(tz_name)
            start_utc = datetime.combine(received_from, time.min, tzinfo=tz).astimezone(UTC)
            filters.append(InventoryBatch.received_at >= start_utc)
        if received_to is not None:
            tz = resolve_timezone(tz_name)
            end_excl_utc = datetime.combine(
                received_to + timedelta(days=1), time.min, tzinfo=tz
            ).astimezone(UTC)
            filters.append(InventoryBatch.received_at < end_excl_utc)

        if expiry_bucket == ExpiryBucket.EXPIRED:
            filters.append(
                or_(
                    InventoryBatch.status == BatchStatus.EXPIRED.value,
                    and_(InventoryBatch.expiry_date.is_not(None), past_expr),
                )
            )
        elif expiry_bucket == ExpiryBucket.EXPIRES_TODAY:
            filters.extend(
                [
                    InventoryBatch.status != BatchStatus.EXPIRED.value,
                    InventoryBatch.expiry_date == ref_date,
                ]
            )
        elif expiry_bucket == ExpiryBucket.NEAR_EXPIRY:
            filters.extend(
                [
                    InventoryBatch.status != BatchStatus.EXPIRED.value,
                    InventoryBatch.expiry_date.is_not(None),
                    InventoryBatch.expiry_date > ref_date,
                    InventoryBatch.expiry_date <= cutoff_end,
                ]
            )
        elif expiry_bucket == ExpiryBucket.SAFE:
            filters.extend(
                [
                    InventoryBatch.status != BatchStatus.EXPIRED.value,
                    InventoryBatch.expiry_date.is_not(None),
                    InventoryBatch.expiry_date > cutoff_end,
                ]
            )
        elif expiry_bucket == ExpiryBucket.UNKNOWN_EXPIRY:
            filters.extend(
                [
                    InventoryBatch.status != BatchStatus.EXPIRED.value,
                    InventoryBatch.expiry_date.is_(None),
                    InventoryBatch.expiration_status
                    == ExpirationStatus.UNKNOWN_NEEDS_INSPECTION.value,
                ]
            )
        elif expiry_bucket == ExpiryBucket.NOT_APPLICABLE:
            filters.extend(
                [
                    InventoryBatch.status != BatchStatus.EXPIRED.value,
                    InventoryBatch.expiry_date.is_(None),
                    InventoryBatch.expiration_status == ExpirationStatus.NOT_APPLICABLE.value,
                ]
            )

        count_stmt = select(func.count()).select_from(InventoryBatch).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        bucket_rank = _fefo_bucket_order_expr(ref_date, threshold_days)
        data_stmt = (
            select(InventoryBatch)
            .options(
                selectinload(InventoryBatch.purchase),
                selectinload(InventoryBatch.supplier),
            )
            .where(*filters)
            .order_by(
                bucket_rank.asc(),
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
        reference_date: date | None = None,
        threshold_days: int = DEFAULT_EXPIRY_WARNING_DAYS,
    ) -> list[InventoryBatch]:
        ref_date = reference_date or get_business_today(DEFAULT_BUSINESS_TIMEZONE)
        filters = [
            InventoryBatch.store_id == store_id,
            InventoryBatch.product_id == product_id,
        ]
        if supplier_id is not None:
            filters.append(InventoryBatch.supplier_id == supplier_id)

        bucket_rank = _fefo_bucket_order_expr(ref_date, threshold_days)
        stmt = (
            select(InventoryBatch)
            .options(
                selectinload(InventoryBatch.purchase),
                selectinload(InventoryBatch.supplier),
            )
            .where(*filters)
            .order_by(
                bucket_rank.asc(),
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        return list(self.session.scalars(stmt).all())

    def list_products_for_overview(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        include_zero_stock: bool = True,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[Product], int]:
        filters = [Product.store_id == store_id]
        if product_id is not None:
            filters.append(Product.id == product_id)
        if supplier_id is not None:
            supplied_ids = (
                select(InventoryBatch.product_id)
                .where(
                    InventoryBatch.store_id == store_id,
                    InventoryBatch.supplier_id == supplier_id,
                )
                .distinct()
            )
            linked_ids = (
                select(SupplierProduct.product_id)
                .where(
                    SupplierProduct.store_id == store_id,
                    SupplierProduct.supplier_id == supplier_id,
                )
                .distinct()
            )
            filters.append(or_(Product.id.in_(supplied_ids), Product.id.in_(linked_ids)))
        if not include_zero_stock:
            active_pids = (
                select(InventoryBatch.product_id)
                .where(
                    InventoryBatch.store_id == store_id,
                    InventoryBatch.remaining_quantity > 0,
                )
                .distinct()
            )
            filters.append(Product.id.in_(active_pids))

        total = int(
            self.session.scalar(select(func.count()).select_from(Product).where(*filters)) or 0
        )
        rows = list(
            self.session.scalars(
                select(Product)
                .where(*filters)
                .order_by(Product.name.asc(), Product.id.asc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return rows, total

    def list_batches_for_product_ids(
        self,
        *,
        store_id: uuid.UUID,
        product_ids: list[uuid.UUID],
        supplier_id: uuid.UUID | None = None,
        source_type: BatchSourceType | None = None,
        reference_date: date | None = None,
        threshold_days: int = DEFAULT_EXPIRY_WARNING_DAYS,
    ) -> dict[uuid.UUID, list[InventoryBatch]]:
        unique_ids = list(dict.fromkeys(product_ids))
        if not unique_ids:
            return {}
        ref_date = reference_date or get_business_today(DEFAULT_BUSINESS_TIMEZONE)
        filters = [
            InventoryBatch.store_id == store_id,
            InventoryBatch.product_id.in_(unique_ids),
        ]
        if supplier_id is not None:
            filters.append(InventoryBatch.supplier_id == supplier_id)
        if source_type is not None:
            filters.append(InventoryBatch.source_type == source_type.value)

        bucket_rank = _fefo_bucket_order_expr(ref_date, threshold_days)
        stmt = (
            select(InventoryBatch)
            .options(
                selectinload(InventoryBatch.purchase),
                selectinload(InventoryBatch.supplier),
            )
            .where(*filters)
            .order_by(
                bucket_rank.asc(),
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        grouped: dict[uuid.UUID, list[InventoryBatch]] = {pid: [] for pid in unique_ids}
        for b in self.session.scalars(stmt).all():
            grouped.setdefault(b.product_id, []).append(b)
        return grouped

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
            .options(
                selectinload(InventoryBatch.purchase),
                selectinload(InventoryBatch.supplier),
            )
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
            .options(
                selectinload(InventoryBatch.purchase),
                selectinload(InventoryBatch.supplier),
            )
            .where(*filters)
            .order_by(
                null_expiry_rank.asc(),
                InventoryBatch.expiry_date.asc(),
                InventoryBatch.received_at.asc(),
                InventoryBatch.id.asc(),
            )
        )
        return list(self.session.scalars(stmt).all())

    def list_unknown_expiry_batches(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        batch_id: uuid.UUID | None = None,
        include_zero_stock: bool = False,
    ) -> list[InventoryBatch]:
        """Return batches missing a valid expiry date without fabricating any dates."""
        filters = [
            InventoryBatch.store_id == store_id,
            InventoryBatch.expiry_date.is_(None),
            InventoryBatch.expiration_status == ExpirationStatus.UNKNOWN_NEEDS_INSPECTION.value,
            InventoryBatch.status != BatchStatus.EXPIRED.value,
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
            .options(
                selectinload(InventoryBatch.purchase),
                selectinload(InventoryBatch.supplier),
            )
            .where(*filters)
            .order_by(InventoryBatch.received_at.asc(), InventoryBatch.id.asc())
        )
        return list(self.session.scalars(stmt).all())

    def get_reconciliation_aggregates(
        self,
        store_id: uuid.UUID,
    ) -> tuple[list[tuple[InventoryBatch, int]], int]:
        """Return ``([(batch, ledger_sum)], unposted_confirmed_mapped_items)`` via 2 queries."""
        mv_subq = (
            select(
                StockMovement.batch_id.label("batch_id"),
                func.coalesce(func.sum(StockMovement.quantity_change), 0).label("ledger_sum"),
            )
            .where(StockMovement.store_id == store_id)
            .group_by(StockMovement.batch_id)
            .subquery()
        )
        stmt = (
            select(InventoryBatch, func.coalesce(mv_subq.c.ledger_sum, 0))
            .outerjoin(mv_subq, InventoryBatch.id == mv_subq.c.batch_id)
            .where(InventoryBatch.store_id == store_id)
            .order_by(InventoryBatch.received_at.asc(), InventoryBatch.id.asc())
        )
        rows = [(batch, int(ledger_sum or 0)) for batch, ledger_sum in self.session.execute(stmt)]

        unposted_count = int(
            self.session.scalar(
                select(func.count())
                .select_from(PurchaseItem)
                .join(Purchase, PurchaseItem.purchase_id == Purchase.id)
                .where(
                    Purchase.store_id == store_id,
                    Purchase.status == "confirmed",
                    PurchaseItem.product_id.is_not(None),
                    PurchaseItem.inventory_batch_id.is_(None),
                )
            )
            or 0
        )
        return rows, unposted_count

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
