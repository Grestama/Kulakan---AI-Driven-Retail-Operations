"""RBAC tests verifying all 5 roles, permissions, ownership helpers, and HTTP statuses."""

import uuid
from collections.abc import Generator

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_supplier_ownership,
    get_current_auth_context,
    require_permissions,
    require_store_scope,
)
from app.core.security.password import hash_password
from app.core.security.permissions import Permission, UserRole
from app.db.models import Base, Store, User
from app.db.session import DatabaseManager
from app.main import create_app


@pytest.fixture
def rbac_context() -> Generator[
    tuple[TestClient, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase3-rbac-test-signing-key-with-strong-entropy-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    supplier_a_profile_id = uuid.uuid4()
    supplier_b_profile_id = uuid.uuid4()

    # Attach test-only authorization probe routes without modifying production api_v1_router.
    @app.get("/_test/rbac/reports-read")
    def probe_reports_read(
        store_id: uuid.UUID = Depends(require_store_scope),
        _: AuthContext = Depends(require_permissions(Permission.REPORTS_READ)),
    ) -> dict[str, str]:
        return {"store_id": str(store_id)}

    @app.post("/_test/rbac/reports-approve")
    def probe_reports_approve(
        store_id: uuid.UUID = Depends(require_store_scope),
        _: AuthContext = Depends(require_permissions(Permission.REPORTS_APPROVE)),
    ) -> dict[str, str]:
        return {"approved_store_id": str(store_id)}

    @app.post("/_test/rbac/pos")
    def probe_pos(
        store_id: uuid.UUID = Depends(require_store_scope),
        _: AuthContext = Depends(
            require_permissions(Permission.POS_ACCESS, Permission.SALES_CREATE)
        ),
    ) -> dict[str, str]:
        return {"pos_store_id": str(store_id)}

    @app.post("/_test/rbac/inventory")
    def probe_inventory(
        store_id: uuid.UUID = Depends(require_store_scope),
        _: AuthContext = Depends(require_permissions(Permission.INVENTORY_MANAGE)),
    ) -> dict[str, str]:
        return {"inventory_store_id": str(store_id)}

    @app.get("/_test/rbac/platform")
    def probe_platform(
        context: AuthContext = Depends(require_permissions(Permission.PLATFORM_MANAGE)),
    ) -> dict[str, str]:
        return {"admin": str(context.user_id)}

    @app.get("/_test/rbac/private-tenant-finance/{target_store_id}")
    def probe_private_tenant_finance(
        target_store_id: uuid.UUID,
        context: AuthContext = Depends(require_permissions(Permission.REPORTS_READ)),
    ) -> dict[str, str]:
        assert_same_store(context, target_store_id)
        return {"store_id": str(target_store_id)}

    @app.get("/_test/rbac/supplier-records/by-user/{owner_user_id}")
    def probe_supplier_by_user(
        owner_user_id: uuid.UUID,
        context: AuthContext = Depends(get_current_auth_context),
    ) -> dict[str, str]:
        assert_supplier_ownership(context, resource_supplier_user_id=owner_user_id)
        return {"owner_user_id": str(owner_user_id)}

    @app.get("/_test/rbac/supplier-records/by-profile/{profile_id}")
    def probe_supplier_by_profile(
        profile_id: uuid.UUID,
        context: AuthContext = Depends(get_current_auth_context),
    ) -> dict[str, str]:
        assert_supplier_ownership(context, resource_supplier_id=profile_id)
        return {"profile_id": str(profile_id)}

    with db_manager.session_factory() as db:
        store = Store(name="Toko Utama", status="active")
        db.add(store)
        db.flush()

        accounts = {
            "owner": ("owner@toko.id", UserRole.STORE_OWNER, store.id),
            "cashier": ("cashier@toko.id", UserRole.CASHIER, store.id),
            "store_admin": ("storeadmin@toko.id", UserRole.STORE_ADMIN, store.id),
            "supplier_a": ("supplier_a@vendor.id", UserRole.SUPPLIER, None),
            "supplier_b": ("supplier_b@vendor.id", UserRole.SUPPLIER, None),
            "system_admin": ("sysadmin@kulakan.id", UserRole.SYSTEM_ADMIN, None),
        }
        user_ids: dict[str, uuid.UUID] = {
            "store_id": store.id,
            "supplier_a_profile_id": supplier_a_profile_id,
            "supplier_b_profile_id": supplier_b_profile_id,
        }
        for key, (email, role, s_id) in accounts.items():
            u = User(
                store_id=s_id,
                email=email,
                full_name=key,
                password_hash=hash_password("SecurePass123"),
                role=role.value,
                is_active=True,
            )
            db.add(u)
            db.flush()
            user_ids[key] = u.id
        db.commit()

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in [
            ("owner", "owner@toko.id"),
            ("cashier", "cashier@toko.id"),
            ("store_admin", "storeadmin@toko.id"),
            ("supplier_a", "supplier_a@vendor.id"),
            ("supplier_b", "supplier_b@vendor.id"),
            ("system_admin", "sysadmin@kulakan.id"),
        ]:
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "SecurePass123"},
            )
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]

        yield client, tokens, user_ids


