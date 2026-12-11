"""Phase 7 — Procurement Intelligence, Stock Snapshot, Shopping Lists & Price Alerts Tests."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.db.models import (
    Base,
    InventoryBatch,
    Product,
    Purchase,
    PurchaseItem,
    Recipe,
    RecipeIngredient,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.main import create_app

_PW = "Phase7ProcurePass123!"
Ctx = tuple[TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]]


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def phase7_ctx() -> Generator[Ctx, None, None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase7-procurement-test-signing-key-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    ids: dict[str, uuid.UUID] = {}
    with db_manager.session_factory() as db:
        store_a = Store(name="Warung Procurement A", status="active")
        store_b = Store(name="Warung Procurement B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        owner_a = User(
            store_id=store_a.id,
            full_name="Owner A",
            email="owner.a@phase7.kulakan.id",
            password_hash=hash_password(_PW),
            role="store_owner",
            is_active=True,
            account_status="active",
        )
        owner_b = User(
            store_id=store_b.id,
            full_name="Owner B",
            email="owner.b@phase7.kulakan.id",
            password_hash=hash_password(_PW),
            role="store_owner",
            is_active=True,
            account_status="active",
        )
        db.add_all([owner_a, owner_b])
        db.flush()

        sup_a = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-A",
            name="Pemasok Jaya",
            normalized_name="pemasok jaya",
            cooperation_status="active",
        )
        sup_b = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-B",
            name="Pemasok Murah",
            normalized_name="pemasok murah",
            cooperation_status="active",
        )
        db.add_all([sup_a, sup_b])
        db.flush()

        ayam = Product(
            store_id=store_a.id,
            name="Ayam Filleti",
            normalized_name="ayam filleti",
            category="Protein",
            unit="gram",
            catalog_type="ingredient",
            sale_price=Decimal("0"),
            min_stock_threshold=2000,
            target_stock_level=5000,
            preferred_supplier_id=sup_a.id,
            default_purchase_unit="kg",
            status="active",
            created_by=owner_a.id,
        )
        soto = Product(
            store_id=store_a.id,
            name="Soto Ayam",
            normalized_name="soto ayam",
            category="Menu",
            unit="porsi",
            catalog_type="menu",
            sale_price=Decimal("20000"),
            status="active",
            created_by=owner_a.id,
        )
        db.add_all([ayam, soto])
        db.flush()

        now = datetime.now(UTC)
        today = now.date()
        # Usable batch: 1000g; Expired batch: 3000g (must NOT count as usable!)
        b_ok = InventoryBatch(
            store_id=store_a.id,
            product_id=ayam.id,
            batch_code="AYM-OK",
            source_type="store_owned",
            origin_classification="verified_purchase",
            product_name_snapshot="Ayam Filleti",
            unit_snapshot="gram",
            received_at=now - timedelta(days=1),
            initial_quantity=1000,
            remaining_quantity=1000,
            unit_cost=Decimal("35.00"),
            expiry_date=today + timedelta(days=5),
            expiration_status="known",
            status="active",
        )
        b_exp = InventoryBatch(
            store_id=store_a.id,
            product_id=ayam.id,
            batch_code="AYM-EXP",
            source_type="store_owned",
            origin_classification="verified_purchase",
            product_name_snapshot="Ayam Filleti",
            unit_snapshot="gram",
            received_at=now - timedelta(days=10),
            initial_quantity=3000,
            remaining_quantity=3000,
            unit_cost=Decimal("35.00"),
            expiry_date=today - timedelta(days=2),
            expiration_status="known",
            status="active",  # Date passed -> snapshot MUST classify as expired!
        )
        db.add_all([b_ok, b_exp])

        # Two confirmed purchases from sup_a (Rp 35,000/kg -> Rp 40,000/kg = +14.29% increase!)
        # + one draft purchase (MUST NOT count as incoming stock or price history!)
        p1 = Purchase(
            store_id=store_a.id,
            supplier_id=sup_a.id,
            purchase_number="PUR-001",
            transaction_date=today - timedelta(days=7),
            status="confirmed",
            source_type="manual",
            inventory_posting_status="posted_to_inventory",
            confirmed_at=now - timedelta(days=7),
        )
        p2 = Purchase(
            store_id=store_a.id,
            supplier_id=sup_a.id,
            purchase_number="PUR-002",
            transaction_date=today - timedelta(days=1),
            status="confirmed",
            source_type="manual",
            inventory_posting_status="not_posted",  # Confirmed incoming 1 kg = 1000g!
            confirmed_at=now - timedelta(days=1),
        )
        p_draft = Purchase(
            store_id=store_a.id,
            supplier_id=sup_b.id,
            purchase_number="PUR-DRAFT",
            transaction_date=today,
            status="draft",
            source_type="manual",
            inventory_posting_status="not_posted",
        )
        db.add_all([p1, p2, p_draft])
        db.flush()

        db.add_all(
            [
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=p1.id,
                    product_id=ayam.id,
                    inventory_batch_id=b_ok.id,
                    line_number=1,
                    normalized_item_name="ayam filleti",
                    quantity=2,
                    unit="kg",
                    unit_price=Decimal("35000.00"),
                    subtotal=Decimal("70000.00"),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                ),
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=p2.id,
                    product_id=ayam.id,
                    inventory_batch_id=None,  # Confirmed incoming unposted: 1 kg = 1000g
                    line_number=1,
                    normalized_item_name="ayam filleti",
                    quantity=1,
                    unit="kg",
                    unit_price=Decimal("40000.00"),
                    subtotal=Decimal("40000.00"),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                ),
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=p_draft.id,
                    product_id=ayam.id,
                    inventory_batch_id=None,
                    line_number=1,
                    normalized_item_name="ayam filleti",
                    quantity=10,
                    unit="kg",
                    unit_price=Decimal("99000.00"),
                    subtotal=Decimal("990000.00"),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                ),
            ]
        )

        # Active recipe for Soto Ayam: 200g Ayam per porsi -> 1000g usable => 5 porsi max
        rec = Recipe(
            store_id=store_a.id,
            menu_product_id=soto.id,
            recipe_version=1,
            output_quantity=Decimal("1.000"),
            output_unit="porsi",
            status="active",
            is_complete=True,
        )
        db.add(rec)
        db.flush()
        db.add(
            RecipeIngredient(
                store_id=store_a.id,
                recipe_id=rec.id,
                ingredient_product_id=ayam.id,
                line_number=1,
                quantity=Decimal("200.000"),
                unit="gram",
            )
        )
        db.commit()

        ids.update(
            {
                "store_a": store_a.id,
                "store_b": store_b.id,
                "ayam": ayam.id,
                "soto": soto.id,
                "sup_a": sup_a.id,
                "p2": p2.id,
            }
        )

    with TestClient(app) as client:
        headers = {
            "owner_a": _login(client, "owner.a@phase7.kulakan.id"),
            "owner_b": _login(client, "owner.b@phase7.kulakan.id"),
        }
        yield client, db_manager, headers, ids

    db_manager.dispose()


@pytest.mark.unit
def test_stock_snapshot_restock_shopping_list_price_alerts_and_capacity(
    phase7_ctx: Ctx,
) -> None:
    client, db_manager, headers, ids = phase7_ctx
    h_a = headers["owner_a"]
    h_b = headers["owner_b"]

    # 1. Stock Snapshot: usable=1000, expired=3000, confirmed_incoming=1000 (draft excluded!)
    snap = client.get("/api/v1/procurement/stock-snapshot", headers=h_a)
    assert snap.status_code == 200, snap.text
    ayam_snap = next(i for i in snap.json()["items"] if i["product_id"] == str(ids["ayam"]))
    assert ayam_snap["total_physical_stock"] == 4000
    assert ayam_snap["usable_stock"] == 1000
    assert ayam_snap["expired_stock"] == 3000
    assert ayam_snap["confirmed_incoming_stock"] == 1000
    assert ayam_snap["projected_available_stock"] == 2000  # 1000 + 1000 - 0

    # 2. Smart Restock: projected=2000 <= min=2000, target=5000 -> 3000g = 3 kg @ Rp40k = Rp120k
    recs = client.get("/api/v1/procurement/recommendations", headers=h_a)
    assert recs.status_code == 200, recs.text
    rec_items = recs.json()["items"]
    assert len(rec_items) == 1
    assert rec_items[0]["recommended_base_quantity"] == 3000
    assert Decimal(rec_items[0]["recommended_purchase_quantity"]) == Decimal("3")
    assert rec_items[0]["purchase_unit"] == "kg"
    assert Decimal(rec_items[0]["estimated_total_cost"]) == Decimal("120000.00")

    # 3. Create Shopping List from recommendations -> must NOT create new Purchase records!
    with db_manager.session_factory() as db:
        purchases_before = int(db.scalar(select(func.count(Purchase.id))) or 0)

    sl_resp = client.post(
        "/api/v1/procurement/shopping-lists",
        headers=h_a,
        json={"title": "Belanja Besok", "from_recommendations": True},
    )
    assert sl_resp.status_code == 201, sl_resp.text
    sl = sl_resp.json()
    assert sl["status"] == "draft"
    assert len(sl["items"]) == 1

    with db_manager.session_factory() as db:
        purchases_after = int(db.scalar(select(func.count(Purchase.id))) or 0)
        assert purchases_after == purchases_before

    # Approve & link existing Purchase
    upd = client.patch(
        f"/api/v1/procurement/shopping-lists/{sl['id']}",
        headers=h_a,
        json={"status": "approved"},
    )
    assert upd.status_code == 200 and upd.json()["status"] == "approved"

    linked = client.post(
        f"/api/v1/procurement/shopping-lists/{sl['id']}/link-purchase",
        headers=h_a,
        json={"purchase_id": str(ids["p2"])},
    )
    assert linked.status_code == 200
    assert linked.json()["status"] == "partially_purchased"

    # 4. Comparable Price History & Deduplicated Alerts (Rp35/g -> Rp40/g = +14.29%)
    ph = client.get(f"/api/v1/procurement/price-history/{ids['ayam']}", headers=h_a)
    assert ph.status_code == 200, ph.text
    ph_data = ph.json()
    assert Decimal(ph_data["latest_normalized_price"]) == Decimal("40.00")
    assert Decimal(ph_data["previous_same_supplier_price"]) == Decimal("35.00")
    assert Decimal(ph_data["same_supplier_change_pct"]) == Decimal("14.29")

    # Supplier comparison has honest "unknown" non-price ratings
    comp = client.get(f"/api/v1/procurement/supplier-comparison/{ids['ayam']}", headers=h_a)
    assert comp.status_code == 200
    assert comp.json()["suppliers"][0]["delivery_reliability"] == "unknown"

    # Evaluate twice -> deduplicated (exact same count!)
    ev1 = client.post("/api/v1/procurement/price-alerts/evaluate", headers=h_a)
    ev2 = client.post("/api/v1/procurement/price-alerts/evaluate", headers=h_a)
    assert ev1.status_code == 200 and ev2.status_code == 200
    assert ev1.json()["open_count"] == 1
    assert ev2.json()["open_count"] == 1

    # 5. Belanja Besok Capacity (1000g usable / 200g = 5 porsi, NOT counting 3000g expired!)
    cap = client.get("/api/v1/procurement/belanja-besok-capacity", headers=h_a)
    assert cap.status_code == 200, cap.text
    assert cap.json()["menus"][0]["max_producible_portions"] == 5

    # 6. Honest Forecasting Readiness -> not_ready_insufficient_data
    ready = client.get("/api/v1/procurement/forecasting-readiness", headers=h_a)
    assert ready.status_code == 200
    assert ready.json()["readiness_status"] == "not_ready_insufficient_data"

    # 7. Dashboard summary + cross-tenant isolation
    dash = client.get("/api/v1/dashboard/procurement-summary", headers=h_a)
    assert dash.status_code == 200
    assert dash.json()["below_min_stock_count"] == 1
    assert dash.json()["open_price_alert_count"] == 1

    cross = client.get(
        f"/api/v1/procurement/stock-snapshot?store_id={ids['store_a']}",
        headers=h_b,
    )
    assert cross.status_code == 403
