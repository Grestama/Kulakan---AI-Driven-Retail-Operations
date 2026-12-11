"""Unit tests for Subphases 10.2–10.3: Private Storage, Image Validation, Quality & OpenCV."""

import io
import uuid
from pathlib import Path

import cv2
import httpx
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.ai.ocr import (
    ImagePreprocessingEngine,
    ImageQualityAssessor,
    ReceiptImageValidator,
)
from app.core.config.settings import Settings
from app.integrations.object_storage import (
    LocalPrivateObjectStorage,
    S3CompatibleObjectStorage,
    build_private_storage_key,
    create_object_storage_provider,
    validate_storage_key,
)
from app.modules.ocr.enums import ImageQualityStatus
from app.modules.ocr.exceptions import (
    CorruptedImageError,
    ImageTooLargeError,
    InvalidOCRDataError,
    OCRStorageError,
    UnsupportedImageFormatError,
)


def make_synthetic_receipt_image(
    *,
    width: int = 800,
    height: int = 1000,
    bg_color: int = 245,
    text_color: int = 20,
    fmt: str = "PNG",
    blur_kernel: int = 0,
    rotate_degrees: float = 0.0,
    shadow_gradient: bool = False,
    clip_borders: bool = False,
    lines: list[str] | None = None,
) -> bytes:
    """Render a crisp deterministic synthetic Indonesian receipt image for CV testing."""
    img = Image.new("RGB", (width, height), color=(bg_color, bg_color, bg_color))
    draw = ImageDraw.Draw(img)

    receipt_lines = lines or [
        "TOKO BAKPIA JOGJA SENTOSA",
        "No Nota: INV-2026-001",
        "Tanggal: 29-11-2026",
        "----------------------------------------",
        "Bakpia Kacang Hijau   10  25.000  250.000",
        "Bakpia Cokelat         5  28.000  140.000",
        "Geplak Bantul          4  15.000   60.000",
        "----------------------------------------",
        "GRAND TOTAL: Rp 450.000",
    ]
    y = 60
    for line in receipt_lines:
        # Draw thick high-contrast blocks/text so sharpness metrics see real ink strokes
        if width > 120 and y + 20 < height:
            draw.text((60, y), line, fill=(text_color, text_color, text_color))
            draw.rectangle(
                [55, y + 18, width - 55, y + 20],
                fill=(text_color, text_color, text_color),
            )
        y += 65

    arr = np.array(img)
    if shadow_gradient:
        grad = np.linspace(0.35, 1.0, width, dtype=np.float32)[None, :, None]
        arr = np.clip(arr.astype(np.float32) * grad, 0, 255).astype(np.uint8)
    if clip_borders:
        # Clipped text/ink strokes hitting all 4 borders (~50% edge coverage with transitions)
        for x in range(0, width, 12):
            arr[:12, x : x + 6] = text_color
            arr[-12:, x : x + 6] = text_color
        for y in range(0, height, 12):
            arr[y : y + 6, :12] = text_color
            arr[y : y + 6, -12:] = text_color
    if blur_kernel > 0:
        arr = cv2.GaussianBlur(arr, (blur_kernel, blur_kernel), 0)
    if rotate_degrees != 0.0:
        center = (width / 2.0, height / 2.0)
        mat = cv2.getRotationMatrix2D(center, rotate_degrees, 1.0)
        arr = cv2.warpAffine(
            arr,
            mat,
            (width, height),
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(bg_color, bg_color, bg_color),
        )

    out_img = Image.fromarray(arr)
    buf = io.BytesIO()
    out_img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.mark.unit
