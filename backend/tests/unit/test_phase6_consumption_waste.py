"""Phase 6 — Recipes (Versioning), FEFO Consumption, Reversals, Waste & Stock Opname Tests."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.db.models import (
    Base,
    InventoryBatch,
    Product,
    Sale,
    SaleConsumptionReversal,
    StockMovement,
    Store,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.midtrans.signature import (
    MidtransSignatureVerifier,
    compute_midtrans_signature,
)
from app.main import create_app
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, to_business_date
from app.modules.inventory.units import convert_quantity_exact_decimal

_PW = "Phase6KitchenPass123!"
_MIDTRANS_KEY = "SB-Mid-server-PHASE6TESTKEY"
Ctx = tuple[TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]]


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def phase6_ctx() -> Generator[Ctx, None, None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase6-kitchen-test-signing-key-32bytes-min",
        midtrans_provider="mock",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)
    app.state.payment_signature_verifier = MidtransSignatureVerifier([_MIDTRANS_KEY])

    ids: dict[str, uuid.UUID] = {}
    with db_manager.session_factory() as db:
        store_a = Store(name="Dapur Kulakan A", status="active", expiry_warning_days=5)
        store_b = Store(name="Dapur Kulakan B", status="active", expiry_warning_days=5)
        db.add_all([store_a, store_b])
        db.flush()

        owner_a = User(
            store_id=store_a.id,
            full_name="Owner Dapur A",
            email="owner.a@phase6.kulakan.id",
            password_hash=hash_password(_PW),
            role="store_owner",
            is_active=True,
            account_status="active",
        )
        owner_b = User(
            store_id=store_b.id,
            full_name="Owner Dapur B",
            email="owner.b@phase6.kulakan.id",
            password_hash=hash_password(_PW),
            role="store_owner",
            is_active=True,
            account_status="active",
        )
        db.add_all([owner_a, owner_b])
        db.flush()

        ayam = Product(
            store_id=store_a.id,
            name="Ayam Potong",
            normalized_name="ayam potong",
            category="Protein",
            unit="gram",
            catalog_type="ingredient",
            sale_price=Decimal("0"),
            status="active",
            created_by=owner_a.id,
        )
        minyak = Product(
            store_id=store_a.id,
            name="Minyak Goreng",
            normalized_name="minyak goreng",
            category="Sembako",
            unit="ml",
            catalog_type="ingredient",
            sale_price=Decimal("0"),
            status="active",
            created_by=owner_a.id,
        )
        sate = Product(
            store_id=store_a.id,
            name="Sate Ayam",
            normalized_name="sate ayam",
            category="Menu Utama",
            unit="porsi",
            catalog_type="menu",
            sale_price=Decimal("25000"),
            status="active",
            created_by=owner_a.id,
        )
        db.add_all([ayam, minyak, sate])
        db.flush()

        now = datetime.now(UTC)
        today = to_business_date(now, DEFAULT_BUSINESS_TIMEZONE)
        # Two FEFO batches for Ayam: b1 expires sooner (500g), b2 expires later (1000g)
        b1 = InventoryBatch(
            store_id=store_a.id,
            product_id=ayam.id,
            batch_code="AYM-EARLY",
            source_type="store_owned",
            origin_classification="manual_intake",
            product_name_snapshot="Ayam Potong",
            unit_snapshot="gram",
            received_at=now - timedelta(days=2),
            initial_quantity=500,
            remaining_quantity=500,
            unit_cost=Decimal("40.00"),
            expiry_date=today + timedelta(days=2),
            expiration_status="known",
            status="active",
            created_by=owner_a.id,
        )
        b2 = InventoryBatch(
            store_id=store_a.id,
            product_id=ayam.id,
            batch_code="AYM-LATE",
            source_type="store_owned",
            origin_classification="manual_intake",
            product_name_snapshot="Ayam Potong",
            unit_snapshot="gram",
            received_at=now - timedelta(days=1),
            initial_quantity=1000,
            remaining_quantity=1000,
            unit_cost=Decimal("45.00"),
            expiry_date=today + timedelta(days=10),
            expiration_status="known",
            status="active",
            created_by=owner_a.id,
        )
        b_oil = InventoryBatch(
            store_id=store_a.id,
            product_id=minyak.id,
            batch_code="MNY-01",
            source_type="store_owned",
            origin_classification="manual_intake",
            product_name_snapshot="Minyak Goreng",
            unit_snapshot="ml",
            received_at=now - timedelta(days=1),
            initial_quantity=2000,
            remaining_quantity=2000,
            unit_cost=None,  # Explicitly no cost -> waste cost must be null!
            expiry_date=today + timedelta(days=30),
            expiration_status="known",
            status="active",
            created_by=owner_a.id,
        )
        db.add_all([b1, b2, b_oil])
        db.flush()

        for batch in (b1, b2, b_oil):
            db.add(
                StockMovement(
                    store_id=store_a.id,
                    product_id=batch.product_id,
                    batch_id=batch.id,
                    movement_type="stock_in",
                    quantity_change=batch.initial_quantity,
                    quantity_before=0,
                    quantity_after=batch.initial_quantity,
                    unit_snapshot=batch.unit_snapshot,
                    reference_type="manual",
                    description="Initial test batch",
                    actor_id=owner_a.id,
                )
            )
        db.commit()

        ids.update(
            {
                "store_a": store_a.id,
                "store_b": store_b.id,
                "owner_a": owner_a.id,
                "ayam": ayam.id,
                "minyak": minyak.id,
                "sate": sate.id,
                "b1": b1.id,
                "b2": b2.id,
                "b_oil": b_oil.id,
            }
        )

    with TestClient(app) as client:
        headers = {
            "owner_a": _login(client, "owner.a@phase6.kulakan.id"),
            "owner_b": _login(client, "owner.b@phase6.kulakan.id"),
        }
        yield client, db_manager, headers, ids

    db_manager.dispose()


@pytest.mark.unit
def test_exact_decimal_unit_conversion_rejects_cross_dimension() -> None:
    qty, factor = convert_quantity_exact_decimal(Decimal("0.25"), "kg", "gram")
    assert qty == Decimal("250")
    assert factor == Decimal("1000")

    with pytest.raises(InvalidInventoryDataError):
        convert_quantity_exact_decimal(Decimal("1"), "liter", "gram")


@pytest.mark.unit
def test_recipe_versioning_fefo_consumption_reversal_waste_and_opname(phase6_ctx: Ctx) -> None:
    client, db_manager, headers, ids = phase6_ctx
    h_a = headers["owner_a"]

    # 1. Create & activate Recipe v1: 1 porsi Sate Ayam = 0.2 kg (200 gram) Ayam
    r1 = client.post(
        "/api/v1/recipes",
        headers=h_a,
        json={
            "menu_product_id": str(ids["sate"]),
            "output_quantity": "1",
            "output_unit": "porsi",
            "activate_immediately": True,
            "ingredients": [
                {
                    "ingredient_product_id": str(ids["ayam"]),
                    "quantity": "0.2",
                    "unit": "kg",
                }
            ],
        },
    )
    assert r1.status_code == 201, r1.text
    r1_data = r1.json()
    assert r1_data["recipe_version"] == 1
    assert r1_data["status"] == "active"

    # 2. Full POS -> QRIS -> Midtrans SHA-512 Webhook -> Automatic FEFO Recipe Consumption!
    # b1 has 500g (earliest expiry) -> depleted to 0; b2 has 1000g -> deducted 100g -> 900g left!
    cart = client.post("/api/v1/pos/carts", headers=h_a, json={})
    assert cart.status_code == 201, cart.text
    cart_id = cart.json()["id"]

    add_item = client.post(
        f"/api/v1/pos/carts/{cart_id}/items",
        headers=h_a,
        json={"product_id": str(ids["sate"]), "quantity": 3},
    )
    assert add_item.status_code == 200, add_item.text

    confirm = client.post(
        f"/api/v1/pos/carts/{cart_id}/confirm",
        headers=h_a,
        json={"idempotency_key": "p6-confirm-1"},
    )
    assert confirm.status_code == 200, confirm.text
    sale_id = confirm.json()["id"]

    qris = client.post(
        "/api/v1/payments/qris",
        headers=h_a,
        json={"sale_id": sale_id, "idempotency_key": "p6-qris-1"},
    )
    assert qris.status_code == 201, qris.text
    pay_data = qris.json()
    attempt = pay_data["active_attempt"]
    order_id = attempt["gateway_order_id"]
    gross_amount = f"{Decimal(pay_data['amount']):.2f}"
    sig = compute_midtrans_signature(
        order_id=order_id,
        status_code="200",
        gross_amount=gross_amount,
        signature_secret_key=_MIDTRANS_KEY,
    )
    wh = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": order_id,
            "transaction_id": attempt["gateway_transaction_id"] or "midtrans-tx-p6-1",
            "status_code": "200",
            "gross_amount": gross_amount,
            "transaction_status": "settlement",
            "payment_type": "qris",
            "signature_key": sig,
        },
    )
    assert wh.status_code == 200, wh.text

    with db_manager.session_factory() as db:
        sale_obj = db.get(Sale, uuid.UUID(sale_id))
        assert sale_obj is not None and sale_obj.status == "paid"
        b1 = db.get(InventoryBatch, ids["b1"])
        b2 = db.get(InventoryBatch, ids["b2"])
        assert b1 is not None and b1.remaining_quantity == 0
        assert b2 is not None and b2.remaining_quantity == 900
        recipe_mvs = list(
            db.scalars(
                select(StockMovement).where(StockMovement.movement_type == "recipe_consumption")
            ).all()
        )
        assert len(recipe_mvs) == 2
        assert sum(m.quantity_change for m in recipe_mvs) == -600

    # 3. Create Recipe v2 (250g Ayam) -> v1 becomes superseded without altering past sale!
    r2 = client.post(
        f"/api/v1/recipes/{r1_data['id']}/new-version",
        headers=h_a,
        json={
            "output_quantity": "1",
            "output_unit": "porsi",
            "change_note": "Naikkan porsi ayam jadi 250g",
            "activate_immediately": True,
            "ingredients": [
                {
                    "ingredient_product_id": str(ids["ayam"]),
                    "quantity": "250",
                    "unit": "gram",
                }
            ],
        },
    )
    assert r2.status_code == 201, r2.text
    assert r2.json()["recipe_version"] == 2
    assert r2.json()["status"] == "active"

    # 4. Reverse consumption for that sale (compensating reversal restores batches!)
    rev_resp = client.post(
        f"/api/v1/consumption/sales/{sale_id}/reverse",
        headers=h_a,
        json={
            "reason": "Pembatalan pesanan pelanggan",
            "reversal_type": "refund",
            "idempotency_key": "p6-rev-1",
        },
    )
    assert rev_resp.status_code == 200, rev_resp.text
    with db_manager.session_factory() as db:
        b1 = db.get(InventoryBatch, ids["b1"])
        b2 = db.get(InventoryBatch, ids["b2"])
        assert b1 is not None and b1.remaining_quantity == 500
        assert b2 is not None and b2.remaining_quantity == 1000
        reversals = list(db.scalars(select(SaleConsumptionReversal)).all())
        assert len(reversals) >= 1

    # 5. Record Kitchen Waste on Ayam (has unit_cost 40 -> estimated_cost_value = 4000)
    #    and on Minyak (unit_cost=None -> estimated_cost_value MUST be None!)
    w1 = client.post(
        "/api/v1/waste",
        headers=h_a,
        json={
            "ingredient_product_id": str(ids["ayam"]),
            "batch_id": str(ids["b1"]),
            "quantity": "100",
            "unit": "gram",
            "waste_category": "contaminated",
            "reason": "Basi sebagian di dapur",
        },
    )
    assert w1.status_code == 201, w1.text
    assert Decimal(w1.json()["estimated_cost_value"]) == Decimal("4000.00")

    w2 = client.post(
        "/api/v1/waste",
        headers=h_a,
        json={
            "ingredient_product_id": str(ids["minyak"]),
            "batch_id": str(ids["b_oil"]),
            "quantity": "50",
            "unit": "ml",
            "waste_category": "damaged",
            "reason": "Tumpah saat memasak",
        },
    )
    assert w2.status_code == 201, w2.text
    assert w2.json()["estimated_cost_value"] is None

    # 6. End-of-Day Stock Opname
    sc = client.post(
        "/api/v1/stock-counts",
        headers=h_a,
        json={
            "count_date": to_business_date(
                datetime.now(UTC), DEFAULT_BUSINESS_TIMEZONE
            ).isoformat(),
            "notes": "Opname malam",
        },
    )
    assert sc.status_code == 201, sc.text
    sc_data = sc.json()
    b1_row = next(it for it in sc_data["items"] if it["batch_id"] == str(ids["b1"]))
    assert b1_row["theoretical_closing_stock"] == 400

    upd = client.patch(
        f"/api/v1/stock-counts/{sc_data['id']}/items",
        headers=h_a,
        json={
            "items": [
                {
                    "item_id": it["id"],
                    "physical_closing_stock": (
                        380 if it["id"] == b1_row["id"] else it["theoretical_closing_stock"]
                    ),
                    "variance_reason": ("Susut 20g" if it["id"] == b1_row["id"] else None),
                }
                for it in sc_data["items"]
            ]
        },
    )
    assert upd.status_code == 200, upd.text

    comp = client.post(f"/api/v1/stock-counts/{sc_data['id']}/approve", headers=h_a, json={})
    assert comp.status_code == 200, comp.text
    assert comp.json()["status"] == "approved"
    with db_manager.session_factory() as db:
        b1 = db.get(InventoryBatch, ids["b1"])
        assert b1 is not None and b1.remaining_quantity == 380

    # 7. Dashboard Kitchen Summary
    ksum = client.get("/api/v1/dashboard/kitchen-summary", headers=h_a)
    assert ksum.status_code == 200, ksum.text
    kdata = ksum.json()
    assert kdata["waste_summary"]["total_records"] == 2
    assert Decimal(kdata["waste_summary"]["total_estimated_cost_value"]) == Decimal("4000.00")
    assert len(kdata["top_variance_items"]) >= 1
