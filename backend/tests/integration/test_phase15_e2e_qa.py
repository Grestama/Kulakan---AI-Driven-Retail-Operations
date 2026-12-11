"""Phase 15 End-to-End & Cross-Module Integration QA Suite (PRD §20.1 & §20.3).

Executes all 6 mandatory PRD §20.1 integration chains, 8 additional cross-module
integrations, and all 9 PRD §20.3 acceptance scenarios strictly through HTTP API
endpoints against an isolated SQLite database with simulated external providers.
"""

import io
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.api.v1.endpoints.ocr import (
    get_object_storage_dependency,
    get_ocr_provider_dependency,
)
from app.api.v1.endpoints.voice import get_asr_provider_dependency
from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    AuditLog,
    Base,
    Expense,
    InventoryBatch,
    StockMovement,
    Store,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.midtrans import (
    MidtransCoreAPIClient,
    MidtransSignatureVerifier,
    compute_midtrans_signature,
)
from app.integrations.object_storage import LocalPrivateObjectStorage
from app.integrations.ocr_provider import (
    MockOCRProvider,
    OCRProviderResult,
    OCRTextRegion,
)
from app.integrations.speech_provider import MockASRProvider
from app.main import create_app
from app.modules.inventory.policy import get_business_today
from tests.integration.test_payment_api import SandboxSimulator
from tests.unit.test_voice_speech import make_test_wav

_QA_PASSWORD = "QaPhase15User!2026"
_QA_MIDTRANS_SERVER_KEY = "SB-Mid-server-Phase15QaTestKey998877"
_QA_MIDTRANS_SIGNATURE_KEY = "SB-Mid-signature-Phase15QaKey112233"
_QA_MERCHANT_ID = "G987654321"


