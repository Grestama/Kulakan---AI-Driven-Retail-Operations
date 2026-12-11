"""Integration tests for BYO-Merchant Multi-Tenant Midtrans, Key Rotation, RBAC & Migration."""

from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy import inspect as sa_inspect

from app.core.config.settings import Settings, get_settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    AuditLog,
    Base,
    InventoryBatch,
    Product,
    Store,
    StorePaymentConfig,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.midtrans import compute_midtrans_signature
from app.main import create_app

_MERCHANT_A_ID = "G111111111"
_MERCHANT_A_KEY_V1 = "SB-Mid-server-MerchantAKeyV1Secret001"
_MERCHANT_A_KEY_V2 = "SB-Mid-server-MerchantAKeyV2Rotated002"
_MERCHANT_A_PROD_KEY = "Mid-server-MerchantAProdSecret009"

_MERCHANT_B_ID = "G222222222"
_MERCHANT_B_KEY = "SB-Mid-server-MerchantBKeySecret001"


class _MultiMerchantSimulator:
    """Auth-aware Midtrans Core API simulator distinguishing merchants by Basic Auth key."""

    def __init__(self) -> None:
        self.key_to_merchant = {
            _MERCHANT_A_KEY_V1: _MERCHANT_A_ID,
            _MERCHANT_A_KEY_V2: _MERCHANT_A_ID,
            _MERCHANT_A_PROD_KEY: _MERCHANT_A_ID,
            _MERCHANT_B_KEY: _MERCHANT_B_ID,
        }
        self.charges: list[dict[str, Any]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        import base64

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Basic "):
            return httpx.Response(
                401, json={"status_code": "401", "status_message": "Missing auth"}
            )
        decoded = base64.b64decode(auth_header.split(" ", 1)[1]).decode("utf-8")
        server_key = decoded.rstrip(":")
        merchant_id = self.key_to_merchant.get(server_key)
        if merchant_id is None:
            return httpx.Response(401, json={"status_code": "401", "status_message": "Invalid key"})

        if request.method == "GET" and request.url.path.endswith("/status"):
            return httpx.Response(
                200,
                json={"status_code": "404", "status_message": "Transaction doesn't exist."},
            )

        if request.method == "POST" and request.url.path == "/v2/charge":
            body = json.loads(request.content.decode("utf-8"))
            order_id = body["transaction_details"]["order_id"]
            gross = Decimal(body["transaction_details"]["gross_amount"]).quantize(Decimal("0.01"))
            tx_id = f"tx-{merchant_id.lower()}-{uuid.uuid4().hex[:8]}"
            self.charges.append(
                {
                    "merchant_id": merchant_id,
                    "server_key": server_key,
                    "order_id": order_id,
                    "idempotency_header": request.headers.get("Idempotency-Key"),
                    "custom_expiry": body.get("custom_expiry"),
                }
            )
            return httpx.Response(
                200,
                json={
                    "status_code": "201",
                    "status_message": "QRIS transaction is created",
                    "transaction_id": tx_id,
                    "order_id": order_id,
                    "merchant_id": merchant_id,
                    "gross_amount": f"{gross:.2f}",
                    "currency": "IDR",
                    "payment_type": "qris",
                    "transaction_time": "2026-12-11 15:00:00",
                    "expiry_time": "2026-12-11 15:15:00",
                    "transaction_status": "pending",
                    "fraud_status": "accept",
                    "acquirer": "gopay",
                    "qr_string": f"000201010212{merchant_id}{order_id}",
                    "actions": [
                        {
                            "name": "generate-qr-code",
                            "method": "GET",
                            "url": f"https://api.sandbox.midtrans.com/v2/qris/{tx_id}/qr-code",
                        }
                    ],
                },
            )
        return httpx.Response(404, json={"status_code": "404"})


def _seed_store(
    db: Any,
    *,
    name: str,
    email_prefix: str,
) -> dict[str, Any]:
    store = Store(name=name, status="active")
    db.add(store)
    db.flush()

    owner = User(
        store_id=store.id,
        email=f"owner@{email_prefix}.id",
        full_name=f"Owner {name}",
        password_hash=hash_password("SecurePass123"),
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    admin = User(
        store_id=store.id,
        email=f"admin@{email_prefix}.id",
        full_name=f"Admin {name}",
        password_hash=hash_password("SecurePass123"),
        role=UserRole.STORE_ADMIN.value,
        is_active=True,
    )
    cashier = User(
        store_id=store.id,
        email=f"cashier@{email_prefix}.id",
        full_name=f"Kasir {name}",
        password_hash=hash_password("SecurePass123"),
        role=UserRole.CASHIER.value,
        is_active=True,
    )
    product = Product(
        store_id=store.id,
        name=f"Bakpia {name}",
        normalized_name=f"bakpia {name.lower()}",
        category="Oleh-Oleh",
        unit="kotak",
        sale_price=Decimal("30000.00"),
        status="active",
    )
    db.add_all([owner, admin, cashier, product])
    db.flush()

    batch = InventoryBatch(
        store_id=store.id,
        product_id=product.id,
        batch_code=f"B-{email_prefix.upper()}-01",
        source_type="store_owned",
        product_name_snapshot=product.name,
        unit_snapshot=product.unit,
        received_at=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 25),
        expiration_status="known",
        initial_quantity=50,
        remaining_quantity=50,
        unit_cost=Decimal("20000.00"),
        status="active",
    )
    db.add(batch)
    db.flush()
    return {
        "store_id": store.id,
        "owner_email": owner.email,
        "admin_email": admin.email,
        "cashier_email": cashier.email,
        "product_id": product.id,
        "batch_id": batch.id,
    }


def _login_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePass123"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _confirm_sale(
    client: TestClient,
    headers: dict[str, str],
    product_id: uuid.UUID,
    key_prefix: str,
) -> dict[str, Any]:
    cart = client.post(
        "/api/v1/pos/carts",
        headers=headers,
        json={"items": [{"product_id": str(product_id), "quantity": 1}]},
    )
    assert cart.status_code == 201, cart.text
    sale_id = cart.json()["id"]
    confirm = client.post(
        f"/api/v1/pos/carts/{sale_id}/confirm",
        headers=headers,
        json={
            "idempotency_key": f"chk-{key_prefix}",
            "expected_grand_total": cart.json()["grand_total"],
            "accept_price_changes": True,
        },
    )
    assert confirm.status_code == 200, confirm.text
    return confirm.json()


