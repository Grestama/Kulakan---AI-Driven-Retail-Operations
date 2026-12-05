"""Unit tests for Phase 7.2 AudioValidator, ephemeral file cleanup, and SpeechToTextService."""

import io
import math
import struct
import wave
from pathlib import Path

import pytest

from app.ai.exceptions import (
    ASRTimeoutError,
    AudioTooLargeError,
    EmptyAudioError,
    InvalidAudioError,
    UnsupportedAudioFormatError,
)
from app.ai.speech import AudioValidator, SpeechToTextService, ephemeral_audio_file
from app.core.config.settings import Settings
from app.integrations.speech_provider import MockASRProvider


def make_test_wav(
    *,
    duration_seconds: float = 1.0,
    sample_rate: int = 16000,
    channels: int = 1,
    silent: bool = False,
) -> bytes:
    """Generate a valid in-memory 16-bit PCM WAV file for deterministic tests."""
    frame_count = int(duration_seconds * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        if silent:
            wf.writeframes(bytes(frame_count * channels * 2))
        else:
            samples = bytearray()
            for i in range(frame_count):
                val = int(12000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
                packed = struct.pack("<h", val)
                samples.extend(packed * channels)
            wf.writeframes(bytes(samples))
    return buf.getvalue()


def _test_settings(**overrides: object) -> Settings:
    params: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "database_url": "sqlite:///:memory:",
        "secret_key": "phase7-speech-test-signing-key-with-entropy-32",
        "speech_provider": "mock",
        "voice_max_audio_bytes": 2 * 1024 * 1024,
        "voice_min_audio_duration_seconds": 0.2,
        "voice_max_audio_duration_seconds": 30.0,
    }
    params.update(overrides)
    return Settings(**params)


@pytest.mark.unit
def test_audio_validator_accepts_valid_containers_and_extracts_metadata() -> None:
    validator = AudioValidator(
        max_bytes=1024 * 1024,
        min_duration_seconds=0.2,
        max_duration_seconds=30.0,
        supported_formats=["wav", "mp3", "ogg", "webm", "m4a", "flac"],
    )

    wav_bytes = make_test_wav(duration_seconds=1.2, sample_rate=16000)
    res_wav = validator.validate_bytes(
        wav_bytes,
        filename="../../unsafe/path/kasir_01.wav",
        declared_mime_type="application/octet-stream",  # MIME mismatch ignored in favor of bytes
    )
    assert res_wav.metadata.detected_format == "wav"
    assert res_wav.metadata.canonical_mime_type == "audio/wav"
    assert res_wav.metadata.filename == "kasir_01.wav"
    assert res_wav.metadata.duration_seconds == pytest.approx(1.2, abs=0.02)
    assert res_wav.metadata.sample_rate_hz == 16000
    assert res_wav.metadata.channels == 1

    # Valid OGG Opus header
    ogg_bytes = b"OggS\x00\x02" + bytes(20) + b"\x01\x13OpusHead" + bytes(32)
    assert validator.validate_bytes(ogg_bytes).metadata.detected_format == "ogg"

    # Valid WebM EBML header
    webm_bytes = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm" + bytes(32)
    assert validator.validate_bytes(webm_bytes).metadata.detected_format == "webm"

    # Valid M4A ftyp header
    m4a_bytes = (20).to_bytes(4, "big") + b"ftypM4A \x00\x00\x00\x00M4A " + bytes(32)
    assert validator.validate_bytes(m4a_bytes).metadata.detected_format == "m4a"

    # Valid MP3 MPEG-1 Layer III frame sync (0xFF 0xFB 0x90 0x00)
    mp3_bytes = b"\xff\xfb\x90\x00" + bytes(64)
    assert validator.validate_bytes(mp3_bytes).metadata.detected_format == "mp3"


@pytest.mark.unit
def test_audio_validator_rejects_empty_spoofed_corrupt_oversized_and_bad_duration() -> None:
    validator = AudioValidator(
        max_bytes=50_000,
        min_duration_seconds=0.2,
        max_duration_seconds=2.0,
        supported_formats=["wav", "mp3"],
    )

    # Empty bytes -> 422 EmptyAudioError
    with pytest.raises(EmptyAudioError):
        validator.validate_bytes(b"")

    # Silent WAV (all zero PCM samples) -> 422 EmptyAudioError
    with pytest.raises(EmptyAudioError):
        validator.validate_bytes(make_test_wav(duration_seconds=0.5, silent=True))

    # MIME spoofing (PNG / plain text claiming audio/wav) -> 415 UnsupportedAudioFormatError
    with pytest.raises(UnsupportedAudioFormatError):
        validator.validate_bytes(
            b"\x89PNG\r\n\x1a\n" + bytes(64),
            filename="fake.wav",
            declared_mime_type="audio/wav",
        )
    with pytest.raises(UnsupportedAudioFormatError):
        validator.validate_bytes(
            b"this is not audio at all",
            filename="fake.mp3",
            declared_mime_type="audio/mpeg",
        )

    # Unsupported allowed format (valid WebM when only wav/mp3 allowed) -> 415
    webm_bytes = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm" + bytes(32)
    with pytest.raises(UnsupportedAudioFormatError):
        validator.validate_bytes(webm_bytes)

    # Corrupted / truncated WAV -> 422 InvalidAudioError
    good_wav = make_test_wav(duration_seconds=0.5)
    with pytest.raises(InvalidAudioError):
        validator.validate_bytes(good_wav[:100])

    # Duration too short (< 0.2s) -> 422 InvalidAudioError
    with pytest.raises(InvalidAudioError):
        validator.validate_bytes(make_test_wav(duration_seconds=0.05))

    # Duration too long (> 2.0s) -> 422 InvalidAudioError (using 8kHz mono so < 50KB)
    with pytest.raises(InvalidAudioError):
        validator.validate_bytes(make_test_wav(duration_seconds=2.5, sample_rate=8000))

    # Oversized stream (> 50KB) -> 413 AudioTooLargeError
    huge_stream = io.BytesIO(make_test_wav(duration_seconds=2.0, sample_rate=16000))
    with pytest.raises(AudioTooLargeError) as exc_big:
        validator.validate_stream(huge_stream, filename="big.wav")
    assert exc_big.value.status_code == 413


@pytest.mark.unit
def test_ephemeral_audio_file_cleans_up_on_success_and_exception() -> None:
    captured_ok: Path | None = None
    with ephemeral_audio_file(b"RIFFtest", file_extension="wav") as tmp_path:
        captured_ok = tmp_path
        assert tmp_path.exists()
        assert tmp_path.read_bytes() == b"RIFFtest"
    assert captured_ok is not None and not captured_ok.exists()

    captured_err: Path | None = None
    with (
        pytest.raises(RuntimeError, match="boom"),
        ephemeral_audio_file(b"RIFFerr", file_extension="wav") as tmp_path,
    ):
        captured_err = tmp_path
        assert tmp_path.exists()
        raise RuntimeError("boom")
    assert captured_err is not None and not captured_err.exists()


@pytest.mark.unit
def test_speech_to_text_service_transcribes_and_propagates_asr_errors() -> None:
    settings = _test_settings()
    provider = MockASRProvider(
        default_transcript="Masukkan dua bakpia original, satu bakpia cokelat, sama tiga geplak."
    )
    stt = SpeechToTextService(settings, asr_provider=provider)
    wav_bytes = make_test_wav(duration_seconds=1.0)

    out = stt.transcribe_stream(io.BytesIO(wav_bytes), filename="pesanan.wav")
    assert out.transcript == "Masukkan dua bakpia original, satu bakpia cokelat, sama tiga geplak."
    assert out.language == "id"
    assert out.raw_audio_retained is False
    assert out.confidence is None

    failing_stt = SpeechToTextService(
        settings,
        asr_provider=MockASRProvider(simulate_error=ASRTimeoutError("timeout")),
    )
    with pytest.raises(ASRTimeoutError):
        failing_stt.transcribe_bytes(wav_bytes, filename="pesanan.wav")
