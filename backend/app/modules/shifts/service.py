"""Cashier Shift Management Service enforcing single open shift, cash drawer math & audit."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission, UserRole
from app.core.security.tokens import ensure_utc
from app.db.models.cashier_shift import CashierShift
from app.modules.audit.service import AuditService
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, to_business_date
from app.modules.pos.pricing_service import quantize_money
from app.modules.pos.repository import POSRepository
from app.modules.pos.serializers import to_sale_response
from app.modules.products.validators import clean_display_text
from app.modules.shifts.repository import ShiftRepository
from app.modules.shifts.schemas import (
    CashierShiftDetailResponse,
    CashierShiftListResponse,
    CashierShiftResponse,
    CloseShiftRequest,
    OpenShiftRequest,
)
from app.shared.exceptions.base import ConflictError, ForbiddenError, NotFoundError


def _generate_shift_number(moment: datetime, timezone_name: str) -> str:
    biz_date = to_business_date(moment, timezone_name)
    return f"SHF-{biz_date:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


class ShiftService:
    """Manages cashier shift lifecycle, cash-only physical drawer math, and audit logs."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = ShiftRepository(session)
        self._pos_repo = POSRepository(session)
        self._audit = AuditService(session)

    @staticmethod
    def _require_shift_access(actor: AuthContext) -> None:
        if not actor.has_permission(Permission.SHIFTS_MANAGE):
            raise ForbiddenError("Insufficient permissions to access cashier shifts.")

    @staticmethod
    def _is_cashier_own_scope(actor: AuthContext) -> bool:
        return actor.role == UserRole.CASHIER and not actor.has_permission(Permission.REPORTS_READ)

    def _to_response(self, shift: CashierShift) -> CashierShiftResponse:
        cashier_name = shift.cashier.full_name if shift.cashier is not None else "Kasir"
        opening_cash = quantize_money(Decimal(shift.opening_cash))

        if shift.status == "open":
            cash_sales, qris_sales, paid_cnt, pending_cnt = self._repo.aggregate_shift_sales(
                store_id=shift.store_id,
                shift_id=shift.id,
            )
            expected_cash: Decimal | None = quantize_money(opening_cash + cash_sales)
            actual_cash: Decimal | None = None
            cash_variance: Decimal | None = None
            tx_count = paid_cnt
        else:
            cash_sales = quantize_money(Decimal(shift.cash_sales_total))
            qris_sales = quantize_money(Decimal(shift.qris_sales_total))
            expected_cash = (
                quantize_money(Decimal(shift.expected_cash))
                if shift.expected_cash is not None
                else quantize_money(opening_cash + cash_sales)
            )
            actual_cash = (
                quantize_money(Decimal(shift.actual_cash))
                if shift.actual_cash is not None
                else None
            )
            cash_variance = (
                quantize_money(Decimal(shift.cash_variance))
                if shift.cash_variance is not None
                else None
            )
            tx_count = int(shift.total_transactions_count)
            pending_cnt = 0

        return CashierShiftResponse(
            id=shift.id,
            store_id=shift.store_id,
            cashier_id=shift.cashier_id,
            cashier_name=cashier_name,
            shift_number=shift.shift_number,
            status=shift.status,  # type: ignore[arg-type]
            opened_at=ensure_utc(shift.opened_at),
            closed_at=ensure_utc(shift.closed_at) if shift.closed_at is not None else None,
            opening_cash=opening_cash,
            cash_sales_total=cash_sales,
            qris_sales_total=qris_sales,
            expected_cash=expected_cash,
            actual_cash=actual_cash,
            cash_variance=cash_variance,
            total_transactions_count=tx_count,
            pending_transactions_count=pending_cnt,
            opening_notes=shift.opening_notes,
            closing_notes=shift.closing_notes,
            created_at=ensure_utc(shift.created_at),
            updated_at=ensure_utc(shift.updated_at),
        )

    def get_current_shift(self, actor: AuthContext) -> CashierShiftResponse | None:
        """Return the authenticated actor's currently open shift, or None."""
        self._require_shift_access(actor)
        store_id = assert_store_parameter_matches_scope(actor, None)
        shift = self._repo.get_open_shift_for_cashier(store_id, actor.user_id)
        if shift is None:
            return None
        return self._to_response(shift)

    def open_shift(self, actor: AuthContext, payload: OpenShiftRequest) -> CashierShiftResponse:
        """Open a single active shift for the authenticated cashier/staff."""
        self._require_shift_access(actor)
        store_id = assert_store_parameter_matches_scope(actor, None)

        existing = self._repo.get_open_shift_for_cashier(store_id, actor.user_id)
        if existing is not None:
            raise ConflictError(
                "Anda sudah memiliki shift aktif yang sedang berjalan. "
                "Tutup shift sebelumnya sebelum membuka shift baru."
            )

        store = self._pos_repo.get_store_by_id(store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        now = datetime.now(UTC)
        opening_cash = quantize_money(payload.opening_cash)
        opening_notes = (
            clean_display_text(
                payload.opening_notes,
                field_name="Catatan buka shift",
                max_length=500,
            )
            if payload.opening_notes is not None and payload.opening_notes.strip()
            else None
        )

        shift = CashierShift(
            store_id=store_id,
            cashier_id=actor.user_id,
            shift_number=_generate_shift_number(now, tz_name),
            status="open",
            opened_at=now,
            opening_cash=opening_cash,
            opening_notes=opening_notes,
        )
        self._session.add(shift)
        try:
            self._session.flush()
            self._audit.record_event(
                store_id=store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="shift.opened",
                entity_type="cashier_shift",
                entity_id=shift.id,
                new_value={
                    "shift_number": shift.shift_number,
                    "opening_cash": str(opening_cash),
                },
                metadata={
                    "shift_number": shift.shift_number,
                    "opening_cash": str(opening_cash),
                },
            )
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise ConflictError(
                "Shift aktif untuk akun ini sudah terbuka. Muat ulang status shift Anda."
            ) from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        loaded = self._repo.get_by_id(shift.id)
        assert loaded is not None
        return self._to_response(loaded)

    def close_shift(
        self,
        actor: AuthContext,
        shift_id: uuid.UUID,
        payload: CloseShiftRequest,
    ) -> CashierShiftResponse:
        """Close an open shift and verify cash drawer variance (excluding QRIS)."""
        self._require_shift_access(actor)
        shift = self._repo.get_by_id(shift_id, for_update=True)
        if shift is None:
            raise NotFoundError("Data shift kasir tidak ditemukan.")
        assert_same_store(actor, shift.store_id)

        if shift.cashier_id != actor.user_id:
            raise ForbiddenError("Anda hanya dapat menutup shift milik Anda sendiri.")
        if shift.status == "closed":
            raise ConflictError("Shift ini sudah ditutup dan tidak dapat diubah kembali.")

        cash_sales, qris_sales, paid_cnt, _pending_cnt = self._repo.aggregate_shift_sales(
            store_id=shift.store_id,
            shift_id=shift.id,
        )
        opening_cash = quantize_money(Decimal(shift.opening_cash))
        # QRIS payments are digital/non-cash and MUST NEVER be counted as expected physical cash.
        expected_cash = quantize_money(opening_cash + cash_sales)
        actual_cash = quantize_money(payload.actual_cash)
        cash_variance = quantize_money(actual_cash - expected_cash)
        closing_notes = (
            clean_display_text(
                payload.closing_notes,
                field_name="Catatan tutup shift",
                max_length=500,
            )
            if payload.closing_notes is not None and payload.closing_notes.strip()
            else None
        )

        now = datetime.now(UTC)
        shift.status = "closed"
        shift.closed_at = now
        shift.cash_sales_total = cash_sales
        shift.qris_sales_total = qris_sales
        shift.expected_cash = expected_cash
        shift.actual_cash = actual_cash
        shift.cash_variance = cash_variance
        shift.total_transactions_count = paid_cnt
        shift.closing_notes = closing_notes

        try:
            self._session.flush()
            self._audit.record_event(
                store_id=shift.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="shift.closed",
                entity_type="cashier_shift",
                entity_id=shift.id,
                previous_value={"status": "open"},
                new_value={
                    "status": "closed",
                    "expected_cash": str(expected_cash),
                    "actual_cash": str(actual_cash),
                    "cash_variance": str(cash_variance),
                    "qris_sales_total": str(qris_sales),
                },
                metadata={
                    "shift_number": shift.shift_number,
                    "cash_sales_total": str(cash_sales),
                    "qris_sales_total": str(qris_sales),
                    "expected_cash": str(expected_cash),
                    "actual_cash": str(actual_cash),
                    "cash_variance": str(cash_variance),
                    "total_transactions_count": paid_cnt,
                },
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        loaded = self._repo.get_by_id(shift.id)
        assert loaded is not None
        return self._to_response(loaded)

    def list_shifts(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        cashier_id: uuid.UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> CashierShiftListResponse:
        """List shifts strictly within store scope (Cashier sees own shifts only)."""
        self._require_shift_access(actor)
        store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
        effective_cashier_id = cashier_id
        if self._is_cashier_own_scope(actor):
            if cashier_id is not None and cashier_id != actor.user_id:
                raise ForbiddenError("Kasir hanya dapat melihat riwayat shift miliknya sendiri.")
            effective_cashier_id = actor.user_id

        items, total = self._repo.list_shifts(
            store_id=store_id,
            cashier_id=effective_cashier_id,
            status=status,
            offset=offset,
            limit=limit,
        )
        return CashierShiftListResponse(
            items=[self._to_response(item) for item in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_shift_detail(
        self,
        actor: AuthContext,
        shift_id: uuid.UUID,
    ) -> CashierShiftDetailResponse:
        """Inspect a single shift and its linked sales (Cashier restricted to own shifts)."""
        self._require_shift_access(actor)
        shift = self._repo.get_by_id(shift_id)
        if shift is None:
            raise NotFoundError("Data shift kasir tidak ditemukan.")
        assert_same_store(actor, shift.store_id)
        if self._is_cashier_own_scope(actor) and shift.cashier_id != actor.user_id:
            raise ForbiddenError("Kasir hanya dapat melihat detail shift miliknya sendiri.")

        sales = self._repo.list_shift_sales(store_id=shift.store_id, shift_id=shift.id)
        return CashierShiftDetailResponse(
            shift=self._to_response(shift),
            sales=[to_sale_response(s) for s in sales],
        )
