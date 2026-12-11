"""Comprehensive Phase 9 Midtrans Dynamic QRIS integration tests (Subphase 9.8 A–F).

Uses the real ``MidtransCoreAPIClient`` backed by ``httpx.MockTransport`` reproducing authentic
Midtrans Core API v2 Sandbox responses without sending live external network traffic.
"""

import json
import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    Base,
    InventoryBatch,
    PaymentNotificationEvent,
    Product,
    Sale,
    StockMovement,
    StockReservation,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.midtrans import (
    MidtransCoreAPIClient,
    compute_midtrans_signature,
)
from app.main import create_app
from app.modules.payments.enums import (
    NotificationProcessingStatus,
    NotificationVerificationStatus,
    ReconciliationStatus,
    StockReservationStatus,
)
from app.modules.pos.enums import SaleStatus, StockDeductionStatus

_TEST_SERVER_KEY = "SB-Mid-server-TestSecretKey987654321"
_TEST_SIGNATURE_KEY = "SB-Mid-signature-SecretKey123456789"
_TEST_MERCHANT_ID = "G987654321"


class SandboxSimulator:
    """Faithful in-memory Midtrans Core API v2 Sandbox HTTP simulator for httpx.MockTransport."""

    def __init__(self) -> None:
        self.transactions: dict[str, dict[str, Any]] = {}
        self.charge_calls: list[dict[str, Any]] = []
        self.next_charge_behavior: str | None = None  # "timeout" | "connect_error" | "reject_406"
        self.force_cancel_412: bool = False

    def set_status(
        self,
        gateway_order_id: str,
        *,
        transaction_status: str,
        status_code: str = "200",
        fraud_status: str = "accept",
        settlement_time: str | None = None,
    ) -> None:
        tx = self.transactions[gateway_order_id]
        tx["transaction_status"] = transaction_status
        tx["status_code"] = status_code
        tx["fraud_status"] = fraud_status
        if settlement_time is not None:
            tx["settlement_time"] = settlement_time
        elif transaction_status == "settlement":
            tx["settlement_time"] = "2026-12-05 14:10:00"

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/v2/charge":
            body = json.loads(request.content.decode("utf-8"))
            self.charge_calls.append(body)
            behavior = self.next_charge_behavior
            self.next_charge_behavior = None
            if behavior == "timeout":
                raise httpx.ReadTimeout("Simulated Midtrans sandbox timeout")
            if behavior == "connect_error":
                raise httpx.ConnectError("Simulated Midtrans sandbox connection failure")
            if behavior == "reject_406":
                return httpx.Response(
                    200,
                    json={
                        "status_code": "406",
                        "status_message": "Duplicate order ID or invalid merchant state",
                    },
                )

            order_id = body["transaction_details"]["order_id"]
            gross = Decimal(body["transaction_details"]["gross_amount"]).quantize(Decimal("0.01"))
            tx_id = f"sb-tx-{uuid.uuid4().hex[:12]}"
            acquirer = body.get("qris", {}).get("acquirer", "gopay")
            record = {
                "status_code": "201",
                "status_message": "QRIS transaction is created",
                "transaction_id": tx_id,
                "order_id": order_id,
                "merchant_id": _TEST_MERCHANT_ID,
                "gross_amount": f"{gross:.2f}",
                "currency": "IDR",
                "payment_type": "qris",
                "transaction_time": "2026-12-05 14:00:00",
                "expiry_time": "2026-12-05 14:15:00",
                "transaction_status": "pending",
                "fraud_status": "accept",
                "acquirer": acquirer,
                "qr_string": f"00020101021226660014ID.MIDTRANS.SB.{order_id}5802ID6304CAFE",
                "actions": [
                    {
                        "name": "generate-qr-code",
                        "method": "GET",
                        "url": f"https://api.sandbox.midtrans.com/v2/qris/{tx_id}/qr-code",
                    }
                ],
            }
            self.transactions[order_id] = record
            return httpx.Response(200, json=record)

        if request.method == "GET" and request.url.path.endswith("/status"):
            order_id = request.url.path.split("/")[2]
            tx = self.transactions.get(order_id)
            if tx is None:
                return httpx.Response(
                    200,
                    json={"status_code": "404", "status_message": "Transaction doesn't exist."},
                )
            return httpx.Response(200, json=tx)

        if request.method == "POST" and request.url.path.endswith("/cancel"):
            order_id = request.url.path.split("/")[2]
            tx = self.transactions.get(order_id)
            if tx is None:
                return httpx.Response(
                    200,
                    json={"status_code": "404", "status_message": "Transaction doesn't exist."},
                )
            if self.force_cancel_412 or tx["transaction_status"] == "settlement":
                return httpx.Response(
                    200,
                    json={
                        "status_code": "412",
                        "status_message": "Merchant cannot modify status of the transaction",
                    },
                )
            tx["transaction_status"] = "cancel"
            tx["status_code"] = "200"
            return httpx.Response(
                200,
                json={
                    "status_code": "200",
                    "status_message": "Success, transaction is canceled",
                    "transaction_id": tx["transaction_id"],
                    "order_id": order_id,
                    "transaction_status": "cancel",
                },
            )

        return httpx.Response(500, json={"status_code": "500", "status_message": "Unexpected"})