@pytest.fixture
def byo_ctx() -> Generator[tuple[TestClient, DatabaseManager, _MultiMerchantSimulator, dict], None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="byo-merchant-test-jwt-secret-strong-32chars",
        payment_credentials_encryption_key="byo-merchant-dedicated-aes-key-32chars",
        midtrans_provider="midtrans",
        midtrans_environment="sandbox",
        midtrans_server_key=None,
        midtrans_signature_secret_key=None,
        payment_webhook_rate_limit_per_minute=200,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    simulator = _MultiMerchantSimulator()

    with db_manager.session_factory() as db:
        store_a = _seed_store(db, name="Warung A", email_prefix="warunga")
        store_b = _seed_store(db, name="Kedai B", email_prefix="kedaib")
        store_c = _seed_store(db, name="Toko C", email_prefix="tokoc")
        db.commit()

    app = create_app(settings=settings, db_manager=db_manager)
    app.state.payment_transport = httpx.MockTransport(simulator.handle)

    with TestClient(app) as client:
        yield client, db_manager, simulator, {"a": store_a, "b": store_b, "c": store_c}

    db_manager.dispose()


@pytest.mark.integration
def test_byo_merchant_multi_tenant_isolation_key_rotation_and_rbac(byo_ctx) -> None:
    client, db_manager, simulator, stores = byo_ctx
    a_owner = _login_headers(client, stores["a"]["owner_email"])
    a_admin = _login_headers(client, stores["a"]["admin_email"])
    a_cashier = _login_headers(client, stores["a"]["cashier_email"])
    b_owner = _login_headers(client, stores["b"]["owner_email"])
    b_cashier = _login_headers(client, stores["b"]["cashier_email"])
    c_cashier = _login_headers(client, stores["c"]["cashier_email"])

    # 1. RBAC: Admin & Cashier CANNOT access gateway settings; CAN read POS capabilities
    assert client.get("/api/v1/settings/payment-gateway", headers=a_admin).status_code == 403
    assert client.get("/api/v1/settings/payment-gateway", headers=a_cashier).status_code == 403
    assert (
        client.put(
            "/api/v1/settings/payment-gateway/sandbox",
            headers=a_cashier,
            json={
                "merchant_id": _MERCHANT_A_ID,
                "server_key": _MERCHANT_A_KEY_V1,
                "qris_expiry_minutes": 15,
            },
        ).status_code
        == 403
    )

    cap_c = client.get("/api/v1/payments/capabilities", headers=c_cashier)
    assert cap_c.status_code == 200
    assert cap_c.json()["cash_enabled"] is True
    assert cap_c.json()["qris_enabled"] is False
    assert cap_c.json()["qris_status"] == "not_configured"

    # 2. Store C without Midtrans: Cash POS works 100%, QRIS fails closed cleanly (503)
    sale_c = _confirm_sale(client, c_cashier, stores["c"]["product_id"], "c-cash-1")
    cash_c = client.post(
        "/api/v1/payments/cash",
        headers={**c_cashier, "Idempotency-Key": "cash-c-1"},
        json={"sale_id": sale_c["id"], "cash_received": "50000.00"},
    )
    assert cash_c.status_code == 201, cash_c.text
    assert cash_c.json()["payment"]["status"] == "paid"

    sale_c2 = _confirm_sale(client, c_cashier, stores["c"]["product_id"], "c-qris-fail")
    qris_c = client.post(
        "/api/v1/payments/qris",
        headers={**c_cashier, "Idempotency-Key": "qris-c-1"},
        json={"sale_id": sale_c2["id"]},
    )
    assert qris_c.status_code == 503

    # 3. Environment prefix hygiene: reject Sandbox key on Production slot
    bad_prod = client.put(
        "/api/v1/settings/payment-gateway/production",
        headers=a_owner,
        json={
            "merchant_id": _MERCHANT_A_ID,
            "server_key": _MERCHANT_A_KEY_V1,
            "qris_expiry_minutes": 15,
        },
    )
    assert bad_prod.status_code == 422

    # 4. Store A & Store B connect their own Midtrans accounts independently (zero raw key leaked)
    cfg_a_sb = client.put(
        "/api/v1/settings/payment-gateway/sandbox",
        headers=a_owner,
        json={
            "merchant_id": _MERCHANT_A_ID,
            "server_key": _MERCHANT_A_KEY_V1,
            "qris_expiry_minutes": 20,
            "verify_connection": True,
            "enable_after_verify": True,
        },
    )
    assert cfg_a_sb.status_code == 200, cfg_a_sb.text
    assert _MERCHANT_A_KEY_V1 not in cfg_a_sb.text
    assert cfg_a_sb.json()["active_environment"] == "sandbox"
    assert cfg_a_sb.json()["sandbox"]["verification_status"] == "verified"

    cfg_b_sb = client.put(
        "/api/v1/settings/payment-gateway/sandbox",
        headers=b_owner,
        json={
            "merchant_id": _MERCHANT_B_ID,
            "server_key": _MERCHANT_B_KEY,
            "qris_expiry_minutes": 15,
            "verify_connection": True,
            "enable_after_verify": True,
        },
    )
    assert cfg_b_sb.status_code == 200, cfg_b_sb.text
    assert _MERCHANT_B_KEY not in cfg_b_sb.text

    # 5. Store A also saves Production slot independently WITHOUT overwriting Sandbox!
    cfg_a_prod = client.put(
        "/api/v1/settings/payment-gateway/production",
        headers=a_owner,
        json={
            "merchant_id": _MERCHANT_A_ID,
            "server_key": _MERCHANT_A_PROD_KEY,
            "qris_expiry_minutes": 15,
            "verify_connection": True,
            "enable_after_verify": False,
        },
    )
    assert cfg_a_prod.status_code == 200, cfg_a_prod.text
    assert cfg_a_prod.json()["active_environment"] == "sandbox"
    assert cfg_a_prod.json()["production"]["verification_status"] == "verified"

    # 6. Both Store A & Store B issue QRIS concurrently via their own credentials
    sale_a1 = _confirm_sale(client, a_cashier, stores["a"]["product_id"], "a-qris-1")
    pay_a1 = client.post(
        "/api/v1/payments/qris",
        headers={**a_cashier, "Idempotency-Key": "qris-a-1"},
        json={"sale_id": sale_a1["id"]},
    )
    assert pay_a1.status_code == 201, pay_a1.text
    gw_order_a1 = pay_a1.json()["active_attempt"]["gateway_order_id"]
    gw_tx_a1 = pay_a1.json()["active_attempt"]["gateway_transaction_id"]

    sale_b1 = _confirm_sale(client, b_cashier, stores["b"]["product_id"], "b-qris-1")
    pay_b1 = client.post(
        "/api/v1/payments/qris",
        headers={**b_cashier, "Idempotency-Key": "qris-b-1"},
        json={"sale_id": sale_b1["id"]},
    )
    assert pay_b1.status_code == 201, pay_b1.text
    gw_order_b1 = pay_b1.json()["active_attempt"]["gateway_order_id"]
    gw_tx_b1 = pay_b1.json()["active_attempt"]["gateway_transaction_id"]

    # Verify charges routed to exact per-tenant credentials + custom_expiry + Idempotency-Key <= 46
    assert any(
        c["order_id"] == gw_order_a1
        and c["server_key"] == _MERCHANT_A_KEY_V1
        and c["custom_expiry"] == {"expiry_duration": 20, "unit": "minute"}
        and c["idempotency_header"]
        and len(c["idempotency_header"]) <= 46
        for c in simulator.charges
    )
    assert any(
        c["order_id"] == gw_order_b1 and c["server_key"] == _MERCHANT_B_KEY
        for c in simulator.charges
    )

    # 7. Cross-merchant spoofing MUST be rejected (Merchant A's key CANNOT sign Merchant B's order)
    spoof_sig = compute_midtrans_signature(
        order_id=gw_order_b1,
        status_code="200",
        gross_amount="30000.00",
        signature_secret_key=_MERCHANT_A_KEY_V1,
    )
    spoof_resp = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": gw_order_b1,
            "transaction_id": gw_tx_b1,
            "merchant_id": _MERCHANT_B_ID,
            "payment_type": "qris",
            "gross_amount": "30000.00",
            "currency": "IDR",
            "status_code": "200",
            "transaction_status": "settlement",
            "fraud_status": "accept",
            "signature_key": spoof_sig,
        },
    )
    assert spoof_resp.status_code == 401

    # Legitimate Store B webhook signed with Merchant B's key succeeds via SINGLE central endpoint
    sig_b1 = compute_midtrans_signature(
        order_id=gw_order_b1,
        status_code="200",
        gross_amount="30000.00",
        signature_secret_key=_MERCHANT_B_KEY,
    )
    wh_b1 = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": gw_order_b1,
            "transaction_id": gw_tx_b1,
            "merchant_id": _MERCHANT_B_ID,
            "payment_type": "qris",
            "gross_amount": "30000.00",
            "currency": "IDR",
            "status_code": "200",
            "transaction_status": "settlement",
            "fraud_status": "accept",
            "signature_key": sig_b1,
        },
    )
    assert wh_b1.status_code == 200, wh_b1.text
    assert wh_b1.json()["payment_status"] == "paid"

    # 8. Key rotation mid-flight: Store A rotates Sandbox Server Key v1 -> v2 while a1 is PENDING!
    rot_a = client.put(
        "/api/v1/settings/payment-gateway/sandbox",
        headers=a_owner,
        json={
            "merchant_id": _MERCHANT_A_ID,
            "server_key": _MERCHANT_A_KEY_V2,
            "qris_expiry_minutes": 15,
            "verify_connection": True,
            "enable_after_verify": True,
        },
    )
    assert rot_a.status_code == 200, rot_a.text
    assert rot_a.json()["sandbox"]["credential_version"] == 2

    # In-flight payment a1 created under v1 STILL verifies against v1 Server Key!
    sig_a1_v1 = compute_midtrans_signature(
        order_id=gw_order_a1,
        status_code="200",
        gross_amount="30000.00",
        signature_secret_key=_MERCHANT_A_KEY_V1,
    )
    wh_a1 = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": gw_order_a1,
            "transaction_id": gw_tx_a1,
            "merchant_id": _MERCHANT_A_ID,
            "payment_type": "qris",
            "gross_amount": "30000.00",
            "currency": "IDR",
            "status_code": "200",
            "transaction_status": "settlement",
            "fraud_status": "accept",
            "signature_key": sig_a1_v1,
        },
    )
    assert wh_a1.status_code == 200, wh_a1.text
    assert wh_a1.json()["payment_status"] == "paid"

    # Zero raw Server Keys in DB plaintext or AuditLog metadata
    with db_manager.session_factory() as db:
        configs = db.scalars(select(StorePaymentConfig)).all()
        for cfg in configs:
            assert _MERCHANT_A_KEY_V1 not in cfg.server_key_encrypted
            assert _MERCHANT_A_KEY_V2 not in cfg.server_key_encrypted
            assert _MERCHANT_B_KEY not in cfg.server_key_encrypted
        logs = db.scalars(select(AuditLog)).all()
        for log_row in logs:
            dumped = json.dumps(log_row.metadata_json or {})
            assert _MERCHANT_A_KEY_V1 not in dumped
            assert _MERCHANT_A_KEY_V2 not in dumped
            assert _MERCHANT_B_KEY not in dumped


