"""Phase 16 Deployment Readiness, Manual AI Execution Guard, Security & Recovery Tests.

Strictly complies with Phase 16 Special Rule:
- ZERO real AI inference, ZERO Whisper/OCR/LLM calls, ZERO model downloads, ZERO paid tokens.
- Uses spy providers and isolated local SQLite databases to prove fail-closed AI guardrails,
  deployment health endpoints, production security headers, rate limits, dev-seed isolation,
  and isolated backup/restore verification.
"""

import io
import shutil
import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import func, select

from app.ai.exceptions import AIInferenceDisabledError
from app.ai.nlu import create_nlu_provider
from app.api.v1.endpoints.ocr import (
    get_object_storage_dependency,
    get_ocr_provider_dependency,
)
from app.api.v1.endpoints.voice import get_asr_provider_dependency
from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import Base, InventoryBatch, Product, Store, User
from app.db.session import DatabaseManager
from app.integrations.object_storage import LocalPrivateObjectStorage
from app.integrations.ocr_provider.base import (
    OCRProvider,
    OCRProviderResult,
    OCRTextRegion,
)
from app.integrations.speech_provider.base import (
    ASRAudioPayload,
    ASRProvider,
    ASRTranscriptionResult,
)
from app.main import create_app
from app.modules.products.validators import normalize_catalog_text
from scripts import seed_dev_data
from tests.unit.test_voice_speech import make_test_wav

TEST_PASS = "Phase16DeployPass123!"


class _SpyASRProvider(ASRProvider):
    """Spy ASR provider proving zero inference calls occur when AI is disabled."""

    def __init__(self, *, provider_name: str = "whisper") -> None:
        self._provider_name = provider_name
        self.call_count = 0

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def model_name(self) -> str:
        return "spy-asr"

    @property
    def is_production_ready(self) -> bool:
        return True

    def transcribe(self, payload: ASRAudioPayload) -> ASRTranscriptionResult:
        self.call_count += 1
        return ASRTranscriptionResult(
            transcript="dua bakpia",
            language=payload.language,
            provider_name=self._provider_name,
            model_name="spy",
            duration_seconds=1.0,
            confidence=0.95,
            segments=[],
            processing_ms=1,
        )


class _SpyOCRProvider(OCRProvider):
    """Spy OCR provider proving zero OCR calls occur when AI is disabled."""

    def __init__(self, *, provider_name: str = "paddleocr_http") -> None:
        self._provider_name = provider_name
        self.call_count = 0

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def model_name(self) -> str:
        return "spy-ocr"

    @property
    def is_configured(self) -> bool:
        return True

    def extract_text(
        self,
        *,
        image_bytes: bytes,
        mime_type: str,
        language: str = "id",
    ) -> OCRProviderResult:
        _ = (image_bytes, mime_type, language)
        self.call_count += 1
        return OCRProviderResult(
            raw_text="Total Rp 25.000",
            regions=[OCRTextRegion(text="Total Rp 25.000", confidence=0.99)],
            provider_name=self._provider_name,
            model_name=self.model_name,
            average_confidence=0.99,
            processing_ms=1,
        )


