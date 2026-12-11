"""End-of-Day Stock Count (Opname) Service with Disjoint Ledger Decomposition (Phase 6 §K)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.kitchen_tracking import StockCountItem, StockCountSession
from app.db.models.stock_movement import StockMovement
from app.modules.audit.service import AuditService
from app.modules.inventory.exceptions import IdempotencyConflictError, InsufficientStockError
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    get_business_today,
    resolve_timezone,
)
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import BatchStatus, StockMovementType
from app.modules.kitchen.schemas import (
    ApproveStockCountSessionRequest,
    CancelStockCountSessionRequest,
    CreateStockCountSessionRequest,
    StockCountItemResponse,
    StockCountSessionListResponse,
    StockCountSessionResponse,
    StockCountStatus,
    UpdateStockCountItemsRequest,
)
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)

_PURCHASE_RECEIPT_REF_TYPES = frozenset(
    {"purchase_receipt", "consignment_receipt", "consignment_shipment"}
)
_SALES_MOVEMENT_TYPES = frozenset(
    {StockMovementType.SALE_DEDUCTION.value, StockMovementType.RECIPE_CONSUMPTION.value}
)
_WASTE_MOVEMENT_TYPES = frozenset(
    {
        StockMovementType.KITCHEN_WASTE.value,
        StockMovementType.DAMAGED.value,
        StockMovementType.EXPIRED.value,
    }
)


def _generate_count_number() -> str:
    return f"OPN-{datetime.now(UTC):%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


class StockCountService:
    """Computes theoretical ledger closing stock and applies approved physical variances."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._inv_repo = InventoryRepository(session)
        self._audit = AuditService(session)

    def _get_session_model(self, session_id: uuid.UUID) -> StockCountSession | None:
        stmt = (
            select(StockCountSession)
            .options(selectinload(StockCountSession.items))
            .where(StockCountSession.id == session_id)
        )
        return self._session.scalars(stmt).first()

    def _serialize(
        self,
        sess: StockCountSession,
        *,
        idempotent_replay: bool = False,
    ) -> StockCountSessionResponse:
        counted = sum(1 for it in sess.items if it.physical_closing_stock is not None)
        var_items = sum(
            1 for it in sess.items if it.variance_quantity is not None and it.variance_quantity != 0
        )
        net_var = sum(it.variance_quantity or 0 for it in sess.items)
        return StockCountSessionResponse(
            id=sess.id,
            store_id=sess.store_id,
            count_number=sess.count_number,
            count_date=sess.count_date,
            period_start_utc=ensure_utc(sess.period_start_utc),
            period_end_utc=ensure_utc(sess.period_end_utc),
            status=StockCountStatus(sess.status),
            notes=sess.notes,
            idempotency_key=sess.idempotency_key,
            idempotent_replay=idempotent_replay,
            total_items=len(sess.items),
            counted_items_count=counted,
            variance_items_count=var_items,
            net_variance_quantity=net_var,
            created_by=sess.created_by,
            approved_by=sess.approved_by,
            cancelled_by=sess.cancelled_by,
            approved_at=ensure_utc(sess.approved_at) if sess.approved_at is not None else None,
            cancelled_at=ensure_utc(sess.cancelled_at) if sess.cancelled_at is not None else None,
            items=[
                StockCountItemResponse(
                    id=it.id,
                    session_id=it.session_id,
                    product_id=it.product_id,
                    batch_id=it.batch_id,
                    product_name_snapshot=it.product_name_snapshot,
                    batch_code_snapshot=it.batch_code_snapshot,
                    unit_snapshot=it.unit_snapshot,
                    opening_stock=it.opening_stock,
                    purchase_receipt_in=it.purchase_receipt_in,
                    adjustment_in=it.adjustment_in,
                    sales_consumption_out=it.sales_consumption_out,
                    waste_out=it.waste_out,
                    other_out=it.other_out,
                    theoretical_closing_stock=it.theoretical_closing_stock,
                    system_current_stock=it.system_current_stock,
                    physical_closing_stock=it.physical_closing_stock,
                    variance_quantity=it.variance_quantity,
                    variance_reason=it.variance_reason,
                    adjustment_movement_id=it.adjustment_movement_id,
                )
                for it in sess.items
            ],
            created_at=ensure_utc(sess.created_at),
            updated_at=ensure_utc(sess.updated_at),
        )

    def create_session(
        self,
        actor: AuthContext,
        payload: CreateStockCountSessionRequest,
    ) -> StockCountSessionResponse:
        """Start an EOD Stock Opname session decomposing ledger movements without mutating stock."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to create stock count sessions.")
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)

        cleaned_idem: str | None = None
        if payload.idempotency_key is not None:
            cleaned_idem = payload.idempotency_key.strip()
            if not cleaned_idem:
                raise ValidationAppError("idempotency_key cannot be blank whitespace.")
            existing = self._session.scalars(
                select(StockCountSession)
                .options(selectinload(StockCountSession.items))
                .where(
                    StockCountSession.store_id == store_id,
                    StockCountSession.idempotency_key == cleaned_idem,
                )
            ).first()
            if existing is not None:
                return self._serialize(existing, idempotent_replay=True)

        store = self._inv_repo.get_store_by_id(store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        tz = resolve_timezone(tz_name)
        target_date = payload.count_date or get_business_today(tz_name)
        period_start_utc = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(UTC)
        period_end_utc = datetime.combine(
            target_date + timedelta(days=1), time.min, tzinfo=tz
        ).astimezone(UTC)

        # Fetch candidate batches
        batch_filters = [InventoryBatch.store_id == store_id]
        if payload.batch_ids:
            batch_filters.append(InventoryBatch.id.in_(payload.batch_ids))
        elif payload.product_ids:
            batch_filters.append(InventoryBatch.product_id.in_(payload.product_ids))
        if not payload.include_zero_stock and not payload.batch_ids:
            # Include batches with stock OR activity on target_date
            active_in_period = (
                select(StockMovement.batch_id)
                .where(
                    StockMovement.store_id == store_id,
                    StockMovement.created_at >= period_start_utc,
                    StockMovement.created_at < period_end_utc,
                )
                .distinct()
            )
            batch_filters.append(
                or_(
                    InventoryBatch.remaining_quantity > 0,
                    InventoryBatch.id.in_(active_in_period),
                )
            )

        batches = list(
            self._session.scalars(
                select(InventoryBatch)
                .where(*batch_filters)
                .order_by(
                    InventoryBatch.product_name_snapshot.asc(),
                    InventoryBatch.batch_code.asc(),
                )
            ).all()
        )
        if not batches:
            raise ValidationAppError(
                "Tidak ada batch inventaris yang sesuai untuk sesi stock opname ini."
            )

        batch_ids = [b.id for b in batches]
        movements = list(
            self._session.scalars(
                select(StockMovement)
                .where(
                    StockMovement.store_id == store_id,
                    StockMovement.batch_id.in_(batch_ids),
                    StockMovement.created_at < period_end_utc,
                )
                .order_by(StockMovement.created_at.asc(), StockMovement.id.asc())
            ).all()
        )
        mvs_by_batch: dict[uuid.UUID, list[StockMovement]] = {}
        for mv in movements:
            mvs_by_batch.setdefault(mv.batch_id, []).append(mv)

        notes = (
            clean_display_text(payload.notes, field_name="Catatan opname", max_length=500)
            if payload.notes and payload.notes.strip()
            else None
        )
        session_row = StockCountSession(
            store_id=store_id,
            count_number=_generate_count_number(),
            count_date=target_date,
            period_start_utc=period_start_utc,
            period_end_utc=period_end_utc,
            status=StockCountStatus.DRAFT.value,
            notes=notes,
            idempotency_key=cleaned_idem,
            created_by=actor.user_id,
        )
        self._session.add(session_row)
        self._session.flush()

        for b in batches:
            opening = 0
            purchase_in = 0
            adj_in = 0
            sales_out = 0
            waste_out = 0
            other_out = 0
            for mv in mvs_by_batch.get(b.id, []):
                created_ts = ensure_utc(mv.created_at)
                if created_ts < period_start_utc:
                    opening += mv.quantity_change
                else:
                    if mv.quantity_change > 0:
                        if (
                            mv.movement_type == StockMovementType.STOCK_IN.value
                            and mv.reference_type in _PURCHASE_RECEIPT_REF_TYPES
                        ):
                            purchase_in += mv.quantity_change
                        else:
                            adj_in += mv.quantity_change
                    else:
                        abs_q = abs(mv.quantity_change)
                        if mv.movement_type in _SALES_MOVEMENT_TYPES:
                            sales_out += abs_q
                        elif mv.movement_type in _WASTE_MOVEMENT_TYPES:
                            waste_out += abs_q
                        else:
                            other_out += abs_q

            theoretical = opening + purchase_in + adj_in - sales_out - waste_out - other_out
            self._session.add(
                StockCountItem(
                    store_id=store_id,
                    session_id=session_row.id,
                    product_id=b.product_id,
                    batch_id=b.id,
                    product_name_snapshot=b.product_name_snapshot,
                    batch_code_snapshot=b.batch_code,
                    unit_snapshot=b.unit_snapshot,
                    opening_stock=opening,
                    purchase_receipt_in=purchase_in,
                    adjustment_in=adj_in,
                    sales_consumption_out=sales_out,
                    waste_out=waste_out,
                    other_out=other_out,
                    theoretical_closing_stock=theoretical,
                    system_current_stock=b.remaining_quantity,
                )
            )

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="stock_count.session_created",
            entity_type="stock_count_session",
            entity_id=session_row.id,
            metadata={
                "count_number": session_row.count_number,
                "count_date": target_date.isoformat(),
                "item_count": len(batches),
            },
        )
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise IdempotencyConflictError("Duplikat sesi stock opname terdeteksi.") from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.expire_all()
        loaded = self._get_session_model(session_row.id)
        assert loaded is not None
        return self._serialize(loaded)

    def update_session_items(
        self,
        actor: AuthContext,
        session_id: uuid.UUID,
        payload: UpdateStockCountItemsRequest,
    ) -> StockCountSessionResponse:
        """Record physical counts and variance reasons WITHOUT mutating live inventory."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to update stock count items.")
        sess = self._get_session_model(session_id)
        if sess is None:
            raise NotFoundError("Sesi stock opname tidak ditemukan.")
        assert_same_store(actor, sess.store_id)

        if sess.status not in {
            StockCountStatus.DRAFT.value,
            StockCountStatus.AWAITING_APPROVAL.value,
        }:
            raise ConflictError(f"Sesi berstatus '{sess.status}' tidak dapat diubah lagi.")

        items_by_id = {it.id: it for it in sess.items}
        for row in payload.items:
            target = items_by_id.get(row.item_id)
            if target is None:
                raise NotFoundError(f"Baris opname '{row.item_id}' tidak ditemukan pada sesi ini.")
            variance = row.physical_closing_stock - target.theoretical_closing_stock
            cleaned_reason: str | None = None
            if row.variance_reason is not None and row.variance_reason.strip():
                cleaned_reason = clean_display_text(
                    row.variance_reason, field_name="Alasan selisih", max_length=500
                )
            target.physical_closing_stock = row.physical_closing_stock
            target.variance_quantity = variance
            target.variance_reason = cleaned_reason

        if all(it.physical_closing_stock is not None for it in sess.items):
            sess.status = StockCountStatus.AWAITING_APPROVAL.value

        self._audit.record_event(
            store_id=sess.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="stock_count.items_counted",
            entity_type="stock_count_session",
            entity_id=sess.id,
            metadata={"updated_count": len(payload.items), "status": sess.status},
        )
        self._session.commit()
        self._audit.emit_committed_events()
        self._session.expire_all()
        loaded = self._get_session_model(sess.id)
        assert loaded is not None
        return self._serialize(loaded)

    def approve_session(
        self,
        actor: AuthContext,
        session_id: uuid.UUID,
        payload: ApproveStockCountSessionRequest | None = None,
    ) -> StockCountSessionResponse:
        """Approve physical counts and atomically write append-only stock_opname movements."""
        if not (
            actor.has_permission(Permission.INVENTORY_MANAGE)
            and actor.has_permission(Permission.STOCK_OPNAME_APPROVE)
        ):
            raise ForbiddenError(
                "Persetujuan akhir stock opname memerlukan izin Pemilik Toko."
            )
        sess = self._get_session_model(session_id)
        if sess is None:
            raise NotFoundError("Sesi stock opname tidak ditemukan.")
        assert_same_store(actor, sess.store_id)

        if sess.status == StockCountStatus.APPROVED.value:
            return self._serialize(sess, idempotent_replay=True)
        if sess.status == StockCountStatus.CANCELLED.value:
            raise ConflictError("Sesi stock opname yang sudah dibatalkan tidak dapat disetujui.")

        ack_drift = payload.acknowledge_stock_drift if payload is not None else False
        if payload is not None and payload.notes and payload.notes.strip():
            sess.notes = clean_display_text(
                payload.notes, field_name="Catatan persetujuan", max_length=500
            )

        for it in sess.items:
            if it.physical_closing_stock is None:
                raise ValidationAppError(
                    f"Item '{it.product_name_snapshot}' belum memiliki jumlah stok fisik."
                )
            if (it.variance_quantity or 0) != 0 and (
                it.variance_reason is None or len(it.variance_reason.strip()) < 3
            ):
                raise ValidationAppError(
                    f"Alasan selisih (minimal 3 karakter) wajib diisi untuk "
                    f"'{it.product_name_snapshot}'."
                )

        now = datetime.now(UTC)
        adjustments_applied = 0
        for it in sess.items:
            if it.batch_id is None or it.adjustment_movement_id is not None:
                continue
            assert it.physical_closing_stock is not None
            batch = self._inv_repo.get_batch_by_id(it.batch_id, for_update=True)
            if batch is None:
                raise ConflictError(f"Batch '{it.batch_code_snapshot}' tidak ditemukan.")
            if not ack_drift and batch.remaining_quantity != it.system_current_stock:
                raise ConflictError(
                    f"Stok batch {batch.batch_code} telah berubah selama proses hitung "
                    f"(sebelumnya {it.system_current_stock}, kini {batch.remaining_quantity}). "
                    "Konfirmasi dengan acknowledge_stock_drift=true bila tetap ingin menyesuaikan."
                )

            qty_before = batch.remaining_quantity
            qty_after = it.physical_closing_stock
            delta = qty_after - qty_before
            if delta == 0:
                continue

            new_status = batch.status
            if qty_after == 0:
                if batch.status not in {BatchStatus.EXPIRED.value, BatchStatus.QUARANTINED.value}:
                    new_status = BatchStatus.DEPLETED.value
            elif batch.status == BatchStatus.DEPLETED.value:
                new_status = (
                    BatchStatus.PENDING_INSPECTION.value
                    if batch.requires_expiry_inspection
                    else BatchStatus.ACTIVE.value
                )

            upd = (
                update(InventoryBatch)
                .where(
                    InventoryBatch.id == batch.id,
                    InventoryBatch.remaining_quantity == qty_before,
                )
                .values(
                    remaining_quantity=qty_after,
                    status=new_status,
                    updated_by=actor.user_id,
                )
            )
            res = self._session.execute(upd)
            if res.rowcount != 1:
                self._session.rollback()
                raise InsufficientStockError(
                    f"Stok batch {batch.batch_code} berubah bersamaan; silakan coba lagi."
                )
            batch.remaining_quantity = qty_after
            batch.status = new_status
            batch.updated_by = actor.user_id

            mv = StockMovement(
                store_id=sess.store_id,
                batch_id=batch.id,
                product_id=batch.product_id,
                supplier_id=batch.supplier_id,
                movement_type=StockMovementType.STOCK_OPNAME.value,
                quantity_change=delta,
                quantity_before=qty_before,
                quantity_after=qty_after,
                unit_snapshot=batch.unit_snapshot,
                reference_type="stock_count",
                reference_id=str(sess.id),
                reason="stock_opname_approved",
                description=(
                    f"Stock opname {sess.count_number}: {it.variance_reason or 'Penyesuaian'}"
                )[:500],
                actor_id=actor.user_id,
                operation_key=f"opname:{sess.id}",
                idempotency_key=f"opname:{sess.id}:item:{it.id}",
            )
            self._session.add(mv)
            self._session.flush()
            it.adjustment_movement_id = mv.id
            adjustments_applied += 1

        sess.status = StockCountStatus.APPROVED.value
        sess.approved_by = actor.user_id
        sess.approved_at = now

        self._audit.record_event(
            store_id=sess.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="stock_count.approved",
            entity_type="stock_count_session",
            entity_id=sess.id,
            metadata={
                "count_number": sess.count_number,
                "adjustments_applied": adjustments_applied,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.expire_all()
        loaded = self._get_session_model(sess.id)
        assert loaded is not None
        return self._serialize(loaded)

    def cancel_session(
        self,
        actor: AuthContext,
        session_id: uuid.UUID,
        payload: CancelStockCountSessionRequest,
    ) -> StockCountSessionResponse:
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to cancel stock count sessions.")
        sess = self._get_session_model(session_id)
        if sess is None:
            raise NotFoundError("Sesi stock opname tidak ditemukan.")
        assert_same_store(actor, sess.store_id)

        if sess.status == StockCountStatus.APPROVED.value:
            raise ConflictError("Sesi opname yang sudah disetujui tidak dapat dibatalkan.")
        if sess.status == StockCountStatus.CANCELLED.value:
            return self._serialize(sess, idempotent_replay=True)

        reason = clean_display_text(payload.reason, field_name="Alasan pembatalan", max_length=500)
        sess.status = StockCountStatus.CANCELLED.value
        sess.cancelled_by = actor.user_id
        sess.cancelled_at = datetime.now(UTC)
        sess.notes = reason

        self._audit.record_event(
            store_id=sess.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="stock_count.cancelled",
            entity_type="stock_count_session",
            entity_id=sess.id,
            metadata={"reason": reason},
        )
        self._session.commit()
        self._audit.emit_committed_events()
        self._session.expire_all()
        loaded = self._get_session_model(sess.id)
        assert loaded is not None
        return self._serialize(loaded)

    def get_session(self, actor: AuthContext, session_id: uuid.UUID) -> StockCountSessionResponse:
        if not actor.has_permission(Permission.INVENTORY_READ):
            raise ForbiddenError("Insufficient permissions to view stock count sessions.")
        sess = self._get_session_model(session_id)
        if sess is None:
            raise NotFoundError("Sesi stock opname tidak ditemukan.")
        assert_same_store(actor, sess.store_id)
        return self._serialize(sess)

    def list_sessions(
        self,
        actor: AuthContext,
        *,
        status: StockCountStatus | None = None,
        store_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> StockCountSessionListResponse:
        if not actor.has_permission(Permission.INVENTORY_READ):
            raise ForbiddenError("Insufficient permissions to list stock count sessions.")
        scoped_store = assert_store_parameter_matches_scope(actor, store_id)
        filters = [StockCountSession.store_id == scoped_store]
        if status is not None:
            filters.append(StockCountSession.status == status.value)

        total = int(
            self._session.scalar(
                select(func.count()).select_from(StockCountSession).where(*filters)
            )
            or 0
        )
        rows = list(
            self._session.scalars(
                select(StockCountSession)
                .options(selectinload(StockCountSession.items))
                .where(*filters)
                .order_by(StockCountSession.count_date.desc(), StockCountSession.created_at.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return StockCountSessionListResponse(
            items=[self._serialize(s) for s in rows],
            total=total,
            offset=offset,
            limit=limit,
        )
