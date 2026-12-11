"""Unit tests for Gemini Vision & OpenAI/Groq Vision OCR providers (zero live network)."""

from __future__ import annotations

import json
import uuid

import httpx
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
from app.integrations.ocr_provider import (
    GeminiVisionOCRProvider,
    OpenAIVisionOCRProvider,
    create_ocr_provider,
)
from app.integrations.ocr_provider.vision_llm import (
    DEFAULT_GEMINI_VISION_MODEL,
    DEFAULT_OPENAI_VISION_MODEL,
)
from app.main import create_app
from app.modules.ocr.exceptions import (
    OCRProviderError,
    OCRProviderNotConfiguredError,
    OCRProviderTimeoutError,
)


@pytest.mark.unit
def test_gemini_vision_ocr_provider_parses_lines_and_keeps_key_in_header() -> None:
    captured: dict[str, object] = {}
    secret_key = "AIzaSy-TEST-GEMINI-SECRET-KEY-999"

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key_header"] = request.headers.get("x-goog-api-key")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        "```\n"
                                        "TOKO SEMBAKO JAYA\n"
                                        "Minyak Goreng 2L  3  35.000  105.000\n"
                                        "Grand Total: Rp 105.000\n"
                                        "```"
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    provider = GeminiVisionOCRProvider(
        api_key=secret_key,
        model_name="PP-OCRv4",
        transport=httpx.MockTransport(handler),
    )
    assert provider.model_version == DEFAULT_GEMINI_VISION_MODEL

    result = provider.extract_text(b"\x89PNG\r\n\x1a\nfake", mime_type="image/png", language="id")
    assert secret_key not in str(captured["url"])
    assert captured["api_key_header"] == secret_key
    assert result.provider_name == "gemini_vision"
    assert result.provider_status == "ok"
    assert result.confidence_available is False
    assert result.overall_confidence is None
    assert len(result.regions) == 3
    assert result.regions[0].text == "TOKO SEMBAKO JAYA"
    assert result.regions[0].confidence is None


@pytest.mark.unit
def test_openai_vision_ocr_provider_supports_groq_and_handles_errors() -> None:
    captured: dict[str, object] = {}
    secret_key = "gsk_test_groq_vision_secret_12345"

    def ok_handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "CV PANGAN SEGAR\nAyam Fillet 2kg 84.000\nTotal 84.000"
                        }
                    }
                ]
            },
        )

    provider = OpenAIVisionOCRProvider(
        api_key=secret_key,
        api_base_url="https://api.groq.com/openai/v1",
        model_name="PP-OCRv4",
        transport=httpx.MockTransport(ok_handler),
    )
    assert provider.model_version == DEFAULT_OPENAI_VISION_MODEL

    res = provider.extract_text(b"fake-jpg", mime_type="image/jpeg", language="id")
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["auth"] == f"Bearer {secret_key}"
    assert res.provider_name == "openai_vision"
    assert len(res.regions) == 3
    assert res.confidence_available is False

    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    p_timeout = OpenAIVisionOCRProvider(
        api_key=secret_key,
        transport=httpx.MockTransport(timeout_handler),
    )
    with pytest.raises(OCRProviderTimeoutError):
        p_timeout.extract_text(b"fake-jpg")

    p_err = OpenAIVisionOCRProvider(
        api_key=secret_key,
        transport=httpx.MockTransport(lambda _r: httpx.Response(429, text="rate limited")),
    )
    with pytest.raises(OCRProviderError) as exc_info:
        p_err.extract_text(b"fake-jpg")
    assert secret_key not in str(exc_info.value)


@pytest.mark.unit
def test_factory_and_system_capabilities_for_vision_llm_providers() -> None:
    missing_key_settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr("sqlite:///:memory:"),
        secret_key="unit-test-secret-key-very-strong-enough-0123456789abcdef",
        ai_inference_enabled=True,
        ocr_provider="gemini_vision",
        ocr_api_key=None,
        storage_provider="local",
    )
    with pytest.raises(OCRProviderNotConfiguredError):
        create_ocr_provider(missing_key_settings)

    secret = "AIzaSy-TOPSECRET-VISION-KEY-777"
    live_settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr("sqlite:///:memory:"),
        secret_key="unit-test-secret-key-very-strong-enough-0123456789abcdef",
        ai_inference_enabled=True,
        ocr_provider="gemini_vision",
        ocr_api_key=SecretStr(secret),
        storage_provider="local",
    )
    created = create_ocr_provider(live_settings)
    assert isinstance(created, GeminiVisionOCRProvider)

    db_mgr = DatabaseManager(live_settings)
    app = create_app(settings=live_settings, db_manager=db_mgr)
    app.dependency_overrides[get_settings_dependency] = lambda: live_settings
    actor = AuthContext(
        user_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        email="owner@kulakan.id",
        full_name="Owner",
        role=UserRole.STORE_OWNER,
        store_id=uuid.uuid4(),
        is_active=True,
        permissions=get_permissions_for_role(UserRole.STORE_OWNER),
    )
    app.dependency_overrides[get_current_auth_context] = lambda: actor

    try:
        with TestClient(app) as client:
            resp = client.get("/api/v1/system/capabilities")
            assert resp.status_code == 200, resp.text
            assert resp.json()["ocr"]["status"] == "live"
            assert resp.json()["ocr"]["provider"] == "gemini_vision"
            assert resp.json()["ocr"]["provider_configured"] is True
            assert secret not in resp.text
    finally:
        db_mgr.dispose()
