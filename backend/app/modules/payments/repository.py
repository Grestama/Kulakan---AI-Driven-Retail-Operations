"""SQLAlchemy repository for Phase 9 Payments, Attempts, Webhooks, History & Stock Reservations."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.payment import (
    Payment,
    PaymentAttempt,
    PaymentNotificationEvent,
    PaymentStatusHistory,
)
from app.db.models.sale import Sale
from app.db.models.stock_reservation import StockReservation
from app.db.repositories.base import BaseRepository
from app.modules.payments.enums import ACTIVE_ATTEMPT_STATUSES, StockReservationStatus


class PaymentRepository(BaseRepository[Payment]):
    """Data access layer for payments, gateway attempts, webhook events, and stock reservations."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, Payment)

    @property
    def is_postgresql(self) -> bool:
        """Return True when the active session dialect supports row-level FOR UPDATE."""
        bind = self.session.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def get_sale_with_items(
        self,
        sale_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Sale | None:
        """Fetch a Sale and its line items with optional PostgreSQL row lock."""
        stmt = select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_payment_by_id(
        self,
        payment_id: uuid.UUID,
        *,
        include_attempts: bool = False,
        include_history: bool = False,
        for_update: bool = False,
    ) -> Payment | None:
        """Fetch a Payment by primary key with optional eager loading and row lock."""
        stmt = select(Payment).where(Payment.id == payment_id)
        if include_attempts:
            stmt = stmt.options(
                selectinload(Payment.attempts).selectinload(PaymentAttempt.reservations)
            )
        if include_history:
            stmt = stmt.options(selectinload(Payment.status_histories))
        if include_attempts or include_history or for_update:
            stmt = stmt.execution_options(populate_existing=True)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_payment_by_sale_id(
        self,
        sale_id: uuid.UUID,
        *,
        include_attempts: bool = False,
        include_history: bool = False,
        for_update: bool = False,
    ) -> Payment | None:
        """Fetch the 1-to-1 Payment record associated with a Sale."""
        stmt = select(Payment).where(Payment.sale_id == sale_id)
        if include_attempts:
            stmt = stmt.options(
                selectinload(Payment.attempts).selectinload(PaymentAttempt.reservations)
            )
        if include_history:
            stmt = stmt.options(selectinload(Payment.status_histories))
        if include_attempts or include_history or for_update:
            stmt = stmt.execution_options(populate_existing=True)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_attempt_by_id(
        self,
        attempt_id: uuid.UUID,
        *,
        include_reservations: bool = False,
        for_update: bool = False,
    ) -> PaymentAttempt | None:
        """Fetch a PaymentAttempt by ID."""
        stmt = select(PaymentAttempt).where(PaymentAttempt.id == attempt_id)
        if include_reservations:
            stmt = stmt.options(selectinload(PaymentAttempt.reservations))
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_attempt_by_gateway_order_id(
        self,
        gateway_order_id: str,
        *,
        include_reservations: bool = False,
        for_update: bool = False,
    ) -> PaymentAttempt | None:
        """Fetch a PaymentAttempt by its globally unique Midtrans order_id."""
        stmt = select(PaymentAttempt).where(PaymentAttempt.gateway_order_id == gateway_order_id)
        if include_reservations:
            stmt = stmt.options(selectinload(PaymentAttempt.reservations))
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_attempt_by_idempotency_key(
        self,
        store_id: uuid.UUID,
        idempotency_key: str,
    ) -> PaymentAttempt | None:
        """Fetch an existing PaymentAttempt created with the given store-scoped idempotency key."""
        stmt = (
            select(PaymentAttempt)
            .options(selectinload(PaymentAttempt.reservations))
            .where(
                PaymentAttempt.store_id == store_id,
                PaymentAttempt.idempotency_key == idempotency_key,
            )
        )
        return self.session.scalars(stmt).first()

    def get_active_attempt_for_payment(
        self,
        payment_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> PaymentAttempt | None:
        """Return the currently active attempt (initiating/pending/reconciliation_required)."""
        active_values = [status.value for status in ACTIVE_ATTEMPT_STATUSES]
        stmt = (
            select(PaymentAttempt)
            .options(selectinload(PaymentAttempt.reservations))
            .where(
                PaymentAttempt.payment_id == payment_id,
                PaymentAttempt.status.in_(active_values),
            )
            .order_by(PaymentAttempt.attempt_number.desc())
        )
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def next_attempt_number(self, payment_id: uuid.UUID) -> int:
        """Return max(attempt_number) + 1 so attempt numbers are monotonically increasing."""
        stmt = select(func.max(PaymentAttempt.attempt_number)).where(
            PaymentAttempt.payment_id == payment_id
        )
        current_max = self.session.scalar(stmt)
        return int(current_max or 0) + 1

    def list_attempts_for_payment(self, payment_id: uuid.UUID) -> list[PaymentAttempt]:
        """Return all attempts for a Payment ordered oldest -> newest."""
        stmt = (
            select(PaymentAttempt)
            .options(selectinload(PaymentAttempt.reservations))
            .where(PaymentAttempt.payment_id == payment_id)
            .order_by(PaymentAttempt.attempt_number.asc())
        )
        return list(self.session.scalars(stmt).all())

    def list_status_histories_for_payment(
        self,
        payment_id: uuid.UUID,
    ) -> list[PaymentStatusHistory]:
        """Return the append-only status history for a Payment ordered chronologically."""
        stmt = (
            select(PaymentStatusHistory)
            .where(PaymentStatusHistory.payment_id == payment_id)
            .order_by(PaymentStatusHistory.created_at.asc(), PaymentStatusHistory.id.asc())
        )
        return list(self.session.scalars(stmt).all())

    def get_notification_by_dedup_key(
        self,
        event_dedup_key: str,
    ) -> PaymentNotificationEvent | None:
        """Lookup a previously persisted webhook notification by deterministic dedup key."""
        stmt = select(PaymentNotificationEvent).where(
            PaymentNotificationEvent.event_dedup_key == event_dedup_key
        )
        return self.session.scalars(stmt).first()

    def list_notifications_for_payment(
        self,
        payment_id: uuid.UUID,
    ) -> list[PaymentNotificationEvent]:
        """List persisted webhook events linked to a Payment ordered chronologically."""
        stmt = (
            select(PaymentNotificationEvent)
            .where(PaymentNotificationEvent.payment_id == payment_id)
            .order_by(PaymentNotificationEvent.received_at.asc())
        )
        return list(self.session.scalars(stmt).all())

    def get_active_reservations_for_attempt(
        self,
        payment_attempt_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> list[StockReservation]:
        """Return all active StockReservations held by a specific PaymentAttempt."""
        stmt = (
            select(StockReservation)
            .where(
                StockReservation.payment_attempt_id == payment_attempt_id,
                StockReservation.status == StockReservationStatus.ACTIVE.value,
            )
            .order_by(StockReservation.created_at.asc(), StockReservation.id.asc())
        )
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return list(self.session.scalars(stmt).all())

    def get_active_reserved_quantity_for_product(
        self,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> int:
        """Return total active reserved quantity across all pending payments for a product."""
        stmt = select(func.coalesce(func.sum(StockReservation.reserved_quantity), 0)).where(
            StockReservation.store_id == store_id,
            StockReservation.product_id == product_id,
            StockReservation.status == StockReservationStatus.ACTIVE.value,
        )
        return int(self.session.scalar(stmt) or 0)

    def get_active_reserved_by_batch_ids(
        self,
        batch_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, int]:
        """Batch-aggregate active reserved quantities per InventoryBatch to prevent N+1."""
        if not batch_ids:
            return {}
        stmt = (
            select(
                StockReservation.batch_id,
                func.coalesce(func.sum(StockReservation.reserved_quantity), 0),
            )
            .where(
                StockReservation.batch_id.in_(batch_ids),
                StockReservation.status == StockReservationStatus.ACTIVE.value,
            )
            .group_by(StockReservation.batch_id)
        )
        rows = self.session.execute(stmt).all()
        return {batch_id: int(qty) for batch_id, qty in rows}
