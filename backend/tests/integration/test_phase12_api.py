"""Comprehensive Phase 12 Dashboard, Notifications, Activity Logging, RBAC & Perf API Tests."""

import time
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    AuditLog,
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    ConsignmentReceiptItem,
    Expense,
    InventoryBatch,
    Notification,
    OCRDocument,
    OCRExtraction,
    Payment,
    PaymentAttempt,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    StockReservation,
    Store,
    Supplier,
    SupplierProduct,
    User,
)
from app.db.session import DatabaseManager
from app.main import create_app
from app.modules.inventory.policy import get_business_today


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_sale(
    db: Session,
    *,
    store_id: uuid.UUID,
    cashier_id: uuid.UUID,
    tx_number: str,
    payment_method: str,
    status: str,
    moment: datetime,
    items: list[tuple[Product, InventoryBatch, int, Decimal]],
    payment_status: str | None = None,
) -> Sale:
    subtotal = sum((p * q for _, _, q, p in items), Decimal("0.00"))
    sale = Sale(
        store_id=store_id,
        cashier_id=cashier_id,
        transaction_number=tx_number,
        status=status,
        transaction_date=moment,
        subtotal=subtotal,
        grand_total=subtotal,
        payment_method=payment_method,
        stock_deduction_status="deducted" if status == "paid" else "not_deducted",
        paid_at=moment if status == "paid" else None,
        created_at=moment,
        updated_at=moment,
    )
    db.add(sale)
    db.flush()

    for line_no, (product, batch, qty, unit_price) in enumerate(items, start=1):
        si = SaleItem(
            sale_id=sale.id,
            product_id=product.id,
            line_number=line_no,
            product_name_snapshot=product.name,
            product_category_snapshot=product.category,
            unit_snapshot=product.unit,
            quantity=qty,
            unit_price_snapshot=unit_price,
            subtotal=unit_price * qty,
        )
        db.add(si)
        db.flush()
        if status == "paid":
            before = batch.remaining_quantity
            after = before - qty
            batch.remaining_quantity = after
            db.add(
                StockMovement(
                    store_id=store_id,
                    batch_id=batch.id,
                    product_id=product.id,
                    supplier_id=batch.supplier_id,
                    movement_type="sale_deduction",
                    quantity_change=-qty,
                    quantity_before=before,
                    quantity_after=after,
                    reference_type="sale",
                    reference_id=str(sale.id),
                    actor_id=cashier_id,
                    created_at=moment,
                )
            )

    p_stat = payment_status or ("paid" if status == "paid" else None)
    if p_stat is not None:
        db.add(
            Payment(
                store_id=store_id,
                sale_id=sale.id,
                provider="midtrans" if payment_method == "qris" else "cash",
                payment_method=payment_method,
                amount=subtotal,
                status=p_stat,
                paid_at=moment if p_stat == "paid" else None,
                created_at=moment,
                updated_at=moment,
            )
        )
    db.flush()
    return sale


