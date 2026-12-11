"""Integration tests for Supplier QR generation, scanning, revocation, and QRIS separation."""

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import AuditLog, Base, Store, Supplier, User
from app.db.session import DatabaseManager
from app.main import create_app


@pytest.fixture
def supplier_qr_env() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase5-supplier-qr-test-signing-key-entropy-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko QR A", status="active")
        store_b = Store(name="Toko QR B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        users_spec = {
            "owner_a": ("owner_a@qr.id", UserRole.STORE_OWNER, store_a.id),
            "admin_a": ("admin_a@qr.id", UserRole.STORE_ADMIN, store_a.id),
            "cashier_a": ("cashier_a@qr.id", UserRole.CASHIER, store_a.id),
            "owner_b": ("owner_b@qr.id", UserRole.STORE_OWNER, store_b.id),
            "sup_a_user": ("sup_a@qr.id", UserRole.SUPPLIER, None),
            "sup_b_user": ("sup_b@qr.id", UserRole.SUPPLIER, None),
            "system_admin": ("sys@qr.id", UserRole.SYSTEM_ADMIN, None),
        }
        ids: dict[str, uuid.UUID] = {"store_a": store_a.id, "store_b": store_b.id}
        for key, (email, role, s_id) in users_spec.items():
            u = User(
                store_id=s_id,
                email=email,
                full_name=key,
                password_hash=hash_password("QrTestPass123!"),
                role=role.value,
                is_active=True,
            )
            db.add(u)
            db.flush()
            ids[key] = u.id

        sup_a = Supplier(
            store_id=store_a.id,
            user_id=ids["sup_a_user"],
            supplier_code="SUP-QR-A",
            name="Pemasok QR A",
            normalized_name="pemasok qr a",
            phone="+62 819-1111-2222",
            address="Rahasia Alamat Pemasok A",
            cooperation_status="active",
        )
        sup_b = Supplier(
            store_id=store_b.id,
            user_id=ids["sup_b_user"],
            supplier_code="SUP-QR-B",
            name="Pemasok QR B",
            normalized_name="pemasok qr b",
            cooperation_status="active",
        )
        db.add_all([sup_a, sup_b])
        db.flush()
        ids["sup_a"] = sup_a.id
        ids["sup_b"] = sup_b.id
        db.commit()

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in [
            ("owner_a", "owner_a@qr.id"),
            ("admin_a", "admin_a@qr.id"),
            ("cashier_a", "cashier_a@qr.id"),
            ("owner_b", "owner_b@qr.id"),
            ("sup_a_user", "sup_a@qr.id"),
            ("sup_b_user", "sup_b@qr.id"),
            ("system_admin", "sys@qr.id"),
        ]:
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "QrTestPass123!"},
            )
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]

        yield client, db_manager, tokens, ids


def _auth(tokens: dict[str, str], key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens[key]}"}


