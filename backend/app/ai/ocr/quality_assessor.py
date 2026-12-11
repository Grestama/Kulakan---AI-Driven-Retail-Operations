"""Computer Vision Image Quality Assessment (blur, lighting, orientation, completeness)."""

from __future__ import annotations

import io
from typing import Any

from PIL import Image, ImageStat

try:
    import cv2
    import numpy as np

    _HAS_OPENCV = True
except ImportError:  # pragma: no cover - lightweight serverless runtime (e.g. Vercel)
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    _HAS_OPENCV = False

from app.ai.ocr.schemas import ImageQualityIssue, ImageQualityReport
from app.modules.ocr.enums import ImageQualityStatus
from app.modules.ocr.exceptions import CorruptedImageError


def decode_bytes_to_bgr(data: bytes) -> Any:
    """Decode validated image bytes into an OpenCV BGR ndarray cleanly."""
    if not _HAS_OPENCV:
        raise CorruptedImageError("OpenCV tidak tersedia pada runtime serverless ini.")
    buf = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        raise CorruptedImageError("Gambar tidak dapat didekode oleh mesin pemrosesan citra.")
    return image


def estimate_skew_degrees(gray: np.ndarray) -> float:
    """Estimate document text skew angle in degrees using foreground dark-pixel orientation."""
    # Invert adaptive threshold so dark text/ink becomes white foreground
    binary = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        21,
        10,
    )
    # Use morphological closing along horizontal kernel to merge lines before measuring skew
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 3))
    closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    angles: list[float] = []
    min_area = max(60.0, (gray.shape[0] * gray.shape[1]) * 0.0005)
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area:
            continue
        rect = cv2.minAreaRect(cnt)
        (_, _), (rw, rh), angle = rect
        if max(rw, rh) < 20 or min(rw, rh) == 0:
            continue
        aspect = max(rw, rh) / min(rw, rh)
        if aspect < 1.8:
            continue
        # Normalize OpenCV minAreaRect angle to [-45, +45]
        if rw < rh:
            angle = angle - 90.0
        while angle < -45.0:
            angle += 90.0
        while angle > 45.0:
            angle -= 90.0
        angles.append(float(angle))

    if not angles:
        return 0.0
    return round(float(np.median(angles)), 2)


