"""Phase R2 & KPI Unit Tests — Parser generalizations & dark-table border segmentation."""

from decimal import Decimal

import numpy as np
import pytest

from app.ai.document_structuring import IndonesianReceiptParser
from app.ai.ocr import ImageQualityAssessor
from app.integrations.ocr_provider import OCRProviderResult
from app.modules.ocr.enums import FieldValidationStatus, ImageQualityStatus
from tests.unit.test_ocr_storage_and_vision import make_synthetic_receipt_image


@pytest.mark.unit
def test_phase_r2_parser_supports_plain_two_column_split_lines_and_leading_totals() -> None:
    """Verify 2-column no-Rp, 2-line split items, and leading-amount TOTAL without fabrication."""
    parser = IndonesianReceiptParser()

    # 1. Plain 2-column POS/market receipt + leading-amount TOTAL
    raw_plain = OCRProviderResult(
        provider_name="eval",
        raw_text=(
            "J.STB PROMO 17500\n"
            "ICE BLACKCOFFE 2 82,000\n"
            "CINNAMON SUGAR\n"
            "1 17,000 x 17,000\n"
            "116,500 TOTAL\n"
            "200,000 CASH\n"
            "83,500 CHANGE"
        ),
        regions=[],
    )
    parsed = parser.parse(raw_plain)
    assert parsed.grand_total == Decimal("116500.00")
    assert len(parsed.items) == 3

    # Line 1: 2-column plain -> qty & unit_price stay None (zero fabrication!), flagged AMBIGUOUS
    assert parsed.items[0].product_name == "J.STB PROMO"
    assert parsed.items[0].line_total == Decimal("17500.00")
    assert parsed.items[0].quantity is None
    assert parsed.items[0].unit_price is None
    assert parsed.items[0].validation_status == FieldValidationStatus.AMBIGUOUS

    # Line 2: <name> <qty> <single_amount> -> unit_price not fabricated by multiplying
    assert parsed.items[1].product_name == "ICE BLACKCOFFE"
    assert parsed.items[1].quantity == 2
    assert parsed.items[1].line_total == Decimal("82000.00")
    assert parsed.items[1].unit_price is None
    assert parsed.items[1].validation_status == FieldValidationStatus.AMBIGUOUS

    # Line 3+4: 2-line split item combined cleanly
    assert parsed.items[2].product_name == "CINNAMON SUGAR"
    assert parsed.items[2].quantity == 1
    assert parsed.items[2].unit_price == Decimal("17000.00")
    assert parsed.items[2].line_total == Decimal("17000.00")


@pytest.mark.unit
def test_phase_r2_quality_assessor_distinguishes_dark_table_margin_from_clipped_text() -> None:
    """Solid dark table frame is NOT falsely blocked; genuine clipped strokes ARE caught."""
    import io

    from PIL import Image, ImageDraw

    assessor = ImageQualityAssessor()

    # 1. Receipt centered inside a solid dark wooden table margin (edge_ratio == 1.0, trans == 0)
    img = Image.new("RGB", (800, 1000), color=(245, 245, 245))
    draw = ImageDraw.Draw(img)
    for idx, txt in enumerate(
        (
            "NOTA KULAKAN PASAR",
            "Tgl: 2026-12-09",
            "Ayam Fillet 5 kg @ 42.000 = 210.000",
            "Grand Total: Rp 210.000",
        )
    ):
        draw.text((80, 90 + idx * 60), txt, fill=(20, 20, 20))
    arr = np.array(img)
    arr[:12, :] = 15
    arr[-12:, :] = 15
    arr[:, :12] = 15
    arr[:, -12:] = 15
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")

    q_table = assessor.assess_bytes(buf.getvalue())
    assert not any(i.code == "DOCUMENT_CROPPED" for i in q_table.issues)
    assert q_table.status != ImageQualityStatus.UNREADABLE

    # 2. Clipped ink strokes touching 4 borders (~50% coverage with high transitions)
    cropped_bytes = make_synthetic_receipt_image(width=800, height=1000, clip_borders=True)
    q_cropped = assessor.assess_bytes(cropped_bytes)
    assert q_cropped.status == ImageQualityStatus.UNREADABLE
    assert any(i.code == "DOCUMENT_CROPPED" for i in q_cropped.issues)