@pytest.mark.integration
def test_alembic_byo_merchant_migration_20261212_0022(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "byo_migration_test.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", "")
    get_settings.cache_clear()
    assert get_settings().alembic_database_url == sqlite_url

    backend_root = Path(__file__).resolve().parents[2]
    alembic_cfg = AlembicConfig(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", sqlite_url)

    try:
        alembic_command.upgrade(alembic_cfg, "20261212_0022")
        engine = create_engine(sqlite_url)
        try:
            insp = sa_inspect(engine)
            assert "store_payment_configs" in insp.get_table_names()
            att_cols = {c["name"] for c in insp.get_columns("payment_attempts")}
            assert {"payment_config_id", "gateway_environment"}.issubset(att_cols)
        finally:
            engine.dispose()

        alembic_command.downgrade(alembic_cfg, "20261211_0021")
        engine_down = create_engine(sqlite_url)
        try:
            insp_down = sa_inspect(engine_down)
            assert "store_payment_configs" not in insp_down.get_table_names()
            att_cols_down = {c["name"] for c in insp_down.get_columns("payment_attempts")}
            assert "payment_config_id" not in att_cols_down
        finally:
            engine_down.dispose()

        alembic_command.upgrade(alembic_cfg, "20261212_0022")
    finally:
        get_settings.cache_clear()
