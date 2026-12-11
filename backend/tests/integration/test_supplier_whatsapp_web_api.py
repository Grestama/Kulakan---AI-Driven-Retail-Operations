"""Integration tests for Supplier phone confirmation, WhatsApp Web templates & link builder."""

import uuid
from collections.abc import Generator
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import Base, Store, User
from app.db.session import DatabaseManager
from app.main import create_app


@pytest.fixture
def wa_web_env() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="supplier-wa-web-integration-test-secret-key-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store_a = Store(name="Kedai Smart Jogja", status="active")
        store_b = Store(name="Sate Taichan B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        users_spec = {
            "owner_a": ("owner_a@smart.id", UserRole.STORE_OWNER, store_a.id),
            "admin_a": ("admin_a@smart.id", UserRole.STORE_ADMIN, store_a.id),
            "cashier_a": ("cashier_a@smart.id", UserRole.CASHIER, store_a.id),
            "owner_b": ("owner_b@taichan.id", UserRole.STORE_OWNER, store_b.id),
        }
        ids: dict[str, uuid.UUID] = {"store_a": store_a.id, "store_b": store_b.id}
        for key, (email, role, s_id) in users_spec.items():
            user = User(
                store_id=s_id,
                email=email,
                full_name=key,
                password_hash=hash_password("WaWebTest123!"),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.flush()
            ids[key] = user.id
        db.commit()

    client = TestClient(app)
    tokens: dict[str, str] = {}
    for key, (email, _role, _s_id) in users_spec.items():
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "WaWebTest123!"},
        )
        assert login_res.status_code == 200
        tokens[key] = login_res.json()["access_token"]

    try:
        yield client, db_manager, tokens, ids
    finally:
        db_manager.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_supplier_registration_with_confirmed_whatsapp_phone(
    wa_web_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, _db, tokens, _ids = wa_web_env

    # Register supplier with 08... phone and confirm_whatsapp_phone=True
    res = client.post(
        "/api/v1/suppliers",
        headers=_auth(tokens["owner_a"]),
        json={
            "supplier_code": "SUP-WA-01",
            "name": "UMKM Bu Sari",
            "whatsapp_phone": "0812-3456-7890",
            "confirm_whatsapp_phone": True,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["whatsapp_phone_e164"] == "+6281234567890"
    assert body["whatsapp_phone_verified"] is True
    assert body["whatsapp_verified_at"] is not None
    assert body["phone"] == "+6281234567890"
    assert body["whatsapp_web_url"] == "https://wa.me/6281234567890"

    supplier_id = body["id"]

    # Updating phone WITHOUT confirmation resets verified flag
    patch_unconfirmed = client.patch(
        f"/api/v1/suppliers/{supplier_id}",
        headers=_auth(tokens["owner_a"]),
        json={"whatsapp_phone": "081399998888"},
    )
    assert patch_unconfirmed.status_code == 200
    assert patch_unconfirmed.json()["whatsapp_phone_e164"] == "+6281399998888"
    assert patch_unconfirmed.json()["whatsapp_phone_verified"] is False

    # Confirming on update immediately re-verifies
    patch_confirmed = client.patch(
        f"/api/v1/suppliers/{supplier_id}",
        headers=_auth(tokens["owner_a"]),
        json={"whatsapp_phone": "+6281399998888", "confirm_whatsapp_phone": True},
    )
    assert patch_confirmed.status_code == 200
    assert patch_confirmed.json()["whatsapp_phone_verified"] is True
    assert patch_confirmed.json()["whatsapp_web_url"] == "https://wa.me/6281399998888"


def test_customizable_supplier_wa_templates_isolation_and_link_builder(
    wa_web_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, _db, tokens, _ids = wa_web_env

    # Create confirmed supplier in Store A
    sup_res = client.post(
        "/api/v1/suppliers",
        headers=_auth(tokens["owner_a"]),
        json={
            "supplier_code": "SUP-BAKPIA",
            "name": "Bakpia Pathok 25",
            "whatsapp_phone": "085711112222",
            "confirm_whatsapp_phone": True,
        },
    )
    assert sup_res.status_code == 201
    sup_id = sup_res.json()["id"]

    # 1. Default templates exist for Store A
    get_res = client.get(
        "/api/v1/whatsapp/ops/supplier-templates",
        headers=_auth(tokens["owner_a"]),
    )
    assert get_res.status_code == 200
    tpl_data = get_res.json()
    assert tpl_data["store_name"] == "Kedai Smart Jogja"
    assert len(tpl_data["items"]) == 4
    assert all(item["is_custom"] is False for item in tpl_data["items"])

    # 2. Cashier is forbidden from updating store templates
    cashier_put = client.put(
        "/api/v1/whatsapp/ops/supplier-templates",
        headers=_auth(tokens["cashier_a"]),
        json={
            "templates": [
                {
                    "key": "wa_web_supplier_receipt",
                    "body": "Pesan tidak boleh oleh kasir {nama_pemasok}",
                }
            ]
        },
    )
    assert cashier_put.status_code == 403

    # 3. Owner A customizes receipt template
    custom_body = "Yth. {nama_pemasok} ({kode_pemasok}), {nama_toko} sudah menerima: {detail}."
    put_res = client.put(
        "/api/v1/whatsapp/ops/supplier-templates",
        headers=_auth(tokens["owner_a"]),
        json={"templates": [{"key": "wa_web_supplier_receipt", "body": custom_body}]},
    )
    assert put_res.status_code == 200
    receipt_item = next(
        i for i in put_res.json()["items"] if i["key"] == "wa_web_supplier_receipt"
    )
    assert receipt_item["is_custom"] is True
    assert receipt_item["body"] == custom_body

    # 4. Store B still sees defaults (strict tenant isolation)
    store_b_res = client.get(
        "/api/v1/whatsapp/ops/supplier-templates",
        headers=_auth(tokens["owner_b"]),
    )
    assert store_b_res.status_code == 200
    b_receipt = next(
        i for i in store_b_res.json()["items"] if i["key"] == "wa_web_supplier_receipt"
    )
    assert b_receipt["is_custom"] is False

    # 5. Build WhatsApp Web link uses confirmed phone + customized template
    link_res = client.post(
        "/api/v1/whatsapp/ops/supplier-link",
        headers=_auth(tokens["admin_a"]),
        json={
            "supplier_id": sup_id,
            "template_key": "wa_web_supplier_receipt",
            "detail": "25 kotak Bakpia",
        },
    )
    assert link_res.status_code == 200
    link_body = link_res.json()
    assert link_body["phone_e164"] == "+6285711112222"
    assert link_body["whatsapp_phone_verified"] is True
    expected_msg = (
        "Yth. Bakpia Pathok 25 (SUP-BAKPIA), Kedai Smart Jogja sudah menerima: 25 kotak Bakpia."
    )
    assert link_body["rendered_message"] == expected_msg
    assert link_body["whatsapp_web_url"].startswith("https://wa.me/6285711112222?text=")
    assert unquote(link_body["whatsapp_web_url"].split("text=", 1)[1]) == expected_msg

    # 6. Cross-tenant IDOR protection: Store B cannot build a link for Store A's supplier
    idor_res = client.post(
        "/api/v1/whatsapp/ops/supplier-link",
        headers=_auth(tokens["owner_b"]),
        json={"supplier_id": sup_id, "template_key": "wa_web_supplier_confirm"},
    )
    assert idor_res.status_code == 404

    # 7. Reset template returns to default
    reset_res = client.post(
        "/api/v1/whatsapp/ops/supplier-templates/reset",
        headers=_auth(tokens["owner_a"]),
        json={"key": "wa_web_supplier_receipt"},
    )
    assert reset_res.status_code == 200
    reset_item = next(
        i for i in reset_res.json()["items"] if i["key"] == "wa_web_supplier_receipt"
    )
    assert reset_item["is_custom"] is False
