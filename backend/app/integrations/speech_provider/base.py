"""Abstract provider interface and data contracts for Speech-to-Text (ASR)."""

from abc import ABC, abstractmethod

from pydantic import BaseModel, ConfigDict, Field


class ASRAudioPayload(BaseModel):
    """Validated ephemeral audio input passed to an ASRProvider implementation."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    audio_bytes: bytes = Field(repr=False)
    filename: str = Field(min_length=1, max_length=255)
    detected_format: str = Field(min_length=1, max_length=16)
    mime_type: str = Field(min_length=1, max_length=100)
    size_bytes: int = Field(ge=1)
    duration_seconds: float | None = Field(default=None, ge=0.0)
    language: str = Field(default="id", min_length=2, max_length=16)
    prompt_hint: str | None = Field(default=None, max_length=500)


class ASRSegment(BaseModel):
    """Optional timestamped transcription segment reported by an ASR provider."""

    text: str
    start_seconds: float | None = Field(default=None, ge=0.0)
    end_seconds: float | None = Field(default=None, ge=0.0)
    avg_logprob: float | None = None
    no_speech_prob: float | None = Field(default=None, ge=0.0, le=1.0)


class ASRTranscriptionResult(BaseModel):
    """Normalized output contract returned by any ASRProvider."""

    transcript: str
    language: str | None = None
    provider_name: str
    model_name: str
    duration_seconds: float | None = Field(default=None, ge=0.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    segments: list[ASRSegment] = Field(default_factory=list)
    processing_ms: int | None = Field(default=None, ge=0)


class ASRProvider(ABC):
    """Vendor-agnostic Speech-to-Text interface isolating external ASR adapters."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Canonical provider identifier (e.g., 'whisper', 'mock')."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Configured model identifier reported in non-sensitive processing metadata."""

    @property
    @abstractmethod
    def is_production_ready(self) -> bool:
        """Return True only when backed by a real configured ASR integration."""

    @abstractmethod
    def transcribe(self, payload: ASRAudioPayload) -> ASRTranscriptionResult:
        """Transcribe validated Indonesian audio bytes into an ASRTranscriptionResult."""
