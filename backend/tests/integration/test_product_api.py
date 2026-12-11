"""Integration tests for Product Catalog API, RBAC, tenant isolation, and audit logs."""

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import AuditLog, Base, Store, User
from app.db.session import DatabaseManager
from app.main import create_app


@pytest.fixture
def product_api_env() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase4-product-api-test-signing-key-entropy-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Gudeg A", status="active")
        store_b = Store(name="Toko Batik B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        users_spec = {
            "owner_a": ("owner_a@a.id", UserRole.STORE_OWNER, store_a.id),
            "admin_a": ("admin_a@a.id", UserRole.STORE_ADMIN, store_a.id),
            "cashier_a": ("cashier_a@a.id", UserRole.CASHIER, store_a.id),
            "owner_b": ("owner_b@b.id", UserRole.STORE_OWNER, store_b.id),
            "supplier": ("sup@vendor.id", UserRole.SUPPLIER, None),
            "system_admin": ("sys@kulakan.id", UserRole.SYSTEM_ADMIN, None),
        }
        ids: dict[str, uuid.UUID] = {"store_a": store_a.id, "store_b": store_b.id}
        for key, (email, role, s_id) in users_spec.items():
            user = User(
                store_id=s_id,
                email=email,
                full_name=key,
                password_hash=hash_password("ProductPass123"),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.flush()
            ids[key] = user.id
        db.commit()

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in [
            ("owner_a", "owner_a@a.id"),
            ("admin_a", "admin_a@a.id"),
            ("cashier_a", "cashier_a@a.id"),
            ("owner_b", "owner_b@b.id"),
            ("supplier", "sup@vendor.id"),
            ("system_admin", "sys@kulakan.id"),
        ]:
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "ProductPass123"},
            )
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]

        yield client, db_manager, tokens, ids


def _auth(tokens: dict[str, str], key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens[key]}"}


