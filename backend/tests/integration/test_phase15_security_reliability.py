"""Phase 15 Security, RBAC, Supplier Isolation (IDOR), Payment Security & Reliability QA Suite.

Covers PRD Section 18 (Security & Privacy) and STEP 7.4/7.5 (Reliability & Recovery):
- 8.1 Authentication security (invalid creds, expired/tampered JWT, revoked session, CSRF)
- 8.2 5-Role RBAC enforcement matrix across core protected endpoints
- 8.3 Strict Supplier A vs Supplier B data isolation & IDOR protection
- 8.4 API security (SQL injection resistance, file upload spoofing, rate limits, error redaction)
- 8.5 Payment security (invalid signature, amount mismatch, unknown order, state downgrade)
- 7.4/7.5 Failure simulation & recovery (ASR outage, OCR outage, Midtrans timeout & reconcile)
"""

import io
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.ai.exceptions import ASRProviderUnavailableError
from app.api.v1.endpoints.ocr import (
    get_object_storage_dependency,
    get_ocr_provider_dependency,
)
from app.api.v1.endpoints.voice import get_asr_provider_dependency
from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    ConsignmentReceiptItem,
    InventoryBatch,
    Product,
    Store,
    Supplier,
    SupplierProduct,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.midtrans import (
    MidtransCoreAPIClient,
    MidtransSignatureVerifier,
    compute_midtrans_signature,
)
from app.integrations.object_storage import LocalPrivateObjectStorage
from app.integrations.ocr_provider import MockOCRProvider
from app.integrations.ocr_provider.mock import make_mock_provider_error
from app.integrations.speech_provider import MockASRProvider
from app.main import create_app
from app.modules.inventory.policy import get_business_today
from tests.integration.test_payment_api import SandboxSimulator
from tests.unit.test_voice_speech import make_test_wav

_SEC_PASSWORD = "SecPhase15Pass!2026"
_SEC_JWT_SECRET = "phase15-security-jwt-signing-secret-with-strong-entropy-01"
_SEC_MIDTRANS_SERVER = "SB-Mid-server-Phase15SecKey554433"
_SEC_MIDTRANS_SIG = "SB-Mid-signature-Phase15SecSig998877"
_SEC_MERCHANT_ID = "G987654321"


