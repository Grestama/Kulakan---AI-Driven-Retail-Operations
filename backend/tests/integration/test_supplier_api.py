"""Integration tests for Supplier CRUD, SupplierProduct links, Account Linkage, and RBAC."""

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import AuditLog, Base, Product, Store, User
from app.db.session import DatabaseManager
from app.main import create_app
from app.modules.products.validators import ProductStatus


@pytest.fixture
def supplier_api_env() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase5-supplier-api-test-signing-key-entropy-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Oleh-Oleh A", status="active")
        store_b = Store(name="Toko Oleh-Oleh B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        users_spec = {
            "owner_a": ("owner_a@a.id", UserRole.STORE_OWNER, store_a.id),
            "admin_a": ("admin_a@a.id", UserRole.STORE_ADMIN, store_a.id),
            "cashier_a": ("cashier_a@a.id", UserRole.CASHIER, store_a.id),
            "owner_b": ("owner_b@b.id", UserRole.STORE_OWNER, store_b.id),
            "unlinked_sup": ("unlinked@vendor.id", UserRole.SUPPLIER, None),
            "system_admin": ("sys@kulakan.id", UserRole.SYSTEM_ADMIN, None),
        }
        ids: dict[str, uuid.UUID] = {"store_a": store_a.id, "store_b": store_b.id}
        for key, (email, role, s_id) in users_spec.items():
            user = User(
                store_id=s_id,
                email=email,
                full_name=key,
                password_hash=hash_password("Phase5Pass123!"),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.flush()
            ids[key] = user.id

        p_a = Product(
            store_id=store_a.id,
            name="Bakpia Kumbu Hitam",
            normalized_name="bakpia kumbu hitam",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=40000,
            status=ProductStatus.ACTIVE.value,
        )
        p_b = Product(
            store_id=store_b.id,
            name="Brem Madiun B",
            normalized_name="brem madiun b",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=30000,
            status=ProductStatus.ACTIVE.value,
        )
        db.add_all([p_a, p_b])
        db.flush()
        ids["product_a"] = p_a.id
        ids["product_b"] = p_b.id
        db.commit()

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in [
            ("owner_a", "owner_a@a.id"),
            ("admin_a", "admin_a@a.id"),
            ("cashier_a", "cashier_a@a.id"),
            ("owner_b", "owner_b@b.id"),
            ("unlinked_sup", "unlinked@vendor.id"),
            ("system_admin", "sys@kulakan.id"),
        ]:
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "Phase5Pass123!"},
            )
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]

        yield client, db_manager, tokens, ids


def _auth(tokens: dict[str, str], key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens[key]}"}


