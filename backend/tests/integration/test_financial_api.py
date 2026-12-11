"""Comprehensive Phase 11 Financial Reporting & Settlement API Integration Tests (Subphase 11.8).

Covers end-to-end HTTP workflows, cross-phase integrations (Phases 4–10 -> Phase 11),
PRD financial calculation invariants, approval immutability, revisions, CSV/PDF exports,
incomplete cost/agreement honesty, RBAC enforcement, and multi-tenant isolation.
"""

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    ConsignmentReceiptItem,
    InventoryBatch,
    OCRDocument,
    OCRExtraction,
    Payment,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.main import create_app


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _seed_verified_sale(
    db: Session,
    *,
    store_id: uuid.UUID,
    cashier_id: uuid.UUID,
    sale_number: str,
    payment_method: str,
    status: str,
    completed_at: datetime,
    items: list[tuple[Product, InventoryBatch, int, Decimal]],
) -> Sale:
    """Create a realistic Phase 8/9 Sale + SaleItems + FEFO StockMovements + Payment."""
    subtotal = sum((unit_price * qty for _, _, qty, unit_price in items), Decimal("0.00"))
    sale = Sale(
        store_id=store_id,
        cashier_id=cashier_id,
        transaction_number=sale_number,
        status=status,
        transaction_date=completed_at,
        subtotal=subtotal,
        grand_total=subtotal,
        payment_method=payment_method,
        stock_deduction_status="deducted" if status == "paid" else "not_deducted",
        paid_at=completed_at if status == "paid" else None,
        created_at=completed_at,
        updated_at=completed_at,
    )
    db.add(sale)
    db.flush()

    for line_no, (product, batch, qty, unit_price) in enumerate(items, start=1):
        line_total = unit_price * qty
        si = SaleItem(
            sale_id=sale.id,
            product_id=product.id,
            line_number=line_no,
            product_name_snapshot=product.name,
            product_category_snapshot=product.category,
            unit_snapshot=product.unit,
            quantity=qty,
            unit_price_snapshot=unit_price,
            subtotal=line_total,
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
                    created_at=completed_at,
                )
            )

    if status == "paid":
        db.add(
            Payment(
                store_id=store_id,
                sale_id=sale.id,
                payment_method=payment_method,
                provider="midtrans" if payment_method == "qris" else "cash",
                amount=subtotal,
                status="paid",
                paid_at=completed_at,
                created_at=completed_at,
                updated_at=completed_at,
            )
        )
    elif status == "awaiting_payment":
        db.add(
            Payment(
                store_id=store_id,
                sale_id=sale.id,
                payment_method="qris",
                provider="midtrans",
                amount=subtotal,
                status="pending",
                created_at=completed_at,
                updated_at=completed_at,
            )
        )
    db.flush()
    return sale


