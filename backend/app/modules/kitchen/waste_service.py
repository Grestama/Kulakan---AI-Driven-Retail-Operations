"""Kitchen Waste Tracking Service (Phase 6 Section J)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.kitchen_tracking import KitchenWasteRecord
from app.db.models.product import Product
from app.db.models.stock_movement import StockMovement
from app.modules.audit.service import AuditService
from app.modules.inventory.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidInventoryDataError,
    InventoryBatchNotFoundError,
)
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    resolve_timezone,
    to_business_date,
)
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import BatchStatus, StockMovementType
from app.modules.inventory.units import convert_to_base_unit
from app.modules.kitchen.schemas import (
    KitchenWasteListResponse,
    KitchenWasteResponse,
    RecordWasteRequest,
    ResolveWasteBatchRequest,
    WasteAllocationStatus,
    WasteBatchBucket,
    WasteCategory,
    WasteCategoryBucket,
    WasteDailyBucket,
    WasteIngredientBucket,
    WasteSummaryResponse,
)
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ConflictError, ForbiddenError, NotFoundError

_COST_BASIS_NOTE = (
    "Nilai estimasi kerugian bahan terbuang dihitung strictly dari harga beli/modal batch "
    "(unit_cost) terkait, bukan harga jual menu."
)


class KitchenWasteService:
    """Records & tracks kitchen waste separated cleanly from recipe sales consumption."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._inv_repo = InventoryRepository(session)
        self._audit = AuditService(session)

    def _serialize(
        self,
        row: KitchenWasteRecord,
        *,
        idempotent_replay: bool = False,
    ) -> KitchenWasteResponse:
        if row.allocation_status == WasteAllocationStatus.UNIDENTIFIED_ALLOCATION.value:
            cost_note = (
                "Batch asal belum diidentifikasi; estimasi nilai biaya menunggu penentuan batch."
            )
        elif row.estimated_cost_value is None:
            cost_note = "Biaya modal batch (unit_cost) belum tercatat pada batch terkait."
        else:
            cost_note = _COST_BASIS_NOTE
        return KitchenWasteResponse(
            id=row.id,
            store_id=row.store_id,
            ingredient_product_id=row.ingredient_product_id,
            ingredient_name_snapshot=row.ingredient_name_snapshot,
            batch_id=row.batch_id,
            batch_code_snapshot=row.batch_code_snapshot,
            allocation_status=WasteAllocationStatus(row.allocation_status),
            quantity_input=Decimal(row.quantity_input),
            unit_input=row.unit_input,
            pack_size=Decimal(row.pack_size) if row.pack_size is not None else None,
            conversion_factor=Decimal(row.conversion_factor),
            quantity_base=row.quantity_base,
            base_unit=row.base_unit,
            waste_category=WasteCategory(row.waste_category),
            reason=row.reason,
            unit_cost_snapshot=Decimal(row.unit_cost_snapshot)
            if row.unit_cost_snapshot is not None
            else None,
            estimated_cost_value=Decimal(row.estimated_cost_value)
            if row.estimated_cost_value is not None
            else None,
            cost_valuation_note=cost_note,
            movement_id=row.movement_id,
            idempotency_key=row.idempotency_key,
            idempotent_replay=idempotent_replay,
            recorded_at=ensure_utc(row.recorded_at),
            recorded_by=row.recorded_by,
            resolved_by=row.resolved_by,
            resolved_at=ensure_utc(row.resolved_at) if row.resolved_at is not None else None,
            created_at=ensure_utc(row.created_at),
            updated_at=ensure_utc(row.updated_at),
        )

    def _deduct_batch_for_waste_in_tx(
        self,
        *,
        store_id: uuid.UUID,
        actor_id: uuid.UUID,
        batch: InventoryBatch,
        qty_base: int,
        waste_id: uuid.UUID,
        waste_category: WasteCategory,
        reason: str,
        idem_suffix: str,
    ) -> tuple[StockMovement, Decimal | None, Decimal | None]:
        if batch.store_id != store_id:
            raise ForbiddenError("Batch belongs to another store.")
        if batch.remaining_quantity < qty_base:
            raise InsufficientStockError(
                f"Stok batch {batch.batch_code} tersisa {batch.remaining_quantity} "
                f"{batch.unit_snapshot}, tidak mencukupi untuk mencatat waste {qty_base}."
            )

        qty_before = batch.remaining_quantity
        qty_after = qty_before - qty_base
        new_status = batch.status
        if qty_after == 0:
            if waste_category == WasteCategory.EXPIRED or batch.status == BatchStatus.EXPIRED.value:
                new_status = BatchStatus.EXPIRED.value
            elif batch.status != BatchStatus.QUARANTINED.value:
                new_status = BatchStatus.DEPLETED.value

        upd = (
            update(InventoryBatch)
            .where(
                InventoryBatch.id == batch.id,
                InventoryBatch.remaining_quantity == qty_before,
                InventoryBatch.remaining_quantity >= qty_base,
            )
            .values(
                remaining_quantity=InventoryBatch.remaining_quantity - qty_base,
                status=new_status,
                updated_by=actor_id,
            )
        )
        res = self._session.execute(upd)
        if res.rowcount != 1:
            raise InsufficientStockError(
                "Stok batch berubah bersamaan saat mencatat waste. Silakan coba lagi."
            )
        batch.remaining_quantity = qty_after
        batch.status = new_status
        batch.updated_by = actor_id

        unit_cost = (
            Decimal(batch.unit_cost).quantize(Decimal("0.01"))
            if batch.unit_cost is not None
            else None
        )
        est_cost = (
            (unit_cost * Decimal(qty_base)).quantize(Decimal("0.01"))
            if unit_cost is not None
            else None
        )

        mv = StockMovement(
            store_id=store_id,
            batch_id=batch.id,
            product_id=batch.product_id,
            supplier_id=batch.supplier_id,
            movement_type=StockMovementType.KITCHEN_WASTE.value,
            quantity_change=-qty_base,
            quantity_before=qty_before,
            quantity_after=qty_after,
            unit_snapshot=batch.unit_snapshot,
            reference_type="kitchen_waste",
            reference_id=str(waste_id),
            reason=waste_category.value,
            description=reason,
            actor_id=actor_id,
            operation_key=f"waste-mv:{waste_id}",
            idempotency_key=f"waste-mv:{idem_suffix}",
        )
        self._session.add(mv)
        self._session.flush()
        return mv, unit_cost, est_cost

    def record_waste(
        self,
        actor: AuthContext,
        payload: RecordWasteRequest,
    ) -> KitchenWasteResponse:
        """Record kitchen waste (batch-linked with ledger deduction OR unidentified allocation)."""
        if not actor.has_permission(Permission.WASTE_RECORD):
            raise ForbiddenError("Insufficient permissions to record kitchen waste.")
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)

        cleaned_idem: str | None = None
        if payload.idempotency_key is not None:
            cleaned_idem = payload.idempotency_key.strip()
            if not cleaned_idem:
                raise InvalidInventoryDataError("idempotency_key cannot be blank whitespace.")
            existing = self._session.scalars(
                select(KitchenWasteRecord).where(
                    KitchenWasteRecord.store_id == store_id,
                    KitchenWasteRecord.idempotency_key == cleaned_idem,
                )
            ).first()
            if existing is not None:
                if (
                    existing.ingredient_product_id != payload.ingredient_product_id
                    or existing.batch_id != payload.batch_id
                    or Decimal(existing.quantity_input)
                    != Decimal(payload.quantity).quantize(Decimal("0.001"))
                    or existing.waste_category != payload.waste_category.value
                ):
                    raise IdempotencyConflictError(
                        "idempotency_key telah digunakan untuk catatan waste berbeda."
                    )
                return self._serialize(existing, idempotent_replay=True)

        ingredient = self._session.get(Product, payload.ingredient_product_id)
        if ingredient is None:
            raise NotFoundError("Bahan baku tidak ditemukan di katalog.")
        assert_same_store(actor, ingredient.store_id)

        cleaned_reason = clean_display_text(
            payload.reason, field_name="Alasan waste", max_length=500
        )
        conv = convert_to_base_unit(
            payload.quantity,
            payload.unit,
            ingredient.unit,
            pack_size=payload.pack_size,
        )
        now = datetime.now(UTC)
        rec_at = ensure_utc(payload.recorded_at) if payload.recorded_at is not None else now
        waste_id = uuid.uuid4()

        batch_code: str | None = None
        alloc_status = WasteAllocationStatus.UNIDENTIFIED_ALLOCATION.value
        movement_id: uuid.UUID | None = None
        unit_cost_snap: Decimal | None = None
        est_cost_val: Decimal | None = None

        if payload.batch_id is not None:
            batch = self._inv_repo.get_batch_by_id(payload.batch_id, for_update=True)
            if batch is None:
                raise InventoryBatchNotFoundError("Batch bahan tidak ditemukan.")
            assert_same_store(actor, batch.store_id)
            if batch.product_id != ingredient.id:
                raise InvalidInventoryDataError(
                    "Batch yang dipilih tidak sesuai dengan bahan baku yang tercatat terbuang."
                )
            alloc_status = WasteAllocationStatus.ALLOCATED.value
            batch_code = batch.batch_code
            mv, unit_cost_snap, est_cost_val = self._deduct_batch_for_waste_in_tx(
                store_id=store_id,
                actor_id=actor.user_id,
                batch=batch,
                qty_base=conv.base_quantity,
                waste_id=waste_id,
                waste_category=payload.waste_category,
                reason=cleaned_reason,
                idem_suffix=cleaned_idem or str(waste_id),
            )
            movement_id = mv.id

        record = KitchenWasteRecord(
            id=waste_id,
            store_id=store_id,
            ingredient_product_id=ingredient.id,
            ingredient_name_snapshot=ingredient.name,
            batch_id=payload.batch_id,
            batch_code_snapshot=batch_code,
            allocation_status=alloc_status,
            quantity_input=Decimal(payload.quantity).quantize(Decimal("0.001")),
            unit_input=conv.source_unit,
            pack_size=(
                Decimal(payload.pack_size).quantize(Decimal("0.001"))
                if payload.pack_size is not None
                else None
            ),
            conversion_factor=Decimal(conv.conversion_factor).quantize(Decimal("0.000001")),
            quantity_base=conv.base_quantity,
            base_unit=ingredient.unit,
            waste_category=payload.waste_category.value,
            reason=cleaned_reason,
            unit_cost_snapshot=unit_cost_snap,
            estimated_cost_value=est_cost_val,
            movement_id=movement_id,
            idempotency_key=cleaned_idem,
            recorded_at=rec_at,
            recorded_by=actor.user_id,
            resolved_by=actor.user_id if payload.batch_id is not None else None,
            resolved_at=now if payload.batch_id is not None else None,
        )
        self._session.add(record)

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="kitchen_waste.recorded",
            entity_type="kitchen_waste",
            entity_id=record.id,
            metadata={
                "ingredient_product_id": str(ingredient.id),
                "batch_id": str(payload.batch_id) if payload.batch_id else None,
                "allocation_status": alloc_status,
                "quantity_base": conv.base_quantity,
                "base_unit": ingredient.unit,
                "waste_category": payload.waste_category.value,
                "estimated_cost_value": str(est_cost_val) if est_cost_val is not None else None,
            },
        )
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise IdempotencyConflictError("Duplikat idempotency key pencatatan waste.") from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.expire_all()
        refreshed = self._session.get(KitchenWasteRecord, record.id)
        assert refreshed is not None
        return self._serialize(refreshed)

    def resolve_unidentified_batch(
        self,
        actor: AuthContext,
        waste_id: uuid.UUID,
        payload: ResolveWasteBatchRequest,
    ) -> KitchenWasteResponse:
        """Assign an unidentified_allocation waste record to a concrete batch & deduct ledger."""
        if not actor.has_permission(Permission.WASTE_RECORD):
            raise ForbiddenError("Insufficient permissions to resolve waste batch allocation.")

        record = self._session.get(KitchenWasteRecord, waste_id)
        if record is None:
            raise NotFoundError("Catatan waste tidak ditemukan.")
        assert_same_store(actor, record.store_id)

        if record.allocation_status == WasteAllocationStatus.ALLOCATED.value:
            raise ConflictError("Catatan waste ini sudah terhubung dengan batch.")

        batch = self._inv_repo.get_batch_by_id(payload.batch_id, for_update=True)
        if batch is None:
            raise InventoryBatchNotFoundError("Batch bahan tidak ditemukan.")
        assert_same_store(actor, batch.store_id)
        if batch.product_id != record.ingredient_product_id:
            raise InvalidInventoryDataError(
                "Batch yang dipilih tidak cocok dengan bahan baku catatan waste."
            )

        desc = record.reason
        if payload.note and payload.note.strip():
            clean_note = clean_display_text(
                payload.note, field_name="Catatan resolusi batch", max_length=250
            )
            desc = f"{record.reason} [{clean_note}]"[:500]

        mv, unit_cost_snap, est_cost_val = self._deduct_batch_for_waste_in_tx(
            store_id=record.store_id,
            actor_id=actor.user_id,
            batch=batch,
            qty_base=record.quantity_base,
            waste_id=record.id,
            waste_category=WasteCategory(record.waste_category),
            reason=desc,
            idem_suffix=f"resolve:{record.id}",
        )
        now = datetime.now(UTC)
        record.batch_id = batch.id
        record.batch_code_snapshot = batch.batch_code
        record.allocation_status = WasteAllocationStatus.ALLOCATED.value
        record.unit_cost_snapshot = unit_cost_snap
        record.estimated_cost_value = est_cost_val
        record.movement_id = mv.id
        record.resolved_by = actor.user_id
        record.resolved_at = now

        self._audit.record_event(
            store_id=record.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="kitchen_waste.batch_resolved",
            entity_type="kitchen_waste",
            entity_id=record.id,
            metadata={"batch_id": str(batch.id), "movement_id": str(mv.id)},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.expire_all()
        refreshed = self._session.get(KitchenWasteRecord, record.id)
        assert refreshed is not None
        return self._serialize(refreshed)

    def _period_bounds(
        self,
        store_id: uuid.UUID,
        date_from: date | None,
        date_to: date | None,
    ) -> tuple[str, datetime | None, datetime | None]:
        store = self._inv_repo.get_store_by_id(store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        tz = resolve_timezone(tz_name)
        start_utc = (
            datetime.combine(date_from, time.min, tzinfo=tz).astimezone(UTC)
            if date_from is not None
            else None
        )
        end_excl = (
            datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
            if date_to is not None
            else None
        )
        return tz_name, start_utc, end_excl

    def list_waste(
        self,
        actor: AuthContext,
        *,
        ingredient_product_id: uuid.UUID | None = None,
        waste_category: WasteCategory | None = None,
        allocation_status: WasteAllocationStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        store_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> KitchenWasteListResponse:
        if not actor.has_permission(Permission.INVENTORY_READ):
            raise ForbiddenError("Insufficient permissions to view kitchen waste records.")
        scoped_store = assert_store_parameter_matches_scope(actor, store_id)
        _, start_utc, end_excl = self._period_bounds(scoped_store, date_from, date_to)

        filters = [KitchenWasteRecord.store_id == scoped_store]
        if ingredient_product_id is not None:
            filters.append(KitchenWasteRecord.ingredient_product_id == ingredient_product_id)
        if waste_category is not None:
            filters.append(KitchenWasteRecord.waste_category == waste_category.value)
        if allocation_status is not None:
            filters.append(KitchenWasteRecord.allocation_status == allocation_status.value)
        if start_utc is not None:
            filters.append(KitchenWasteRecord.recorded_at >= start_utc)
        if end_excl is not None:
            filters.append(KitchenWasteRecord.recorded_at < end_excl)

        total = int(
            self._session.scalar(
                select(func.count()).select_from(KitchenWasteRecord).where(*filters)
            )
            or 0
        )
        rows = list(
            self._session.scalars(
                select(KitchenWasteRecord)
                .where(*filters)
                .order_by(KitchenWasteRecord.recorded_at.desc(), KitchenWasteRecord.id.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return KitchenWasteListResponse(
            items=[self._serialize(r) for r in rows],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_waste_summary(
        self,
        actor: AuthContext,
        *,
        ingredient_product_id: uuid.UUID | None = None,
        waste_category: WasteCategory | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        store_id: uuid.UUID | None = None,
    ) -> WasteSummaryResponse:
        if not actor.has_permission(Permission.INVENTORY_READ):
            raise ForbiddenError("Insufficient permissions to view kitchen waste summary.")
        scoped_store = assert_store_parameter_matches_scope(actor, store_id)
        return self.build_summary_for_store(
            store_id=scoped_store,
            ingredient_product_id=ingredient_product_id,
            waste_category=waste_category,
            date_from=date_from,
            date_to=date_to,
        )

    def build_summary_for_store(
        self,
        *,
        store_id: uuid.UUID,
        ingredient_product_id: uuid.UUID | None = None,
        waste_category: WasteCategory | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> WasteSummaryResponse:
        tz_name, start_utc, end_excl = self._period_bounds(store_id, date_from, date_to)
        filters = [KitchenWasteRecord.store_id == store_id]
        if ingredient_product_id is not None:
            filters.append(KitchenWasteRecord.ingredient_product_id == ingredient_product_id)
        if waste_category is not None:
            filters.append(KitchenWasteRecord.waste_category == waste_category.value)
        if start_utc is not None:
            filters.append(KitchenWasteRecord.recorded_at >= start_utc)
        if end_excl is not None:
            filters.append(KitchenWasteRecord.recorded_at < end_excl)

        rows = list(
            self._session.scalars(
                select(KitchenWasteRecord)
                .where(*filters)
                .order_by(KitchenWasteRecord.recorded_at.desc())
            ).all()
        )

        cat_map: dict[WasteCategory, dict[str, object]] = {}
        ing_map: dict[uuid.UUID, dict[str, object]] = {}
        batch_map: dict[uuid.UUID | None, dict[str, object]] = {}
        day_map: dict[date, dict[str, object]] = {}

        allocated_cnt = 0
        unidentified_cnt = 0
        total_cost = Decimal("0.00")
        missing_cost_cnt = 0

        for r in rows:
            cat = WasteCategory(r.waste_category)
            rec_cost = (
                Decimal(r.estimated_cost_value).quantize(Decimal("0.01"))
                if r.estimated_cost_value is not None
                else None
            )
            if r.allocation_status == WasteAllocationStatus.ALLOCATED.value:
                allocated_cnt += 1
            else:
                unidentified_cnt += 1
            if rec_cost is not None:
                total_cost += rec_cost
            else:
                missing_cost_cnt += 1

            c_entry = cat_map.setdefault(
                cat,
                {"count": 0, "qty": 0, "cost": Decimal("0.00"), "has_cost": False},
            )
            c_entry["count"] = int(c_entry["count"]) + 1  # type: ignore[arg-type]
            c_entry["qty"] = int(c_entry["qty"]) + r.quantity_base  # type: ignore[arg-type]
            if rec_cost is not None:
                c_entry["cost"] = Decimal(str(c_entry["cost"])) + rec_cost
                c_entry["has_cost"] = True

            i_entry = ing_map.setdefault(
                r.ingredient_product_id,
                {
                    "name": r.ingredient_name_snapshot,
                    "unit": r.base_unit,
                    "count": 0,
                    "qty": 0,
                    "unid": 0,
                    "cost": Decimal("0.00"),
                    "has_cost": False,
                },
            )
            i_entry["count"] = int(i_entry["count"]) + 1  # type: ignore[arg-type]
            i_entry["qty"] = int(i_entry["qty"]) + r.quantity_base  # type: ignore[arg-type]
            if r.allocation_status == WasteAllocationStatus.UNIDENTIFIED_ALLOCATION.value:
                i_entry["unid"] = int(i_entry["unid"]) + 1  # type: ignore[arg-type]
            if rec_cost is not None:
                i_entry["cost"] = Decimal(str(i_entry["cost"])) + rec_cost
                i_entry["has_cost"] = True

            b_entry = batch_map.setdefault(
                r.batch_id,
                {
                    "code": r.batch_code_snapshot,
                    "ing": r.ingredient_name_snapshot,
                    "unit": r.base_unit,
                    "count": 0,
                    "qty": 0,
                    "cost": Decimal("0.00"),
                    "has_cost": False,
                },
            )
            b_entry["count"] = int(b_entry["count"]) + 1  # type: ignore[arg-type]
            b_entry["qty"] = int(b_entry["qty"]) + r.quantity_base  # type: ignore[arg-type]
            if rec_cost is not None:
                b_entry["cost"] = Decimal(str(b_entry["cost"])) + rec_cost
                b_entry["has_cost"] = True

            biz_day = to_business_date(ensure_utc(r.recorded_at), tz_name)
            d_entry = day_map.setdefault(
                biz_day,
                {"count": 0, "qty": 0, "cost": Decimal("0.00"), "has_cost": False},
            )
            d_entry["count"] = int(d_entry["count"]) + 1  # type: ignore[arg-type]
            d_entry["qty"] = int(d_entry["qty"]) + r.quantity_base  # type: ignore[arg-type]
            if rec_cost is not None:
                d_entry["cost"] = Decimal(str(d_entry["cost"])) + rec_cost
                d_entry["has_cost"] = True

        return WasteSummaryResponse(
            store_id=store_id,
            total_records=len(rows),
            allocated_records_count=allocated_cnt,
            unidentified_records_count=unidentified_cnt,
            total_estimated_cost_value=total_cost.quantize(Decimal("0.01")),
            missing_cost_records_count=missing_cost_cnt,
            cost_basis_note=_COST_BASIS_NOTE,
            by_category=[
                WasteCategoryBucket(
                    waste_category=cat,
                    record_count=int(v["count"]),  # type: ignore[arg-type]
                    total_quantity_base=int(v["qty"]),  # type: ignore[arg-type]
                    total_estimated_cost_value=(
                        Decimal(str(v["cost"])).quantize(Decimal("0.01")) if v["has_cost"] else None
                    ),
                )
                for cat, v in sorted(cat_map.items(), key=lambda x: -int(x[1]["qty"]))  # type: ignore[arg-type]
            ],
            by_ingredient=[
                WasteIngredientBucket(
                    ingredient_product_id=pid,
                    ingredient_name=str(v["name"]),
                    base_unit=str(v["unit"]),
                    record_count=int(v["count"]),  # type: ignore[arg-type]
                    total_quantity_base=int(v["qty"]),  # type: ignore[arg-type]
                    unidentified_records_count=int(v["unid"]),  # type: ignore[arg-type]
                    total_estimated_cost_value=(
                        Decimal(str(v["cost"])).quantize(Decimal("0.01")) if v["has_cost"] else None
                    ),
                )
                for pid, v in sorted(ing_map.items(), key=lambda x: -int(x[1]["qty"]))  # type: ignore[arg-type]
            ],
            by_batch=[
                WasteBatchBucket(
                    batch_id=bid,
                    batch_code=str(v["code"]) if v["code"] is not None else None,
                    ingredient_name=str(v["ing"]),
                    base_unit=str(v["unit"]),
                    record_count=int(v["count"]),  # type: ignore[arg-type]
                    total_quantity_base=int(v["qty"]),  # type: ignore[arg-type]
                    total_estimated_cost_value=(
                        Decimal(str(v["cost"])).quantize(Decimal("0.01")) if v["has_cost"] else None
                    ),
                )
                for bid, v in sorted(batch_map.items(), key=lambda x: -int(x[1]["qty"]))  # type: ignore[arg-type]
            ],
            by_date=[
                WasteDailyBucket(
                    waste_date=day,
                    record_count=int(v["count"]),  # type: ignore[arg-type]
                    total_quantity_base=int(v["qty"]),  # type: ignore[arg-type]
                    total_estimated_cost_value=(
                        Decimal(str(v["cost"])).quantize(Decimal("0.01")) if v["has_cost"] else None
                    ),
                )
                for day, v in sorted(day_map.items(), reverse=True)
            ],
        )