@pytest.fixture
def phase12_ctx(
    tmp_path: Path,
) -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]],
    None,
    None,
]:
    db_file = (tmp_path / "phase12.db").as_posix()
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=f"sqlite:///{db_file}",
        secret_key="phase12-dashboard-notifications-audit-secret-key-entropy-32b",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    pw = "StrongPass123!"
    pw_hash = hash_password(pw)
    ids: dict[str, uuid.UUID] = {}

    with db_manager.session_factory() as db:
        store_a = Store(
            name="Toko Oleh-Oleh Malioboro A",
            status="active",
            timezone="Asia/Jakarta",
            expiry_warning_days=3,
            default_min_stock_threshold=None,
        )
        store_b = Store(
            name="Toko Oleh-Oleh Solo B",
            status="active",
            timezone="Asia/Jakarta",
            expiry_warning_days=3,
        )
        db.add_all([store_a, store_b])
        db.flush()
        ids["store_a"] = store_a.id
        ids["store_b"] = store_b.id

        owner_a = User(
            store_id=store_a.id,
            email="owner_a@kulakan.id",
            full_name="Owner Store A",
            password_hash=pw_hash,
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        admin_a = User(
            store_id=store_a.id,
            email="admin_a@kulakan.id",
            full_name="Admin Store A",
            password_hash=pw_hash,
            role=UserRole.STORE_ADMIN.value,
            is_active=True,
        )
        cashier_a = User(
            store_id=store_a.id,
            email="cashier_a@kulakan.id",
            full_name="Kasir Store A",
            password_hash=pw_hash,
            role=UserRole.CASHIER.value,
            is_active=True,
        )
        sup_u1 = User(
            store_id=store_a.id,
            email="sup1@kulakan.id",
            full_name="Pemasok Bakpia 1",
            password_hash=pw_hash,
            role=UserRole.SUPPLIER.value,
            is_active=True,
        )
        sup_u2 = User(
            store_id=store_a.id,
            email="sup2@kulakan.id",
            full_name="Pemasok Wingko 2",
            password_hash=pw_hash,
            role=UserRole.SUPPLIER.value,
            is_active=True,
        )
        sys_admin = User(
            store_id=None,
            email="sysadmin@kulakan.id",
            full_name="System Admin",
            password_hash=pw_hash,
            role=UserRole.SYSTEM_ADMIN.value,
            is_active=True,
        )
        owner_b = User(
            store_id=store_b.id,
            email="owner_b@kulakan.id",
            full_name="Owner Store B",
            password_hash=pw_hash,
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        db.add_all([owner_a, admin_a, cashier_a, sup_u1, sup_u2, sys_admin, owner_b])
        db.flush()
        ids["owner_a"] = owner_a.id
        ids["admin_a"] = admin_a.id
        ids["cashier_a"] = cashier_a.id
        ids["sup_u1"] = sup_u1.id
        ids["sup_u2"] = sup_u2.id
        ids["owner_b"] = owner_b.id

        sup1 = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-12-01",
            name="Bakpia Pathok 25",
            normalized_name="bakpia pathok 25",
            cooperation_status="active",
            user_id=sup_u1.id,
        )
        sup2 = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-12-02",
            name="Wingko Babat Jaya",
            normalized_name="wingko babat jaya",
            cooperation_status="active",
            user_id=sup_u2.id,
        )
        db.add_all([sup1, sup2])
        db.flush()
        ids["sup1"] = sup1.id
        ids["sup2"] = sup2.id

        ag1 = ConsignmentAgreement(
            store_id=store_a.id,
            supplier_id=sup1.id,
            agreement_number="AGR-12-001",
            terms_summary="Bagi hasil 80/20",
            effective_from=date(2026, 1, 1),
            status="active",
            version=1,
            terms_data={
                "supplier_share_percentage": "80.00",
                "store_commission_percentage": "20.00",
            },
            created_by=owner_a.id,
            approved_by=owner_a.id,
            approved_at=datetime.now(UTC),
        )
        ag2 = ConsignmentAgreement(
            store_id=store_a.id,
            supplier_id=sup2.id,
            agreement_number="AGR-12-002",
            terms_summary="Harga satuan tetap Rp 18.000",
            effective_from=date(2026, 1, 1),
            status="active",
            version=1,
            terms_data={
                "scheme": "fixed_unit_price",
                "supplier_unit_price": "18000.00",
            },
            created_by=owner_a.id,
            approved_by=owner_a.id,
            approved_at=datetime.now(UTC),
        )
        db.add_all([ag1, ag2])
        db.flush()
        ids["ag1"] = ag1.id
        ids["ag2"] = ag2.id

        p_bakpia = Product(
            store_id=store_a.id,
            name="Bakpia Kacang Hijau",
            normalized_name="bakpia kacang hijau",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        p_wingko = Product(
            store_id=store_a.id,
            name="Wingko Babat",
            normalized_name="wingko babat",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=Decimal("30000.00"),
            status="active",
        )
        p_keripik = Product(
            store_id=store_a.id,
            name="Keripik Tempe",
            normalized_name="keripik tempe",
            category="Snack",
            unit="bungkus",
            sale_price=Decimal("20000.00"),
            status="active",
        )
        db.add_all([p_bakpia, p_wingko, p_keripik])
        db.flush()
        ids["p_bakpia"] = p_bakpia.id
        ids["p_wingko"] = p_wingko.id
        ids["p_keripik"] = p_keripik.id

        db.add_all(
            [
                SupplierProduct(
                    store_id=store_a.id,
                    supplier_id=sup1.id,
                    product_id=p_bakpia.id,
                    relationship_status="active",
                    created_by=owner_a.id,
                ),
                SupplierProduct(
                    store_id=store_a.id,
                    supplier_id=sup2.id,
                    product_id=p_wingko.id,
                    relationship_status="active",
                    created_by=owner_a.id,
                ),
            ]
        )
        db.commit()

    client = TestClient(app)
    tokens = {
        "owner_a": _login(client, "owner_a@kulakan.id", pw),
        "admin_a": _login(client, "admin_a@kulakan.id", pw),
        "cashier_a": _login(client, "cashier_a@kulakan.id", pw),
        "sup1": _login(client, "sup1@kulakan.id", pw),
        "sup2": _login(client, "sup2@kulakan.id", pw),
        "sys_admin": _login(client, "sysadmin@kulakan.id", pw),
        "owner_b": _login(client, "owner_b@kulakan.id", pw),
    }
    try:
        yield client, db_manager, tokens, ids
    finally:
        client.close()
        db_manager.dispose()


def test_dashboard_metrics_match_phase11_and_handle_empty_and_period_filters(
    phase12_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Verify empty DB safety, all 8 FR-034 metrics, exact Phase 11 parity, and read-only safety."""
    client, db_manager, tokens, ids = phase12_ctx

    # 1. Empty store dashboard works cleanly without errors
    empty_ov = client.get("/api/v1/dashboard/overview", headers=tokens["owner_a"])
    assert empty_ov.status_code == 200, empty_ov.text
    ov0 = empty_ov.json()
    assert Decimal(ov0["revenue"]["net_sales"]) == Decimal("0.00")
    assert ov0["transactions"]["total_transactions"] == 0
    assert ov0["inventory"]["total_available_sellable_units"] == 0
    assert ov0["inventory"]["low_stock_products_count"] == 0
    assert ov0["inventory"]["unconfigured_threshold_products_count"] == 3

    # 2. Seed rich operational state for current business day (WIB)
    biz_day = get_business_today("Asia/Jakarta")
    biz_iso = biz_day.isoformat()
    ts_day = datetime(biz_day.year, biz_day.month, biz_day.day, 4, 0, tzinfo=UTC)  # 11:00 WIB
    ts_next_day = ts_day + timedelta(hours=13, minutes=15)  # 00:15 WIB on next day

    with db_manager.session_factory() as db:
        p_bakpia = db.get(Product, ids["p_bakpia"])
        p_wingko = db.get(Product, ids["p_wingko"])
        p_keripik = db.get(Product, ids["p_keripik"])
        assert p_bakpia and p_wingko and p_keripik
        # Configure threshold only on Keripik (threshold = 8); Bakpia & Wingko stay unconfigured
        p_keripik.min_stock_threshold = 8

        rcp1 = ConsignmentReceipt(
            store_id=ids["store_a"],
            supplier_id=ids["sup1"],
            agreement_id=ids["ag1"],
            receipt_number="RCP-D12-001",
            status="confirmed",
            received_at=ts_day - timedelta(days=1),
            confirmed_at=ts_day - timedelta(days=1),
            confirmed_by=ids["owner_a"],
            inventory_posting_status="posted",
        )
        rcp2 = ConsignmentReceipt(
            store_id=ids["store_a"],
            supplier_id=ids["sup2"],
            agreement_id=ids["ag2"],
            receipt_number="RCP-D12-002",
            status="confirmed",
            received_at=ts_day - timedelta(days=1),
            confirmed_at=ts_day - timedelta(days=1),
            confirmed_by=ids["owner_a"],
            inventory_posting_status="posted",
        )
        db.add_all([rcp1, rcp2])
        db.flush()
        ri1 = ConsignmentReceiptItem(
            receipt_id=rcp1.id,
            product_id=p_bakpia.id,
            line_number=1,
            quantity=30,
            product_name_snapshot=p_bakpia.name,
            unit_snapshot=p_bakpia.unit,
            expiration_status="known",
            expiration_date=biz_day + timedelta(days=2),
        )
        ri2 = ConsignmentReceiptItem(
            receipt_id=rcp2.id,
            product_id=p_wingko.id,
            line_number=1,
            quantity=20,
            product_name_snapshot=p_wingko.name,
            unit_snapshot=p_wingko.unit,
            expiration_status="known",
            expiration_date=biz_day + timedelta(days=10),
        )
        db.add_all([ri1, ri2])
        db.flush()

        # Near-expiry consignment batch (Bakpia, expires in 2 days)
        b_bakpia = InventoryBatch(
            store_id=ids["store_a"],
            product_id=p_bakpia.id,
            supplier_id=ids["sup1"],
            consignment_receipt_id=rcp1.id,
            consignment_receipt_item_id=ri1.id,
            batch_code="BCH-D12-BP",
            source_type="consignment",
            product_name_snapshot=p_bakpia.name,
            unit_snapshot=p_bakpia.unit,
            received_at=ts_day - timedelta(days=1),
            initial_quantity=30,
            remaining_quantity=30,
            expiry_date=biz_day + timedelta(days=2),
            expiration_status="known",
            status="active",
        )
        # Healthy consignment batch (Wingko)
        b_wingko = InventoryBatch(
            store_id=ids["store_a"],
            product_id=p_wingko.id,
            supplier_id=ids["sup2"],
            consignment_receipt_id=rcp2.id,
            consignment_receipt_item_id=ri2.id,
            batch_code="BCH-D12-WK",
            source_type="consignment",
            product_name_snapshot=p_wingko.name,
            unit_snapshot=p_wingko.unit,
            received_at=ts_day - timedelta(days=1),
            initial_quantity=20,
            remaining_quantity=20,
            expiry_date=biz_day + timedelta(days=10),
            expiration_status="known",
            status="active",
        )
        # Store-owned Keripik batch with unit_cost=12,000, initial 12
        b_keripik = InventoryBatch(
            store_id=ids["store_a"],
            product_id=p_keripik.id,
            batch_code="BCH-D12-KP",
            source_type="store_owned",
            product_name_snapshot=p_keripik.name,
            unit_snapshot=p_keripik.unit,
            received_at=ts_day - timedelta(days=1),
            initial_quantity=12,
            remaining_quantity=12,
            unit_cost=Decimal("12000.00"),
            expiry_date=None,
            expiration_status="not_applicable",
            status="active",
        )
        # Expired store-owned batch -> MUST NOT count in available sellable stock!
        b_expired = InventoryBatch(
            store_id=ids["store_a"],
            product_id=p_keripik.id,
            batch_code="BCH-D12-EXP",
            source_type="store_owned",
            product_name_snapshot=p_keripik.name,
            unit_snapshot=p_keripik.unit,
            received_at=ts_day - timedelta(days=10),
            initial_quantity=5,
            remaining_quantity=5,
            unit_cost=Decimal("12000.00"),
            expiry_date=biz_day - timedelta(days=1),
            expiration_status="known",
            status="active",
        )
        db.add_all([b_bakpia, b_wingko, b_keripik, b_expired])
        db.flush()

        # Paid QRIS Sale: 4x Bakpia (100k) + 2x Wingko (60k) + 3x Keripik (60k) = 220k
        _seed_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            tx_number="TRX-D12-PAID1",
            payment_method="qris",
            status="paid",
            moment=ts_day,
            items=[
                (p_bakpia, b_bakpia, 4, Decimal("25000.00")),
                (p_wingko, b_wingko, 2, Decimal("30000.00")),
                (p_keripik, b_keripik, 3, Decimal("20000.00")),
            ],
        )
        # Paid Cash Sale: 2x Bakpia (50k)
        _seed_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            tx_number="TRX-D12-PAID2",
            payment_method="cash",
            status="paid",
            moment=ts_day + timedelta(hours=1),
            items=[(p_bakpia, b_bakpia, 2, Decimal("25000.00"))],
        )
        # Pending Sale with active reservation of 2 Keripik (9 remaining - 2 reserved = 7 <= 8!)
        pending_sale = _seed_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            tx_number="TRX-D12-PEND",
            payment_method="qris",
            status="awaiting_payment",
            moment=ts_day + timedelta(hours=2),
            items=[(p_keripik, b_keripik, 2, Decimal("20000.00"))],
            payment_status="pending",
        )
        pend_pay = db.scalars(select(Payment).where(Payment.sale_id == pending_sale.id)).one()
        pend_si = db.scalars(select(SaleItem).where(SaleItem.sale_id == pending_sale.id)).one()
        pend_att = PaymentAttempt(
            store_id=ids["store_a"],
            payment_id=pend_pay.id,
            sale_id=pending_sale.id,
            attempt_number=1,
            gateway_order_id="KUL-D12-PEND-1",
            idempotency_key="idem-d12-pend-1",
            amount=Decimal("40000.00"),
            status="pending",
            qris_expires_at=ts_day + timedelta(hours=3),
        )
        db.add(pend_att)
        db.flush()
        db.add(
            StockReservation(
                store_id=ids["store_a"],
                sale_id=pending_sale.id,
                sale_item_id=pend_si.id,
                payment_attempt_id=pend_att.id,
                batch_id=b_keripik.id,
                product_id=p_keripik.id,
                reserved_quantity=2,
                status="active",
                expires_at=ts_day + timedelta(hours=3),
            )
        )
        # Failed & Expired sales (must NOT be counted in realized revenue!)
        _seed_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            tx_number="TRX-D12-FAIL",
            payment_method="qris",
            status="failed",
            moment=ts_day + timedelta(hours=2),
            items=[(p_bakpia, b_bakpia, 1, Decimal("25000.00"))],
            payment_status="failed",
        )
        _seed_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            tx_number="TRX-D12-EXPTX",
            payment_method="qris",
            status="expired",
            moment=ts_day + timedelta(hours=2),
            items=[(p_bakpia, b_bakpia, 1, Decimal("25000.00"))],
            payment_status="expired",
        )
        # Next-day WIB sale (2026-12-06 00:15 WIB) -> excluded from 2026-12-05!
        _seed_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            tx_number="TRX-D12-NEXTDAY",
            payment_method="cash",
            status="paid",
            moment=ts_next_day,
            items=[(p_wingko, b_wingko, 1, Decimal("30000.00"))],
        )

        # Expenses: 1 recorded (Rp 45,000), 1 voided (Rp 99,000 -> excluded!)
        db.add_all(
            [
                Expense(
                    store_id=ids["store_a"],
                    expense_number="EXP-D12-001",
                    expense_date=biz_day,
                    category="utilities",
                    description="Listrik toko",
                    amount=Decimal("45000.00"),
                    payment_method="cash",
                    status="recorded",
                    created_by=ids["owner_a"],
                ),
                Expense(
                    store_id=ids["store_a"],
                    expense_number="EXP-D12-VOID",
                    expense_date=biz_day,
                    category="other",
                    description="Salah input",
                    amount=Decimal("99000.00"),
                    payment_method="cash",
                    status="voided",
                    created_by=ids["owner_a"],
                    voided_by=ids["owner_a"],
                    voided_at=ts_day,
                    void_reason="Ganda",
                ),
            ]
        )
        db.commit()

    # 3. Compare Dashboard Overview against Phase 11 Financial Report for biz_day
    fin_rep_res = client.post(
        "/api/v1/financial/reports",
        headers=tokens["owner_a"],
        json={
            "report_type": "daily",
            "period_start": biz_iso,
            "period_end": biz_iso,
        },
    )
    assert fin_rep_res.status_code == 201, fin_rep_res.text
    fin_rep = fin_rep_res.json()

    ov_res = client.get(
        f"/api/v1/dashboard/overview?period=custom&start_date={biz_iso}&end_date={biz_iso}",
        headers=tokens["owner_a"],
    )
    assert ov_res.status_code == 200, ov_res.text
    ov = ov_res.json()

    # Exact cent-for-cent parity with Phase 11 Financial Reporting!
    assert Decimal(ov["revenue"]["gross_sales"]) == Decimal(fin_rep["gross_sales"])
    assert Decimal(ov["revenue"]["net_sales"]) == Decimal(fin_rep["net_sales"])
    assert Decimal(ov["revenue"]["store_owned_cogs"]) == Decimal(fin_rep["store_owned_cogs"])
    assert Decimal(ov["revenue"]["gross_profit"]) == Decimal(fin_rep["gross_profit"])
    assert Decimal(ov["revenue"]["estimated_net_profit"]) == Decimal(
        fin_rep["estimated_net_profit"]
    )
    assert Decimal(ov["consignment"]["consignment_net_sales"]) == Decimal(
        fin_rep["consignment_net_sales"]
    )
    assert Decimal(ov["consignment"]["estimated_supplier_entitlement"]) == Decimal(
        fin_rep["supplier_entitlement_total"]
    )
    assert Decimal(ov["consignment"]["store_consignment_commission"]) == Decimal(
        fin_rep["store_consignment_commission"]
    )
    assert Decimal(ov["expenses"]["total_operating_expenses"]) == Decimal(
        fin_rep["total_operating_expenses"]
    )
    assert Decimal(ov["payments"]["cash_payments_received"]) == Decimal(
        fin_rep["cash_payments_received"]
    )
    assert Decimal(ov["payments"]["digital_payments_received"]) == Decimal(
        fin_rep["digital_payments_received"]
    )

    # Transaction & Payment statuses accurately reflected (2 paid, 1 pending, 1 failed, 1 expired)
    assert ov["transactions"]["total_transactions"] == 5
    assert ov["transactions"]["paid_count"] == 2
    assert ov["transactions"]["awaiting_payment_count"] == 1
    assert ov["transactions"]["failed_count"] == 1
    assert ov["transactions"]["expired_count"] == 1
    assert ov["payments"]["paid_count"] == 2
    assert ov["payments"]["pending_count"] == 1
    assert ov["payments"]["failed_count"] == 1
    assert ov["payments"]["expired_count"] == 1

    # Inventory excludes expired (5) and subtracts active reservation (2)!
    # Remaining sellable: Bakpia 24 + Wingko 17 + Keripik 9 = 50 on_hand; 2 reserved => 48 avail!
    assert ov["inventory"]["total_on_hand_units"] == 50
    assert ov["inventory"]["total_reserved_units"] == 2
    assert ov["inventory"]["total_available_sellable_units"] == 48
    assert ov["inventory"]["expired_stock_units"] == 5
    assert ov["inventory"]["low_stock_products_count"] == 1  # Keripik 7 <= 8!
    assert ov["inventory"]["configured_threshold_products_count"] == 1
    assert ov["inventory"]["unconfigured_threshold_products_count"] == 2

    # Dedicated summary endpoints work with pagination
    inv_sum = client.get(
        "/api/v1/dashboard/inventory-summary?low_stock_only=true",
        headers=tokens["admin_a"],
    )
    assert inv_sum.status_code == 200
    assert len(inv_sum.json()["items"]) == 1
    assert inv_sum.json()["items"][0]["product_name"] == "Keripik Tempe"
    assert inv_sum.json()["items"][0]["available_sellable_units"] == 7

    exp_sum = client.get("/api/v1/dashboard/expiry-summary", headers=tokens["admin_a"])
    assert exp_sum.status_code == 200
    assert exp_sum.json()["near_expiry_total"] == 1
    assert exp_sum.json()["expired_total"] == 1

    cns_sum = client.get(
        f"/api/v1/dashboard/consignment-summary?period=custom&start_date={biz_iso}&end_date={biz_iso}",
        headers=tokens["owner_a"],
    )
    assert cns_sum.status_code == 200
    assert cns_sum.json()["scope"] == "store"
    assert Decimal(cns_sum.json()["estimated_supplier_entitlement"]) == Decimal("156000.00")

    pay_sum = client.get(
        f"/api/v1/dashboard/payment-summary?period=custom&start_date={biz_iso}&end_date={biz_iso}",
        headers=tokens["cashier_a"],  # Cashier allowed on payment status summary!
    )
    assert pay_sum.status_code == 200
    assert pay_sum.json()["payments"]["paid_count"] == 2


def test_notifications_settings_reconciliation_lifecycle_and_idempotency(
    phase12_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Verify notification settings, expiry/low-stock/reconciliation alerts, read vs resolved."""
    client, db_manager, tokens, ids = phase12_ctx

    # 1. Configure settings via PUT /api/v1/settings/notification
    get_set = client.get("/api/v1/settings/notification", headers=tokens["owner_a"])
    assert get_set.status_code == 200
    assert get_set.json()["default_min_stock_threshold"] is None
    assert get_set.json()["is_default_min_stock_configured"] is False

    # Store Admin cannot mutate store notification/threshold settings (403); Owner succeeds (200)
    assert (
        client.put(
            "/api/v1/settings/notification",
            headers=tokens["admin_a"],
            json={"expiry_warning_days": 5},
        ).status_code
        == 403
    )
    put_set = client.put(
        "/api/v1/settings/notification",
        headers=tokens["owner_a"],
        json={
            "expiry_warning_days": 5,
            "default_min_stock_threshold": 10,
            "preferences": {
                "in_app_enabled": True,
                "expiry_alerts_enabled": True,
                "low_stock_alerts_enabled": True,
                "reconciliation_alerts_enabled": True,
                "transaction_alerts_enabled": True,
            },
        },
    )
    assert put_set.status_code == 200, put_set.text
    assert put_set.json()["expiry_warning_days"] == 5
    assert put_set.json()["default_min_stock_threshold"] == 10

    # Seed consignment batch expiring in 4 days + 1 paid sale on biz_day
    biz_day = get_business_today("Asia/Jakarta")
    biz_iso = biz_day.isoformat()
    ts_day = datetime(biz_day.year, biz_day.month, biz_day.day, 4, 0, tzinfo=UTC)
    with db_manager.session_factory() as db:
        p_bakpia = db.get(Product, ids["p_bakpia"])
        assert p_bakpia is not None
        rcp = ConsignmentReceipt(
            store_id=ids["store_a"],
            supplier_id=ids["sup1"],
            agreement_id=ids["ag1"],
            receipt_number="RCP-N12-001",
            status="confirmed",
            received_at=ts_day - timedelta(days=1),
            confirmed_at=ts_day - timedelta(days=1),
            confirmed_by=ids["owner_a"],
            inventory_posting_status="posted",
        )
        db.add(rcp)
        db.flush()
        ri = ConsignmentReceiptItem(
            receipt_id=rcp.id,
            product_id=p_bakpia.id,
            line_number=1,
            quantity=12,
            product_name_snapshot=p_bakpia.name,
            unit_snapshot=p_bakpia.unit,
            expiration_status="known",
            expiration_date=biz_day + timedelta(days=4),
        )
        db.add(ri)
        db.flush()
        batch = InventoryBatch(
            store_id=ids["store_a"],
            product_id=p_bakpia.id,
            supplier_id=ids["sup1"],
            consignment_receipt_id=rcp.id,
            consignment_receipt_item_id=ri.id,
            batch_code="BCH-N12-BP",
            source_type="consignment",
            product_name_snapshot=p_bakpia.name,
            unit_snapshot=p_bakpia.unit,
            received_at=ts_day - timedelta(days=1),
            initial_quantity=12,
            remaining_quantity=12,
            expiry_date=biz_day + timedelta(days=4),
            expiration_status="known",
            status="active",
        )
        db.add(batch)
        db.flush()
        _seed_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            tx_number="TRX-N12-001",
            payment_method="cash",
            status="paid",
            moment=ts_day,
            items=[(p_bakpia, batch, 4, Decimal("25000.00"))],
        )
        db.commit()

    # 2. Evaluate alerts twice -> idempotent!
    eval1 = client.post(
        "/api/v1/notifications/evaluate",
        headers=tokens["owner_a"],
        json={"as_of_date": biz_iso},
    )
    assert eval1.status_code == 200, eval1.text
    assert eval1.json()["created_count"] > 0
    assert eval1.json()["expiry_alerts_active"] >= 2  # owner, admin, supplier1
    assert eval1.json()["low_stock_alerts_active"] >= 2  # Bakpia (8 <= 10), Wingko (0), Keripik (0)

    eval2 = client.post(
        "/api/v1/notifications/evaluate",
        headers=tokens["owner_a"],
        json={"as_of_date": biz_iso},
    )
    assert eval2.status_code == 200
    assert eval2.json()["created_count"] == 0  # Strictly zero duplicates!

    # 3. Inbox, Unread Count, Read != Resolved, Mark All Read
    inbox_owner = client.get("/api/v1/notifications", headers=tokens["owner_a"])
    assert inbox_owner.status_code == 200
    items = inbox_owner.json()["items"]
    assert len(items) >= 1
    first_id = items[0]["id"]

    unread_before = client.get("/api/v1/notifications/unread-count", headers=tokens["owner_a"])
    assert unread_before.status_code == 200
    assert unread_before.json()["unread_count"] == len(items)

    # Mark single notification read -> is_read=True, is_resolved MUST remain False!
    read_one = client.patch(
        f"/api/v1/notifications/{first_id}/read",
        headers=tokens["owner_a"],
    )
    assert read_one.status_code == 200
    assert read_one.json()["is_read"] is True
    assert read_one.json()["read_at"] is not None
    assert read_one.json()["is_resolved"] is False

    # Admin's unread count MUST be unaffected when Owner marks notifications read!
    admin_unread = client.get("/api/v1/notifications/unread-count", headers=tokens["admin_a"])
    assert admin_unread.json()["unread_count"] >= len(items)

    # Mark all read for Owner
    read_all = client.patch("/api/v1/notifications/read-all", headers=tokens["owner_a"])
    assert read_all.status_code == 200
    assert read_all.json()["unread_count"] == 0

    # Manual resolve separates resolution from read state
    resolve_res = client.patch(
        f"/api/v1/notifications/{first_id}/resolve",
        headers=tokens["owner_a"],
        json={"reason": "Sudah diperiksa fisik di rak toko"},
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["is_resolved"] is True

    # 4. Event-Driven Phase 11 Supplier Reconciliation Notifications (FR-036)
    rep = client.post(
        "/api/v1/financial/reports",
        headers=tokens["owner_a"],
        json={"report_type": "daily", "period_start": biz_iso, "period_end": biz_iso},
    )
    assert rep.status_code == 201
    rep_id = rep.json()["id"]
    st_id = rep.json()["settlement_statements"][0]["id"]

    # Submit report -> Owner receives REPORT_APPROVAL_REQUIRED automatically!
    sub = client.post(
        f"/api/v1/financial/reports/{rep_id}/submit",
        headers=tokens["owner_a"],
        json={"note": "Siap diperiksa pemilik"},
    )
    assert sub.status_code == 200

    owner_approvals = client.get(
        "/api/v1/notifications?type=report_approval_required&is_resolved=false",
        headers=tokens["owner_a"],
    )
    assert owner_approvals.status_code == 200
    assert owner_approvals.json()["total"] == 1

    # Supplier 1 MUST NOT see unapproved report reconciliation notifications!
    sup1_recon_before = client.get(
        "/api/v1/notifications?type=reconciliation_review",
        headers=tokens["sup1"],
    )
    assert sup1_recon_before.status_code == 200
    assert sup1_recon_before.json()["total"] == 0

    # Approve report -> REPORT_APPROVAL_REQUIRED auto-resolves & Supplier 1 gets OWN ready notice!
    app_res = client.post(
        f"/api/v1/financial/reports/{rep_id}/approve",
        headers=tokens["owner_a"],
        json={"approval_note": "Disetujui"},
    )
    assert app_res.status_code == 200

    owner_approvals_after = client.get(
        "/api/v1/notifications?type=report_approval_required&is_resolved=false",
        headers=tokens["owner_a"],
    )
    assert owner_approvals_after.json()["total"] == 0

    sup1_recon_after = client.get(
        "/api/v1/notifications?type=reconciliation_review&is_resolved=false",
        headers=tokens["sup1"],
    )
    assert sup1_recon_after.json()["total"] == 1
    sup1_notif_id = sup1_recon_after.json()["items"][0]["id"]

    # Supplier 2 sees ZERO of Supplier 1's notifications and gets 403 on direct ID access!
    sup2_recon = client.get(
        "/api/v1/notifications?type=reconciliation_review",
        headers=tokens["sup2"],
    )
    assert sup2_recon.json()["total"] == 0
    assert (
        client.patch(
            f"/api/v1/notifications/{sup1_notif_id}/read",
            headers=tokens["sup2"],
        ).status_code
        == 403
    )

    # Settle statement -> reconciliation alert auto-resolves!
    settle = client.post(
        f"/api/v1/financial/settlements/{st_id}/settle",
        headers=tokens["owner_a"],
        json={"settlement_method": "cash", "settlement_note": "Dibayar tunai"},
    )
    assert settle.status_code == 200
    sup1_recon_final = client.get(
        "/api/v1/notifications?type=reconciliation_review&is_resolved=false",
        headers=tokens["sup1"],
    )
    assert sup1_recon_final.json()["total"] == 0


def test_activity_logging_all_fr037_events_and_audit_api(
    phase12_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Verify all 8 FR-037 business activities produce immutable, structured, correlated logs."""
    client, db_manager, tokens, ids = phase12_ctx
    corr_hdr = {"X-Request-ID": "corr-fr037-e2e-test"}

    # 1. Product price modification (FR-037 #3 — Owner-authorized by default)
    price_patch = client.patch(
        f"/api/v1/products/{ids['p_keripik']}",
        headers={**tokens["owner_a"], **corr_hdr},
        json={"sale_price": "22000.00"},
    )
    assert price_patch.status_code == 200

    # 2. Consignment sharing agreement modification (FR-037 #8)
    ag_patch = client.patch(
        f"/api/v1/consignment/agreements/{ids['ag1']}",
        headers=tokens["owner_a"],
        json={
            "terms_data": {
                "supplier_share_percentage": "75.00",
                "store_commission_percentage": "25.00",
            },
            "change_reason": "Penyesuaian komisi musiman",
        },
    )
    assert ag_patch.status_code == 200

    # 3. Consignment goods receiving (FR-037 #4)
    biz_day = get_business_today("Asia/Jakarta")
    biz_iso = biz_day.isoformat()
    rcp_create = client.post(
        "/api/v1/consignment/receipts",
        headers=tokens["owner_a"],
        json={
            "supplier_id": str(ids["sup1"]),
            "agreement_id": str(ids["ag1"]),
            "items": [
                {
                    "product_id": str(ids["p_bakpia"]),
                    "quantity": 15,
                    "expiration_status": "known",
                    "expiration_date": (biz_day + timedelta(days=15)).isoformat(),
                }
            ],
        },
    )
    assert rcp_create.status_code == 201, rcp_create.text
    rcp_confirm = client.post(
        f"/api/v1/consignment/receipts/{rcp_create.json()['id']}/confirm",
        headers=tokens["owner_a"],
    )
    assert rcp_confirm.status_code == 200, rcp_confirm.text

    # 4. Inventory adjustment (FR-037 #5)
    batches_res = client.get("/api/v1/inventory/batches", headers=tokens["admin_a"])
    batch_id = batches_res.json()["items"][0]["id"]
    adj_res = client.post(
        "/api/v1/inventory/adjustments",
        headers=tokens["admin_a"],
        json={
            "batch_id": batch_id,
            "adjustment_reason": "damaged",
            "quantity_change": -2,
            "description": "Kemasan sobek",
            "idempotency_key": "adj-fr037-001",
        },
    )
    assert adj_res.status_code == 201, adj_res.text

    # 5 & 6. Sale creation, modification & cancellation (FR-037 #1 & #2)
    cart_res = client.post(
        "/api/v1/pos/carts",
        headers=tokens["cashier_a"],
        json={
            "items": [{"product_id": str(ids["p_bakpia"]), "quantity": 2}],
            "idempotency_key": "cart-fr037-001",
        },
    )
    assert cart_res.status_code == 201, cart_res.text
    sale_id = cart_res.json()["id"]
    item_id = cart_res.json()["items"][0]["id"]

    upd_item = client.patch(
        f"/api/v1/pos/carts/{sale_id}/items/{item_id}",
        headers=tokens["cashier_a"],
        json={"quantity": 3},
    )
    assert upd_item.status_code == 200

    cancel_sale = client.post(
        f"/api/v1/pos/sales/{sale_id}/cancel",
        headers=tokens["cashier_a"],
        json={"reason": "Pelanggan membatalkan pesanan"},
    )
    assert cancel_sale.status_code == 200

    # 7. OCR document processing (FR-037 #6) — approve a seeded needs_review OCR doc via HTTP API
    with db_manager.session_factory() as db:
        ocr_doc = OCRDocument(
            store_id=ids["store_a"],
            uploaded_by=ids["admin_a"],
            document_type="expense_receipt",
            original_filename="nota_audit.png",
            storage_provider="local",
            storage_key="store_a/nota_audit.png",
            mime_type="image/png",
            file_size_bytes=1024,
            sha256_checksum="d" * 64,
            image_quality_status="acceptable",
            processing_status="needs_review",
            duplicate_status="none",
            downstream_posting_status="not_posted",
        )
        db.add(ocr_doc)
        db.flush()
        ext = OCRExtraction(
            store_id=ids["store_a"],
            document_id=ocr_doc.id,
            attempt_number=1,
            ocr_provider="mock",
            processing_status="completed",
            supplier_match_status="not_applicable",
            raw_extracted_text="Total Rp 12.000",
            extracted_grand_total=Decimal("12000.00"),
            extracted_transaction_date=biz_day,
        )
        db.add(ext)
        db.flush()
        ocr_doc.active_extraction_id = ext.id
        ocr_doc_id = ocr_doc.id
        db.commit()

    ocr_approve = client.post(
        f"/api/v1/ocr/documents/{ocr_doc_id}/approve",
        headers=tokens["owner_a"],
        json={"document_type": "expense_receipt", "post_to_downstream": False},
    )
    assert ocr_approve.status_code == 200, ocr_approve.text

    # 8. Financial report approval (FR-037 #7)
    rep = client.post(
        "/api/v1/financial/reports",
        headers=tokens["owner_a"],
        json={"report_type": "daily", "period_start": biz_iso, "period_end": biz_iso},
    )
    assert rep.status_code == 201
    rep_approve = client.post(
        f"/api/v1/financial/reports/{rep.json()['id']}/approve",
        headers=tokens["owner_a"],
        json={"approval_note": "Approved for FR-037"},
    )
    assert rep_approve.status_code == 200

    # Query GET /api/v1/audit-logs & validate all 8 FR-037 activities!
    all_logs_res = client.get("/api/v1/audit-logs?limit=200", headers=tokens["owner_a"])
    assert all_logs_res.status_code == 200
    logs = all_logs_res.json()["items"]
    actions_found = {entry["action"] for entry in logs}
    for required_action in (
        "pos_cart.created",
        "pos_cart.item_updated",
        "pos_sale.cancelled",
        "product.price_changed",
        "consignment_receipt.confirmed",
        "inventory_adjustment.recorded",
        "ocr_document.approved",
        "financial_report.approved",
        "consignment_agreement.updated",
    ):
        assert required_action in actions_found, f"Missing FR-037 audit action: {required_action}"

    # Verify structured before/after values & correlation ID on price change
    price_logs = client.get(
        "/api/v1/audit-logs?action=product.price_changed&correlation_id=corr-fr037-e2e-test",
        headers=tokens["owner_a"],
    )
    assert price_logs.status_code == 200
    assert price_logs.json()["total"] == 1
    pl = price_logs.json()["items"][0]
    assert pl["actor_id"] == str(ids["owner_a"])
    assert pl["actor_role"] == "store_owner"
    assert pl["previous_value"] == {"sale_price": "20000.00"}
    assert pl["new_value"] == {"sale_price": "22000.00"}
    assert pl["correlation_id"] == "corr-fr037-e2e-test"

    # Verify structured before/after values on consignment agreement modification
    ag_logs = client.get(
        "/api/v1/audit-logs?action=consignment_agreement.updated",
        headers=tokens["owner_a"],
    )
    assert ag_logs.json()["total"] == 1
    al = ag_logs.json()["items"][0]
    assert al["previous_value"]["version"] == 1
    assert al["new_value"]["version"] == 2
    assert al["new_value"]["terms_data"]["supplier_share_percentage"] == "75.00"

    # Verify single audit log lookup & immutability (NO PUT/PATCH/DELETE allowed!)
    single_log = client.get(f"/api/v1/audit-logs/{pl['id']}", headers=tokens["owner_a"])
    assert single_log.status_code == 200
    assert client.delete(
        f"/api/v1/audit-logs/{pl['id']}", headers=tokens["owner_a"]
    ).status_code in {
        404,
        405,
    }
    assert client.patch(
        f"/api/v1/audit-logs/{pl['id']}",
        headers=tokens["owner_a"],
        json={},
    ).status_code in {404, 405}


def test_phase12_rbac_supplier_isolation_and_cross_store_security(
    phase12_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Enforce strict RBAC across all 5 roles, supplier ownership, and Store A vs Store B."""
    client, db_manager, tokens, ids = phase12_ctx

    # Seed one notification for owner_a and one audit log in Store A
    with db_manager.session_factory() as db:
        notif_a = Notification(
            store_id=ids["store_a"],
            recipient_user_id=ids["owner_a"],
            recipient_role=UserRole.STORE_OWNER.value,
            notification_type="low_stock",
            severity="warning",
            title="Store A Private Alert",
            message="Private to owner_a",
            deduplication_key="low_stock:test-rbac",
        )
        audit_a = AuditLog(
            store_id=ids["store_a"],
            actor_id=ids["owner_a"],
            actor_role=UserRole.STORE_OWNER.value,
            action="product.price_changed",
            entity_type="product",
            entity_id=ids["p_bakpia"],
        )
        db.add_all([notif_a, audit_a])
        db.commit()
        notif_a_id = notif_a.id
        audit_a_id = audit_a.id

    # 1. Unauthenticated -> 401
    for path in (
        "/api/v1/dashboard/overview",
        "/api/v1/dashboard/inventory-summary",
        "/api/v1/dashboard/expiry-summary",
        "/api/v1/dashboard/consignment-summary",
        "/api/v1/dashboard/payment-summary",
        "/api/v1/notifications",
        "/api/v1/notifications/unread-count",
        "/api/v1/settings/notification",
        "/api/v1/audit-logs",
    ):
        assert client.get(path).status_code == 401

    # 2. Cashier -> allowed on payment-summary & own notifications; denied 403 on everything else
    c_hdr = tokens["cashier_a"]
    assert client.get("/api/v1/dashboard/payment-summary", headers=c_hdr).status_code == 200
    assert client.get("/api/v1/notifications", headers=c_hdr).status_code == 200
    for denied in (
        "/api/v1/dashboard/overview",
        "/api/v1/dashboard/inventory-summary",
        "/api/v1/dashboard/expiry-summary",
        "/api/v1/dashboard/consignment-summary",
        "/api/v1/settings/notification",
        "/api/v1/audit-logs",
    ):
        assert client.get(denied, headers=c_hdr).status_code == 403
    assert client.post("/api/v1/notifications/evaluate", headers=c_hdr, json={}).status_code == 403
    assert (
        client.patch(f"/api/v1/notifications/{notif_a_id}/read", headers=c_hdr).status_code == 403
    )

    # 3. Supplier -> ONLY own consignment-summary & own notifications; 403 on store & other supplier
    s1_hdr = tokens["sup1"]
    sup_cns = client.get("/api/v1/dashboard/consignment-summary", headers=s1_hdr)
    assert sup_cns.status_code == 200
    assert sup_cns.json()["scope"] == "supplier_own"
    assert sup_cns.json()["store_consignment_commission"] is None
    assert (
        client.get(
            f"/api/v1/dashboard/consignment-summary?supplier_id={ids['sup2']}",
            headers=s1_hdr,
        ).status_code
        == 403
    )
    for denied in (
        "/api/v1/dashboard/overview",
        "/api/v1/dashboard/inventory-summary",
        "/api/v1/dashboard/expiry-summary",
        "/api/v1/dashboard/payment-summary",
        "/api/v1/settings/notification",
        "/api/v1/audit-logs",
        f"/api/v1/audit-logs/{audit_a_id}",
    ):
        assert client.get(denied, headers=s1_hdr).status_code == 403
    assert (
        client.patch(f"/api/v1/notifications/{notif_a_id}/read", headers=s1_hdr).status_code == 403
    )

    # 4. System Admin -> denied 403 on ALL private store dashboard/notif/settings/audit routes
    sa_hdr = tokens["sys_admin"]
    for denied in (
        "/api/v1/dashboard/overview",
        "/api/v1/dashboard/inventory-summary",
        "/api/v1/dashboard/expiry-summary",
        "/api/v1/dashboard/consignment-summary",
        "/api/v1/dashboard/payment-summary",
        "/api/v1/notifications",
        "/api/v1/settings/notification",
        "/api/v1/audit-logs",
    ):
        assert client.get(denied, headers=sa_hdr).status_code == 403

    # 5. Cross-Tenant Isolation: Store B Owner -> 403 on all Store A resources & store_id spoofing
    b_hdr = tokens["owner_b"]
    sid_a = ids["store_a"]
    for spoofed in (
        f"/api/v1/dashboard/overview?store_id={sid_a}",
        f"/api/v1/dashboard/inventory-summary?store_id={sid_a}",
        f"/api/v1/dashboard/expiry-summary?store_id={sid_a}",
        f"/api/v1/dashboard/consignment-summary?store_id={sid_a}",
        f"/api/v1/dashboard/payment-summary?store_id={sid_a}",
        f"/api/v1/settings/notification?store_id={sid_a}",
        f"/api/v1/audit-logs?store_id={sid_a}",
        f"/api/v1/audit-logs/{audit_a_id}",
    ):
        assert client.get(spoofed, headers=b_hdr).status_code == 403
    assert (
        client.patch(f"/api/v1/notifications/{notif_a_id}/read", headers=b_hdr).status_code == 403
    )
    assert (
        client.patch(
            f"/api/v1/notifications/{notif_a_id}/resolve",
            headers=b_hdr,
            json={"reason": "Cross tenant attempt"},
        ).status_code
        == 403
    )


def test_dashboard_performance_under_3s_target_and_concurrent_reads(
    phase12_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Verify PRD <=3s dashboard load target, bounded SQL queries (no N+1), & concurrent safety."""
    client, db_manager, tokens, ids = phase12_ctx

    # Seed realistic store workload: 30 products, 60 batches, 50 paid sales, 20 expenses
    biz_day = get_business_today("Asia/Jakarta")
    biz_iso = biz_day.isoformat()
    ts_day = datetime(biz_day.year, biz_day.month, biz_day.day, 4, 0, tzinfo=UTC)
    with db_manager.session_factory() as db:
        store = db.get(Store, ids["store_a"])
        assert store is not None
        store.default_min_stock_threshold = 5

        products: list[Product] = []
        batches: list[InventoryBatch] = []
        for idx in range(30):
            p = Product(
                store_id=ids["store_a"],
                name=f"Produk Perf {idx:02d}",
                normalized_name=f"produk perf {idx:02d}",
                category="Oleh-Oleh",
                unit="kotak",
                sale_price=Decimal("20000.00"),
                status="active",
            )
            db.add(p)
            db.flush()
            products.append(p)
            for b_i in range(2):
                b = InventoryBatch(
                    store_id=ids["store_a"],
                    product_id=p.id,
                    batch_code=f"BCH-PRF-{idx:02d}-{b_i}",
                    source_type="store_owned",
                    product_name_snapshot=p.name,
                    unit_snapshot=p.unit,
                    received_at=ts_day - timedelta(days=1),
                    initial_quantity=50,
                    remaining_quantity=50,
                    unit_cost=Decimal("12000.00"),
                    expiry_date=biz_day + timedelta(days=2 + b_i * 10),
                    expiration_status="known",
                    status="active",
                )
                db.add(b)
                batches.append(b)
        db.flush()

        for s_i in range(50):
            prod = products[s_i % len(products)]
            batch = batches[(s_i % len(products)) * 2]
            _seed_sale(
                db,
                store_id=ids["store_a"],
                cashier_id=ids["cashier_a"],
                tx_number=f"TRX-PRF-{s_i:04d}",
                payment_method="qris" if s_i % 2 == 0 else "cash",
                status="paid",
                moment=ts_day + timedelta(minutes=s_i),
                items=[(prod, batch, 1, Decimal("20000.00"))],
            )
        for e_i in range(20):
            db.add(
                Expense(
                    store_id=ids["store_a"],
                    expense_number=f"EXP-PRF-{e_i:04d}",
                    expense_date=biz_day,
                    category="supplies",
                    description=f"Biaya ops {e_i}",
                    amount=Decimal("5000.00"),
                    payment_method="cash",
                    status="recorded",
                    created_by=ids["owner_a"],
                )
            )
        db.commit()

    # Measure SQL statement count & wall-clock time on /dashboard/overview
    sql_count = 0

    def _count_sql(*_args, **_kwargs) -> None:
        nonlocal sql_count
        sql_count += 1

    event.listen(db_manager.engine, "before_cursor_execute", _count_sql)
    try:
        t0 = time.perf_counter()
        resp = client.get(
            f"/api/v1/dashboard/overview?period=custom&start_date={biz_iso}&end_date={biz_iso}",
            headers=tokens["owner_a"],
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
    finally:
        event.remove(db_manager.engine, "before_cursor_execute", _count_sql)

    assert resp.status_code == 200
    assert resp.json()["transactions"]["paid_count"] == 50
    assert Decimal(resp.json()["revenue"]["net_sales"]) == Decimal("1000000.00")
    assert elapsed_ms < 3000.0, f"Dashboard overview took {elapsed_ms:.1f}ms (target < 3000ms)"
    # Bounded SQL query count (no N+1 per product or per sale!)
    assert sql_count < 35, f"Detected excessive SQL queries ({sql_count}) on dashboard overview!"

    # Concurrent dashboard read safety (4 parallel reads return identical results)
    def _fetch(_i: int) -> tuple[int, str]:
        with TestClient(client.app) as thread_client:
            r = thread_client.get(
                f"/api/v1/dashboard/overview?period=custom&start_date={biz_iso}&end_date={biz_iso}",
                headers=tokens["owner_a"],
            )
            assert r.status_code == 200, r.text
            return r.status_code, r.json()["revenue"]["net_sales"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_fetch, range(4)))
    assert all(code == 200 and Decimal(net) == Decimal("1000000.00") for code, net in results)
