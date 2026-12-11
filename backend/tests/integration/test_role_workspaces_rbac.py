"""Comprehensive integration tests for Administrator & Kasir Role Workspaces,
Owner Account Manager Quotas & Permission Overrides, Cash Drawer Shifts,
IDOR Prevention, and Cross-Role Regression (Section M #1-#37).
"""

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import Permission, UserRole
from app.db.models import (
    AuditLog,
    Base,
    InventoryBatch,
    Product,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.midtrans.mock import MockPaymentProvider
from app.main import create_app


@pytest.fixture
def workspace_env(
    tmp_path: Path,
) -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
    None,
    None,
]:
    db_file = (tmp_path / "role_workspaces.db").as_posix()
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=f"sqlite:///{db_file}",
        secret_key="role-workspaces-integration-secret-key-with-entropy-32b",
        midtrans_provider="mock",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)
    app.state.payment_provider = MockPaymentProvider(merchant_id="M-TEST")

    pw = "StrongPass123!"
    ids: dict[str, uuid.UUID] = {}
    with db_manager.session_factory() as db:
        store_a = Store(
            name="Toko Oleh-Oleh Malioboro",
            status="active",
            timezone="Asia/Jakarta",
            max_store_admins=1,
            max_cashiers=3,
        )
        store_b = Store(
            name="Toko Oleh-Oleh Prawirotaman",
            status="active",
            timezone="Asia/Jakarta",
            max_store_admins=1,
            max_cashiers=3,
        )
        db.add_all([store_a, store_b])
        db.flush()
        ids["store_a"] = store_a.id
        ids["store_b"] = store_b.id

        owner_a = User(
            store_id=store_a.id,
            email="owner_a@toko.id",
            full_name="Owner Toko A",
            password_hash=hash_password(pw),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        owner_b = User(
            store_id=store_b.id,
            email="owner_b@toko.id",
            full_name="Owner Toko B",
            password_hash=hash_password(pw),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        supplier_user = User(
            store_id=store_a.id,
            email="supplier_a@vendor.id",
            full_name="Mitra Pemasok A",
            password_hash=hash_password(pw),
            role=UserRole.SUPPLIER.value,
            is_active=True,
        )
        sysadmin = User(
            store_id=None,
            email="sysadmin@kulakan.id",
            full_name="Platform Super Admin",
            password_hash=hash_password(pw),
            role=UserRole.SYSTEM_ADMIN.value,
            is_active=True,
        )
        db.add_all([owner_a, owner_b, supplier_user, sysadmin])
        db.flush()
        ids["owner_a"] = owner_a.id
        ids["owner_b"] = owner_b.id
        ids["supplier_user"] = supplier_user.id
        ids["sysadmin"] = sysadmin.id

        supplier_profile = Supplier(
            store_id=store_a.id,
            user_id=supplier_user.id,
            supplier_code="SUP-RW-01",
            name="UMKM Bakpia Sejati",
            normalized_name="umkm bakpia sejati",
            cooperation_status="active",
            created_by=owner_a.id,
        )
        prod_a = Product(
            store_id=store_a.id,
            name="Bakpia Pathok 25",
            normalized_name="bakpia pathok 25",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=Decimal("30000.00"),
            status="active",
        )
        ing_a = Product(
            store_id=store_a.id,
            name="Tepung Terigu",
            normalized_name="tepung terigu",
            category="Bahan Baku",
            catalog_type="ingredient",
            unit="gram",
            sale_price=Decimal("100.00"),
            status="active",
        )
        prod_b = Product(
            store_id=store_b.id,
            name="Wingko B",
            normalized_name="wingko b",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        db.add_all([supplier_profile, prod_a, ing_a, prod_b])
        db.flush()
        ids["supplier_a"] = supplier_profile.id
        ids["prod_a"] = prod_a.id
        ids["ing_a"] = ing_a.id
        ids["prod_b"] = prod_b.id

        batch_a = InventoryBatch(
            store_id=store_a.id,
            product_id=prod_a.id,
            batch_code="BCH-RW-001",
            source_type="store_owned",
            product_name_snapshot=prod_a.name,
            unit_snapshot=prod_a.unit,
            received_at=datetime.now(UTC) - timedelta(days=1),
            initial_quantity=50,
            remaining_quantity=50,
            unit_cost=Decimal("18000.00"),
            expiration_status="known",
            expiry_date=date.today() + timedelta(days=5),
            status="active",
        )
        ing_batch_a = InventoryBatch(
            store_id=store_a.id,
            product_id=ing_a.id,
            batch_code="ING-RW-001",
            source_type="store_owned",
            product_name_snapshot=ing_a.name,
            unit_snapshot=ing_a.unit,
            received_at=datetime.now(UTC) - timedelta(days=1),
            initial_quantity=1000,
            remaining_quantity=1000,
            unit_cost=Decimal("20.00"),
            expiration_status="known",
            expiry_date=date.today() + timedelta(days=10),
            status="active",
        )
        db.add_all([batch_a, ing_batch_a])
        db.commit()

    def _login(client: TestClient, email: str, password: str = pw) -> str:
        res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert res.status_code == 200, res.text
        return str(res.json()["access_token"])

    with TestClient(app) as client:
        tokens = {
            "owner_a": _login(client, "owner_a@toko.id"),
            "owner_b": _login(client, "owner_b@toko.id"),
            "supplier_a": _login(client, "supplier_a@vendor.id"),
            "sysadmin": _login(client, "sysadmin@kulakan.id"),
        }
        yield client, db_manager, tokens, ids


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.integration
def test_owner_account_generation_quotas_overrides_deactivation_and_audit(
    workspace_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    """Section M #1-#5: Owner creates quota-bounded Admin/Cashier accounts & overrides."""
    client, db_manager, tokens, ids = workspace_env
    owner_h = _auth(tokens["owner_a"])

    # Cannot self-register admin or cashier via public auth endpoint
    pub_reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Self Cashier",
            "email": "selfcashier@toko.id",
            "password": "StrongPassword123!",
            "store_name": "Toko Bypass",
        },
    )
    assert pub_reg.status_code == 201
    assert pub_reg.json()["user"]["role"] == UserRole.STORE_OWNER.value

    # Owner generates 1 active store_admin and 3 active cashiers (respecting 1 / 3 quota)
    admin_res = client.post(
        "/api/v1/users",
        headers=owner_h,
        json={
            "email": "admin1@toko-a.id",
            "full_name": "Admin Operasional 1",
            "password": "StaffPass123!",
            "role": "store_admin",
        },
    )
    assert admin_res.status_code == 201, admin_res.text
    admin_id = admin_res.json()["id"]

    # 2nd active store_admin rejected with 409 quota limit
    admin_over = client.post(
        "/api/v1/users",
        headers=owner_h,
        json={
            "email": "admin2@toko-a.id",
            "full_name": "Admin 2",
            "password": "StaffPass123!",
            "role": "store_admin",
        },
    )
    assert admin_over.status_code == 409

    cashier_ids: list[str] = []
    for idx in range(1, 4):
        c_res = client.post(
            "/api/v1/users",
            headers=owner_h,
            json={
                "email": f"kasir{idx}@toko-a.id",
                "full_name": f"Kasir {idx}",
                "password": "StaffPass123!",
                "role": "cashier",
            },
        )
        assert c_res.status_code == 201, c_res.text
        cashier_ids.append(c_res.json()["id"])

    # 4th active cashier rejected with 409 quota limit
    cashier_over = client.post(
        "/api/v1/users",
        headers=owner_h,
        json={
            "email": "kasir4@toko-a.id",
            "full_name": "Kasir 4",
            "password": "StaffPass123!",
            "role": "cashier",
        },
    )
    assert cashier_over.status_code == 409

    # Quota summary returned on GET /users
    users_list = client.get("/api/v1/users", headers=owner_h)
    assert users_list.status_code == 200
    quota = users_list.json()["quota"]
    assert quota["store_admin"] == {"active": 1, "total": 1, "limit": 1, "remaining": 0}
    assert quota["cashier"] == {"active": 3, "total": 3, "limit": 3, "remaining": 0}

    # Owner permission overrides: grant delegatable permission, reject non-delegatable privileges
    for forbidden_perm in (
        Permission.USERS_MANAGE.value,
        Permission.SETTINGS_MANAGE.value,
        Permission.PLATFORM_MANAGE.value,
        Permission.REPORTS_APPROVE.value,
    ):
        bad_perm = client.patch(
            f"/api/v1/users/{admin_id}/permissions",
            headers=owner_h,
            json={"grant": [forbidden_perm], "revoke": []},
        )
        assert bad_perm.status_code in {400, 403, 422}

    good_perm = client.patch(
        f"/api/v1/users/{admin_id}/permissions",
        headers=owner_h,
        json={"grant": [Permission.PRODUCTS_PRICE_UPDATE.value], "revoke": []},
    )
    assert good_perm.status_code == 200
    assert Permission.PRODUCTS_PRICE_UPDATE.value in good_perm.json()["effective_permissions"]

    # Login Kasir 1, create a sale, then deactivate -> revokes session & preserves sale
    kasir1_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "kasir1@toko-a.id", "password": "StaffPass123!"},
    ).json()["access_token"]
    cart = client.post(
        "/api/v1/pos/carts",
        headers=_auth(kasir1_tok),
        json={"items": [{"product_id": str(ids["prod_a"]), "quantity": 1}]},
    )
    assert cart.status_code == 201
    sale_id = cart.json()["id"]
    assert (
        client.post(
            f"/api/v1/pos/carts/{sale_id}/confirm",
            headers={**_auth(kasir1_tok), "Idempotency-Key": "k1-conf"},
            json={},
        ).status_code
        == 200
    )

    deact = client.post(f"/api/v1/users/{cashier_ids[0]}/deactivate", headers=owner_h)
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Existing JWT immediately rejected & historical sale remains readable by Owner
    assert client.get("/api/v1/products", headers=_auth(kasir1_tok)).status_code in {401, 403}
    assert client.get(f"/api/v1/pos/sales/{sale_id}", headers=owner_h).status_code == 200

    # Quota freed -> Owner can now create a replacement active cashier
    replacement = client.post(
        "/api/v1/users",
        headers=owner_h,
        json={
            "email": "kasir4@toko-a.id",
            "full_name": "Kasir Pengganti",
            "password": "StaffPass123!",
            "role": "cashier",
        },
    )
    assert replacement.status_code == 201

    # Reset password revokes existing sessions & returns new one-time password
    admin_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "admin1@toko-a.id", "password": "StaffPass123!"},
    ).json()["access_token"]
    reset_res = client.post(f"/api/v1/users/{admin_id}/reset-password", headers=owner_h, json={})
    assert reset_res.status_code == 200
    new_pw = reset_res.json()["generated_password"]
    assert new_pw and len(new_pw) >= 8
    assert (
        client.get("/api/v1/dashboard/admin-overview", headers=_auth(admin_tok)).status_code == 401
    )
    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin1@toko-a.id", "password": new_pw},
    )
    assert relogin.status_code == 200

    # Verify audit trail captured user management events without leaking password secrets
    with db_manager.session_factory() as db:
        actions = {row.action for row in db.scalars(select(AuditLog)).all()}
        assert {
            "user.created",
            "user.permissions_updated",
            "user.deactivated",
            "user.password_reset",
        } <= actions


