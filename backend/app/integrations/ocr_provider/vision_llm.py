"""Serverless-friendly Vision LLM OCR adapters (Gemini Vision & OpenAI/Groq Vision).

Allows live receipt OCR directly from Vercel Serverless Functions using a single API key
(e.g. Google AI Studio Gemini Vision or Groq Vision) over pure `httpx` with zero heavy
local binaries or Docker OCR services.

Honesty invariant: Vision LLMs do not emit calibrated per-character OCR probabilities,
so `confidence` stays `None` and `confidence_available=False` — Kulakan's deterministic
parser and mandatory Human-in-the-Loop (HITL) verification always govern final posting.
"""

from __future__ import annotations

import base64
import logging
import time
from typing import Any

import httpx

from app.integrations.ocr_provider.base import (
    OCRProvider,
    OCRProviderResult,
    OCRTextRegion,
)
from app.modules.ocr.exceptions import (
    OCRProviderError,
    OCRProviderNotConfiguredError,
    OCRProviderTimeoutError,
)

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_VISION_MODEL = "gemini-2.5-flash"

DEFAULT_OPENAI_VISION_API_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_OPENAI_VISION_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"

_LEGACY_DEFAULT_OCR_MODELS = {"", "pp-ocrv4", "paddleocr"}

_RECEIPT_OCR_PROMPT = (
    "Transkripsikan SELURUH teks yang terlihat pada foto nota/struk belanja UMKM ini "
    "secara akurat baris demi baris apa adanya.\n"
    "Aturan ketat:\n"
    "1. Tulis HANYA teks yang benar-benar terlihat pada gambar (nama toko/pemasok, nomor nota, "
    "tanggal, setiap baris barang beserta jumlah, satuan, harga satuan, subtotal, diskon, pajak, "
    "grand total, dan tanggal kedaluwarsa jika tertera).\n"
    "2. Jangan menambahkan komentar, penjelasan, atau format markdown (tanpa ```).\n"
    "3. Jangan mengarang angka atau teks yang tidak terbaca; tulis [buram] jika bagian tidak jelas."
)


