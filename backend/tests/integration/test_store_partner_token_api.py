"""Integration tests for unique 6-char UMKM Partner Token & optional multi-UMKM supplier join."""

import re
import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import Base, Store, Supplier, User
from app.db.session import DatabaseManager
from app.main import create_app
from app.modules.suppliers.partner_token import generate_partner_token


@pytest.fixture
def partner_token_env() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="partner-token-integration-test-secret-key-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store_a = Store(name="Kedai Smart A", status="active")
        store_b = Store(name="Oleh-Oleh Merapi B", status="active")
        store_c = Store(name="Toko Rahasia C", status="active")
        db.add_all([store_a, store_b, store_c])
        db.flush()

        users_spec = {
            "owner_a": ("owner_a@a.id", UserRole.STORE_OWNER, store_a.id),
            "cashier_a": ("cashier_a@a.id", UserRole.CASHIER, store_a.id),
            "owner_b": ("owner_b@b.id", UserRole.STORE_OWNER, store_b.id),
            "supplier_user": ("vendor@sari.id", UserRole.SUPPLIER, store_a.id),
        }
        ids: dict[str, uuid.UUID] = {
            "store_a": store_a.id,
            "store_b": store_b.id,
            "store_c": store_c.id,
        }
        for key, (email, role, s_id) in users_spec.items():
            user = User(
                store_id=s_id,
                email=email,
                full_name=key,
                password_hash=hash_password("PartnerPass123!"),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.flush()
            ids[key] = user.id

        sup_a = Supplier(
            store_id=store_a.id,
            user_id=ids["supplier_user"],
            supplier_code="SUP-SARI-A",
            name="UMKM Bu Sari",
            normalized_name="umkm bu sari",
            email="vendor@sari.id",
            whatsapp_phone_e164="+6281234567890",
            whatsapp_phone_verified=True,
            cooperation_status="active",
        )
        db.add(sup_a)
        db.commit()

    client = TestClient(app)
    tokens: dict[str, str] = {}
    for key, (email, _role, _s_id) in users_spec.items():
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "PartnerPass123!"},
        )
        assert login_res.status_code == 200
        tokens[key] = login_res.json()["access_token"]

    try:
        yield client, db_manager, tokens, ids
    finally:
        db_manager.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_partner_token_format_is_six_char_alphanumeric_mix() -> None:
    seen: set[str] = set()
    for _ in range(50):
        tok = generate_partner_token()
        assert len(tok) == 6
        assert re.fullmatch(r"^[A-Z0-9]{6}$", tok)
        assert any(ch.isalpha() for ch in tok)
        assert any(ch.isdigit() for ch in tok)
        seen.add(tok)
    assert len(seen) > 45


def test_store_partner_token_generate_refresh_and_supplier_multi_umkm_join(
    partner_token_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, _db, tokens, ids = partner_token_env

    # 1. Owner B auto-gets a unique 6-char partner token
    get_b = client.get("/api/v1/settings/partner-token", headers=_auth(tokens["owner_b"]))
    assert get_b.status_code == 200
    token_b_v1 = get_b.json()["partner_token"]
    assert len(token_b_v1) == 6
    assert re.fullmatch(r"^[A-Z0-9]{6}$", token_b_v1)

    # 2. Cashier & Supplier cannot view or refresh store partner token
    assert (
        client.get("/api/v1/settings/partner-token", headers=_auth(tokens["cashier_a"])).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/settings/partner-token/refresh", headers=_auth(tokens["cashier_a"])
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/settings/partner-token/refresh", headers=_auth(tokens["supplier_user"])
        ).status_code
        == 403
    )

    # 3. Owner B refreshes token -> new unique 6-char token, old token invalidated
    refresh_b = client.post(
        "/api/v1/settings/partner-token/refresh", headers=_auth(tokens["owner_b"])
    )
    assert refresh_b.status_code == 200
    token_b_v2 = refresh_b.json()["partner_token"]
    assert len(token_b_v2) == 6
    assert token_b_v2 != token_b_v1

    # 4. Old token fails for Supplier
    old_join = client.post(
        "/api/v1/suppliers/me/partners/join",
        headers=_auth(tokens["supplier_user"]),
        json={"partner_token": token_b_v1},
    )
    assert old_join.status_code == 404

    # 5. Valid refreshed token connects Supplier to Store B (case-insensitive)
    join_res = client.post(
        "/api/v1/suppliers/me/partners/join",
        headers=_auth(tokens["supplier_user"]),
        json={"partner_token": token_b_v2.lower(), "switch_now": True},
    )
    assert join_res.status_code == 201, join_res.text
    join_body = join_res.json()
    assert join_body["joined_partner"]["store_id"] == str(ids["store_b"])
    assert join_body["joined_partner"]["store_name"] == "Oleh-Oleh Merapi B"
    assert join_body["active_store_id"] == str(ids["store_b"])
    assert len(join_body["partners"]) == 2
    assert join_body["access_token"]
    supplier_token_b = join_body["access_token"]

    # 6. Duplicate join into Store B is cleanly rejected (409)
    dup_join = client.post(
        "/api/v1/suppliers/me/partners/join",
        headers=_auth(supplier_token_b),
        json={"partner_token": token_b_v2},
    )
    assert dup_join.status_code == 409

    # 7. Active portal now loads Store B context
    portal_b = client.get("/api/v1/suppliers/me/portal", headers=_auth(supplier_token_b))
    assert portal_b.status_code == 200
    assert portal_b.json()["profile"]["store_name"] == "Oleh-Oleh Merapi B"

    # 8. Switch back to Store A cleanly
    switch_a = client.post(
        "/api/v1/suppliers/me/partners/switch",
        headers=_auth(supplier_token_b),
        json={"store_id": str(ids["store_a"])},
    )
    assert switch_a.status_code == 200
    supplier_token_a = switch_a.json()["access_token"]
    portal_a = client.get("/api/v1/suppliers/me/portal", headers=_auth(supplier_token_a))
    assert portal_a.status_code == 200
    assert portal_a.json()["profile"]["store_name"] == "Kedai Smart A"

    # 9. IDOR protection: Supplier cannot switch to unconnected Store C
    idor_switch = client.post(
        "/api/v1/suppliers/me/partners/switch",
        headers=_auth(supplier_token_a),
        json={"store_id": str(ids["store_c"])},
    )
    assert idor_switch.status_code == 404
