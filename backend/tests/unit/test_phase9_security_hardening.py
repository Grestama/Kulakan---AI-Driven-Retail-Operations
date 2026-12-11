"""Phase 9 — Security Headers, UU PDP Privacy Disclosure, Strict Schemas & Payment SHA-512 Tests."""

from __future__ import annotations

import hashlib
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.db.models import Base, Store, User
from app.db.session import DatabaseManager
from app.integrations.midtrans.signature import MidtransSignatureVerifier
from app.main import create_app

_PW = "Phase9SecurityPass123!"


@pytest.fixture
def phase9_client() -> Generator[tuple[TestClient, dict[str, str]], None, None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase9-security-test-signing-key-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store = Store(name="Warung Aman", status="active")
        db.add(store)
        db.flush()
        db.add(
            User(
                store_id=store.id,
                full_name="Owner Aman",
                email="owner@phase9.kulakan.id",
                password_hash=hash_password(_PW),
                role="store_owner",
                is_active=True,
                account_status="active",
            )
        )
        db.commit()

    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@phase9.kulakan.id", "password": _PW},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        yield client, headers

    db_manager.dispose()


@pytest.mark.unit
def test_security_headers_and_no_store_on_sensitive_routes(
    phase9_client: tuple[TestClient, dict[str, str]],
) -> None:
    client, headers = phase9_client
    for path in (
        "/api/v1/procurement/summary",
        "/api/v1/whatsapp/ops/policy",
        "/api/v1/recipes/overview",
        "/api/v1/waste",
        "/api/v1/stock-counts",
    ):
        resp = client.get(path, headers=headers)
        assert resp.status_code == 200, f"{path}: {resp.text}"
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("x-frame-options") == "DENY"
        assert resp.headers.get("x-permitted-cross-domain-policies") == "none"
        assert resp.headers.get("cache-control") == "no-store"


@pytest.mark.unit
def test_privacy_disclosure_endpoint_uupdp_and_no_secrets(
    phase9_client: tuple[TestClient, dict[str, str]],
) -> None:
    client, _ = phase9_client
    resp = client.get("/api/v1/system/privacy-disclosure")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "UU No. 27 Tahun 2022" in body["legal_framework"]
    assert "SHA-512" in body["payment_verification_policy"]
    assert len(body["data_categories"]) >= 4
    assert "phase9-security-test-signing-key" not in resp.text


@pytest.mark.unit
def test_extra_forbid_blocks_mass_assignment_on_new_endpoints(
    phase9_client: tuple[TestClient, dict[str, str]],
) -> None:
    client, headers = phase9_client
    resp = client.post(
        "/api/v1/procurement/shopping-lists",
        headers=headers,
        json={"title": "List", "unexpected_admin_flag": True},
    )
    assert resp.status_code == 422

    resp2 = client.post(
        "/api/v1/whatsapp/ops/simulate-command",
        headers=headers,
        json={"message_text": "STOK", "override_store_id": "1234"},
    )
    assert resp2.status_code == 422


@pytest.mark.unit
def test_midtrans_sha512_signature_validation_strict() -> None:
    server_key = "SB-Mid-server-TESTKEY123"
    order_id = "ORDER-2026-001"
    status_code = "200"
    gross_amount = "50000.00"
    valid_sig = hashlib.sha512(
        f"{order_id}{status_code}{gross_amount}{server_key}".encode()
    ).hexdigest()

    verifier = MidtransSignatureVerifier([server_key])
    assert verifier.verify(
        order_id=order_id,
        status_code=status_code,
        gross_amount=gross_amount,
        provided_signature=valid_sig,
    )
    assert not verifier.verify(
        order_id=order_id,
        status_code=status_code,
        gross_amount="50001.00",  # Tampered amount MUST fail
        provided_signature=valid_sig,
    )
