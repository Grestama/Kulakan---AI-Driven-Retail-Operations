"""OpenAI-compatible Whisper HTTP ASRProvider with strict timeout and safe error handling."""

import time
from typing import Any

import httpx

from app.ai.exceptions import (
    ASRProviderUnavailableError,
    ASRTimeoutError,
    ASRTranscriptionError,
)
from app.core.logging.logger import get_logger
from app.integrations.speech_provider.base import (
    ASRAudioPayload,
    ASRProvider,
    ASRSegment,
    ASRTranscriptionResult,
)

logger = get_logger("app.integrations.speech_provider.whisper")

_PLACEHOLDER_MARKERS = ("replace-with", "your-speech", "placeholder", "example", "changeme")


def _is_usable_secret(raw_key: str | None) -> bool:
    if not raw_key:
        return False
    cleaned = raw_key.strip()
    if not cleaned:
        return False
    lower = cleaned.lower()
    return not any(marker in lower for marker in _PLACEHOLDER_MARKERS)


class WhisperASRProvider(ASRProvider):
    """Whisper-based Speech-to-Text adapter targeting an OpenAI-compatible HTTP endpoint.

    Compatible with OpenAI Whisper, Groq Whisper (`whisper-large-v3`), and self-hosted
    OpenAI-compatible Faster-Whisper / Whisper.cpp servers via `SPEECH_API_BASE_URL`.
    """

    def __init__(
        self,
        *,
        api_base_url: str | None,
        api_key: str | None,
        model_name: str = "whisper-large-v3",
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_base_url = api_base_url.rstrip("/") if api_base_url else None
        self._api_key = api_key.strip() if api_key else None
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    @property
    def provider_name(self) -> str:
        return "whisper"

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def is_production_ready(self) -> bool:
        return bool(self._api_base_url and _is_usable_secret(self._api_key))

    def _build_timeout(self) -> httpx.Timeout:
        connect_timeout = min(5.0, self._timeout_seconds)
        return httpx.Timeout(
            connect=connect_timeout,
            read=self._timeout_seconds,
            write=self._timeout_seconds,
            pool=connect_timeout,
        )

    @staticmethod
    def _parse_segments(raw_segments: Any) -> list[ASRSegment]:
        if not isinstance(raw_segments, list):
            return []
        parsed: list[ASRSegment] = []
        for item in raw_segments:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if not isinstance(text, str):
                continue
            start_val = item.get("start")
            end_val = item.get("end")
            avg_lp = item.get("avg_logprob")
            no_sp = item.get("no_speech_prob")
            parsed.append(
                ASRSegment(
                    text=text.strip(),
                    start_seconds=(
                        float(start_val)
                        if isinstance(start_val, (int, float))
                        and not isinstance(start_val, bool)
                        and float(start_val) >= 0.0
                        else None
                    ),
                    end_seconds=(
                        float(end_val)
                        if isinstance(end_val, (int, float))
                        and not isinstance(end_val, bool)
                        and float(end_val) >= 0.0
                        else None
                    ),
                    avg_logprob=(
                        float(avg_lp)
                        if isinstance(avg_lp, (int, float)) and not isinstance(avg_lp, bool)
                        else None
                    ),
                    no_speech_prob=(
                        float(no_sp)
                        if isinstance(no_sp, (int, float))
                        and not isinstance(no_sp, bool)
                        and 0.0 <= float(no_sp) <= 1.0
                        else None
                    ),
                )
            )
        return parsed

    def transcribe(self, payload: ASRAudioPayload) -> ASRTranscriptionResult:
        if not self.is_production_ready:
            raise ASRProviderUnavailableError(
                "Layanan pengenalan suara belum dikonfigurasi. "
                "Silakan gunakan input manual atau hubungi administrator toko.",
                details={"retryable": False, "fallback": "manual_input"},
            )

        assert self._api_base_url is not None
        assert self._api_key is not None

        endpoint = f"{self._api_base_url}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        form_data: dict[str, str] = {
            "model": self._model_name,
            "language": payload.language,
            "response_format": "verbose_json",
            "temperature": "0",
        }
        if payload.prompt_hint:
            form_data["prompt"] = payload.prompt_hint

        files = {
            "file": (payload.filename, payload.audio_bytes, payload.mime_type),
        }

        started = time.perf_counter()
        try:
            with httpx.Client(
                timeout=self._build_timeout(),
                transport=self._transport,
            ) as client:
                response = client.post(endpoint, headers=headers, data=form_data, files=files)
        except httpx.TimeoutException as exc:
            logger.warning(
                "Whisper ASR request timed out",
                extra={"provider": self.provider_name, "timeout_seconds": self._timeout_seconds},
            )
            raise ASRTimeoutError(
                "Pemrosesan suara melebihi batas waktu. "
                "Silakan ulangi rekaman atau gunakan input manual.",
                details={"retryable": True, "fallback": "manual_input"},
            ) from exc
        except httpx.RequestError as exc:
            logger.warning(
                "Whisper ASR network/connection failure",
                extra={"provider": self.provider_name, "error_type": type(exc).__name__},
            )
            raise ASRProviderUnavailableError(
                "Layanan pengenalan suara tidak dapat dijangkau saat ini. "
                "Silakan ulangi beberapa saat lagi atau gunakan input manual.",
                details={"retryable": True, "fallback": "manual_input"},
            ) from exc

        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))

        if response.status_code in {401, 403, 429, 500, 502, 503, 504}:
            logger.warning(
                "Whisper ASR returned upstream availability error",
                extra={"provider": self.provider_name, "upstream_status": response.status_code},
            )
            raise ASRProviderUnavailableError(
                "Layanan pengenalan suara sedang tidak tersedia. "
                "Silakan ulangi input suara atau gunakan input manual.",
                details={"retryable": response.status_code not in {401, 403}},
            )

        if response.status_code >= 400:
            logger.warning(
                "Whisper ASR rejected audio request",
                extra={"provider": self.provider_name, "upstream_status": response.status_code},
            )
            raise ASRTranscriptionError(
                "Rekaman suara tidak dapat diproses oleh layanan pengenalan suara. "
                "Silakan rekam ulang dengan suara lebih jelas atau gunakan input manual.",
                details={"retryable": True, "fallback": "manual_input"},
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise ASRTranscriptionError(
                "Respons layanan pengenalan suara tidak valid. Silakan ulangi input.",
                details={"retryable": True, "fallback": "manual_input"},
            ) from exc

        if not isinstance(body, dict) or not isinstance(body.get("text"), str):
            raise ASRTranscriptionError(
                "Format hasil transkripsi dari layanan suara tidak sesuai.",
                details={"retryable": True, "fallback": "manual_input"},
            )

        # Preserve provider confidence ONLY if explicitly supplied in [0, 1]; never fabricate.
        raw_conf = body.get("confidence")
        explicit_confidence: float | None = (
            float(raw_conf)
            if isinstance(raw_conf, (int, float))
            and not isinstance(raw_conf, bool)
            and 0.0 <= float(raw_conf) <= 1.0
            else None
        )

        raw_duration = body.get("duration")
        duration = (
            float(raw_duration)
            if isinstance(raw_duration, (int, float))
            and not isinstance(raw_duration, bool)
            and float(raw_duration) >= 0.0
            else payload.duration_seconds
        )

        raw_language = body.get("language")
        detected_language = (
            raw_language.strip()
            if isinstance(raw_language, str) and raw_language.strip()
            else payload.language
        )

        return ASRTranscriptionResult(
            transcript=body["text"].strip(),
            language=detected_language,
            provider_name=self.provider_name,
            model_name=self._model_name,
            duration_seconds=duration,
            confidence=explicit_confidence,
            segments=self._parse_segments(body.get("segments")),
            processing_ms=elapsed_ms,
        )
