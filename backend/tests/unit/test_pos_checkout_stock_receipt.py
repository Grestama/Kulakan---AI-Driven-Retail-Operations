"""Tests for Subphases 8.4 (FEFO Stock Validation), 8.5 (Checkout/Cancel), and 8.6 (Receipts)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.dependencies import AuthContext
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import (
    AuditLog,
    Base,
    InventoryBatch,
    Product,
    Sale,
    StockMovement,
    Store,
    User,
)
from app.modules.pos.cart_service import CartService
from app.modules.pos.checkout_service import CheckoutService
from app.modules.pos.enums import SaleStatus, StockDeductionStatus
from app.modules.pos.exceptions import (
    InactiveProductSaleError,
    InvalidSaleStateError,
    POSIdempotencyConflictError,
    POSInsufficientStockError,
    PriceChangedConflictError,
    ReceiptNotFinalizedError,
)
from app.modules.pos.payment_contract import (
    VerifiedPaymentSettlement,
    build_sale_item_stock_idempotency_key,
    validate_settlement_preconditions,
)
from app.modules.pos.receipt_service import ReceiptService
from app.modules.pos.schemas import (
    CancelSaleRequest,
    CartItemInput,
    ConfirmCheckoutRequest,
    CreateCartRequest,
)
from app.modules.pos.stock_validation_service import StockValidationService


def _setup_pos_inventory_db():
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
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    today = date(2026, 12, 5)
    with sf() as db:
        store = Store(name="Toko Oleh-Oleh Malioboro", status="active", timezone="Asia/Jakarta")
        db.add(store)
        db.flush()

        cashier = User(
            store_id=store.id,
            email="kasir@malioboro.id",
            full_name="Siti Kasir",
            password_hash=hash_password("SecurePass123"),
            role="cashier",
            is_active=True,
        )
        db.add(cashier)
        db.flush()

        bakpia_ori = Product(
            store_id=store.id,
            name="Bakpia Original",
            normalized_name="bakpia original",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        bakpia_cok = Product(
            store_id=store.id,
            name="Bakpia Cokelat",
            normalized_name="bakpia cokelat",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("28000.00"),
            status="active",
        )
        geplak = Product(
            store_id=store.id,
            name="Geplak",
            normalized_name="geplak",
            category="Oleh-Oleh Manis",
            unit="besek",
            sale_price=Decimal("15000.00"),
            status="active",
        )
        no_stock_prod = Product(
            store_id=store.id,
            name="Yangko Kosong",
            normalized_name="yangko kosong",
            category="Oleh-Oleh Manis",
            unit="kotak",
            sale_price=Decimal("18000.00"),
            status="active",
        )
        db.add_all([bakpia_ori, bakpia_cok, geplak, no_stock_prod])
        db.flush()

        now = datetime.now(UTC)
        # Bakpia Original batches: expired (10), depleted (0), B001 exp +2d (3), B002 exp +5d (5)
        b_expired = InventoryBatch(
            store_id=store.id,
            product_id=bakpia_ori.id,
            batch_code="B-ORI-EXP",
            source_type="store_owned",
            product_name_snapshot=bakpia_ori.name,
            unit_snapshot=bakpia_ori.unit,
            received_at=now - timedelta(days=5),
            initial_quantity=10,
            remaining_quantity=10,
            expiry_date=today - timedelta(days=1),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        b_zero = InventoryBatch(
            store_id=store.id,
            product_id=bakpia_ori.id,
            batch_code="B-ORI-ZERO",
            source_type="store_owned",
            product_name_snapshot=bakpia_ori.name,
            unit_snapshot=bakpia_ori.unit,
            received_at=now - timedelta(days=3),
            initial_quantity=5,
            remaining_quantity=0,
            expiry_date=today + timedelta(days=1),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="depleted",
        )
        b_ori_1 = InventoryBatch(
            store_id=store.id,
            product_id=bakpia_ori.id,
            batch_code="B-ORI-001",
            source_type="store_owned",
            product_name_snapshot=bakpia_ori.name,
            unit_snapshot=bakpia_ori.unit,
            received_at=now - timedelta(days=2),
            initial_quantity=10,
            remaining_quantity=3,
            expiry_date=today + timedelta(days=2),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        b_ori_2 = InventoryBatch(
            store_id=store.id,
            product_id=bakpia_ori.id,
            batch_code="B-ORI-002",
            source_type="store_owned",
            product_name_snapshot=bakpia_ori.name,
            unit_snapshot=bakpia_ori.unit,
            received_at=now - timedelta(days=1),
            initial_quantity=5,
            remaining_quantity=5,
            expiry_date=today + timedelta(days=5),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        b_cok = InventoryBatch(
            store_id=store.id,
            product_id=bakpia_cok.id,
            batch_code="B-COK-001",
            source_type="store_owned",
            product_name_snapshot=bakpia_cok.name,
            unit_snapshot=bakpia_cok.unit,
            received_at=now - timedelta(days=1),
            initial_quantity=4,
            remaining_quantity=4,
            expiry_date=today + timedelta(days=4),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        b_geplak = InventoryBatch(
            store_id=store.id,
            product_id=geplak.id,
            batch_code="B-GEP-001",
            source_type="store_owned",
            product_name_snapshot=geplak.name,
            unit_snapshot=geplak.unit,
            received_at=now - timedelta(days=1),
            initial_quantity=6,
            remaining_quantity=6,
            expiry_date=today + timedelta(days=7),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        db.add_all([b_expired, b_zero, b_ori_1, b_ori_2, b_cok, b_geplak])
        db.commit()

        actor = AuthContext(
            user_id=cashier.id,
            session_id=uuid.uuid4(),
            email=cashier.email,
            full_name=cashier.full_name,
            role=UserRole.CASHIER,
            store_id=store.id,
            is_active=True,
            permissions=get_permissions_for_role(UserRole.CASHIER),
        )
        ids = {
            "store": store.id,
            "bakpia_ori": bakpia_ori.id,
            "bakpia_cok": bakpia_cok.id,
            "geplak": geplak.id,
            "no_stock": no_stock_prod.id,
            "b_ori_1": b_ori_1.id,
            "b_ori_2": b_ori_2.id,
        }
    return engine, sf, actor, ids, today


@pytest.mark.unit
def test_stock_validation_uses_phase6_fefo_without_deducting_stock() -> None:
    engine, sf, actor, ids, today = _setup_pos_inventory_db()
    try:
        with sf() as db:
            cart_svc = CartService(db)
            stock_svc = StockValidationService(db)

            # Request 5 Bakpia Original: spans B-ORI-001 (3) + B-ORI-002 (2), ignores expired & zero
            cart = cart_svc.create_cart(
                actor,
                CreateCartRequest(items=[CartItemInput(product_id=ids["bakpia_ori"], quantity=5)]),
            )
            res = stock_svc.validate_cart_by_id(actor, cart.id, as_of_date=today)
            assert res.is_valid is True
            assert res.stock_deducted is False
            assert res.items[0].total_available_quantity == 8  # 3 + 5 (10 expired excluded!)
            assert [
                (a.batch_code, a.allocated_quantity) for a in res.items[0].planned_allocations
            ] == [
                ("B-ORI-001", 3),
                ("B-ORI-002", 2),
            ]

            # Request 9 Bakpia Original (> 8 allocatable) -> fails cleanly
            cart_over = cart_svc.create_cart(
                actor,
                CreateCartRequest(
                    items=[
                        CartItemInput(product_id=ids["bakpia_ori"], quantity=9),
                        CartItemInput(product_id=ids["geplak"], quantity=1),
                    ]
                ),
            )
            res_over = stock_svc.validate_cart_by_id(actor, cart_over.id, as_of_date=today)
            assert res_over.is_valid is False
            assert res_over.items[0].shortage_quantity == 1

            # Product with zero batches -> fails cleanly
            cart_none = cart_svc.create_cart(
                actor,
                CreateCartRequest(items=[CartItemInput(product_id=ids["no_stock"], quantity=1)]),
            )
            res_none = stock_svc.validate_cart_by_id(actor, cart_none.id, as_of_date=today)
            assert res_none.is_valid is False
            assert res_none.items[0].issue_code == "NO_ALLOCATABLE_STOCK"

            # Verify ZERO stock mutations occurred anywhere
            assert db.get(InventoryBatch, ids["b_ori_1"]).remaining_quantity == 3  # type: ignore[union-attr]
            assert db.get(InventoryBatch, ids["b_ori_2"]).remaining_quantity == 5  # type: ignore[union-attr]
            assert list(db.scalars(select(StockMovement)).all()) == []
    finally:
        engine.dispose()


@pytest.mark.unit
def test_checkout_confirmation_idempotency_price_drift_rollback_cancellation_and_receipts() -> None:
    engine, sf, actor, ids, today = _setup_pos_inventory_db()
    try:
        with sf() as db:
            cart_svc = CartService(db)
            checkout_svc = CheckoutService(db)
            receipt_svc = ReceiptService(db)

            # 1. PRD cart: 2x Bakpia Original (25k), 1x Bakpia Cokelat (28k), 3x Geplak (15k)
            cart = cart_svc.create_cart(
                actor,
                CreateCartRequest(
                    items=[
                        CartItemInput(product_id=ids["bakpia_ori"], quantity=2),
                        CartItemInput(product_id=ids["bakpia_cok"], quantity=1),
                        CartItemInput(product_id=ids["geplak"], quantity=3),
                    ]
                ),
            )
            assert cart.grand_total == Decimal("123000.00")

            # Prepare checkout transitions draft -> awaiting_confirmation (no order ID yet)
            prep = checkout_svc.prepare_checkout(actor, cart.id, as_of_date=today)
            assert prep.is_ready_for_confirmation is True
            assert prep.status == SaleStatus.AWAITING_CONFIRMATION
            assert prep.sale.transaction_number is None

            # Confirm checkout atomically creates order with unique KUL-ORD-* & Awaiting Payment
            order = checkout_svc.confirm_checkout(
                actor,
                cart.id,
                ConfirmCheckoutRequest(
                    idempotency_key="checkout-key-001",
                    expected_grand_total=Decimal("123000.00"),
                ),
                as_of_date=today,
            )
            assert order.status == SaleStatus.AWAITING_PAYMENT
            assert order.transaction_number is not None
            assert order.transaction_number.startswith("KUL-ORD-")
            assert order.grand_total == Decimal("123000.00")
            assert order.stock_deduction_status == StockDeductionStatus.NOT_DEDUCTED
            assert order.paid_at is None

            # Repeated confirm request with SAME idempotency_key returns exact same order (no dup)
            replay = checkout_svc.confirm_checkout(
                actor,
                cart.id,
                ConfirmCheckoutRequest(idempotency_key="checkout-key-001"),
                as_of_date=today,
            )
            assert replay.id == order.id
            assert replay.transaction_number == order.transaction_number
            assert replay.idempotent_replay is True

            # Reusing same checkout idempotency_key on a DIFFERENT cart raises 409 conflict
            cart_2 = cart_svc.create_cart(
                actor,
                CreateCartRequest(items=[CartItemInput(product_id=ids["geplak"], quantity=1)]),
            )
            with pytest.raises(POSIdempotencyConflictError):
                checkout_svc.confirm_checkout(
                    actor,
                    cart_2.id,
                    ConfirmCheckoutRequest(idempotency_key="checkout-key-001"),
                    as_of_date=today,
                )

            # Two concurrent orders for the same product both validate against live remaining_qty
            # because Phase 8 intentionally does not reserve or deduct stock yet
            order_2 = checkout_svc.confirm_checkout(
                actor,
                cart_2.id,
                ConfirmCheckoutRequest(idempotency_key="checkout-key-002"),
                as_of_date=today,
            )
            assert order_2.transaction_number != order.transaction_number
            assert db.get(InventoryBatch, ids["b_ori_1"]).remaining_quantity == 3  # type: ignore[union-attr]
            assert list(db.scalars(select(StockMovement)).all()) == []

            # Receipt Preview works for Awaiting Payment; Final Receipt strictly blocked (409)
            preview = receipt_svc.get_receipt_preview(actor, order.id)
            assert preview.receipt_type == "preview"
            assert preview.is_final_payment_proof is False
            assert preview.grand_total == Decimal("123000.00")
            with pytest.raises(ReceiptNotFinalizedError):
                receipt_svc.get_final_receipt(actor, order.id)

            # Mutating master Product.sale_price after confirmation MUST NOT change order/receipt
            prod_ori = db.get(Product, ids["bakpia_ori"])
            assert prod_ori is not None
            prod_ori.sale_price = Decimal("30000.00")
            db.commit()

            preview_after_price_change = receipt_svc.get_receipt_preview(actor, order.id)
            assert preview_after_price_change.grand_total == Decimal("123000.00")
            assert preview_after_price_change.items[0].unit_price == Decimal("25000.00")

            # Phase 9 Settlement Contract precondition validation + Final Receipt when Paid
            sale_row = db.get(Sale, order.id)
            assert sale_row is not None
            settlement = VerifiedPaymentSettlement(
                sale_id=sale_row.id,
                transaction_number=sale_row.transaction_number or "",
                paid_at=datetime.now(UTC),
                payment_method="qris",
                payment_reference="MIDTRANS-TX-999",
                verified_gross_amount=Decimal("123000.00"),
                gateway_event_id="evt-001",
            )
            validate_settlement_preconditions(sale_row, settlement)
            key = build_sale_item_stock_idempotency_key(
                sale_id=sale_row.id, sale_item_id=sale_row.items[0].id
            )
            assert key == f"sale:{sale_row.id}:item:{sale_row.items[0].id}"

            # Simulate Phase 9 backend-verified payment finalization directly in DB for receipt test
            sale_row.status = SaleStatus.PAID.value
            sale_row.paid_at = settlement.paid_at
            sale_row.payment_method = settlement.payment_method
            sale_row.payment_reference = settlement.payment_reference
            db.commit()

            final_receipt = receipt_svc.get_final_receipt(actor, order.id)
            assert final_receipt.receipt_type == "final"
            assert final_receipt.is_final_payment_proof is True
            assert final_receipt.grand_total == Decimal("123000.00")
            assert final_receipt.payment_reference == "MIDTRANS-TX-999"

            # Paid order CANNOT be cancelled via POS cancel endpoint
            with pytest.raises(InvalidSaleStateError):
                checkout_svc.cancel_sale(
                    actor,
                    order.id,
                    CancelSaleRequest(reason="Attempt direct cancel on paid order"),
                )

            # Unpaid order_2 CAN be cancelled with audited reason
            cancelled = checkout_svc.cancel_sale(
                actor,
                order_2.id,
                CancelSaleRequest(reason="Pelanggan membatalkan pembelian"),
            )
            assert cancelled.status == SaleStatus.CANCELLED
            assert cancelled.cancelled_by == actor.user_id
            assert cancelled.cancellation_reason == "Pelanggan membatalkan pembelian"
            cancel_audits = list(
                db.scalars(
                    select(AuditLog).where(
                        AuditLog.entity_id == order_2.id,
                        AuditLog.action == "pos_sale.cancelled",
                    )
                ).all()
            )
            assert len(cancel_audits) == 1

            # Price change while cart is open blocks confirmation until accepted
            cart_3 = cart_svc.create_cart(
                actor,
                CreateCartRequest(items=[CartItemInput(product_id=ids["geplak"], quantity=2)]),
            )
            prod_geplak = db.get(Product, ids["geplak"])
            assert prod_geplak is not None
            prod_geplak.sale_price = Decimal("17500.00")
            db.commit()

            with pytest.raises(PriceChangedConflictError):
                checkout_svc.confirm_checkout(
                    actor,
                    cart_3.id,
                    ConfirmCheckoutRequest(idempotency_key="checkout-key-003"),
                    as_of_date=today,
                )
            # Accepting price changes confirms cleanly with latest Rp35.000 total
            confirmed_3 = checkout_svc.confirm_checkout(
                actor,
                cart_3.id,
                ConfirmCheckoutRequest(
                    idempotency_key="checkout-key-003",
                    accept_price_changes=True,
                ),
                as_of_date=today,
            )
            assert confirmed_3.grand_total == Decimal("35000.00")

            # Deactivating a product after adding to cart blocks checkout cleanly
            cart_4 = cart_svc.create_cart(
                actor,
                CreateCartRequest(items=[CartItemInput(product_id=ids["bakpia_cok"], quantity=1)]),
            )
            prod_cok = db.get(Product, ids["bakpia_cok"])
            assert prod_cok is not None
            prod_cok.status = "inactive"
            db.commit()
            with pytest.raises(InactiveProductSaleError):
                checkout_svc.confirm_checkout(
                    actor,
                    cart_4.id,
                    ConfirmCheckoutRequest(idempotency_key="checkout-key-004"),
                    as_of_date=today,
                )

            # Insufficient stock on ANY item blocks entire checkout atomically (remains draft)
            cart_5 = cart_svc.create_cart(
                actor,
                CreateCartRequest(
                    items=[
                        CartItemInput(product_id=ids["geplak"], quantity=1),
                        CartItemInput(product_id=ids["bakpia_ori"], quantity=50),
                    ]
                ),
            )
            with pytest.raises(POSInsufficientStockError):
                checkout_svc.confirm_checkout(
                    actor,
                    cart_5.id,
                    ConfirmCheckoutRequest(idempotency_key="checkout-key-005"),
                    as_of_date=today,
                )
            refreshed_5 = db.get(Sale, cart_5.id)
            assert refreshed_5 is not None
            assert refreshed_5.status == SaleStatus.DRAFT.value
            assert refreshed_5.transaction_number is None
    finally:
        engine.dispose()
