"""Integration tests for Phase 6 Inventory API, Phase 5 receipt integration, RBAC & Isolation."""

import uuid
from collections.abc import Generator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    AuditLog,
    Base,
    InventoryBatch,
    Product,
    StockMovement,
    Store,
    Supplier,
    SupplierProduct,
    User,
)
from app.db.session import DatabaseManager
from app.main import create_app
from app.modules.inventory.policy import get_business_today
from app.modules.products.validators import ProductStatus

PASSWORD = "Phase6InvPass123!"
Env = tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]]


@pytest.fixture
def inventory_api_env() -> Generator[Env, None, None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase6-inventory-api-test-signing-key-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    ids: dict[str, uuid.UUID] = {}
    emails: dict[str, str] = {}
    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Jogja A", status="active")
        store_b = Store(name="Toko Solo B", status="active")
        db.add_all([store_a, store_b])
        db.flush()
        ids["store_a"], ids["store_b"] = store_a.id, store_b.id

        users_spec = {
            "owner_a": (UserRole.STORE_OWNER, store_a.id),
            "admin_a": (UserRole.STORE_ADMIN, store_a.id),
            "cashier_a": (UserRole.CASHIER, store_a.id),
            "owner_b": (UserRole.STORE_OWNER, store_b.id),
            "sup_a1_user": (UserRole.SUPPLIER, None),
            "sup_a2_user": (UserRole.SUPPLIER, None),
            "sup_b_user": (UserRole.SUPPLIER, None),
            "sysadmin": (UserRole.SYSTEM_ADMIN, None),
        }
        for key, (role, s_id) in users_spec.items():
            emails[key] = f"{key}@inv6.id"
            u = User(
                store_id=s_id,
                email=emails[key],
                full_name=key,
                password_hash=hash_password(PASSWORD),
                role=role.value,
                is_active=True,
            )
            db.add(u)
            db.flush()
            ids[key] = u.id

        sup_a1 = Supplier(
            store_id=store_a.id,
            user_id=ids["sup_a1_user"],
            supplier_code="SUP-A1",
            name="UMKM Bakpia A1",
            normalized_name="umkm bakpia a1",
            cooperation_status="active",
        )
        sup_a2 = Supplier(
            store_id=store_a.id,
            user_id=ids["sup_a2_user"],
            supplier_code="SUP-A2",
            name="UMKM Bakpia A2",
            normalized_name="umkm bakpia a2",
            cooperation_status="active",
        )
        sup_b = Supplier(
            store_id=store_b.id,
            user_id=ids["sup_b_user"],
            supplier_code="SUP-B1",
            name="UMKM Toko B",
            normalized_name="umkm toko b",
            cooperation_status="active",
        )
        prod_a = Product(
            store_id=store_a.id,
            name="Bakpia Pathok Original",
            normalized_name="bakpia pathok original",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=35000,
            status=ProductStatus.ACTIVE.value,
        )
        prod_a_store_only = Product(
            store_id=store_a.id,
            name="Tas Batik Eksklusif Toko",
            normalized_name="tas batik eksklusif toko",
            category="Suvenir",
            unit="pcs",
            sale_price=75000,
            status=ProductStatus.ACTIVE.value,
        )
        prod_b = Product(
            store_id=store_b.id,
            name="Serabi Solo",
            normalized_name="serabi solo",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=28000,
            status=ProductStatus.ACTIVE.value,
        )
        db.add_all([sup_a1, sup_a2, sup_b, prod_a, prod_a_store_only, prod_b])
        db.flush()

        for sup, prod in ((sup_a1, prod_a), (sup_a2, prod_a), (sup_b, prod_b)):
            db.add(
                SupplierProduct(
                    store_id=sup.store_id,
                    supplier_id=sup.id,
                    product_id=prod.id,
                    relationship_status="active",
                )
            )
        ids.update(
            sup_a1=sup_a1.id,
            sup_a2=sup_a2.id,
            sup_b=sup_b.id,
            prod_a=prod_a.id,
            prod_a_store_only=prod_a_store_only.id,
            prod_b=prod_b.id,
        )
        db.commit()

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in emails.items():
            resp = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]
        yield client, db_manager, tokens, ids


def _auth(tokens: dict[str, str], key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens[key]}"}


