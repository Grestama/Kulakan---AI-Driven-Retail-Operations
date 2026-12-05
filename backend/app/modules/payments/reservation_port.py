"""Lightweight SQLAlchemy implementation of Phase 8's StockReservationPort (zero POS imports)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.stock_reservation import StockReservation


class DatabaseStockReservationPort:
    """Phase 9 live implementation of Phase 8's ``StockReservationPort`` protocol."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @property
    def policy_status(self) -> str:
        return "active_phase_9_fefo_reservations"

    def get_reserved_quantity(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> int:
        stmt = select(func.coalesce(func.sum(StockReservation.reserved_quantity), 0)).where(
            StockReservation.store_id == store_id,
            StockReservation.product_id == product_id,
            StockReservation.status == "active",
        )
        return int(self._session.scalar(stmt) or 0)
