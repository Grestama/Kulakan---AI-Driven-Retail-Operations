"""Phase 5 — Batch Inventory, Unit Conversion, FEFO, Ledger Audit & Migration Tests."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.orm import sessionmaker

from app.core.config.settings import Settings, get_settings
from app.core.security.dependencies import AuthContext
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import (
    Base,
    InventoryBatch,
    Product,
    Purchase,
    PurchaseItem,
    StockMovement,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.main import create_app
from app.modules.inventory.adjustment_service import InventoryAdjustmentService
from app.modules.inventory.exceptions import InsufficientStockError, InvalidInventoryDataError
from app.modules.inventory.policy import get_business_today
from app.modules.inventory.schemas import AdjustmentReason, InventoryAdjustmentRequest
from app.modules.inventory.units import convert_to_base_unit
from app.modules.notifications.alert_engine import OperationalAlertEngine
from app.modules.products.validators import ProductStatus

_PW = "Phase5SecretPass123!"
Ctx = tuple[TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]]


@pytest.fixture
def phase5_ctx() -> Generator[Ctx, None, None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase5-batch-inventory-test-signing-key-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    ids: dict[str, uuid.UUID] = {}
    emails: dict[str, str] = {}
    with db_manager.session_factory() as db:
        store_a = Store(name="Warung Kulakan A", status="active", expiry_warning_days=5)
        store_b = Store(name="Warung Kulakan B", status="active", expiry_warning_days=3)
        db.add_all([store_a, store_b])
        db.flush()
        ids["store_a"], ids["store_b"] = store_a.id, store_b.id

        sup_user_a = User(
            store_id=None,
            email="supa@phase5.id",
            full_name="Pemasok A",
            password_hash=hash_password(_PW),
            role=UserRole.SUPPLIER.value,
            is_active=True,
        )
        owner_a = User(
            store_id=store_a.id,
            email="ownera@phase5.id",
            full_name="Pemilik A",
            password_hash=hash_password(_PW),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        owner_b = User(
            store_id=store_b.id,
            email="ownerb@phase5.id",
            full_name="Pemilik B",
            password_hash=hash_password(_PW),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        db.add_all([owner_a, owner_b, sup_user_a])
        db.flush()
        ids["owner_a"], ids["owner_b"], ids["sup_user_a"] = (
            owner_a.id,
            owner_b.id,
            sup_user_a.id,
        )

        sup_a = Supplier(
            store_id=store_a.id,
            user_id=sup_user_a.id,
            supplier_code="SUP-P5-A",
            name="PT Bahan Segar Nusantara",
            normalized_name="pt bahan segar nusantara",
            cooperation_status="active",
        )
        sup_b = Supplier(
            store_id=store_b.id,
            supplier_code="SUP-P5-B",
            name="CV Solo Makmur",
            normalized_name="cv solo makmur",
            cooperation_status="active",
        )
        db.add_all([sup_a, sup_b])
        db.flush()
        ids["sup_a"], ids["sup_b"] = sup_a.id, sup_b.id
        emails = {
            "owner_a": owner_a.email,
            "owner_b": owner_b.email,
            "sup_user_a": sup_user_a.email,
        }

        prod_ayam = Product(
            store_id=store_a.id,
            name="Ayam Fillet",
            normalized_name="ayam fillet",
            category="Protein",
            unit="kg",
            sale_price=Decimal("45000.00"),
            status=ProductStatus.ACTIVE.value,
        )
        prod_tepung = Product(
            store_id=store_a.id,
            name="Tepung Terigu Gram",
            normalized_name="tepung terigu gram",
            category="Bahan Kering",
            unit="g",
            sale_price=Decimal("20.00"),
            status=ProductStatus.ACTIVE.value,
        )
        prod_minyak = Product(
            store_id=store_a.id,
            name="Minyak Goreng",
            normalized_name="minyak goreng",
            category="Minyak",
            unit="ml",
            sale_price=Decimal("25.00"),
            status=ProductStatus.ACTIVE.value,
        )
        prod_telur = Product(
            store_id=store_a.id,
            name="Telur Ayam PCS",
            normalized_name="telur ayam pcs",
            category="Protein",
            unit="pcs",
            sale_price=Decimal("2500.00"),
            status=ProductStatus.ACTIVE.value,
        )
        db.add_all([prod_ayam, prod_tepung, prod_minyak, prod_telur])
        db.flush()
        ids["prod_ayam"] = prod_ayam.id
        ids["prod_tepung"] = prod_tepung.id
        ids["prod_minyak"] = prod_minyak.id
        ids["prod_telur"] = prod_telur.id
        db.commit()

    headers: dict[str, dict[str, str]] = {}
    with TestClient(app) as client:
        for k, email in emails.items():
            resp = client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
            assert resp.status_code == 200, resp.text
            headers[k] = {"Authorization": f"Bearer {resp.json()['access_token']}"}
        yield client, db_manager, headers, ids

    db_manager.dispose()


@pytest.mark.unit
def test_exact_decimal_unit_conversions_and_incompatible_guard() -> None:
    """Validate Decimal conversions across mass, volume, count, packaging, and strict rejects."""
    r1 = convert_to_base_unit(
        2,
        "kg",
        "g",
        unit_cost=Decimal("50000.00"),
    )
    assert r1.base_quantity == 2000
    assert r1.conversion_factor == Decimal("1000")
    assert r1.base_unit_cost == Decimal("50.00")

    r2 = convert_to_base_unit(3, "liter", "ml", unit_cost=Decimal("30000.00"))
    assert r2.base_quantity == 3000
    assert r2.base_unit_cost == Decimal("30.00")

    r3 = convert_to_base_unit(2, "lusin", "pcs")
    assert r3.base_quantity == 24

    r4 = convert_to_base_unit(4, "box", "kotak")
    assert r4.base_quantity == 4

    r5 = convert_to_base_unit(2, "dus", "pcs", unit_cost=Decimal("120000.00"), pack_size=12)
    assert r5.base_quantity == 24
    assert r5.base_unit_cost == Decimal("10000.00")

    # Reject mass <-> volume without density
    with pytest.raises(InvalidInventoryDataError, match="densitas"):
        convert_to_base_unit(1, "kg", "liter")

    # Reject packaging -> pcs without pack_size
    with pytest.raises(InvalidInventoryDataError, match="pack_size"):
        convert_to_base_unit(2, "dus", "pcs")

    # Reject fractional outcome without truncation
    with pytest.raises(InvalidInventoryDataError, match="pecahan"):
        convert_to_base_unit(500, "g", "kg")

    # Reject Python float inputs
    with pytest.raises(InvalidInventoryDataError, match="float"):
        convert_to_base_unit(1.5, "kg", "g")  # type: ignore[arg-type]


@pytest.mark.unit
def test_confirmed_purchase_lot_split_idempotency_and_unconfirmed_guard(
    phase5_ctx: Ctx,
) -> None:
    """Draft purchases cannot post; confirmed split lots trace purchase, stay idempotent."""
    client, db_manager, headers, ids = phase5_ctx
    owner_a = headers["owner_a"]
    today = get_business_today("Asia/Jakarta")

    # 1. Unconfirmed draft purchase blocked with 409
    with db_manager.session_factory() as db:
        draft_po = Purchase(
            store_id=ids["store_a"],
            supplier_id=ids["sup_a"],
            purchase_number="PO-DRAFT-001",
            status="draft",
            source_type="manual",
            inventory_posting_status="not_posted",
            created_by=ids["owner_a"],
        )
        db.add(draft_po)
        db.flush()
        db.add(
            PurchaseItem(
                store_id=ids["store_a"],
                purchase_id=draft_po.id,
                product_id=ids["prod_ayam"],
                line_number=1,
                normalized_item_name="Ayam Fillet",
                quantity=5,
                unit="kg",
                mapping_status="mapped",
            )
        )
        db.commit()
        draft_id = draft_po.id

    draft_resp = client.post(f"/api/v1/purchases/{draft_id}/post-to-inventory", headers=owner_a)
    assert draft_resp.status_code == 409

    # 2. Confirmed manual purchase of 25 kg Ayam + 2 dus Telur
    po_resp = client.post(
        "/api/v1/purchases",
        headers={**owner_a, "Idempotency-Key": "p5-po-1"},
        json={
            "supplier_id": str(ids["sup_a"]),
            "invoice_number": "INV-P5-100",
            "transaction_date": today.isoformat(),
            "post_to_inventory": False,
            "items": [
                {
                    "product_name": "Ayam Fillet",
                    "product_id": str(ids["prod_ayam"]),
                    "quantity": 25,
                    "unit": "kg",
                    "unit_price": "40000.00",
                    "expiration_status": "unknown_needs_inspection",
                },
                {
                    "product_name": "Telur Ayam PCS",
                    "product_id": str(ids["prod_telur"]),
                    "quantity": 2,
                    "unit": "dus",
                    "unit_price": "240000.00",
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=10)).isoformat(),
                },
            ],
        },
    )
    assert po_resp.status_code == 201, po_resp.text
    po = po_resp.json()
    ayam_item_id = po["items"][0]["id"]
    telur_item_id = po["items"][1]["id"]

    # Bad split sum (10 + 10 != 25) rejected with 422
    bad_split = client.post(
        f"/api/v1/purchases/{po['id']}/post-to-inventory",
        headers=owner_a,
        json={
            "item_splits": [
                {
                    "purchase_item_id": ayam_item_id,
                    "lots": [
                        {
                            "quantity": 10,
                            "expiration_status": "known",
                            "expiration_date": (today + timedelta(days=4)).isoformat(),
                        },
                        {
                            "quantity": 10,
                            "expiration_status": "known",
                            "expiration_date": (today + timedelta(days=12)).isoformat(),
                        },
                    ],
                }
            ]
        },
    )
    assert bad_split.status_code == 422

    # Valid split (10 + 15 = 25) + dus pack_size=120 pcs -> 240 pcs at Rp 2.000/pcs
    split_payload = {
        "item_splits": [
            {
                "purchase_item_id": ayam_item_id,
                "lots": [
                    {
                        "quantity": 10,
                        "expiration_status": "known",
                        "expiration_date": (today + timedelta(days=4)).isoformat(),
                    },
                    {
                        "quantity": 15,
                        "expiration_status": "known",
                        "expiration_date": (today + timedelta(days=12)).isoformat(),
                    },
                ],
            }
        ],
        "item_pack_sizes": {telur_item_id: "120"},
    }
    post_ok = client.post(
        f"/api/v1/purchases/{po['id']}/post-to-inventory",
        headers=owner_a,
        json=split_payload,
    )
    assert post_ok.status_code == 200, post_ok.text
    posted = post_ok.json()
    assert posted["inventory_posting_status"] == "posted_to_inventory"
    assert len(posted["items"][0]["batch_ids"]) == 2

    # Idempotent replay returns exact same batches without duplicating
    replay = client.post(
        f"/api/v1/purchases/{po['id']}/post-to-inventory",
        headers=owner_a,
        json=split_payload,
    )
    assert replay.status_code == 200
    assert replay.json()["items"][0]["batch_ids"] == posted["items"][0]["batch_ids"]

    # Conflicting re-split raises 409 Conflict
    conflict = client.post(
        f"/api/v1/purchases/{po['id']}/post-to-inventory",
        headers=owner_a,
        json={
            "item_splits": [
                {
                    "purchase_item_id": ayam_item_id,
                    "lots": [
                        {
                            "quantity": 12,
                            "expiration_status": "known",
                            "expiration_date": (today + timedelta(days=4)).isoformat(),
                        },
                        {
                            "quantity": 13,
                            "expiration_status": "known",
                            "expiration_date": (today + timedelta(days=12)).isoformat(),
                        },
                    ],
                }
            ]
        },
    )
    assert conflict.status_code == 409

    # Verify products summary & batch lineage
    summary = client.get(
        f"/api/v1/inventory/products/summary?product_id={ids['prod_ayam']}",
        headers=owner_a,
    )
    assert summary.status_code == 200, summary.text
    ayam_row = summary.json()["items"][0]
    assert ayam_row["total_remaining_quantity"] == 25
    assert [b["initial_quantity"] for b in ayam_row["batches"]] == [10, 15]
    assert all(b["purchase_id"] == po["id"] for b in ayam_row["batches"])
    assert all(b["origin_classification"] == "verified_purchase" for b in ayam_row["batches"])
    assert ayam_row["batches"][0]["purchase_number"] == po["purchase_number"]

    # Verify unit conversion snapshot on Telur batch
    telur_batches = client.get(
        f"/api/v1/inventory/batches?product_id={ids['prod_telur']}",
        headers=owner_a,
    ).json()["items"]
    assert len(telur_batches) == 1
    assert telur_batches[0]["initial_quantity"] == 240
    assert Decimal(telur_batches[0]["transaction_quantity"]) == Decimal("2")
    assert telur_batches[0]["transaction_unit"] == "dus"
    assert Decimal(telur_batches[0]["unit_cost"]) == Decimal("2000.00")


@pytest.mark.unit
def test_fefo_six_bucket_priority_expiry_overview_and_alerts(phase5_ctx: Ctx) -> None:
    """Verify 6-tier FEFO ordering, null-expiry honesty, 4-bucket overview & alert cleanup."""
    client, db_manager, headers, ids = phase5_ctx
    owner_a = headers["owner_a"]
    today = get_business_today("Asia/Jakarta")

    # Seed batches spanning all buckets (using ORM directly for expired date testing)
    with db_manager.session_factory() as db:

        def _add_batch(
            code: str,
            qty: int,
            *,
            exp_status: str,
            exp_date: date | None,
            status_val: str,
            received_hours_ago: int,
            source_type: str = "store_owned",
            supplier_id: uuid.UUID | None = None,
        ) -> uuid.UUID:
            b = InventoryBatch(
                store_id=ids["store_a"],
                product_id=ids["prod_ayam"],
                supplier_id=supplier_id,
                batch_code=code,
                source_type=source_type,
                origin_classification=(
                    "verified_consignment" if source_type == "consignment" else "manual_intake"
                ),
                product_name_snapshot="Ayam Fillet",
                unit_snapshot="kg",
                received_at=datetime.now(UTC) - timedelta(hours=received_hours_ago),
                initial_quantity=qty,
                remaining_quantity=qty,
                expiry_date=exp_date,
                expiration_status=exp_status,
                requires_expiry_inspection=(exp_status == "unknown_needs_inspection"),
                status=status_val,
            )
            db.add(b)
            db.flush()
            if qty > 0:
                db.add(
                    StockMovement(
                        store_id=ids["store_a"],
                        batch_id=b.id,
                        product_id=ids["prod_ayam"],
                        supplier_id=supplier_id,
                        movement_type="stock_in",
                        quantity_change=qty,
                        quantity_before=0,
                        quantity_after=qty,
                        unit_snapshot="kg",
                        reference_type="manual_intake",
                        reference_id=str(b.id),
                    )
                )
            return b.id

        _add_batch(
            "B-EXP",
            3,
            exp_status="known",
            exp_date=today - timedelta(days=1),
            status_val="active",
            received_hours_ago=50,
            source_type="consignment",
            supplier_id=ids["sup_a"],
        )
        _add_batch(
            "B-TODAY",
            4,
            exp_status="known",
            exp_date=today,
            status_val="active",
            received_hours_ago=30,
        )
        _add_batch(
            "B-NEAR-LATER-RECV",
            5,
            exp_status="known",
            exp_date=today + timedelta(days=2),
            status_val="active",
            received_hours_ago=5,
        )
        _add_batch(
            "B-NEAR-EARLY-RECV",
            6,
            exp_status="known",
            exp_date=today + timedelta(days=2),
            status_val="active",
            received_hours_ago=40,
        )
        _add_batch(
            "B-SAFE",
            10,
            exp_status="known",
            exp_date=today + timedelta(days=15),
            status_val="active",
            received_hours_ago=10,
        )
        _add_batch(
            "B-UNK",
            7,
            exp_status="unknown_needs_inspection",
            exp_date=None,
            status_val="pending_inspection",
            received_hours_ago=60,
        )
        _add_batch(
            "B-NA",
            8,
            exp_status="not_applicable",
            exp_date=None,
            status_val="active",
            received_hours_ago=70,
        )
        db.commit()

    # Check FEFO sorted list:
    # expired -> expires_today -> near(early) -> near(later) -> safe -> unk -> na
    list_resp = client.get("/api/v1/inventory/batches", headers=owner_a)
    assert list_resp.status_code == 200
    codes = [b["batch_code"] for b in list_resp.json()["items"]]
    assert codes == [
        "B-EXP",
        "B-TODAY",
        "B-NEAR-EARLY-RECV",
        "B-NEAR-LATER-RECV",
        "B-SAFE",
        "B-UNK",
        "B-NA",
    ]
    unk_item = next(b for b in list_resp.json()["items"] if b["batch_code"] == "B-UNK")
    assert unk_item["expiry_date"] is None
    assert unk_item["fefo_priority_bucket"] == "unknown_expiry"
    assert unk_item["is_allocatable"] is False

    # FEFO plan stays strictly read-only and prioritizes B-TODAY over B-NEAR & B-SAFE
    plan_resp = client.post(
        "/api/v1/inventory/fefo/plan",
        headers=owner_a,
        json={"product_id": str(ids["prod_ayam"]), "quantity": 12},
    )
    assert plan_resp.status_code == 200
    alloc_codes = [a["batch_code"] for a in plan_resp.json()["allocations"]]
    assert alloc_codes == ["B-TODAY", "B-NEAR-EARLY-RECV", "B-NEAR-LATER-RECV"]

    # Check 4-bucket expiry overview
    ov = client.get("/api/v1/inventory/expiry/overview", headers=owner_a).json()
    assert ov["counts"] == {
        "expired": 1,
        "expires_today": 1,
        "near_expiry": 2,
        "unknown_expiry": 1,
    }

    # OperationalAlertEngine deduplication + resolution when depleted to 0
    with db_manager.session_factory() as db:
        eng = OperationalAlertEngine(db)
        st1 = eng.evaluate_expiry_alerts(ids["store_a"], as_of_date=today)
        st2 = eng.evaluate_expiry_alerts(ids["store_a"], as_of_date=today)
        assert st1.created > 0
        assert st2.created == 0
        assert st2.deduplicated >= st1.created
        db.commit()

        # Zero out B-TODAY -> alert auto-resolves
        db.execute(
            text(
                "UPDATE inventory_batches SET remaining_quantity = 0, status = 'depleted' "
                "WHERE batch_code = 'B-TODAY'"
            )
        )
        db.commit()
        st3 = eng.evaluate_expiry_alerts(ids["store_a"], as_of_date=today)
        assert st3.resolved >= 1
        db.commit()


@pytest.mark.unit
def test_adjustments_immutability_reconciliation_and_isolation(phase5_ctx: Ctx) -> None:
    """Verify manual_in/out mandatory reason, append-only StockMovement, reconciliation & RBAC."""
    client, db_manager, headers, ids = phase5_ctx
    owner_a = headers["owner_a"]
    owner_b = headers["owner_b"]
    sup_user_a = headers["sup_user_a"]
    today = get_business_today("Asia/Jakarta")

    # Create a clean store-owned batch via API with unit conversion (5 kg -> 5000 g Tepung)
    b_resp = client.post(
        "/api/v1/inventory/batches",
        headers=owner_a,
        json={
            "product_id": str(ids["prod_tepung"]),
            "quantity": 5,
            "unit": "kg",
            "unit_cost": "12000.00",
            "expiration_status": "known",
            "expiry_date": (today + timedelta(days=20)).isoformat(),
        },
    )
    assert b_resp.status_code == 201, b_resp.text
    batch_id = b_resp.json()["id"]
    assert b_resp.json()["initial_quantity"] == 5000
    assert b_resp.json()["unit_snapshot"] == "g"

    # manual_out without description >= 3 chars fails with 422
    no_reason = client.post(
        "/api/v1/inventory/adjustments",
        headers=owner_a,
        json={
            "batch_id": batch_id,
            "adjustment_reason": "manual_out",
            "quantity_change": -500,
            "description": "no",
        },
    )
    assert no_reason.status_code == 422

    # Valid manual_out (-500 g -> 4500 g) and manual_in (+250 g -> 4750 g)
    adj_out = client.post(
        "/api/v1/inventory/adjustments",
        headers=owner_a,
        json={
            "batch_id": batch_id,
            "adjustment_reason": "manual_out",
            "quantity_change": -500,
            "description": "Timbangan ulang karung bocor",
        },
    )
    assert adj_out.status_code == 201
    assert adj_out.json()["quantity_after"] == 4500
    assert adj_out.json()["unit_snapshot"] == "g"

    adj_in = client.post(
        "/api/v1/inventory/adjustments",
        headers=owner_a,
        json={
            "batch_id": batch_id,
            "adjustment_reason": "manual_in",
            "quantity_change": 250,
            "description": "Selisih lebih hasil opname rak",
        },
    )
    assert adj_in.status_code == 201
    assert adj_in.json()["quantity_after"] == 4750

    # Negative stock blocked
    over_out = client.post(
        "/api/v1/inventory/adjustments",
        headers=owner_a,
        json={
            "batch_id": batch_id,
            "adjustment_reason": "manual_out",
            "quantity_change": -5000,
            "description": "Tidak boleh negatif",
        },
    )
    assert over_out.status_code == 409

    # Balanced reconciliation report
    rec1 = client.get("/api/v1/inventory/reconciliation", headers=owner_a)
    assert rec1.status_code == 200
    assert rec1.json()["is_balanced"] is True

    # ORM append-only immutability on StockMovement + SQL drift detection
    with db_manager.session_factory() as db:
        mv = db.scalars(select(StockMovement)).first()
        assert mv is not None
        mv.quantity_change = 999
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()

        mv2 = db.scalars(select(StockMovement)).first()
        assert mv2 is not None
        db.delete(mv2)
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()

        db.execute(
            update(InventoryBatch)
            .where(InventoryBatch.id == uuid.UUID(batch_id))
            .values(remaining_quantity=999)
        )
        db.commit()

    rec2 = client.get("/api/v1/inventory/reconciliation", headers=owner_a)
    assert rec2.status_code == 200
    assert rec2.json()["is_balanced"] is False
    assert len(rec2.json()["discrepancies"]) == 1

    # Tenant & supplier isolation checks
    assert client.get("/api/v1/inventory/reconciliation", headers=sup_user_a).status_code == 403
    assert client.get(f"/api/v1/inventory/batches/{batch_id}", headers=owner_b).status_code == 403
    sup_overview = client.get("/api/v1/inventory/products/summary", headers=sup_user_a)
    assert sup_overview.status_code == 200
    # Store-owned Tepung batch must not leak to supplier
    assert all(
        b["source_type"] == "consignment"
        for it in sup_overview.json()["items"]
        for b in it["batches"]
    )


@pytest.mark.unit
def test_concurrent_adjustments_never_produce_negative_stock(tmp_path: Path) -> None:
    """Two concurrent -15 deductions on a 20-unit batch allow strictly 1 winner (no negative)."""
    db_path = tmp_path / "conc_p5.db"
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )
    Base.metadata.create_all(engine)
    session_local = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with session_local() as db:
        store = Store(name="Conc Store", status="active")
        db.add(store)
        db.flush()
        owner = User(
            store_id=store.id,
            email="conc@phase5.id",
            full_name="Conc Owner",
            password_hash="$argon2id$dummy",
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        prod = Product(
            store_id=store.id,
            name="Gula",
            normalized_name="gula",
            category="Bahan",
            unit="kg",
            sale_price=Decimal("15000.00"),
            status="active",
        )
        db.add_all([owner, prod])
        db.flush()
        batch = InventoryBatch(
            store_id=store.id,
            product_id=prod.id,
            batch_code="BTH-CONC-1",
            source_type="store_owned",
            origin_classification="manual_intake",
            product_name_snapshot="Gula",
            unit_snapshot="kg",
            received_at=datetime.now(UTC),
            initial_quantity=20,
            remaining_quantity=20,
            expiration_status="not_applicable",
            requires_expiry_inspection=False,
            status="active",
        )
        db.add(batch)
        db.commit()
        actor = AuthContext(
            user_id=owner.id,
            session_id=uuid.uuid4(),
            store_id=store.id,
            role=UserRole.STORE_OWNER,
            permissions=get_permissions_for_role(UserRole.STORE_OWNER),
            email=owner.email,
            full_name=owner.full_name,
            is_active=True,
        )
        batch_id = batch.id

    def _deduct(idx: int) -> str:
        with session_local() as sess:
            svc = InventoryAdjustmentService(sess)
            try:
                svc.adjust_stock(
                    actor,
                    InventoryAdjustmentRequest(
                        batch_id=batch_id,
                        adjustment_reason=AdjustmentReason.MANUAL_OUT,
                        quantity_change=-15,
                        description=f"Concurrent deduct #{idx}",
                    ),
                )
                return "ok"
            except InsufficientStockError:
                return "insufficient"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_deduct, [1, 2]))

    assert sorted(results) == ["insufficient", "ok"]
    with session_local() as db:
        fresh = db.get(InventoryBatch, batch_id)
        assert fresh is not None
        assert fresh.remaining_quantity == 5
    engine.dispose()


@pytest.mark.unit
def test_migration_0015_backfills_legacy_and_purchase_safely_without_fake_dates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Seed rows at rev 0014, upgrade to 0015, verify origin/unit backfill, then downgrade."""
    db_file = tmp_path / "backfill_0015.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", sqlite_url)
    get_settings.cache_clear()
    assert get_settings().alembic_database_url == sqlite_url

    backend_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_root / "alembic.ini"))
    command.upgrade(cfg, "20261209_0014")

    engine = create_engine(sqlite_url)
    store_id = uuid.uuid4().hex
    prod_id = uuid.uuid4().hex
    sup_id = uuid.uuid4().hex
    ag_id = uuid.uuid4().hex
    rcp_id = uuid.uuid4().hex
    rcp_item_id = uuid.uuid4().hex
    po_id = uuid.uuid4().hex
    po_item_id = uuid.uuid4().hex
    legacy_bid = uuid.uuid4().hex
    purchase_bid = uuid.uuid4().hex
    cons_bid = uuid.uuid4().hex
    mv_legacy_id = uuid.uuid4().hex
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stores (id, name, status, timezone, expiry_warning_days) "
                    "VALUES (:id, 'Mig Store', 'active', 'Asia/Jakarta', 3)"
                ),
                {"id": store_id},
            )
            conn.execute(
                text(
                    "INSERT INTO products (id, store_id, name, normalized_name, category, unit, "
                    "sale_price, status) VALUES (:id, :sid, 'Gula Legacy', 'gula legacy', "
                    "'Bahan', 'kg', 15000.00, 'active')"
                ),
                {"id": prod_id, "sid": store_id},
            )
            conn.execute(
                text(
                    "INSERT INTO suppliers (id, store_id, supplier_code, name, normalized_name, "
                    "cooperation_status) VALUES (:id, :sid, 'SUP-MIG', 'Mitra Mig', 'mitra mig', "
                    "'active')"
                ),
                {"id": sup_id, "sid": store_id},
            )
            conn.execute(
                text(
                    "INSERT INTO consignment_agreements (id, store_id, supplier_id, "
                    "agreement_number, terms_summary, terms_data, effective_from, status) "
                    "VALUES (:id, :sid, :sup, 'AGR-MIG-1', 'Ringkasan konsinyasi', '{}', "
                    "'2026-12-01', 'active')"
                ),
                {"id": ag_id, "sid": store_id, "sup": sup_id},
            )
            conn.execute(
                text(
                    "INSERT INTO consignment_receipts (id, store_id, supplier_id, agreement_id, "
                    "receipt_number, received_at, status, inventory_posting_status) "
                    "VALUES (:id, :sid, :sup, :ag, 'RCP-MIG-1', '2026-12-05 10:00:00', "
                    "'confirmed', 'posted')"
                ),
                {"id": rcp_id, "sid": store_id, "sup": sup_id, "ag": ag_id},
            )
            conn.execute(
                text(
                    "INSERT INTO consignment_receipt_items (id, receipt_id, product_id, "
                    "line_number, product_name_snapshot, unit_snapshot, quantity, "
                    "expiration_status, requires_expiry_inspection) "
                    "VALUES (:id, :rcp, :pid, 1, 'Gula Legacy', 'kg', 10, "
                    "'unknown_needs_inspection', 1)"
                ),
                {"id": rcp_item_id, "rcp": rcp_id, "pid": prod_id},
            )
            # 1. Legacy stock without purchase or consignment and NULL expiry
            conn.execute(
                text(
                    "INSERT INTO inventory_batches (id, store_id, product_id, batch_code, "
                    "source_type, product_name_snapshot, unit_snapshot, received_at, "
                    "initial_quantity, remaining_quantity, expiry_date, expiration_status, "
                    "requires_expiry_inspection, status) "
                    "VALUES (:id, :sid, :pid, 'B-LEG-1', 'store_owned', 'Gula Legacy', 'kg', "
                    "'2026-12-01 08:00:00', 12, 12, NULL, 'unknown_needs_inspection', 1, "
                    "'pending_inspection')"
                ),
                {"id": legacy_bid, "sid": store_id, "pid": prod_id},
            )
            # 2. Pre-Phase-5 purchase batch linked via purchase_items.inventory_batch_id
            conn.execute(
                text(
                    "INSERT INTO inventory_batches (id, store_id, product_id, supplier_id, "
                    "batch_code, source_type, product_name_snapshot, unit_snapshot, received_at, "
                    "initial_quantity, remaining_quantity, expiry_date, expiration_status, "
                    "requires_expiry_inspection, status) "
                    "VALUES (:id, :sid, :pid, :sup, 'B-PUR-1', 'store_owned', 'Gula Legacy', "
                    "'kg', '2026-12-02 08:00:00', 8, 8, NULL, 'not_applicable', 0, 'active')"
                ),
                {"id": purchase_bid, "sid": store_id, "pid": prod_id, "sup": sup_id},
            )
            conn.execute(
                text(
                    "INSERT INTO purchases (id, store_id, supplier_id, purchase_number, status, "
                    "source_type, inventory_posting_status) "
                    "VALUES (:id, :sid, :sup, 'PO-MIG-1', 'confirmed', 'manual', "
                    "'posted_to_inventory')"
                ),
                {"id": po_id, "sid": store_id, "sup": sup_id},
            )
            conn.execute(
                text(
                    "INSERT INTO purchase_items (id, store_id, purchase_id, product_id, "
                    "inventory_batch_id, line_number, normalized_item_name, quantity, unit, "
                    "expiration_status, expiry_source, entry_source, mapping_status) "
                    "VALUES (:id, :sid, :po, :pid, :bid, 1, 'Gula Legacy', 8, 'kg', "
                    "'not_applicable', 'none', 'manual', 'mapped')"
                ),
                {
                    "id": po_item_id,
                    "sid": store_id,
                    "po": po_id,
                    "pid": prod_id,
                    "bid": purchase_bid,
                },
            )
            # 3. Consignment batch
            conn.execute(
                text(
                    "INSERT INTO inventory_batches (id, store_id, product_id, supplier_id, "
                    "consignment_receipt_id, consignment_receipt_item_id, batch_code, "
                    "source_type, product_name_snapshot, unit_snapshot, received_at, "
                    "initial_quantity, remaining_quantity, expiry_date, expiration_status, "
                    "requires_expiry_inspection, status) "
                    "VALUES (:id, :sid, :pid, :sup, :rcp, :rcpi, 'B-CNS-1', 'consignment', "
                    "'Gula Legacy', 'kg', '2026-12-03 08:00:00', 10, 10, NULL, "
                    "'unknown_needs_inspection', 1, 'pending_inspection')"
                ),
                {
                    "id": cons_bid,
                    "sid": store_id,
                    "pid": prod_id,
                    "sup": sup_id,
                    "rcp": rcp_id,
                    "rcpi": rcp_item_id,
                },
            )
            conn.execute(
                text(
                    "INSERT INTO stock_movements (id, store_id, batch_id, product_id, "
                    "movement_type, quantity_change, quantity_before, quantity_after, "
                    "reference_type) "
                    "VALUES (:id, :sid, :bid, :pid, 'stock_in', 12, 0, 12, 'manual_intake')"
                ),
                {"id": mv_legacy_id, "sid": store_id, "bid": legacy_bid, "pid": prod_id},
            )
    finally:
        engine.dispose()

    command.upgrade(cfg, "20261209_0015")
    engine_up = create_engine(sqlite_url)
    try:
        with engine_up.connect() as conn:
            rows = {
                row[0]: row
                for row in conn.execute(
                    text(
                        "SELECT id, origin_classification, purchase_id, purchase_item_id, "
                        "expiry_date, transaction_quantity, transaction_unit FROM inventory_batches"
                    )
                )
            }
            assert len(rows) == 3
            assert rows[legacy_bid][1] == "legacy_unclassified"
            assert rows[legacy_bid][2] is None
            assert rows[legacy_bid][4] is None  # Never fabricated expiry_date!
            assert rows[purchase_bid][1] == "verified_purchase"
            assert str(rows[purchase_bid][2]).replace("-", "") == po_id.replace("-", "")
            assert str(rows[purchase_bid][3]).replace("-", "") == po_item_id.replace("-", "")
            assert rows[cons_bid][1] == "verified_consignment"
            mv_unit = conn.execute(
                text("SELECT unit_snapshot FROM stock_movements WHERE id = :id"),
                {"id": mv_legacy_id},
            ).scalar()
            assert mv_unit == "kg"
    finally:
        engine_up.dispose()

    command.downgrade(cfg, "20261209_0014")
    engine_dn = create_engine(sqlite_url)
    try:
        with engine_dn.connect() as conn:
            count = conn.execute(text("SELECT COUNT(*) FROM inventory_batches")).scalar()
            assert count == 3
    finally:
        engine_dn.dispose()
        get_settings.cache_clear()