@pytest.mark.unit
def test_product_crud_filtering_pagination_and_audit_trail(
    product_api_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, db_manager, tokens, ids = product_api_env

    # Create products as store_owner and store_admin
    p1_resp = client.post(
        "/api/v1/products",
        headers=_auth(tokens, "owner_a"),
        json={
            "name": "Bakpia Original",
            "category": "Oleh-Oleh",
            "unit": "kotak",
            "sale_price": "35000.00",
            "shelf_life_days": 7,
            "aliases": ["Bakpia ori", "Bakpia kacang hijau"],
        },
    )
    assert p1_resp.status_code == 201
    p1 = p1_resp.json()
    assert p1["store_id"] == str(ids["store_a"])
    assert p1["sale_price"] == "35000.00"
    assert len(p1["aliases"]) == 2

    p2_resp = client.post(
        "/api/v1/products",
        headers=_auth(tokens, "admin_a"),
        json={
            "name": "Geplak Gula",
            "category": "Kue Tradisional",
            "unit": "pack",
            "sale_price": "20000",
        },
    )
    assert p2_resp.status_code == 201
    p2 = p2_resp.json()

    # Invalid body & negative price -> 422
    assert (
        client.post(
            "/api/v1/products",
            headers=_auth(tokens, "owner_a"),
            json={"name": "Invalid", "category": "Cat", "unit": "pcs", "sale_price": "-100"},
        ).status_code
        == 422
    )
    # Invalid UUID & nonexistent ID
    assert (
        client.get("/api/v1/products/not-a-uuid", headers=_auth(tokens, "owner_a")).status_code
        == 422
    )
    assert (
        client.get(f"/api/v1/products/{uuid.uuid4()}", headers=_auth(tokens, "owner_a")).status_code
        == 404
    )

    # Search by alias & filter by category + pagination + sorting
    search_resp = client.get(
        "/api/v1/products?search=kacang+hijau", headers=_auth(tokens, "cashier_a")
    )
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1
    assert search_resp.json()["items"][0]["id"] == p1["id"]

    cat_resp = client.get("/api/v1/products?category=oleh-oleh", headers=_auth(tokens, "owner_a"))
    assert cat_resp.status_code == 200
    assert cat_resp.json()["total"] == 1

    paginated = client.get(
        "/api/v1/products?sort_by=sale_price&sort_order=asc&offset=0&limit=1",
        headers=_auth(tokens, "owner_a"),
    )
    assert paginated.status_code == 200
    assert paginated.json()["total"] == 2
    assert len(paginated.json()["items"]) == 1
    assert paginated.json()["items"][0]["id"] == p2["id"]

    # Store Admin cannot change sale_price without owner delegation (403)
    price_denied = client.patch(
        f"/api/v1/products/{p2['id']}",
        headers=_auth(tokens, "admin_a"),
        json={"name": "Geplak Bantul", "sale_price": "22500.00"},
    )
    assert price_denied.status_code == 403

    # Store Admin CAN update operational metadata (name) without changing price
    admin_meta_patch = client.patch(
        f"/api/v1/products/{p2['id']}",
        headers=_auth(tokens, "admin_a"),
        json={"name": "Geplak Bantul"},
    )
    assert admin_meta_patch.status_code == 200
    assert admin_meta_patch.json()["name"] == "Geplak Bantul"

    # Store Owner updates sale_price
    patch_resp = client.patch(
        f"/api/v1/products/{p2['id']}",
        headers=_auth(tokens, "owner_a"),
        json={"sale_price": "22500.00"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Geplak Bantul"
    assert patch_resp.json()["sale_price"] == "22500.00"

    # Deactivate product -> hidden from cashier; visible to owner/admin with status=inactive
    deact_resp = client.post(
        f"/api/v1/products/{p2['id']}/deactivate",
        headers=_auth(tokens, "owner_a"),
    )
    assert deact_resp.status_code == 200
    assert deact_resp.json()["status"] == "inactive"

    cashier_list = client.get("/api/v1/products", headers=_auth(tokens, "cashier_a"))
    assert cashier_list.status_code == 200
    assert cashier_list.json()["total"] == 1
    assert cashier_list.json()["items"][0]["id"] == p1["id"]

    owner_inactive = client.get(
        "/api/v1/products?status=inactive", headers=_auth(tokens, "owner_a")
    )
    assert owner_inactive.status_code == 200
    assert owner_inactive.json()["total"] == 1
    assert owner_inactive.json()["items"][0]["id"] == p2["id"]

    # Verify persistent AuditLog records
    with db_manager.session_factory() as db:
        p2_audits = db.scalars(
            select(AuditLog)
            .where(AuditLog.entity_id == uuid.UUID(p2["id"]))
            .order_by(AuditLog.created_at.asc())
        ).all()
        assert [a.action for a in p2_audits] == [
            "product.created",
            "product.updated",
            "product.price_changed",
            "product.deactivated",
        ]
        assert p2_audits[2].metadata_json == {
            "previous_sale_price": "20000.00",
            "new_sale_price": "22500.00",
        }


@pytest.mark.unit
def test_product_rbac_and_two_store_tenant_isolation(
    product_api_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, _, tokens, ids = product_api_env

    # Seed one product in Store B
    store_b_prod = client.post(
        "/api/v1/products",
        headers=_auth(tokens, "owner_b"),
        json={
            "name": "Batik Tulis B",
            "category": "Kerajinan",
            "unit": "pcs",
            "sale_price": "250000",
        },
    )
    assert store_b_prod.status_code == 201
    b_id = store_b_prod.json()["id"]

    # Cashier cannot create, update price, deactivate, or query inactive status
    assert (
        client.post(
            "/api/v1/products",
            headers=_auth(tokens, "cashier_a"),
            json={"name": "Blocked", "category": "C", "unit": "u", "sale_price": "1000"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/products?status=inactive", headers=_auth(tokens, "cashier_a")
        ).status_code
        == 403
    )

    # Supplier & system_admin have no catalog access
    for role_key in ("supplier", "system_admin"):
        assert client.get("/api/v1/products", headers=_auth(tokens, role_key)).status_code == 403
        assert (
            client.get(f"/api/v1/products/{b_id}", headers=_auth(tokens, role_key)).status_code
            == 403
        )

    # Tenant isolation: Store A owner/admin/cashier cannot access or mutate Store B products
    for actor_a in ("owner_a", "admin_a", "cashier_a"):
        assert (
            client.get(f"/api/v1/products/{b_id}", headers=_auth(tokens, actor_a)).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/products?store_id={ids['store_b']}",
                headers=_auth(tokens, actor_a),
            ).status_code
            == 403
        )

    assert (
        client.patch(
            f"/api/v1/products/{b_id}",
            headers=_auth(tokens, "owner_a"),
            json={"sale_price": "1.00"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/products/{b_id}/deactivate",
            headers=_auth(tokens, "admin_a"),
        ).status_code
        == 403
    )
    # Client-supplied store_id in POST body cannot override scope
    assert (
        client.post(
            "/api/v1/products",
            headers=_auth(tokens, "owner_a"),
            json={
                "name": "Spoofed Store Product",
                "category": "Cat",
                "unit": "pcs",
                "sale_price": "5000",
                "store_id": str(ids["store_b"]),
            },
        ).status_code
        == 403
    )
    # Cross-store search cannot leak Store B products to Store A
    cross_search = client.get(
        "/api/v1/products?search=Batik+Tulis",
        headers=_auth(tokens, "owner_a"),
    )
    assert cross_search.status_code == 200
    assert cross_search.json()["total"] == 0


@pytest.mark.unit
def test_product_search_escaping_boolean_rejection_null_patch_and_query_efficiency(
    product_api_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    from sqlalchemy import event

    client, db_manager, tokens, _ = product_api_env
    hdr = _auth(tokens, "owner_a")

    created = client.post(
        "/api/v1/products",
        headers=hdr,
        json={
            "name": "Bakpia Spesial",
            "category": "Kue",
            "unit": "kotak",
            "sale_price": "35000.00",
            "shelf_life_days": 10,
        },
    )
    assert created.status_code == 201
    prod_id = created.json()["id"]

    # PC-001: SQL LIKE wildcards (%, _) and SQLi strings do not wildcard-match unrelated items
    for probe in ("%25", "___", "' OR 1=1--"):
        resp = client.get(f"/api/v1/products?search={probe}", headers=hdr)
        assert resp.status_code == 200
        assert resp.json()["total"] == 0

    # Literal % and _ match when genuinely present in a product name
    special = client.post(
        "/api/v1/products",
        headers=hdr,
        json={
            "name": "Diskon 100% Paket_Hemat",
            "category": "Promo",
            "unit": "paket",
            "sale_price": "50000",
        },
    )
    assert special.status_code == 201
    assert client.get("/api/v1/products?search=100%25", headers=hdr).json()["total"] == 1
    assert client.get("/api/v1/products?search=paket_hemat", headers=hdr).json()["total"] == 1

    # Empty search & invalid pagination bounds
    assert client.get("/api/v1/products?search=   ", headers=hdr).json()["total"] == 2
    assert client.get("/api/v1/products?offset=-1", headers=hdr).status_code == 422
    assert client.get("/api/v1/products?limit=0", headers=hdr).status_code == 422
    assert client.get("/api/v1/products?limit=201", headers=hdr).status_code == 422

    # PC-002: Boolean values rejected for sale_price and shelf_life_days
    assert (
        client.post(
            "/api/v1/products",
            headers=hdr,
            json={"name": "BoolP", "category": "Kue", "unit": "pcs", "sale_price": True},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/products",
            headers=hdr,
            json={
                "name": "BoolS",
                "category": "Kue",
                "unit": "pcs",
                "sale_price": "10000",
                "shelf_life_days": True,
            },
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/products/{prod_id}",
            headers=hdr,
            json={"shelf_life_days": False},
        ).status_code
        == 422
    )

    # PC-003: Explicit null rejected on non-nullable fields, accepted on shelf_life_days
    for non_nullable in ("name", "category", "unit", "sale_price"):
        null_resp = client.patch(
            f"/api/v1/products/{prod_id}",
            headers=hdr,
            json={non_nullable: None},
        )
        assert null_resp.status_code == 422

    clear_shelf = client.patch(
        f"/api/v1/products/{prod_id}",
        headers=hdr,
        json={"shelf_life_days": None},
    )
    assert clear_shelf.status_code == 200
    assert clear_shelf.json()["shelf_life_days"] is None

    # Query efficiency (no N+1 across 15 products with aliases)
    for idx in range(15):
        client.post(
            "/api/v1/products",
            headers=hdr,
            json={
                "name": f"Item Batch {idx}",
                "category": "Kue",
                "unit": "pcs",
                "sale_price": "12000",
                "aliases": [f"BatchAlias {idx}A", f"BatchAlias {idx}B"],
            },
        )
    executed_statements: list[str] = []

    def record_sql(
        _conn: object,
        _cursor: object,
        statement: str,
        _params: object,
        _ctx: object,
        _many: object,
    ) -> None:
        executed_statements.append(statement)

    event.listen(db_manager.engine, "before_cursor_execute", record_sql)
    try:
        bulk_resp = client.get("/api/v1/products?limit=50", headers=hdr)
    finally:
        event.remove(db_manager.engine, "before_cursor_execute", record_sql)

    assert bulk_resp.status_code == 200
    assert len(bulk_resp.json()["items"]) == 17
    assert len(executed_statements) <= 6