def _build_webhook_payload(
    *,
    order_id: str,
    transaction_id: str | None,
    gross_amount: str,
    status_code: str,
    transaction_status: str,
    signature_secret: str = _TEST_SIGNATURE_KEY,
    merchant_id: str = _TEST_MERCHANT_ID,
    currency: str = "IDR",
    payment_type: str = "qris",
    fraud_status: str = "accept",
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sig = compute_midtrans_signature(
        order_id=order_id,
        status_code=status_code,
        gross_amount=gross_amount,
        signature_secret_key=signature_secret,
    )
    body: dict[str, Any] = {
        "order_id": order_id,
        "transaction_id": transaction_id,
        "merchant_id": merchant_id,
        "payment_type": payment_type,
        "gross_amount": gross_amount,
        "currency": currency,
        "status_code": status_code,
        "transaction_status": transaction_status,
        "fraud_status": fraud_status,
        "transaction_time": "2026-12-05 14:00:00",
        "signature_key": sig,
    }
    if transaction_status == "settlement":
        body["settlement_time"] = "2026-12-05 14:02:00"
    if extra_fields:
        body.update(extra_fields)
    return body


@pytest.fixture
def payment_api_ctx() -> Generator[
    tuple[
        TestClient,
        DatabaseManager,
        SandboxSimulator,
        dict[str, str],
        dict[str, uuid.UUID],
    ],
    None,
    None,
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase9-payment-integration-secret-key-with-strong-entropy-32b",
        midtrans_provider="midtrans",
        midtrans_environment="sandbox",
        midtrans_merchant_id=_TEST_MERCHANT_ID,
        midtrans_server_key=_TEST_SERVER_KEY,
        midtrans_signature_secret_key=_TEST_SIGNATURE_KEY,
        payment_webhook_rate_limit_per_minute=100,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    simulator = SandboxSimulator()
    app.state.payment_provider = MidtransCoreAPIClient(
        server_key=_TEST_SERVER_KEY,
        api_base_url=settings.effective_midtrans_api_base_url,
        transport=httpx.MockTransport(simulator.handle),
    )

    now = datetime.now(UTC)
    today = date.today()

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Oleh-Oleh Malioboro", status="active", timezone="Asia/Jakarta")
        store_b = Store(name="Toko Oleh-Oleh Kotagede", status="active", timezone="Asia/Jakarta")
        db.add_all([store_a, store_b])
        db.flush()

        accounts = {
            "owner_a": ("owner@toko-a.id", "Owner A", UserRole.STORE_OWNER, store_a.id),
            "cashier_a": ("cashier@toko-a.id", "Kasir A", UserRole.CASHIER, store_a.id),
            "admin_a": ("admin@toko-a.id", "Admin A", UserRole.STORE_ADMIN, store_a.id),
            "supplier_a": ("supplier@toko-a.id", "Supplier A", UserRole.SUPPLIER, None),
            "sysadmin": ("sysadmin@kulakan.id", "SysAdmin", UserRole.SYSTEM_ADMIN, None),
            "cashier_b": ("cashier@toko-b.id", "Kasir B", UserRole.CASHIER, store_b.id),
        }
        ids: dict[str, uuid.UUID] = {"store_a": store_a.id, "store_b": store_b.id}
        for key, (email, name, role, sid) in accounts.items():
            u = User(
                store_id=sid,
                email=email,
                full_name=name,
                password_hash=hash_password("SecurePass123"),
                role=role.value,
                is_active=True,
            )
            db.add(u)
            db.flush()
            ids[key] = u.id

        db.add(
            Supplier(
                store_id=store_a.id,
                user_id=ids["supplier_a"],
                supplier_code="SUP-A-01",
                name="UMKM Bakpia",
                normalized_name="umkm bakpia",
                cooperation_status="active",
            )
        )

        bakpia = Product(
            store_id=store_a.id,
            name="Bakpia Original",
            normalized_name="bakpia original",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        geplak = Product(
            store_id=store_a.id,
            name="Geplak Bantul",
            normalized_name="geplak bantul",
            category="Oleh-Oleh",
            unit="kotak",
            sale_price=Decimal("15000.00"),
            status="active",
        )
        db.add_all([bakpia, geplak])
        db.flush()
        ids["bakpia"] = bakpia.id
        ids["geplak"] = geplak.id

        # FEFO batches for Bakpia: expired (10), B1 exp +3d (3), B2 exp +10d (7)
        b_exp = InventoryBatch(
            store_id=store_a.id,
            product_id=bakpia.id,
            batch_code="B-BAK-EXP",
            source_type="store_owned",
            product_name_snapshot=bakpia.name,
            unit_snapshot=bakpia.unit,
            received_at=now - timedelta(days=30),
            expiry_date=today - timedelta(days=2),
            expiration_status="known",
            initial_quantity=10,
            remaining_quantity=10,
            status="active",
        )
        b1 = InventoryBatch(
            store_id=store_a.id,
            product_id=bakpia.id,
            batch_code="B-BAK-001",
            source_type="store_owned",
            product_name_snapshot=bakpia.name,
            unit_snapshot=bakpia.unit,
            received_at=now - timedelta(days=3),
            expiry_date=today + timedelta(days=3),
            expiration_status="known",
            initial_quantity=3,
            remaining_quantity=3,
            status="active",
        )
        b2 = InventoryBatch(
            store_id=store_a.id,
            product_id=bakpia.id,
            batch_code="B-BAK-002",
            source_type="store_owned",
            product_name_snapshot=bakpia.name,
            unit_snapshot=bakpia.unit,
            received_at=now - timedelta(days=1),
            expiry_date=today + timedelta(days=10),
            expiration_status="known",
            initial_quantity=7,
            remaining_quantity=7,
            status="active",
        )
        b_gep = InventoryBatch(
            store_id=store_a.id,
            product_id=geplak.id,
            batch_code="B-GEP-001",
            source_type="store_owned",
            product_name_snapshot=geplak.name,
            unit_snapshot=geplak.unit,
            received_at=now - timedelta(days=1),
            expiry_date=today + timedelta(days=14),
            expiration_status="known",
            initial_quantity=10,
            remaining_quantity=10,
            status="active",
        )
        db.add_all([b_exp, b1, b2, b_gep])
        db.commit()
        ids["b_exp"] = b_exp.id
        ids["b1"] = b1.id
        ids["b2"] = b2.id
        ids["b_gep"] = b_gep.id

    with TestClient(app) as client:
        tokens: dict[str, str] = {}
        for key, (email, _, _, _) in accounts.items():
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "SecurePass123"},
            )
            assert login_resp.status_code == 200
            tokens[key] = login_resp.json()["access_token"]
        yield client, db_manager, simulator, tokens, ids

    db_manager.dispose()


def _create_confirmed_order(
    client: TestClient,
    token: str,
    items: list[tuple[uuid.UUID, int]],
    *,
    key_prefix: str,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    cart = client.post(
        "/api/v1/pos/carts",
        headers=headers,
        json={"idempotency_key": f"cart-{key_prefix}"},
    )
    assert cart.status_code == 201
    sale_id = cart.json()["id"]

    for prod_id, qty in items:
        add_resp = client.post(
            f"/api/v1/pos/carts/{sale_id}/items",
            headers=headers,
            json={"product_id": str(prod_id), "quantity": qty},
        )
        assert add_resp.status_code == 200

    confirm = client.post(
        f"/api/v1/pos/carts/{sale_id}/confirm",
        headers={**headers, "Idempotency-Key": f"chk-{key_prefix}"},
        json={},
    )
    assert confirm.status_code == 200
    return confirm.json()


@pytest.mark.integration
def test_e2e_qris_creation_webhook_settlement_fefo_deduction_receipt_and_replays(
    payment_api_ctx,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Covers end-to-end POS -> QRIS -> Pending Receipt Gate -> Webhook -> FEFO -> Final Receipt."""
    client, db_manager, simulator, tokens, ids = payment_api_ctx
    cashier_h = {"Authorization": f"Bearer {tokens['cashier_a']}"}

    # 1. Confirm order: 5 Bakpia (125,000) + 2 Geplak (30,000) = 155,000 IDR
    order = _create_confirmed_order(
        client,
        tokens["cashier_a"],
        [(ids["bakpia"], 5), (ids["geplak"], 2)],
        key_prefix="e2e-1",
    )
    sale_id = order["id"]
    assert Decimal(order["grand_total"]) == Decimal("155000.00")

    # 2. Manipulated client payload trying to override amount or status MUST be rejected (422)
    tampered = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "tamper-1"},
        json={"sale_id": sale_id, "amount": "1.00", "status": "paid"},
    )
    assert tampered.status_code == 422

    # 3. Create valid QRIS via real MidtransCoreAPIClient + MockTransport
    with caplog.at_level("DEBUG"):
        create_resp = client.post(
            "/api/v1/payments/qris",
            headers={**cashier_h, "Idempotency-Key": "pay-e2e-1"},
            json={"sale_id": sale_id},
        )
    assert create_resp.status_code == 201
    pay = create_resp.json()
    payment_id = pay["id"]
    assert pay["status"] == "pending"
    assert Decimal(pay["amount"]) == Decimal("155000.00")
    assert pay["currency"] == "IDR"
    gw_id = pay["active_attempt"]["gateway_order_id"]
    assert gw_id.startswith("KLK-") and gw_id.endswith("-P01") and len(gw_id) <= 50
    assert pay["active_attempt"]["qr_string"].startswith("000201")
    assert pay["active_attempt"]["qr_code_url"].startswith("https://api.sandbox.midtrans.com/")
    assert pay["active_attempt"]["qris_expires_at"] is not None

    # Secrets MUST NEVER appear in responses or logs!
    assert _TEST_SERVER_KEY not in create_resp.text
    assert _TEST_SIGNATURE_KEY not in create_resp.text
    assert _TEST_SERVER_KEY not in caplog.text
    assert _TEST_SIGNATURE_KEY not in caplog.text

    # 4. Safe read endpoints (by-id, by-sale, /qris, /attempts)
    qris_resp = client.get(f"/api/v1/payments/{payment_id}/qris", headers=cashier_h)
    assert qris_resp.status_code == 200
    assert qris_resp.json()["qr_string"] == pay["active_attempt"]["qr_string"]
    assert _TEST_SERVER_KEY not in qris_resp.text

    by_sale = client.get(f"/api/v1/payments/by-sale/{sale_id}", headers=cashier_h)
    assert by_sale.status_code == 200
    assert by_sale.json()["id"] == payment_id

    # 5. Idempotent replay with same Idempotency-Key returns same payment without 2nd Midtrans call
    charge_count_before = len(simulator.charge_calls)
    replay_resp = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "pay-e2e-1"},
        json={"sale_id": sale_id},
    )
    assert replay_resp.status_code == 201
    assert replay_resp.json()["idempotent_replay"] is True
    assert len(simulator.charge_calls) == charge_count_before

    # 6. Duplicate active attempt with different key is blocked (409)
    dup_active = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "pay-e2e-second-key"},
        json={"sale_id": sale_id},
    )
    assert dup_active.status_code == 409
    assert dup_active.json()["error"]["code"] == "ACTIVE_PAYMENT_ATTEMPT_EXISTS"

    # 7. Phase 8 POS cancel is blocked while active QRIS exists (cannot bypass Midtrans!)
    pos_cancel_blocked = client.post(
        f"/api/v1/pos/sales/{sale_id}/cancel",
        headers=cashier_h,
        json={"reason": "Coba batalkan langsung tanpa lewat payment"},
    )
    assert pos_cancel_blocked.status_code == 409

    # 8. Pending payment MUST NOT deduct physical stock yet, MUST reserve FEFO & block final receipt
    with db_manager.session_factory() as db:
        assert db.get(InventoryBatch, ids["b1"]).remaining_quantity == 3
        assert db.get(InventoryBatch, ids["b2"]).remaining_quantity == 7
        assert db.get(InventoryBatch, ids["b_exp"]).remaining_quantity == 10
        assert len(list(db.scalars(select(StockMovement)).all())) == 0
        active_res = list(
            db.scalars(
                select(StockReservation).where(
                    StockReservation.status == StockReservationStatus.ACTIVE.value
                )
            ).all()
        )
        assert sum(r.reserved_quantity for r in active_res if r.product_id == ids["bakpia"]) == 5

    # Competing POS cart requesting 6 Bakpia (only 5 unreserved out of 10!) fails stock validation!
    cart2 = client.post("/api/v1/pos/carts", headers=cashier_h, json={}).json()["id"]
    client.post(
        f"/api/v1/pos/carts/{cart2}/items",
        headers=cashier_h,
        json={"product_id": str(ids["bakpia"]), "quantity": 6},
    )
    val2 = client.post(f"/api/v1/pos/carts/{cart2}/validate-stock", headers=cashier_h)
    assert val2.status_code == 200
    assert val2.json()["is_valid"] is False
    assert val2.json()["items"][0]["total_available_quantity"] == 5

    # Final receipt blocked (409) while pending; preview works
    final_pending = client.get(f"/api/v1/pos/sales/{sale_id}/receipt/final", headers=cashier_h)
    assert final_pending.status_code == 409
    preview_pending = client.get(f"/api/v1/pos/sales/{sale_id}/receipt/preview", headers=cashier_h)
    assert preview_pending.status_code == 200
    assert preview_pending.json()["receipt_type"] == "preview"

    # 9. Webhook: Public (NO Authorization header!), tolerates extra unknown Midtrans fields
    gw_order_id = pay["active_attempt"]["gateway_order_id"]
    gw_tx_id = pay["active_attempt"]["gateway_transaction_id"]

    # First: pending notification with extra unknown Midtrans fields -> 200
    pending_wh = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_order_id,
            transaction_id=gw_tx_id,
            gross_amount="155000.00",
            status_code="201",
            transaction_status="pending",
            extra_fields={"future_midtrans_field_2027": "preserved_safely", "issuer": "gopay"},
        ),
    )
    assert pending_wh.status_code == 200

    # Second: verified settlement notification -> 200, marks PAID, deducts FEFO ONCE
    settle_body = _build_webhook_payload(
        order_id=gw_order_id,
        transaction_id=gw_tx_id,
        gross_amount="155000.00",
        status_code="200",
        transaction_status="settlement",
        extra_fields={"acquirer_reference_number": "ARN-999999"},
    )
    settle_wh = client.post("/api/v1/payments/webhooks/midtrans", json=settle_body)
    assert settle_wh.status_code == 200
    assert settle_wh.json()["payment_status"] == "paid"
    assert settle_wh.json()["processing_status"] == NotificationProcessingStatus.PROCESSED.value

    # Verify FEFO deduction: B1 (3->0 depleted), B2 (7->5), B_EXP untouched (10), Geplak (10->8)
    with db_manager.session_factory() as db:
        assert db.get(InventoryBatch, ids["b1"]).remaining_quantity == 0
        assert db.get(InventoryBatch, ids["b1"]).status == "depleted"
        assert db.get(InventoryBatch, ids["b2"]).remaining_quantity == 5
        assert db.get(InventoryBatch, ids["b_exp"]).remaining_quantity == 10
        assert db.get(InventoryBatch, ids["b_gep"]).remaining_quantity == 8
        mvs = list(db.scalars(select(StockMovement)).all())
        assert len(mvs) == 3  # B1 (3) + B2 (2) + Geplak (2)
        assert all(m.movement_type == "sale_deduction" for m in mvs)
        assert sum(-m.quantity_change for m in mvs) == 7

    # Duplicate settlement webhook -> 200 duplicate=True, NO double stock deduction
    dup_settle = client.post("/api/v1/payments/webhooks/midtrans", json=settle_body)
    assert dup_settle.status_code == 200
    assert dup_settle.json()["duplicate"] is True
    with db_manager.session_factory() as db:
        assert db.get(InventoryBatch, ids["b2"]).remaining_quantity == 5
        assert len(list(db.scalars(select(StockMovement)).all())) == 3

    # Out-of-order expire webhook arriving AFTER settlement -> ignored_out_of_order, stays PAID!
    ooo_expire = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_order_id,
            transaction_id=gw_tx_id,
            gross_amount="155000.00",
            status_code="407",
            transaction_status="expire",
        ),
    )
    assert ooo_expire.status_code == 200
    assert (
        ooo_expire.json()["processing_status"]
        == NotificationProcessingStatus.IGNORED_OUT_OF_ORDER.value
    )
    assert (
        client.get(f"/api/v1/payments/{payment_id}", headers=cashier_h).json()["status"] == "paid"
    )

    # 10. Final Receipt now unlocked & linked cleanly to verified Midtrans payment!
    final_rcp = client.get(f"/api/v1/pos/sales/{sale_id}/receipt/final", headers=cashier_h)
    assert final_rcp.status_code == 200
    rcp_data = final_rcp.json()
    assert rcp_data["receipt_type"] == "final"
    assert rcp_data["is_final_payment_proof"] is True
    assert rcp_data["payment_method"] == "qris"
    assert rcp_data["payment_reference"] == gw_tx_id
    assert rcp_data["stock_deduction_status"] == StockDeductionStatus.DEDUCTED.value

    # Creating another QRIS on an already PAID order is blocked (409)
    repay_paid = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "pay-already-paid"},
        json={"sale_id": sale_id},
    )
    assert repay_paid.status_code == 409


@pytest.mark.integration
def test_webhook_security_validation_mismatches_malformed_and_db_error_non_2xx(
    payment_api_ctx,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Covers all negative webhook verification cases (Subphase 9.8 B)."""
    client, db_manager, _simulator, tokens, ids = payment_api_ctx
    cashier_h = {"Authorization": f"Bearer {tokens['cashier_a']}"}

    order = _create_confirmed_order(
        client,
        tokens["cashier_a"],
        [(ids["geplak"], 2)],
        key_prefix="wh-sec",
    )
    pay = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "pay-wh-sec"},
        json={"sale_id": order["id"]},
    ).json()
    gw_order_id = pay["active_attempt"]["gateway_order_id"]
    gw_tx_id = pay["active_attempt"]["gateway_transaction_id"]

    # 1. Invalid signature (e.g., forged using Server Key instead of Signature Secret Key!) -> 401
    bad_sig = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_order_id,
            transaction_id=gw_tx_id,
            gross_amount="30000.00",
            status_code="200",
            transaction_status="settlement",
            signature_secret=_TEST_SERVER_KEY,  # Wrong key!
        ),
    )
    assert bad_sig.status_code == 401
    assert bad_sig.json()["error"]["code"] == "INVALID_PAYMENT_SIGNATURE"
    assert _TEST_SIGNATURE_KEY not in bad_sig.text

    # 2. Wrong order_id (valid signature for unknown order) -> 422
    wrong_order = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id="KUL-ORD-UNKNOWN-P01",
            transaction_id="tx-unknown",
            gross_amount="30000.00",
            status_code="200",
            transaction_status="settlement",
        ),
    )
    assert wrong_order.status_code == 422
    assert wrong_order.json()["error"]["code"] == "PAYMENT_VERIFICATION_MISMATCH"

    # 3. Wrong transaction_id -> 422
    wrong_tx = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_order_id,
            transaction_id="tx-tampered-999",
            gross_amount="30000.00",
            status_code="200",
            transaction_status="settlement",
        ),
    )
    assert wrong_tx.status_code == 422

    # 4. Wrong gross_amount -> 422
    wrong_amt = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_order_id,
            transaction_id=gw_tx_id,
            gross_amount="29000.00",
            status_code="200",
            transaction_status="settlement",
        ),
    )
    assert wrong_amt.status_code == 422

    # 5. Wrong currency -> 422
    wrong_curr = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_order_id,
            transaction_id=gw_tx_id,
            gross_amount="30000.00",
            status_code="200",
            transaction_status="settlement",
            currency="USD",
        ),
    )
    assert wrong_curr.status_code == 422

    # 6. Wrong merchant_id -> 422
    wrong_merchant = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_order_id,
            transaction_id=gw_tx_id,
            gross_amount="30000.00",
            status_code="200",
            transaction_status="settlement",
            merchant_id="G000WRONG",
        ),
    )
    assert wrong_merchant.status_code == 422

    # 7. Malformed / missing required fields payload -> 422
    bad_json = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={"order_id": gw_order_id},
    )
    assert bad_json.status_code == 422

    # Verify rejected events were persisted safely WITHOUT storing signature_key
    with db_manager.session_factory() as db:
        events = list(db.scalars(select(PaymentNotificationEvent)).all())
        assert any(
            e.verification_status == NotificationVerificationStatus.REJECTED_INVALID_SIGNATURE.value
            for e in events
        )
        assert any(
            e.verification_status == NotificationVerificationStatus.REJECTED_MISMATCH.value
            for e in events
        )
        for ev in events:
            assert "signature_key" not in (ev.minimal_payload_json or {})

    # 8. DB persistence error during webhook processing MUST return non-2xx (never false 200!)
    from sqlalchemy.orm import Session as SASession

    real_commit = SASession.commit

    def _fail_commit(self):
        raise OperationalError("COMMIT", {}, Exception("simulated db outage"))

    monkeypatch.setattr(SASession, "commit", _fail_commit)
    try:
        db_err = client.post(
            "/api/v1/payments/webhooks/midtrans",
            json=_build_webhook_payload(
                order_id=gw_order_id,
                transaction_id=gw_tx_id,
                gross_amount="30000.00",
                status_code="200",
                transaction_status="settlement",
            ),
        )
        assert db_err.status_code >= 500
    finally:
        monkeypatch.setattr(SASession, "commit", real_commit)

    # Payment stayed cleanly pending (zero partial state!)
    assert (
        client.get(f"/api/v1/payments/{pay['id']}", headers=cashier_h).json()["status"] == "pending"
    )


