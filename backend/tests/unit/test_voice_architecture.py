"""Unit tests for Phase 7.1 Voice AI configuration, provider contracts, and factory."""

import httpx
import pytest
from pydantic import ValidationError

from app.ai.exceptions import (
    ASRProviderUnavailableError,
    ASRTimeoutError,
    ASRTranscriptionError,
)
from app.core.config.settings import Settings
from app.integrations.speech_provider import (
    ASRAudioPayload,
    MockASRProvider,
    WhisperASRProvider,
    create_asr_provider,
)


def _base_settings(**overrides: object) -> Settings:
    params: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "database_url": "sqlite:///:memory:",
        "secret_key": "phase7-voice-test-signing-key-with-entropy-32b",
    }
    params.update(overrides)
    return Settings(**params)


def _sample_payload() -> ASRAudioPayload:
    return ASRAudioPayload(
        audio_bytes=b"RIFF\x24\x00\x00\x00WAVEfmt ",
        filename="order.wav",
        detected_format="wav",
        mime_type="audio/wav",
        size_bytes=16,
        duration_seconds=1.5,
        language="id",
    )


@pytest.mark.unit
def test_voice_settings_validation_and_production_guardrails() -> None:
    cfg = _base_settings(
        speech_provider="mock",
        voice_supported_formats="wav, mp3, webm",
        voice_retain_raw_audio=False,
    )
    assert cfg.speech_provider == "mock"
    assert cfg.voice_supported_formats == ["wav", "mp3", "webm"]
    assert cfg.voice_retain_raw_audio is False

    # Mock ASR provider is strictly blocked in production
    with pytest.raises(ValidationError, match="SPEECH_PROVIDER='mock'"):
        _base_settings(
            app_env="production",
            debug=False,
            speech_provider="mock",
            refresh_cookie_secure=True,
        )

    # Unsupported audio format rejected
    with pytest.raises(ValidationError, match="Unsupported audio format"):
        _base_settings(voice_supported_formats="wav,exe")

    # Min duration >= max duration rejected
    with pytest.raises(ValidationError, match="VOICE_MIN_AUDIO_DURATION_SECONDS"):
        _base_settings(
            voice_min_audio_duration_seconds=10.0,
            voice_max_audio_duration_seconds=5.0,
        )

    # Invalid HTTP base URL rejected
    with pytest.raises(ValidationError, match="valid http"):
        _base_settings(speech_api_base_url="ftp://invalid.example.com")


@pytest.mark.unit
def test_asr_provider_factory_and_unconfigured_whisper_fails_safely() -> None:
    mock_provider = create_asr_provider(_base_settings(speech_provider="mock"))
    assert isinstance(mock_provider, MockASRProvider)
    assert mock_provider.is_production_ready is False

    # Whisper without API credentials never silently falls back to mock
    whisper_unconfigured = create_asr_provider(
        _base_settings(speech_provider="whisper", speech_api_base_url=None, speech_api_key=None)
    )
    assert isinstance(whisper_unconfigured, WhisperASRProvider)
    assert whisper_unconfigured.is_production_ready is False
    with pytest.raises(ASRProviderUnavailableError):
        whisper_unconfigured.transcribe(_sample_payload())

    # Placeholder API key is rejected as unconfigured
    whisper_placeholder = WhisperASRProvider(
        api_base_url="https://api.example.com/v1",
        api_key="replace-with-speech-api-key",
    )
    assert whisper_placeholder.is_production_ready is False
    with pytest.raises(ASRProviderUnavailableError):
        whisper_placeholder.transcribe(_sample_payload())


@pytest.mark.unit
def test_whisper_provider_http_success_timeout_unavailable_and_malformed_response() -> None:
    def _ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/audio/transcriptions")
        assert request.headers.get("authorization") == "Bearer sk-real-live-test-key"
        return httpx.Response(
            200,
            json={
                "text": "Masukkan dua bakpia original dan tiga geplak",
                "language": "id",
                "duration": 2.4,
                "segments": [
                    {
                        "text": "Masukkan dua bakpia original dan tiga geplak",
                        "start": 0.0,
                        "end": 2.4,
                        "avg_logprob": -0.25,
                        "no_speech_prob": 0.02,
                    }
                ],
            },
        )

    ok_provider = WhisperASRProvider(
        api_base_url="https://api.example.com/v1",
        api_key="sk-real-live-test-key",
        model_name="whisper-large-v3",
        transport=httpx.MockTransport(_ok_handler),
    )
    assert ok_provider.is_production_ready is True
    result = ok_provider.transcribe(_sample_payload())
    assert result.transcript == "Masukkan dua bakpia original dan tiga geplak"
    assert result.language == "id"
    assert result.confidence is None  # Whisper does not emit calibrated confidence
    assert len(result.segments) == 1
    assert result.segments[0].avg_logprob == -0.25

    # Timeout -> 504 ASRTimeoutError
    def _timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    timeout_provider = WhisperASRProvider(
        api_base_url="https://api.example.com/v1",
        api_key="sk-real-live-test-key",
        transport=httpx.MockTransport(_timeout_handler),
    )
    with pytest.raises(ASRTimeoutError) as exc_to:
        timeout_provider.transcribe(_sample_payload())
    assert exc_to.value.status_code == 504

    # Upstream 503 -> ASRProviderUnavailableError
    unavail_provider = WhisperASRProvider(
        api_base_url="https://api.example.com/v1",
        api_key="sk-real-live-test-key",
        transport=httpx.MockTransport(lambda _r: httpx.Response(503, text="overloaded")),
    )
    with pytest.raises(ASRProviderUnavailableError) as exc_unavail:
        unavail_provider.transcribe(_sample_payload())
    assert exc_unavail.value.status_code == 503

    # Malformed non-JSON or missing "text" -> ASRTranscriptionError
    bad_json_provider = WhisperASRProvider(
        api_base_url="https://api.example.com/v1",
        api_key="sk-real-live-test-key",
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, text="<html>oops</html>")),
    )
    with pytest.raises(ASRTranscriptionError):
        bad_json_provider.transcribe(_sample_payload())

    missing_text_provider = WhisperASRProvider(
        api_base_url="https://api.example.com/v1",
        api_key="sk-real-live-test-key",
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"result": "wrong"})),
    )
    with pytest.raises(ASRTranscriptionError):
        missing_text_provider.transcribe(_sample_payload())
