"""Unit tests for Subphase 10.4 OCRProvider abstraction, PaddleOCR HTTP, Tesseract & Factory."""

import httpx
import pytest

from app.core.config.settings import Settings
from app.integrations.ocr_provider import (
    MockOCRProvider,
    PaddleOCRHTTPProvider,
    create_ocr_provider,
)
from app.modules.ocr.exceptions import (
    OCRProviderError,
    OCRProviderNotConfiguredError,
    OCRProviderTimeoutError,
)


@pytest.mark.unit
def test_paddleocr_http_provider_success_missing_confidence_empty_and_errors() -> None:
    mode = {"behavior": "ok"}

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/ocr/predict"
        assert req.headers.get("authorization") == "Bearer secret-ocr-key"
        b = mode["behavior"]
        if b == "ok":
            return httpx.Response(
                200,
                json={
                    "model_version": "PP-OCRv4-id",
                    "regions": [
                        {
                            "text": "Tanggal: 29-11-2026",
                            "confidence": 0.96,
                            "box": [[10, 10], [210, 10], [210, 40], [10, 40]],
                        },
                        {
                            "text": "Bakpia Kacang Hijau 10 25.000 250.000",
                            # Omit confidence — provider must preserve None, never invent!
                            "bounding_box": [10, 50, 300, 32],
                        },
                    ],
                },
            )
        if b == "empty":
            return httpx.Response(200, json={"regions": []})
        if b == "timeout":
            raise httpx.ReadTimeout("Simulated timeout")
        if b == "bad_json":
            return httpx.Response(200, content=b"<html>oops</html>")
        return httpx.Response(503, json={"detail": "down"})

    provider = PaddleOCRHTTPProvider(
        api_base_url="https://ocr.internal.kulakan.id",
        api_key="secret-ocr-key",
        transport=httpx.MockTransport(handler),
    )

    res = provider.extract_text(b"fake-png-bytes", language="id")
    assert res.provider_status == "ok"
    assert res.model_version == "PP-OCRv4-id"
    assert len(res.regions) == 2
    assert res.regions[0].confidence == 0.96
    assert res.regions[0].bounding_box == [10, 10, 200, 30]
    assert res.regions[1].confidence is None  # NEVER fabricated!
    assert "Bakpia Kacang Hijau" in res.raw_text

    mode["behavior"] = "empty"
    empty_res = provider.extract_text(b"fake-png-bytes")
    assert empty_res.provider_status == "empty"
    assert empty_res.raw_text == ""

    mode["behavior"] = "timeout"
    with pytest.raises(OCRProviderTimeoutError):
        provider.extract_text(b"fake-png-bytes")

    mode["behavior"] = "bad_json"
    with pytest.raises(OCRProviderError):
        provider.extract_text(b"fake-png-bytes")

    mode["behavior"] = "503"
    with pytest.raises(OCRProviderError):
        provider.extract_text(b"fake-png-bytes")


@pytest.mark.unit
def test_ocr_provider_factory_fails_closed_when_unconfigured() -> None:
    unconf = Settings(_env_file=None, app_env="test", database_url="sqlite:///:memory:")
    with pytest.raises(OCRProviderNotConfiguredError):
        create_ocr_provider(unconf)

    mock_settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        ocr_provider="mock",
    )
    assert isinstance(create_ocr_provider(mock_settings), MockOCRProvider)