def test_private_local_and_s3_object_storage_security(tmp_path: Path) -> None:
    store_id = uuid.uuid4()
    key = build_private_storage_key(store_id=store_id, extension="jpg")
    assert key.startswith(f"stores/{store_id}/")

    # Path traversal keys strictly rejected
    for bad_key in ("../secret.jpg", "/etc/passwd", "stores\\evil\\a.jpg", "stores/a/../../b.jpg"):
        with pytest.raises(InvalidOCRDataError):
            validate_storage_key(bad_key)

    # Local private storage write/read/exists/delete
    local = LocalPrivateObjectStorage(tmp_path / "private_ocr")
    meta = local.put_bytes(storage_key=key, data=b"receipt-bytes", content_type="image/jpeg")
    assert meta.size_bytes == len(b"receipt-bytes")
    assert local.exists(key) is True
    raw, ct = local.get_bytes(key)
    assert raw == b"receipt-bytes"
    assert ct == "image/jpeg"
    local.delete_object(key)
    assert local.exists(key) is False

    # S3-compatible SigV4 client via MockTransport (strictly private, zero public-read ACL)
    s3_store: dict[str, bytes] = {}
    captured_headers: list[dict[str, str]] = []

    def s3_handler(req: httpx.Request) -> httpx.Response:
        captured_headers.append(dict(req.headers))
        assert "AWS4-HMAC-SHA256" in req.headers["authorization"]
        assert "x-amz-acl" not in req.headers  # NEVER public-read!
        if req.method == "PUT":
            s3_store[req.url.path] = req.content
            return httpx.Response(200)
        if req.method == "GET":
            if req.url.path in s3_store:
                return httpx.Response(
                    200, content=s3_store[req.url.path], headers={"content-type": "image/jpeg"}
                )
            return httpx.Response(404)
        if req.method == "HEAD":
            return httpx.Response(200 if req.url.path in s3_store else 404)
        if req.method == "DELETE":
            s3_store.pop(req.url.path, None)
            return httpx.Response(204)
        return httpx.Response(500)

    s3 = S3CompatibleObjectStorage(
        endpoint_url="https://s3.example.supabase.co/storage/v1/s3",
        region="ap-southeast-1",
        bucket_name="kulakan-private",
        access_key_id="AKIAEXAMPLE123",
        secret_access_key="super-secret-s3-key-xyz",
        transport=httpx.MockTransport(s3_handler),
    )
    s3_meta = s3.put_bytes(storage_key=key, data=b"private-img", content_type="image/jpeg")
    assert s3_meta.storage_provider == "s3"
    assert s3.exists(key) is True
    got_bytes, got_ct = s3.get_bytes(key)
    assert got_bytes == b"private-img"
    assert got_ct == "image/jpeg"
    presigned = s3.generate_presigned_get_url(key, expires_in_seconds=120)
    assert "X-Amz-Algorithm=AWS4-HMAC-SHA256" in presigned
    assert "X-Amz-Signature=" in presigned
    assert "super-secret-s3-key-xyz" not in presigned
    s3.delete_object(key)
    assert s3.exists(key) is False

    # Unconfigured S3 fails closed (503) — never silently falls back to local
    unconf = Settings(
        _env_file=None, app_env="test", database_url="sqlite:///:memory:", storage_provider="s3"
    )
    with pytest.raises(OCRStorageError):
        create_object_storage_provider(unconf)


@pytest.mark.unit
def test_receipt_image_validator_enforces_magic_mime_size_and_decode() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        ocr_max_image_bytes=200_000,
    )
    validator = ReceiptImageValidator(settings)

    valid_png = make_synthetic_receipt_image(width=400, height=500, fmt="PNG")
    res = validator.validate_bytes(
        valid_png,
        filename="../../evil/nota_1.png",
        declared_mime_type="image/png",
    )
    assert res.detected_format == "png"
    assert res.width == 400 and res.height == 500
    assert res.sanitized_filename == "nota_1.png"

    valid_jpg = make_synthetic_receipt_image(width=400, height=500, fmt="JPEG")
    assert (
        validator.validate_bytes(valid_jpg, declared_mime_type="image/jpeg").detected_format
        == "jpeg"
    )

    # Empty file -> CorruptedImageError
    with pytest.raises(CorruptedImageError):
        validator.validate_bytes(b"")

    # PDF rejected explicitly -> UnsupportedImageFormatError
    with pytest.raises(UnsupportedImageFormatError):
        validator.validate_bytes(b"%PDF-1.7\nfake pdf content", filename="nota.pdf")

    # MIME spoofing (JPEG bytes claiming image/png) -> UnsupportedImageFormatError
    with pytest.raises(UnsupportedImageFormatError):
        validator.validate_bytes(valid_jpg, filename="fake.png", declared_mime_type="image/png")

    # Corrupted PNG bytes -> CorruptedImageError
    with pytest.raises(CorruptedImageError):
        validator.validate_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, filename="broken.png")

    # Oversized file -> ImageTooLargeError (413)
    with pytest.raises(ImageTooLargeError):
        validator.validate_bytes(b"\x89PNG\r\n\x1a\n" + b"A" * 200_050)

    # Too-small image -> CorruptedImageError
    tiny = make_synthetic_receipt_image(width=80, height=80, fmt="PNG")
    with pytest.raises(CorruptedImageError):
        validator.validate_bytes(tiny)