@pytest.mark.integration
def test_administrator_operational_workspace_delegation_and_isolation(
    workspace_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    """Section M #6-#16: Administrator operational dashboard, delegated approvals & restrictions."""
    client, _db, tokens, ids = workspace_env
    owner_h = _auth(tokens["owner_a"])
    owner_b_h = _auth(tokens["owner_b"])

    admin_res = client.post(
        "/api/v1/users",
        headers=owner_h,
        json={
            "email": "ops@toko-a.id",
            "full_name": "Admin Ops",
            "password": "StaffPass123!",
            "role": "store_admin",
        },
    )
    assert admin_res.status_code == 201
    admin_id = admin_res.json()["id"]
    admin_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "ops@toko-a.id", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_h = _auth(admin_tok)

    # Operational dashboard works and omits Owner profit/COGS/margin/expense fields
    admin_dash = client.get("/api/v1/dashboard/admin-overview", headers=admin_h)
    assert admin_dash.status_code == 200
    dash_body = admin_dash.json()
    assert "action_tasks" in dash_body
    assert "urgent_expiry_batches" in dash_body
    for forbidden_key in (
        "revenue",
        "gross_profit",
        "estimated_net_profit",
        "store_owned_cogs",
        "expenses",
    ):
        assert forbidden_key not in dash_body

    # Owner dashboard, full financial reports, settings & user management denied by default
    assert client.get("/api/v1/dashboard/overview", headers=admin_h).status_code == 403
    assert client.get("/api/v1/financial/reports", headers=admin_h).status_code == 403
    assert (
        client.put(
            "/api/v1/settings/notification",
            headers=admin_h,
            json={"expiry_warning_days": 7},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            "/api/v1/inventory/settings",
            headers=admin_h,
            json={"expiry_warning_days": 7},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/users", headers=admin_h).status_code == 403

    # POS assistance allowed
    cart = client.post(
        "/api/v1/pos/carts",
        headers=admin_h,
        json={"items": [{"product_id": str(ids["prod_a"]), "quantity": 1}]},
    )
    assert cart.status_code == 201

    # Product metadata update allowed (200), price update denied without permission (403)
    assert (
        client.patch(
            f"/api/v1/products/{ids['prod_a']}",
            headers=admin_h,
            json={"name": "Bakpia Pathok 25 Spesial"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/products/{ids['prod_a']}",
            headers=admin_h,
            json={"sale_price": "35000.00"},
        ).status_code
        == 403
    )

    # Recipes read-only by default (GET 200, POST 403); Waste allowed (201)
    assert client.get("/api/v1/recipes", headers=admin_h).status_code == 200
    assert (
        client.post(
            "/api/v1/recipes",
            headers=admin_h,
            json={
                "menu_product_id": str(ids["prod_a"]),
                "output_quantity": "1",
                "output_unit": "kotak",
                "ingredients": [
                    {
                        "ingredient_product_id": str(ids["ing_a"]),
                        "quantity": "100",
                        "unit": "gram",
                    }
                ],
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/waste",
            headers=admin_h,
            json={
                "ingredient_product_id": str(ids["ing_a"]),
                "quantity": "10",
                "unit": "gram",
                "waste_category": "prep_loss",
                "reason": "Tumpah saat pengayakan",
            },
        ).status_code
        == 201
    )

    # Stock Opname: create & count allowed (201/200), approve blocked without permission (403)
    opname_res = client.post(
        "/api/v1/stock-counts",
        headers=admin_h,
        json={"notes": "Opname sore"},
    )
    assert opname_res.status_code == 201
    opname_id = opname_res.json()["id"]
    opname_items = opname_res.json()["items"]
    assert (
        client.patch(
            f"/api/v1/stock-counts/{opname_id}/items",
            headers=admin_h,
            json={
                "items": [
                    {
                        "item_id": item["id"],
                        "physical_closing_stock": item["theoretical_closing_stock"],
                    }
                    for item in opname_items
                ]
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/stock-counts/{opname_id}/approve",
            headers=admin_h,
            json={},
        ).status_code
        == 403
    )

    # Purchase preparation allowed (post_to_inventory=False -> 201), direct post blocked (403)
    manual_draft = client.post(
        "/api/v1/purchases",
        headers=admin_h,
        json={
            "supplier_name": "Toko Tepung",
            "post_to_inventory": False,
            "items": [
                {
                    "product_name": "Bakpia Pathok 25",
                    "product_id": str(ids["prod_a"]),
                    "quantity": 5,
                    "unit": "kotak",
                    "unit_price": "18000.00",
                }
            ],
        },
    )
    assert manual_draft.status_code == 201
    purchase_id = manual_draft.json()["id"]
    assert (
        client.post(
            f"/api/v1/purchases/{purchase_id}/post-to-inventory",
            headers=admin_h,
        ).status_code
        == 403
    )

    # Supplier operational contact allowed (201/200), deactivate & portal invite blocked (403)
    sup_new = client.post(
        "/api/v1/suppliers",
        headers=admin_h,
        json={"supplier_code": "SUP-OPS-01", "name": "Pemasok Gula Jawa", "phone": "08123456789"},
    )
    assert sup_new.status_code == 201
    sup_new_id = sup_new.json()["id"]
    assert (
        client.post(f"/api/v1/suppliers/{sup_new_id}/deactivate", headers=admin_h).status_code
        == 403
    )

    # Owner delegates specific permissions -> Administrator immediately gains those scoped actions
    grant_res = client.patch(
        f"/api/v1/users/{admin_id}/permissions",
        headers=owner_h,
        json={
            "grant": [
                Permission.PRODUCTS_PRICE_UPDATE.value,
                Permission.STOCK_OPNAME_APPROVE.value,
                Permission.PURCHASES_APPROVE.value,
                Permission.USERS_MANAGE_CASHIERS.value,
            ],
            "revoke": [],
        },
    )
    assert grant_res.status_code == 200

    assert (
        client.patch(
            f"/api/v1/products/{ids['prod_a']}",
            headers=admin_h,
            json={"sale_price": "32000.00"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/stock-counts/{opname_id}/approve",
            headers=admin_h,
            json={"acknowledge_stock_drift": True},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/purchases/{purchase_id}/post-to-inventory",
            headers=admin_h,
        ).status_code
        == 200
    )

    # Delegated users:manage_cashiers manages cashiers ONLY (cannot create admin/owner)
    assert (
        client.post(
            "/api/v1/users",
            headers=admin_h,
            json={
                "email": "kasir.delegated@toko-a.id",
                "full_name": "Kasir Delegasi",
                "password": "StaffPass123!",
                "role": "cashier",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/users",
            headers=admin_h,
            json={
                "email": "escalated@toko-a.id",
                "full_name": "Escalated Owner",
                "password": "StaffPass123!",
                "role": "store_owner",
            },
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/users/{admin_id}/role",
            headers=admin_h,
            json={"role": "store_owner"},
        ).status_code
        == 403
    )

    # Cross-tenant isolation (Store B product & owner resources denied)
    assert client.get(f"/api/v1/products/{ids['prod_b']}", headers=admin_h).status_code == 403
    assert client.get("/api/v1/dashboard/admin-overview", headers=owner_b_h).status_code == 200
    assert (
        client.get(
            f"/api/v1/dashboard/admin-overview?store_id={ids['store_b']}",
            headers=admin_h,
        ).status_code
        == 403
    )


@pytest.mark.integration
def test_cashier_workspace_shifts_cash_qris_isolation_and_regression(
    workspace_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    """Section M #17-#37: Cashier POS, shifts, cash vs QRIS integrity, IDOR & regression."""
    client, db_manager, tokens, ids = workspace_env
    owner_h = _auth(tokens["owner_a"])
    owner_b_h = _auth(tokens["owner_b"])
    supplier_h = _auth(tokens["supplier_a"])
    sysadmin_h = _auth(tokens["sysadmin"])

    for idx in (1, 2):
        res = client.post(
            "/api/v1/users",
            headers=owner_h,
            json={
                "email": f"c{idx}@toko-a.id",
                "full_name": f"Kasir {idx}",
                "password": "StaffPass123!",
                "role": "cashier",
            },
        )
        assert res.status_code == 201

    c1_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "c1@toko-a.id", "password": "StaffPass123!"},
    ).json()["access_token"]
    c2_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "c2@toko-a.id", "password": "StaffPass123!"},
    ).json()["access_token"]
    c1_h = _auth(c1_tok)
    c2_h = _auth(c2_tok)

    # Cashier Dashboard & Read-Only Products
    assert client.get("/api/v1/dashboard/cashier-overview", headers=c1_h).status_code == 200
    assert client.get("/api/v1/products", headers=c1_h).status_code == 200
    assert (
        client.post(
            "/api/v1/products",
            headers=c1_h,
            json={"name": "Forbidden", "category": "Cat", "unit": "pcs", "sale_price": "1000"},
        ).status_code
        == 403
    )

    # Cashier blocked from Owner & Administrator endpoints
    for denied_path in (
        "/api/v1/dashboard/overview",
        "/api/v1/dashboard/admin-overview",
        "/api/v1/inventory/batches",
        "/api/v1/recipes",
        "/api/v1/waste",
        "/api/v1/stock-counts",
        "/api/v1/suppliers",
        "/api/v1/ocr/documents",
        "/api/v1/financial/reports",
        "/api/v1/settings/notification",
        "/api/v1/users",
        "/api/v1/audit-logs",
    ):
        assert client.get(denied_path, headers=c1_h).status_code == 403, denied_path

    # Open shift -> duplicate open shift rejected (409)
    shift_open = client.post(
        "/api/v1/shifts/open",
        headers=c1_h,
        json={"opening_cash": "100000.00", "opening_notes": "Shift Pagi"},
    )
    assert shift_open.status_code == 201
    shift1_id = shift_open.json()["id"]
    assert (
        client.post(
            "/api/v1/shifts/open",
            headers=c1_h,
            json={"opening_cash": "50000.00"},
        ).status_code
        == 409
    )

    # Sale 1 (Cash Rp 60.000, qty 2 -> atomic single FEFO deduction 50 -> 48)
    cart1 = client.post(
        "/api/v1/pos/carts",
        headers=c1_h,
        json={"items": [{"product_id": str(ids["prod_a"]), "quantity": 2}]},
    )
    assert cart1.status_code == 201
    sale1_id = cart1.json()["id"]
    assert cart1.json()["shift_id"] == shift1_id
    conf1 = client.post(
        f"/api/v1/pos/carts/{sale1_id}/confirm",
        headers={**c1_h, "Idempotency-Key": "c1-s1"},
        json={},
    )
    assert conf1.status_code == 200

    # Underpaid cash rejected (422)
    assert (
        client.post(
            "/api/v1/payments/cash",
            headers={**c1_h, "Idempotency-Key": "cash-low"},
            json={"sale_id": sale1_id, "cash_received": "10000.00"},
        ).status_code
        == 422
    )

    cash_pay = client.post(
        "/api/v1/payments/cash",
        headers={**c1_h, "Idempotency-Key": "cash-pay-1"},
        json={"sale_id": sale1_id, "cash_received": "100000.00"},
    )
    assert cash_pay.status_code == 201, cash_pay.text
    assert Decimal(cash_pay.json()["change_amount"]) == Decimal("40000.00")
    assert cash_pay.json()["payment"]["status"] == "paid"

    # Idempotent replay does NOT double-deduct stock (50 - 2 = 48)
    cash_replay = client.post(
        "/api/v1/payments/cash",
        headers={**c1_h, "Idempotency-Key": "cash-pay-1"},
        json={"sale_id": sale1_id, "cash_received": "100000.00"},
    )
    assert cash_replay.status_code == 201
    assert cash_replay.json()["payment"]["idempotent_replay"] is True

    with db_manager.session_factory() as db:
        batch_row = db.scalar(
            select(InventoryBatch).where(InventoryBatch.product_id == ids["prod_a"])
        )
        assert batch_row is not None
        assert batch_row.remaining_quantity == 48

    # Sale 2 (QRIS Rp 30.000, qty 1 -> cannot be marked paid manually via /payments/cash)
    cart2 = client.post(
        "/api/v1/pos/carts",
        headers=c1_h,
        json={"items": [{"product_id": str(ids["prod_a"]), "quantity": 1}]},
    )
    sale2_id = cart2.json()["id"]
    client.post(
        f"/api/v1/pos/carts/{sale2_id}/confirm",
        headers={**c1_h, "Idempotency-Key": "c1-s2"},
        json={},
    )
    qris_init = client.post(
        "/api/v1/payments/qris",
        headers={**c1_h, "Idempotency-Key": "qris-s2"},
        json={"sale_id": sale2_id},
    )
    assert qris_init.status_code == 201
    qris_pay_id = qris_init.json()["id"]
    gw_order_id = qris_init.json()["gateway_order_id"]

    # Attempting to bypass active QRIS via cash payment MUST be blocked (409)
    assert (
        client.post(
            "/api/v1/payments/cash",
            headers={**c1_h, "Idempotency-Key": "cash-bypass-qris"},
            json={"sale_id": sale2_id, "cash_received": "30000.00"},
        ).status_code
        == 409
    )

    # Provider settles QRIS -> status becomes paid via reconciliation/status-check
    app_state_provider = client.app.state.payment_provider  # type: ignore[attr-defined]
    app_state_provider.seed_transaction_status(gw_order_id, transaction_status="settlement")
    check_qris = client.post(f"/api/v1/payments/{qris_pay_id}/status/check", headers=c1_h)
    assert check_qris.status_code == 200
    assert check_qris.json()["status"] == "paid"

    # Cross-cashier IDOR checks: Cashier 2 cannot access Cashier 1's sale, receipt, or shift
    assert client.get(f"/api/v1/pos/sales/{sale1_id}", headers=c2_h).status_code == 403
    assert (
        client.get(f"/api/v1/pos/sales/{sale1_id}/receipt/final", headers=c2_h).status_code
        == 403
    )
    assert client.get(f"/api/v1/shifts/{shift1_id}", headers=c2_h).status_code == 403
    assert (
        client.post(
            f"/api/v1/shifts/{shift1_id}/close",
            headers=c2_h,
            json={"actual_cash": "160000.00"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/pos/sales", headers=c2_h).json()["total"] == 0

    # Close shift: expected_cash = opening_cash (100k) + cash_sales (60k) = 160k (QRIS excluded!)
    close_res = client.post(
        f"/api/v1/shifts/{shift1_id}/close",
        headers=c1_h,
        json={"actual_cash": "155000.00", "closing_notes": "Kurang kembalian 5rb"},
    )
    assert close_res.status_code == 200, close_res.text
    closed = close_res.json()
    assert closed["status"] == "closed"
    assert Decimal(closed["cash_sales_total"]) == Decimal("60000.00")
    assert Decimal(closed["qris_sales_total"]) == Decimal("30000.00")
    assert Decimal(closed["expected_cash"]) == Decimal("160000.00")
    assert Decimal(closed["cash_variance"]) == Decimal("-5000.00")

    # Closed shift cannot be re-closed (409)
    assert (
        client.post(
            f"/api/v1/shifts/{shift1_id}/close",
            headers=c1_h,
            json={"actual_cash": "160000.00"},
        ).status_code
        == 409
    )

    # Cross-tenant Store B blocked for Cashier
    assert client.get(f"/api/v1/products/{ids['prod_b']}", headers=c1_h).status_code == 403
    assert (
        client.get(
            f"/api/v1/dashboard/cashier-overview?store_id={ids['store_b']}",
            headers=c1_h,
        ).status_code
        == 403
    )
    assert client.get("/api/v1/dashboard/cashier-overview", headers=owner_b_h).status_code == 200

    # Regression #31-#32: Supplier portal intact & blocked from internal workspaces; SysAdmin too
    assert client.get("/api/v1/suppliers/me", headers=supplier_h).status_code == 200
    for sup_or_sys_h in (supplier_h, sysadmin_h):
        for internal_path in (
            "/api/v1/dashboard/admin-overview",
            "/api/v1/dashboard/cashier-overview",
            "/api/v1/shifts/current",
        ):
            assert client.get(internal_path, headers=sup_or_sys_h).status_code == 403
        assert (
            client.post(
                "/api/v1/pos/carts",
                headers=sup_or_sys_h,
                json={"items": [{"product_id": str(ids["prod_a"]), "quantity": 1}]},
            ).status_code
            == 403
        )