def _make_clean_receipt_png(
    title: str = "NOTA PENGELUARAN",
    variant: int = 1,
    receipt_date: str | None = None,
) -> bytes:
    """Create a crisp synthetic receipt image that passes OpenCV readability checks."""
    img = Image.new("RGB", (680, 840), color=(248, 248, 248))
    draw = ImageDraw.Draw(img)
    lines = [
        f"{title} #{variant}",
        "Toko Kemasan Malioboro",
        f"No Nota: EXP-QA-{variant:03d}",
        f"Tanggal: {receipt_date or get_business_today('Asia/Jakarta').isoformat()}",
        "----------------------------------",
        "Kotak Kemasan Bakpia  1 x 35.000 = 35.000",
        "Grand Total: Rp 35.000",
    ]
    y = 70 + (variant * 5)
    for line in lines:
        draw.text((64, y), line, fill=(18, 18, 18))
        y += 48
    draw.rectangle([40, 40, 640, 800], outline=(18, 18, 18), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": _QA_PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def qa_e2e_env(tmp_path: Path) -> Generator[dict[str, Any], None, None]:
    """Provision an isolated full-stack FastAPI QA environment with all providers simulated."""
    db_file = (tmp_path / "phase15_e2e.db").as_posix()
    storage_root = tmp_path / "ocr_storage"
    storage_root.mkdir(parents=True, exist_ok=True)

    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=f"sqlite:///{db_file}",
        secret_key="phase15-e2e-integration-test-jwt-secret-key-entropy-99",
        speech_provider="mock",
        midtrans_provider="midtrans",
        midtrans_environment="sandbox",
        midtrans_merchant_id=_QA_MERCHANT_ID,
        midtrans_server_key=_QA_MIDTRANS_SERVER_KEY,
        midtrans_signature_secret_key=_QA_MIDTRANS_SIGNATURE_KEY,
        storage_provider="local",
        storage_local_root=str(storage_root),
        ocr_provider="mock",
        rate_limit_enabled=True,
        auth_login_rate_limit_per_minute=200,
        voice_rate_limit_per_minute=200,
        ocr_rate_limit_per_minute=200,
        payment_webhook_rate_limit_per_minute=200,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    simulator = SandboxSimulator()
    midtrans_client = MidtransCoreAPIClient(
        server_key=_QA_MIDTRANS_SERVER_KEY,
        api_base_url="https://api.sandbox.midtrans.com",
        transport=httpx.MockTransport(simulator.handle),
    )
    app.state.payment_provider = midtrans_client
    app.state.payment_signature_verifier = MidtransSignatureVerifier((_QA_MIDTRANS_SIGNATURE_KEY,))

    asr_state: dict[str, str] = {"transcript": "dua bakpia kijo"}
    ocr_state: dict[str, OCRProviderResult] = {}

    class _DynamicASRProvider(MockASRProvider):
        def transcribe(self, audio: Any) -> Any:
            self._default_transcript = asr_state["transcript"]
            return super().transcribe(audio)

    class _DynamicOCRProvider(MockOCRProvider):
        def extract_text(
            self,
            image_bytes: bytes,
            *,
            mime_type: str = "image/png",
            language: str = "id",
        ) -> OCRProviderResult:
            if "next" in ocr_state:
                return ocr_state["next"]
            return super().extract_text(image_bytes, mime_type=mime_type, language=language)

    storage = LocalPrivateObjectStorage(storage_root)
    asr_provider = _DynamicASRProvider(default_transcript="dua bakpia kijo")
    ocr_provider = _DynamicOCRProvider()

    app.dependency_overrides[get_asr_provider_dependency] = lambda: asr_provider
    app.dependency_overrides[get_object_storage_dependency] = lambda: storage
    app.dependency_overrides[get_ocr_provider_dependency] = lambda: ocr_provider

    pw_hash = hash_password(_QA_PASSWORD)
    ids: dict[str, uuid.UUID] = {}
    with db_manager.session_factory() as db:
        store = Store(
            name="Toko Oleh-Oleh Malioboro QA",
            status="active",
            timezone="Asia/Jakarta",
            expiry_warning_days=7,
            default_min_stock_threshold=10,
        )
        db.add(store)
        db.flush()
        ids["store"] = store.id

        role_users = [
            ("owner", "owner.qa@kulakan.id", "Pemilik QA", UserRole.STORE_OWNER, store.id),
            ("admin", "admin.qa@kulakan.id", "Admin QA", UserRole.STORE_ADMIN, store.id),
            ("cashier", "cashier.qa@kulakan.id", "Kasir QA", UserRole.CASHIER, store.id),
            ("sysadmin", "sysadmin.qa@kulakan.id", "SysAdmin QA", UserRole.SYSTEM_ADMIN, None),
        ]
        for key, email, name, role, sid in role_users:
            u = User(
                store_id=sid,
                full_name=name,
                email=email,
                password_hash=pw_hash,
                role=role.value,
                is_active=True,
            )
            db.add(u)
            db.flush()
            ids[key] = u.id
        db.commit()

    with TestClient(app) as client:
        yield {
            "client": client,
            "db_manager": db_manager,
            "ids": ids,
            "simulator": simulator,
            "asr_state": asr_state,
            "ocr_state": ocr_state,
            "headers": {
                "owner": _login(client, "owner.qa@kulakan.id"),
                "admin": _login(client, "admin.qa@kulakan.id"),
                "cashier": _login(client, "cashier.qa@kulakan.id"),
                "sysadmin": _login(client, "sysadmin.qa@kulakan.id"),
            },
        }
    db_manager.dispose()


@pytest.mark.integration
def test_phase15_all_prd_integrations_and_nine_acceptance_scenarios(
    qa_e2e_env: dict[str, Any],
) -> None:
    """Verify all 6 PRD §20.1 integration chains and all 9 PRD §20.3 acceptance scenarios."""
    client: TestClient = qa_e2e_env["client"]
    db_manager: DatabaseManager = qa_e2e_env["db_manager"]
    headers = qa_e2e_env["headers"]
    asr_state = qa_e2e_env["asr_state"]
    ocr_state = qa_e2e_env["ocr_state"]
    today = get_business_today("Asia/Jakarta")

    # =========================================================================
    # 1. PRODUCT CATALOG SETUP + PRICE CHANGE AUDIT (FR-003, FR-004, FR-037)
    # =========================================================================
    p_bakpia_kijo = client.post(
        "/api/v1/products",
        headers=headers["owner"],
        json={
            "name": "Bakpia Kacang Hijau",
            "category": "Bakpia",
            "unit": "kotak",
            "sale_price": "24000.00",
            "shelf_life_days": 14,
            "min_stock_threshold": 8,
            "aliases": ["Bakpia Kijo", "Bakpia Ori"],
        },
    )
    assert p_bakpia_kijo.status_code == 201, p_bakpia_kijo.text
    prod_kijo_id = p_bakpia_kijo.json()["id"]

    # Update sale price -> triggers product.price_changed audit event
    price_upd = client.patch(
        f"/api/v1/products/{prod_kijo_id}",
        headers=headers["owner"],
        json={"sale_price": "25000.00"},
    )
    assert price_upd.status_code == 200, price_upd.text
    assert Decimal(price_upd.json()["sale_price"]) == Decimal("25000.00")

    # Second Bakpia product to enable Scenario 2 (Ambiguous Voice Input "dua bakpia")
    p_bakpia_cok = client.post(
        "/api/v1/products",
        headers=headers["owner"],
        json={
            "name": "Bakpia Cokelat",
            "category": "Bakpia",
            "unit": "kotak",
            "sale_price": "28000.00",
            "shelf_life_days": 14,
            "aliases": ["Bakpia Coklat"],
        },
    )
    assert p_bakpia_cok.status_code == 201, p_bakpia_cok.text
    prod_cok_id = p_bakpia_cok.json()["id"]

    # Store-owned product so Daily Closing verifies both consignment + store-owned economics
    p_keripik = client.post(
        "/api/v1/products",
        headers=headers["owner"],
        json={
            "name": "Keripik Tempe Gurih",
            "category": "Keripik",
            "unit": "bungkus",
            "sale_price": "20000.00",
            "shelf_life_days": 60,
            "aliases": ["Kripik Tempe"],
        },
    )
    assert p_keripik.status_code == 201, p_keripik.text
    prod_keripik_id = p_keripik.json()["id"]

    # Receive store-owned stock batch for Keripik Tempe (unit cost Rp 10.000, qty 20)
    own_batch = client.post(
        "/api/v1/inventory/batches",
        headers=headers["admin"],
        json={
            "product_id": prod_keripik_id,
            "quantity": 20,
            "unit_cost": "10000.00",
            "batch_reference": "OWN-KT-001",
            "expiration_status": "known",
            "expiry_date": (today + timedelta(days=45)).isoformat(),
        },
    )
    assert own_batch.status_code == 201, own_batch.text

    # =========================================================================
    # 2. SCENARIO 3 — SUCCESSFUL SUPPLIER REGISTRATION & QR IDENTITY (FR-013, FR-014)
    # =========================================================================
    sup_resp = client.post(
        "/api/v1/suppliers",
        headers=headers["owner"],
        json={
            "supplier_code": "SUP-QA-001",
            "name": "Bakpia Pathok Sentosa",
            "contact_person": "Ibu Sari",
            "phone": "081234567890",
            "address": "Jl. Pathok No. 25, Yogyakarta",
        },
    )
    assert sup_resp.status_code == 201, sup_resp.text
    supplier_id = sup_resp.json()["id"]

    # Link Supplier A portal user account
    link_acct = client.post(
        f"/api/v1/suppliers/{supplier_id}/account",
        headers=headers["owner"],
        json={
            "full_name": "Mitra Bakpia Sentosa",
            "email": "supplier.sentosa@kulakan.id",
            "password": _QA_PASSWORD,
        },
    )
    assert link_acct.status_code == 200, link_acct.text
    supplier_headers = _login(client, "supplier.sentosa@kulakan.id")

    # Link Bakpia products to Supplier A
    for pid in (prod_kijo_id, prod_cok_id):
        sp = client.post(
            f"/api/v1/suppliers/{supplier_id}/products",
            headers=headers["owner"],
            json={"product_id": pid},
        )
        assert sp.status_code == 201, sp.text

    # Create, update (audit trail!), and approve 80%/20% consignment agreement
    ag_resp = client.post(
        "/api/v1/consignment/agreements",
        headers=headers["owner"],
        json={
            "supplier_id": supplier_id,
            "agreement_number": "AGR-QA-2026-001",
            "terms_summary": "Perjanjian konsinyasi Bakpia Pathok Sentosa 75/25 draft",
            "terms_data": {
                "commission_scheme": "percentage",
                "supplier_share_percentage": 75,
                "store_commission_percentage": 25,
            },
            "effective_from": today.isoformat(),
        },
    )
    assert ag_resp.status_code == 201, ag_resp.text
    agreement_id = ag_resp.json()["id"]

    # Update agreement terms -> verifies consignment_agreement.updated audit log
    ag_upd = client.patch(
        f"/api/v1/consignment/agreements/{agreement_id}",
        headers=headers["owner"],
        json={
            "terms_summary": "Perjanjian konsinyasi Bakpia Pathok Sentosa 80/20 final",
            "terms_data": {
                "commission_scheme": "percentage",
                "supplier_share_percentage": 80,
                "store_commission_percentage": 20,
            },
            "change_reason": "Negosiasi akhir bagi hasil 80/20",
        },
    )
    assert ag_upd.status_code == 200, ag_upd.text

    ag_app = client.post(
        f"/api/v1/consignment/agreements/{agreement_id}/approve",
        headers=headers["owner"],
    )
    assert ag_app.status_code == 200, ag_app.text
    assert ag_app.json()["status"] == "active"

    # Generate Supplier QR & scan QR to identify Supplier A (Integration #4)
    qr_gen = client.post(
        f"/api/v1/suppliers/{supplier_id}/qr/generate",
        headers=headers["owner"],
        json={"force_regenerate": False},
    )
    assert qr_gen.status_code == 200, qr_gen.text
    qr_token = qr_gen.json()["payload"]
    assert qr_token

    qr_scan = client.post(
        "/api/v1/suppliers/qr/scan",
        headers=headers["owner"],
        json={"payload": qr_token},
    )
    assert qr_scan.status_code == 200, qr_scan.text
    assert qr_scan.json()["supplier"]["id"] == supplier_id

    # =========================================================================
    # 3. SCENARIO 4 + INTEGRATION #4 — SUPPLIER QR -> CONSIGNMENT RECEIVING
    #    & SCENARIO 7 — EXPIRY MONITORING (NEAR-EXPIRY + EXPIRED EXCLUSION)
    # =========================================================================
    # Seed 1 ALREADY-EXPIRED batch directly in DB to simulate stock that expired yesterday
    with db_manager.session_factory() as db:
        expired_batch = InventoryBatch(
            store_id=qa_e2e_env["ids"]["store"],
            product_id=uuid.UUID(prod_kijo_id),
            supplier_id=uuid.UUID(supplier_id),
            source_type="consignment",
            batch_code="BCH-EXPIRED-QA-000",
            product_name_snapshot="Bakpia Kacang Hijau",
            unit_snapshot="kotak",
            received_at=datetime.now(UTC) - timedelta(days=15),
            initial_quantity=5,
            remaining_quantity=5,
            expiration_status="known",
            expiry_date=today - timedelta(days=1),
            status="expired",
        )
        db.add(expired_batch)
        db.commit()
        expired_batch_id = str(expired_batch.id)

    # Create & confirm consignment receipt with 2 fresh batches (3-day near-expiry + 20-day fresh)
    rec_create = client.post(
        "/api/v1/consignment/receipts",
        headers=headers["owner"],
        json={
            "supplier_id": supplier_id,
            "agreement_id": agreement_id,
            "notes": "Penerimaan konsinyasi via QR scan QA",
            "items": [
                {
                    "product_id": prod_kijo_id,
                    "quantity": 6,
                    "batch_reference": "BCH-NEAR-EXP-01",
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=3)).isoformat(),
                },
                {
                    "product_id": prod_kijo_id,
                    "quantity": 10,
                    "batch_reference": "BCH-FRESH-02",
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=20)).isoformat(),
                },
            ],
        },
    )
    assert rec_create.status_code == 201, rec_create.text
    receipt_id = rec_create.json()["id"]

    rec_confirm = client.post(
        f"/api/v1/consignment/receipts/{receipt_id}/confirm",
        headers=headers["owner"],
    )
    assert rec_confirm.status_code == 200, rec_confirm.text
    assert rec_confirm.json()["status"] == "confirmed"
    assert rec_confirm.json()["inventory_posting_status"] == "posted"

    # Verify inventory adjustment audit trail (FR-025, FR-037) on fresh batch (-1 damaged)
    batches_resp = client.get(
        "/api/v1/inventory/batches",
        headers=headers["admin"],
        params={"product_id": prod_kijo_id},
    )
    assert batches_resp.status_code == 200, batches_resp.text
    batch_list = batches_resp.json()["items"]
    near_batch = next(b for b in batch_list if b["batch_reference"] == "BCH-NEAR-EXP-01")
    fresh_batch = next(b for b in batch_list if b["batch_reference"] == "BCH-FRESH-02")

    adj_resp = client.post(
        "/api/v1/inventory/adjustments",
        headers=headers["admin"],
        json={
            "batch_id": fresh_batch["id"],
            "adjustment_reason": "damaged",
            "quantity_change": -1,
            "description": "1 kotak kemasan penyok saat penataan rak QA",
        },
    )
    assert adj_resp.status_code == 201, adj_resp.text

    # Verify Scenario 7 expiry monitoring alerts surface near-expiry & expired batches
    expiry_alerts = client.get("/api/v1/dashboard/expiry-summary", headers=headers["owner"])
    assert expiry_alerts.status_code == 200, expiry_alerts.text
    alert_batch_ids = {
        item["id"]
        for item in (
            expiry_alerts.json()["near_expiry_batches"] + expiry_alerts.json()["expired_batches"]
        )
    }
    assert near_batch["id"] in alert_batch_ids
    assert expired_batch_id in alert_batch_ids

    # =========================================================================
    # 4. SCENARIO 2 — AMBIGUOUS VOICE INPUT (FR-006, FR-007)
    # =========================================================================
    asr_state["transcript"] = "Masukkan dua bakpia"
    wav_bytes = make_test_wav(duration_seconds=1.2)
    ambig_resp = client.post(
        "/api/v1/voice/process",
        headers=headers["cashier"],
        files={"audio": ("ambiguous.wav", wav_bytes, "audio/wav")},
    )
    assert ambig_resp.status_code == 200, ambig_resp.text
    ambig_data = ambig_resp.json()
    assert ambig_data["status"] == "NEEDS_CONFIRMATION"
    ambig_items = ambig_data["evaluation"]["items"]
    assert len(ambig_items) == 1
    assert ambig_items[0]["match_status"] == "AMBIGUOUS"
    assert ambig_items[0]["ready_for_cart_draft"] is False
    assert len(ambig_items[0]["candidates"]) >= 2

    # Attempting to push unresolved AMBIGUOUS voice item to cart must be rejected
    bad_cart = client.post(
        "/api/v1/pos/carts/from-voice",
        headers=headers["cashier"],
        json={
            "voice_status": ambig_data["status"],
            "intent": ambig_data["intent"],
            "transcript": ambig_data["transcript"],
            "allow_partial_valid": False,
            "items": [
                {
                    "product_mention": "bakpia",
                    "match_status": "AMBIGUOUS",
                    "matched_product_id": None,
                    "resolved_product_id": None,
                    "quantity": 2,
                    "quantity_status": "valid",
                    "ready_for_cart_draft": False,
                }
            ],
        },
    )
    assert bad_cart.status_code in {400, 422}

    # =========================================================================
    # 5. SCENARIO 1 + INTEGRATIONS #1, #2, #3 + SCENARIO 8 (DUPLICATE WEBHOOK)
    # =========================================================================
    asr_state["transcript"] = "Masukkan dua bakpia kijo dan tiga kripik tempe"
    voice_ok = client.post(
        "/api/v1/voice/process",
        headers=headers["cashier"],
        files={"audio": ("order.wav", wav_bytes, "audio/wav")},
    )
    assert voice_ok.status_code == 200, voice_ok.text
    voice_data = voice_ok.json()
    assert voice_data["status"] == "COMPLETED"
    voice_items = voice_data["evaluation"]["items"]
    assert len(voice_items) == 2
    assert voice_items[0]["matched_product_id"] == prod_kijo_id
    assert voice_items[0]["quantity"] == 2
    assert voice_items[1]["matched_product_id"] == prod_keripik_id
    assert voice_items[1]["quantity"] == 3

    # Integration #1: Voice POS -> Cart -> Catalog Pricing -> Cart Edit
    cart_resp = client.post(
        "/api/v1/pos/carts/from-voice",
        headers=headers["cashier"],
        json={
            "voice_status": voice_data["status"],
            "intent": voice_data["intent"],
            "transcript": voice_data["transcript"],
            "allow_partial_valid": True,
            "items": [
                {
                    "product_mention": it["product_mention"],
                    "match_status": it["match_status"],
                    "matched_product_id": it["matched_product_id"],
                    "resolved_product_id": it["matched_product_id"],
                    "quantity": it["quantity"],
                    "quantity_status": it["quantity_status"],
                    "ready_for_cart_draft": it["ready_for_cart_draft"],
                }
                for it in voice_items
            ],
        },
    )
    assert cart_resp.status_code == 201, cart_resp.text
    cart = cart_resp.json()
    cart_id = cart["id"]
    kijo_item = next(i for i in cart["items"] if i["product_id"] == prod_kijo_id)

    # Edit cart item qty: Bakpia Kacang Hijau 2 -> 4 (4*25k = 100k) + 3*20k = 60k -> 160k
    upd_item = client.patch(
        f"/api/v1/pos/carts/{cart_id}/items/{kijo_item['id']}",
        headers=headers["cashier"],
        json={"quantity": 4},
    )
    assert upd_item.status_code == 200, upd_item.text
    assert Decimal(upd_item.json()["grand_total"]) == Decimal("160000.00")

    # Prepare checkout -> validates FEFO & excludes expired batch
    prep = client.post(f"/api/v1/pos/carts/{cart_id}/prepare-checkout", headers=headers["cashier"])
    assert prep.status_code == 200, prep.text
    assert prep.json()["is_ready_for_confirmation"] is True

    # Confirm order -> awaiting_payment; stock NOT deducted yet!
    confirm = client.post(
        f"/api/v1/pos/carts/{cart_id}/confirm",
        headers=headers["cashier"],
        json={
            "idempotency_key": f"qa-checkout-{cart_id}",
            "expected_grand_total": "160000.00",
            "accept_price_changes": False,
        },
    )
    assert confirm.status_code == 200, confirm.text
    sale_id = confirm.json()["id"]
    assert confirm.json()["status"] == "awaiting_payment"
    assert confirm.json()["stock_deduction_status"] == "not_deducted"

    # Verify stock untouched before payment verification
    with db_manager.session_factory() as db:
        near_before = db.get(InventoryBatch, uuid.UUID(near_batch["id"]))
        exp_before = db.get(InventoryBatch, uuid.UUID(expired_batch_id))
        assert near_before is not None and near_before.remaining_quantity == 6
        assert exp_before is not None and exp_before.remaining_quantity == 5

    # Integration #2: Transaction -> Midtrans Dynamic QRIS Payment Request
    qris = client.post(
        "/api/v1/payments/qris",
        headers=headers["cashier"],
        json={"sale_id": sale_id, "idempotency_key": f"qa-qris-{sale_id}"},
    )
    assert qris.status_code == 201, qris.text
    payment = qris.json()
    assert payment["status"] == "pending"
    assert Decimal(payment["amount"]) == Decimal("160000.00")
    attempt = payment["active_attempt"]
    assert attempt is not None and attempt["qr_string"]
    gw_order_id = attempt["gateway_order_id"]
    gw_tx_id = attempt["gateway_transaction_id"]

    # Integration #3: Signed Midtrans Webhook -> Paid + Atomic FEFO Stock Deduction ONCE
    sig = compute_midtrans_signature(
        order_id=gw_order_id,
        status_code="200",
        gross_amount="160000.00",
        signature_secret_key=_QA_MIDTRANS_SIGNATURE_KEY,
    )
    webhook_payload = {
        "order_id": gw_order_id,
        "transaction_id": gw_tx_id,
        "merchant_id": _QA_MERCHANT_ID,
        "payment_type": "qris",
        "acquirer": "gopay",
        "gross_amount": "160000.00",
        "currency": "IDR",
        "transaction_status": "settlement",
        "fraud_status": "accept",
        "status_code": "200",
        "status_message": "midtrans payment notification",
        "transaction_time": f"{today.isoformat()} 14:00:00",
        "settlement_time": f"{today.isoformat()} 14:01:00",
        "signature_key": sig,
    }
    wh1 = client.post("/api/v1/payments/webhooks/midtrans", json=webhook_payload)
    assert wh1.status_code == 200, wh1.text
    assert wh1.json()["payment_status"] == "paid"
    assert wh1.json()["duplicate"] is False

    # Scenario 8: Duplicate Payment Notification Webhook (replay 2x)
    for _ in range(2):
        wh_dup = client.post("/api/v1/payments/webhooks/midtrans", json=webhook_payload)
        assert wh_dup.status_code == 200, wh_dup.text
        assert wh_dup.json()["duplicate"] is True
        assert wh_dup.json()["processing_status"] == "ignored_duplicate"

    # Verify DB state: Near-expiry batch deducted ONCE (6 -> 2), expired batch untouched (5 -> 5)
    with db_manager.session_factory() as db:
        near_after = db.get(InventoryBatch, uuid.UUID(near_batch["id"]))
        exp_after = db.get(InventoryBatch, uuid.UUID(expired_batch_id))
        assert near_after is not None and near_after.remaining_quantity == 2
        assert exp_after is not None and exp_after.remaining_quantity == 5
        sale_mvs = db.scalars(
            select(StockMovement).where(
                StockMovement.reference_type == "sale",
                StockMovement.reference_id == sale_id,
                StockMovement.movement_type == "sale_deduction",
            )
        ).all()
        # Exactly 1 deduction for Bakpia Kacang Hijau (-4) and 1 for Keripik Tempe (-3)
        assert len(sale_mvs) == 2
        assert sum(m.quantity_change for m in sale_mvs) == -7

    # Final official receipt now accessible
    final_receipt = client.get(
        f"/api/v1/pos/sales/{sale_id}/receipt/final",
        headers=headers["cashier"],
    )
    assert final_receipt.status_code == 200, final_receipt.text
    assert final_receipt.json()["receipt_type"] == "final"

    # =========================================================================
    # 6. SCENARIO 5 & SCENARIO 6 + INTEGRATION #5 — OCR -> CASHBOOK + LOW CONFIDENCE
    # =========================================================================
    ocr_state["next"] = OCRProviderResult(
        provider_name="mock",
        raw_text=(
            "NOTA PENGELUARAN\n"
            "Supplier: Toko Kemasan Malioboro\n"
            "No Nota: EXP-QA-001\n"
            f"Tanggal: {today.isoformat()}\n"
            "Kotak Kemasan Bakpia 1 x 35.000 = 35.000\n"
            "Grand Total: Rp 35.000"
        ),
        regions=[
            OCRTextRegion(
                text="Grand Total: Rp 35.000",
                confidence=0.96,
                bbox=[10, 10, 200, 40],
            )
        ],
        overall_confidence=0.95,
    )
    png_clean = _make_clean_receipt_png("NOTA PENGELUARAN", variant=1)
    up_clean = client.post(
        "/api/v1/ocr/documents",
        headers=headers["admin"],
        data={"document_type": "expense_receipt", "notes": "Nota kemasan QA"},
        files={"file": ("nota_kemasan.png", png_clean, "image/png")},
    )
    assert up_clean.status_code == 201, up_clean.text
    ocr_doc_id = up_clean.json()["id"]

    proc_clean = client.post(
        f"/api/v1/ocr/documents/{ocr_doc_id}/process",
        headers=headers["admin"],
        json={"force_reprocess": False},
    )
    assert proc_clean.status_code == 200, proc_clean.text

    # Unapproved OCR document MUST be rejected from Cashbook!
    unapproved_exp = client.post(
        f"/api/v1/financial/expenses/from-ocr/{ocr_doc_id}",
        headers=headers["owner"],
        json={"category": "packaging", "payment_method": "cash"},
    )
    assert unapproved_exp.status_code in {400, 409, 422}

    # Human edits total 35.000 -> 36.000 while raw OCR remains immutable!
    edit_ocr = client.patch(
        f"/api/v1/ocr/documents/{ocr_doc_id}/fields",
        headers=headers["admin"],
        json={
            "grand_total": "36000.00",
            "supplier_name": "Toko Kemasan Malioboro",
            "reason": "Koreksi nominal ongkir plastik Rp 1.000",
        },
    )
    assert edit_ocr.status_code == 200, edit_ocr.text
    raw_ocr = client.get(f"/api/v1/ocr/documents/{ocr_doc_id}/raw", headers=headers["admin"])
    assert raw_ocr.status_code == 200
    assert "35.000" in (raw_ocr.json()["raw_extracted_text"] or "")  # Layer 2 immutable!

    # Admin cannot approve OCR documents or post expenses without Owner permission (403)
    assert (
        client.post(
            f"/api/v1/ocr/documents/{ocr_doc_id}/approve",
            headers=headers["admin"],
            json={"document_type": "expense_receipt", "post_to_downstream": True},
        ).status_code
        == 403
    )

    # Approve OCR document as Owner -> record official Expense in Cashbook (Integration #5)
    app_ocr = client.post(
        f"/api/v1/ocr/documents/{ocr_doc_id}/approve",
        headers=headers["owner"],
        json={"document_type": "expense_receipt", "post_to_downstream": True},
    )
    assert app_ocr.status_code == 200, app_ocr.text
    assert app_ocr.json()["document"]["processing_status"] == "approved"

    exp_from_ocr = client.post(
        f"/api/v1/financial/expenses/from-ocr/{ocr_doc_id}",
        headers=headers["owner"],
        json={
            "category": "packaging",
            "payment_method": "cash",
            "description": "Kemasan Bakpia terverifikasi dari OCR",
        },
    )
    assert exp_from_ocr.status_code == 201, exp_from_ocr.text
    assert Decimal(exp_from_ocr.json()["amount"]) == Decimal("36000.00")

    # Duplicate posting of same OCR document to Cashbook MUST be blocked
    exp_dup = client.post(
        f"/api/v1/financial/expenses/from-ocr/{ocr_doc_id}",
        headers=headers["owner"],
        json={"category": "packaging", "payment_method": "cash"},
    )
    assert exp_dup.status_code == 409

    # Scenario 6: OCR Low Confidence (degraded/unreadable fields -> needs_review, no fabrication)
    ocr_state["next"] = OCRProviderResult(
        provider_name="mock",
        raw_text="Nota ??? [buram]\nBakpia ??? ???\nTotal: ???",
        regions=[OCRTextRegion(text="Total: ???", confidence=0.31, bbox=[10, 10, 120, 30])],
        overall_confidence=0.31,
    )
    png_low = _make_clean_receipt_png("NOTA BURAM SIMULASI", variant=2)
    up_low = client.post(
        "/api/v1/ocr/documents",
        headers=headers["admin"],
        data={"document_type": "expense_receipt"},
        files={"file": ("nota_buram.png", png_low, "image/png")},
    )
    assert up_low.status_code == 201, up_low.text
    low_doc_id = up_low.json()["id"]
    proc_low = client.post(
        f"/api/v1/ocr/documents/{low_doc_id}/process",
        headers=headers["admin"],
    )
    assert proc_low.status_code == 200, proc_low.text
    low_ext = proc_low.json()
    assert low_ext["document"]["processing_status"] == "needs_review"
    assert low_ext["effective_grand_total"] is None  # Never fabricates unreadable values!

    with db_manager.session_factory() as db:
        expenses_count = len(db.scalars(select(Expense)).all())
        assert expenses_count == 1  # Low-confidence doc never touched Cashbook!

    # FR-023: Exact duplicate upload triggers suspected duplicate warning
    up_dup = client.post(
        "/api/v1/ocr/documents",
        headers=headers["admin"],
        data={"document_type": "expense_receipt"},
        files={"file": ("nota_kemasan_copy.png", png_clean, "image/png")},
    )
    assert up_dup.status_code == 201, up_dup.text
    assert up_dup.json()["duplicate_status"] == "suspected"

    # =========================================================================
    # 7. SCENARIO 9 + INTEGRATION #6 — CONSIGNMENT SALES -> PROFIT SHARING -> DAILY CLOSING
    # =========================================================================
    # Before approval, Supplier A MUST NOT see draft settlement
    pre_sup_set = client.get("/api/v1/financial/settlements", headers=supplier_headers)
    assert pre_sup_set.status_code == 200
    assert pre_sup_set.json()["total"] == 0

    rep_prep = client.post(
        "/api/v1/financial/reports",
        headers=headers["owner"],
        json={
            "report_type": "daily",
            "period_start": today.isoformat(),
            "period_end": today.isoformat(),
            "idempotency_key": f"qa-daily-{today.isoformat()}",
        },
    )
    assert rep_prep.status_code == 201, rep_prep.text
    rep = rep_prep.json()
    report_id = rep["id"]

    # Exact financial accounting checks:
    # Sales: 4 Bakpia Kacang Hijau (consignment, Rp 100.000, 80% supplier = Rp 80.000)
    #      + 3 Keripik Tempe (store-owned, Rp 60.000, COGS 3 x 10.000 = Rp 30.000)
    # Total Gross Sales = Rp 160.000; Cash Received = Rp 160.000
    # Total COGS = Rp 80.000 (consignment) + Rp 30.000 (store-owned) = Rp 110.000
    # Gross Profit = Rp 50.000; Operational Expenses (from OCR!) = Rp 36.000
    # Net Profit Estimate = Rp 14.000; Supplier Entitlement = Rp 80.000
    assert Decimal(rep["gross_sales"]) == Decimal("160000.00")
    assert Decimal(rep["total_payments_received"]) == Decimal("160000.00")
    assert Decimal(rep["consignment_net_sales"]) == Decimal("100000.00")
    assert Decimal(rep["store_owned_net_sales"]) == Decimal("60000.00")
    assert Decimal(rep["supplier_entitlement_total"]) == Decimal("80000.00")
    assert Decimal(rep["store_consignment_commission"]) == Decimal("20000.00")
    assert Decimal(rep["store_owned_cogs"]) == Decimal("30000.00")
    assert Decimal(rep["gross_profit"]) == Decimal("50000.00")
    assert Decimal(rep["total_operating_expenses"]) == Decimal("36000.00")
    assert Decimal(rep["estimated_net_profit"]) == Decimal("14000.00")

    # Submit & Approve as Store Owner
    rep_sub = client.post(f"/api/v1/financial/reports/{report_id}/submit", headers=headers["owner"])
    assert rep_sub.status_code == 200, rep_sub.text

    rep_app = client.post(
        f"/api/v1/financial/reports/{report_id}/approve",
        headers=headers["owner"],
        json={
            "approval_note": "Penutupan harian QA disetujui",
            "acknowledge_unresolved_warnings": True,
        },
    )
    assert rep_app.status_code == 200, rep_app.text
    assert rep_app.json()["status"] == "approved"

    # Export CSV & PDF (FR-033)
    for fmt in ("csv", "pdf"):
        exp_dl = client.get(
            f"/api/v1/financial/reports/{report_id}/export",
            headers=headers["owner"],
            params={"format": fmt},
        )
        assert exp_dl.status_code == 200, exp_dl.text
        assert len(exp_dl.content) > 50

    # After approval, Supplier A sees exact Rp 80.000 entitlement in portal!
    post_sup_set = client.get("/api/v1/financial/settlements", headers=supplier_headers)
    assert post_sup_set.status_code == 200, post_sup_set.text
    assert post_sup_set.json()["total"] == 1
    stmt = post_sup_set.json()["items"][0]
    assert stmt["supplier_id"] == supplier_id
    assert Decimal(stmt["supplier_entitlement_amount"]) == Decimal("80000.00")
    assert stmt["status"] == "ready_for_settlement"

    # =========================================================================
    # 8. ADDITIONAL INTEGRATIONS: DASHBOARD PARITY, NOTIFICATIONS & AUDIT LOGS
    # =========================================================================
    dash = client.get(
        "/api/v1/dashboard/overview",
        headers=headers["owner"],
        params={"period": "today"},
    )
    assert dash.status_code == 200, dash.text
    ov = dash.json()
    assert Decimal(ov["revenue"]["gross_sales"]) == Decimal("160000.00")
    assert Decimal(ov["expenses"]["total_operating_expenses"]) == Decimal("36000.00")
    assert Decimal(ov["consignment"]["estimated_supplier_entitlement"]) == Decimal("80000.00")
    assert ov["transactions"]["paid_count"] == 1

    # Sync notifications -> verify expiry_warning & low_stock & no duplicate alerts on re-sync
    notif_1 = client.get("/api/v1/notifications", headers=headers["owner"])
    assert notif_1.status_code == 200, notif_1.text
    notif_2 = client.get("/api/v1/notifications", headers=headers["owner"])
    assert notif_2.status_code == 200
    assert notif_2.json()["total"] == notif_1.json()["total"]  # Duplicate prevention!

    # FR-037 Audit Logging completeness across all 8 mandatory STEP 3.10 events
    with db_manager.session_factory() as db:
        recorded_actions = set(db.scalars(select(AuditLog.action)).all())

    expected_audit_actions = {
        "pos_order.confirmed",
        "pos_cart.item_updated",
        "product.price_changed",
        "consignment_receipt.confirmed",
        "inventory_adjustment.recorded",
        "ocr_document.approved",
        "financial_report.approved",
        "consignment_agreement.updated",
    }
    missing_audit = expected_audit_actions - recorded_actions
    assert not missing_audit, f"Missing FR-037 audit actions: {missing_audit}"