def _create_and_approve_agreement(
    client: TestClient,
    tokens: dict[str, str],
    supplier_id: uuid.UUID,
    number: str,
) -> str:
    today = get_business_today()
    agr = client.post(
        "/api/v1/consignment/agreements",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(supplier_id),
            "agreement_number": number,
            "terms_summary": "Perjanjian konsinyasi Phase 6",
            "terms_data": {"scheme": "fixed"},
            "effective_from": (today - timedelta(days=2)).isoformat(),
            "effective_until": (today + timedelta(days=60)).isoformat(),
        },
    ).json()
    ok = client.post(
        f"/api/v1/consignment/agreements/{agr['id']}/approve",
        headers=_auth(tokens, "owner_a"),
    )
    assert ok.status_code == 200
    return agr["id"]


@pytest.mark.integration
def test_phase5_to_phase6_receiving_fefo_adjustments_expiry_and_idempotency(
    inventory_api_env: Env,
) -> None:
    client, db_manager, tokens, ids = inventory_api_env
    today = get_business_today()

    agr1 = _create_and_approve_agreement(client, tokens, ids["sup_a1"], "AGR-P6-1")
    agr2 = _create_and_approve_agreement(client, tokens, ids["sup_a2"], "AGR-P6-2")

    # 1. Draft consignment receipt does NOT create any InventoryBatch yet
    rcp1 = client.post(
        "/api/v1/consignment/receipts",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a1"]),
            "agreement_id": agr1,
            "items": [
                {
                    "product_id": str(ids["prod_a"]),
                    "quantity": 30,
                    "batch_reference": "LOT-A1-EARLY",
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=2)).isoformat(),
                }
            ],
        },
    )
    assert rcp1.status_code == 201
    rcp1_id = rcp1.json()["id"]
    stock_before = client.get(
        f"/api/v1/inventory/products/{ids['prod_a']}/stock",
        headers=_auth(tokens, "admin_a"),
    )
    assert stock_before.status_code == 200
    assert stock_before.json()["total_remaining_quantity"] == 0

    # Posting an unconfirmed draft directly is blocked (409)
    assert (
        client.post(
            f"/api/v1/inventory/receipts/{rcp1_id}/post",
            headers=_auth(tokens, "admin_a"),
        ).status_code
        == 409
    )

    # 2. Confirming receipt 1 atomically creates InventoryBatch + inbound StockMovement
    conf1 = client.post(
        f"/api/v1/consignment/receipts/{rcp1_id}/confirm",
        headers=_auth(tokens, "owner_a"),
    )
    assert conf1.status_code == 200
    assert conf1.json()["inventory_posting_status"] == "posted"

    # Re-posting an already posted receipt is strictly idempotent (zero duplicate batches)
    repost = client.post(
        f"/api/v1/inventory/receipts/{rcp1_id}/post",
        headers=_auth(tokens, "owner_a"),
    )
    assert repost.status_code == 200
    assert len(repost.json()) == 1

    # 3. Confirm receipt 2 from Supplier A2 (later expiry: +5 days, qty 40)
    rcp2 = client.post(
        "/api/v1/consignment/receipts",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a2"]),
            "agreement_id": agr2,
            "items": [
                {
                    "product_id": str(ids["prod_a"]),
                    "quantity": 40,
                    "batch_reference": "LOT-A2-LATER",
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=5)).isoformat(),
                }
            ],
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/consignment/receipts/{rcp2['id']}/confirm",
            headers=_auth(tokens, "owner_a"),
        ).status_code
        == 200
    )

    # 4. Also create a store-owned batch (qty 10, no expiry date)
    store_b = client.post(
        "/api/v1/inventory/batches",
        headers=_auth(tokens, "owner_a"),
        json={
            "product_id": str(ids["prod_a"]),
            "quantity": 10,
            "batch_code": "OWN-BAKPIA-01",
            "expiration_status": "not_applicable",
            "idempotency_key": "store-intake-01",
        },
    )
    assert store_b.status_code == 201
    store_batch_id = store_b.json()["id"]

    # Check aggregated product stock (30 + 40 consignment + 10 store_owned = 80)
    summary = client.get(
        f"/api/v1/inventory/products/{ids['prod_a']}/stock",
        headers=_auth(tokens, "owner_a"),
    ).json()
    assert summary["total_remaining_quantity"] == 80
    assert summary["allocatable_quantity"] == 80
    assert summary["consignment_remaining_quantity"] == 70
    assert summary["store_owned_remaining_quantity"] == 10
    assert len(summary["batches"]) == 3

    # 5. FEFO plan (35 units -> 30 from A1 + 5 from A2) does NOT deduct stock
    plan = client.post(
        "/api/v1/inventory/fefo/plan",
        headers=_auth(tokens, "cashier_a"),
        json={"product_id": str(ids["prod_a"]), "quantity": 35},
    )
    assert plan.status_code == 200
    assert plan.json()["can_fulfill"] is True
    assert [a["allocated_quantity"] for a in plan.json()["allocations"]] == [30, 5]

    # 6. FEFO consume (verified payment) deducts atomically and is idempotent
    consume = client.post(
        "/api/v1/inventory/fefo/consume",
        headers=_auth(tokens, "cashier_a"),
        json={
            "product_id": str(ids["prod_a"]),
            "quantity": 35,
            "reference_type": "sale",
            "reference_id": "SALE-1001",
            "idempotency_key": "sale-1001-key",
            "payment_verified": True,
        },
    )
    assert consume.status_code == 200
    assert consume.json()["idempotent_replay"] is False
    assert consume.json()["consumed_quantity"] == 35

    consume_replay = client.post(
        "/api/v1/inventory/fefo/consume",
        headers=_auth(tokens, "cashier_a"),
        json={
            "product_id": str(ids["prod_a"]),
            "quantity": 35,
            "reference_type": "sale",
            "reference_id": "SALE-1001",
            "idempotency_key": "sale-1001-key",
            "payment_verified": True,
        },
    )
    assert consume_replay.status_code == 200
    assert consume_replay.json()["idempotent_replay"] is True

    # Insufficient stock over HTTP fails safely with 409 Conflict (no partial deduction)
    over_consume = client.post(
        "/api/v1/inventory/fefo/consume",
        headers=_auth(tokens, "cashier_a"),
        json={
            "product_id": str(ids["prod_a"]),
            "quantity": 999,
            "reference_type": "sale",
            "reference_id": "SALE-OVER-1",
            "idempotency_key": "sale-over-1-key",
            "payment_verified": True,
        },
    )
    assert over_consume.status_code == 409

    # 7. Inventory adjustment (damaged -2 on store-owned batch)
    adj_resp = client.post(
        "/api/v1/inventory/adjustments",
        headers=_auth(tokens, "admin_a"),
        json={
            "batch_id": store_batch_id,
            "adjustment_reason": "damaged",
            "quantity_change": -2,
            "description": "Rusak saat penataan",
        },
    )
    assert adj_resp.status_code == 201
    assert adj_resp.json()["quantity_after"] == 8

    # Remaining total: 80 - 35 - 2 = 43
    summary_after = client.get(
        f"/api/v1/inventory/products/{ids['prod_a']}/stock",
        headers=_auth(tokens, "owner_a"),
    ).json()
    assert summary_after["total_remaining_quantity"] == 43

    # 8. Expiry monitoring (default 3d excludes A1 since depleted, threshold 7d finds A2)
    near_7d = client.get(
        "/api/v1/inventory/expiry/near?threshold_days=7",
        headers=_auth(tokens, "owner_a"),
    )
    assert near_7d.status_code == 200
    assert near_7d.json()["total"] == 1
    assert near_7d.json()["items"][0]["supplier_id"] == str(ids["sup_a2"])

    # 9. Verify audit trail and movement count integrity
    with db_manager.session_factory() as db:
        batches = db.scalars(select(InventoryBatch)).all()
        assert len(batches) == 3
        movements = db.scalars(select(StockMovement)).all()
        # 3 stock_in + 2 sale_deduction + 1 damaged = 6 movements
        assert len(movements) == 6
        actions = {row.action for row in db.scalars(select(AuditLog)).all()}
        assert {
            "inventory_batch.created",
            "inventory_fefo.consumed",
            "inventory_adjustment.recorded",
        } <= actions


