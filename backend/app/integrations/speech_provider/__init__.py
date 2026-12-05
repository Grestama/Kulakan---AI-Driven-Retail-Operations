"""Speech recognition provider abstractions and implementations."""

from app.integrations.speech_provider.base import (
    ASRAudioPayload,
    ASRProvider,
    ASRSegment,
    ASRTranscriptionResult,
)
from app.integrations.speech_provider.factory import create_asr_provider
from app.integrations.speech_provider.mock import MockASRProvider
from app.integrations.speech_provider.whisper import WhisperASRProvider

__all__ = [
    "ASRAudioPayload",
    "ASRProvider",
    "ASRSegment",
    "ASRTranscriptionResult",
    "MockASRProvider",
    "WhisperASRProvider",
    "create_asr_provider",
]
