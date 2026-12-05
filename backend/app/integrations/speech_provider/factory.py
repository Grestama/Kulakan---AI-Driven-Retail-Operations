"""Factory resolving the configured ASRProvider without silent mock fallbacks."""

from app.ai.exceptions import ASRProviderUnavailableError
from app.core.config.settings import Settings
from app.integrations.speech_provider.base import ASRProvider
from app.integrations.speech_provider.mock import MockASRProvider
from app.integrations.speech_provider.whisper import WhisperASRProvider


def create_asr_provider(settings: Settings) -> ASRProvider:
    """Instantiate the configured ASRProvider strictly from application Settings."""
    provider_name = settings.speech_provider.lower()
    if provider_name == "mock":
        if settings.is_production:
            raise ASRProviderUnavailableError(
                "Mock ASR provider is disabled in production environments."
            )
        return MockASRProvider()
    if provider_name == "whisper":
        raw_key = (
            settings.speech_api_key.get_secret_value()
            if settings.speech_api_key is not None
            else None
        )
        return WhisperASRProvider(
            api_base_url=settings.speech_api_base_url,
            api_key=raw_key,
            model_name=settings.speech_model_name,
            timeout_seconds=settings.speech_timeout_seconds,
        )
    raise ASRProviderUnavailableError(f"Unsupported speech provider '{provider_name}'.")
