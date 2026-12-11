"""Subphase 10.3 Adaptive OpenCV Image Preprocessing Engine (non-destructive, no YOLO)."""

from __future__ import annotations

import io
import time

from PIL import Image, ImageOps

try:
    import cv2
    import numpy as np

    _HAS_OPENCV = True
except ImportError:  # pragma: no cover - lightweight serverless runtime (e.g. Vercel)
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    _HAS_OPENCV = False

from app.ai.ocr.quality_assessor import decode_bytes_to_bgr, estimate_skew_degrees
from app.ai.ocr.schemas import ImageQualityReport, PreprocessingResult
from app.modules.ocr.exceptions import CorruptedImageError


def _apply_exif_orientation(
    bgr: np.ndarray, exif_orientation: int | None
) -> tuple[np.ndarray, bool]:
    """Rotate/transpose image strictly according to EXIF tag 274 if non-upright."""
    if exif_orientation == 3:
        return cv2.rotate(bgr, cv2.ROTATE_180), True
    if exif_orientation == 6:
        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE), True
    if exif_orientation == 8:
        return cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE), True
    return bgr, False


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 contour points consistently as [top-left, top-right, bottom-right, bottom-left]."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _detect_and_warp_document(bgr: np.ndarray) -> tuple[np.ndarray, list[int] | None]:
    """Detect a clear trapezoidal receipt boundary and warp perspective only when warranted."""
    h, w = bgr.shape[:2]
    frame_area = float(h * w)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return bgr, None

    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
    for cnt in contours:
        area = cv2.contourArea(cnt)
        # Only warp a distinct receipt polygon occupying 25%–92% of the frame
        if area < frame_area * 0.25 or area > frame_area * 0.92:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue

        pts = approx.reshape(4, 2).astype("float32")
        rect = _order_quad_points(pts)
        (tl, tr, br, bl) = rect
        width_top = float(np.linalg.norm(tr - tl))
        width_bot = float(np.linalg.norm(br - bl))
        max_w = int(max(width_top, width_bot))
        height_right = float(np.linalg.norm(tr - br))
        height_left = float(np.linalg.norm(tl - bl))
        max_h = int(max(height_right, height_left))

        if max_w < 150 or max_h < 150:
            continue

        # Skip perspective warp if contour is already nearly axis-aligned rectangle
        x, y, bw, bh = cv2.boundingRect(approx)
        rect_fill = area / max(1.0, float(bw * bh))
        if rect_fill > 0.96 and bw > w * 0.92 and bh > h * 0.92:
            return bgr, [int(x), int(y), int(bw), int(bh)]

        dst = np.array(
            [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
            dtype="float32",
        )
        matrix = cv2.getPerspectiveTransform(rect, dst)
        warped = cv2.warpPerspective(bgr, matrix, (max_w, max_h))
        return warped, [int(x), int(y), int(bw), int(bh)]

    return bgr, None


def _deskew_image(gray: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image slightly to straighten skewed text lines using border replication."""
    h, w = gray.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    return cv2.warpAffine(
        gray,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def _has_uneven_lighting(gray: np.ndarray) -> bool:
    """Detect significant shadow/illumination gradient across image quadrants."""
    h, w = gray.shape[:2]
    if h < 40 or w < 40:
        return False
    mid_h, mid_w = h // 2, w // 2
    quad_means = [
        float(np.mean(gray[:mid_h, :mid_w])),
        float(np.mean(gray[:mid_h, mid_w:])),
        float(np.mean(gray[mid_h:, :mid_w])),
        float(np.mean(gray[mid_h:, mid_w:])),
    ]
    return (max(quad_means) - min(quad_means)) >= 45.0


class ImagePreprocessingEngine:
    """Adaptive OpenCV preprocessing pipeline preserving original image bytes intact.

    Applies transforms selectively based on measured image conditions (never blindly applying
    destructive thresholding onto clean printed receipts).
    """

    def __init__(self, *, max_working_dimension: int = 2400) -> None:
        self._max_dim = max_working_dimension

    def preprocess(
        self,
        original_bytes: bytes,
        *,
        quality_report: ImageQualityReport | None = None,
        exif_orientation: int | None = None,
    ) -> PreprocessingResult:
        """Run condition-driven preprocessing and encode clean PNG bytes for OCR consumption."""
        started = time.perf_counter()
        if not _HAS_OPENCV:
            return self._preprocess_pillow(
                original_bytes,
                started=started,
                exif_orientation=exif_orientation,
            )
        bgr = decode_bytes_to_bgr(original_bytes)
        applied: list[str] = []
        skipped: list[str] = []

        # 1. EXIF orientation correction
        effective_exif = (
            exif_orientation
            if exif_orientation is not None
            else (quality_report.exif_orientation if quality_report else None)
        )
        bgr, rotated_exif = _apply_exif_orientation(bgr, effective_exif)
        if rotated_exif:
            applied.append("exif_orientation_correction")
        else:
            skipped.append("exif_orientation_correction")

        # 2. Safe memory/latency downscale for extreme megapixel captures
        h, w = bgr.shape[:2]
        if max(h, w) > self._max_dim:
            scale = self._max_dim / float(max(h, w))
            bgr = cv2.resize(
                bgr,
                (max(1, int(w * scale)), max(1, int(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
            applied.append("bounded_downscale")
        else:
            skipped.append("bounded_downscale")

        # 3. Document boundary detection & perspective correction (conditional)
        warped, bounds = _detect_and_warp_document(bgr)
        if bounds is not None and warped is not bgr:
            bgr = warped
            applied.append("perspective_correction")
        else:
            skipped.append("perspective_correction")

        # 4. Grayscale conversion
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        applied.append("grayscale_conversion")

        # 5. Conditional deskew (only moderate skew; avoid distorting upright receipts)
        skew = (
            quality_report.estimated_skew_degrees
            if quality_report is not None and not rotated_exif
            else estimate_skew_degrees(gray)
        )
        if 2.0 <= abs(skew) <= 15.0:
            gray = _deskew_image(gray, skew)
            applied.append("deskew_correction")
        else:
            skipped.append("deskew_correction")

        mean_brightness = float(np.mean(gray))
        contrast_std = float(np.std(gray))

        # 6. Conditional CLAHE contrast enhancement for dim or low-contrast receipts
        if mean_brightness < 120.0 or contrast_std < 45.0:
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            gray = clahe.apply(gray)
            applied.append("clahe_contrast_enhancement")
        else:
            skipped.append("clahe_contrast_enhancement")

        # 7. Conditional fast bilateral denoise (preserves text edges while reducing grain)
        blur_score = quality_report.blur_score if quality_report else 100.0
        if blur_score < 120.0 or mean_brightness < 110.0:
            gray = cv2.bilateralFilter(gray, d=5, sigmaColor=50, sigmaSpace=50)
            applied.append("bilateral_noise_reduction")
        else:
            skipped.append("bilateral_noise_reduction")

        # 8. Conditional adaptive thresholding ONLY for strong uneven shadow gradients
        if _has_uneven_lighting(gray):
            gray = cv2.adaptiveThreshold(
                gray,
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                25,
                11,
            )
            applied.append("adaptive_thresholding")
        else:
            skipped.append("adaptive_thresholding")

        ok, encoded = cv2.imencode(".png", gray)
        if not ok:
            raise CorruptedImageError("Gagal mengodekan hasil preprocessing gambar nota.")

        out_bytes = encoded.tobytes()
        out_h, out_w = gray.shape[:2]
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        return PreprocessingResult(
            image_bytes=out_bytes,
            mime_type="image/png",
            width=out_w,
            height=out_h,
            applied_steps=applied,
            skipped_steps=skipped,
            used_original=False,
            duration_ms=duration_ms,
            memory_estimate_bytes=int(gray.nbytes + len(out_bytes)),
            detected_document_bounds=bounds,
        )

    def _preprocess_pillow(
        self,
        original_bytes: bytes,
        *,
        started: float,
        exif_orientation: int | None = None,
    ) -> PreprocessingResult:
        """Lightweight Pillow fallback when OpenCV is omitted on serverless runtimes."""
        applied: list[str] = []
        skipped: list[str] = [
            "perspective_correction",
            "deskew_correction",
            "clahe_contrast_enhancement",
            "bilateral_noise_reduction",
            "adaptive_thresholding",
        ]
        try:
            with Image.open(io.BytesIO(original_bytes)) as img:
                worked = ImageOps.exif_transpose(img)
                if exif_orientation in {3, 6, 8}:
                    applied.append("exif_orientation_correction")
                else:
                    skipped.append("exif_orientation_correction")
                w, h = worked.size
                if max(w, h) > self._max_dim:
                    worked.thumbnail((self._max_dim, self._max_dim), Image.Resampling.LANCZOS)
                    applied.append("bounded_downscale")
                else:
                    skipped.append("bounded_downscale")
                gray = worked.convert("L")
                applied.append("grayscale_conversion")
                buf = io.BytesIO()
                gray.save(buf, format="PNG")
                out_bytes = buf.getvalue()
                out_w, out_h = gray.size
        except Exception as exc:
            raise CorruptedImageError("Gagal memproses gambar nota dengan Pillow.") from exc

        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        return PreprocessingResult(
            image_bytes=out_bytes,
            mime_type="image/png",
            width=out_w,
            height=out_h,
            applied_steps=applied,
            skipped_steps=skipped,
            used_original=False,
            duration_ms=duration_ms,
            memory_estimate_bytes=len(out_bytes),
            detected_document_bounds=None,
        )
