"""Database queries for CashierShift lifecycle and shift sales aggregation."""

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.cashier_shift import CashierShift
from app.db.models.sale import Sale


class ShiftRepository:
    """Data-access layer for CashierShift records and linked POS sales."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(
        self,
        shift_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> CashierShift | None:
        stmt = (
            select(CashierShift)
            .options(selectinload(CashierShift.cashier))
            .where(CashierShift.id == shift_id)
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self._session.scalars(stmt).first()

    def get_open_shift_for_cashier(
        self,
        store_id: uuid.UUID,
        cashier_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> CashierShift | None:
        stmt = (
            select(CashierShift)
            .options(selectinload(CashierShift.cashier))
            .where(
                CashierShift.store_id == store_id,
                CashierShift.cashier_id == cashier_id,
                CashierShift.status == "open",
            )
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self._session.scalars(stmt).first()

    def list_shifts(
        self,
        *,
        store_id: uuid.UUID,
        cashier_id: uuid.UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[CashierShift], int]:
        filters = [CashierShift.store_id == store_id]
        if cashier_id is not None:
            filters.append(CashierShift.cashier_id == cashier_id)
        if status is not None:
            filters.append(CashierShift.status == status)

        total = int(
            self._session.scalar(select(func.count(CashierShift.id)).where(*filters)) or 0
        )
        stmt = (
            select(CashierShift)
            .options(selectinload(CashierShift.cashier))
            .where(*filters)
            .order_by(CashierShift.opened_at.desc())
            .offset(offset)
            .limit(limit)
        )
        items = list(self._session.scalars(stmt).all())
        return items, total

    def aggregate_shift_sales(
        self,
        *,
        store_id: uuid.UUID,
        shift_id: uuid.UUID,
    ) -> tuple[Decimal, Decimal, int, int]:
        """Compute (cash_sales_total, qris_sales_total, paid_tx_count, pending_tx_count)."""
        rows = self._session.execute(
            select(
                Sale.status,
                Sale.payment_method,
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
            )
            .where(
                Sale.store_id == store_id,
                Sale.shift_id == shift_id,
                Sale.status.in_(["paid", "awaiting_payment"]),
            )
            .group_by(Sale.status, Sale.payment_method)
        ).all()

        cash_total = Decimal("0.00")
        qris_total = Decimal("0.00")
        paid_count = 0
        pending_count = 0
        for st_val, pm_val, cnt, amt in rows:
            dec_amt = Decimal(str(amt)).quantize(Decimal("0.01"))
            if st_val == "paid":
                paid_count += int(cnt)
                if pm_val == "cash":
                    cash_total += dec_amt
                else:
                    qris_total += dec_amt
            elif st_val == "awaiting_payment":
                pending_count += int(cnt)

        return (
            cash_total.quantize(Decimal("0.01")),
            qris_total.quantize(Decimal("0.01")),
            paid_count,
            pending_count,
        )

    def list_shift_sales(
        self,
        *,
        store_id: uuid.UUID,
        shift_id: uuid.UUID,
    ) -> list[Sale]:
        stmt = (
            select(Sale)
            .options(selectinload(Sale.items))
            .where(
                Sale.store_id == store_id,
                Sale.shift_id == shift_id,
                Sale.status.not_in(["draft", "awaiting_confirmation"]),
            )
            .order_by(Sale.transaction_date.desc())
        )
        return list(self._session.scalars(stmt).all())
