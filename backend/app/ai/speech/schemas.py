"""Pydantic schemas for Subphase 7.2 Audio Validation and Speech-to-Text."""

from pydantic import BaseModel, ConfigDict, Field

from app.integrations.speech_provider.base import ASRSegment


class AudioMetadata(BaseModel):
    """Non-sensitive validated metadata extracted from an uploaded audio payload."""

    filename: str
    detected_format: str
    canonical_mime_type: str
    declared_mime_type: str | None = None
    size_bytes: int = Field(ge=1)
    duration_seconds: float | None = Field(default=None, ge=0.0)
    sample_rate_hz: int | None = Field(default=None, ge=1)
    channels: int | None = Field(default=None, ge=1)
    sha256_prefix: str = Field(min_length=8, max_length=16)


class ValidatedAudio(BaseModel):
    """In-memory validated audio payload ready for ASR processing (never stored permanently)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    audio_bytes: bytes = Field(repr=False)
    metadata: AudioMetadata


class SpeechTranscriptionOutput(BaseModel):
    """Normalized output of the SpeechToTextService stage."""

    transcript: str
    language: str | None = None
    provider_name: str
    model_name: str
    is_production_provider: bool
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    duration_seconds: float | None = Field(default=None, ge=0.0)
    segments: list[ASRSegment] = Field(default_factory=list)
    processing_ms: int | None = Field(default=None, ge=0)
    audio: AudioMetadata
    raw_audio_retained: bool = False
