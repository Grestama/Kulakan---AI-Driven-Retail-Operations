"""Version 1 Voice AI Processing endpoints (/api/v1/voice/*)."""

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.ai.nlu import NLUProvider, create_nlu_provider
from app.ai.voice_orchestrator import (
    VoiceCapabilitiesResponse,
    VoiceProcessingOrchestrator,
    VoiceProcessResponse,
)
from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.core.security.rate_limit import rate_limit_voice
from app.integrations.speech_provider import ASRProvider, create_asr_provider
from app.shared.dependencies.database import get_db_session, get_settings_dependency

router = APIRouter()

_require_pos_access = require_permissions(Permission.POS_ACCESS)
_require_voice_process = require_permissions(Permission.POS_ACCESS, Permission.PRODUCTS_READ)


def get_asr_provider_dependency(
    settings: Settings = Depends(get_settings_dependency),
) -> ASRProvider:
    """Resolve the configured ASRProvider (overridable cleanly in FastAPI tests)."""
    return create_asr_provider(settings)


def get_nlu_provider_dependency(
    settings: Settings = Depends(get_settings_dependency),
) -> NLUProvider:
    """Resolve the configured NLUProvider (overridable cleanly in FastAPI tests)."""
    return create_nlu_provider(settings)


@router.get(
    "/capabilities",
    response_model=VoiceCapabilitiesResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_voice_capabilities(
    actor: AuthContext = Depends(_require_pos_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    asr_provider: ASRProvider = Depends(get_asr_provider_dependency),
    nlu_provider: NLUProvider = Depends(get_nlu_provider_dependency),
) -> VoiceCapabilitiesResponse:
    """Return supported audio constraints, privacy posture, and provider readiness."""
    orchestrator = VoiceProcessingOrchestrator(
        db,
        settings,
        asr_provider=asr_provider,
        nlu_provider=nlu_provider,
    )
    return orchestrator.get_capabilities(actor)


@router.post(
    "/process",
    response_model=VoiceProcessResponse,
    dependencies=[Depends(require_store_scope), Depends(rate_limit_voice)],
)
def process_voice_order(
    audio: UploadFile = File(...),
    language: str | None = Form(default=None, min_length=2, max_length=16),
    actor: AuthContext = Depends(_require_voice_process),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    asr_provider: ASRProvider = Depends(get_asr_provider_dependency),
    nlu_provider: NLUProvider = Depends(get_nlu_provider_dependency),
) -> VoiceProcessResponse:
    """Process an Indonesian cashier audio clip into a confirmation-ready structured draft.

    Strictly read-only: never creates transactions, never calculates prices/totals,
    and never modifies catalog or inventory state.
    """
    orchestrator = VoiceProcessingOrchestrator(
        db,
        settings,
        asr_provider=asr_provider,
        nlu_provider=nlu_provider,
    )
    try:
        return orchestrator.process_audio_stream(
            actor,
            audio_stream=audio.file,
            filename=audio.filename,
            declared_mime_type=audio.content_type,
            language=language,
        )
    finally:
        audio.file.close()
