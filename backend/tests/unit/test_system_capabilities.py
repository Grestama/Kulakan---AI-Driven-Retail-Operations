"""Unit tests for Phase 2 read-only GET /api/v1/system/capabilities endpoint."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    get_current_auth_context,
    get_settings_dependency,
)
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.session import DatabaseManager
from app.main import create_app


def _make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "app_env": "test",
        "secret_key": "unit-test-secret-key-very-strong-enough-0123456789abcdef",
        "database_url": SecretStr("sqlite:///:memory:"),
        "ai_inference_enabled": False,
        "ocr_provider": "paddleocr_http",
        "ocr_api_base_url": None,
        "speech_provider": "whisper",
        "speech_api_base_url": None,
        "speech_api_key": None,
        "nlu_provider": "rule_based",
        "midtrans_provider": "midtrans",
        "midtrans_server_key": None,
        "midtrans_signature_secret_key": None,
        "whatsapp_mode": "demo",
        "whatsapp_demo_mode_enabled": True,
        "google_client_id": None,
        "storage_provider": "local",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)


def _make_actor(role: UserRole = UserRole.STORE_OWNER) -> AuthContext:
    return AuthContext(
        user_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        email="owner@kulakan.id",
        full_name="Pemilik Usaha",
        role=role,
        store_id=uuid.uuid4(),
        is_active=True,
        permissions=get_permissions_for_role(role),
    )


def _build_client(settings: Settings, *, authenticated: bool = True) -> TestClient:
    db_mgr = DatabaseManager(settings)
    app = create_app(settings=settings, db_manager=db_mgr)
    app.dependency_overrides[get_settings_dependency] = lambda: settings
    if authenticated:
        actor = _make_actor()
        app.dependency_overrides[get_current_auth_context] = lambda: actor
    return TestClient(app)


@pytest.mark.unit
def test_system_capabilities_requires_authentication() -> None:
    settings = _make_settings()
    client = _build_client(settings, authenticated=False)
    try:
        res = client.get("/api/v1/system/capabilities")
        assert res.status_code == 401
    finally:
        client.close()


@pytest.mark.unit
def test_system_capabilities_default_nota_pintar_posture() -> None:
    settings = _make_settings()
    client = _build_client(settings, authenticated=True)
    try:
        res = client.get("/api/v1/system/capabilities")
        assert res.status_code == 200
        body = res.json()
        assert body["product_focus"] == "nota_pintar"
        assert body["ocr"]["status"] == "inactive"
        assert body["ocr"]["ai_inference_enabled"] is False
        assert body["ocr"]["provider_configured"] is False
        assert body["ocr"]["live_field_dataset_verified"] is False
        assert body["voice_ai"]["status"] == "inactive"
        assert body["voice_ai"]["is_optional"] is True
        assert body["voice_ai"]["regional_languages_supported"] == []
        assert body["voice_ai"]["live_audio_verified"] is False
        assert body["whatsapp"]["status"] == "simulated"
        assert body["whatsapp"]["is_optional"] is True
        assert body["whatsapp"]["demo_mode_enabled"] is True
        assert body["qris_payment"]["status"] == "not_configured"
        assert body["qris_payment"]["is_optional"] is True
        assert body["qris_payment"]["verification_method"] == "server_webhook_sha512"
        assert body["google_auth"]["status"] == "not_configured"
        assert body["storage"]["provider"] == "local"
        assert body["storage"]["private_access_enforced"] is True
    finally:
        client.close()


@pytest.mark.unit
def test_system_capabilities_live_paddleocr_and_never_leaks_secrets() -> None:
    secret_midtrans = "SB-Mid-server-TOPSECRET-99887766"
    secret_sig = "sig-secret-TOPSECRET-55443322"
    secret_ocr = "ocr-api-key-TOPSECRET-11223344"
    secret_speech = "speech-key-TOPSECRET-66778899"
    settings = _make_settings(
        ai_inference_enabled=True,
        ocr_provider="paddleocr_http",
        ocr_api_base_url="https://ocr.internal.kulakan.id",
        ocr_api_key=SecretStr(secret_ocr),
        speech_provider="whisper",
        speech_api_base_url="https://asr.internal.kulakan.id",
        speech_api_key=SecretStr(secret_speech),
        midtrans_provider="midtrans",
        midtrans_server_key=SecretStr(secret_midtrans),
        midtrans_signature_secret_key=SecretStr(secret_sig),
        google_client_id="999999-test.apps.googleusercontent.com",
    )
    client = _build_client(settings, authenticated=True)
    try:
        res = client.get("/api/v1/system/capabilities")
        assert res.status_code == 200
        body = res.json()
        assert body["ocr"]["status"] == "live"
        assert body["ocr"]["provider_configured"] is True
        assert body["voice_ai"]["status"] == "live"
        assert body["qris_payment"]["status"] == "live"
        assert body["qris_payment"]["server_webhook_verification_configured"] is True
        assert body["google_auth"]["status"] == "live"

        raw_text = res.text
        for secret in (secret_midtrans, secret_sig, secret_ocr, secret_speech):
            assert secret not in raw_text
        assert "ocr.internal.kulakan.id" not in raw_text
        assert "asr.internal.kulakan.id" not in raw_text
        assert "apps.googleusercontent.com" not in raw_text
    finally:
        client.close()


@pytest.mark.unit
def test_system_capabilities_mock_dev_providers_report_simulated() -> None:
    settings = _make_settings(
        app_env="development",
        ai_inference_enabled=True,
        ocr_provider="mock",
        speech_provider="mock",
        midtrans_provider="mock",
    )
    client = _build_client(settings, authenticated=True)
    try:
        res = client.get("/api/v1/system/capabilities")
        assert res.status_code == 200
        body = res.json()
        assert body["ocr"]["status"] == "simulated"
        assert body["voice_ai"]["status"] == "simulated"
        assert body["qris_payment"]["status"] == "simulated"
    finally:
        client.close()
