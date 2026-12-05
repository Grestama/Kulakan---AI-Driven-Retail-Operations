"""Service-level unit tests for Subphases 9.3–9.6 (Creation, Reservations, Webhook, Reconcile)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.dependencies import AuthContext
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import (
    AuditLog,
    Base,
    InventoryBatch,
    Payment,
    PaymentNotificationEvent,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    StockReservation,
    Store,
    User,
)
from app.integrations.midtrans import (
    GatewayCancelResult,
    GatewayQRISChargeRequest,
    GatewayQRISChargeResult,
    GatewayTransactionStatusResult,
    MidtransSignatureVerifier,
    MockPaymentProvider,
    PaymentProvider,
    compute_midtrans_signature,
)
from app.modules.payments.creation_service import PaymentCreationService
from app.modules.payments.enums import (
    NotificationProcessingStatus,
    PaymentStatus,
    ReconciliationStatus,
    StockReservationStatus,
)
from app.modules.payments.exceptions import (
    ActivePaymentAttemptExistsError,
    PaymentProviderTimeoutError,
)
from app.modules.payments.reconciliation_service import PaymentReconciliationService
from app.modules.payments.reservation_service import StockReservationService
from app.modules.payments.schemas import (
    CancelPaymentRequest,
    CreateQRISPaymentRequest,
    MidtransWebhookPayload,
)
from app.modules.payments.webhook_service import WebhookProcessingService
from app.modules.pos.enums import SaleStatus, StockDeductionStatus
from app.modules.pos.exceptions import POSInsufficientStockError


def _create_db():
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


def _seed_store_and_order(db: Session, *, qty: int = 5, b1_qty: int = 3, b2_qty: int = 5):
    store = Store(name="Toko Oleh-Oleh Jogja", status="active")
    db.add(store)
    db.flush()

    cashier = User(
        store_id=store.id,
        email=f"kasir-{store.id.hex[:6]}@toko.id",
        full_name="Kasir Utama",
        password_hash=hash_password("SecurePass123"),
        role=UserRole.CASHIER.value,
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

    b_expired = InventoryBatch(
        store_id=store.id,
        product_id=product.id,
        batch_code="B-EXP",
        source_type="store_owned",
        product_name_snapshot=product.name,
        unit_snapshot=product.unit,
        received_at=datetime(2026, 11, 1, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 11, 20),
        expiration_status="known",
        initial_quantity=10,
        remaining_quantity=10,
        status="active",
    )
    b1 = InventoryBatch(
        store_id=store.id,
        product_id=product.id,
        batch_code="B-001",
        source_type="store_owned",
        product_name_snapshot=product.name,
        unit_snapshot=product.unit,
        received_at=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 10),
        expiration_status="known",
        initial_quantity=b1_qty,
        remaining_quantity=b1_qty,
        status="active",
    )
    b2 = InventoryBatch(
        store_id=store.id,
        product_id=product.id,
        batch_code="B-002",
        source_type="store_owned",
        product_name_snapshot=product.name,
        unit_snapshot=product.unit,
        received_at=datetime(2026, 12, 2, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 15),
        expiration_status="known",
        initial_quantity=b2_qty,
        remaining_quantity=b2_qty,
        status="active",
    )
    db.add_all([b_expired, b1, b2])
    db.flush()

    sale = _add_confirmed_order(db, store, cashier, product, qty=qty, suffix="ORDER001")
    db.commit()

    actor = AuthContext(
        user_id=cashier.id,
        store_id=store.id,
        role=UserRole.CASHIER,
        email=cashier.email,
        full_name=cashier.full_name,
        session_id=cashier.id,
        is_active=True,
        permissions=get_permissions_for_role(UserRole.CASHIER),
    )
    return store, cashier, actor, product, (b_expired, b1, b2), sale


def _add_confirmed_order(
    db: Session,
    store: Store,
    cashier: User,
    product: Product,
    *,
    qty: int,
    suffix: str,
) -> Sale:
    total = Decimal("25000.00") * qty
    sale = Sale(
        store_id=store.id,
        cashier_id=cashier.id,
        transaction_number=f"KUL-ORD-20261205-{suffix}",
        status=SaleStatus.AWAITING_PAYMENT.value,
        subtotal=total,
        grand_total=total,
        currency="IDR",
        confirmed_by=cashier.id,
        confirmed_at=datetime.now(UTC),
    )
    db.add(sale)
    db.flush()
    item = SaleItem(
        sale_id=sale.id,
        product_id=product.id,
        line_number=1,
        product_name_snapshot=product.name,
        product_category_snapshot=product.category,
        unit_snapshot=product.unit,
        quantity=qty,
        unit_price_snapshot=Decimal("25000.00"),
        subtotal=total,
    )
    db.add(item)
    db.flush()
    return sale


@pytest.mark.unit
def test_qris_creation_fefo_reservation_competing_order_and_single_settlement() -> None:
    engine, session_factory = _create_db()
    sig_key = "test-sig-secret-key-2026"
    provider = MockPaymentProvider(merchant_id="G111222333")
    verifier = MidtransSignatureVerifier([sig_key])
    try:
        with session_factory() as db:
            store, cashier, actor, product, (b_exp, b1, b2), sale1 = _seed_store_and_order(
                db, qty=5, b1_qty=3, b2_qty=5
            )
            # Second order competing for 4 more units (total stock=8; 5 reserved -> only 3 left!)
            sale2 = _add_confirmed_order(db, store, cashier, product, qty=4, suffix="ORDER002")
            db.commit()

            creator = PaymentCreationService(db, provider=provider)
            payment1 = creator.create_qris_payment(
                actor,
                CreateQRISPaymentRequest(sale_id=sale1.id, idempotency_key="pay-sale1-1"),
                as_of_date=date(2026, 12, 5),
            )
            assert payment1.status == PaymentStatus.PENDING
            assert payment1.active_attempt is not None
            assert payment1.active_attempt.gateway_order_id.endswith("-P01")
            assert payment1.active_attempt.qr_string is not None

            # FEFO reservations created: 3 from B-001 + 2 from B-002; remaining_quantity untouched!
            assert db.get(InventoryBatch, b1.id).remaining_quantity == 3
            assert db.get(InventoryBatch, b2.id).remaining_quantity == 5
            assert db.get(InventoryBatch, b_exp.id).remaining_quantity == 10
            res_map = {
                r.batch_id: r.reserved_quantity for r in payment1.active_attempt.reservations
            }
            assert res_map == {b1.id: 3, b2.id: 2}

            # Duplicate create with same idempotency_key replays without double charge/reservation
            replay = creator.create_qris_payment(
                actor,
                CreateQRISPaymentRequest(sale_id=sale1.id, idempotency_key="pay-sale1-1"),
                as_of_date=date(2026, 12, 5),
            )
            assert replay.idempotent_replay is True
            assert replay.active_attempt.id == payment1.active_attempt.id

            # Different idempotency key on same order blocked while active attempt exists
            with pytest.raises(ActivePaymentAttemptExistsError):
                creator.create_qris_payment(
                    actor,
                    CreateQRISPaymentRequest(sale_id=sale1.id, idempotency_key="pay-sale1-dup"),
                    as_of_date=date(2026, 12, 5),
                )

            # Competing order (needs 4, only 3 unreserved) blocked cleanly before Midtrans call!
            with pytest.raises(POSInsufficientStockError):
                creator.create_qris_payment(
                    actor,
                    CreateQRISPaymentRequest(sale_id=sale2.id, idempotency_key="pay-sale2-1"),
                    as_of_date=date(2026, 12, 5),
                )

            # Verified settlement webhook deducts stock ONCE in FEFO order
            wh = WebhookProcessingService(
                db,
                signature_verifier=verifier,
                configured_merchant_id="G111222333",
            )
            gw_order_id = payment1.active_attempt.gateway_order_id
            gw_tx_id = payment1.active_attempt.gateway_transaction_id
            sig = compute_midtrans_signature(
                order_id=gw_order_id,
                status_code="200",
                gross_amount="125000.00",
                signature_secret_key=sig_key,
            )
            ack = wh.process_midtrans_notification(
                MidtransWebhookPayload(
                    order_id=gw_order_id,
                    transaction_id=gw_tx_id,
                    merchant_id="G111222333",
                    payment_type="qris",
                    gross_amount="125000.00",
                    currency="IDR",
                    status_code="200",
                    transaction_status="settlement",
                    fraud_status="accept",
                    settlement_time="2026-12-05 11:00:00",
                    signature_key=sig,
                )
            )
            assert ack.processing_status == NotificationProcessingStatus.PROCESSED
            assert ack.payment_status == PaymentStatus.PAID

            # Verify exact FEFO deduction & depleted B-001
            assert db.get(InventoryBatch, b1.id).remaining_quantity == 0
            assert db.get(InventoryBatch, b1.id).status == "depleted"
            assert db.get(InventoryBatch, b2.id).remaining_quantity == 3
            assert db.get(InventoryBatch, b_exp.id).remaining_quantity == 10
            loaded_sale1 = db.get(Sale, sale1.id)
            assert loaded_sale1.status == SaleStatus.PAID.value
            assert loaded_sale1.stock_deduction_status == StockDeductionStatus.DEDUCTED.value
            assert loaded_sale1.paid_at is not None

            mvs = list(db.scalars(select(StockMovement)).all())
            assert len(mvs) == 2
            assert all(m.movement_type == "sale_deduction" for m in mvs)
            assert sum(-m.quantity_change for m in mvs) == 5

            # Duplicate settlement webhook -> ignored safely, NO double deduction!
            dup_ack = wh.process_midtrans_notification(
                MidtransWebhookPayload(
                    order_id=gw_order_id,
                    transaction_id=gw_tx_id,
                    merchant_id="G111222333",
                    payment_type="qris",
                    gross_amount="125000.00",
                    currency="IDR",
                    status_code="200",
                    transaction_status="settlement",
                    fraud_status="accept",
                    signature_key=sig,
                )
            )
            assert dup_ack.duplicate is True
            assert db.get(InventoryBatch, b2.id).remaining_quantity == 3
            assert len(list(db.scalars(select(StockMovement)).all())) == 2

            # Out-of-order pending webhook arriving AFTER settlement -> ignored safely!
            pending_sig = compute_midtrans_signature(
                order_id=gw_order_id,
                status_code="201",
                gross_amount="125000.00",
                signature_secret_key=sig_key,
            )
            ooo_ack = wh.process_midtrans_notification(
                MidtransWebhookPayload(
                    order_id=gw_order_id,
                    transaction_id=gw_tx_id,
                    merchant_id="G111222333",
                    payment_type="qris",
                    gross_amount="125000.00",
                    currency="IDR",
                    status_code="201",
                    transaction_status="pending",
                    signature_key=pending_sig,
                )
            )
            assert ooo_ack.processing_status == NotificationProcessingStatus.IGNORED_OUT_OF_ORDER
            assert db.get(Payment, payment1.id).status == PaymentStatus.PAID.value
            assert db.get(Sale, sale1.id).status == SaleStatus.PAID.value
    finally:
        engine.dispose()


@pytest.mark.unit
def test_timeout_reconciliation_retry_and_late_settlement_shortage() -> None:
    engine, session_factory = _create_db()
    sig_key = "test-sig-secret-key-2026"
    verifier = MidtransSignatureVerifier([sig_key])

    class _TimeoutThenNormalProvider(PaymentProvider):
        provider_name = "midtrans"

        def __init__(self) -> None:
            self.fail_next_charge_with_timeout = True
            self.status_override: dict[str, GatewayTransactionStatusResult] = {}
            self.inner = MockPaymentProvider(merchant_id="G999")

        def create_qris_charge(self, request: GatewayQRISChargeRequest) -> GatewayQRISChargeResult:
            if self.fail_next_charge_with_timeout:
                self.fail_next_charge_with_timeout = False
                raise PaymentProviderTimeoutError("Simulated charge timeout")
            return self.inner.create_qris_charge(request)

        def get_transaction_status(self, gateway_order_id: str) -> GatewayTransactionStatusResult:
            if gateway_order_id in self.status_override:
                return self.status_override[gateway_order_id]
            return self.inner.get_transaction_status(gateway_order_id)

        def cancel_transaction(self, gateway_order_id: str) -> GatewayCancelResult:
            return self.inner.cancel_transaction(gateway_order_id)

        def expire_transaction(self, gateway_order_id: str) -> GatewayCancelResult:
            return self.inner.expire_transaction(gateway_order_id)

    provider = _TimeoutThenNormalProvider()
    try:
        with session_factory() as db:
            store, cashier, actor, product, (_b_exp, b1, b2), sale1 = _seed_store_and_order(
                db, qty=5, b1_qty=3, b2_qty=2
            )
            creator = PaymentCreationService(db, provider=provider)
            reconciler = PaymentReconciliationService(
                db,
                provider=provider,
                configured_merchant_id="G999",
            )

            # 1. Timeout marks reconciliation_required and KEEPS stock reservation!
            with pytest.raises(PaymentProviderTimeoutError) as exc_info:
                creator.create_qris_payment(
                    actor,
                    CreateQRISPaymentRequest(sale_id=sale1.id, idempotency_key="timeout-1"),
                    as_of_date=date(2026, 12, 5),
                )
            assert exc_info.value.details["reconciliation_required"] is True
            payment = db.scalars(select(Payment).where(Payment.sale_id == sale1.id)).first()
            assert payment is not None
            assert payment.status == PaymentStatus.RECONCILIATION_REQUIRED.value
            active_res = list(
                db.scalars(
                    select(StockReservation).where(
                        StockReservation.status == StockReservationStatus.ACTIVE.value
                    )
                ).all()
            )
            assert sum(r.reserved_quantity for r in active_res) == 5

            # 2. Reconcile finds 404 at Midtrans -> marks FAILED and releases reservation cleanly!
            reconciled = reconciler.reconcile_payment_status(actor, payment.id)
            assert reconciled.status == PaymentStatus.FAILED
            assert reconciled.reconciliation_status == ReconciliationStatus.RECONCILED
            assert (
                list(
                    db.scalars(
                        select(StockReservation).where(
                            StockReservation.status == StockReservationStatus.ACTIVE.value
                        )
                    ).all()
                )
                == []
            )

            # 3. Retry creates Attempt #2 (-P02) preserving Attempt #1 (-P01) history!
            retried = creator.create_qris_payment(
                actor,
                CreateQRISPaymentRequest(sale_id=sale1.id, idempotency_key="retry-2"),
                as_of_date=date(2026, 12, 5),
            )
            assert retried.status == PaymentStatus.PENDING
            assert retried.attempts_count == 2
            assert retried.active_attempt.attempt_number == 2
            assert retried.active_attempt.gateway_order_id.endswith("-P02")

            # 4. Expire Attempt #2 via verified webhook -> releases reservations
            wh = WebhookProcessingService(
                db,
                signature_verifier=verifier,
                configured_merchant_id="G999",
            )
            gw_order_2 = retried.active_attempt.gateway_order_id
            gw_tx_2 = retried.active_attempt.gateway_transaction_id
            exp_sig = compute_midtrans_signature(
                order_id=gw_order_2,
                status_code="407",
                gross_amount="125000.00",
                signature_secret_key=sig_key,
            )
            wh.process_midtrans_notification(
                MidtransWebhookPayload(
                    order_id=gw_order_2,
                    transaction_id=gw_tx_2,
                    merchant_id="G999",
                    payment_type="qris",
                    gross_amount="125000.00",
                    currency="IDR",
                    status_code="407",
                    transaction_status="expire",
                    signature_key=exp_sig,
                )
            )
            assert db.get(Payment, payment.id).status == PaymentStatus.EXPIRED.value
            assert db.get(Sale, sale1.id).status == SaleStatus.EXPIRED.value

            # Simulate another sale consuming stock after expiry release (leaving only 1 unit!)
            db.get(InventoryBatch, b1.id).remaining_quantity = 1
            db.get(InventoryBatch, b2.id).remaining_quantity = 0
            db.get(InventoryBatch, b2.id).status = "depleted"
            db.commit()

            # 5. Late verified settlement arrives after expiry & stock exhaustion:
            # Must record PAID (preserve verified funds), NEVER go negative, flag manual recon!
            late_sig = compute_midtrans_signature(
                order_id=gw_order_2,
                status_code="200",
                gross_amount="125000.00",
                signature_secret_key=sig_key,
            )
            late_ack = wh.process_midtrans_notification(
                MidtransWebhookPayload(
                    order_id=gw_order_2,
                    transaction_id=gw_tx_2,
                    merchant_id="G999",
                    payment_type="qris",
                    gross_amount="125000.00",
                    currency="IDR",
                    status_code="200",
                    transaction_status="settlement",
                    fraud_status="accept",
                    signature_key=late_sig,
                )
            )
            assert late_ack.payment_status == PaymentStatus.PAID
            loaded_pay = db.get(Payment, payment.id)
            loaded_sale = db.get(Sale, sale1.id)
            assert loaded_pay.status == PaymentStatus.PAID.value
            assert (
                loaded_pay.reconciliation_status
                == ReconciliationStatus.MANUAL_STOCK_RECONCILIATION_REQUIRED.value
            )
            assert loaded_sale.status == SaleStatus.PAID.value
            assert loaded_sale.stock_deduction_status == StockDeductionStatus.NOT_DEDUCTED.value
            # Stock never went negative and zero forged movements written
            assert db.get(InventoryBatch, b1.id).remaining_quantity == 1
            assert len(list(db.scalars(select(StockMovement)).all())) == 0
            audit_actions = [a.action for a in db.scalars(select(AuditLog)).all()]
            assert "payment.manual_stock_reconciliation_required" in audit_actions
    finally:
        engine.dispose()


@pytest.mark.unit
def test_cancel_412_reconciles_paid_and_db_failure_rolls_back_atomically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, session_factory = _create_db()
    sig_key = "test-sig-secret-key-2026"
    provider = MockPaymentProvider(merchant_id="G777")
    verifier = MidtransSignatureVerifier([sig_key])
    try:
        with session_factory() as db:
            store, cashier, actor, product, (_b_exp, b1, b2), sale1 = _seed_store_and_order(
                db, qty=3, b1_qty=3, b2_qty=5
            )
            sale2 = _add_confirmed_order(db, store, cashier, product, qty=2, suffix="ORDER002")
            db.commit()

            creator = PaymentCreationService(db, provider=provider)
            reconciler = PaymentReconciliationService(
                db,
                provider=provider,
                configured_merchant_id="G777",
            )
            wh = WebhookProcessingService(
                db,
                signature_verifier=verifier,
                configured_merchant_id="G777",
            )

            # Part A: Cancel when Midtrans already settled (412) -> auto-reconciles to PAID!
            p1 = creator.create_qris_payment(
                actor,
                CreateQRISPaymentRequest(sale_id=sale1.id, idempotency_key="p1-cancel-race"),
                as_of_date=date(2026, 12, 5),
            )
            provider.seed_transaction_status(
                p1.active_attempt.gateway_order_id,
                transaction_status="settlement",
            )
            res_after_cancel_race = reconciler.cancel_payment(
                actor,
                p1.id,
                CancelPaymentRequest(reason="Kasir mencoba batalkan saat sudah dibayar"),
            )
            assert res_after_cancel_race.status == PaymentStatus.PAID
            assert db.get(Sale, sale1.id).status == SaleStatus.PAID.value
            assert db.get(InventoryBatch, b1.id).remaining_quantity == 0

            # Part B: Simulated DB error during stock consumption rolls back Payment + Sale + Stock!
            p2 = creator.create_qris_payment(
                actor,
                CreateQRISPaymentRequest(sale_id=sale2.id, idempotency_key="p2-rollback"),
                as_of_date=date(2026, 12, 5),
            )

            def _boom(*args, **kwargs):
                raise OperationalError("UPDATE inventory_batches", {}, Exception("db down"))

            monkeypatch.setattr(
                StockReservationService,
                "commit_attempt_reservations_for_paid_sale",
                _boom,
            )
            sig2 = compute_midtrans_signature(
                order_id=p2.active_attempt.gateway_order_id,
                status_code="200",
                gross_amount="50000.00",
                signature_secret_key=sig_key,
            )
            with pytest.raises(OperationalError):
                wh.process_midtrans_notification(
                    MidtransWebhookPayload(
                        order_id=p2.active_attempt.gateway_order_id,
                        transaction_id=p2.active_attempt.gateway_transaction_id,
                        merchant_id="G777",
                        payment_type="qris",
                        gross_amount="50000.00",
                        currency="IDR",
                        status_code="200",
                        transaction_status="settlement",
                        fraud_status="accept",
                        signature_key=sig2,
                    )
                )

            # Full atomic rollback: Payment & Sale remain pending/awaiting_payment, B-002 untouched!
            assert db.get(Payment, p2.id).status == PaymentStatus.PENDING.value
            assert db.get(Sale, sale2.id).status == SaleStatus.AWAITING_PAYMENT.value
            assert db.get(InventoryBatch, b2.id).remaining_quantity == 5
            assert (
                db.scalars(
                    select(PaymentNotificationEvent).where(
                        PaymentNotificationEvent.gateway_order_id
                        == p2.active_attempt.gateway_order_id
                    )
                ).first()
                is None
            )
    finally:
        engine.dispose()