@pytest.mark.integration
def test_supplier_qr_lifecycle_scan_qris_rejection_and_regeneration(
    supplier_qr_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, db_manager, tokens, ids = supplier_qr_env

    # Unauthenticated generate/scan blocked
    assert client.post(f"/api/v1/suppliers/{ids['sup_a']}/qr/generate").status_code == 401
    assert client.post("/api/v1/suppliers/qr/scan", json={"payload": "x"}).status_code == 401

    # Forbidden roles cannot generate QR (including store_admin without delegation)
    for denied in ("admin_a", "cashier_a", "sup_a_user", "system_admin", "owner_b"):
        assert (
            client.post(
                f"/api/v1/suppliers/{ids['sup_a']}/qr/generate",
                headers=_auth(tokens, denied),
            ).status_code
            == 403
        )

    # Owner A generates QR for Supplier A
    gen_resp = client.post(
        f"/api/v1/suppliers/{ids['sup_a']}/qr/generate",
        headers=_auth(tokens, "owner_a"),
    )
    assert gen_resp.status_code == 200
    qr1 = gen_resp.json()
    assert qr1["payload"].startswith("KULAKAN:SUPPLIER:V1:")
    assert "<svg" in qr1["svg_image"]
    assert qr1["png_data_uri"].startswith("data:image/png;base64,")

    # Idempotent without force_regenerate=true
    gen_same = client.post(
        f"/api/v1/suppliers/{ids['sup_a']}/qr/generate",
        headers=_auth(tokens, "owner_a"),
    )
    assert gen_same.status_code == 200
    assert gen_same.json()["qr_code_id"] == qr1["qr_code_id"]

    # Linked supplier A can view own QR; supplier B / owner B cannot
    assert (
        client.get(
            f"/api/v1/suppliers/{ids['sup_a']}/qr",
            headers=_auth(tokens, "sup_a_user"),
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/suppliers/{ids['sup_a']}/qr",
            headers=_auth(tokens, "sup_b_user"),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/suppliers/{ids['sup_a']}/qr",
            headers=_auth(tokens, "owner_b"),
        ).status_code
        == 403
    )

    # Valid scan in Store A succeeds and omits private contact fields (address/phone)
    scan_ok = client.post(
        "/api/v1/suppliers/qr/scan",
        headers=_auth(tokens, "owner_a"),
        json={"payload": qr1["payload"]},
    )
    assert scan_ok.status_code == 200
    scan_body = scan_ok.json()
    assert scan_body["valid"] is True
    assert scan_body["supplier"]["id"] == str(ids["sup_a"])
    assert "phone" not in scan_body["supplier"]
    assert "address" not in scan_body["supplier"]

    # Cross-store scan (Store B scanning Store A QR) is indistinguishable from unknown QR (404)
    assert (
        client.post(
            "/api/v1/suppliers/qr/scan",
            headers=_auth(tokens, "owner_b"),
            json={"payload": qr1["payload"]},
        ).status_code
        == 404
    )

    # Payment QRIS rejected strictly with 422
    qris_resp = client.post(
        "/api/v1/suppliers/qr/scan",
        headers=_auth(tokens, "owner_a"),
        json={"payload": "00020101021126670016ID.CO.QRIS.WWW5802ID5910Toko63041234"},
    )
    assert qris_resp.status_code == 422
    assert qris_resp.json()["error"]["code"] == "INVALID_SUPPLIER_QR_PAYLOAD"

    # Regenerate replaces active QR and immediately invalidates old QR
    regen_resp = client.post(
        f"/api/v1/suppliers/{ids['sup_a']}/qr/generate",
        headers=_auth(tokens, "owner_a"),
        json={"force_regenerate": True},
    )
    assert regen_resp.status_code == 200
    qr2 = regen_resp.json()
    assert qr2["qr_code_id"] != qr1["qr_code_id"]

    # Old QR scan fails (revoked), new QR scan succeeds
    old_scan = client.post(
        "/api/v1/suppliers/qr/scan",
        headers=_auth(tokens, "owner_a"),
        json={"payload": qr1["payload"]},
    )
    assert old_scan.status_code == 409
    assert old_scan.json()["error"]["code"] == "SUPPLIER_QR_REVOKED"

    assert (
        client.post(
            "/api/v1/suppliers/qr/scan",
            headers=_auth(tokens, "owner_a"),
            json={"payload": qr2["payload"]},
        ).status_code
        == 200
    )

    # Store Admin cannot revoke QR (Owner-only permission); Owner succeeds
    assert (
        client.post(
            f"/api/v1/suppliers/{ids['sup_a']}/qr/revoke",
            headers=_auth(tokens, "admin_a"),
            json={"reason": "Attempt by admin"},
        ).status_code
        == 403
    )
    rev_resp = client.post(
        f"/api/v1/suppliers/{ids['sup_a']}/qr/revoke",
        headers=_auth(tokens, "owner_a"),
        json={"reason": "Lost physical card"},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["qr_is_active"] is False

    # Scanning or retrieving revoked QR returns 409
    assert (
        client.post(
            "/api/v1/suppliers/qr/scan",
            headers=_auth(tokens, "owner_a"),
            json={"payload": qr2["payload"]},
        ).status_code
        == 409
    )
    assert (
        client.get(
            f"/api/v1/suppliers/{ids['sup_a']}/qr",
            headers=_auth(tokens, "owner_a"),
        ).status_code
        == 409
    )

    with db_manager.session_factory() as db:
        actions = {row.action for row in db.scalars(select(AuditLog)).all()}
        assert {
            "supplier.qr_generated",
            "supplier.qr_regenerated",
            "supplier.qr_revoked",
        } <= actions


@pytest.mark.integration
def test_inactive_supplier_qr_scan_fails_with_conflict(
    supplier_qr_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, _db_manager, tokens, ids = supplier_qr_env

    gen = client.post(
        f"/api/v1/suppliers/{ids['sup_a']}/qr/generate",
        headers=_auth(tokens, "owner_a"),
    ).json()

    # Suspend supplier without deleting QR -> scan must fail
    suspend = client.patch(
        f"/api/v1/suppliers/{ids['sup_a']}",
        headers=_auth(tokens, "owner_a"),
        json={"cooperation_status": "suspended"},
    )
    assert suspend.status_code == 200

    scan = client.post(
        "/api/v1/suppliers/qr/scan",
        headers=_auth(tokens, "owner_a"),
        json={"payload": gen["payload"]},
    )
    assert scan.status_code == 409
    assert scan.json()["error"]["code"] == "SUPPLIER_INACTIVE"