@pytest.mark.integration
def test_supplier_crud_products_account_linkage_and_rbac_isolation(
    supplier_api_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, db_manager, tokens, ids = supplier_api_env

    # Unauthenticated request denied
    assert client.get("/api/v1/suppliers").status_code == 401

    # Forbidden roles cannot create suppliers
    for denied in ("cashier_a", "unlinked_sup", "system_admin"):
        r = client.post(
            "/api/v1/suppliers",
            headers=_auth(tokens, denied),
            json={"supplier_code": "SUP-DENY", "name": "Denied"},
        )
        assert r.status_code == 403

    # Store A owner and admin can register suppliers
    s1_resp = client.post(
        "/api/v1/suppliers",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_code": "sup-jogja-01",
            "name": "UMKM Bakpia Maju",
            "contact_person": "Pak Budi",
            "phone": "+62 813-0000-1111",
            "email": "budi@umkmbakpia.id",
            "address": "Jl. Malioboro No. 12",
            "business_location": "Yogyakarta",
        },
    )
    assert s1_resp.status_code == 201
    s1 = s1_resp.json()
    assert s1["supplier_code"] == "SUP-JOGJA-01"
    assert s1["store_id"] == str(ids["store_a"])

    s2_resp = client.post(
        "/api/v1/suppliers",
        headers=_auth(tokens, "admin_a"),
        json={"supplier_code": "sup-jogja-02", "name": "UMKM Geplak Sari"},
    )
    assert s2_resp.status_code == 201
    s2 = s2_resp.json()

    # Cross-store client store_id spoofing blocked with 403
    spoof_resp = client.post(
        "/api/v1/suppliers",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_code": "SUP-SPOOF",
            "name": "Spoof",
            "store_id": str(ids["store_b"]),
        },
    )
    assert spoof_resp.status_code == 403

    # Duplicate code within same store -> 409
    dup_resp = client.post(
        "/api/v1/suppliers",
        headers=_auth(tokens, "admin_a"),
        json={"supplier_code": "SUP-JOGJA-01", "name": "Duplicate"},
    )
    assert dup_resp.status_code == 409

    # Store B registers its own supplier
    sb_resp = client.post(
        "/api/v1/suppliers",
        headers=_auth(tokens, "owner_b"),
        json={"supplier_code": "SUP-JOGJA-01", "name": "Pemasok B"},
    )
    assert sb_resp.status_code == 201
    sb = sb_resp.json()

    # Store A list & search excludes Store B
    list_a = client.get("/api/v1/suppliers?search=bakpia", headers=_auth(tokens, "admin_a"))
    assert list_a.status_code == 200
    assert list_a.json()["total"] == 1
    assert list_a.json()["items"][0]["id"] == s1["id"]

    # Store B cannot view or modify Store A supplier
    assert (
        client.get(f"/api/v1/suppliers/{s1['id']}", headers=_auth(tokens, "owner_b")).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/suppliers/{s1['id']}",
            headers=_auth(tokens, "owner_b"),
            json={"name": "Hijack"},
        ).status_code
        == 403
    )

    # Link both Store A suppliers to Store A catalog product
    link1 = client.post(
        f"/api/v1/suppliers/{s1['id']}/products",
        headers=_auth(tokens, "admin_a"),
        json={"product_id": str(ids["product_a"]), "notes": "Kirim Senin & Kamis"},
    )
    assert link1.status_code == 201
    link2 = client.post(
        f"/api/v1/suppliers/{s2['id']}/products",
        headers=_auth(tokens, "owner_a"),
        json={"product_id": str(ids["product_a"])},
    )
    assert link2.status_code == 201

    # Cannot link Store B product to Store A supplier
    assert (
        client.post(
            f"/api/v1/suppliers/{s1['id']}/products",
            headers=_auth(tokens, "owner_a"),
            json={"product_id": str(ids["product_b"])},
        ).status_code
        == 403
    )

    # Soft delete supplier-product preserves history via include_inactive=true
    del_link = client.delete(
        f"/api/v1/suppliers/{s2['id']}/products/{ids['product_a']}",
        headers=_auth(tokens, "admin_a"),
    )
    assert del_link.status_code == 200
    assert del_link.json()["relationship_status"] == "inactive"
    assert (
        client.get(
            f"/api/v1/suppliers/{s2['id']}/products?include_inactive=true",
            headers=_auth(tokens, "owner_a"),
        ).json()["total"]
        == 1
    )

    # Controlled 1-to-1 supplier login provisioning: admin_a is forbidden (403), owner_a succeeds
    assert (
        client.post(
            f"/api/v1/suppliers/{s1['id']}/account",
            headers=_auth(tokens, "admin_a"),
            json={
                "email": "s1portal@vendor.id",
                "full_name": "Portal S1",
                "password": "VendorPortal123!",
            },
        ).status_code
        == 403
    )
    acct_resp = client.post(
        f"/api/v1/suppliers/{s1['id']}/account",
        headers=_auth(tokens, "owner_a"),
        json={
            "email": "s1portal@vendor.id",
            "full_name": "Portal S1",
            "password": "VendorPortal123!",
        },
    )
    assert acct_resp.status_code == 200
    assert acct_resp.json()["role"] == "supplier"

    # Link unlinked_sup to Store B's supplier sb cleanly
    link_b_resp = client.post(
        f"/api/v1/suppliers/{sb['id']}/account",
        headers=_auth(tokens, "owner_b"),
        json={"existing_user_id": str(ids["unlinked_sup"])},
    )
    assert link_b_resp.status_code == 200

    # Login as Supplier S1
    sup1_login = client.post(
        "/api/v1/auth/login",
        json={"email": "s1portal@vendor.id", "password": "VendorPortal123!"},
    )
    assert sup1_login.status_code == 200
    sup1_token = sup1_login.json()["access_token"]
    sup1_headers = {"Authorization": f"Bearer {sup1_token}"}

    # S1 reads own profile & products via /me and /{s1_id}
    me_resp = client.get("/api/v1/suppliers/me", headers=sup1_headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["id"] == s1["id"]
    assert client.get(f"/api/v1/suppliers/{s1['id']}", headers=sup1_headers).status_code == 200
    assert (
        client.get(f"/api/v1/suppliers/{s1['id']}/products", headers=sup1_headers).json()["total"]
        == 1
    )

    # S1 CANNOT access s2 (same store), sb (other store), or list/modify suppliers
    assert client.get("/api/v1/suppliers", headers=sup1_headers).status_code == 403
    assert client.get(f"/api/v1/suppliers/{s2['id']}", headers=sup1_headers).status_code == 403
    assert client.get(f"/api/v1/suppliers/{sb['id']}", headers=sup1_headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/suppliers/{s1['id']}",
            headers=sup1_headers,
            json={"name": "Self Edit Blocked"},
        ).status_code
        == 403
    )

    # Store A owner cannot call /suppliers/me (supplier portal endpoint)
    assert client.get("/api/v1/suppliers/me", headers=_auth(tokens, "owner_a")).status_code == 403

    # Deactivate supplier s2 softly
    deact_resp = client.post(
        f"/api/v1/suppliers/{s2['id']}/deactivate",
        headers=_auth(tokens, "owner_a"),
    )
    assert deact_resp.status_code == 200
    assert deact_resp.json()["cooperation_status"] == "inactive"

    with db_manager.session_factory() as db:
        actions = {row.action for row in db.scalars(select(AuditLog)).all()}
        assert {
            "supplier.created",
            "supplier.deactivated",
            "supplier.account_linked",
            "supplier_product.linked",
            "supplier_product.deactivated",
        } <= actions
