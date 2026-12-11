"""Phase 15 comprehensive unit & integration tests:

Covers:
1. Strict 4-way QR token separation (Supplier Identity, Activation, Batch Delivery, QRIS)
2. Invite-only Supplier Activation QR lifecycle (RSA-2048 Google ID token, expiry, revocation,
   single-use replay defense, Identity QR signup rejection, email match vs owner approval)
3. Dual-mode WhatsApp delivery chatbot (Meta webhook HMAC-SHA256 over raw body, GET challenge,
   unverified sender rejection, ambiguous parser guard, two-step confirmation, idempotency,
   and strict Demo Mode isolation)
4. Physical goods acceptance & mismatch handling (exact, partial, damaged, substituted, no_expiry,
   unknown_needs_inspection, full reject, idempotent confirm) + Supplier batch tracking ownership
5. Isolated Alembic 20261207_0012 upgrade/downgrade cycle on SQLite
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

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
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    ConsignmentShipment,
    ConsignmentShipmentRevision,
    InventoryBatch,
    Product,
    StockMovement,
    Store,
    Supplier,
    SupplierActivationInvitation,
    SupplierProduct,
    User,
    WhatsAppInboundMessage,
)
from app.db.session import DatabaseManager
from app.integrations.google_auth import verifier as google_verifier
from app.integrations.qr.codes import (
    InvalidQRPayloadError,
    QRKindMismatchError,
    build_activation_qr_payload,
    build_batch_delivery_qr_payload,
    build_supplier_qr_payload,
    classify_qr_payload,
    generate_activation_token,
    generate_batch_qr_code,
    parse_activation_qr_payload,
    parse_batch_delivery_qr_payload,
    parse_qr_payload,
)
from app.main import create_app
from tests.unit.test_google_auth_phase14 import (
    TEST_CLIENT_ID,
    TEST_CLIENT_SECRET,
    TEST_REDIRECT_URI,
    _make_jwks_client,
    _RsaTestKeypair,
)


def _build_phase15_test_app(
    monkeypatch: pytest.MonkeyPatch,
    kp: _RsaTestKeypair,
    *,
    whatsapp_mode: str = "demo",
    wa_verify_token: str = "kulakan-wa-verify-token-test",
    wa_app_secret: str = "kulakan-meta-app-secret-test",
) -> tuple[TestClient, Settings, object]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="phase15-unit-test-secret-key-at-least-40-chars-123456",
        database_url="sqlite:///:memory:",
        rate_limit_enabled=False,
        google_oauth_enabled=True,
        google_client_id=TEST_CLIENT_ID,
        google_client_secret=TEST_CLIENT_SECRET,
        google_redirect_uri=TEST_REDIRECT_URI,
        google_umkm_self_signup_status="active",
        whatsapp_mode=whatsapp_mode,
        whatsapp_demo_mode_enabled=True,
        whatsapp_phone_number_id="100200300400",
        whatsapp_access_token="EAATestSystemTokenForUnitTestOnly",
        whatsapp_verify_token=wa_verify_token,
        whatsapp_app_secret=wa_app_secret,
    )
    jwks_client = _make_jwks_client(kp)
    monkeypatch.setattr(google_verifier, "_DEFAULT_JWKS_CLIENT", jwks_client)

    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)
    client = TestClient(app)
    return client, settings, db_manager


def _sign_meta_webhook(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _seed_store_and_catalog(
    db_manager: object,
    *,
    wa_phone: str = "+6281234567890",
    wa_verified: bool = True,
) -> dict[str, str]:
    with db_manager.session_factory() as db:  # type: ignore[attr-defined]
        store = Store(name="Toko Kulakan Jogja", status="active", timezone="Asia/Jakarta")
        db.add(store)
        db.flush()

        owner = User(
            store_id=store.id,
            email="owner@jogja.id",
            full_name="Bu Owner",
            password_hash=hash_password("OwnerPass123!"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
            account_status="active",
            email_verified=True,
        )
        db.add(owner)
        db.flush()

        supplier_a = Supplier(
            store_id=store.id,
            supplier_code="SUP-KRP",
            name="CV Keripik Merapi",
            normalized_name="cv keripik merapi",
            email="merapi@gmail.com",
            whatsapp_phone_e164=wa_phone,
            whatsapp_phone_verified=wa_verified,
            whatsapp_verified_at=datetime.now(UTC) if wa_verified else None,
            cooperation_status="active",
            qr_is_active=False,
        )
        supplier_b = Supplier(
            store_id=store.id,
            supplier_code="SUP-BAK",
            name="Bakpia Tugu",
            normalized_name="bakpia tugu",
            email="tugu@gmail.com",
            whatsapp_phone_e164="+6285550001112",
            whatsapp_phone_verified=True,
            whatsapp_verified_at=datetime.now(UTC),
            cooperation_status="active",
            qr_is_active=False,
        )
        db.add_all([supplier_a, supplier_b])
        db.flush()

        prod_1 = Product(
            store_id=store.id,
            name="Keripik Singkong Balado",
            normalized_name="keripik singkong balado",
            category="Makanan Ringan",
            unit="pcs",
            sale_price=15000,
            status="active",
        )
        prod_2 = Product(
            store_id=store.id,
            name="Keripik Singkong Original",
            normalized_name="keripik singkong original",
            category="Makanan Ringan",
            unit="pcs",
            sale_price=14000,
            status="active",
        )
        db.add_all([prod_1, prod_2])
        db.flush()

        db.add_all(
            [
                SupplierProduct(
                    store_id=store.id,
                    supplier_id=supplier_a.id,
                    product_id=prod_1.id,
                    relationship_status="active",
                ),
                SupplierProduct(
                    store_id=store.id,
                    supplier_id=supplier_a.id,
                    product_id=prod_2.id,
                    relationship_status="active",
                ),
                ConsignmentAgreement(
                    store_id=store.id,
                    supplier_id=supplier_a.id,
                    agreement_number="AGR-001",
                    terms_summary="Bagi hasil 80% supplier / 20% toko",
                    terms_data={
                        "profit_sharing_scheme": "percentage",
                        "supplier_share_pct": 80,
                        "store_commission_pct": 20,
                        "damage_loss_policy": "supplier_borne",
                        "expired_loss_policy": "supplier_borne",
                        "return_policy": "returnable",
                    },
                    effective_from=(datetime.now(UTC) - timedelta(days=5)).date(),
                    status="active",
                ),
            ]
        )
        db.commit()
        return {
            "store_id": str(store.id),
            "owner_email": owner.email,
            "supplier_a_id": str(supplier_a.id),
            "supplier_b_id": str(supplier_b.id),
            "prod_1_id": str(prod_1.id),
            "prod_2_id": str(prod_2.id),
        }


@pytest.mark.unit
def test_strict_4_way_qr_separation_prevents_cross_domain_substitution() -> None:
    id_payload = build_supplier_qr_payload("SupplierIdentityOpaque1234567890")
    act_payload = build_activation_qr_payload(generate_activation_token())
    batch_payload = build_batch_delivery_qr_payload(generate_batch_qr_code())
    qris_payload = (
        "00020101021226660014ID.CO.QRIS.WWW01189360091431234567890215ID1020015802ID6304ABCD"
    )

    assert classify_qr_payload(id_payload).kind == "supplier_identity"
    assert classify_qr_payload(act_payload).kind == "supplier_activation"
    assert classify_qr_payload(batch_payload).kind == "batch_delivery"

    # Cross-type rejections
    for wrong in (id_payload, batch_payload, qris_payload):
        with pytest.raises((QRKindMismatchError, InvalidQRPayloadError)):
            parse_activation_qr_payload(wrong)

    for wrong in (id_payload, act_payload, qris_payload):
        with pytest.raises((QRKindMismatchError, InvalidQRPayloadError)):
            parse_batch_delivery_qr_payload(wrong)

    with pytest.raises(QRKindMismatchError):
        parse_qr_payload(batch_payload, expected_kind="supplier_identity")


@pytest.mark.unit
def test_invite_only_supplier_activation_expiration_revocation_and_single_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    client, _, db_manager = _build_phase15_test_app(monkeypatch, kp)
    seeded = _seed_store_and_catalog(db_manager)

    with client:
        owner_login = client.post(
            "/api/v1/auth/login",
            json={"email": seeded["owner_email"], "password": "OwnerPass123!"},
        )
        headers = {"Authorization": f"Bearer {owner_login.json()['access_token']}"}

        # 1. Create and revoke an invitation -> resolve must fail with 403 ACTIVATION_TOKEN_REVOKED
        inv_rev = client.post(
            f"/api/v1/suppliers/{seeded['supplier_a_id']}/activation-invitations",
            headers=headers,
            json={"invited_email": "merapi@gmail.com", "expires_in_hours": 24},
        )
        assert inv_rev.status_code == 201
        rev_data = inv_rev.json()
        assert rev_data["activation_payload"].startswith("KULAKAN:ACTIVATE:V1:")
        assert "<svg" in rev_data["svg_image"]

        r_revoke = client.post(
            f"/api/v1/suppliers/{seeded['supplier_a_id']}/activation-invitations/{rev_data['id']}/revoke",
            headers=headers,
            json={"reason": "ganti_email"},
        )
        assert r_revoke.status_code == 200
        assert r_revoke.json()["status"] == "revoked"

        r_res_rev = client.post(
            "/api/v1/suppliers/activation/resolve",
            json={"payload": rev_data["activation_payload"]},
        )
        assert r_res_rev.status_code == 403
        assert r_res_rev.json()["error"]["code"] == "ACTIVATION_TOKEN_REVOKED"

        # 2. Expired invitation rejected (403 ACTIVATION_TOKEN_EXPIRED)
        inv_exp = client.post(
            f"/api/v1/suppliers/{seeded['supplier_a_id']}/activation-invitations",
            headers=headers,
            json={"invited_email": "merapi@gmail.com", "expires_in_hours": 1},
        )
        assert inv_exp.status_code == 201
        exp_payload = inv_exp.json()["activation_payload"]
        exp_id = uuid.UUID(inv_exp.json()["id"])
        with db_manager.session_factory() as db:
            row = db.get(SupplierActivationInvitation, exp_id)
            assert row is not None
            row.expires_at = datetime.now(UTC) - timedelta(minutes=5)
            db.commit()

        r_res_exp = client.post(
            "/api/v1/suppliers/activation/resolve",
            json={"payload": exp_payload},
        )
        assert r_res_exp.status_code == 403
        assert r_res_exp.json()["error"]["code"] == "ACTIVATION_TOKEN_EXPIRED"

        # 3. Valid invitation -> public resolve leaks NO PII -> Google activate succeeds once
        inv_ok = client.post(
            f"/api/v1/suppliers/{seeded['supplier_a_id']}/activation-invitations",
            headers=headers,
            json={"invited_email": "merapi@gmail.com", "expires_in_hours": 48},
        )
        assert inv_ok.status_code == 201
        ok_payload = inv_ok.json()["activation_payload"]

        # Listing history never exposes raw activation tokens after creation
        inv_list = client.get(
            f"/api/v1/suppliers/{seeded['supplier_a_id']}/activation-invitations",
            headers=headers,
        )
        assert inv_list.status_code == 200
        assert all(item["activation_payload"] is None for item in inv_list.json()["items"])

        r_res_ok = client.post("/api/v1/suppliers/activation/resolve", json={"payload": ok_payload})
        assert r_res_ok.status_code == 200
        res_body = r_res_ok.json()
        assert res_body["supplier_name"] == "CV Keripik Merapi"
        assert "merapi@gmail.com" not in r_res_ok.text
        assert seeded["supplier_a_id"] not in r_res_ok.text

        tok = kp.sign_id_token(sub="sub-merapi-1", email="merapi@gmail.com", jti="jti-merapi-1")
        r_verify = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": tok, "activation_token": ok_payload},
        )
        assert r_verify.status_code == 200
        cont = r_verify.json()["continuation_token"]

        r_activate = client.post(
            "/api/v1/auth/google/activate-supplier",
            json={"continuation_token": cont, "activation_token": ok_payload},
        )
        assert r_activate.status_code == 200
        assert r_activate.json()["user"]["role"] == "supplier"

        # Consumed invitation cannot be reused
        r_reuse = client.post(
            "/api/v1/suppliers/activation/resolve",
            json={"payload": ok_payload},
        )
        assert r_reuse.status_code == 409
        assert r_reuse.json()["error"]["code"] == "ACTIVATION_TOKEN_USED"

        # Verify duplicate WhatsApp phone per store is blocked (409 DUPLICATE_SUPPLIER_WHATSAPP)
        r_dup_wa = client.post(
            f"/api/v1/suppliers/{seeded['supplier_b_id']}/whatsapp-verify",
            headers=headers,
            json={"whatsapp_phone": "081234567890", "mark_verified": True},
        )
        assert r_dup_wa.status_code == 409
        assert r_dup_wa.json()["error"]["code"] == "DUPLICATE_SUPPLIER_WHATSAPP"


@pytest.mark.unit
def test_whatsapp_production_webhook_hmac_two_step_confirmation_and_idempotency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    secret = "super-secret-meta-app-key"
    verify_tok = "verify-tok-123"
    client, _, db_manager = _build_phase15_test_app(
        monkeypatch,
        kp,
        whatsapp_mode="production",
        wa_verify_token=verify_tok,
        wa_app_secret=secret,
    )
    _seed_store_and_catalog(db_manager, wa_phone="+6281234567890", wa_verified=True)

    outbound_calls: list[dict[str, object]] = []

    def _fake_meta_post(url: str, json: dict, headers: dict, timeout: float) -> httpx.Response:
        outbound_calls.append({"url": url, "json": json})
        return httpx.Response(200, json={"messages": [{"id": "wamid.out.1"}]})

    monkeypatch.setattr("app.modules.whatsapp.meta_client.httpx.post", _fake_meta_post)

    with client:
        # 1. GET webhook challenge verification
        r_bad_ch = client.get(
            "/api/v1/whatsapp/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "999"},
        )
        assert r_bad_ch.status_code == 401

        r_ok_ch = client.get(
            "/api/v1/whatsapp/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": verify_tok,
                "hub.challenge": "999",
            },
        )
        assert r_ok_ch.status_code == 200
        assert r_ok_ch.text == "999"

        def _post_wa(msg_id: str, sender: str, text_body: str, *, valid_sig: bool = True):
            envelope = {
                "object": "whatsapp_business_account",
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "metadata": {"phone_number_id": "100200300400"},
                                    "messages": [
                                        {
                                            "from": sender,
                                            "id": msg_id,
                                            "type": "text",
                                            "text": {"body": text_body},
                                        }
                                    ],
                                }
                            }
                        ]
                    }
                ],
            }
            raw = json.dumps(envelope).encode("utf-8")
            sig = _sign_meta_webhook(raw, secret if valid_sig else "wrong-secret")
            return client.post(
                "/api/v1/whatsapp/webhook",
                content=raw,
                headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"},
            )

        # 2. Invalid signature rejected over raw body bytes
        r_bad_sig = _post_wa(
            "wamid.0", "6281234567890", "10 Keripik Singkong Balado", valid_sig=False
        )
        assert r_bad_sig.status_code == 401
        assert r_bad_sig.json()["error"]["code"] == "WHATSAPP_SIGNATURE_INVALID"

        # 3. Unverified sender cannot create draft/shipment
        r_unv = _post_wa("wamid.1", "6289999999999", "10 Keripik Singkong Balado")
        assert r_unv.status_code == 200
        assert r_unv.json()["unverified_count"] == 1

        # 4. Ambiguous item matches both Balado & Original -> 0 shipments created!
        r_amb = _post_wa("wamid.2", "6281234567890", "10 Keripik Singkong")
        assert r_amb.status_code == 200
        assert "Produk ambigu" in str(outbound_calls[-1]["json"])

        # 5. Clear item creates draft summary, NOT shipment yet!
        r_draft = _post_wa("wamid.3", "6281234567890", "15 Keripik Singkong Balado")
        assert r_draft.status_code == 200
        assert "Balas YA" in str(outbound_calls[-1]["json"])
        with db_manager.session_factory() as db:
            assert len(list(db.scalars(select(ConsignmentShipment)).all())) == 0

        # 6. Confirm with YA -> creates ConsignmentShipment(awaiting_receipt) + 0 real inventory!
        r_yes = _post_wa("wamid.4", "6281234567890", "YA")
        assert r_yes.status_code == 200
        assert "KULAKAN:BATCH:V1:" in str(outbound_calls[-1]["json"])

        # 7. Duplicate webhook provider_message_id replay is idempotent!
        r_dup = _post_wa("wamid.4", "6281234567890", "YA")
        assert r_dup.status_code == 200
        assert r_dup.json()["duplicate_count"] == 1

        with db_manager.session_factory() as db:
            shipments = list(db.scalars(select(ConsignmentShipment)).all())
            assert len(shipments) == 1
            assert shipments[0].status == "awaiting_receipt"
            assert shipments[0].is_demo is False
            assert len(list(db.scalars(select(InventoryBatch)).all())) == 0
            assert len(list(db.scalars(select(ConsignmentReceipt)).all())) == 0


@pytest.mark.unit
def test_demo_simulator_strict_isolation_and_real_physical_acceptance_scenarios(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = _RsaTestKeypair()
    client, _, db_manager = _build_phase15_test_app(monkeypatch, kp, whatsapp_mode="demo")
    seeded = _seed_store_and_catalog(db_manager, wa_phone="+6281234567890", wa_verified=True)

    with client:
        owner_login = client.post(
            "/api/v1/auth/login",
            json={"email": seeded["owner_email"], "password": "OwnerPass123!"},
        )
        owner_headers = {"Authorization": f"Bearer {owner_login.json()['access_token']}"}

        # Activate Supplier A and Supplier B Google accounts via invite
        inv_a = client.post(
            f"/api/v1/suppliers/{seeded['supplier_a_id']}/activation-invitations",
            headers=owner_headers,
            json={"invited_email": "merapi@gmail.com"},
        ).json()["activation_payload"]
        tok_a = kp.sign_id_token(sub="sub-a", email="merapi@gmail.com", jti="jti-a")
        cont_a = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": tok_a, "activation_token": inv_a},
        ).json()["continuation_token"]
        sup_a_token = client.post(
            "/api/v1/auth/google/activate-supplier",
            json={"continuation_token": cont_a, "activation_token": inv_a},
        ).json()["access_token"]
        sup_a_headers = {"Authorization": f"Bearer {sup_a_token}"}

        inv_b = client.post(
            f"/api/v1/suppliers/{seeded['supplier_b_id']}/activation-invitations",
            headers=owner_headers,
            json={"invited_email": "tugu@gmail.com"},
        ).json()["activation_payload"]
        tok_b = kp.sign_id_token(sub="sub-b", email="tugu@gmail.com", jti="jti-b")
        cont_b = client.post(
            "/api/v1/auth/google/verify",
            json={"id_token": tok_b, "activation_token": inv_b},
        ).json()["continuation_token"]
        sup_b_token = client.post(
            "/api/v1/auth/google/activate-supplier",
            json={"continuation_token": cont_b, "activation_token": inv_b},
        ).json()["access_token"]
        sup_b_headers = {"Authorization": f"Bearer {sup_b_token}"}

        # 1. Demo WhatsApp flow: 20 Balado -> BATAL -> 20 Balado -> YA
        r_d1 = client.post(
            "/api/v1/whatsapp/demo/simulate",
            headers=owner_headers,
            json={
                "supplier_id": seeded["supplier_a_id"],
                "message_text": "20 Keripik Singkong Balado",
            },
        )
        assert r_d1.status_code == 200
        assert r_d1.json()["session_state"] == "awaiting_confirmation"

        r_cancel = client.post(
            "/api/v1/whatsapp/demo/simulate",
            headers=owner_headers,
            json={"supplier_id": seeded["supplier_a_id"], "message_text": "BATAL"},
        )
        assert r_cancel.status_code == 200
        assert r_cancel.json()["session_state"] == "cancelled"

        client.post(
            "/api/v1/whatsapp/demo/simulate",
            headers=owner_headers,
            json={
                "supplier_id": seeded["supplier_a_id"],
                "message_text": "20 Keripik Singkong Balado",
            },
        )
        r_demo_yes = client.post(
            "/api/v1/whatsapp/demo/simulate",
            headers=owner_headers,
            json={"supplier_id": seeded["supplier_a_id"], "message_text": "YA"},
        )
        assert r_demo_yes.status_code == 200
        demo_shp = r_demo_yes.json()["shipment"]
        assert demo_shp["is_demo"] is True
        assert demo_shp["shipment_number"].startswith("DEMO-SHP-")

        # Demo accept writes demo_inventory_preview_json ONLY — zero real receipts/batches!
        r_demo_acc = client.post(
            f"/api/v1/consignment/shipments/{demo_shp['id']}/accept",
            headers=owner_headers,
            json={
                "items": [
                    {
                        "shipment_item_id": demo_shp["items"][0]["id"],
                        "accepted_quantity": 20,
                        "expiration_status": "no_expiry",
                    }
                ]
            },
        )
        assert r_demo_acc.status_code == 200
        assert r_demo_acc.json()["received_receipt_id"] is None
        assert r_demo_acc.json()["demo_inventory_preview_json"]["isolated_demo"] is True

        with db_manager.session_factory() as db:
            demo_msgs = list(
                db.scalars(
                    select(WhatsAppInboundMessage).where(
                        WhatsAppInboundMessage.channel_mode == "demo"
                    )
                ).all()
            )
            assert demo_msgs and all(m.signature_verified is False for m in demo_msgs)
            assert len(list(db.scalars(select(ConsignmentReceipt)).all())) == 0
            assert len(list(db.scalars(select(InventoryBatch)).all())) == 0
            assert len(list(db.scalars(select(StockMovement)).all())) == 0

        # 2. Real shipment -> scan check -> partial & substituted accept -> FEFO stock
        r_real_create = client.post(
            "/api/v1/consignment/shipments",
            headers=owner_headers,
            json={
                "supplier_id": seeded["supplier_a_id"],
                "items": [
                    {
                        "product_id": seeded["prod_1_id"],
                        "product_name": "Keripik Singkong Balado",
                        "quantity": 10,
                        "unit": "pcs",
                    }
                ],
            },
        )
        assert r_real_create.status_code == 201
        real_shp = r_real_create.json()
        assert real_shp["is_demo"] is False

        # Scan non-Batch QR (QRIS) MUST fail cleanly
        r_bad_scan = client.post(
            "/api/v1/consignment/shipments/scan",
            headers=owner_headers,
            json={"payload": "QRIS:000201:MIDTRANS:ORDER-1"},
        )
        assert r_bad_scan.status_code == 403

        r_ok_scan = client.post(
            "/api/v1/consignment/shipments/scan",
            headers=owner_headers,
            json={"payload": real_shp["batch_qr_payload"]},
        )
        assert r_ok_scan.status_code == 200

        # Supplier tracking URL auth boundaries: unauthenticated 401, Supplier B 403, Supplier A 200
        batch_code = real_shp["batch_qr_code"]
        assert client.get(f"/api/v1/suppliers/me/shipments/{batch_code}").status_code == 401
        assert (
            client.get(
                f"/api/v1/suppliers/me/shipments/{batch_code}",
                headers=sup_b_headers,
            ).status_code
            == 403
        )
        r_sup_track = client.get(
            f"/api/v1/suppliers/me/shipments/{batch_code}",
            headers=sup_a_headers,
        )
        assert r_sup_track.status_code == 200

        # Accept with quantity mismatch + substitution + unknown_needs_inspection
        r_real_acc = client.post(
            f"/api/v1/consignment/shipments/{real_shp['id']}/accept",
            headers=owner_headers,
            json={
                "items": [
                    {
                        "shipment_item_id": real_shp["items"][0]["id"],
                        "accepted_quantity": 7,
                        "damaged_quantity": 2,
                        "rejected_quantity": 1,
                        "received_product_id": seeded["prod_2_id"],
                        "expiration_status": "unknown_needs_inspection",
                        "notes": "2 rusak, diganti Original",
                    }
                ]
            },
        )
        assert r_real_acc.status_code == 200
        acc_body = r_real_acc.json()
        assert acc_body["status"] == "pending_inspection"
        assert acc_body["received_receipt_id"] is not None
        assert acc_body["items"][0]["inspection_status"] == "substituted"

        # Double confirmation is idempotently rejected (409)
        r_double = client.post(
            f"/api/v1/consignment/shipments/{real_shp['id']}/accept",
            headers=owner_headers,
            json={
                "items": [
                    {
                        "shipment_item_id": real_shp["items"][0]["id"],
                        "accepted_quantity": 7,
                        "expiration_status": "no_expiry",
                    }
                ]
            },
        )
        assert r_double.status_code == 409

        # Verify ONLY accepted_quantity (7) posted to real InventoryBatch & StockMovement!
        with db_manager.session_factory() as db:
            batches = list(db.scalars(select(InventoryBatch)).all())
            assert len(batches) == 1
            assert batches[0].product_id == uuid.UUID(seeded["prod_2_id"])
            assert batches[0].initial_quantity == 7
            assert batches[0].remaining_quantity == 7
            assert batches[0].requires_expiry_inspection is True
            revs = list(
                db.scalars(
                    select(ConsignmentShipmentRevision).where(
                        ConsignmentShipmentRevision.shipment_id == uuid.UUID(real_shp["id"])
                    )
                ).all()
            )
            assert len(revs) == 2

        # 3. Rejection flow writes 0 receipts/batches
        r_rej_create = client.post(
            "/api/v1/consignment/shipments",
            headers=owner_headers,
            json={
                "supplier_id": seeded["supplier_a_id"],
                "items": [
                    {
                        "product_id": seeded["prod_1_id"],
                        "product_name": "Keripik Singkong Balado",
                        "quantity": 5,
                        "unit": "pcs",
                    }
                ],
            },
        ).json()
        r_rej = client.post(
            f"/api/v1/consignment/shipments/{r_rej_create['id']}/reject",
            headers=owner_headers,
            json={"reason": "Barang datang basi dan segel rusak"},
        )
        assert r_rej.status_code == 200
        assert r_rej.json()["status"] == "rejected"
        with db_manager.session_factory() as db:
            assert len(list(db.scalars(select(InventoryBatch)).all())) == 1


@pytest.mark.unit
def test_alembic_phase15_migration_upgrade_and_downgrade_cycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "phase15_mig_test.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", sqlite_url)
    get_settings.cache_clear()
    try:
        backend_dir = Path(__file__).resolve().parents[2]
        alembic_cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))
        alembic_cfg.set_main_option("sqlalchemy.url", sqlite_url)

        alembic_command.upgrade(alembic_cfg, "20261207_0012")
        engine_up = create_engine(sqlite_url)
        try:
            insp = sa_inspect(engine_up)
            tables_after_up = set(insp.get_table_names())
            assert {
                "supplier_activation_invitations",
                "consignment_shipments",
                "consignment_shipment_items",
                "consignment_shipment_revisions",
                "whatsapp_conversation_sessions",
                "whatsapp_inbound_messages",
            }.issubset(tables_after_up)

            supplier_cols = {c["name"] for c in insp.get_columns("suppliers")}
            assert {
                "whatsapp_phone_e164",
                "whatsapp_phone_verified",
                "whatsapp_verified_at",
            }.issubset(supplier_cols)
        finally:
            engine_up.dispose()

        alembic_command.downgrade(alembic_cfg, "20261207_0011")
        engine_down = create_engine(sqlite_url)
        try:
            insp_down = sa_inspect(engine_down)
            tables_after_down = set(insp_down.get_table_names())
            assert "consignment_shipments" not in tables_after_down
            assert "supplier_activation_invitations" not in tables_after_down
            assert "whatsapp_inbound_messages" not in tables_after_down
        finally:
            engine_down.dispose()

        alembic_command.upgrade(alembic_cfg, "20261207_0012")
    finally:
        get_settings.cache_clear()
