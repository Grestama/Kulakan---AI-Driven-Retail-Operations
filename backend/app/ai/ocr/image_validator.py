"""Strict binary receipt image validator (magic signature, MIME, size, decode & bomb guard)."""

import io
import os
import re
from typing import BinaryIO

from PIL import Image, ImageFile, UnidentifiedImageError

from app.ai.ocr.schemas import ValidatedImagePayload
from app.core.config.settings import Settings
from app.integrations.object_storage.base import compute_sha256
from app.modules.ocr.exceptions import (
    CorruptedImageError,
    ImageTooLargeError,
    UnsupportedImageFormatError,
)

ImageFile.LOAD_TRUNCATED_IMAGES = False

_EXIF_ORIENTATION_TAG = 274
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")

_FORMAT_TO_MIME: dict[str, tuple[str, str]] = {
    "jpeg": ("image/jpeg", "jpg"),
    "png": ("image/png", "png"),
    "webp": ("image/webp", "webp"),
}

_DECLARED_MIME_ALIASES: dict[str, str] = {
    "image/jpeg": "jpeg",
    "image/jpg": "jpeg",
    "image/pjpeg": "jpeg",
    "image/png": "png",
    "image/webp": "webp",
}


def detect_image_format_from_magic(header: bytes) -> str | None:
    """Detect canonical image format strictly from binary magic bytes, never filename extension."""
    if len(header) >= 3 and header[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if len(header) >= 8 and header[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp"
    return None


def sanitize_original_filename(filename: str | None, fallback_ext: str) -> str:
    """Strip path segments and unsafe characters from user-supplied upload filenames."""
    if not filename:
        return f"receipt.{fallback_ext}"
    base = os.path.basename(filename.replace("\\", "/")).strip()
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip(". ")
    if not cleaned:
        return f"receipt.{fallback_ext}"
    return cleaned[:200]


class ReceiptImageValidator:
    """Validates uploaded receipt images against corruption, spoofing, size & pixel bombs."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def validate_stream(
        self,
        stream: BinaryIO,
        *,
        filename: str | None = None,
        declared_mime_type: str | None = None,
    ) -> ValidatedImagePayload:
        """Read bounded stream bytes and execute full binary/image integrity validation."""
        max_bytes = self._settings.ocr_max_image_bytes
        raw = stream.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ImageTooLargeError(
                f"Ukuran file gambar melebihi batas maksimal ({max_bytes // (1024 * 1024)} MB)."
            )
        return self.validate_bytes(
            raw,
            filename=filename,
            declared_mime_type=declared_mime_type,
        )

    def validate_bytes(
        self,
        data: bytes,
        *,
        filename: str | None = None,
        declared_mime_type: str | None = None,
    ) -> ValidatedImagePayload:
        """Validate raw bytes: non-empty, magic bytes, MIME match, size, dimensions & decode."""
        if not data:
            raise CorruptedImageError("File gambar kosong. Unggah foto nota yang valid.")

        max_bytes = self._settings.ocr_max_image_bytes
        if len(data) > max_bytes:
            raise ImageTooLargeError(
                f"Ukuran file gambar melebihi batas maksimal ({max_bytes // (1024 * 1024)} MB)."
            )

        # Reject PDFs explicitly with clear message (PRD Phase 10 targets receipt images)
        if data[:5] == b"%PDF-":
            raise UnsupportedImageFormatError(
                "Format PDF belum didukung pada pemindaian nota. "
                "Unggah gambar dalam format JPEG, PNG, atau WEBP."
            )

        detected_format = detect_image_format_from_magic(data[:16])
        if detected_format is None:
            raise UnsupportedImageFormatError(
                "Format file tidak dikenali atau tidak didukung. "
                "Gunakan gambar nota asli berformat JPEG, PNG, atau WEBP."
            )

        if detected_format not in self._settings.ocr_supported_formats:
            raise UnsupportedImageFormatError(
                f"Format gambar '{detected_format}' tidak diaktifkan pada konfigurasi server."
            )

        # Cross-check declared MIME type when provided (reject spoofing e.g. image/png vs JPEG)
        if declared_mime_type:
            norm_mime = declared_mime_type.split(";", 1)[0].strip().lower()
            if norm_mime and norm_mime != "application/octet-stream":
                expected_from_mime = _DECLARED_MIME_ALIASES.get(norm_mime)
                if expected_from_mime is None or expected_from_mime != detected_format:
                    raise UnsupportedImageFormatError(
                        f"MIME type '{norm_mime}' tidak sesuai dengan isi biner file "
                        f"('{detected_format}')."
                    )

        # Protect against decompression bombs before decoding
        prev_max_pixels = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = self._settings.ocr_max_image_pixels
        exif_orientation: int | None = None
        try:
            with Image.open(io.BytesIO(data)) as img:
                pil_format = (img.format or "").strip().lower()
                if pil_format == "jpg":
                    pil_format = "jpeg"
                if pil_format != detected_format:
                    raise CorruptedImageError(
                        "Header file tidak konsisten saat didekode sebagai gambar."
                    )

                width, height = img.size
                if width <= 0 or height <= 0:
                    raise CorruptedImageError("Dimensi gambar tidak valid.")
                if (
                    width > self._settings.ocr_max_image_width
                    or height > self._settings.ocr_max_image_height
                    or (width * height) > self._settings.ocr_max_image_pixels
                ):
                    raise ImageTooLargeError(
                        f"Resolusi gambar ({width}x{height}) melebihi batas maksimum yang "
                        "diizinkan."
                    )
                if (
                    width < self._settings.ocr_min_image_width
                    or height < self._settings.ocr_min_image_height
                ):
                    raise CorruptedImageError(
                        f"Resolusi gambar terlalu kecil ({width}x{height}px; minimum "
                        f"{self._settings.ocr_min_image_width}x"
                        f"{self._settings.ocr_min_image_height}px). Ambil foto nota lebih dekat."
                    )

                try:
                    exif = img.getexif()
                    raw_orient = exif.get(_EXIF_ORIENTATION_TAG) if exif else None
                    if isinstance(raw_orient, int) and 1 <= raw_orient <= 8:
                        exif_orientation = raw_orient
                except Exception:
                    exif_orientation = None

                # Force full pixel decode to catch truncated or corrupted payloads
                img.convert("RGB").load()
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise ImageTooLargeError(
                "Gambar ditolak karena jumlah piksel melebihi batas keamanan server."
            ) from exc
        except (UnsupportedImageFormatError, ImageTooLargeError, CorruptedImageError):
            raise
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise CorruptedImageError(
                "File gambar rusak atau tidak dapat didekode. Ambil ulang foto nota."
            ) from exc
        finally:
            Image.MAX_IMAGE_PIXELS = prev_max_pixels

        mime_type, ext = _FORMAT_TO_MIME[detected_format]
        return ValidatedImagePayload(
            data=data,
            detected_format=detected_format,
            mime_type=mime_type,
            extension=ext,
            size_bytes=len(data),
            width=width,
            height=height,
            sha256_checksum=compute_sha256(data),
            exif_orientation=exif_orientation,
            sanitized_filename=sanitize_original_filename(filename, ext),
        )
