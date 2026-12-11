"""PaddleOCR HTTP microservice/API adapter over HTTPX (Subphase 10.4)."""

import logging
import time
from typing import Any, Literal

import httpx

from app.integrations.ocr_provider.base import (
    OCRProvider,
    OCRProviderResult,
    OCRTextRegion,
    OCRWordToken,
)
from app.modules.ocr.exceptions import (
    OCRProviderError,
    OCRProviderNotConfiguredError,
    OCRProviderTimeoutError,
)

logger = logging.getLogger(__name__)


def _parse_confidence(raw: Any) -> float | None:
    """Parse provider confidence strictly into [0.0, 1.0] or return None (never fabricate)."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if val > 1.0 and val <= 100.0:
        val = val / 100.0
    if 0.0 <= val <= 1.0:
        return round(val, 4)
    return None


def _polygon_to_bbox(poly: Any) -> tuple[list[int] | None, list[list[float]] | None]:
    if not isinstance(poly, list) or len(poly) < 4:
        return None, None
    try:
        coords = [[float(p[0]), float(p[1])] for p in poly]
    except (TypeError, ValueError, IndexError):
        return None, None
    xs = [p[0] for p in coords]
    ys = [p[1] for p in coords]
    x_min, x_max = int(min(xs)), int(max(xs))
    y_min, y_max = int(min(ys)), int(max(ys))
    return [x_min, y_min, max(0, x_max - x_min), max(0, y_max - y_min)], coords


def _parse_region(item: Any, idx: int) -> OCRTextRegion | None:
    if not isinstance(item, dict):
        return None
    text = str(item.get("text") or "").strip()
    if not text:
        return None

    conf = _parse_confidence(item.get("confidence") if "confidence" in item else item.get("score"))
    bbox: list[int] | None = None
    polygon: list[list[float]] | None = None

    raw_bbox = item.get("bounding_box") or item.get("bbox")
    if isinstance(raw_bbox, list) and len(raw_bbox) == 4:
        try:
            bbox = [int(v) for v in raw_bbox]
        except (TypeError, ValueError):
            bbox = None

    raw_poly = item.get("polygon") or item.get("box")
    if raw_poly is not None:
        poly_bbox, parsed_poly = _polygon_to_bbox(raw_poly)
        polygon = parsed_poly
        if bbox is None:
            bbox = poly_bbox

    word_tokens: list[OCRWordToken] = []
    raw_words = item.get("words")
    if isinstance(raw_words, list):
        for w in raw_words:
            if not isinstance(w, dict):
                continue
            w_text = str(w.get("text") or "").strip()
            if not w_text:
                continue
            w_conf = _parse_confidence(w.get("confidence") if "confidence" in w else w.get("score"))
            w_bbox: list[int] | None = None
            raw_w_bbox = w.get("bounding_box") or w.get("bbox")
            if isinstance(raw_w_bbox, list) and len(raw_w_bbox) == 4:
                try:
                    w_bbox = [int(v) for v in raw_w_bbox]
                except (TypeError, ValueError):
                    w_bbox = None
            word_tokens.append(OCRWordToken(text=w_text, confidence=w_conf, bounding_box=w_bbox))

    raw_gran = str(item.get("confidence_granularity") or "").strip().lower()
    granularity: Literal["character", "word", "line", "block", "none"]
    if raw_gran in {"character", "word", "line", "block", "none"}:
        granularity = raw_gran  # type: ignore[assignment]
    elif any(w.confidence is not None for w in word_tokens):
        granularity = "word"
    elif conf is not None:
        granularity = "line"
    else:
        granularity = "none"

    return OCRTextRegion(
        text=text,
        confidence=conf,
        bounding_box=bbox,
        polygon=polygon,
        line_index=idx,
        words=word_tokens,
        confidence_granularity=granularity,
    )


class PaddleOCRHTTPProvider(OCRProvider):
    """HTTP adapter targeting a self-hosted PaddleOCR REST service or compatible OCR API."""

    provider_name = "paddleocr_http"

    def __init__(
        self,
        *,
        api_base_url: str,
        api_key: str | None = None,
        model_name: str = "PP-OCRv4",
        timeout_seconds: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        cleaned_url = api_base_url.strip().rstrip("/")
        if not cleaned_url:
            raise OCRProviderNotConfiguredError("OCR_API_BASE_URL is required for PaddleOCR HTTP.")
        self._api_base_url = cleaned_url
        self._api_key = api_key.strip() if api_key else None
        self.model_version = model_name.strip() or "PP-OCRv4"
        self._timeout = timeout_seconds
        self._transport = transport

    def extract_text(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        language: str = "id",
    ) -> OCRProviderResult:
        started = time.perf_counter()
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        files = {"file": ("receipt.png", image_bytes, mime_type)}
        data = {"language": language, "model": self.model_version or "PP-OCRv4"}

        try:
            with httpx.Client(
                base_url=self._api_base_url,
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                resp = client.post("/ocr/predict", headers=headers, files=files, data=data)
        except httpx.TimeoutException as exc:
            logger.warning("PaddleOCR HTTP request timed out.")
            raise OCRProviderTimeoutError(
                "Layanan OCR tidak merespons tepat waktu. Silakan coba proses ulang nota."
            ) from exc
        except httpx.HTTPError as exc:
            logger.error("PaddleOCR HTTP transport failure (%s)", type(exc).__name__)
            raise OCRProviderError("Gagal menghubungi layanan OCR eksternal.") from exc

        if resp.status_code in {401, 403}:
            raise OCRProviderError("Autentikasi ke layanan OCR gagal. Periksa konfigurasi API key.")
        if resp.status_code >= 500:
            raise OCRProviderError(f"Layanan OCR mengalami gangguan (HTTP {resp.status_code}).")
        if resp.status_code >= 400:
            raise OCRProviderError(f"Layanan OCR menolak permintaan (HTTP {resp.status_code}).")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise OCRProviderError("Layanan OCR mengembalikan respons non-JSON.") from exc
        if not isinstance(payload, dict):
            raise OCRProviderError("Struktur respons JSON layanan OCR tidak valid.")

        raw_list = payload.get("regions") or payload.get("lines") or payload.get("results") or []
        if not isinstance(raw_list, list):
            raise OCRProviderError("Field regions pada respons OCR tidak valid.")

        regions: list[OCRTextRegion] = []
        for idx, entry in enumerate(raw_list):
            parsed = _parse_region(entry, idx)
            if parsed is not None:
                regions.append(parsed)

        raw_text_field = payload.get("raw_text") or payload.get("text")
        if isinstance(raw_text_field, str) and raw_text_field.strip():
            raw_text = raw_text_field.strip()
        else:
            raw_text = "\n".join(r.text for r in regions).strip()

        confs = [r.confidence for r in regions if r.confidence is not None]
        overall_conf = _parse_confidence(payload.get("overall_confidence"))
        if overall_conf is None and confs:
            overall_conf = round(sum(confs) / len(confs), 4)

        has_conf = bool(confs or overall_conf is not None)
        payload_gran = str(payload.get("confidence_granularity") or "").strip().lower()
        doc_granularity: Literal["character", "word", "line", "block", "none"]
        if payload_gran in {"character", "word", "line", "block", "none"}:
            doc_granularity = payload_gran  # type: ignore[assignment]
        elif any(r.confidence_granularity == "word" for r in regions):
            doc_granularity = "word"
        elif any(r.confidence_granularity == "character" for r in regions):
            doc_granularity = "character"
        elif has_conf:
            doc_granularity = "line"
        else:
            doc_granularity = "none"

        provider_status = "empty" if not raw_text else ("partial" if not regions else "ok")
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        return OCRProviderResult(
            provider_name=self.provider_name,
            model_version=str(payload.get("model_version") or self.model_version),
            raw_text=raw_text,
            regions=regions,
            overall_confidence=overall_conf,
            confidence_granularity=doc_granularity,
            confidence_available=has_conf,
            language=language,
            processing_duration_ms=duration_ms,
            provider_status=provider_status,
            metadata={"region_count": len(regions)},
        )
