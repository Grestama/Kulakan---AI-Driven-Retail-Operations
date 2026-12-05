"""Content-based audio validation and privacy-safe ephemeral file lifecycle."""

import hashlib
import io
import os
import re
import struct
import tempfile
import wave
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import BinaryIO

from app.ai.exceptions import (
    AudioTooLargeError,
    EmptyAudioError,
    InvalidAudioError,
    UnsupportedAudioFormatError,
)
from app.ai.speech.schemas import AudioMetadata, ValidatedAudio

_CANONICAL_MIME_BY_FORMAT: dict[str, str] = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "ogg": "audio/ogg",
    "webm": "audio/webm",
    "m4a": "audio/mp4",
    "flac": "audio/flac",
}

_MP4_AUDIO_BRANDS = frozenset(
    {b"M4A ", b"M4B ", b"mp41", b"mp42", b"isom", b"iso2", b"dash", b"qt  "}
)
_OGG_CODEC_SIGNATURES = (b"OpusHead", b"\x01vorbis", b"\x7fFLAC", b"Speex   ")
_SAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
_READ_CHUNK_BYTES = 64 * 1024


def sanitize_audio_filename(raw_filename: str | None, detected_format: str) -> str:
    """Return a path-safe filename normalized to the detected container extension."""
    base = Path(raw_filename or "").name.strip()
    cleaned = _SAFE_FILENAME_CHARS.sub("_", base).strip("._")
    if not cleaned:
        return f"voice_input.{detected_format}"
    stem = Path(cleaned).stem[:80] or "voice_input"
    return f"{stem}.{detected_format}"


