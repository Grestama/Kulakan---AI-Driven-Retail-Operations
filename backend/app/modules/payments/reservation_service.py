"""Subphase 9.6 FEFO Stock Reservation Port & Atomic Verified-Payment Stock Deduction Engine."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models.inventory_batch import InventoryBatch
from app.db.models.payment import PaymentAttempt
from app.db.models.sale import Sale
from app.db.models.stock_movement import StockMovement
from app.db.models.stock_reservation import StockReservation
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, get_business_today
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import BatchStatus, StockMovementType
from app.modules.payments.enums import StockReservationStatus
from app.modules.payments.repository import PaymentRepository
from app.modules.payments.reservation_port import DatabaseStockReservationPort
from app.modules.pos.enums import StockDeductionStatus
from app.modules.pos.exceptions import POSInsufficientStockError
from app.modules.pos.payment_contract import build_sale_item_stock_idempotency_key

__all__ = ["DatabaseStockReservationPort", "StockCommitmentResult", "StockReservationService"]


@dataclass(frozen=True)
class StockCommitmentResult:
    """Outcome of committing FEFO inventory consumption upon verified Midtrans settlement."""

    outcome: Literal[
        "deducted",
        "deducted_via_late_reallocation",
        "already_deducted",
        "no_direct_items",
        "manual_stock_reconciliation_required",
    ]
    movements_created: int
    total_units_deducted: int
    reason: str | None = None


class StockReservationService:
    """Manages FEFO stock reservations during pending QRIS and atomic single-deduction settlement.

    Invariants enforced:
    - Pending QRIS payment reserves FEFO batches via ``StockReservation`` WITHOUT decrementing
      ``InventoryBatch.remaining_quantity`` or creating ``StockMovement`` rows.
    - Concurrent orders see ``remaining_quantity - active_reserved_quantity`` so overselling is
      prevented before payment completes.
    - Final stock deduction happens EXACTLY ONCE inside one atomic DB transaction upon verified
      payment settlement (``movement_type='sale_deduction'`` with deterministic idempotency keys).
    - Failed / expired / cancelled attempts release reservations idempotently (zero double-release).
    - Late verified settlement after reservation release attempts fresh FEFO reallocation; if
      unreserved stock is genuinely exhausted, it NEVER makes stock negative and NEVER drops the
      verified payment, signaling ``manual_stock_reconciliation_required`` for staff follow-up.
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._pay_repo = PaymentRepository(session)
        self._inv_repo = InventoryRepository(session)

    def _resolve_store_tz(self, store_id: uuid.UUID) -> str:
        store = self._inv_repo.get_store_by_id(store_id)
        return store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE

    def _get_direct_items(self, sale: Sale) -> list[Any]:
        from app.modules.kitchen.recipe_service import RecipeService

        ordered_items = sorted(sale.items, key=lambda it: (it.line_number, str(it.id)))
        product_ids = list(dict.fromkeys(it.product_id for it in ordered_items))
        recipe_or_menu_ids = RecipeService(self._session).get_recipe_or_menu_product_ids(
            store_id=sale.store_id,
            product_ids=product_ids,
            at_timestamp=sale.transaction_date,
        )
        return [it for it in ordered_items if it.product_id not in recipe_or_menu_ids]

    def _plan_unreserved_fefo_slices(
        self,
        *,
        sale: Sale,
        as_of_date: date,
        for_update: bool,
    ) -> tuple[list[tuple[uuid.UUID, InventoryBatch, int]], list[dict[str, object]]]:
        """Select FEFO batches across direct SaleItems subtracting existing active holds."""
        planned: list[tuple[uuid.UUID, InventoryBatch, int]] = []
        shortages: list[dict[str, object]] = []
        # Track holds accumulated across items inside this same call
        local_holds: dict[uuid.UUID, int] = {}

        ordered_items = self._get_direct_items(sale)
        if not ordered_items:
            return [], []
        unique_product_ids = list(dict.fromkeys(item.product_id for item in ordered_items))
        candidates_by_product = self._inv_repo.list_fefo_candidates_bulk(
            store_id=sale.store_id,
            product_ids=unique_product_ids,
            reference_date=as_of_date,
            for_update=for_update,
        )
        all_batch_ids = [b.id for batches in candidates_by_product.values() for b in batches]
        reserved_map = (
            self._pay_repo.get_active_reserved_by_batch_ids(all_batch_ids) if all_batch_ids else {}
        )

        for item in ordered_items:
            candidates = candidates_by_product.get(item.product_id, [])

            needed = item.quantity
            total_net_avail = 0
            item_slices: list[tuple[uuid.UUID, InventoryBatch, int]] = []

            for batch in candidates:
                already_reserved = reserved_map.get(batch.id, 0) + local_holds.get(batch.id, 0)
                net_avail = max(0, batch.remaining_quantity - already_reserved)
                if net_avail <= 0:
                    continue
                total_net_avail += net_avail
                if needed > 0:
                    take = min(net_avail, needed)
                    item_slices.append((item.id, batch, take))
                    local_holds[batch.id] = local_holds.get(batch.id, 0) + take
                    needed -= take

            if needed > 0:
                shortages.append(
                    {
                        "sale_item_id": str(item.id),
                        "product_id": str(item.product_id),
                        "product_name": item.product_name_snapshot,
                        "requested_quantity": item.quantity,
                        "available_unreserved_quantity": total_net_avail,
                        "shortage_quantity": needed,
                    }
                )
            else:
                planned.extend(item_slices)

        return planned, shortages

    def reserve_for_attempt(
        self,
        *,
        sale: Sale,
        attempt: PaymentAttempt,
        as_of_date: date | None = None,
    ) -> list[StockReservation]:
        """Reserve FEFO batches for an initiating PaymentAttempt (flushes without committing)."""
        effective_date = as_of_date or get_business_today(self._resolve_store_tz(sale.store_id))
        planned, shortages = self._plan_unreserved_fefo_slices(
            sale=sale,
            as_of_date=effective_date,
            for_update=True,
        )
        if shortages:
            raise POSInsufficientStockError(
                "Stok layak jual (FEFO) tidak mencukupi untuk membuat reservasi pembayaran QRIS.",
                details=shortages,
            )

        created: list[StockReservation] = []
        for sale_item_id, batch, qty in planned:
            res = StockReservation(
                store_id=sale.store_id,
                sale_id=sale.id,
                sale_item_id=sale_item_id,
                payment_attempt_id=attempt.id,
                batch_id=batch.id,
                product_id=batch.product_id,
                reserved_quantity=qty,
                status=StockReservationStatus.ACTIVE.value,
                expires_at=attempt.qris_expires_at,
            )
            self._session.add(res)
            created.append(res)
        self._session.flush()
        return created

    def sync_reservation_expiry(
        self,
        payment_attempt_id: uuid.UUID,
        expires_at: datetime | None,
    ) -> None:
        """Align active reservations' expiry timestamp strictly to Midtrans ``expiry_time``."""
        if expires_at is None:
            return
        stmt = (
            update(StockReservation)
            .where(
                StockReservation.payment_attempt_id == payment_attempt_id,
                StockReservation.status == StockReservationStatus.ACTIVE.value,
            )
            .values(expires_at=expires_at)
        )
        self._session.execute(stmt)
        self._session.flush()

    def release_attempt_reservations(
        self,
        payment_attempt_id: uuid.UUID,
        *,
        reason: str,
    ) -> int:
        """Idempotently release active StockReservations for a failed/expired/cancelled attempt."""
        active_rows = self._pay_repo.get_active_reservations_for_attempt(
            payment_attempt_id,
            for_update=True,
        )
        if not active_rows:
            return 0
        now = datetime.now(UTC)
        cleaned_reason = reason.strip()[:255]
        for row in active_rows:
            row.status = StockReservationStatus.RELEASED.value
            row.released_at = now
            row.release_reason = cleaned_reason
        self._session.flush()
        return len(active_rows)

    def _deduct_slices_atomically(
        self,
        *,
        sale: Sale,
        attempt: PaymentAttempt,
        slices: list[tuple[uuid.UUID, InventoryBatch, int, StockReservation | None]],
        actor_id: uuid.UUID | None,
    ) -> tuple[bool, int, int]:
        """Attempt all-or-nothing guarded SQL deduction inside a savepoint.

        Returns ``(True, movement_count, total_units)`` on success, or ``(False, 0, 0)`` if a
        guarded stock row update fails due to insufficient remaining quantity / inactive status.
        Unexpected database exceptions propagate cleanly so the outer transaction rolls back.
        """
        now = datetime.now(UTC)
        with self._session.begin_nested() as savepoint:
            movements_created = 0
            total_units = 0
            for sale_item_id, batch, take, reservation in slices:
                # Re-fetch fresh batch state inside transaction (locked on PostgreSQL)
                fresh_batch = self._inv_repo.get_batch_by_id(batch.id, for_update=True)
                if (
                    fresh_batch is None
                    or fresh_batch.status != BatchStatus.ACTIVE.value
                    or fresh_batch.remaining_quantity < take
                ):
                    savepoint.rollback()
                    return False, 0, 0

                qty_before = fresh_batch.remaining_quantity
                qty_after = qty_before - take
                new_status = BatchStatus.DEPLETED.value if qty_after == 0 else fresh_batch.status

                update_stmt = (
                    update(InventoryBatch)
                    .where(
                        InventoryBatch.id == fresh_batch.id,
                        InventoryBatch.status == BatchStatus.ACTIVE.value,
                        InventoryBatch.remaining_quantity == qty_before,
                        InventoryBatch.remaining_quantity >= take,
                    )
                    .values(
                        remaining_quantity=InventoryBatch.remaining_quantity - take,
                        status=new_status,
                        updated_by=actor_id,
                    )
                )
                result = self._session.execute(update_stmt)
                if result.rowcount != 1:
                    savepoint.rollback()
                    return False, 0, 0

                # Keep ORM identity map synchronized with guarded UPDATE
                fresh_batch.remaining_quantity = qty_after
                fresh_batch.status = new_status
                if actor_id is not None:
                    fresh_batch.updated_by = actor_id

                op_key = build_sale_item_stock_idempotency_key(
                    sale_id=sale.id,
                    sale_item_id=sale_item_id,
                )
                movement = StockMovement(
                    store_id=sale.store_id,
                    batch_id=fresh_batch.id,
                    product_id=fresh_batch.product_id,
                    supplier_id=fresh_batch.supplier_id,
                    movement_type=StockMovementType.SALE_DEDUCTION.value,
                    quantity_change=-take,
                    quantity_before=qty_before,
                    quantity_after=qty_after,
                    unit_snapshot=fresh_batch.unit_snapshot,
                    reference_type="sale",
                    reference_id=str(sale.id),
                    reason="midtrans_qris_verified_payment",
                    description=(
                        f"FEFO stock deduction for verified QRIS sale "
                        f"{sale.transaction_number} ({attempt.gateway_order_id})"
                    ),
                    actor_id=actor_id,
                    operation_key=op_key,
                    idempotency_key=f"fefo:{op_key}:batch:{fresh_batch.id}",
                )
                self._session.add(movement)
                if reservation is not None:
                    reservation.status = StockReservationStatus.CONSUMED.value
                    reservation.consumed_at = now
                self._session.flush()
                movements_created += 1
                total_units += take

            return True, movements_created, total_units

    def commit_attempt_reservations_for_paid_sale(
        self,
        *,
        sale: Sale,
        attempt: PaymentAttempt,
        actor_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
    ) -> StockCommitmentResult:
        """Atomically consume reserved FEFO batches once payment is verified Paid.

        Must be called INSIDE the caller's DB transaction alongside marking Payment & Sale Paid.
        """
        # 1. Idempotency guard: if Sale already deducted, never deduct again
        if StockDeductionStatus(sale.stock_deduction_status) == StockDeductionStatus.DEDUCTED:
            return StockCommitmentResult(
                outcome="already_deducted",
                movements_created=0,
                total_units_deducted=0,
                reason="Stock already deducted for this sale.",
            )

        direct_items = self._get_direct_items(sale)
        if not direct_items:
            return StockCommitmentResult(
                outcome="no_direct_items",
                movements_created=0,
                total_units_deducted=0,
                reason="Seluruh item berbasis menu/resep; ditangani oleh RecipeConsumptionService.",
            )

        # Secondary DB ledger check against Phase 6 deterministic operation_key
        for item in direct_items:
            op_key = build_sale_item_stock_idempotency_key(sale_id=sale.id, sale_item_id=item.id)
            existing_mvs = self._inv_repo.list_movements_by_operation_key(sale.store_id, op_key)
            if existing_mvs:
                return StockCommitmentResult(
                    outcome="already_deducted",
                    movements_created=0,
                    total_units_deducted=0,
                    reason="Sale deduction movements already exist in inventory ledger.",
                )

        # 2. Primary path: consume this attempt's active FEFO reservations
        active_reservations = self._pay_repo.get_active_reservations_for_attempt(
            attempt.id,
            for_update=True,
        )
        reserved_qty_by_item: dict[uuid.UUID, int] = {}
        for res in active_reservations:
            reserved_qty_by_item[res.sale_item_id] = (
                reserved_qty_by_item.get(res.sale_item_id, 0) + res.reserved_quantity
            )

        reservations_complete = bool(active_reservations) and all(
            reserved_qty_by_item.get(item.id, 0) == item.quantity for item in direct_items
        )

        if reservations_complete:
            primary_slices: list[
                tuple[uuid.UUID, InventoryBatch, int, StockReservation | None]
            ] = []
            batches_ok = True
            for res in active_reservations:
                batch = self._inv_repo.get_batch_by_id(res.batch_id, for_update=True)
                if batch is None:
                    batches_ok = False
                    break
                primary_slices.append((res.sale_item_id, batch, res.reserved_quantity, res))

            if batches_ok:
                ok, mv_count, units = self._deduct_slices_atomically(
                    sale=sale,
                    attempt=attempt,
                    slices=primary_slices,
                    actor_id=actor_id,
                )
                if ok:
                    return StockCommitmentResult(
                        outcome="deducted",
                        movements_created=mv_count,
                        total_units_deducted=units,
                    )

        # 3. Late verified success or stale-reservation fallback:
        # Release any stale active reservations on this attempt so fresh FEFO allocation sees
        # accurate unreserved availability, then try fresh FEFO reallocation across all items.
        if active_reservations:
            self.release_attempt_reservations(
                attempt.id,
                reason="superseded_by_late_settlement_reallocation",
            )

        effective_date = as_of_date or get_business_today(self._resolve_store_tz(sale.store_id))
        planned, shortages = self._plan_unreserved_fefo_slices(
            sale=sale,
            as_of_date=effective_date,
            for_update=True,
        )
        if not shortages and planned:
            fallback_slices: list[
                tuple[uuid.UUID, InventoryBatch, int, StockReservation | None]
            ] = [(sale_item_id, batch, qty, None) for sale_item_id, batch, qty in planned]
            ok, mv_count, units = self._deduct_slices_atomically(
                sale=sale,
                attempt=attempt,
                slices=fallback_slices,
                actor_id=actor_id,
            )
            if ok:
                return StockCommitmentResult(
                    outcome="deducted_via_late_reallocation",
                    movements_created=mv_count,
                    total_units_deducted=units,
                    reason="Verified late settlement fulfilled via fresh FEFO reallocation.",
                )

        # 4. Shortage after late verified payment: NEVER reject verified funds, NEVER go negative.
        return StockCommitmentResult(
            outcome="manual_stock_reconciliation_required",
            movements_created=0,
            total_units_deducted=0,
            reason=(
                "Pembayaran QRIS terverifikasi terlambat setelah reservasi dilepas, dan stok "
                "FEFO tersedia saat ini tidak mencukupi. Diperlukan rekonsiliasi stok manual."
            ),
        )
