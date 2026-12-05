"""Unit tests for User Management API, invariants, session revocation, and anti-escalation."""

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import Base, Store, User
from app.db.session import DatabaseManager
from app.main import create_app


@pytest.fixture
def users_env() -> Generator[
    tuple[TestClient, DatabaseManager, Settings, dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase3-users-test-signing-key-with-strong-entropy-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store = Store(name="Toko Sejahtera", status="active")
        db.add(store)
        db.flush()

        owner = User(
            store_id=store.id,
            email="owner@sejahtera.id",
            full_name="Owner One",
            password_hash=hash_password("OwnerPass123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        sys_admin = User(
            store_id=None,
            email="sysadmin@kulakan.id",
            full_name="Platform Admin",
            password_hash=hash_password("SysAdminPass123"),
            role=UserRole.SYSTEM_ADMIN.value,
            is_active=True,
        )
        db.add_all([owner, sys_admin])
        db.commit()
        ids = {
            "store_id": store.id,
            "owner_id": owner.id,
            "sys_admin_id": sys_admin.id,
        }

    with TestClient(app) as client:
        yield client, db_manager, settings, ids


def _login(client: TestClient, email: str, password: str) -> tuple[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    csrf = client.cookies.get("kulakan_csrf_token", "")
    return resp.json()["access_token"], csrf


@pytest.mark.unit
def test_user_creation_duplicates_mass_assignment_and_escalation_guards(
    users_env: tuple[TestClient, DatabaseManager, Settings, dict[str, uuid.UUID]],
) -> None:
    client, _, _, ids = users_env
    owner_token, _ = _login(client, "owner@sejahtera.id", "OwnerPass123")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    # Authorized cashier & store_admin creation by store_owner
    create_cashier = client.post(
        "/api/v1/users",
        headers=owner_headers,
        json={
            "email": "  Kasir1@Sejahtera.ID ",
            "full_name": "Kasir Satu",
            "password": "CashierPass123",
            "role": "cashier",
        },
    )
    assert create_cashier.status_code == 201
    cashier_data = create_cashier.json()
    assert cashier_data["email"] == "kasir1@sejahtera.id"
    assert cashier_data["role"] == "cashier"
    assert cashier_data["store_id"] == str(ids["store_id"])
    assert "password_hash" not in create_cashier.text

    # Duplicate normalized email rejected with 409
    dup = client.post(
        "/api/v1/users",
        headers=owner_headers,
        json={
            "email": "KASIR1@sejahtera.id",
            "full_name": "Duplicate Kasir",
            "password": "CashierPass123",
            "role": "cashier",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "CONFLICT"

    # Store owner cannot create system_admin, another store_owner, or unlinked supplier
    for forbidden_role in ("system_admin", "store_owner", "supplier"):
        bad_create = client.post(
            "/api/v1/users",
            headers=owner_headers,
            json={
                "email": f"{forbidden_role}@sejahtera.id",
                "full_name": "Blocked Role",
                "password": "BlockedPass123",
                "role": forbidden_role,
            },
        )
        assert bad_create.status_code == 403

    # Invalid role string rejected with 422
    invalid_role = client.post(
        "/api/v1/users",
        headers=owner_headers,
        json={
            "email": "weird@sejahtera.id",
            "full_name": "Weird Role",
            "password": "WeirdPass123",
            "role": "super_god",
        },
    )
    assert invalid_role.status_code == 422

    # Mass assignment of role inside PATCH /users/{id} rejected with 422
    mass_assign = client.patch(
        f"/api/v1/users/{cashier_data['id']}",
        headers=owner_headers,
        json={"role": "system_admin"},
    )
    assert mass_assign.status_code == 422

    # Store owner cannot escalate cashier to system_admin or store_owner
    escalate = client.patch(
        f"/api/v1/users/{cashier_data['id']}/role",
        headers=owner_headers,
        json={"role": "system_admin"},
    )
    assert escalate.status_code == 403

    # Store owner cannot change own role
    self_role = client.patch(
        f"/api/v1/users/{ids['owner_id']}/role",
        headers=owner_headers,
        json={"role": "cashier"},
    )
    assert self_role.status_code == 403

    # Store owner CAN change cashier -> store_admin cleanly
    valid_role_update = client.patch(
        f"/api/v1/users/{cashier_data['id']}/role",
        headers=owner_headers,
        json={"role": "store_admin"},
    )
    assert valid_role_update.status_code == 200
    assert valid_role_update.json()["role"] == "store_admin"


@pytest.mark.unit
def test_deactivation_revokes_sessions_and_protects_last_active_owner(
    users_env: tuple[TestClient, DatabaseManager, Settings, dict[str, uuid.UUID]],
) -> None:
    client, _, settings, ids = users_env
    sys_token, _ = _login(client, "sysadmin@kulakan.id", "SysAdminPass123")
    sys_headers = {"Authorization": f"Bearer {sys_token}"}

    # Store owner creates a cashier
    owner_token, _ = _login(client, "owner@sejahtera.id", "OwnerPass123")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    cashier_resp = client.post(
        "/api/v1/users",
        headers=owner_headers,
        json={
            "email": "kasir2@sejahtera.id",
            "full_name": "Kasir Dua",
            "password": "CashierPass123",
            "role": "cashier",
        },
    )
    assert cashier_resp.status_code == 201
    cashier_id = cashier_resp.json()["id"]

    # Cashier logs in on a separate client session
    cashier_token, cashier_csrf = _login(client, "kasir2@sejahtera.id", "CashierPass123")
    cashier_refresh = client.cookies.get(
        settings.refresh_cookie_name, path=settings.refresh_cookie_path
    )
    assert cashier_refresh
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {cashier_token}"},
        ).status_code
        == 200
    )

    # Last active store_owner CANNOT be deactivated (neither by self nor by system_admin)
    last_owner_fail = client.post(
        f"/api/v1/users/{ids['owner_id']}/deactivate",
        headers=sys_headers,
    )
    assert last_owner_fail.status_code == 409
    assert last_owner_fail.json()["error"]["code"] == "CONFLICT"

    # Last active system_admin CANNOT be deactivated
    last_sysadmin_fail = client.post(
        f"/api/v1/users/{ids['sys_admin_id']}/deactivate",
        headers=sys_headers,
    )
    assert last_sysadmin_fail.status_code == 409

    # Deactivate cashier -> immediately revokes cashier's access token and refresh token
    deactivate_cashier = client.post(
        f"/api/v1/users/{cashier_id}/deactivate",
        headers=owner_headers,
    )
    assert deactivate_cashier.status_code == 200
    assert deactivate_cashier.json()["is_active"] is False

    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {cashier_token}"},
        ).status_code
        == 401
    )
    client.cookies.set(settings.csrf_cookie_name, cashier_csrf, path="/")
    client.cookies.set(
        settings.refresh_cookie_name,
        cashier_refresh,
        path=settings.refresh_cookie_path,
    )
    assert (
        client.post(
            "/api/v1/auth/refresh",
            headers={settings.csrf_header_name: cashier_csrf, "Origin": "http://localhost:3000"},
        ).status_code
        == 401
    )

    # Once system_admin provisions a second store_owner, the first store_owner CAN be deactivated
    second_owner = client.post(
        "/api/v1/users",
        headers=sys_headers,
        json={
            "email": "owner2@sejahtera.id",
            "full_name": "Owner Two",
            "password": "OwnerTwoPass123",
            "role": "store_owner",
            "store_id": str(ids["store_id"]),
        },
    )
    assert second_owner.status_code == 201
    deactivate_first_owner = client.post(
        f"/api/v1/users/{ids['owner_id']}/deactivate",
        headers=sys_headers,
    )
    assert deactivate_first_owner.status_code == 200
    assert deactivate_first_owner.json()["is_active"] is False