@pytest.mark.unit
def test_quality_assessor_and_adaptive_opencv_preprocessor_performance() -> None:
    assessor = ImageQualityAssessor()
    preprocessor = ImagePreprocessingEngine()

    # 1. Sharp clean receipt -> ACCEPTABLE, adaptive skips destructive thresholding
    clean_bytes = make_synthetic_receipt_image(width=800, height=1000)
    q_clean = assessor.assess_bytes(clean_bytes)
    assert q_clean.status == ImageQualityStatus.ACCEPTABLE
    assert q_clean.blur_score >= 75.0
    prep_clean = preprocessor.preprocess(clean_bytes, quality_report=q_clean)
    assert prep_clean.width == 800 and prep_clean.height == 1000
    assert "grayscale_conversion" in prep_clean.applied_steps
    assert "adaptive_thresholding" in prep_clean.skipped_steps
    assert prep_clean.duration_ms < 2000  # Fast latency check

    # 2. Heavily blurred receipt -> UNREADABLE (IMAGE_TOO_BLURRY)
    blurry = make_synthetic_receipt_image(width=800, height=1000, blur_kernel=31)
    q_blur = assessor.assess_bytes(blurry)
    assert q_blur.status == ImageQualityStatus.UNREADABLE
    assert any(i.code == "IMAGE_TOO_BLURRY" for i in q_blur.issues)

    # 3. Underexposed dark receipt -> UNREADABLE (IMAGE_UNDEREXPOSED)
    dark = make_synthetic_receipt_image(width=600, height=800, bg_color=25, text_color=10)
    q_dark = assessor.assess_bytes(dark)
    assert q_dark.status == ImageQualityStatus.UNREADABLE
    assert any(i.code == "IMAGE_UNDEREXPOSED" for i in q_dark.issues)

    # 4. Overexposed washed-out receipt -> UNREADABLE (IMAGE_OVEREXPOSED)
    over = make_synthetic_receipt_image(width=600, height=800, bg_color=252, text_color=244)
    q_over = assessor.assess_bytes(over)
    assert q_over.status == ImageQualityStatus.UNREADABLE
    assert any(i.code == "IMAGE_OVEREXPOSED" for i in q_over.issues)

    # 5. Rotated receipt -> WARNING (IMAGE_ROTATED) & deskew applied
    rotated = make_synthetic_receipt_image(width=800, height=1000, rotate_degrees=10.0)
    q_rot = assessor.assess_bytes(rotated)
    assert any(i.code == "IMAGE_ROTATED" for i in q_rot.issues)
    prep_rot = preprocessor.preprocess(rotated, quality_report=q_rot)
    assert "deskew_correction" in prep_rot.applied_steps

    # 6. Heavily cropped borders -> DOCUMENT_CROPPED
    cropped = make_synthetic_receipt_image(width=800, height=1000, clip_borders=True)
    q_crop = assessor.assess_bytes(cropped)
    assert q_crop.status == ImageQualityStatus.UNREADABLE
    assert any(i.code == "DOCUMENT_CROPPED" for i in q_crop.issues)

    # 7. Uneven shadow lighting triggers CLAHE + adaptive thresholding selectively
    shadowed = make_synthetic_receipt_image(width=800, height=1000, shadow_gradient=True)
    prep_shadow = preprocessor.preprocess(shadowed)
    assert "adaptive_thresholding" in prep_shadow.applied_steps