@pytest.mark.integration
def test_inventory_rbac_supplier_isolation_and_no_direct_overwrite(
    inventory_api_env: Env,
) -> None:
    client, _db, tokens, ids = inventory_api_env
    today = get_business_today()

    agr1 = _create_and_approve_agreement(client, tokens, ids["sup_a1"], "AGR-ISO-1")
    agr2 = _create_and_approve_agreement(client, tokens, ids["sup_a2"], "AGR-ISO-2")

    # Receipt for Supplier A1
    r1 = client.post(
        "/api/v1/consignment/receipts",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a1"]),
            "agreement_id": agr1,
            "items": [
                {
                    "product_id": str(ids["prod_a"]),
                    "quantity": 12,
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=2)).isoformat(),
                }
            ],
        },
    ).json()
    client.post(
        f"/api/v1/consignment/receipts/{r1['id']}/confirm", headers=_auth(tokens, "owner_a")
    )

    # Receipt for Supplier A2
    r2 = client.post(
        "/api/v1/consignment/receipts",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a2"]),
            "agreement_id": agr2,
            "items": [
                {
                    "product_id": str(ids["prod_a"]),
                    "quantity": 18,
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=2)).isoformat(),
                }
            ],
        },
    ).json()
    client.post(
        f"/api/v1/consignment/receipts/{r2['id']}/confirm", headers=_auth(tokens, "owner_a")
    )

    # Store-owned batch in Store A
    own = client.post(
        "/api/v1/inventory/batches",
        headers=_auth(tokens, "owner_a"),
        json={
            "product_id": str(ids["prod_a"]),
            "quantity": 5,
            "expiration_status": "not_applicable",
        },
    ).json()

    a1_batches = client.get(
        f"/api/v1/inventory/batches?supplier_id={ids['sup_a1']}",
        headers=_auth(tokens, "owner_a"),
    ).json()["items"]
    a2_batches = client.get(
        f"/api/v1/inventory/batches?supplier_id={ids['sup_a2']}",
        headers=_auth(tokens, "owner_a"),
    ).json()["items"]
    b_a1_id = a1_batches[0]["id"]
    b_a2_id = a2_batches[0]["id"]

    # Unauthenticated blocked (401)
    assert client.get("/api/v1/inventory/batches").status_code == 401
    assert (
        client.post(
            "/api/v1/inventory/adjustments",
            json={
                "batch_id": b_a1_id,
                "adjustment_reason": "damaged",
                "quantity_change": -1,
            },
        ).status_code
        == 401
    )

    # Direct remaining_quantity mutation endpoint must NOT exist (405 Method Not Allowed)
    assert (
        client.patch(
            f"/api/v1/inventory/batches/{b_a1_id}",
            headers=_auth(tokens, "owner_a"),
            json={"remaining_quantity": 999},
        ).status_code
        == 405
    )

    # Unauthorized roles cannot adjust stock, create batches, or change settings (403)
    for denied in ("cashier_a", "sup_a1_user", "owner_b", "sysadmin"):
        assert (
            client.post(
                "/api/v1/inventory/adjustments",
                headers=_auth(tokens, denied),
                json={
                    "batch_id": b_a1_id,
                    "adjustment_reason": "damaged",
                    "quantity_change": -1,
                },
            ).status_code
            == 403
        ), denied

    # Supplier A1 sees ONLY its own batch (12), movement, stock summary, and near-expiry
    sup1_batches = client.get("/api/v1/inventory/batches", headers=_auth(tokens, "sup_a1_user"))
    assert sup1_batches.status_code == 200
    assert sup1_batches.json()["total"] == 1
    assert sup1_batches.json()["items"][0]["id"] == b_a1_id

    sup1_stock = client.get(
        f"/api/v1/inventory/products/{ids['prod_a']}/stock",
        headers=_auth(tokens, "sup_a1_user"),
    )
    assert sup1_stock.status_code == 200
    assert sup1_stock.json()["total_remaining_quantity"] == 12

    sup1_moves = client.get("/api/v1/inventory/movements", headers=_auth(tokens, "sup_a1_user"))
    assert sup1_moves.status_code == 200
    assert sup1_moves.json()["total"] == 1

    # Supplier A1 CANNOT read Supplier A2 batch, store-owned batch, or spoof supplier_id/store_id
    for url in [
        f"/api/v1/inventory/batches/{b_a2_id}",
        f"/api/v1/inventory/batches/{own['id']}",
        f"/api/v1/inventory/batches?supplier_id={ids['sup_a2']}",
        "/api/v1/inventory/batches?source_type=store_owned",
        f"/api/v1/inventory/movements?supplier_id={ids['sup_a2']}",
        f"/api/v1/inventory/movements?batch_id={b_a2_id}",
        f"/api/v1/inventory/expiry/near?supplier_id={ids['sup_a2']}",
        f"/api/v1/inventory/expiry/near?batch_id={b_a2_id}",
        f"/api/v1/inventory/expiry/expired?batch_id={b_a2_id}",
        f"/api/v1/inventory/products/{ids['prod_a_store_only']}/stock",
        f"/api/v1/inventory/products/{ids['prod_b']}/stock",
    ]:
        assert client.get(url, headers=_auth(tokens, "sup_a1_user")).status_code == 403, url

    # Store B and System Admin cannot read Store A batches, movements, or stock summary
    for denied in ("owner_b", "sysadmin", "cashier_a"):
        assert (
            client.get(
                f"/api/v1/inventory/batches/{b_a1_id}",
                headers=_auth(tokens, denied),
            ).status_code
            == 403
        ), denied
        assert (
            client.get(
                f"/api/v1/inventory/products/{ids['prod_a']}/stock",
                headers=_auth(tokens, denied),
            ).status_code
            == 403
        ), denied