@pytest.fixture
def fin_api_ctx() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]],
    None,
    None,
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase11-financial-reporting-integration-secret-key-entropy-32b",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    pw = "StrongPass123!"
    pw_hash = hash_password(pw)
    ids: dict[str, uuid.UUID] = {}

    with db_manager.session_factory() as db:
        store_a = Store(
            name="Toko Oleh-Oleh Yogyakarta A", status="active", timezone="Asia/Jakarta"
        )
        store_b = Store(name="Toko Oleh-Oleh Solo B", status="active", timezone="Asia/Jakarta")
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
        sup_user_1 = User(
            store_id=store_a.id,
            email="sup1@kulakan.id",
            full_name="Pemasok Bakpia 1",
            password_hash=pw_hash,
            role=UserRole.SUPPLIER.value,
            is_active=True,
        )
        sup_user_2 = User(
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
        db.add_all([owner_a, admin_a, cashier_a, sup_user_1, sup_user_2, sys_admin, owner_b])
        db.flush()
        ids["owner_a"] = owner_a.id
        ids["admin_a"] = admin_a.id
        ids["cashier_a"] = cashier_a.id

        sup1 = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-BAKPIA-01",
            name="Bakpia Pathok 25",
            normalized_name="bakpia pathok 25",
            cooperation_status="active",
            user_id=sup_user_1.id,
        )
        sup2 = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-WINGKO-02",
            name="Wingko Babat Semarang",
            normalized_name="wingko babat semarang",
            cooperation_status="active",
            user_id=sup_user_2.id,
        )
        sup_unresolved = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-UNRES-03",
            name="Geplak Bantul",
            normalized_name="geplak bantul",
            cooperation_status="active",
        )
        db.add_all([sup1, sup2, sup_unresolved])
        db.flush()
        ids["sup1"] = sup1.id
        ids["sup2"] = sup2.id
        ids["sup_unresolved"] = sup_unresolved.id

        # Agreements: Sup 1 (80/20 + policies), Sup 2 (fixed Rp 18.000), Sup 3 (missing terms)
        ag1 = ConsignmentAgreement(
            store_id=store_a.id,
            supplier_id=sup1.id,
            agreement_number="AGR-API-001",
            terms_summary="Perjanjian Bakpia 80/20",
            effective_from=date(2026, 12, 1),
            status="active",
            version=1,
            terms_data={
                "supplier_share_percentage": "80.00",
                "store_commission_percentage": "20.00",
                "damage_policy": "store_bears_loss",
                "return_policy": "deduct_from_sales",
            },
            created_by=owner_a.id,
            approved_by=owner_a.id,
            approved_at=datetime.now(UTC),
        )
        ag2 = ConsignmentAgreement(
            store_id=store_a.id,
            supplier_id=sup2.id,
            agreement_number="AGR-API-002",
            terms_summary="Perjanjian Wingko Harga Tetap",
            effective_from=date(2026, 12, 1),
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
        ag3 = ConsignmentAgreement(
            store_id=store_a.id,
            supplier_id=sup_unresolved.id,
            agreement_number="AGR-API-003",
            terms_summary="Perjanjian Geplak Belum Jelas",
            effective_from=date(2026, 12, 1),
            status="active",
            version=1,
            terms_data={"notes": "Skema bagi hasil menunggu kesepakatan lanjutan"},
            created_by=owner_a.id,
            approved_by=owner_a.id,
            approved_at=datetime.now(UTC),
        )
        db.add_all([ag1, ag2, ag3])
        db.flush()
        ids["ag1"] = ag1.id
        ids["ag2"] = ag2.id
        ids["ag3"] = ag3.id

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
        p_geplak = Product(
            store_id=store_a.id,
            name="Geplak Warna",
            normalized_name="geplak warna",
            category="Oleh-Oleh",
            unit="besek",
            sale_price=Decimal("22000.00"),
            status="active",
        )
        db.add_all([p_bakpia, p_wingko, p_keripik, p_geplak])
        db.flush()
        ids["p_bakpia"] = p_bakpia.id
        ids["p_wingko"] = p_wingko.id
        ids["p_keripik"] = p_keripik.id
        ids["p_geplak"] = p_geplak.id

        # Confirmed consignment receipts + batches
        rcp1 = ConsignmentReceipt(
            store_id=store_a.id,
            supplier_id=sup1.id,
            agreement_id=ag1.id,
            receipt_number="RCP-API-001",
            status="confirmed",
            received_at=datetime(2026, 12, 4, 8, 0, tzinfo=UTC),
            confirmed_at=datetime(2026, 12, 4, 8, 5, tzinfo=UTC),
            confirmed_by=owner_a.id,
            inventory_posting_status="posted",
        )
        rcp2 = ConsignmentReceipt(
            store_id=store_a.id,
            supplier_id=sup2.id,
            agreement_id=ag2.id,
            receipt_number="RCP-API-002",
            status="confirmed",
            received_at=datetime(2026, 12, 4, 8, 10, tzinfo=UTC),
            confirmed_at=datetime(2026, 12, 4, 8, 15, tzinfo=UTC),
            confirmed_by=owner_a.id,
            inventory_posting_status="posted",
        )
        rcp3 = ConsignmentReceipt(
            store_id=store_a.id,
            supplier_id=sup_unresolved.id,
            agreement_id=ag3.id,
            receipt_number="RCP-API-003",
            status="confirmed",
            received_at=datetime(2026, 12, 4, 8, 20, tzinfo=UTC),
            confirmed_at=datetime(2026, 12, 4, 8, 25, tzinfo=UTC),
            confirmed_by=owner_a.id,
            inventory_posting_status="posted",
        )
        db.add_all([rcp1, rcp2, rcp3])
        db.flush()

        ri1 = ConsignmentReceiptItem(
            receipt_id=rcp1.id,
            product_id=p_bakpia.id,
            line_number=1,
            quantity=50,
            product_name_snapshot=p_bakpia.name,
            unit_snapshot=p_bakpia.unit,
            expiration_status="known",
            expiration_date=date(2026, 12, 15),
        )
        ri2 = ConsignmentReceiptItem(
            receipt_id=rcp2.id,
            product_id=p_wingko.id,
            line_number=1,
            quantity=30,
            product_name_snapshot=p_wingko.name,
            unit_snapshot=p_wingko.unit,
            expiration_status="known",
            expiration_date=date(2026, 12, 18),
        )
        ri3 = ConsignmentReceiptItem(
            receipt_id=rcp3.id,
            product_id=p_geplak.id,
            line_number=1,
            quantity=20,
            product_name_snapshot=p_geplak.name,
            unit_snapshot=p_geplak.unit,
            expiration_status="known",
            expiration_date=date(2026, 12, 20),
        )
        db.add_all([ri1, ri2, ri3])
        db.flush()

        b_bakpia = InventoryBatch(
            store_id=store_a.id,
            product_id=p_bakpia.id,
            supplier_id=sup1.id,
            consignment_receipt_id=rcp1.id,
            consignment_receipt_item_id=ri1.id,
            batch_code="BCH-API-BP1",
            source_type="consignment",
            product_name_snapshot=p_bakpia.name,
            unit_snapshot=p_bakpia.unit,
            received_at=datetime(2026, 12, 4, 8, 5, tzinfo=UTC),
            initial_quantity=50,
            remaining_quantity=50,
            expiry_date=date(2026, 12, 15),
            expiration_status="known",
            status="active",
        )
        b_wingko = InventoryBatch(
            store_id=store_a.id,
            product_id=p_wingko.id,
            supplier_id=sup2.id,
            consignment_receipt_id=rcp2.id,
            consignment_receipt_item_id=ri2.id,
            batch_code="BCH-API-WK1",
            source_type="consignment",
            product_name_snapshot=p_wingko.name,
            unit_snapshot=p_wingko.unit,
            received_at=datetime(2026, 12, 4, 8, 15, tzinfo=UTC),
            initial_quantity=30,
            remaining_quantity=30,
            expiry_date=date(2026, 12, 18),
            expiration_status="known",
            status="active",
        )
        b_geplak = InventoryBatch(
            store_id=store_a.id,
            product_id=p_geplak.id,
            supplier_id=sup_unresolved.id,
            consignment_receipt_id=rcp3.id,
            consignment_receipt_item_id=ri3.id,
            batch_code="BCH-API-GP1",
            source_type="consignment",
            product_name_snapshot=p_geplak.name,
            unit_snapshot=p_geplak.unit,
            received_at=datetime(2026, 12, 4, 8, 25, tzinfo=UTC),
            initial_quantity=20,
            remaining_quantity=20,
            expiry_date=date(2026, 12, 20),
            expiration_status="known",
            status="active",
        )
        db.add_all([b_bakpia, b_wingko, b_geplak])
        db.flush()
        ids["b_bakpia"] = b_bakpia.id
        ids["b_wingko"] = b_wingko.id
        ids["b_geplak"] = b_geplak.id

        # Phase 10 OCR documents (1 approved expense receipt, 1 unapproved, 1 approved supplier doc)
        now = datetime.now(UTC)
        ocr_approved_exp = OCRDocument(
            store_id=store_a.id,
            uploaded_by=admin_a.id,
            document_type="expense_receipt",
            document_type_confirmed=True,
            original_filename="nota_plastik.png",
            storage_provider="local",
            storage_key="store_a/nota_plastik.png",
            mime_type="image/png",
            file_size_bytes=2048,
            sha256_checksum="a" * 64,
            image_quality_status="acceptable",
            processing_status="approved",
            duplicate_status="none",
            verified_by=owner_a.id,
            verified_at=now,
            approved_by=owner_a.id,
            approved_at=now,
            downstream_posting_status="ready_for_expense_phase11",
        )
        ocr_unapproved_exp = OCRDocument(
            store_id=store_a.id,
            uploaded_by=admin_a.id,
            document_type="expense_receipt",
            original_filename="nota_draft.png",
            storage_provider="local",
            storage_key="store_a/nota_draft.png",
            mime_type="image/png",
            file_size_bytes=2048,
            sha256_checksum="b" * 64,
            image_quality_status="acceptable",
            processing_status="needs_review",
            duplicate_status="none",
            downstream_posting_status="not_posted",
        )
        ocr_supplier_doc = OCRDocument(
            store_id=store_a.id,
            uploaded_by=admin_a.id,
            document_type="supplier_document",
            document_type_confirmed=True,
            original_filename="nota_sup.png",
            storage_provider="local",
            storage_key="store_a/nota_sup.png",
            mime_type="image/png",
            file_size_bytes=2048,
            sha256_checksum="c" * 64,
            image_quality_status="acceptable",
            processing_status="approved",
            duplicate_status="none",
            verified_by=owner_a.id,
            verified_at=now,
            approved_by=owner_a.id,
            approved_at=now,
            downstream_posting_status="not_posted",
        )
        db.add_all([ocr_approved_exp, ocr_unapproved_exp, ocr_supplier_doc])
        db.flush()

        ext_approved = OCRExtraction(
            store_id=store_a.id,
            document_id=ocr_approved_exp.id,
            attempt_number=1,
            ocr_provider="mock",
            processing_status="completed",
            supplier_match_status="not_applicable",
            raw_extracted_text="Toko Plastik Jaya\nINV-PLK-901\nTotal: Rp 15.000",
            verified_data_json={
                "supplier_name": "Toko Plastik Jaya",
                "document_number": "INV-PLK-901",
                "transaction_date": "2026-12-05",
                "grand_total": "15000.00",
            },
        )
        db.add(ext_approved)
        db.flush()
        ocr_approved_exp.active_extraction_id = ext_approved.id

        ids["ocr_approved_exp"] = ocr_approved_exp.id
        ids["ocr_unapproved_exp"] = ocr_unapproved_exp.id
        ids["ocr_supplier_doc"] = ocr_supplier_doc.id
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


def test_e2e_daily_closing_expenses_ocr_profit_settlement_approval_revision_and_exports(
    fin_api_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Full PRD Daily Closing Scenario (FR-028..FR-033 + Phase 6/8/9/10 integration)."""
    client, db_manager, tokens, ids = fin_api_ctx

    # 1. Create a store-owned batch with explicit unit_cost via Phase 6 API (enhanced in Phase 11.1)
    batch_resp = client.post(
        "/api/v1/inventory/batches",
        headers=tokens["admin_a"],
        json={
            "product_id": str(ids["p_keripik"]),
            "quantity": 20,
            "expiration_status": "known",
            "expiry_date": "2027-01-10",
            "unit_cost": "12000.00",
            "notes": "Pembelian stok toko dengan harga modal terverifikasi",
        },
    )
    assert batch_resp.status_code == 201, batch_resp.text
    b_keripik_id = uuid.UUID(batch_resp.json()["id"])

    # 2. Seed verified paid sales & unverified/expired/cancelled sales on 2026-12-05 WIB
    sale_time_1 = datetime(2026, 12, 5, 4, 0, tzinfo=UTC)  # 11:00 WIB
    sale_time_2 = datetime(2026, 12, 5, 7, 30, tzinfo=UTC)  # 14:30 WIB
    with db_manager.session_factory() as db:
        p_bakpia = db.get(Product, ids["p_bakpia"])
        p_wingko = db.get(Product, ids["p_wingko"])
        p_keripik = db.get(Product, ids["p_keripik"])
        b_bakpia = db.get(InventoryBatch, ids["b_bakpia"])
        b_wingko = db.get(InventoryBatch, ids["b_wingko"])
        b_keripik = db.get(InventoryBatch, b_keripik_id)
        assert p_bakpia and p_wingko and p_keripik and b_bakpia and b_wingko and b_keripik

        # Paid QRIS sale #1: 4x Bakpia (100k) + 2x Wingko (60k) + 3x Keripik (60k) = 220k
        _seed_verified_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            sale_number="SL-FIN-001",
            payment_method="qris",
            status="paid",
            completed_at=sale_time_1,
            items=[
                (p_bakpia, b_bakpia, 4, Decimal("25000.00")),
                (p_wingko, b_wingko, 2, Decimal("30000.00")),
                (p_keripik, b_keripik, 3, Decimal("20000.00")),
            ],
        )
        # Paid Cash sale #2: 2x Bakpia (50k)
        _seed_verified_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            sale_number="SL-FIN-002",
            payment_method="cash",
            status="paid",
            completed_at=sale_time_2,
            items=[(p_bakpia, b_bakpia, 2, Decimal("25000.00"))],
        )
        # Unverified sales (MUST BE EXCLUDED per PRD Financial Rules!)
        _seed_verified_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            sale_number="SL-FIN-UNPAID",
            payment_method="qris",
            status="awaiting_payment",
            completed_at=sale_time_1 + timedelta(minutes=10),
            items=[(p_bakpia, b_bakpia, 4, Decimal("25000.00"))],
        )
        _seed_verified_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            sale_number="SL-FIN-EXP",
            payment_method="qris",
            status="expired",
            completed_at=sale_time_1 + timedelta(minutes=20),
            items=[(p_bakpia, b_bakpia, 3, Decimal("25000.00"))],
        )
        _seed_verified_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            sale_number="SL-FIN-CANCEL",
            payment_method="cash",
            status="cancelled",
            completed_at=sale_time_1 + timedelta(minutes=30),
            items=[(p_keripik, b_keripik, 2, Decimal("20000.00"))],
        )
        db.commit()

    # Store Admin is denied Owner financial endpoints (403)
    assert (
        client.post(
            "/api/v1/financial/expenses",
            headers=tokens["admin_a"],
            json={
                "expense_date": "2026-12-05",
                "category": "utilities",
                "description": "Denied",
                "amount": "1000.00",
            },
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/financial/sales-summary?period_start=2026-12-05&period_end=2026-12-05",
            headers=tokens["admin_a"],
        ).status_code
        == 403
    )

    # 3. Record Expenses (FR-029): manual + idempotency + float rejection + update + void + OCR
    float_bad = client.post(
        "/api/v1/financial/expenses",
        headers=tokens["owner_a"],
        json={
            "expense_date": "2026-12-05",
            "category": "utilities",
            "description": "Token listrik toko",
            "amount": 35000.5,  # raw JSON float MUST be rejected
        },
    )
    assert float_bad.status_code == 422

    mismatch_idem = client.post(
        "/api/v1/financial/expenses",
        headers={**tokens["owner_a"], "Idempotency-Key": "hdr-key-1"},
        json={
            "expense_date": "2026-12-05",
            "category": "utilities",
            "description": "Token listrik toko",
            "amount": "35000.00",
            "idempotency_key": "body-key-2",
        },
    )
    assert mismatch_idem.status_code == 422

    exp_res = client.post(
        "/api/v1/financial/expenses",
        headers={**tokens["owner_a"], "Idempotency-Key": "exp-pln-20261205"},
        json={
            "expense_date": "2026-12-05",
            "category": "utilities",
            "description": "Token listrik toko",
            "amount": "35000.00",
            "payment_method": "cash",
            "vendor_name": "PLN",
        },
    )
    assert exp_res.status_code == 201, exp_res.text
    exp1_id = exp_res.json()["id"]

    # Idempotency replay returns identical expense
    exp_replay = client.post(
        "/api/v1/financial/expenses",
        headers={**tokens["owner_a"], "Idempotency-Key": "exp-pln-20261205"},
        json={
            "expense_date": "2026-12-05",
            "category": "utilities",
            "description": "Token listrik toko",
            "amount": "35000.00",
            "payment_method": "cash",
            "vendor_name": "PLN",
        },
    )
    assert exp_replay.status_code == 201
    assert exp_replay.json()["id"] == exp1_id

    # Idempotency conflict with different payload -> 409
    exp_conflict = client.post(
        "/api/v1/financial/expenses",
        headers={**tokens["owner_a"], "Idempotency-Key": "exp-pln-20261205"},
        json={
            "expense_date": "2026-12-05",
            "category": "utilities",
            "description": "Token listrik toko",
            "amount": "99000.00",
            "payment_method": "cash",
        },
    )
    assert exp_conflict.status_code == 409

    # Update expense amount from 35,000 -> 40,000
    exp_patch = client.patch(
        f"/api/v1/financial/expenses/{exp1_id}",
        headers=tokens["owner_a"],
        json={"amount": "40000.00", "change_reason": "Koreksi nominal struk PLN"},
    )
    assert exp_patch.status_code == 200
    assert Decimal(exp_patch.json()["amount"]) == Decimal("40000.00")

    # Void a mistaken expense -> excluded from financial totals
    exp_void_create = client.post(
        "/api/v1/financial/expenses",
        headers=tokens["owner_a"],
        json={
            "expense_date": "2026-12-05",
            "category": "other",
            "description": "Salah catat ganda",
            "amount": "50000.00",
        },
    )
    assert exp_void_create.status_code == 201
    exp_void = client.post(
        f"/api/v1/financial/expenses/{exp_void_create.json()['id']}/void",
        headers=tokens["owner_a"],
        json={"reason": "Terjadi pencatatan ganda"},
    )
    assert exp_void.status_code == 200
    assert exp_void.json()["status"] == "voided"

    # Phase 10 OCR -> Expense integration rules
    # (a) Unapproved OCR doc MUST be blocked (409)
    ocr_unapproved_res = client.post(
        f"/api/v1/financial/expenses/from-ocr/{ids['ocr_unapproved_exp']}",
        headers=tokens["owner_a"],
        json={"category": "packaging", "payment_method": "cash"},
    )
    assert ocr_unapproved_res.status_code == 409

    # (b) Wrong OCR document type (supplier_receipt) MUST be rejected (422)
    ocr_wrong_type_res = client.post(
        f"/api/v1/financial/expenses/from-ocr/{ids['ocr_supplier_doc']}",
        headers=tokens["owner_a"],
        json={"category": "packaging", "payment_method": "cash"},
    )
    assert ocr_wrong_type_res.status_code == 422

    # (c) Approved EXPENSE_RECEIPT OCR doc converts cleanly (201) -> Rp 15.000
    ocr_ok_res = client.post(
        f"/api/v1/financial/expenses/from-ocr/{ids['ocr_approved_exp']}",
        headers=tokens["owner_a"],
        json={"category": "packaging", "payment_method": "cash"},
    )
    assert ocr_ok_res.status_code == 201, ocr_ok_res.text
    assert Decimal(ocr_ok_res.json()["amount"]) == Decimal("15000.00")
    assert ocr_ok_res.json()["ocr_document_id"] == str(ids["ocr_approved_exp"])

    # (d) Duplicate conversion of same OCR doc blocked (409)
    ocr_dup_res = client.post(
        f"/api/v1/financial/expenses/from-ocr/{ids['ocr_approved_exp']}",
        headers=tokens["owner_a"],
        json={"category": "packaging", "payment_method": "cash"},
    )
    assert ocr_dup_res.status_code == 409

    # Verify expense listing total_recorded_amount = 40,000 + 15,000 = 55,000
    exp_list = client.get(
        "/api/v1/financial/expenses?period_start=2026-12-05&period_end=2026-12-05",
        headers=tokens["owner_a"],
    )
    assert exp_list.status_code == 200
    assert Decimal(exp_list.json()["total_recorded_amount"]) == Decimal("55000.00")

    # 4. Daily Sales Summary (FR-028)
    sum_res = client.get(
        "/api/v1/financial/sales-summary?period_start=2026-12-05&period_end=2026-12-05",
        headers=tokens["owner_a"],
    )
    assert sum_res.status_code == 200, sum_res.text
    summary = sum_res.json()
    assert summary["verified_transaction_count"] == 2
    assert summary["excluded_unverified_transaction_count"] == 3
    assert Decimal(summary["gross_sales"]) == Decimal("270000.00")
    assert Decimal(summary["net_sales"]) == Decimal("270000.00")
    assert Decimal(summary["cash_payments_received"]) == Decimal("50000.00")
    assert Decimal(summary["digital_payments_received"]) == Decimal("220000.00")
    assert Decimal(summary["store_owned_net_sales"]) == Decimal("60000.00")
    assert Decimal(summary["consignment_net_sales"]) == Decimal("210000.00")

    # 5. Prepare Draft Operational Financial Report (FR-028, FR-030, FR-031)
    rep_res = client.post(
        "/api/v1/financial/reports",
        headers={**tokens["owner_a"], "Idempotency-Key": "daily-20261205-v1"},
        json={
            "report_type": "daily",
            "period_start": "2026-12-05",
            "period_end": "2026-12-05",
        },
    )
    assert rep_res.status_code == 201, rep_res.text
    rep = rep_res.json()
    rep_id = rep["id"]
    assert rep["status"] == "draft"
    assert rep["cogs_completeness_status"] == "complete"
    assert Decimal(rep["store_owned_cogs"]) == Decimal("36000.00")
    assert Decimal(rep["supplier_entitlement_total"]) == Decimal("156000.00")
    assert Decimal(rep["store_consignment_commission"]) == Decimal("54000.00")
    assert Decimal(rep["gross_profit"]) == Decimal("78000.00")
    assert Decimal(rep["total_operating_expenses"]) == Decimal("55000.00")
    assert Decimal(rep["estimated_net_profit"]) == Decimal("23000.00")
    assert "operasional" in rep["operational_disclaimer"].lower()
    assert len(rep["settlement_statements"]) == 2

    # Replay with same idempotency key returns identical report; conflict returns 409
    rep_replay = client.post(
        "/api/v1/financial/reports",
        headers={**tokens["owner_a"], "Idempotency-Key": "daily-20261205-v1"},
        json={
            "report_type": "daily",
            "period_start": "2026-12-05",
            "period_end": "2026-12-05",
        },
    )
    assert rep_replay.status_code == 201
    assert rep_replay.json()["id"] == rep_id

    rep_conflict = client.post(
        "/api/v1/financial/reports",
        headers={**tokens["owner_a"], "Idempotency-Key": "daily-20261205-v1"},
        json={
            "report_type": "weekly",
            "period_start": "2026-12-01",
            "period_end": "2026-12-07",
        },
    )
    assert rep_conflict.status_code == 409

    st_by_sup = {st["supplier_id"]: st for st in rep["settlement_statements"]}
    st1 = st_by_sup[str(ids["sup1"])]
    st2 = st_by_sup[str(ids["sup2"])]
    assert Decimal(st1["supplier_entitlement_amount"]) == Decimal("120000.00")
    assert Decimal(st1["store_commission_amount"]) == Decimal("30000.00")
    assert Decimal(st2["supplier_entitlement_amount"]) == Decimal("36000.00")
    assert Decimal(st2["store_commission_amount"]) == Decimal("24000.00")

    # 6. Settlement CANNOT happen before report approval & suppliers CANNOT see draft statements
    pre_settle = client.post(
        f"/api/v1/financial/settlements/{st1['id']}/settle",
        headers=tokens["owner_a"],
        json={"settlement_method": "cash"},
    )
    assert pre_settle.status_code == 409
    assert pre_settle.json()["error"]["code"] == "SETTLEMENT_REQUIRES_APPROVED_REPORT"

    sup1_draft_list = client.get("/api/v1/financial/settlements", headers=tokens["sup1"])
    assert sup1_draft_list.status_code == 200
    assert sup1_draft_list.json()["total"] == 0

    sup1_draft_get = client.get(
        f"/api/v1/financial/settlements/{st1['id']}", headers=tokens["sup1"]
    )
    assert sup1_draft_get.status_code == 403

    # 7. Submit for approval, Approve (owner ONLY, FR-032)
    sub_res = client.post(
        f"/api/v1/financial/reports/{rep_id}/submit",
        headers=tokens["owner_a"],
        json={"note": "Mohon tinjau tutup harian"},
    )
    assert sub_res.status_code == 200
    assert sub_res.json()["status"] == "pending_approval"

    admin_approve = client.post(
        f"/api/v1/financial/reports/{rep_id}/approve",
        headers=tokens["admin_a"],
        json={},
    )
    assert admin_approve.status_code == 403

    # Approve with formula-leading approval_note to also verify CSV sanitization!
    approve_res = client.post(
        f"/api/v1/financial/reports/{rep_id}/approve",
        headers=tokens["owner_a"],
        json={"approval_note": "=SUM(A1:A2) Tutup harian OK"},
    )
    assert approve_res.status_code == 200, approve_res.text
    assert approve_res.json()["status"] == "approved"
    assert approve_res.json()["approved_by"] == str(ids["owner_a"])

    # Approved report is IMMUTABLE in place
    refresh_approved = client.post(
        f"/api/v1/financial/reports/{rep_id}/refresh",
        headers=tokens["owner_a"],
    )
    assert refresh_approved.status_code == 409
    assert refresh_approved.json()["error"]["code"] == "REPORT_IMMUTABLE"

    # 8. Supplier Portal Transparency AFTER approval (FR-031 / FR-018)
    sup1_list = client.get("/api/v1/financial/settlements", headers=tokens["sup1"])
    assert sup1_list.status_code == 200
    assert sup1_list.json()["total"] == 1
    assert sup1_list.json()["items"][0]["id"] == st1["id"]

    sup1_detail = client.get(f"/api/v1/financial/settlements/{st1['id']}", headers=tokens["sup1"])
    assert sup1_detail.status_code == 200
    assert len(sup1_detail.json()["lines"]) == 2  # 2 paid sales containing Bakpia

    # Supplier 1 CANNOT view Supplier 2's statement
    sup1_other = client.get(f"/api/v1/financial/settlements/{st2['id']}", headers=tokens["sup1"])
    assert sup1_other.status_code == 403

    # 9. Settle Sup 1 & Dispute Sup 2 (owner only)
    settle_ok = client.post(
        f"/api/v1/financial/settlements/{st1['id']}/settle",
        headers=tokens["owner_a"],
        json={
            "settlement_method": "bank_transfer_manual",
            "settlement_reference": "TRF-BCA-20261205-001",
            "settlement_note": "Transfer manual ke rekening pemasok Bakpia",
        },
    )
    assert settle_ok.status_code == 200
    assert settle_ok.json()["status"] == "settled"
    assert settle_ok.json()["settlement_reference"] == "TRF-BCA-20261205-001"

    dispute_ok = client.post(
        f"/api/v1/financial/settlements/{st2['id']}/dispute",
        headers=tokens["owner_a"],
        json={"reason": "Pemasok meminta pengecekan ulang nota pengiriman"},
    )
    assert dispute_ok.status_code == 200
    assert dispute_ok.json()["status"] == "disputed"

    # 10. Report Exports — CSV & PDF (FR-033 — Owner only by default)
    assert (
        client.get(
            f"/api/v1/financial/reports/{rep_id}/export?format=csv",
            headers=tokens["admin_a"],
        ).status_code
        == 403
    )
    csv_res = client.get(
        f"/api/v1/financial/reports/{rep_id}/export?format=csv",
        headers=tokens["owner_a"],
    )
    assert csv_res.status_code == 200
    assert csv_res.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=" in csv_res.headers["content-disposition"]
    assert csv_res.headers["cache-control"] == "private, no-store"
    assert csv_res.headers["x-content-type-options"] == "nosniff"
    assert csv_res.content.startswith(b"\xef\xbb\xbf")
    csv_text = csv_res.content.decode("utf-8-sig")
    assert "'=SUM(A1:A2) Tutup harian OK" in csv_text
    assert "23000.00" in csv_text
    assert "156000.00" in csv_text

    pdf_res = client.get(
        f"/api/v1/financial/reports/{rep_id}/export?format=pdf",
        headers=tokens["owner_a"],
    )
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-1.4")
    assert pdf_res.content.rstrip().endswith(b"%%EOF")
    assert b"STATUS: APPROVED" in pdf_res.content
    assert b"23,000.00" in pdf_res.content

    # 11. Revision & Audit History
    hist_res = client.get(
        f"/api/v1/financial/reports/{rep_id}/history",
        headers=tokens["owner_a"],
    )
    assert hist_res.status_code == 200
    actions = [r["action"] for r in hist_res.json()["revisions"]]
    for expected in (
        "report_prepared",
        "report_submitted_for_approval",
        "report_approved",
        "supplier_settlement_recorded",
        "supplier_settlement_disputed",
        "report_exported",
    ):
        assert expected in actions

    # 12. Post-approval auditable revision -> creates v2 draft, supersedes v1 safely
    rev_res = client.post(
        f"/api/v1/financial/reports/{rep_id}/revise",
        headers=tokens["owner_a"],
        json={"reason": "Koreksi nota biaya operasional terlambat"},
    )
    assert rev_res.status_code == 201, rev_res.text
    v2 = rev_res.json()
    assert v2["version"] == 2
    assert v2["parent_report_id"] == rep_id
    assert v2["status"] == "draft"
    assert any(w["code"] == "PRIOR_STATEMENT_ALREADY_SETTLED" for w in v2["data_quality_warnings"])

    v1_after = client.get(f"/api/v1/financial/reports/{rep_id}", headers=tokens["owner_a"])
    assert v1_after.status_code == 200
    assert v1_after.json()["status"] == "superseded"
    assert v1_after.json()["superseded_by_report_id"] == v2["id"]
    assert Decimal(v1_after.json()["estimated_net_profit"]) == Decimal("23000.00")


def test_missing_unit_cost_and_unresolved_consignment_terms_never_fabricated(
    fin_api_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Missing COGS & unspecified consignment rules are surfaced explicitly, never invented."""
    client, db_manager, tokens, ids = fin_api_ctx

    # Store-owned batch WITHOUT unit_cost
    no_cost_batch = client.post(
        "/api/v1/inventory/batches",
        headers=tokens["owner_a"],
        json={
            "product_id": str(ids["p_keripik"]),
            "quantity": 10,
            "expiration_status": "not_applicable",
        },
    )
    assert no_cost_batch.status_code == 201
    b_nocost_id = uuid.UUID(no_cost_batch.json()["id"])

    sale_ts = datetime(2026, 12, 4, 5, 0, tzinfo=UTC)
    with db_manager.session_factory() as db:
        p_keripik = db.get(Product, ids["p_keripik"])
        p_geplak = db.get(Product, ids["p_geplak"])
        b_nocost = db.get(InventoryBatch, b_nocost_id)
        b_geplak = db.get(InventoryBatch, ids["b_geplak"])
        assert p_keripik and p_geplak and b_nocost and b_geplak

        _seed_verified_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            sale_number="SL-UNRES-001",
            payment_method="cash",
            status="paid",
            completed_at=sale_ts,
            items=[
                (p_keripik, b_nocost, 2, Decimal("20000.00")),
                (p_geplak, b_geplak, 3, Decimal("22000.00")),
            ],
        )
        # Also record a damaged movement on consignment batch with unspecified damage_policy!
        db.add(
            StockMovement(
                store_id=ids["store_a"],
                batch_id=b_geplak.id,
                product_id=p_geplak.id,
                supplier_id=ids["sup_unresolved"],
                movement_type="damaged",
                quantity_change=-1,
                quantity_before=b_geplak.remaining_quantity,
                quantity_after=b_geplak.remaining_quantity - 1,
                reference_type="inventory_adjustment",
                reason="Kemasan sobek",
                actor_id=ids["owner_a"],
                created_at=sale_ts + timedelta(minutes=15),
            )
        )
        b_geplak.remaining_quantity -= 1
        db.commit()

    rep_res = client.post(
        "/api/v1/financial/reports",
        headers=tokens["owner_a"],
        json={
            "report_type": "daily",
            "period_start": "2026-12-04",
            "period_end": "2026-12-04",
        },
    )
    assert rep_res.status_code == 201, rep_res.text
    rep = rep_res.json()
    assert rep["cogs_completeness_status"] == "incomplete_missing_unit_cost"
    assert rep["missing_cost_units_count"] == 2
    assert rep["has_unresolved_issues"] is True
    codes = {w["code"] for w in rep["data_quality_warnings"]}
    assert "MISSING_STORE_OWNED_UNIT_COST" in codes
    assert "UNRESOLVED_AGREEMENT_TERMS" in codes
    assert "UNSPECIFIED_CONSIGNMENT_DAMAGE_POLICY" in codes

    # Unresolved statement must NEVER fabricate supplier entitlement
    assert len(rep["settlement_statements"]) == 1
    st = rep["settlement_statements"][0]
    assert st["has_unresolved_terms"] is True
    assert Decimal(st["supplier_entitlement_amount"]) == Decimal("0.00")

    # Approval without explicit acknowledgment MUST fail (409)
    block_approve = client.post(
        f"/api/v1/financial/reports/{rep['id']}/approve",
        headers=tokens["owner_a"],
        json={"acknowledge_unresolved_warnings": False},
    )
    assert block_approve.status_code == 409

    # Explicit acknowledgment approves the report, BUT unresolved statement stays un-settleable!
    ack_approve = client.post(
        f"/api/v1/financial/reports/{rep['id']}/approve",
        headers=tokens["owner_a"],
        json={
            "approval_note": "Disetujui sementara menunggu kejelasan perjanjian Geplak",
            "acknowledge_unresolved_warnings": True,
        },
    )
    assert ack_approve.status_code == 200
    assert ack_approve.json()["settlement_statements"][0]["status"] == "draft"

    settle_blocked = client.post(
        f"/api/v1/financial/settlements/{st['id']}/settle",
        headers=tokens["owner_a"],
        json={"settlement_method": "cash"},
    )
    assert settle_blocked.status_code == 409


def test_rbac_and_multi_tenant_isolation_matrix(
    fin_api_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Enforce strict RBAC for all 5 roles & Store A vs Store B tenant isolation."""
    client, _db_manager, tokens, ids = fin_api_ctx

    # Seed an expense and a draft report in Store A
    exp_a = client.post(
        "/api/v1/financial/expenses",
        headers=tokens["owner_a"],
        json={
            "expense_date": "2026-12-05",
            "category": "supplies",
            "description": "Pembersih lantai toko",
            "amount": "18000.00",
        },
    )
    assert exp_a.status_code == 201, exp_a.text
    exp_a_id = exp_a.json()["id"]

    rep_a = client.post(
        "/api/v1/financial/reports",
        headers=tokens["owner_a"],
        json={
            "report_type": "daily",
            "period_start": "2026-12-05",
            "period_end": "2026-12-05",
        },
    )
    assert rep_a.status_code == 201, rep_a.text
    rep_a_id = rep_a.json()["id"]

    # 1. Unauthenticated -> 401
    assert client.get("/api/v1/financial/expenses").status_code == 401
    assert (
        client.get(
            "/api/v1/financial/sales-summary?period_start=2026-12-05&period_end=2026-12-05"
        ).status_code
        == 401
    )
    assert client.get("/api/v1/financial/reports").status_code == 401
    assert client.get("/api/v1/financial/settlements").status_code == 401

    # 2. Cashier & System Admin -> 403 on ALL financial endpoints
    for denied_role in ("cashier_a", "sys_admin"):
        hdr = tokens[denied_role]
        assert client.get("/api/v1/financial/expenses", headers=hdr).status_code == 403
        assert (
            client.post(
                "/api/v1/financial/expenses",
                headers=hdr,
                json={
                    "expense_date": "2026-12-05",
                    "category": "other",
                    "description": "Denied",
                    "amount": "1000.00",
                },
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/v1/financial/sales-summary?period_start=2026-12-05&period_end=2026-12-05",
                headers=hdr,
            ).status_code
            == 403
        )
        assert client.get("/api/v1/financial/reports", headers=hdr).status_code == 403
        assert (
            client.get(
                f"/api/v1/financial/reports/{rep_a_id}/export?format=csv", headers=hdr
            ).status_code
            == 403
        )
        assert client.get("/api/v1/financial/settlements", headers=hdr).status_code == 403

    # 3. Supplier -> 403 on store expenses, sales summary, store reports & exports
    sup_hdr = tokens["sup1"]
    assert client.get("/api/v1/financial/expenses", headers=sup_hdr).status_code == 403
    assert (
        client.get(
            "/api/v1/financial/sales-summary?period_start=2026-12-05&period_end=2026-12-05",
            headers=sup_hdr,
        ).status_code
        == 403
    )
    assert client.get("/api/v1/financial/reports", headers=sup_hdr).status_code == 403
    assert (
        client.get(
            f"/api/v1/financial/reports/{rep_a_id}/export?format=pdf", headers=sup_hdr
        ).status_code
        == 403
    )
    # Supplier trying to query another supplier's settlements -> 403
    assert (
        client.get(
            f"/api/v1/financial/settlements?supplier_id={ids['sup2']}", headers=sup_hdr
        ).status_code
        == 403
    )

    # 4. Store Admin -> denied on owner-only approval/revision endpoints
    assert (
        client.post(
            f"/api/v1/financial/reports/{rep_a_id}/approve",
            headers=tokens["admin_a"],
            json={},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/financial/reports/{rep_a_id}/revise",
            headers=tokens["admin_a"],
            json={"reason": "Admin tidak boleh merevisi"},
        ).status_code
        == 403
    )

    # 5. Cross-Tenant Isolation: Store B Owner -> 403 on Store A resources & store_id spoofing
    b_hdr = tokens["owner_b"]
    assert client.get(f"/api/v1/financial/expenses/{exp_a_id}", headers=b_hdr).status_code == 403
    assert (
        client.patch(
            f"/api/v1/financial/expenses/{exp_a_id}",
            headers=b_hdr,
            json={"amount": "9999.00"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/financial/expenses/{exp_a_id}/void",
            headers=b_hdr,
            json={"reason": "Cross tenant attempt"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/financial/expenses?store_id={ids['store_a']}",
            headers=b_hdr,
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/financial/sales-summary?period_start=2026-12-05&period_end=2026-12-05"
            f"&store_id={ids['store_a']}",
            headers=b_hdr,
        ).status_code
        == 403
    )
    assert client.get(f"/api/v1/financial/reports/{rep_a_id}", headers=b_hdr).status_code == 403
    assert (
        client.post(f"/api/v1/financial/reports/{rep_a_id}/refresh", headers=b_hdr).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/financial/reports/{rep_a_id}/approve", headers=b_hdr, json={}
        ).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/financial/reports/{rep_a_id}/history", headers=b_hdr).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/financial/reports/{rep_a_id}/export?format=csv", headers=b_hdr
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/financial/reports?store_id={ids['store_a']}", headers=b_hdr
        ).status_code
        == 403
    )


def test_timezone_boundaries_damage_return_policies_and_historical_immutability(
    fin_api_ctx: tuple[
        TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]
    ],
) -> None:
    """Verify WIB day boundaries, damage/return rules & agreement snapshot immutability."""
    client, db_manager, tokens, ids = fin_api_ctx

    # Sale A at 2026-12-03 16:30 UTC = 2026-12-03 23:30 WIB (belongs to 2026-12-03!)
    # Sale B at 2026-12-03 17:15 UTC = 2026-12-04 00:15 WIB (belongs to 2026-12-04, NOT Dec 3!)
    ts_dec3_wib = datetime(2026, 12, 3, 16, 30, tzinfo=UTC)
    ts_dec4_wib = datetime(2026, 12, 3, 17, 15, tzinfo=UTC)

    with db_manager.session_factory() as db:
        p_bakpia = db.get(Product, ids["p_bakpia"])
        b_bakpia = db.get(InventoryBatch, ids["b_bakpia"])
        assert p_bakpia and b_bakpia

        # 4x Bakpia (100k) on Dec 3 WIB -> 80k supplier, 20k store
        _seed_verified_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            sale_number="SL-TZ-DEC3",
            payment_method="cash",
            status="paid",
            completed_at=ts_dec3_wib,
            items=[(p_bakpia, b_bakpia, 4, Decimal("25000.00"))],
        )
        # 2x Bakpia (50k) on Dec 4 WIB -> must NOT appear in Dec 3 report!
        _seed_verified_sale(
            db,
            store_id=ids["store_a"],
            cashier_id=ids["cashier_a"],
            sale_number="SL-TZ-DEC4",
            payment_method="cash",
            status="paid",
            completed_at=ts_dec4_wib,
            items=[(p_bakpia, b_bakpia, 2, Decimal("25000.00"))],
        )
        # 1x customer_return on Dec 3 WIB (deduct_from_sales -> -25k net, -20k sup, -5k store)
        db.add(
            StockMovement(
                store_id=ids["store_a"],
                batch_id=b_bakpia.id,
                product_id=p_bakpia.id,
                supplier_id=ids["sup1"],
                movement_type="customer_return",
                quantity_change=1,
                quantity_before=b_bakpia.remaining_quantity,
                quantity_after=b_bakpia.remaining_quantity + 1,
                reference_type="inventory_adjustment",
                reason="Pelanggan retur 1 kotak",
                actor_id=ids["owner_a"],
                created_at=ts_dec3_wib + timedelta(minutes=5),
            )
        )
        b_bakpia.remaining_quantity += 1
        # 1x damaged on Dec 3 WIB (store_bears_loss -> +20k sup, -20k store commission)
        db.add(
            StockMovement(
                store_id=ids["store_a"],
                batch_id=b_bakpia.id,
                product_id=p_bakpia.id,
                supplier_id=ids["sup1"],
                movement_type="damaged",
                quantity_change=-1,
                quantity_before=b_bakpia.remaining_quantity,
                quantity_after=b_bakpia.remaining_quantity - 1,
                reference_type="inventory_adjustment",
                reason="Kotak penyok saat penataan toko",
                actor_id=ids["owner_a"],
                created_at=ts_dec3_wib + timedelta(minutes=10),
            )
        )
        b_bakpia.remaining_quantity -= 1
        db.commit()

    rep_res = client.post(
        "/api/v1/financial/reports",
        headers=tokens["owner_a"],
        json={
            "report_type": "daily",
            "period_start": "2026-12-03",
            "period_end": "2026-12-03",
        },
    )
    assert rep_res.status_code == 201, rep_res.text
    rep = rep_res.json()
    # Only Dec 3 WIB sale (4 units = 100k gross) included; Dec 4 WIB sale (00:15 WIB) excluded!
    assert rep["verified_transaction_count"] == 1
    assert Decimal(rep["gross_sales"]) == Decimal("100000.00")
    assert Decimal(rep["returns_adjustment_total"]) == Decimal("25000.00")
    assert Decimal(rep["net_sales"]) == Decimal("75000.00")
    # Supplier entitlement: +80k (sale) -20k (return) +20k (store bears damage) = 80k
    # Store commission: +20k (sale) -5k (return) -20k (store bears damage) = -5k (legitimate loss!)
    assert Decimal(rep["supplier_entitlement_total"]) == Decimal("80000.00")
    assert Decimal(rep["store_consignment_commission"]) == Decimal("-5000.00")
    assert Decimal(rep["gross_profit"]) == Decimal("-5000.00")

    # Approve report so historical snapshot is locked
    app_res = client.post(
        f"/api/v1/financial/reports/{rep['id']}/approve",
        headers=tokens["owner_a"],
        json={"approval_note": "Verified Dec 3 WIB closing"},
    )
    assert app_res.status_code == 200

    # Mutate ConsignmentAgreement AFTER approval (80/20 -> 50/50, version 2)
    with db_manager.session_factory() as db:
        ag1 = db.get(ConsignmentAgreement, ids["ag1"])
        assert ag1 is not None
        ag1.terms_data = {
            "supplier_share_percentage": "50.00",
            "store_commission_percentage": "50.00",
        }
        ag1.version = 2
        db.commit()

    # Historical approved report & supplier statement MUST stay 100% immutable!
    reloaded = client.get(f"/api/v1/financial/reports/{rep['id']}", headers=tokens["owner_a"])
    assert reloaded.status_code == 200
    assert Decimal(reloaded.json()["supplier_entitlement_total"]) == Decimal("80000.00")
    st = reloaded.json()["settlement_statements"][0]
    assert st["agreement_snapshots"][0]["version"] == 1
    assert st["agreement_snapshots"][0]["terms_data"]["supplier_share_percentage"] == "80.00"