def _make_valid_png() -> bytes:
    img = Image.new("RGB", (640, 800), color=(245, 245, 245))
    draw = ImageDraw.Draw(img)
    draw.text((60, 80), "NOTA PENGELUARAN SEC QA", fill=(15, 15, 15))
    draw.text((60, 140), "Grand Total: Rp 50.000", fill=(15, 15, 15))
    draw.rectangle([36, 36, 604, 764], outline=(20, 20, 20), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _login_full(client: TestClient, email: str) -> tuple[dict[str, str], httpx.Cookies]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": _SEC_PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}, resp.cookies


@pytest.fixture
def security_env(tmp_path: Path) -> Generator[dict[str, Any], None, None]:
    """Isolated test environment with all 5 roles + Supplier A & Supplier B for IDOR testing."""
    db_file = (tmp_path / "phase15_sec.db").as_posix()
    storage_root = tmp_path / "sec_ocr"
    storage_root.mkdir(parents=True, exist_ok=True)

    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=f"sqlite:///{db_file}",
        secret_key=_SEC_JWT_SECRET,
        speech_provider="mock",
        midtrans_provider="midtrans",
        midtrans_environment="sandbox",
        midtrans_merchant_id=_SEC_MERCHANT_ID,
        midtrans_server_key=_SEC_MIDTRANS_SERVER,
        midtrans_signature_secret_key=_SEC_MIDTRANS_SIG,
        storage_provider="local",
        storage_local_root=str(storage_root),
        ocr_provider="mock",
        rate_limit_enabled=True,
        auth_login_rate_limit_per_minute=20,
        voice_rate_limit_per_minute=50,
        ocr_rate_limit_per_minute=50,
        payment_webhook_rate_limit_per_minute=60,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    simulator = SandboxSimulator()
    midtrans_client = MidtransCoreAPIClient(
        server_key=_SEC_MIDTRANS_SERVER,
        api_base_url="https://api.sandbox.midtrans.com",
        transport=httpx.MockTransport(simulator.handle),
    )
    app.state.payment_provider = midtrans_client
    app.state.payment_signature_verifier = MidtransSignatureVerifier((_SEC_MIDTRANS_SIG,))

    faults: dict[str, bool] = {"asr_down": False, "ocr_down": False}

    class _FaultyASR(MockASRProvider):
        def transcribe(self, audio: Any) -> Any:
            if faults["asr_down"]:
                raise ASRProviderUnavailableError("Simulated Whisper outage.")
            return super().transcribe(audio)

    class _FaultyOCR(MockOCRProvider):
        def extract_text(
            self,
            image_bytes: bytes,
            *,
            mime_type: str = "image/png",
            language: str = "id",
        ) -> Any:
            if faults["ocr_down"]:
                raise make_mock_provider_error()
            return super().extract_text(image_bytes, mime_type=mime_type, language=language)

    storage = LocalPrivateObjectStorage(storage_root)
    asr = _FaultyASR(default_transcript="dua bakpia sentosa")
    ocr = _FaultyOCR()
    app.dependency_overrides[get_asr_provider_dependency] = lambda: asr
    app.dependency_overrides[get_object_storage_dependency] = lambda: storage
    app.dependency_overrides[get_ocr_provider_dependency] = lambda: ocr

    pw_hash = hash_password(_SEC_PASSWORD)
    ids: dict[str, uuid.UUID] = {}
    today = get_business_today("Asia/Jakarta")

    with db_manager.session_factory() as db:
        store = Store(name="Toko Security QA", status="active", timezone="Asia/Jakarta")
        db.add(store)
        db.flush()
        ids["store"] = store.id

        users_spec = [
            ("owner", "owner.sec@kulakan.id", UserRole.STORE_OWNER, store.id),
            ("admin", "admin.sec@kulakan.id", UserRole.STORE_ADMIN, store.id),
            ("cashier", "cashier.sec@kulakan.id", UserRole.CASHIER, store.id),
            ("supplier_a", "supa.sec@kulakan.id", UserRole.SUPPLIER, None),
            ("supplier_b", "supb.sec@kulakan.id", UserRole.SUPPLIER, None),
            ("sysadmin", "sysadmin.sec@kulakan.id", UserRole.SYSTEM_ADMIN, None),
        ]
        for key, email, role, sid in users_spec:
            u = User(
                store_id=sid,
                full_name=key,
                email=email,
                password_hash=pw_hash,
                role=role.value,
                is_active=True,
            )
            db.add(u)
            db.flush()
            ids[f"user_{key}"] = u.id

        sup_a = Supplier(
            store_id=store.id,
            user_id=ids["user_supplier_a"],
            supplier_code="SUP-SEC-A",
            name="Pemasok A Sentosa",
            normalized_name="pemasok a sentosa",
            cooperation_status="active",
        )
        sup_b = Supplier(
            store_id=store.id,
            user_id=ids["user_supplier_b"],
            supplier_code="SUP-SEC-B",
            name="Pemasok B Rahasia",
            normalized_name="pemasok b rahasia",
            cooperation_status="active",
        )
        db.add_all([sup_a, sup_b])
        db.flush()
        ids["sup_a"], ids["sup_b"] = sup_a.id, sup_b.id

        prod = Product(
            store_id=store.id,
            name="Bakpia Sentosa",
            normalized_name="bakpia sentosa",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        db.add(prod)
        db.flush()
        ids["product"] = prod.id

        db.add_all(
            [
                SupplierProduct(
                    store_id=store.id,
                    supplier_id=sup_a.id,
                    product_id=prod.id,
                    relationship_status="active",
                ),
                SupplierProduct(
                    store_id=store.id,
                    supplier_id=sup_b.id,
                    product_id=prod.id,
                    relationship_status="active",
                ),
            ]
        )

        ag_b = ConsignmentAgreement(
            store_id=store.id,
            supplier_id=sup_b.id,
            agreement_number="AGR-SEC-B-001",
            terms_summary="Rahasia Pemasok B",
            terms_data={
                "commission_scheme": "percentage",
                "supplier_share_percentage": 82,
                "store_commission_percentage": 18,
            },
            effective_from=today,
            status="active",
            approved_by=ids["user_owner"],
            approved_at=datetime.now(UTC),
        )
        db.add(ag_b)
        db.flush()

        rec_b = ConsignmentReceipt(
            store_id=store.id,
            supplier_id=sup_b.id,
            agreement_id=ag_b.id,
            receipt_number="RCP-SEC-B-001",
            status="confirmed",
            received_at=datetime.now(UTC),
            created_by=ids["user_admin"],
            confirmed_by=ids["user_admin"],
            confirmed_at=datetime.now(UTC),
            inventory_posting_status="posted",
        )
        db.add(rec_b)
        db.flush()
        ids["receipt_b"] = rec_b.id

        db.add(
            ConsignmentReceiptItem(
                receipt_id=rec_b.id,
                product_id=prod.id,
                line_number=1,
                product_name_snapshot=prod.name,
                unit_snapshot=prod.unit,
                quantity=15,
                expiration_status="known",
                expiration_date=today + timedelta(days=12),
            )
        )
        db.add(
            InventoryBatch(
                store_id=store.id,
                product_id=prod.id,
                supplier_id=sup_b.id,
                consignment_receipt_id=rec_b.id,
                source_type="consignment",
                batch_code="BCH-SEC-001",
                product_name_snapshot=prod.name,
                unit_snapshot=prod.unit,
                received_at=datetime.now(UTC),
                initial_quantity=15,
                remaining_quantity=15,
                expiration_status="known",
                expiry_date=today + timedelta(days=12),
                status="active",
            )
        )
        db.commit()

    with TestClient(app) as client:
        tokens = {}
        cookies = {}
        for role_key, email in [
            ("owner", "owner.sec@kulakan.id"),
            ("admin", "admin.sec@kulakan.id"),
            ("cashier", "cashier.sec@kulakan.id"),
            ("supplier_a", "supa.sec@kulakan.id"),
            ("supplier_b", "supb.sec@kulakan.id"),
            ("sysadmin", "sysadmin.sec@kulakan.id"),
        ]:
            h, c = _login_full(client, email)
            tokens[role_key] = h
            cookies[role_key] = c

        yield {
            "client": client,
            "db_manager": db_manager,
            "ids": ids,
            "headers": tokens,
            "cookies": cookies,
            "simulator": simulator,
            "faults": faults,
            "settings": settings,
        }
    db_manager.dispose()


@pytest.mark.integration
def test_phase15_authentication_csrf_and_session_security(security_env: dict[str, Any]) -> None:
    """STEP 8.1: Invalid credentials, expired/tampered JWT, CSRF protection, and logout."""
    client: TestClient = security_env["client"]
    settings: Settings = security_env["settings"]

    # 1. Invalid credentials -> 401 with safe error (no password/hash disclosure)
    bad = client.post(
        "/api/v1/auth/login",
        json={"email": "owner.sec@kulakan.id", "password": "WrongPassword999!"},
    )
    assert bad.status_code == 401
    assert "WrongPassword999" not in bad.text
    assert "password_hash" not in bad.text

    # 2. Missing bearer token on protected endpoint -> 401
    assert client.get("/api/v1/products").status_code == 401

    # 3. Expired JWT -> 401
    expired_token = jwt.encode(
        {
            "sub": str(security_env["ids"]["user_owner"]),
            "role": "store_owner",
            "store_id": str(security_env["ids"]["store"]),
            "sid": str(uuid.uuid4()),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "type": "access",
            "exp": int((datetime.now(UTC) - timedelta(minutes=5)).timestamp()),
        },
        _SEC_JWT_SECRET,
        algorithm="HS256",
    )
    assert (
        client.get(
            "/api/v1/products",
            headers={"Authorization": f"Bearer {expired_token}"},
        ).status_code
        == 401
    )

    # 4. Tampered JWT signature -> 401
    tampered = jwt.encode(
        {
            "sub": str(security_env["ids"]["user_owner"]),
            "role": "store_owner",
            "exp": int((datetime.now(UTC) + timedelta(minutes=15)).timestamp()),
        },
        "wrong-signing-key-attacker-controlled-secret-32b",
        algorithm="HS256",
    )
    assert (
        client.get(
            "/api/v1/products",
            headers={"Authorization": f"Bearer {tampered}"},
        ).status_code
        == 401
    )

    # 5. Refresh without CSRF header -> 403
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "cashier.sec@kulakan.id", "password": _SEC_PASSWORD},
    )
    assert login_resp.status_code == 200
    csrf_cookie = login_resp.cookies.get(settings.csrf_cookie_name)
    assert csrf_cookie
    no_csrf = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": ""})
    assert no_csrf.status_code == 403

    # 6. Logout revokes session -> reused access token rejected (401)
    access_token = login_resp.json()["access_token"]
    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {access_token}",
            settings.csrf_header_name: csrf_cookie,
        },
    )
    assert logout_resp.status_code == 200
    after_logout = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert after_logout.status_code == 401