@pytest.mark.integration
def test_provider_failures_timeout_reconcile_retry_expiry_deny_cancel_and_late_reallocation(
    payment_api_ctx,
) -> None:
    """Covers rejection, timeout, connect error, expire, deny, cancel, retry & reconcile."""
    client, db_manager, simulator, tokens, ids = payment_api_ctx
    cashier_h = {"Authorization": f"Bearer {tokens['cashier_a']}"}
    owner_h = {"Authorization": f"Bearer {tokens['owner_a']}"}

    # Invalid/unknown order -> 404
    missing_order = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "missing-ord"},
        json={"sale_id": str(uuid.uuid4())},
    )
    assert missing_order.status_code == 404

    # Draft cart (not confirmed) -> 409
    draft_id = client.post("/api/v1/pos/carts", headers=cashier_h, json={}).json()["id"]
    draft_pay = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "draft-pay"},
        json={"sale_id": draft_id},
    )
    assert draft_pay.status_code == 409

    # Cancelled order -> 409
    cancel_ord = _create_confirmed_order(
        client, tokens["cashier_a"], [(ids["geplak"], 1)], key_prefix="cancel-ord"
    )
    client.post(
        f"/api/v1/pos/sales/{cancel_ord['id']}/cancel",
        headers=cashier_h,
        json={"reason": "Pelanggan batal sebelum bayar"},
    )
    pay_cancelled = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "pay-cancelled"},
        json={"sale_id": cancel_ord["id"]},
    )
    assert pay_cancelled.status_code == 409

    # Order 1: Provider 406 rejected -> 502, failed, reservations released -> retry succeeds!
    ord1 = _create_confirmed_order(
        client, tokens["cashier_a"], [(ids["geplak"], 2)], key_prefix="rej-retry"
    )
    simulator.next_charge_behavior = "reject_406"
    rej = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "ord1-att1"},
        json={"sale_id": ord1["id"]},
    )
    assert rej.status_code == 502
    pay1 = client.get(f"/api/v1/payments/by-sale/{ord1['id']}", headers=cashier_h).json()
    assert pay1["status"] == "failed"

    # Retry creates Attempt #2 (-P02)
    retry1 = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "ord1-att2"},
        json={"sale_id": ord1["id"]},
    )
    assert retry1.status_code == 201
    assert retry1.json()["active_attempt"]["attempt_number"] == 2
    assert retry1.json()["active_attempt"]["gateway_order_id"].endswith("-P02")

    # Deny webhook releases reservations cleanly
    gw_ord_1_2 = retry1.json()["active_attempt"]["gateway_order_id"]
    gw_tx_1_2 = retry1.json()["active_attempt"]["gateway_transaction_id"]
    deny_wh = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_ord_1_2,
            transaction_id=gw_tx_1_2,
            gross_amount="30000.00",
            status_code="202",
            transaction_status="deny",
            fraud_status="deny",
        ),
    )
    assert deny_wh.status_code == 200
    assert deny_wh.json()["payment_status"] == "failed"

    # Retry Attempt #3 (-P03) -> expire via webhook -> duplicate expire does not error ->
    # late settlement arrives -> fresh FEFO reallocation succeeds cleanly!
    retry2 = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "ord1-att3"},
        json={"sale_id": ord1["id"]},
    ).json()
    gw_ord_1_3 = retry2["active_attempt"]["gateway_order_id"]
    gw_tx_1_3 = retry2["active_attempt"]["gateway_transaction_id"]
    exp_body = _build_webhook_payload(
        order_id=gw_ord_1_3,
        transaction_id=gw_tx_1_3,
        gross_amount="30000.00",
        status_code="407",
        transaction_status="expire",
    )
    assert client.post("/api/v1/payments/webhooks/midtrans", json=exp_body).status_code == 200
    assert (
        client.post("/api/v1/payments/webhooks/midtrans", json=exp_body).json()["duplicate"] is True
    )

    # Late verified settlement -> fresh FEFO reallocation deducts 2 Geplak cleanly!
    late_ok = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json=_build_webhook_payload(
            order_id=gw_ord_1_3,
            transaction_id=gw_tx_1_3,
            gross_amount="30000.00",
            status_code="200",
            transaction_status="settlement",
        ),
    )
    assert late_ok.status_code == 200
    assert late_ok.json()["payment_status"] == "paid"
    with db_manager.session_factory() as db:
        assert db.get(InventoryBatch, ids["b_gep"]).remaining_quantity == 8
        assert db.get(Sale, uuid.UUID(ord1["id"])).stock_deduction_status == "deducted"

    # Inspect full attempt history (3 attempts preserved!)
    hist = client.get(f"/api/v1/payments/{pay1['id']}/attempts", headers=owner_h)
    assert hist.status_code == 200
    assert len(hist.json()["attempts"]) == 3
    assert [a["attempt_number"] for a in hist.json()["attempts"]] == [1, 2, 3]

    # Order 2: Timeout (504) -> reconciliation_required -> status check / reconcile -> 404 -> failed
    ord2 = _create_confirmed_order(
        client, tokens["cashier_a"], [(ids["geplak"], 1)], key_prefix="timeout-ord"
    )
    simulator.next_charge_behavior = "timeout"
    t_resp = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "ord2-timeout"},
        json={"sale_id": ord2["id"]},
    )
    assert t_resp.status_code == 504
    pay2_id = t_resp.json()["error"]["details"]["payment_id"]
    rec2 = client.post(f"/api/v1/payments/{pay2_id}/reconcile", headers=owner_h)
    assert rec2.status_code == 200
    assert rec2.json()["status"] == "failed"
    assert rec2.json()["reconciliation_status"] == ReconciliationStatus.RECONCILED.value

    # Order 3: Connection failure (502) -> reconciliation_required -> cancel falls back to reconcile
    ord3 = _create_confirmed_order(
        client, tokens["cashier_a"], [(ids["geplak"], 1)], key_prefix="conn-ord"
    )
    simulator.next_charge_behavior = "connect_error"
    c_err = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "ord3-conn"},
        json={"sale_id": ord3["id"]},
    )
    assert c_err.status_code == 502

    # Order 4: Normal pending -> status/check syncs Midtrans settlement (webhook missed scenario!)
    ord4 = _create_confirmed_order(
        client, tokens["cashier_a"], [(ids["geplak"], 1)], key_prefix="poll-settle"
    )
    p4 = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "ord4-poll"},
        json={"sale_id": ord4["id"]},
    ).json()
    simulator.set_status(
        p4["active_attempt"]["gateway_order_id"],
        transaction_status="settlement",
    )
    checked = client.post(f"/api/v1/payments/{p4['id']}/status/check", headers=cashier_h)
    assert checked.status_code == 200
    assert checked.json()["status"] == "paid"
    assert checked.json()["stock_deduction_status"] == "deducted"

    # Order 5: Explicit cancel notifies Midtrans & releases reservation
    ord5 = _create_confirmed_order(
        client, tokens["cashier_a"], [(ids["geplak"], 1)], key_prefix="cancel-pay"
    )
    p5 = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_h, "Idempotency-Key": "ord5-cancel"},
        json={"sale_id": ord5["id"]},
    ).json()
    cancelled = client.post(
        f"/api/v1/payments/{p5['id']}/cancel",
        headers=cashier_h,
        json={"reason": "Customer switched payment method"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["sale_status"] == SaleStatus.CANCELLED.value


@pytest.mark.integration
def test_rbac_tenant_isolation_unconfigured_provider_and_webhook_rate_limit(
    payment_api_ctx,
) -> None:
    """Covers RBAC denials, cross-store isolation, fail-closed 503 unconfigured, and rate limit."""
    client, _db_manager, _simulator, tokens, ids = payment_api_ctx
    cashier_a = {"Authorization": f"Bearer {tokens['cashier_a']}"}

    order = _create_confirmed_order(
        client, tokens["cashier_a"], [(ids["geplak"], 1)], key_prefix="rbac-ord"
    )
    pay = client.post(
        "/api/v1/payments/qris",
        headers={**cashier_a, "Idempotency-Key": "rbac-pay"},
        json={"sale_id": order["id"]},
    ).json()
    pay_id = pay["id"]

    # Supplier, SystemAdmin, and Store B Cashier strictly denied (403)
    for role_key in ("supplier_a", "sysadmin", "cashier_b"):
        h = {"Authorization": f"Bearer {tokens[role_key]}"}
        assert client.get(f"/api/v1/payments/{pay_id}", headers=h).status_code == 403
        assert client.get(f"/api/v1/payments/{pay_id}/qris", headers=h).status_code == 403
        assert client.get(f"/api/v1/payments/{pay_id}/attempts", headers=h).status_code == 403
        assert client.post(f"/api/v1/payments/{pay_id}/status/check", headers=h).status_code == 403
        assert client.post(f"/api/v1/payments/{pay_id}/reconcile", headers=h).status_code == 403
        assert (
            client.post(
                f"/api/v1/payments/{pay_id}/cancel",
                headers=h,
                json={"reason": "Unauthorized attempt"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/payments/qris",
                headers={**h, "Idempotency-Key": f"unauth-{role_key}"},
                json={"sale_id": order["id"]},
            ).status_code
            == 403
        )

    # Store Admin has operational POS access (409 on duplicate payment attempt for existing sale)
    admin_h = {"Authorization": f"Bearer {tokens['admin_a']}"}
    assert client.get(f"/api/v1/payments/{pay_id}", headers=admin_h).status_code == 200
    assert (
        client.post(
            "/api/v1/payments/qris",
            headers={**admin_h, "Idempotency-Key": "admin-create"},
            json={"sale_id": order["id"]},
        ).status_code
        == 409
    )

    # Missing Midtrans credentials fails closed (HTTP 503, NEVER falls back to mock!)
    unconfigured_settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        secret_key="phase9-unconfigured-test-secret-key-with-strong-entropy-32b",
        midtrans_provider="midtrans",
        payment_webhook_rate_limit_per_minute=2,
    )
    unconf_db = DatabaseManager(unconfigured_settings)
    Base.metadata.create_all(unconf_db.engine)
    unconf_app = create_app(settings=unconfigured_settings, db_manager=unconf_db)
    try:
        with unconf_db.session_factory() as db:
            st = Store(name="Toko Unconf", status="active")
            db.add(st)
            db.flush()
            usr = User(
                store_id=st.id,
                email="kasir@unconf.id",
                full_name="Kasir Unconf",
                password_hash=hash_password("SecurePass123"),
                role=UserRole.CASHIER.value,
                is_active=True,
            )
            db.add(usr)
            db.commit()

        with TestClient(unconf_app) as uclient:
            tok = uclient.post(
                "/api/v1/auth/login",
                json={"email": "kasir@unconf.id", "password": "SecurePass123"},
            ).json()["access_token"]
            res_503 = uclient.post(
                "/api/v1/payments/qris",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "no-cred"},
                json={"sale_id": str(uuid.uuid4())},
            )
            assert res_503.status_code == 503
            assert res_503.json()["error"]["code"] == "PAYMENT_PROVIDER_UNAVAILABLE"

            # Webhook fails closed 503 when Signature Secret Key missing, and rate-limits after 2!
            wh_sample = {
                "order_id": "ORD-1",
                "status_code": "200",
                "gross_amount": "10000.00",
                "signature_key": "a" * 128,
                "transaction_status": "settlement",
            }
            assert (
                uclient.post("/api/v1/payments/webhooks/midtrans", json=wh_sample).status_code
                == 503
            )
            assert (
                uclient.post("/api/v1/payments/webhooks/midtrans", json=wh_sample).status_code
                == 503
            )
            assert (
                uclient.post("/api/v1/payments/webhooks/midtrans", json=wh_sample).status_code
                == 429
            )
    finally:
        unconf_db.dispose()
