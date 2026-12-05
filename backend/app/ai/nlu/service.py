"""NLU service facade selecting the configured NLUProvider."""

from app.ai.exceptions import AIInferenceDisabledError
from app.ai.nlu.base import NLUProvider
from app.ai.nlu.indonesian_parser import IndonesianRuleBasedNLUProvider
from app.ai.nlu.llm_provider import OpenAICompatibleLLMProvider
from app.ai.nlu.schemas import NLUResult
from app.core.config.settings import Settings


class _DisabledLLMNLUProvider(NLUProvider):
    """Fail-closed NLU guard preventing paid LLM API calls when AI_INFERENCE_ENABLED=false."""

    @property
    def provider_name(self) -> str:
        return "llm"

    def parse_transcript(self, transcript: str, *, language: str = "id") -> NLUResult:
        _ = (transcript, language)
        raise AIInferenceDisabledError(
            "Layanan NLU LLM belum diaktifkan secara manual (AI_INFERENCE_ENABLED=false). "
            "Gunakan mode rule_based atau aktifkan AI_INFERENCE_ENABLED secara eksplisit.",
            details={
                "ai_inference_enabled": False,
                "fallback": "rule_based_or_manual",
                "retryable": False,
            },
        )


def create_nlu_provider(settings: Settings) -> NLUProvider:
    """Resolve the configured NLUProvider from application Settings."""
    if settings.nlu_provider == "llm":
        if not settings.ai_inference_enabled:
            return _DisabledLLMNLUProvider()
        raw_key = (
            settings.nlu_api_key.get_secret_value() if settings.nlu_api_key is not None else None
        )
        return OpenAICompatibleLLMProvider(
            api_base_url=settings.nlu_api_base_url,
            api_key=raw_key,
            model_name=settings.nlu_model_name,
            timeout_seconds=settings.nlu_timeout_seconds,
        )
    return IndonesianRuleBasedNLUProvider()


class NLUService:
    """High-level Natural Language Understanding service for cashier voice transcripts."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        provider: NLUProvider | None = None,
    ) -> None:
        if provider is not None:
            self._provider = provider
        elif settings is not None:
            self._provider = create_nlu_provider(settings)
        else:
            self._provider = IndonesianRuleBasedNLUProvider()

    @property
    def provider(self) -> NLUProvider:
        return self._provider

    def extract_order(self, transcript: str, *, language: str = "id") -> NLUResult:
        """Extract intent, product mentions, and validated quantities from a transcript."""
        return self._provider.parse_transcript(transcript, language=language)