@pytest.mark.integration
def test_phase15_five_role_rbac_and_supplier_a_vs_b_idor_isolation(
    security_env: dict[str, Any],
) -> None:
    """STEP 8.2 & 8.3: Complete 5-role RBAC checks and strict Supplier A vs Supplier B IDOR."""
    client: TestClient = security_env["client"]
    headers = security_env["headers"]
    ids = security_env["ids"]

    # --- STEP 8.2: 5-role RBAC enforcement ---
    # Cashier CANNOT manage products, OCR, expenses, financial reports, or audit logs
    assert (
        client.post(
            "/api/v1/products",
            headers=headers["cashier"],
            json={
                "name": "Unauthorized Item",
                "category": "Test",
                "unit": "pcs",
                "sale_price": "10000.00",
            },
        ).status_code
        == 403
    )
    assert client.get("/api/v1/ocr/documents", headers=headers["cashier"]).status_code == 403
    assert client.get("/api/v1/financial/reports", headers=headers["cashier"]).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=headers["cashier"]).status_code == 403

    # Store Admin CAN manage products/OCR; Owner audit logs, report approval & users denied
    assert client.get("/api/v1/ocr/documents", headers=headers["admin"]).status_code == 200
    assert client.get("/api/v1/audit-logs", headers=headers["owner"]).status_code == 200
    assert client.get("/api/v1/audit-logs", headers=headers["admin"]).status_code == 403
    assert client.get("/api/v1/users", headers=headers["admin"]).status_code == 403
    rep_draft = client.post(
        "/api/v1/financial/reports",
        headers=headers["owner"],
        json={
            "report_type": "daily",
            "period_start": get_business_today("Asia/Jakarta").isoformat(),
            "period_end": get_business_today("Asia/Jakarta").isoformat(),
        },
    )
    assert rep_draft.status_code == 201
    report_id = rep_draft.json()["id"]
    assert (
        client.post(
            f"/api/v1/financial/reports/{report_id}/approve",
            headers=headers["admin"],
            json={"acknowledge_unresolved_warnings": True},
        ).status_code
        == 403
    )

    # System Admin has platform access, NOT store-scoped cashier POS or supplier own portal
    assert client.get("/api/v1/health/ready", headers=headers["sysadmin"]).status_code in {200, 503}
    assert client.get("/api/v1/suppliers/me", headers=headers["sysadmin"]).status_code == 403

    # --- STEP 8.3: Supplier A vs Supplier B strict isolation (IDOR) ---
    sup_a_h = headers["supplier_a"]
    sup_a_id = str(ids["sup_a"])
    sup_b_id = str(ids["sup_b"])
    receipt_b_id = str(ids["receipt_b"])

    # Supplier A can view own profile
    me_a = client.get("/api/v1/suppliers/me", headers=sup_a_h)
    assert me_a.status_code == 200
    assert me_a.json()["id"] == sup_a_id

    # Supplier A CANNOT access Supplier B profile, products, QR, or consignment receipt (IDOR)
    assert client.get(f"/api/v1/suppliers/{sup_b_id}", headers=sup_a_h).status_code == 403
    assert client.get(f"/api/v1/suppliers/{sup_b_id}/products", headers=sup_a_h).status_code == 403
    assert client.get(f"/api/v1/suppliers/{sup_b_id}/qr", headers=sup_a_h).status_code == 403
    assert (
        client.get(f"/api/v1/consignment/receipts/{receipt_b_id}", headers=sup_a_h).status_code
        == 403
    )

    # Listing receipts as Supplier A MUST NOT leak Supplier B's receipt
    list_rec_a = client.get("/api/v1/consignment/receipts", headers=sup_a_h)
    assert list_rec_a.status_code == 200
    assert all(r["supplier_id"] == sup_a_id for r in list_rec_a.json()["items"])
    assert receipt_b_id not in {r["id"] for r in list_rec_a.json()["items"]}

    # Attempting to filter settlements by Supplier B ID MUST be blocked (403)
    idor_settle = client.get(
        "/api/v1/financial/settlements",
        headers=sup_a_h,
        params={"supplier_id": sup_b_id},
    )
    assert idor_settle.status_code == 403

    # Supplier A CANNOT access internal store dashboard, financial reports, OCR, or audit logs
    assert client.get("/api/v1/dashboard/overview", headers=sup_a_h).status_code == 403
    assert client.get("/api/v1/financial/reports", headers=sup_a_h).status_code == 403
    assert client.get("/api/v1/ocr/documents", headers=sup_a_h).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=sup_a_h).status_code == 403
    assert client.get("/api/v1/pos/sales", headers=sup_a_h).status_code == 403


