"""Speech-to-Text orchestration service integrating AudioValidator and ASRProvider."""

from typing import BinaryIO

from app.ai.speech.audio_validator import AudioValidator
from app.ai.speech.schemas import SpeechTranscriptionOutput, ValidatedAudio
from app.core.config.settings import Settings
from app.core.logging.logger import get_logger
from app.integrations.speech_provider import ASRAudioPayload, ASRProvider, create_asr_provider

logger = get_logger("app.ai.speech.service")


class SpeechToTextService:
    """Validates uploaded audio and transcribes Indonesian speech via the configured ASRProvider."""

    def __init__(
        self,
        settings: Settings,
        *,
        asr_provider: ASRProvider | None = None,
    ) -> None:
        self._settings = settings
        self._provider = asr_provider or create_asr_provider(settings)
        self._validator = AudioValidator(
            max_bytes=settings.voice_max_audio_bytes,
            min_duration_seconds=settings.voice_min_audio_duration_seconds,
            max_duration_seconds=settings.voice_max_audio_duration_seconds,
            supported_formats=settings.voice_supported_formats,
        )

    @property
    def provider(self) -> ASRProvider:
        return self._provider

    @property
    def validator(self) -> AudioValidator:
        return self._validator

    def transcribe_bytes(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None = None,
        declared_mime_type: str | None = None,
        language: str | None = None,
        prompt_hint: str | None = None,
    ) -> SpeechTranscriptionOutput:
        """Validate raw audio bytes and transcribe them without retaining raw audio."""
        validated = self._validator.validate_bytes(
            audio_bytes,
            filename=filename,
            declared_mime_type=declared_mime_type,
        )
        return self._transcribe_validated(validated, language=language, prompt_hint=prompt_hint)

    def transcribe_stream(
        self,
        stream: BinaryIO,
        *,
        filename: str | None = None,
        declared_mime_type: str | None = None,
        language: str | None = None,
        prompt_hint: str | None = None,
    ) -> SpeechTranscriptionOutput:
        """Read bounded audio stream, validate container integrity, and run ASR transcription."""
        validated = self._validator.validate_stream(
            stream,
            filename=filename,
            declared_mime_type=declared_mime_type,
        )
        return self._transcribe_validated(validated, language=language, prompt_hint=prompt_hint)

    def _transcribe_validated(
        self,
        validated: ValidatedAudio,
        *,
        language: str | None,
        prompt_hint: str | None,
    ) -> SpeechTranscriptionOutput:
        effective_language = (language or self._settings.speech_language).strip() or "id"
        payload = ASRAudioPayload(
            audio_bytes=validated.audio_bytes,
            filename=validated.metadata.filename,
            detected_format=validated.metadata.detected_format,
            mime_type=validated.metadata.canonical_mime_type,
            size_bytes=validated.metadata.size_bytes,
            duration_seconds=validated.metadata.duration_seconds,
            language=effective_language,
            prompt_hint=prompt_hint,
        )
        result = self._provider.transcribe(payload)
        logger.info(
            "Speech-to-text processing finished",
            extra={
                "provider": result.provider_name,
                "audio_format": validated.metadata.detected_format,
                "audio_size_bytes": validated.metadata.size_bytes,
                "audio_sha256_prefix": validated.metadata.sha256_prefix,
                "transcript_length": len(result.transcript),
                "processing_ms": result.processing_ms,
                "raw_audio_retained": False,
            },
        )
        return SpeechTranscriptionOutput(
            transcript=result.transcript.strip(),
            language=result.language or effective_language,
            provider_name=result.provider_name,
            model_name=result.model_name,
            is_production_provider=self._provider.is_production_ready,
            confidence=result.confidence,
            duration_seconds=result.duration_seconds or validated.metadata.duration_seconds,
            segments=result.segments,
            processing_ms=result.processing_ms,
            audio=validated.metadata,
            raw_audio_retained=False,
        )
