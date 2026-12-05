"""End-to-end Phase 7 Voice AI orchestration (strictly read-only, zero POS/stock writes)."""

import time
import uuid
from typing import BinaryIO

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.ai.confidence import (
    ConfidenceEvaluator,
    VoiceEvaluationSummary,
    VoiceProcessingStatus,
)
from app.ai.exceptions import AIInferenceDisabledError
from app.ai.nlu import NLUProvider, NLUService, VoiceIntent, create_nlu_provider
from app.ai.product_matching import ProductMatcher
from app.ai.speech import SpeechToTextService
from app.core.config.settings import Settings
from app.core.logging.logger import get_logger
from app.core.security.dependencies import AuthContext, assert_store_parameter_matches_scope
from app.core.security.permissions import Permission
from app.integrations.speech_provider import ASRProvider, create_asr_provider
from app.shared.exceptions.base import ForbiddenError

logger = get_logger("app.ai.voice_orchestrator")


class VoiceCapabilitiesResponse(BaseModel):
    """Non-sensitive Voice AI configuration metadata safe for frontend discovery."""

    model_config = ConfigDict(extra="forbid")

    supported_formats: list[str]
    max_audio_bytes: int
    min_audio_duration_seconds: float
    max_audio_duration_seconds: float
    default_language: str
    ai_inference_enabled: bool = False
    speech_provider_mode: str
    speech_provider_ready: bool
    nlu_provider_mode: str
    raw_audio_retained: bool = False
    requires_human_confirmation: bool = True


class VoiceProcessMetadata(BaseModel):
    """Sanitized processing telemetry returned without exposing internal provider secrets."""

    model_config = ConfigDict(extra="forbid")

    store_id: uuid.UUID
    processing_ms: int = Field(ge=0)
    audio_format: str
    audio_size_bytes: int = Field(ge=1)
    audio_duration_seconds: float | None = Field(default=None, ge=0.0)
    raw_audio_retained: bool = False
    asr_provider_ready: bool
    nlu_provider_mode: str


class VoiceProcessResponse(BaseModel):
    """Unified structured Voice AI response ready for cashier confirmation (Phase 8/14).

    Intentionally excludes sale_id, prices, subtotals, totals, and inventory mutations.
    """

    model_config = ConfigDict(extra="forbid")

    status: VoiceProcessingStatus
    requires_human_confirmation: bool = True
    intent: VoiceIntent
    transcript: str
    language: str | None = None
    evaluation: VoiceEvaluationSummary
    metadata: VoiceProcessMetadata