@pytest.mark.integration
def test_phase15_api_injection_upload_payment_security_and_recovery(
    security_env: dict[str, Any],
) -> None:
    """STEP 8.4/8.5 & STEP 7.4/7.5: SQLi, uploads, payment security & failure recovery."""
    client: TestClient = security_env["client"]
    db_manager: DatabaseManager = security_env["db_manager"]
    headers = security_env["headers"]
    ids = security_env["ids"]
    simulator: SandboxSimulator = security_env["simulator"]
    faults: dict[str, bool] = security_env["faults"]

    # 1. SQL injection payload in product search -> safe 200 empty result, tables intact
    sqli = client.get(
        "/api/v1/products",
        headers=headers["owner"],
        params={"search": "' OR 1=1; DROP TABLE products; --"},
    )
    assert sqli.status_code == 200
    assert sqli.json()["total"] == 0
    assert client.get("/api/v1/products", headers=headers["owner"]).json()["total"] == 1

    # 2. Malicious/spoofed file uploads rejected (PDF bytes claiming image/png + empty audio)
    spoofed_pdf = client.post(
        "/api/v1/ocr/documents",
        headers=headers["admin"],
        files={"file": ("evil.png", b"%PDF-1.7 fake payload", "image/png")},
    )
    assert spoofed_pdf.status_code in {400, 415, 422}

    empty_audio = client.post(
        "/api/v1/voice/process",
        headers=headers["cashier"],
        files={"audio": ("empty.wav", b"", "audio/wav")},
    )
    assert empty_audio.status_code in {400, 422}

    # 3. Speech provider outage -> safe 503/502, then full recovery after provider returns!
    wav_bytes = make_test_wav(duration_seconds=1.0)
    faults["asr_down"] = True
    asr_fail = client.post(
        "/api/v1/voice/process",
        headers=headers["cashier"],
        files={"audio": ("outage.wav", wav_bytes, "audio/wav")},
    )
    assert asr_fail.status_code in {502, 503, 504}
    assert _SEC_JWT_SECRET not in asr_fail.text
    assert "Traceback" not in asr_fail.text

    faults["asr_down"] = False
    asr_recover = client.post(
        "/api/v1/voice/process",
        headers=headers["cashier"],
        files={"audio": ("recover.wav", wav_bytes, "audio/wav")},
    )
    assert asr_recover.status_code == 200

    # 4. OCR provider outage -> status failed, zero stock mutation -> clean retry recovery!
    png_bytes = _make_valid_png()
    up = client.post(
        "/api/v1/ocr/documents",
        headers=headers["admin"],
        data={"document_type": "expense_receipt"},
        files={"file": ("recover.png", png_bytes, "image/png")},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    faults["ocr_down"] = True
    ocr_fail = client.post(f"/api/v1/ocr/documents/{doc_id}/process", headers=headers["admin"])
    assert ocr_fail.status_code in {502, 503, 504}

    faults["ocr_down"] = False
    ocr_recover = client.post(
        f"/api/v1/ocr/documents/{doc_id}/process",
        headers=headers["admin"],
        json={"force_reprocess": True},
    )
    assert ocr_recover.status_code == 200
    assert ocr_recover.json()["attempt_number"] == 2

    # 5. Midtrans charge timeout -> reconciliation_required -> safe reconcile recovery + security
    cart = client.post(
        "/api/v1/pos/carts",
        headers=headers["cashier"],
        json={"items": [{"product_id": str(ids["product"]), "quantity": 2}]},
    )
    assert cart.status_code == 201
    cart_id = cart.json()["id"]
    sale = client.post(
        f"/api/v1/pos/carts/{cart_id}/confirm",
        headers=headers["cashier"],
        json={"idempotency_key": f"sec-confirm-{cart_id}", "expected_grand_total": "50000.00"},
    )
    assert sale.status_code == 200
    sale_id = sale.json()["id"]

    # Simulate timeout during charge creation -> must NOT mark paid and must NOT deduct stock!
    simulator.next_charge_behavior = "timeout"
    qris_timeout = client.post(
        "/api/v1/payments/qris",
        headers=headers["cashier"],
        json={"sale_id": sale_id, "idempotency_key": f"sec-qris-to-{sale_id}"},
    )
    assert qris_timeout.status_code in {201, 502, 503, 504}
    pay_after_to = client.get(f"/api/v1/payments/by-sale/{sale_id}", headers=headers["cashier"])
    assert pay_after_to.status_code == 200
    assert pay_after_to.json()["status"] == "reconciliation_required"
    payment_id = pay_after_to.json()["id"]

    # Reconcile cleans up missing gateway tx -> retry creates fresh QRIS cleanly!
    rec_resp = client.post(
        f"/api/v1/payments/{payment_id}/reconcile",
        headers=headers["owner"],
    )
    assert rec_resp.status_code == 200
    assert rec_resp.json()["status"] == "failed"

    qris_retry = client.post(
        "/api/v1/payments/qris",
        headers=headers["cashier"],
        json={"sale_id": sale_id, "idempotency_key": f"sec-qris-retry-{sale_id}"},
    )
    assert qris_retry.status_code == 201
    retry_attempt = qris_retry.json()["active_attempt"]
    assert retry_attempt is not None
    gw_order_id = retry_attempt["gateway_order_id"]
    gw_tx_id = retry_attempt["gateway_transaction_id"]

    # 6. Payment Webhook Security:
    # 6a. Forged SHA-512 signature -> 401/403 rejected
    bad_sig_wh = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": gw_order_id,
            "transaction_id": gw_tx_id,
            "merchant_id": _SEC_MERCHANT_ID,
            "payment_type": "qris",
            "gross_amount": "50000.00",
            "currency": "IDR",
            "transaction_status": "settlement",
            "fraud_status": "accept",
            "status_code": "200",
            "signature_key": "0" * 128,
        },
    )
    assert bad_sig_wh.status_code in {401, 403}

    # 6b. Valid signature BUT tampered gross_amount (Rp 500 instead of Rp 50.000) -> rejected!
    tampered_sig = compute_midtrans_signature(
        order_id=gw_order_id,
        status_code="200",
        gross_amount="500.00",
        signature_secret_key=_SEC_MIDTRANS_SIG,
    )
    mismatch_wh = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": gw_order_id,
            "transaction_id": gw_tx_id,
            "merchant_id": _SEC_MERCHANT_ID,
            "payment_type": "qris",
            "gross_amount": "500.00",
            "currency": "IDR",
            "transaction_status": "settlement",
            "fraud_status": "accept",
            "status_code": "200",
            "signature_key": tampered_sig,
        },
    )
    assert mismatch_wh.status_code in {400, 409, 422}

    # 6c. Unknown order_id with valid signature -> rejected!
    unknown_sig = compute_midtrans_signature(
        order_id="KUL-UNKNOWN-9999",
        status_code="200",
        gross_amount="50000.00",
        signature_secret_key=_SEC_MIDTRANS_SIG,
    )
    unknown_wh = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": "KUL-UNKNOWN-9999",
            "transaction_id": "tx-unknown",
            "merchant_id": _SEC_MERCHANT_ID,
            "payment_type": "qris",
            "gross_amount": "50000.00",
            "currency": "IDR",
            "transaction_status": "settlement",
            "fraud_status": "accept",
            "status_code": "200",
            "signature_key": unknown_sig,
        },
    )
    assert unknown_wh.status_code in {400, 404, 409, 422}

    # Confirm stock STILL untouched (15) after all rejected webhooks!
    with db_manager.session_factory() as db:
        batch = db.scalar(select(InventoryBatch))
        assert batch is not None and batch.remaining_quantity == 15

    # 6d. Valid settlement succeeds, then out-of-order downgrade ("expire") is ignored safely!
    good_sig = compute_midtrans_signature(
        order_id=gw_order_id,
        status_code="200",
        gross_amount="50000.00",
        signature_secret_key=_SEC_MIDTRANS_SIG,
    )
    ok_wh = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": gw_order_id,
            "transaction_id": gw_tx_id,
            "merchant_id": _SEC_MERCHANT_ID,
            "payment_type": "qris",
            "gross_amount": "50000.00",
            "currency": "IDR",
            "transaction_status": "settlement",
            "fraud_status": "accept",
            "status_code": "200",
            "signature_key": good_sig,
        },
    )
    assert ok_wh.status_code == 200
    assert ok_wh.json()["payment_status"] == "paid"

    downgrade_sig = compute_midtrans_signature(
        order_id=gw_order_id,
        status_code="407",
        gross_amount="50000.00",
        signature_secret_key=_SEC_MIDTRANS_SIG,
    )
    downgrade_wh = client.post(
        "/api/v1/payments/webhooks/midtrans",
        json={
            "order_id": gw_order_id,
            "transaction_id": gw_tx_id,
            "merchant_id": _SEC_MERCHANT_ID,
            "payment_type": "qris",
            "gross_amount": "50000.00",
            "currency": "IDR",
            "transaction_status": "expire",
            "status_code": "407",
            "signature_key": downgrade_sig,
        },
    )
    assert downgrade_wh.status_code == 200
    assert downgrade_wh.json()["payment_status"] == "paid"
    assert downgrade_wh.json()["processing_status"] == "ignored_out_of_order"

    # 7. Login rate limiting triggers 429 on brute-force burst
    statuses = []
    for _ in range(25):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": "owner.sec@kulakan.id", "password": "BadPassword!"},
        )
        statuses.append(r.status_code)
    assert 429 in statuses, f"Expected HTTP 429 rate-limit response, got {set(statuses)}"