def _clean_transcribed_text(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _build_ocr_result(
    *,
    provider_name: str,
    model_version: str,
    raw_text: str,
    language: str,
    duration_ms: int,
) -> OCRProviderResult:
    cleaned = _clean_transcribed_text(raw_text)
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    regions = [
        OCRTextRegion(
            text=line,
            confidence=None,
            bounding_box=None,
            polygon=None,
            line_index=idx,
            confidence_granularity="none",
        )
        for idx, line in enumerate(lines)
    ]
    return OCRProviderResult(
        provider_name=provider_name,
        model_version=model_version,
        raw_text="\n".join(lines),
        regions=regions,
        overall_confidence=None,
        confidence_granularity="none",
        confidence_available=False,
        language=language,
        processing_duration_ms=duration_ms,
        provider_status="ok" if lines else "empty",
        metadata={"vision_llm": True, "line_count": len(lines)},
    )


def _resolve_model(raw_model: str | None, default_model: str) -> str:
    candidate = (raw_model or "").strip()
    if candidate.lower() in _LEGACY_DEFAULT_OCR_MODELS:
        return default_model
    return candidate


class GeminiVisionOCRProvider(OCRProvider):
    """Google AI Studio / Gemini Vision REST API OCR adapter (pure HTTPX)."""

    provider_name = "gemini_vision"

    def __init__(
        self,
        *,
        api_key: str,
        api_base_url: str | None = None,
        model_name: str | None = None,
        timeout_seconds: float = 25.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise OCRProviderNotConfiguredError(
                "OCR_API_KEY wajib diisi untuk provider 'gemini_vision'."
            )
        self._api_key = cleaned_key
        self._api_base_url = (api_base_url or DEFAULT_GEMINI_API_BASE_URL).strip().rstrip("/")
        self.model_version = _resolve_model(model_name, DEFAULT_GEMINI_VISION_MODEL)
        self._timeout_seconds = max(3.0, float(timeout_seconds))
        self._transport = transport

    def extract_text(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        language: str = "id",
    ) -> OCRProviderResult:
        started = time.perf_counter()
        endpoint = f"{self._api_base_url}/models/{self.model_version}:generateContent"
        b64_data = base64.b64encode(image_bytes).decode("ascii")
        payload: dict[str, Any] = {
            "contents": [
                {
                    "parts": [
                        {"text": _RECEIPT_OCR_PROMPT},
                        {"inline_data": {"mime_type": mime_type, "data": b64_data}},
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.0},
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        try:
            with httpx.Client(timeout=self._timeout_seconds, transport=self._transport) as client:
                response = client.post(endpoint, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            logger.warning("Gemini Vision OCR timed out after %.1fs", self._timeout_seconds)
            raise OCRProviderTimeoutError(
                "Permintaan OCR Gemini Vision melebihi batas waktu. Coba unggah ulang."
            ) from exc
        except httpx.RequestError as exc:
            logger.warning("Gemini Vision OCR network error: %s", type(exc).__name__)
            raise OCRProviderError(
                "Layanan OCR Gemini Vision tidak dapat dijangkau saat ini."
            ) from exc

        if response.status_code >= 400:
            logger.warning("Gemini Vision OCR returned HTTP %s", response.status_code)
            raise OCRProviderError(
                f"Layanan OCR Gemini Vision mengembalikan kesalahan HTTP {response.status_code}."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise OCRProviderError("Respons OCR Gemini Vision bukan JSON valid.") from exc

        text_parts: list[str] = []
        candidates = data.get("candidates")
        if isinstance(candidates, list) and candidates:
            content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
            parts = content.get("parts") if isinstance(content, dict) else None
            if isinstance(parts, list):
                for part in parts:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        text_parts.append(part["text"])

        duration_ms = int((time.perf_counter() - started) * 1000)
        return _build_ocr_result(
            provider_name=self.provider_name,
            model_version=self.model_version,
            raw_text="\n".join(text_parts),
            language=language,
            duration_ms=duration_ms,
        )


class OpenAIVisionOCRProvider(OCRProvider):
    """OpenAI-compatible Vision Chat Completions OCR adapter (Groq Vision, OpenAI, etc.)."""

    provider_name = "openai_vision"

    def __init__(
        self,
        *,
        api_key: str,
        api_base_url: str | None = None,
        model_name: str | None = None,
        timeout_seconds: float = 25.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise OCRProviderNotConfiguredError(
                "OCR_API_KEY wajib diisi untuk provider 'openai_vision'."
            )
        self._api_key = cleaned_key
        self._api_base_url = (
            (api_base_url or DEFAULT_OPENAI_VISION_API_BASE_URL).strip().rstrip("/")
        )
        self.model_version = _resolve_model(model_name, DEFAULT_OPENAI_VISION_MODEL)
        self._timeout_seconds = max(3.0, float(timeout_seconds))
        self._transport = transport

    def extract_text(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        language: str = "id",
    ) -> OCRProviderResult:
        started = time.perf_counter()
        endpoint = f"{self._api_base_url}/chat/completions"
        b64_data = base64.b64encode(image_bytes).decode("ascii")
        data_uri = f"data:{mime_type};base64,{b64_data}"
        payload: dict[str, Any] = {
            "model": self.model_version,
            "temperature": 0.0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _RECEIPT_OCR_PROMPT},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                }
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }

        try:
            with httpx.Client(timeout=self._timeout_seconds, transport=self._transport) as client:
                response = client.post(endpoint, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            logger.warning(
                "OpenAI-compatible Vision OCR timed out after %.1fs", self._timeout_seconds
            )
            raise OCRProviderTimeoutError(
                "Permintaan Vision OCR melebihi batas waktu. Coba unggah ulang."
            ) from exc
        except httpx.RequestError as exc:
            logger.warning("OpenAI-compatible Vision OCR network error: %s", type(exc).__name__)
            raise OCRProviderError("Layanan Vision OCR tidak dapat dijangkau saat ini.") from exc

        if response.status_code >= 400:
            logger.warning("OpenAI-compatible Vision OCR returned HTTP %s", response.status_code)
            raise OCRProviderError(
                f"Layanan Vision OCR mengembalikan kesalahan HTTP {response.status_code}."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise OCRProviderError("Respons Vision OCR bukan JSON valid.") from exc

        raw_content = ""
        choices = data.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                raw_content = msg["content"]

        duration_ms = int((time.perf_counter() - started) * 1000)
        return _build_ocr_result(
            provider_name=self.provider_name,
            model_version=self.model_version,
            raw_text=raw_content,
            language=language,
            duration_ms=duration_ms,
        )
