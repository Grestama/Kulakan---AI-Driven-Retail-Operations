"""Unit tests for Subphase 9.1 Payment ORM models, constraints, enums, and PaymentRepository."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.password import hash_password
from app.db.models import (
    Base,
    InventoryBatch,
    Payment,
    PaymentAttempt,
    PaymentNotificationEvent,
    PaymentStatusHistory,
    Product,
    Sale,
    SaleItem,
    StockReservation,
    Store,
    User,
)
from app.modules.payments.enums import (
    NotificationProcessingStatus,
    NotificationVerificationStatus,
    PaymentAttemptStatus,
    PaymentStatus,
    StockReservationStatus,
    is_valid_attempt_transition,
)
from app.modules.payments.repository import PaymentRepository
from app.modules.pos.enums import SaleStatus


def _create_sqlite_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.mark.unit
def test_payment_attempt_transition_matrix() -> None:
    assert is_valid_attempt_transition(
        PaymentAttemptStatus.INITIATING, PaymentAttemptStatus.PENDING
    )
    assert is_valid_attempt_transition(
        PaymentAttemptStatus.INITIATING, PaymentAttemptStatus.RECONCILIATION_REQUIRED
    )
    assert is_valid_attempt_transition(PaymentAttemptStatus.PENDING, PaymentAttemptStatus.PAID)
    assert is_valid_attempt_transition(PaymentAttemptStatus.PENDING, PaymentAttemptStatus.EXPIRED)
    assert is_valid_attempt_transition(
        PaymentAttemptStatus.RECONCILIATION_REQUIRED, PaymentAttemptStatus.PAID
    )
    # Late settlement allowed for expired/failed/cancelled attempts
    assert is_valid_attempt_transition(PaymentAttemptStatus.EXPIRED, PaymentAttemptStatus.PAID)
    assert is_valid_attempt_transition(PaymentAttemptStatus.FAILED, PaymentAttemptStatus.PAID)
    # PAID is strictly terminal — cannot downgrade back to pending/failed/expired
    for target in PaymentAttemptStatus:
        assert not is_valid_attempt_transition(PaymentAttemptStatus.PAID, target)
    assert not is_valid_attempt_transition(
        PaymentAttemptStatus.EXPIRED, PaymentAttemptStatus.PENDING
    )


@pytest.mark.unit
def test_payment_domain_constraints_active_attempt_and_reservations() -> None:
    engine, session_factory = _create_sqlite_session()
    try:
        with session_factory() as db:
            store = Store(name="Toko Kulakan", status="active")
            db.add(store)
            db.flush()

            cashier = User(
                store_id=store.id,
                email="kasir9@toko.id",
                full_name="Kasir Sembilan",
                password_hash=hash_password("SecurePass123"),
                role="cashier",
                is_active=True,
            )
            product = Product(
                store_id=store.id,
                name="Bakpia Keju",
                normalized_name="bakpia keju",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("30000.00"),
                status="active",
            )
            db.add_all([cashier, product])
            db.flush()

            batch = InventoryBatch(
                store_id=store.id,
                product_id=product.id,
                batch_code="B-KEJU-01",
                source_type="store_owned",
                product_name_snapshot=product.name,
                unit_snapshot=product.unit,
                received_at=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
                expiry_date=date(2026, 12, 20),
                expiration_status="known",
                initial_quantity=20,
                remaining_quantity=20,
                status="active",
            )
            sale = Sale(
                store_id=store.id,
                cashier_id=cashier.id,
                transaction_number="KUL-ORD-20261205-PAY00001",
                status=SaleStatus.AWAITING_PAYMENT.value,
                subtotal=Decimal("60000.00"),
                grand_total=Decimal("60000.00"),
                confirmed_by=cashier.id,
                confirmed_at=datetime.now(UTC),
            )
            db.add_all([batch, sale])
            db.flush()

            sale_item = SaleItem(
                sale_id=sale.id,
                product_id=product.id,
                line_number=1,
                product_name_snapshot=product.name,
                product_category_snapshot=product.category,
                unit_snapshot=product.unit,
                quantity=2,
                unit_price_snapshot=Decimal("30000.00"),
                subtotal=Decimal("60000.00"),
            )
            db.add(sale_item)
            db.flush()

            payment = Payment(
                store_id=store.id,
                sale_id=sale.id,
                provider="midtrans",
                payment_method="qris",
                amount=Decimal("60000.00"),
                currency="IDR",
                status=PaymentStatus.PENDING.value,
                created_by=cashier.id,
            )
            db.add(payment)
            db.flush()

            attempt_1 = PaymentAttempt(
                store_id=store.id,
                payment_id=payment.id,
                sale_id=sale.id,
                attempt_number=1,
                amount=Decimal("60000.00"),
                gateway_order_id="KUL-ORD-20261205-PAY00001-P01",
                idempotency_key="idem-pay-1",
                status=PaymentAttemptStatus.PENDING.value,
                created_by=cashier.id,
            )
            db.add(attempt_1)
            db.flush()

            # DB partial unique index blocks a second concurrent active attempt for the same Payment
            attempt_dup_active = PaymentAttempt(
                store_id=store.id,
                payment_id=payment.id,
                sale_id=sale.id,
                attempt_number=2,
                amount=Decimal("60000.00"),
                gateway_order_id="KUL-ORD-20261205-PAY00001-P02",
                idempotency_key="idem-pay-2",
                status=PaymentAttemptStatus.PENDING.value,
                created_by=cashier.id,
            )
            db.add(attempt_dup_active)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # Recreate clean committed baseline
            store = Store(name="Toko Kulakan 2", status="active")
            db.add(store)
            db.flush()
            cashier = User(
                store_id=store.id,
                email="kasir9b@toko.id",
                full_name="Kasir Sembilan B",
                password_hash=hash_password("SecurePass123"),
                role="cashier",
                is_active=True,
            )
            product = Product(
                store_id=store.id,
                name="Bakpia Keju",
                normalized_name="bakpia keju",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("30000.00"),
                status="active",
            )
            db.add_all([cashier, product])
            db.flush()
            batch = InventoryBatch(
                store_id=store.id,
                product_id=product.id,
                batch_code="B-KEJU-02",
                source_type="store_owned",
                product_name_snapshot=product.name,
                unit_snapshot=product.unit,
                received_at=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
                expiry_date=date(2026, 12, 20),
                expiration_status="known",
                initial_quantity=20,
                remaining_quantity=20,
                status="active",
            )
            sale = Sale(
                store_id=store.id,
                cashier_id=cashier.id,
                transaction_number="KUL-ORD-20261205-PAY00002",
                status=SaleStatus.AWAITING_PAYMENT.value,
                subtotal=Decimal("60000.00"),
                grand_total=Decimal("60000.00"),
                confirmed_by=cashier.id,
                confirmed_at=datetime.now(UTC),
            )
            db.add_all([batch, sale])
            db.flush()
            sale_item = SaleItem(
                sale_id=sale.id,
                product_id=product.id,
                line_number=1,
                product_name_snapshot=product.name,
                product_category_snapshot=product.category,
                unit_snapshot=product.unit,
                quantity=2,
                unit_price_snapshot=Decimal("30000.00"),
                subtotal=Decimal("60000.00"),
            )
            db.add(sale_item)
            db.flush()
            payment = Payment(
                store_id=store.id,
                sale_id=sale.id,
                amount=Decimal("60000.00"),
                status=PaymentStatus.PENDING.value,
                created_by=cashier.id,
            )
            db.add(payment)
            db.flush()
            attempt_1 = PaymentAttempt(
                store_id=store.id,
                payment_id=payment.id,
                sale_id=sale.id,
                attempt_number=1,
                amount=Decimal("60000.00"),
                gateway_order_id="KUL-ORD-20261205-PAY00002-P01",
                idempotency_key="idem-ok-1",
                status=PaymentAttemptStatus.EXPIRED.value,
                created_by=cashier.id,
            )
            attempt_2 = PaymentAttempt(
                store_id=store.id,
                payment_id=payment.id,
                sale_id=sale.id,
                attempt_number=2,
                amount=Decimal("60000.00"),
                gateway_order_id="KUL-ORD-20261205-PAY00002-P02",
                idempotency_key="idem-ok-2",
                status=PaymentAttemptStatus.PENDING.value,
                created_by=cashier.id,
            )
            db.add_all([attempt_1, attempt_2])
            db.flush()

            reservation = StockReservation(
                store_id=store.id,
                sale_id=sale.id,
                sale_item_id=sale_item.id,
                payment_attempt_id=attempt_2.id,
                batch_id=batch.id,
                product_id=product.id,
                reserved_quantity=2,
                status=StockReservationStatus.ACTIVE.value,
            )
            notif = PaymentNotificationEvent(
                store_id=store.id,
                payment_id=payment.id,
                payment_attempt_id=attempt_2.id,
                event_dedup_key="midtrans:tx-1:pending:201",
                gateway_order_id=attempt_2.gateway_order_id,
                gateway_transaction_id="tx-1",
                gateway_transaction_status="pending",
                gateway_status_code="201",
                verification_status=NotificationVerificationStatus.VERIFIED.value,
                processing_status=NotificationProcessingStatus.PROCESSED.value,
            )
            history = PaymentStatusHistory(
                store_id=store.id,
                payment_id=payment.id,
                payment_attempt_id=attempt_2.id,
                previous_status=PaymentAttemptStatus.INITIATING.value,
                new_status=PaymentAttemptStatus.PENDING.value,
                gateway_transaction_status="pending",
                source="charge_api",
                actor_id=cashier.id,
            )
            db.add_all([reservation, notif, history])
            db.commit()

            repo = PaymentRepository(db)
            assert repo.next_attempt_number(payment.id) == 3
            active = repo.get_active_attempt_for_payment(payment.id)
            assert active is not None
            assert active.id == attempt_2.id
            assert repo.get_active_reserved_quantity_for_product(store.id, product.id) == 2
            assert repo.get_active_reserved_by_batch_ids([batch.id]) == {batch.id: 2}
            assert repo.get_notification_by_dedup_key("midtrans:tx-1:pending:201") is not None
            assert len(repo.list_attempts_for_payment(payment.id)) == 2
            assert len(repo.list_status_histories_for_payment(payment.id)) == 1
    finally:
        engine.dispose()
