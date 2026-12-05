"""Unit tests for Subphase 8.1 Sales ORM constraints, lifecycle transitions, and POSRepository."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.password import hash_password
from app.db.models import Base, Product, Sale, SaleItem, Store, User
from app.modules.pos.enums import (
    SaleStatus,
    StockDeductionStatus,
    is_valid_sale_transition,
)
from app.modules.pos.repository import POSRepository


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
def test_sale_lifecycle_state_transitions_enforce_strict_rules() -> None:
    assert is_valid_sale_transition(SaleStatus.DRAFT, SaleStatus.AWAITING_CONFIRMATION)
    assert is_valid_sale_transition(SaleStatus.DRAFT, SaleStatus.AWAITING_PAYMENT)
    assert is_valid_sale_transition(SaleStatus.DRAFT, SaleStatus.CANCELLED)
    assert not is_valid_sale_transition(SaleStatus.DRAFT, SaleStatus.PAID)

    assert is_valid_sale_transition(SaleStatus.AWAITING_CONFIRMATION, SaleStatus.DRAFT)
    assert is_valid_sale_transition(SaleStatus.AWAITING_CONFIRMATION, SaleStatus.AWAITING_PAYMENT)
    assert is_valid_sale_transition(SaleStatus.AWAITING_CONFIRMATION, SaleStatus.CANCELLED)
    assert not is_valid_sale_transition(SaleStatus.AWAITING_CONFIRMATION, SaleStatus.PAID)

    assert is_valid_sale_transition(SaleStatus.AWAITING_PAYMENT, SaleStatus.PAID)
    assert is_valid_sale_transition(SaleStatus.AWAITING_PAYMENT, SaleStatus.FAILED)
    assert is_valid_sale_transition(SaleStatus.AWAITING_PAYMENT, SaleStatus.EXPIRED)
    assert is_valid_sale_transition(SaleStatus.AWAITING_PAYMENT, SaleStatus.CANCELLED)
    assert not is_valid_sale_transition(SaleStatus.AWAITING_PAYMENT, SaleStatus.DRAFT)

    # Strictly terminal states allow no transitions
    for terminal in (SaleStatus.PAID, SaleStatus.CANCELLED):
        for target in SaleStatus:
            assert not is_valid_sale_transition(terminal, target)

    # FR-012 / Phase 9: EXPIRED and FAILED orders may retry payment, cancel, or accept late PAID
    for retryable in (SaleStatus.FAILED, SaleStatus.EXPIRED):
        assert is_valid_sale_transition(retryable, SaleStatus.AWAITING_PAYMENT)
        assert is_valid_sale_transition(retryable, SaleStatus.PAID)
        assert is_valid_sale_transition(retryable, SaleStatus.CANCELLED)
        assert not is_valid_sale_transition(retryable, SaleStatus.DRAFT)
        assert not is_valid_sale_transition(retryable, SaleStatus.AWAITING_CONFIRMATION)


@pytest.mark.unit
def test_sale_and_sale_item_database_invariants_and_repository() -> None:
    engine, session_factory = _create_sqlite_session()
    try:
        with session_factory() as db:
            store = Store(name="Toko Oleh-Oleh Malioboro", status="active")
            db.add(store)
            db.flush()

            cashier = User(
                store_id=store.id,
                email="kasir@toko.id",
                full_name="Kasir Satu",
                password_hash=hash_password("SecurePass123"),
                role="cashier",
                is_active=True,
            )
            product = Product(
                store_id=store.id,
                name="Bakpia Original",
                normalized_name="bakpia original",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("25000.00"),
                status="active",
            )
            db.add_all([cashier, product])
            db.flush()

            # Valid draft sale (transaction_number must be NULL)
            draft = Sale(
                store_id=store.id,
                cashier_id=cashier.id,
                status=SaleStatus.DRAFT.value,
                subtotal=Decimal("50000.00"),
                grand_total=Decimal("50000.00"),
                cart_idempotency_key="cart-key-1",
            )
            db.add(draft)
            db.flush()

            item = SaleItem(
                sale_id=draft.id,
                product_id=product.id,
                line_number=1,
                product_name_snapshot=product.name,
                product_category_snapshot=product.category,
                unit_snapshot=product.unit,
                quantity=2,
                unit_price_snapshot=Decimal("25000.00"),
                subtotal=Decimal("50000.00"),
            )
            db.add(item)
            db.commit()

            repo = POSRepository(db)
            loaded = repo.get_sale_by_id(draft.id, include_items=True, include_relations=True)
            assert loaded is not None
            assert loaded.transaction_number is None
            assert len(loaded.items) == 1
            assert loaded.items[0].subtotal == Decimal("50000.00")
            assert repo.next_line_number(draft.id) == 2
            assert repo.get_sale_by_cart_idempotency_key(store.id, "cart-key-1") is not None

            # Constraint 1: awaiting_payment without transaction_number must fail
            bad_order = Sale(
                store_id=store.id,
                cashier_id=cashier.id,
                status=SaleStatus.AWAITING_PAYMENT.value,
                transaction_number=None,
            )
            db.add(bad_order)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # Constraint 2: stock_deduction_status='deducted' on unpaid order must fail
            bad_deducted = Sale(
                store_id=store.id,
                cashier_id=cashier.id,
                status=SaleStatus.AWAITING_PAYMENT.value,
                transaction_number="KUL-ORD-20261205-AAAA1111",
                stock_deduction_status=StockDeductionStatus.DEDUCTED.value,
            )
            db.add(bad_deducted)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # Constraint 3: status='paid' without paid_at must fail
            bad_paid = Sale(
                store_id=store.id,
                cashier_id=cashier.id,
                status=SaleStatus.PAID.value,
                transaction_number="KUL-ORD-20261205-AAAA2222",
                paid_at=None,
            )
            db.add(bad_paid)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # Valid confirmed order + unique transaction_number constraint
            order_1 = Sale(
                store_id=store.id,
                cashier_id=cashier.id,
                status=SaleStatus.AWAITING_PAYMENT.value,
                transaction_number="KUL-ORD-20261205-UNIQUE01",
                confirmed_by=cashier.id,
                confirmed_at=datetime.now(UTC),
                checkout_idempotency_key="chk-1",
            )
            db.add(order_1)
            db.commit()

            dup_order = Sale(
                store_id=store.id,
                cashier_id=cashier.id,
                status=SaleStatus.AWAITING_PAYMENT.value,
                transaction_number="KUL-ORD-20261205-UNIQUE01",
            )
            db.add(dup_order)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()
    finally:
        engine.dispose()
