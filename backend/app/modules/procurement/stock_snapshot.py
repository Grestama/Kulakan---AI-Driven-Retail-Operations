"""Single-source-of-truth Inventory Stock Snapshot for Phase 7 Procurement Intelligence."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security.tokens import ensure_utc
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.product import Product
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.stock_reservation import StockReservation
from app.db.models.supplier import Supplier
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.units import convert_quantity_exact_decimal, normalize_unit
from app.modules.procurement.schemas import StockSnapshotItemResponse, StockSnapshotResponse


@dataclass(frozen=True)
class ProductStockState:
    product: Product
    preferred_supplier_name: str | None
    total_physical_stock: int
    usable_stock: int
    expired_stock: int
    quarantined_stock: int
    needs_inspection_stock: int
    reserved_stock: int
    confirmed_incoming_stock: int

    @property
    def projected_available_stock(self) -> int:
        projected = self.usable_stock + self.confirmed_incoming_stock - self.reserved_stock
        return max(0, projected)


class ProcurementStockSnapshotService:
    """Computes consistent physical, usable, expired, quarantined, reserved, and incoming stock."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def compute_states(
        self,
        store_id: uuid.UUID,
        *,
        product_ids: list[uuid.UUID] | None = None,
        as_of: datetime | None = None,
        include_inactive: bool = False,
    ) -> list[ProductStockState]:
        now = ensure_utc(as_of) if as_of is not None else datetime.now(UTC)
        today: date = now.date()

        product_stmt = select(Product).where(Product.store_id == store_id)
        if not include_inactive:
            product_stmt = product_stmt.where(Product.status == "active")
        if product_ids is not None:
            if not product_ids:
                return []
            product_stmt = product_stmt.where(Product.id.in_(product_ids))
        product_stmt = product_stmt.order_by(Product.name.asc())
        products = list(self._session.scalars(product_stmt).all())
        if not products:
            return []

        p_ids = [p.id for p in products]
        product_map = {p.id: p for p in products}

        # Preferred supplier names in a single query
        pref_supplier_ids = [p.preferred_supplier_id for p in products if p.preferred_supplier_id]
        supplier_names: dict[uuid.UUID, str] = {}
        if pref_supplier_ids:
            sup_rows = self._session.execute(
                select(Supplier.id, Supplier.name).where(
                    Supplier.store_id == store_id,
                    Supplier.id.in_(pref_supplier_ids),
                )
            ).all()
            supplier_names = {row[0]: row[1] for row in sup_rows}

        # Single batch query (all remaining_quantity > 0 batches for these products)
        batches = list(
            self._session.scalars(
                select(InventoryBatch).where(
                    InventoryBatch.store_id == store_id,
                    InventoryBatch.product_id.in_(p_ids),
                    InventoryBatch.remaining_quantity > 0,
                )
            ).all()
        )

        physical: dict[uuid.UUID, int] = {pid: 0 for pid in p_ids}
        usable: dict[uuid.UUID, int] = {pid: 0 for pid in p_ids}
        expired: dict[uuid.UUID, int] = {pid: 0 for pid in p_ids}
        quarantined: dict[uuid.UUID, int] = {pid: 0 for pid in p_ids}
        needs_inspection: dict[uuid.UUID, int] = {pid: 0 for pid in p_ids}

        for batch in batches:
            qty = int(batch.remaining_quantity)
            pid = batch.product_id
            physical[pid] += qty

            is_expired_by_date = (
                batch.expiration_status == "known"
                and batch.expiry_date is not None
                and batch.expiry_date < today
            )
            if batch.status == "expired" or is_expired_by_date:
                expired[pid] += qty
            elif batch.status in ("quarantined", "pending_inspection"):
                quarantined[pid] += qty
            elif batch.status == "active":
                usable[pid] += qty
                if batch.requires_expiry_inspection or (
                    batch.expiration_status == "unknown_needs_inspection"
                ):
                    needs_inspection[pid] += qty

        # Active unexpired stock reservations
        reservations = list(
            self._session.scalars(
                select(StockReservation).where(
                    StockReservation.store_id == store_id,
                    StockReservation.product_id.in_(p_ids),
                    StockReservation.status == "active",
                )
            ).all()
        )
        reserved: dict[uuid.UUID, int] = {pid: 0 for pid in p_ids}
        for res in reservations:
            if res.expires_at is not None and ensure_utc(res.expires_at) <= now:
                continue
            reserved[res.product_id] += int(res.reserved_quantity)

        # Confirmed incoming purchases NOT yet posted into inventory batches.
        # Draft / awaiting_review / cancelled purchases are strictly excluded.
        incoming_rows = (
            self._session.execute(
                select(PurchaseItem)
                .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
                .where(
                    Purchase.store_id == store_id,
                    Purchase.status == "confirmed",
                    Purchase.inventory_posting_status.in_(("not_posted", "partially_posted")),
                    PurchaseItem.product_id.in_(p_ids),
                    PurchaseItem.mapping_status == "mapped",
                    PurchaseItem.inventory_batch_id.is_(None),
                )
            )
            .scalars()
            .all()
        )

        incoming: dict[uuid.UUID, int] = {pid: 0 for pid in p_ids}
        for p_item in incoming_rows:
            if p_item.product_id is None:
                continue
            prod = product_map.get(p_item.product_id)
            if prod is None:
                continue
            qty_base = self._convert_incoming_to_base_int(
                quantity=p_item.quantity,
                source_unit=p_item.unit,
                base_unit=prod.unit,
                pack_size=p_item.pack_size,
            )
            incoming[p_item.product_id] += qty_base

        return [
            ProductStockState(
                product=prod,
                preferred_supplier_name=(
                    supplier_names.get(prod.preferred_supplier_id)
                    if prod.preferred_supplier_id
                    else None
                ),
                total_physical_stock=physical[prod.id],
                usable_stock=usable[prod.id],
                expired_stock=expired[prod.id],
                quarantined_stock=quarantined[prod.id],
                needs_inspection_stock=needs_inspection[prod.id],
                reserved_stock=reserved[prod.id],
                confirmed_incoming_stock=incoming[prod.id],
            )
            for prod in products
        ]

    def get_snapshot_response(
        self,
        store_id: uuid.UUID,
        *,
        product_ids: list[uuid.UUID] | None = None,
    ) -> StockSnapshotResponse:
        now = datetime.now(UTC)
        states = self.compute_states(store_id, product_ids=product_ids, as_of=now)
        return StockSnapshotResponse(
            store_id=store_id,
            as_of=now,
            items=[
                StockSnapshotItemResponse(
                    product_id=s.product.id,
                    product_name=s.product.name,
                    category=s.product.category,
                    catalog_type=s.product.catalog_type,
                    base_unit=s.product.unit,
                    total_physical_stock=s.total_physical_stock,
                    usable_stock=s.usable_stock,
                    expired_stock=s.expired_stock,
                    quarantined_stock=s.quarantined_stock,
                    needs_inspection_stock=s.needs_inspection_stock,
                    reserved_stock=s.reserved_stock,
                    confirmed_incoming_stock=s.confirmed_incoming_stock,
                    projected_available_stock=s.projected_available_stock,
                    min_stock_threshold=s.product.min_stock_threshold,
                    target_stock_level=s.product.target_stock_level,
                    preferred_supplier_id=s.product.preferred_supplier_id,
                    preferred_supplier_name=s.preferred_supplier_name,
                    reorder_lead_time_days=s.product.reorder_lead_time_days,
                    default_purchase_unit=s.product.default_purchase_unit,
                    default_purchase_pack_size=s.product.default_purchase_pack_size,
                )
                for s in states
            ],
        )

    @staticmethod
    def _convert_incoming_to_base_int(
        *,
        quantity: int,
        source_unit: str,
        base_unit: str,
        pack_size: Decimal | None,
    ) -> int:
        if normalize_unit(source_unit) == normalize_unit(base_unit):
            return int(quantity)
        try:
            exact_base, _ = convert_quantity_exact_decimal(
                quantity,
                source_unit,
                base_unit,
                pack_size=pack_size,
            )
            return int(exact_base)
        except InvalidInventoryDataError:
            return 0
