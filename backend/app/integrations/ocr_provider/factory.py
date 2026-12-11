"""Factory creating the configured OCRProvider safely without silent mock fallback."""

import httpx

from app.core.config.settings import Settings
from app.integrations.ocr_provider.base import OCRProvider
from app.integrations.ocr_provider.mock import MockOCRProvider
from app.integrations.ocr_provider.paddle_http import PaddleOCRHTTPProvider
from app.integrations.ocr_provider.tesseract import TesseractCLIProvider
from app.integrations.ocr_provider.vision_llm import (
    GeminiVisionOCRProvider,
    OpenAIVisionOCRProvider,
)
from app.modules.ocr.exceptions import OCRProviderNotConfiguredError

_PLACEHOLDER_MARKERS = ("replace-with", "your-", "changeme", "placeholder", "dummy")


def _is_placeholder(val: str | None) -> bool:
    if not val:
        return True
    lower = val.strip().lower()
    return not lower or any(marker in lower for marker in _PLACEHOLDER_MARKERS)


def create_ocr_provider(
    settings: Settings,
    *,
    transport: httpx.BaseTransport | None = None,
) -> OCRProvider:
    """Instantiate the configured OCRProvider, failing closed (503) when unconfigured."""
    if settings.ocr_provider == "mock":
        if settings.is_production:
            raise OCRProviderNotConfiguredError("Mock OCR provider is forbidden in production.")
        return MockOCRProvider()

    if settings.ocr_provider == "tesseract":
        return TesseractCLIProvider(
            tesseract_cmd=settings.ocr_tesseract_cmd,
            timeout_seconds=settings.ocr_timeout_seconds,
        )

    if settings.ocr_provider in {"gemini_vision", "openai_vision"}:
        raw_key = (
            settings.ocr_api_key.get_secret_value().strip()
            if settings.ocr_api_key is not None
            else None
        )
        if _is_placeholder(raw_key):
            raise OCRProviderNotConfiguredError(
                f"OCR provider '{settings.ocr_provider}' is not configured "
                "(OCR_API_KEY is missing)."
            )
        assert raw_key is not None
        base_url = (
            settings.ocr_api_base_url
            if settings.ocr_api_base_url and not _is_placeholder(settings.ocr_api_base_url)
            else None
        )
        if settings.ocr_provider == "gemini_vision":
            return GeminiVisionOCRProvider(
                api_key=raw_key,
                api_base_url=base_url,
                model_name=settings.ocr_model_name,
                timeout_seconds=settings.ocr_timeout_seconds,
                transport=transport,
            )
        return OpenAIVisionOCRProvider(
            api_key=raw_key,
            api_base_url=base_url,
            model_name=settings.ocr_model_name,
            timeout_seconds=settings.ocr_timeout_seconds,
            transport=transport,
        )

    # Default: paddleocr_http
    if _is_placeholder(settings.ocr_api_base_url):
        raise OCRProviderNotConfiguredError(
            "OCR provider 'paddleocr_http' is not configured (OCR_API_BASE_URL is missing)."
        )
    assert settings.ocr_api_base_url is not None
    api_key = (
        settings.ocr_api_key.get_secret_value().strip()
        if settings.ocr_api_key is not None
        else None
    )
    if api_key and _is_placeholder(api_key):
        api_key = None

    return PaddleOCRHTTPProvider(
        api_base_url=settings.ocr_api_base_url,
        api_key=api_key,
        model_name=settings.ocr_model_name,
        timeout_seconds=settings.ocr_timeout_seconds,
        transport=transport,
    )