def read_bounded_bytes(stream: BinaryIO, *, max_bytes: int) -> bytes:
    """Read an upload stream in chunks and reject oversized payloads before full buffering."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = stream.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AudioTooLargeError(
                f"Ukuran file audio melebihi batas maksimum ({max_bytes // (1024 * 1024)} MB). "
                "Silakan rekam pesan yang lebih singkat atau gunakan input manual.",
                details={"max_bytes": max_bytes},
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _is_valid_mpeg_frame_header(data: bytes, offset: int) -> bool:
    if offset + 4 > len(data):
        return False
    b0, b1, b2 = data[offset], data[offset + 1], data[offset + 2]
    if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
        return False
    mpeg_version = (b1 >> 3) & 0x03
    layer = (b1 >> 1) & 0x03
    bitrate_idx = (b2 >> 4) & 0x0F
    sample_rate_idx = (b2 >> 2) & 0x03
    return mpeg_version != 1 and layer != 0 and bitrate_idx not in {0, 15} and sample_rate_idx != 3


def _inspect_wav(data: bytes) -> tuple[float, int, int]:
    """Validate WAV container structure, PCM data completeness, and compute exact duration."""
    try:
        with wave.open(io.BytesIO(data), "rb") as wf:
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            sample_rate = wf.getframerate()
            frame_count = wf.getnframes()
            if (
                channels < 1
                or channels > 8
                or sample_rate < 8000
                or sample_width not in {1, 2, 3, 4}
            ):
                raise InvalidAudioError(
                    "Parameter audio WAV tidak valid. "
                    "Silakan rekam ulang atau gunakan input manual."
                )
            if frame_count <= 0:
                raise EmptyAudioError(
                    "Rekaman audio kosong (tidak memiliki data suara). Silakan rekam ulang."
                )
            raw_frames = wf.readframes(frame_count)
    except (wave.Error, EOFError, struct.error) as exc:
        raise InvalidAudioError(
            "File audio WAV rusak atau tidak lengkap. "
            "Silakan rekam ulang atau gunakan input manual."
        ) from exc

    expected_bytes = frame_count * channels * sample_width
    if len(raw_frames) < expected_bytes:
        raise InvalidAudioError(
            "Data audio WAV terpotong atau rusak. Silakan rekam ulang atau gunakan input manual."
        )
    if sample_width in {2, 3, 4} and raw_frames == bytes(len(raw_frames)):
        raise EmptyAudioError(
            "Rekaman audio hanya berisi hening tanpa suara. Silakan ulangi rekaman."
        )

    duration_seconds = round(frame_count / float(sample_rate), 3)
    return duration_seconds, sample_rate, channels


def _inspect_flac(data: bytes) -> tuple[float | None, int | None, int | None]:
    """Parse FLAC STREAMINFO header to verify structural integrity and extract duration."""
    if len(data) < 42:
        raise InvalidAudioError("File audio FLAC terpotong atau rusak.")
    block_header = data[4]
    block_type = block_header & 0x7F
    block_len = int.from_bytes(data[5:8], "big")
    if block_type != 0 or block_len != 34:
        raise InvalidAudioError("Header STREAMINFO FLAC tidak valid atau rusak.")
    # Bytes 18..25 inside STREAMINFO (file offsets 22..29) pack sample rate, channels, bps, samples
    packed = int.from_bytes(data[18:26], "big")
    sample_rate = (packed >> 44) & 0xFFFFF
    channels = ((packed >> 41) & 0x07) + 1
    total_samples = packed & 0xFFFFFFFFF
    if sample_rate < 8000:
        raise InvalidAudioError("Sample rate audio FLAC tidak valid.")
    if total_samples == 0:
        raise EmptyAudioError("File audio FLAC tidak memiliki sampel suara.")
    duration_seconds = round(total_samples / float(sample_rate), 3)
    return duration_seconds, sample_rate, channels


def _inspect_ogg(data: bytes) -> tuple[float | None, int | None, int | None]:
    if len(data) < 36 or data[4] != 0:
        raise InvalidAudioError("Header container OGG tidak valid atau rusak.")
    page_segments = data[26]
    header_end = 27 + page_segments
    if header_end >= len(data):
        raise InvalidAudioError("Struktur halaman OGG terpotong atau rusak.")
    segment_window = data[header_end : header_end + 64]
    if not any(sig in segment_window for sig in _OGG_CODEC_SIGNATURES):
        raise InvalidAudioError(
            "File OGG tidak mengandung codec audio yang didukung (Opus/Vorbis)."
        )
    return None, None, None


def _inspect_webm(data: bytes) -> tuple[float | None, int | None, int | None]:
    if len(data) < 32:
        raise InvalidAudioError("File audio WebM terpotong atau rusak.")
    header_window = data[:128].lower()
    if b"webm" not in header_window and b"matroska" not in header_window:
        raise InvalidAudioError("Header EBML WebM tidak valid atau rusak.")
    return None, None, None


def _inspect_m4a(data: bytes) -> tuple[float | None, int | None, int | None]:
    if len(data) < 16:
        raise InvalidAudioError("File audio M4A/MP4 terpotong atau rusak.")
    box_size = int.from_bytes(data[0:4], "big")
    if box_size < 16 or box_size > len(data):
        raise InvalidAudioError("Header box ftyp M4A/MP4 tidak valid atau terpotong.")
    major_brand = data[8:12]
    compat_brands = [data[i : i + 4] for i in range(16, min(box_size, len(data)), 4)]
    all_brands = {major_brand, *compat_brands}
    if not (all_brands & _MP4_AUDIO_BRANDS):
        raise UnsupportedAudioFormatError(
            "Format container MP4 tidak didukung sebagai audio. "
            "Gunakan WAV, MP3, OGG, WebM, atau M4A."
        )
    return None, None, None


def _inspect_mp3(data: bytes) -> tuple[float | None, int | None, int | None]:
    offset = 0
    if data.startswith(b"ID3"):
        if len(data) < 10:
            raise InvalidAudioError("Header ID3 pada file MP3 terpotong.")
        size_bytes = data[6:10]
        if any(b & 0x80 for b in size_bytes):
            raise InvalidAudioError("Ukuran header ID3 pada file MP3 rusak.")
        tag_size = (
            (size_bytes[0] << 21) | (size_bytes[1] << 14) | (size_bytes[2] << 7) | size_bytes[3]
        )
        offset = 10 + tag_size
        if offset + 4 > len(data):
            raise InvalidAudioError("File MP3 hanya berisi tag ID3 tanpa frame audio.")

    # Scan up to 1024 bytes past ID3 for valid MPEG audio frame sync
    search_end = min(len(data) - 4, offset + 1024)
    found_frame = any(
        _is_valid_mpeg_frame_header(data, pos) for pos in range(offset, search_end + 1)
    )
    if not found_frame:
        raise InvalidAudioError("Frame audio MP3 rusak atau tidak valid.")
    return None, None, None


def _detect_format_from_bytes(data: bytes) -> str | None:
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data.startswith(b"fLaC"):
        return "flac"
    if data.startswith(b"OggS"):
        return "ogg"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "m4a"
    if data.startswith(b"ID3") or _is_valid_mpeg_frame_header(data, 0):
        return "mp3"
    return None


class AudioValidator:
    """Validates uploaded audio content strictly by bytes, structure, size, and duration."""

    def __init__(
        self,
        *,
        max_bytes: int,
        min_duration_seconds: float,
        max_duration_seconds: float,
        supported_formats: list[str],
    ) -> None:
        self._max_bytes = max_bytes
        self._min_duration_seconds = min_duration_seconds
        self._max_duration_seconds = max_duration_seconds
        self._supported_formats = frozenset(fmt.lower().lstrip(".") for fmt in supported_formats)

    def validate_bytes(
        self,
        audio_bytes: bytes,
        *,
        filename: str | None = None,
        declared_mime_type: str | None = None,
    ) -> ValidatedAudio:
        """Validate raw audio bytes without trusting client-supplied MIME headers."""
        size_bytes = len(audio_bytes)
        if size_bytes == 0:
            raise EmptyAudioError(
                "File audio kosong. Silakan rekam suara pesanan atau gunakan input manual."
            )
        if size_bytes > self._max_bytes:
            raise AudioTooLargeError(
                f"Ukuran file audio melebihi batas maksimum ({self._max_bytes} byte). "
                "Silakan rekam pesan yang lebih singkat.",
                details={"max_bytes": self._max_bytes, "actual_bytes": size_bytes},
            )

        detected_format = _detect_format_from_bytes(audio_bytes)
        if detected_format is None:
            # Handle truncated RIFF/WAV headers explicitly as corrupted audio rather than unknown.
            if audio_bytes.startswith(b"RIFF"):
                raise InvalidAudioError("Header file audio WAV rusak atau tidak lengkap.")
            raise UnsupportedAudioFormatError(
                "Format file tidak didukung atau bukan file audio yang valid. "
                f"Format didukung: {', '.join(sorted(self._supported_formats))}.",
                details={"supported_formats": sorted(self._supported_formats)},
            )

        if detected_format not in self._supported_formats:
            raise UnsupportedAudioFormatError(
                f"Format audio '{detected_format}' tidak diaktifkan. "
                f"Format didukung: {', '.join(sorted(self._supported_formats))}.",
                details={
                    "detected_format": detected_format,
                    "supported_formats": sorted(self._supported_formats),
                },
            )

        inspectors = {
            "wav": _inspect_wav,
            "flac": _inspect_flac,
            "ogg": _inspect_ogg,
            "webm": _inspect_webm,
            "m4a": _inspect_m4a,
            "mp3": _inspect_mp3,
        }
        duration_seconds, sample_rate_hz, channels = inspectors[detected_format](audio_bytes)

        if duration_seconds is not None:
            if duration_seconds < self._min_duration_seconds:
                raise InvalidAudioError(
                    "Durasi rekaman suara terlalu singkat. Silakan ulangi ucapan dengan jelas.",
                    details={
                        "duration_seconds": duration_seconds,
                        "min_duration_seconds": self._min_duration_seconds,
                    },
                )
            if duration_seconds > self._max_duration_seconds:
                raise InvalidAudioError(
                    "Durasi rekaman suara melebihi batas maksimum "
                    f"({self._max_duration_seconds:.0f} detik). "
                    "Silakan bagi pesanan menjadi rekaman yang lebih singkat.",
                    details={
                        "duration_seconds": duration_seconds,
                        "max_duration_seconds": self._max_duration_seconds,
                    },
                )

        safe_name = sanitize_audio_filename(filename, detected_format)
        sha_prefix = hashlib.sha256(audio_bytes).hexdigest()[:12]
        metadata = AudioMetadata(
            filename=safe_name,
            detected_format=detected_format,
            canonical_mime_type=_CANONICAL_MIME_BY_FORMAT[detected_format],
            declared_mime_type=declared_mime_type,
            size_bytes=size_bytes,
            duration_seconds=duration_seconds,
            sample_rate_hz=sample_rate_hz,
            channels=channels,
            sha256_prefix=sha_prefix,
        )
        return ValidatedAudio(audio_bytes=audio_bytes, metadata=metadata)

    def validate_stream(
        self,
        stream: BinaryIO,
        *,
        filename: str | None = None,
        declared_mime_type: str | None = None,
    ) -> ValidatedAudio:
        """Read a binary stream safely with bounded memory and validate its audio content."""
        raw_bytes = read_bounded_bytes(stream, max_bytes=self._max_bytes)
        return self.validate_bytes(
            raw_bytes,
            filename=filename,
            declared_mime_type=declared_mime_type,
        )


@contextmanager
def ephemeral_audio_file(audio_bytes: bytes, *, file_extension: str) -> Iterator[Path]:
    """Write audio to a collision-free temporary file and guarantee deletion on exit/error."""
    clean_ext = re.sub(r"[^a-z0-9]", "", file_extension.lower()) or "bin"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix="kulakan_voice_",
            suffix=f".{clean_ext}",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(audio_bytes)
            handle.flush()
        yield tmp_path
    finally:
        if tmp_path is not None and tmp_path.exists():
            with suppress(OSError):
                os.unlink(tmp_path)
