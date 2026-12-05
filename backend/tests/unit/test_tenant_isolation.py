"""Tenant isolation tests with two independent stores (Store A and Store B)."""

import uuid
from collections.abc import Generator

import pytest
from fastapi import Depends, Query
from fastapi.testclient import TestClient

from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
    require_permissions,
)
from app.core.security.password import hash_password
from app.core.security.permissions import Permission, UserRole
from app.db.models import Base, Store, User
from app.db.session import DatabaseManager
from app.main import create_app


@pytest.fixture
def two_stores_env() -> Generator[
    tuple[TestClient, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase3-tenant-isolation-signing-key-with-entropy-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    # Simulated store-scoped resource ownership maps (operational & transaction records).
    operational_resource_store: dict[str, uuid.UUID] = {}
    transaction_store: dict[str, uuid.UUID] = {}

    @app.get("/_test/tenant/ops/{resource_key}")
    def probe_operational_resource(
        resource_key: str,
        store_id: uuid.UUID | None = Query(default=None),
        context: AuthContext = Depends(require_permissions(Permission.INVENTORY_MANAGE)),
    ) -> dict[str, str]:
        assert_store_parameter_matches_scope(context, store_id)
        assert_same_store(context, operational_resource_store.get(resource_key))
        return {"resource_key": resource_key}

    @app.get("/_test/tenant/tx/{tx_key}")
    def probe_transaction(
        tx_key: str,
        store_id: uuid.UUID | None = Query(default=None),
        context: AuthContext = Depends(require_permissions(Permission.SALES_READ)),
    ) -> dict[str, str]:
        assert_store_parameter_matches_scope(context, store_id)
        assert_same_store(context, transaction_store.get(tx_key))
        return {"tx_key": tx_key}

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko A", status="active")
        store_b = Store(name="Toko B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        operational_resource_store["ops-a"] = store_a.id
        operational_resource_store["ops-b"] = store_b.id
        transaction_store["tx-a"] = store_a.id
        transaction_store["tx-b"] = store_b.id

        users_spec = {
            "owner_a": ("owner_a@a.id", UserRole.STORE_OWNER, store_a.id),
            "admin_a": ("admin_a@a.id", UserRole.STORE_ADMIN, store_a.id),
            "cashier_a": ("cashier_a@a.id", UserRole.CASHIER, store_a.id),
            "owner_b": ("owner_b@b.id", UserRole.STORE_OWNER, store_b.id),
            "admin_b": ("admin_b@b.id", UserRole.STORE_ADMIN, store_b.id),
            "cashier_b": ("cashier_b@b.id", UserRole.CASHIER, store_b.id),
        }
        ids: dict[str, uuid.UUID] = {
            "store_a": store_a.id,
            "store_b": store_b.id,
        }
        for key, (email, role, s_id) in users_spec.items():
            user = User(
                store_id=s_id,
                email=email,
                full_name=key,
                password_hash=hash_password("TenantPass123"),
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
        ]:
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "TenantPass123"},
            )
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]

        yield client, tokens, ids


@pytest.mark.unit
def test_store_a_isolation_from_store_b_users_ops_and_transactions(
    two_stores_env: tuple[TestClient, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, tokens, ids = two_stores_env

    def auth(key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {tokens[key]}"}

    # Store A owner lists ONLY Store A users
    list_a = client.get("/api/v1/users", headers=auth("owner_a"))
    assert list_a.status_code == 200
    returned_ids = {item["id"] for item in list_a.json()["items"]}
    assert str(ids["owner_a"]) in returned_ids
    assert str(ids["cashier_a"]) in returned_ids
    assert str(ids["owner_b"]) not in returned_ids
    assert str(ids["cashier_b"]) not in returned_ids

    # Store A owner cannot retrieve, edit, change role, or deactivate Store B users
    assert (
        client.get(f"/api/v1/users/{ids['cashier_b']}", headers=auth("owner_a")).status_code == 403
    )
    assert (
        client.patch(
            f"/api/v1/users/{ids['cashier_b']}",
            headers=auth("owner_a"),
            json={"full_name": "Hacked"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/users/{ids['cashier_b']}/role",
            headers=auth("owner_a"),
            json={"role": "store_admin"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/users/{ids['cashier_b']}/deactivate",
            headers=auth("owner_a"),
        ).status_code
        == 403
    )

    # Client-supplied store_id cannot bypass scope on list or create
    assert (
        client.get(
            f"/api/v1/users?store_id={ids['store_b']}",
            headers=auth("owner_a"),
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/users",
            headers=auth("owner_a"),
            json={
                "email": "spoofed@b.id",
                "full_name": "Spoofed Cashier",
                "password": "SpoofedPass123",
                "role": "cashier",
                "store_id": str(ids["store_b"]),
            },
        ).status_code
        == 403
    )

    # Store A admin can access Store A operational resource, NOT Store B
    assert client.get("/_test/tenant/ops/ops-a", headers=auth("admin_a")).status_code == 200
    assert client.get("/_test/tenant/ops/ops-b", headers=auth("admin_a")).status_code == 403
    assert (
        client.get(
            f"/_test/tenant/ops/ops-a?store_id={ids['store_b']}",
            headers=auth("admin_a"),
        ).status_code
        == 403
    )

    # Store A cashier can access Store A transaction, NOT Store B
    assert client.get("/_test/tenant/tx/tx-a", headers=auth("cashier_a")).status_code == 200
    assert client.get("/_test/tenant/tx/tx-b", headers=auth("cashier_a")).status_code == 403
    assert (
        client.get(
            f"/_test/tenant/tx/tx-a?store_id={ids['store_b']}",
            headers=auth("cashier_a"),
        ).status_code
        == 403
    )