@pytest.mark.unit
def test_rbac_all_five_roles_and_boundaries(
    rbac_context: tuple[TestClient, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, tokens, ids = rbac_context
    store_id = ids["store_id"]

    def auth(role_key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {tokens[role_key]}"}

    # Unauthenticated -> 401
    assert client.get("/_test/rbac/reports-read").status_code == 401

    # Owner: reports, approvals, POS, inventory, store users allowed; platform denied
    assert client.get("/_test/rbac/reports-read", headers=auth("owner")).status_code == 200
    assert client.post("/_test/rbac/reports-approve", headers=auth("owner")).status_code == 200
    assert client.post("/_test/rbac/pos", headers=auth("owner")).status_code == 200
    assert client.post("/_test/rbac/inventory", headers=auth("owner")).status_code == 200
    assert client.get("/_test/rbac/platform", headers=auth("owner")).status_code == 403

    # Cashier: POS allowed; approvals, inventory, users, platform denied
    assert client.post("/_test/rbac/pos", headers=auth("cashier")).status_code == 200
    assert client.post("/_test/rbac/reports-approve", headers=auth("cashier")).status_code == 403
    assert client.post("/_test/rbac/inventory", headers=auth("cashier")).status_code == 403
    assert client.get("/api/v1/users", headers=auth("cashier")).status_code == 403
    assert client.get("/_test/rbac/platform", headers=auth("cashier")).status_code == 403

    # Store Admin: inventory & POS ok; full reports, approvals, users, self-elevation, platform 403
    assert client.post("/_test/rbac/inventory", headers=auth("store_admin")).status_code == 200
    assert client.get("/_test/rbac/reports-read", headers=auth("store_admin")).status_code == 403
    assert (
        client.post("/_test/rbac/reports-approve", headers=auth("store_admin")).status_code == 403
    )
    assert client.post("/_test/rbac/pos", headers=auth("store_admin")).status_code == 200
    assert client.get("/api/v1/users", headers=auth("store_admin")).status_code == 403
    self_elevate = client.patch(
        f"/api/v1/users/{ids['store_admin']}/role",
        headers=auth("store_admin"),
        json={"role": "store_owner"},
    )
    assert self_elevate.status_code == 403

    # Supplier: own user record allowed; cross-supplier, unlinked profile, POS/reports denied
    assert (
        client.get(
            f"/_test/rbac/supplier-records/by-user/{ids['supplier_a']}",
            headers=auth("supplier_a"),
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/_test/rbac/supplier-records/by-user/{ids['supplier_b']}",
            headers=auth("supplier_a"),
        ).status_code
        == 403
    )
    # In Phase 3 before Phase 5 Supplier linkage exists, profile-scoped lookup is denied by default
    assert (
        client.get(
            f"/_test/rbac/supplier-records/by-profile/{ids['supplier_a_profile_id']}",
            headers=auth("supplier_a"),
        ).status_code
        == 403
    )
    assert client.post("/_test/rbac/pos", headers=auth("supplier_a")).status_code == 403
    assert client.get("/api/v1/users", headers=auth("supplier_a")).status_code == 403

    # System Admin: platform allowed; private tenant financial reports & store bypass DENIED
    assert client.get("/_test/rbac/platform", headers=auth("system_admin")).status_code == 200
    assert (
        client.get(
            f"/_test/rbac/private-tenant-finance/{store_id}",
            headers=auth("system_admin"),
        ).status_code
        == 403
    )
    assert client.get("/_test/rbac/reports-read", headers=auth("system_admin")).status_code == 403
    assert (
        client.post("/_test/rbac/reports-approve", headers=auth("system_admin")).status_code == 403
    )
