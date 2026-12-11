"""Phase 8 — Compliant WhatsApp Business Operational Channel, Linking, Commands & Cost Tests."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.db.models import (
    Base,
    InventoryBatch,
    Product,
    Store,
    User,
    WhatsAppUsageRecord,
)
from app.db.session import DatabaseManager
from app.main import create_app

_PW = "Phase8WhatsAppPass123!"
_APP_SECRET = "meta-test-app-secret-32chars"
_VERIFY_TOKEN = "meta-verify-token-kulakan"
Ctx = tuple[TestClient, DatabaseManager, dict[str, dict[str, str]], dict[str, uuid.UUID]]


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _sign_meta(raw: bytes) -> str:
    digest = hmac.new(_APP_SECRET.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


@pytest.fixture
def phase8_ctx() -> Generator[Ctx, None, None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase8-whatsapp-test-signing-key-32bytes",
        whatsapp_mode="production",
        whatsapp_demo_mode_enabled=True,
        whatsapp_verify_token=_VERIFY_TOKEN,
        whatsapp_app_secret=_APP_SECRET,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    ids: dict[str, uuid.UUID] = {}
    with db_manager.session_factory() as db:
        store = Store(name="Warung WA Ops", status="active")
        db.add(store)
        db.flush()

        owner = User(
            store_id=store.id,
            full_name="Owner WA",
            email="owner@phase8.kulakan.id",
            password_hash=hash_password(_PW),
            role="store_owner",
            is_active=True,
            account_status="active",
        )
        supplier_user = User(
            store_id=store.id,
            full_name="Supplier WA",
            email="supplier@phase8.kulakan.id",
            password_hash=hash_password(_PW),
            role="supplier",
            is_active=True,
            account_status="active",
        )
        db.add_all([owner, supplier_user])
        db.flush()

        ayam = Product(
            store_id=store.id,
            name="Ayam Kampung",
            normalized_name="ayam kampung",
            category="Protein",
            unit="gram",
            catalog_type="ingredient",
            sale_price=Decimal("0"),
            min_stock_threshold=1000,
            target_stock_level=3000,
            status="active",
        )
        db.add(ayam)
        db.flush()

        now = datetime.now(UTC)
        db.add(
            InventoryBatch(
                store_id=store.id,
                product_id=ayam.id,
                batch_code="AYM-WA-01",
                source_type="store_owned",
                origin_classification="manual_intake",
                product_name_snapshot="Ayam Kampung",
                unit_snapshot="gram",
                received_at=now,
                initial_quantity=500,
                remaining_quantity=500,
                unit_cost=Decimal("50.00"),
                expiry_date=(now + timedelta(days=2)).date(),
                expiration_status="known",
                status="active",
            )
        )
        db.commit()
        ids.update({"store": store.id, "owner": owner.id, "supplier_user": supplier_user.id})

    with TestClient(app) as client:
        headers = {"owner": _login(client, "owner@phase8.kulakan.id")}
        yield client, db_manager, headers, ids

    db_manager.dispose()


@pytest.mark.unit
def test_policy_linking_allowlisted_commands_and_meta_webhook(phase8_ctx: Ctx) -> None:
    client, db_manager, headers, ids = phase8_ctx
    h = headers["owner"]

    # 1. Policy confirms Meta compliance & no general-purpose AI chatbot
    pol = client.get("/api/v1/whatsapp/ops/policy", headers=h)
    assert pol.status_code == 200
    assert pol.json()["general_purpose_ai_chatbot_enabled"] is False
    assert pol.json()["web_is_primary_source_of_truth"] is True

    # 2. Initiate & verify UMKM owner WhatsApp link; reject supplier account linking
    bad_sup = client.post(
        "/api/v1/whatsapp/ops/links",
        headers=h,
        json={"phone_number": "+6281234567000", "user_id": str(ids["supplier_user"])},
    )
    assert bad_sup.status_code == 403

    init = client.post(
        "/api/v1/whatsapp/ops/links",
        headers=h,
        json={"phone_number": "081234567890"},
    )
    assert init.status_code == 201, init.text
    link_id = init.json()["link"]["id"]
    code = init.json()["verification_code"]

    # Wrong code fails
    bad_code = client.post(
        "/api/v1/whatsapp/ops/links/verify",
        headers=h,
        json={"link_id": link_id, "verification_code": "WRONG1"},
    )
    assert bad_code.status_code == 422

    ok_ver = client.post(
        "/api/v1/whatsapp/ops/links/verify",
        headers=h,
        json={"link_id": link_id, "verification_code": code},
    )
    assert ok_ver.status_code == 200
    assert ok_ver.json()["status"] == "verified"

    # 3. Allowlisted Operational Commands vs Out-of-Scope General AI rejection
    stok_res = client.post(
        "/api/v1/whatsapp/ops/simulate-command",
        headers=h,
        json={"message_text": "STOK Ayam"},
    )
    assert stok_res.status_code == 200
    assert stok_res.json()["matched_command"] == "STOK"
    assert stok_res.json()["allowed"] is True
    assert "Ayam Kampung" in stok_res.json()["reply_text"]

    exp_res = client.post(
        "/api/v1/whatsapp/ops/simulate-command",
        headers=h,
        json={"message_text": "KEDALUWARSA"},
    )
    assert exp_res.status_code == 200
    assert "AYM-WA-01" in exp_res.json()["reply_text"]

    oos_res = client.post(
        "/api/v1/whatsapp/ops/simulate-command",
        headers=h,
        json={"message_text": "Tolong buatkan puisi tentang hujan sore hari"},
    )
    assert oos_res.status_code == 200
    assert oos_res.json()["matched_command"] == "OUT_OF_SCOPE"
    assert oos_res.json()["allowed"] is False

    # 4. Meta Cloud API Webhook GET challenge + POST HMAC-SHA256 inbound + delivery status update
    get_ok = client.get(
        "/api/v1/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": _VERIFY_TOKEN,
            "hub.challenge": "123456789",
        },
    )
    assert get_ok.status_code == 200 and get_ok.text == "123456789"

    payload_dict = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.ops.inbound.1",
                                    "from": "6281234567890",
                                    "type": "text",
                                    "text": {"body": "BELANJA"},
                                }
                            ]
                        }
                    }
                ]
            }
        ],
    }
    raw_bytes = json.dumps(payload_dict).encode("utf-8")
    post_ok = client.post(
        "/api/v1/whatsapp/webhook",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign_meta(raw_bytes),
        },
    )
    assert post_ok.status_code == 200, post_ok.text
    assert post_ok.json()["processed_count"] == 1

    # Inject a tracked outbound wamid & verify Meta delivery status webhook updates it
    with db_manager.session_factory() as db:
        db.add(
            WhatsAppUsageRecord(
                store_id=ids["store"],
                wamid="wamid.out.track.1",
                direction="outbound",
                channel_mode="production",
                message_category="utility",
                delivery_status="sent",
                estimated_cost_idr=Decimal("356.65"),
                billable=True,
                within_free_tier=False,
            )
        )
        db.commit()

    status_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "statuses": [
                                {
                                    "id": "wamid.out.track.1",
                                    "status": "delivered",
                                    "recipient_id": "6281234567890",
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    raw_st = json.dumps(status_payload).encode("utf-8")
    st_resp = client.post(
        "/api/v1/whatsapp/webhook",
        content=raw_st,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign_meta(raw_st),
        },
    )
    assert st_resp.status_code == 200
    with db_manager.session_factory() as db:
        tracked = db.scalar(
            select(WhatsAppUsageRecord).where(WhatsAppUsageRecord.wamid == "wamid.out.track.1")
        )
        assert tracked is not None and tracked.delivery_status == "delivered"

    # 5. Usage & Indonesia Rate Card summary (1 utility = Rp356.65 + 11% PPN = Rp395.88)
    usage = client.get("/api/v1/whatsapp/ops/usage", headers=h)
    assert usage.status_code == 200
    u_data = usage.json()
    assert Decimal(u_data["rate_card"]["utility_idr"]) == Decimal("356.65")
    assert Decimal(u_data["rate_card"]["marketing_idr"]) == Decimal("586.33")
    assert Decimal(u_data["estimated_cost_before_tax_idr"]) == Decimal("356.65")
    assert Decimal(u_data["estimated_ppn_idr"]) == Decimal("39.23")
    assert Decimal(u_data["estimated_total_cost_idr"]) == Decimal("395.88")

    # 6. Templates CRUD & Unlink
    tpl = client.post(
        "/api/v1/whatsapp/ops/templates",
        headers=h,
        json={
            "template_name": "kulakan_expiry_alert",
            "purpose_code": "expiry_alert",
            "category": "utility",
            "body_preview": "Halo {{1}}, batch {{2}} akan kedaluwarsa pada {{3}}.",
        },
    )
    assert tpl.status_code == 201

    unlinked = client.delete(f"/api/v1/whatsapp/ops/links/{link_id}", headers=h)
    assert unlinked.status_code == 200
    assert unlinked.json()["status"] == "unlinked"
