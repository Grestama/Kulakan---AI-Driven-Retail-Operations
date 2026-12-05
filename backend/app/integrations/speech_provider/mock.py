"""Deterministic MockASRProvider strictly for automated testing and offline development."""

import time

from app.integrations.speech_provider.base import (
    ASRAudioPayload,
    ASRProvider,
    ASRSegment,
    ASRTranscriptionResult,
)


class MockASRProvider(ASRProvider):
    """Deterministic in-memory ASR provider for testing (never a production substitute)."""

    def __init__(
        self,
        *,
        default_transcript: str = "Masukkan dua bakpia original dan tiga keripik singkong",
        transcript_by_filename: dict[str, str] | None = None,
        default_confidence: float | None = None,
        simulate_error: Exception | None = None,
    ) -> None:
        self._default_transcript = default_transcript
        self._transcript_by_filename = dict(transcript_by_filename or {})
        self._default_confidence = default_confidence
        self._simulate_error = simulate_error

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def model_name(self) -> str:
        return "mock-asr-v1"

    @property
    def is_production_ready(self) -> bool:
        return False

    def transcribe(self, payload: ASRAudioPayload) -> ASRTranscriptionResult:
        started = time.perf_counter()
        if self._simulate_error is not None:
            raise self._simulate_error

        transcript = self._transcript_by_filename.get(payload.filename, self._default_transcript)
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        segments = (
            [
                ASRSegment(
                    text=transcript,
                    start_seconds=0.0,
                    end_seconds=payload.duration_seconds,
                )
            ]
            if transcript.strip()
            else []
        )
        return ASRTranscriptionResult(
            transcript=transcript,
            language=payload.language,
            provider_name=self.provider_name,
            model_name=self.model_name,
            duration_seconds=payload.duration_seconds,
            confidence=self._default_confidence,
            segments=segments,
            processing_ms=elapsed_ms,
        )