def detect_clipped_edges(gray: np.ndarray) -> list[str]:
    """Detect whether dense receipt text/ink is clipped right against image boundaries."""
    h, w = gray.shape
    if h < 40 or w < 40:
        return []

    # Binarize dark ink pixels relative to local neighborhood / Otsu
    _, dark_mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    interior = dark_mask[10 : h - 10, 10 : w - 10]
    interior_ratio = float(np.mean(interior > 0)) if interior.size else 0.0

    # If image is uniformly dark or blank (no distinct ink), do not misclassify as cropped
    if interior_ratio < 0.005 or interior_ratio > 0.65:
        return []

    margin = max(3, min(8, min(h, w) // 50))
    edges = {
        "top": dark_mask[:margin, :],
        "bottom": dark_mask[h - margin :, :],
        "left": dark_mask[:, :margin],
        "right": dark_mask[:, w - margin :],
    }

    clipped: list[str] = []
    for name, strip in edges.items():
        edge_ratio = float(np.mean(strip > 0))
        # Solid dark table background / margin (> 0.80 coverage with almost zero stroke
        # transitions) must NOT trigger a false-positive DOCUMENT_CROPPED block.
        if not (0.22 < edge_ratio <= 0.80):
            continue
        if name in {"top", "bottom"}:
            transitions = (
                float(np.mean(strip[:, 1:] != strip[:, :-1])) if strip.shape[1] > 1 else 0.0
            )
        else:
            transitions = (
                float(np.mean(strip[1:, :] != strip[:-1, :])) if strip.shape[0] > 1 else 0.0
            )
        if transitions >= 0.03:
            clipped.append(name)
    return clipped


class ImageQualityAssessor:
    """Evaluates receipt readability (blur, lighting, orientation, cropping) per PRD FR-019."""

    def __init__(
        self,
        *,
        blur_unreadable_threshold: float = 25.0,
        blur_warning_threshold: float = 75.0,
        dark_unreadable_threshold: float = 45.0,
        dark_warning_threshold: float = 75.0,
        bright_unreadable_threshold: float = 242.0,
        low_contrast_threshold: float = 12.0,
        rotation_warning_degrees: float = 8.0,
    ) -> None:
        self._blur_unreadable = blur_unreadable_threshold
        self._blur_warning = blur_warning_threshold
        self._dark_unreadable = dark_unreadable_threshold
        self._dark_warning = dark_warning_threshold
        self._bright_unreadable = bright_unreadable_threshold
        self._low_contrast = low_contrast_threshold
        self._rotation_warning = rotation_warning_degrees

    def assess_bytes(
        self,
        data: bytes,
        *,
        exif_orientation: int | None = None,
    ) -> ImageQualityReport:
        """Analyze raw image bytes and return structured heuristic quality report."""
        if not _HAS_OPENCV:
            return self._assess_bytes_pillow(data, exif_orientation=exif_orientation)
        bgr = decode_bytes_to_bgr(data)
        return self.assess_bgr(bgr, exif_orientation=exif_orientation)

    def _assess_bytes_pillow(
        self,
        data: bytes,
        *,
        exif_orientation: int | None = None,
    ) -> ImageQualityReport:
        """Lightweight Pillow-only quality assessment fallback when OpenCV is absent."""
        try:
            with Image.open(io.BytesIO(data)) as img:
                orig_w, orig_h = img.size
                gray_img = img.convert("L")
                stat = ImageStat.Stat(gray_img)
                mean_brightness = round(float(stat.mean[0]), 2)
                contrast_std = round(float(stat.stddev[0]), 2)
        except Exception as exc:
            raise CorruptedImageError(
                "Gambar tidak dapat didekode oleh mesin pemrosesan citra."
            ) from exc

        issues: list[ImageQualityIssue] = []
        if mean_brightness < self._dark_unreadable:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_UNDEREXPOSED",
                    severity="blocking",
                    message=(
                        "Gambar nota terlalu gelap sehingga teks tidak dapat dibaca dengan andal."
                    ),
                    recommended_action="Foto ulang nota di tempat yang lebih terang.",
                )
            )
        elif mean_brightness > self._bright_unreadable:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_OVEREXPOSED",
                    severity="blocking",
                    message="Gambar terlalu terang/silau sehingga teks nota menghilang.",
                    recommended_action="Hindari pantulan lampu langsung dan ambil ulang foto nota.",
                )
            )
        elif contrast_std < self._low_contrast:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_LOW_CONTRAST",
                    severity="blocking",
                    message="Kontras gambar terlalu rendah; teks sulit dibedakan dari latar.",
                    recommended_action="Letakkan nota di permukaan datar dan foto ulang.",
                )
            )
        if exif_orientation in {3, 6, 8}:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_ROTATED",
                    severity="warning",
                    message="Orientasi nota terputar; sistem akan menyesuaikan otomatis.",
                    recommended_action="Foto nota tegak lurus bila hasil kurang rapi.",
                )
            )
        if min(orig_w, orig_h) < 400:
            issues.append(
                ImageQualityIssue(
                    code="LOW_RESOLUTION",
                    severity="warning",
                    message=f"Resolusi gambar relatif rendah ({orig_w}x{orig_h}px).",
                    recommended_action="Gunakan resolusi lebih tinggi bila teks kecil tidak jelas.",
                )
            )

        has_blocking = any(issue.severity == "blocking" for issue in issues)
        status = (
            ImageQualityStatus.UNREADABLE
            if has_blocking
            else (ImageQualityStatus.WARNING if issues else ImageQualityStatus.ACCEPTABLE)
        )
        return ImageQualityReport(
            status=status,
            blur_score=100.0,
            mean_brightness=mean_brightness,
            contrast_std=contrast_std,
            estimated_skew_degrees=0.0,
            border_clip_edges=[],
            exif_orientation=exif_orientation,
            width=orig_w,
            height=orig_h,
            issues=issues,
            metrics_are_heuristic=True,
        )

    def assess_bgr(
        self,
        bgr: np.ndarray,
        *,
        exif_orientation: int | None = None,
    ) -> ImageQualityReport:
        """Analyze an OpenCV BGR image array for blur, lighting, skew, and edge clipping."""
        orig_h, orig_w = bgr.shape[:2]
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

        # Normalize working scale so Laplacian variance is consistent across camera megapixels
        max_dim = max(orig_h, orig_w)
        if max_dim > 1200:
            scale = 1200.0 / max_dim
            work_gray = cv2.resize(
                gray,
                (max(1, int(orig_w * scale)), max(1, int(orig_h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            work_gray = gray

        blur_score = round(float(cv2.Laplacian(work_gray, cv2.CV_64F).var()), 2)
        mean_brightness = round(float(np.mean(work_gray)), 2)
        contrast_std = round(float(np.std(work_gray)), 2)
        skew_degrees = estimate_skew_degrees(work_gray)
        clipped_edges = detect_clipped_edges(work_gray)

        issues: list[ImageQualityIssue] = []

        # 1. Lighting checks (underexposed / overexposed / flat contrast)
        if mean_brightness < self._dark_unreadable:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_UNDEREXPOSED",
                    severity="blocking",
                    message=(
                        "Gambar nota terlalu gelap sehingga teks tidak dapat dibaca dengan andal."
                    ),
                    recommended_action=(
                        "Ambil ulang foto di area yang cukup cahaya atau aktifkan lampu kilat."
                    ),
                )
            )
        elif mean_brightness < self._dark_warning:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_DIM_LIGHTING",
                    severity="warning",
                    message="Pencahayaan gambar nota kurang terang.",
                    recommended_action=(
                        "Periksa hasil ekstraksi dengan teliti atau foto ulang dengan "
                        "cahaya lebih terang."
                    ),
                )
            )

        if mean_brightness > self._bright_unreadable and contrast_std < 18.0:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_OVEREXPOSED",
                    severity="blocking",
                    message="Gambar terlalu terang/silau sehingga teks nota menghilang.",
                    recommended_action="Hindari pantulan lampu langsung dan ambil ulang foto nota.",
                )
            )
        elif contrast_std < self._low_contrast:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_LOW_CONTRAST",
                    severity="blocking",
                    message=(
                        "Kontras gambar terlalu rendah; teks tidak dapat dibedakan dari "
                        "latar belakang."
                    ),
                    recommended_action=(
                        "Letakkan nota di atas permukaan datar dengan pencahayaan merata "
                        "lalu foto ulang."
                    ),
                )
            )

        # 2. Blur / sharpness check
        if blur_score < self._blur_unreadable:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_TOO_BLURRY",
                    severity="blocking",
                    message="Gambar nota terlalu buram untuk ekstraksi OCR yang akurat.",
                    recommended_action=(
                        "Tahan kamera tetap stabil hingga fokus tajam lalu ambil ulang foto."
                    ),
                )
            )
        elif blur_score < self._blur_warning:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_SLIGHTLY_BLURRY",
                    severity="warning",
                    message="Ketajaman gambar nota kurang optimal (agak buram).",
                    recommended_action="Hasil OCR mungkin memerlukan koreksi manual lebih teliti.",
                )
            )

        # 3. Orientation / skew check
        if exif_orientation in {3, 6, 8} or abs(skew_degrees) >= self._rotation_warning:
            issues.append(
                ImageQualityIssue(
                    code="IMAGE_ROTATED",
                    severity="warning",
                    message=(
                        f"Orientasi nota miring/terputar (estimasi kemiringan {skew_degrees}°). "
                        "Sistem akan mencoba koreksi orientasi otomatis."
                    ),
                    recommended_action=(
                        "Jika hasil ekstraksi kurang rapi, foto ulang nota dalam posisi "
                        "tegak lurus."
                    ),
                )
            )

        # 4. Document completeness / cropping check
        if len(clipped_edges) >= 3:
            issues.append(
                ImageQualityIssue(
                    code="DOCUMENT_CROPPED",
                    severity="blocking",
                    message=(
                        f"Bagian nota tampak terpotong pada sisi ({', '.join(clipped_edges)})."
                    ),
                    recommended_action=(
                        "Jauhkan kamera sedikit agar seluruh tepi nota masuk ke dalam bingkai."
                    ),
                )
            )
        elif clipped_edges:
            issues.append(
                ImageQualityIssue(
                    code="DOCUMENT_PARTIALLY_CROPPED",
                    severity="warning",
                    message=(
                        f"Sebagian teks berada sangat dekat atau terpotong di tepi "
                        f"({', '.join(clipped_edges)})."
                    ),
                    recommended_action=(
                        "Pastikan seluruh baris item dan total nota terbaca saat verifikasi."
                    ),
                )
            )

        # 5. Low resolution advisory
        if min(orig_w, orig_h) < 400:
            issues.append(
                ImageQualityIssue(
                    code="LOW_RESOLUTION",
                    severity="warning",
                    message=f"Resolusi gambar relatif rendah ({orig_w}x{orig_h}px).",
                    recommended_action=(
                        "Gunakan resolusi kamera lebih tinggi bila teks kecil tidak terbaca."
                    ),
                )
            )

        has_blocking = any(issue.severity == "blocking" for issue in issues)
        if has_blocking:
            status = ImageQualityStatus.UNREADABLE
        elif issues:
            status = ImageQualityStatus.WARNING
        else:
            status = ImageQualityStatus.ACCEPTABLE

        return ImageQualityReport(
            status=status,
            blur_score=blur_score,
            mean_brightness=mean_brightness,
            contrast_std=contrast_std,
            estimated_skew_degrees=skew_degrees,
            border_clip_edges=clipped_edges,
            exif_orientation=exif_orientation,
            width=orig_w,
            height=orig_h,
            issues=issues,
            metrics_are_heuristic=True,
        )