def _make_clean_receipt_png() -> bytes:
    img = Image.new("RGB", (640, 820), color=(246, 246, 246))
    draw = ImageDraw.Draw(img)
    lines = [
        "NOTA PENGELUARAN KEMASAN",
        "No Nota: INV-P16-001",
        "Tanggal: 2026-12-05",
        "Plastik Kemasan 2 x 18.000 = 36.000",
        "Grand Total: Rp 36.000",
    ]
    y = 90
    for line in lines:
        draw.text((60, y), line, fill=(18, 18, 18))
        y += 55
    draw.rectangle([40, 40, 600, 780], outline=(18, 18, 18), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.unit
def test_ai_inference_disabled_by_default_across_environments() -> None:
    """STEP 9: AI_INFERENCE_ENABLED defaults to False and blocks real AI across all envs."""
    dev = Settings(_env_file=None, app_env="development", database_url="sqlite:///:memory:")
    assert dev.ai_inference_enabled is False
    assert dev.is_ai_inference_allowed(provider_name="whisper") is False
    assert dev.is_ai_inference_allowed(provider_name="paddleocr_http") is False
    assert dev.is_ai_inference_allowed(provider_name="mock") is False

    staging = Settings(
        _env_file=None,
        app_env="staging",
        debug=False,
        cors_origins=["https://staging.kulakan.id"],
        secret_key="staging-strong-random-key-with-high-entropy-48",
        database_url="postgresql+psycopg://postgres:pw@db.staging.supabase.co:5432/postgres",
    )
    assert staging.ai_inference_enabled is False
    assert staging.is_ai_inference_allowed(provider_name="whisper") is False
    assert staging.is_ai_inference_allowed(provider_name="paddleocr_http") is False

    # LLM NLU fails closed when AI_INFERENCE_ENABLED=false
    llm_disabled = Settings(
        _env_file=None,
        app_env="development",
        database_url="sqlite:///:memory:",
        nlu_provider="llm",
        nlu_api_base_url="https://api.example.com/v1",
        nlu_api_key="sk-never-called-when-disabled",
        nlu_model_name="gpt-4o-mini",
    )
    provider = create_nlu_provider(llm_disabled)
    with pytest.raises(AIInferenceDisabledError) as exc_info:
        provider.parse_transcript("dua bakpia")
    assert exc_info.value.status_code == 503
    assert exc_info.value.error_code == "AI_INFERENCE_DISABLED"


@pytest.mark.integration
def test_phase16_deployment_smoke_ai_guard_headers_and_rate_limits(tmp_path: Path) -> None:
    """STEP 5/7/9/10: Startup, health aliases, non-AI flows, AI guard (0 spy calls) & headers."""
    settings = Settings(
        _env_file=None,
        app_env="staging",
        debug=False,
        cors_origins=["https://staging.kulakan.id"],
        secret_key="phase16-staging-strong-secret-key-with-entropy-99",
        database_url="sqlite:///:memory:",
        storage_provider="local",
        storage_local_root=str(tmp_path / "private_storage"),
        midtrans_provider="mock",
        midtrans_environment="sandbox",
        # Explicitly keep AI disabled (default) with ZERO external AI credentials
        ai_inference_enabled=False,
        speech_provider="whisper",
        speech_api_key=None,
        ocr_provider="paddleocr_http",
        ocr_api_base_url=None,
        ocr_api_key=None,
        payment_api_rate_limit_per_minute=2,
        notification_rate_limit_per_minute=2,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    spy_asr = _SpyASRProvider(provider_name="whisper")
    spy_ocr = _SpyOCRProvider(provider_name="paddleocr_http")
    local_storage = LocalPrivateObjectStorage(tmp_path / "private_storage")

    app.dependency_overrides[get_asr_provider_dependency] = lambda: spy_asr
    app.dependency_overrides[get_ocr_provider_dependency] = lambda: spy_ocr
    app.dependency_overrides[get_object_storage_dependency] = lambda: local_storage

    with db_manager.session_factory() as db:
        store = Store(name="Toko Pilot Malioboro", status="active")
        db.add(store)
        db.flush()
        owner = User(
            store_id=store.id,
            email="owner@pilot.kulakan.id",
            full_name="Owner Pilot",
            password_hash=hash_password(TEST_PASS),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        cashier = User(
            store_id=store.id,
            email="kasir@pilot.kulakan.id",
            full_name="Kasir Pilot",
            password_hash=hash_password(TEST_PASS),
            role=UserRole.CASHIER.value,
            is_active=True,
        )
        product = Product(
            store_id=store.id,
            name="Bakpia Pathok Original",
            normalized_name=normalize_catalog_text("Bakpia Pathok Original"),
            category="Makanan",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        db.add_all([owner, cashier, product])
        db.flush()
        db.add(
            InventoryBatch(
                store_id=store.id,
                product_id=product.id,
                batch_code="BCH-P16-001",
                source_type="store_owned",
                product_name_snapshot=product.name,
                unit_snapshot=product.unit,
                received_at=datetime.now(UTC),
                initial_quantity=20,
                remaining_quantity=20,
                unit_cost=Decimal("15000.00"),
                expiry_date=date.today() + timedelta(days=10),
                expiration_status="known",
                status="active",
            )
        )
        db.commit()
        product_id = str(product.id)

    with TestClient(app) as client:
        # 1. Root & v1 health probes succeed with zero AI calls and HSTS/security headers
        for path in ("/health", "/api/v1/health/live"):
            r = client.get(path)
            assert r.status_code == 200
            assert r.json()["status"] == "alive"
            assert "strict-transport-security" in r.headers
            assert r.headers["x-content-type-options"] == "nosniff"
            assert r.headers["x-frame-options"] == "DENY"
            assert "permissions-policy" in r.headers

        for path in ("/ready", "/api/v1/health/ready"):
            r = client.get(path)
            assert r.status_code == 200
            assert r.json()["status"] == "ready"
            assert r.json()["checks"]["database"]["status"] == "up"

        # 2. Auth login succeeds without AI, emits Cache-Control: no-store
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@pilot.kulakan.id", "password": TEST_PASS},
        )
        assert login_resp.status_code == 200
        assert login_resp.headers.get("cache-control") == "no-store"
        owner_h = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
        cashier_h = _login(client, "kasir@pilot.kulakan.id", TEST_PASS)

        # 3. Non-AI operational flows work 100% while AI_INFERENCE_ENABLED=false
        dash = client.get("/api/v1/dashboard/overview", headers=owner_h)
        assert dash.status_code == 200
        prods = client.get("/api/v1/products", headers=cashier_h)
        assert prods.status_code == 200 and prods.json()["total"] == 1

        cart = client.post(
            "/api/v1/pos/carts",
            headers=cashier_h,
            json={"items": [{"product_id": product_id, "quantity": 2}]},
        )
        assert cart.status_code == 201
        sale_id = cart.json()["id"]
        prep = client.post(f"/api/v1/pos/carts/{sale_id}/prepare-checkout", headers=cashier_h)
        assert prep.status_code == 200
        confirm = client.post(
            f"/api/v1/pos/carts/{sale_id}/confirm",
            headers=cashier_h,
            json={
                "idempotency_key": f"p16-confirm-{sale_id}",
                "expected_grand_total": "50000.00",
                "accept_price_changes": False,
            },
        )
        assert confirm.status_code == 200, confirm.text

        # 4. Voice capabilities clearly report AI disabled; voice/process fails closed (503)
        caps = client.get("/api/v1/voice/capabilities", headers=cashier_h)
        assert caps.status_code == 200
        assert caps.json()["ai_inference_enabled"] is False
        assert caps.json()["speech_provider_ready"] is False

        voice_resp = client.post(
            "/api/v1/voice/process",
            headers=cashier_h,
            files={"audio": ("order.wav", make_test_wav(duration_seconds=1.0), "audio/wav")},
        )
        assert voice_resp.status_code == 503
        assert voice_resp.json()["error"]["code"] == "AI_INFERENCE_DISABLED"
        assert spy_asr.call_count == 0

        # 5. OCR image upload succeeds (non-AI storage), while OCR inference fails closed (503)
        up_resp = client.post(
            "/api/v1/ocr/documents",
            headers=owner_h,
            files={"file": ("nota.png", _make_clean_receipt_png(), "image/png")},
            data={"document_type": "expense_receipt"},
        )
        assert up_resp.status_code == 201, up_resp.text
        doc_id = up_resp.json()["id"]

        ocr_proc = client.post(f"/api/v1/ocr/documents/{doc_id}/process", headers=owner_h)
        assert ocr_proc.status_code == 503
        assert ocr_proc.json()["error"]["code"] == "AI_INFERENCE_DISABLED"
        assert spy_ocr.call_count == 0

        # 6. Payment API & Notification evaluation rate limits enforce HTTP 429
        r_p1 = client.post(
            "/api/v1/payments/qris",
            headers={**cashier_h, "Idempotency-Key": "p16-qris-1"},
            json={"sale_id": sale_id},
        )
        assert r_p1.status_code == 201
        pay_id = r_p1.json()["id"]
        r_p2 = client.post(f"/api/v1/payments/{pay_id}/status/check", headers=cashier_h)
        assert r_p2.status_code == 200
        r_p3 = client.post(f"/api/v1/payments/{pay_id}/status/check", headers=cashier_h)
        assert r_p3.status_code == 429

        assert client.post("/api/v1/notifications/evaluate", headers=owner_h).status_code == 200
        assert client.post("/api/v1/notifications/evaluate", headers=owner_h).status_code == 200
        assert client.post("/api/v1/notifications/evaluate", headers=owner_h).status_code == 429

    # Final invariant: zero AI calls executed across the entire lifecycle
    assert spy_asr.call_count == 0
    assert spy_ocr.call_count == 0
    db_manager.dispose()


@pytest.mark.integration
def test_phase16_dev_seed_isolation_and_isolated_backup_restore_simulation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """STEP 3.5 & 8.3: Dev seed refuses non-dev envs; isolated backup/restore preserves data."""
    # 1. Dev seed CLI strictly refuses non-development environments
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("CORS_ORIGINS", "https://app.kulakan.id")
    monkeypatch.setenv("SECRET_KEY", "phase16-prod-seed-guard-secret-key-with-entropy-64")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("STORAGE_PROVIDER", "s3")
    monkeypatch.setenv("STORAGE_BUCKET_NAME", "kulakan-prod-private")
    monkeypatch.setenv("MIDTRANS_PROVIDER", "midtrans")
    monkeypatch.setenv("WHATSAPP_MODE", "production")
    monkeypatch.setenv("WHATSAPP_DEMO_MODE_ENABLED", "false")
    monkeypatch.setenv("OCR_PROVIDER", "paddleocr_http")
    monkeypatch.setenv("SPEECH_PROVIDER", "whisper")
    from app.core.config.settings import get_settings

    get_settings.cache_clear()
    try:
        rc = seed_dev_data.main(["--email", "blocked@kulakan.id"])
        assert rc == 2
    finally:
        get_settings.cache_clear()

    # 2. Isolated Backup & Restore Simulation (SQLite online backup API -> restored DB check)
    source_db = tmp_path / "kulakan_source.db"
    backup_db = tmp_path / "kulakan_backup.db"
    restored_db = tmp_path / "kulakan_restored.db"

    src_settings = Settings(
        _env_file=None,
        app_env="development",
        database_url=f"sqlite:///{source_db.as_posix()}",
    )
    src_mgr = DatabaseManager(src_settings)
    Base.metadata.create_all(src_mgr.engine)
    with src_mgr.session_factory() as db:
        seeded = seed_dev_data.seed_development_store(
            db,
            store_name="Toko Restore Drill",
            owner_email="owner@restore.kulakan.id",
            owner_name="Owner Restore",
            password=TEST_PASS,
        )
        assert int(seeded["created_products"]) == 2
    src_mgr.dispose()

    # Online backup snapshot using sqlite3.backup (consistent copy)
    with sqlite3.connect(source_db) as src_conn, sqlite3.connect(backup_db) as bak_conn:
        src_conn.backup(bak_conn)

    # Restore backup into a separate isolated database file
    shutil.copy2(backup_db, restored_db)

    restored_settings = Settings(
        _env_file=None,
        app_env="development",
        database_url=f"sqlite:///{restored_db.as_posix()}",
    )
    restored_mgr = DatabaseManager(restored_settings)
    try:
        assert restored_mgr.check_connection().is_healthy is True
        with restored_mgr.session_factory() as db:
            assert db.scalar(select(func.count(Store.id))) == 1
            assert db.scalar(select(func.count(User.id))) == 1
            assert db.scalar(select(func.count(Product.id))) == 2
            assert db.scalar(select(func.count(InventoryBatch.id))) == 2
    finally:
        restored_mgr.dispose()