class VoiceProcessingOrchestrator:
    """Coordinates Audio -> ASR -> NLU -> ProductMatcher -> ConfidenceEvaluator (read-only)."""

    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        asr_provider: ASRProvider | None = None,
        nlu_provider: NLUProvider | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._asr_provider = asr_provider or create_asr_provider(settings)
        self._nlu_provider = nlu_provider or create_nlu_provider(settings)
        self._stt = SpeechToTextService(settings, asr_provider=self._asr_provider)
        self._nlu = NLUService(settings, provider=self._nlu_provider)
        self._evaluator = ConfidenceEvaluator()

    def get_capabilities(self, actor: AuthContext) -> VoiceCapabilitiesResponse:
        """Return safe Voice AI capabilities for authorized POS users."""
        if not actor.has_permission(Permission.POS_ACCESS):
            raise ForbiddenError("Insufficient permissions to access Voice AI capabilities.")
        assert_store_parameter_matches_scope(actor, None)
        ai_allowed = self._settings.is_ai_inference_allowed(
            provider_name=self._asr_provider.provider_name
        )
        return VoiceCapabilitiesResponse(
            supported_formats=list(self._settings.voice_supported_formats),
            max_audio_bytes=self._settings.voice_max_audio_bytes,
            min_audio_duration_seconds=self._settings.voice_min_audio_duration_seconds,
            max_audio_duration_seconds=self._settings.voice_max_audio_duration_seconds,
            default_language=self._settings.speech_language,
            ai_inference_enabled=self._settings.ai_inference_enabled,
            speech_provider_mode=self._asr_provider.provider_name,
            speech_provider_ready=ai_allowed and self._asr_provider.is_production_ready,
            nlu_provider_mode=self._nlu_provider.provider_name,
            raw_audio_retained=False,
            requires_human_confirmation=True,
        )

    def process_audio_stream(
        self,
        actor: AuthContext,
        *,
        audio_stream: BinaryIO,
        filename: str | None,
        declared_mime_type: str | None,
        language: str | None = None,
    ) -> VoiceProcessResponse:
        """Execute full read-only Voice AI pipeline scoped strictly to the actor's store."""
        if not (
            actor.has_permission(Permission.POS_ACCESS)
            and actor.has_permission(Permission.PRODUCTS_READ)
        ):
            raise ForbiddenError("Insufficient permissions to process cashier voice commands.")
        store_id = assert_store_parameter_matches_scope(actor, None)

        if not self._settings.is_ai_inference_allowed(
            provider_name=self._asr_provider.provider_name
        ):
            raise AIInferenceDisabledError(
                "Layanan AI suara belum diaktifkan secara manual (AI_INFERENCE_ENABLED=false). "
                "Silakan gunakan input manual di POS atau minta operator mengaktifkan layanan AI.",
                details={
                    "ai_inference_enabled": False,
                    "fallback": "manual_input",
                    "retryable": False,
                },
            )
        if (
            self._nlu_provider.provider_name == "llm"
            and not self._settings.ai_inference_enabled
            and self._settings.app_env != "test"
        ):
            raise AIInferenceDisabledError(
                "Layanan NLU LLM belum diaktifkan secara manual (AI_INFERENCE_ENABLED=false).",
                details={
                    "ai_inference_enabled": False,
                    "fallback": "manual_input",
                    "retryable": False,
                },
            )

        started = time.perf_counter()

        # 1 & 2. Validate audio stream content + run Speech-to-Text
        transcription = self._stt.transcribe_stream(
            audio_stream,
            filename=filename,
            declared_mime_type=declared_mime_type,
            language=language,
        )

        # 3. Run Natural Language Understanding (intent + product mentions + quantity validation)
        nlu_result = self._nlu.extract_order(
            transcription.transcript,
            language=transcription.language or self._settings.speech_language,
        )

        # 4. Match extracted mentions strictly against active store catalog (read-only)
        matches = []
        if nlu_result.items:
            matcher = ProductMatcher.from_session(self._session, store_id=store_id)
            matches = [matcher.match_mention(item.product_mention) for item in nlu_result.items]

        # 5. Evaluate component confidences & confirmation requirements
        evaluation = self._evaluator.evaluate(
            transcription=transcription,
            nlu_result=nlu_result,
            matches=matches,
        )

        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        logger.info(
            "Voice order processing completed",
            extra={
                "store_id": str(store_id),
                "actor_id": str(actor.user_id),
                "status": evaluation.status.value,
                "intent": nlu_result.intent.value,
                "item_count": evaluation.total_items,
                "matched_items": evaluation.matched_items,
                "ambiguous_items": evaluation.ambiguous_items,
                "not_found_items": evaluation.not_found_items,
                "processing_ms": elapsed_ms,
                "raw_audio_retained": False,
            },
        )

        return VoiceProcessResponse(
            status=evaluation.status,
            requires_human_confirmation=True,
            intent=nlu_result.intent,
            transcript=transcription.transcript,
            language=transcription.language,
            evaluation=evaluation,
            metadata=VoiceProcessMetadata(
                store_id=store_id,
                processing_ms=elapsed_ms,
                audio_format=transcription.audio.detected_format,
                audio_size_bytes=transcription.audio.size_bytes,
                audio_duration_seconds=transcription.duration_seconds,
                raw_audio_retained=False,
                asr_provider_ready=transcription.is_production_provider,
                nlu_provider_mode=nlu_result.provider_name,
            ),
        )