@pytest.mark.integration
def test_phase15_bug004_mock_payment_provider_persists_state_across_requests(
    tmp_path: Path,
) -> None:
    """BUG-004 regression: MIDTRANS_PROVIDER=mock must keep created QRIS tx across HTTP calls."""
    db_file = (tmp_path / "phase15_bug004.db").as_posix()
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=f"sqlite:///{db_file}",
        secret_key="phase15-bug004-mock-payment-provider-state-secret-key",
        midtrans_provider="mock",
        midtrans_environment="sandbox",
        midtrans_merchant_id=_SEC_MERCHANT_ID,
        midtrans_signature_secret_key=_SEC_MIDTRANS_SIG,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    today = get_business_today("Asia/Jakarta")
    pw_hash = hash_password(_SEC_PASSWORD)
    with db_manager.session_factory() as db:
        store = Store(name="Toko BUG-004", status="active", timezone="Asia/Jakarta")
        db.add(store)
        db.flush()
        cashier = User(
            store_id=store.id,
            full_name="Kasir Bug004",
            email="kasir.bug004@kulakan.id",
            password_hash=pw_hash,
            role=UserRole.CASHIER.value,
            is_active=True,
        )
        prod = Product(
            store_id=store.id,
            name="Bakpia Mock",
            normalized_name="bakpia mock",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        db.add_all([cashier, prod])
        db.flush()
        db.add(
            InventoryBatch(
                store_id=store.id,
                product_id=prod.id,
                source_type="store_owned",
                batch_code="BCH-B004-1",
                product_name_snapshot=prod.name,
                unit_snapshot=prod.unit,
                received_at=datetime.now(UTC),
                initial_quantity=10,
                remaining_quantity=10,
                expiration_status="known",
                expiry_date=today + timedelta(days=10),
                status="active",
            )
        )
        db.commit()
        prod_id = str(prod.id)

    with TestClient(app) as client:
        h, _ = _login_full(client, "kasir.bug004@kulakan.id")
        cart = client.post(
            "/api/v1/pos/carts",
            headers=h,
            json={"items": [{"product_id": prod_id, "quantity": 1}]},
        ).json()
        sale = client.post(
            f"/api/v1/pos/carts/{cart['id']}/confirm",
            headers=h,
            json={"idempotency_key": f"b004-{cart['id']}", "expected_grand_total": "25000.00"},
        ).json()
        qris = client.post(
            "/api/v1/payments/qris",
            headers=h,
            json={"sale_id": sale["id"], "idempotency_key": f"b004-qris-{sale['id']}"},
        )
        assert qris.status_code == 201, qris.text
        pay_id = qris.json()["id"]

        # Subsequent status check on the SAME app must see the mock transaction as still 'pending'
        chk = client.post(f"/api/v1/payments/{pay_id}/status/check", headers=h)
        assert chk.status_code == 200, chk.text
        assert chk.json()["status"] == "pending"

    db_manager.dispose()
