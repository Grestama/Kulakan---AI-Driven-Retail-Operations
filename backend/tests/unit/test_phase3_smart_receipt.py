"""Phase 3 — Smart Receipt Processing & OCR Enhancement verification suite.

Covers all 9 Section L receipt scenarios, image preprocessing & quality gating,
strict separation of transaction_date vs explicit ED/EXP expiry_date, unit parsing,
charge reconciliation, manual draft fallback, Purchase header/item lifecycle,
supplier_id propagation into inventory batches, tenant isolation, and isolated
SQLite Alembic 20261209_0013 upgrade/downgrade cycle.
"""

from __future__ import annotations

import io
import uuid
from collections.abc import Generator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, select
from sqlalchemy import inspect as sa_inspect

from app.ai.document_structuring import IndonesianReceiptParser
from app.ai.ocr import ImagePreprocessingEngine, ImageQualityAssessor
from app.api.v1.endpoints.ocr import (
    get_object_storage_dependency,
    get_ocr_provider_dependency,
)
from app.core.config.settings import Settings, get_settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    Base,
    InventoryBatch,
    Product,
    Purchase,
    PurchaseItem,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.object_storage import LocalPrivateObjectStorage
from app.integrations.ocr_provider import (
    MockOCRProvider,
    OCRProviderResult,
    OCRTextRegion,
)
from app.main import create_app
from app.modules.ocr.enums import (
    FieldValidationStatus,
    ImageQualityStatus,
    OCRDocumentStatus,
    OCRDocumentType,
)


def _make_receipt_png(
    *,
    width: int = 720,
    height: int = 920,
    variant: int = 0,
    blur_kernel: int | None = None,
    low_contrast: bool = False,
) -> bytes:
    bg = (228, 228, 228) if low_contrast else (246, 246, 246)
    fg = (195, 195, 195) if low_contrast else (18, 18, 18)
    img = Image.new("RGB", (width, height), color=bg)
    draw = ImageDraw.Draw(img)
    lines = [
        f"NOTA PEMBELIAN #{variant}",
        "Supplier: CV Sumber Makmur",
        f"No Nota: INV-P3-{variant + 100}",
        "Tanggal: 29 November 2026",
        "Bakpia Kacang Hijau 10 kotak @ 25.000 = 250.000",
        "Grand Total: Rp 250.000",
    ]
    y = 80
    for line in lines:
        draw.text((64, y), line, fill=fg)
        y += 52
    draw.rectangle([40, 40, width - 40, height - 40], outline=fg, width=2)

    if blur_kernel is not None:
        arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        arr = cv2.GaussianBlur(arr, (blur_kernel, blur_kernel), 0)
        img = Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _ocr_result_from_lines(lines: list[str], *, default_conf: float = 0.94) -> OCRProviderResult:
    regions = [
        OCRTextRegion(
            text=line,
            confidence=default_conf,
            bounding_box=[40, 50 + idx * 42, 620, 82 + idx * 42],
        )
        for idx, line in enumerate(lines)
    ]
    return OCRProviderResult(
        provider_name="mock",
        model_version="phase3-test",
        raw_text="\n".join(lines),
        regions=regions,
        overall_confidence=default_conf,
        processing_duration_ms=42,
    )


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def phase3_ctx(
    tmp_path: Path,
) -> Generator[
    tuple[
        TestClient,
        DatabaseManager,
        MockOCRProvider,
        dict[str, dict[str, str]],
        dict[str, uuid.UUID],
    ],
    None,
    None,
]:
    storage_dir = tmp_path / "phase3_private_ocr"
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase3-smart-receipt-test-secret-key-strong-32b",
        storage_provider="local",
        storage_local_root=str(storage_dir),
        ocr_provider="mock",
        ocr_max_image_bytes=2_000_000,
        ocr_rate_limit_per_minute=200,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    storage = LocalPrivateObjectStorage(storage_dir)
    mock_ocr = MockOCRProvider()

    app = create_app(settings=settings, db_manager=db_manager)
    app.dependency_overrides[get_object_storage_dependency] = lambda: storage
    app.dependency_overrides[get_ocr_provider_dependency] = lambda: mock_ocr

    pw = "StrongPass123!"
    pw_hash = hash_password(pw)
    ids: dict[str, uuid.UUID] = {}

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Kue Nusantara A", status="active")
        store_b = Store(name="Toko Kue Nusantara B", status="active")
        db.add_all([store_a, store_b])
        db.flush()
        ids["store_a"] = store_a.id
        ids["store_b"] = store_b.id

        owner_a = User(
            store_id=store_a.id,
            email="owner_a_p3@kulakan.id",
            full_name="Owner A",
            password_hash=pw_hash,
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        owner_b = User(
            store_id=store_b.id,
            email="owner_b_p3@kulakan.id",
            full_name="Owner B",
            password_hash=pw_hash,
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        supplier = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-P3-001",
            name="CV Sumber Makmur",
            normalized_name="cv sumber makmur",
            phone="081234567890",
            cooperation_status="active",
        )
        prod_bakpia = Product(
            store_id=store_a.id,
            name="Bakpia Kacang Hijau",
            normalized_name="bakpia kacang hijau",
            category="Makanan",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        prod_tepung = Product(
            store_id=store_a.id,
            name="Tepung Terigu Protein",
            normalized_name="tepung terigu protein",
            category="Bahan Baku",
            unit="kg",
            sale_price=Decimal("14000.00"),
            status="active",
        )
        db.add_all([owner_a, owner_b, supplier, prod_bakpia, prod_tepung])
        db.commit()
        ids["supplier"] = supplier.id
        ids["prod_bakpia"] = prod_bakpia.id
        ids["prod_tepung"] = prod_tepung.id

    try:
        with TestClient(app) as client:
            headers = {
                "owner_a": _login(client, "owner_a_p3@kulakan.id", pw),
                "owner_b": _login(client, "owner_b_p3@kulakan.id", pw),
            }
            yield client, db_manager, mock_ocr, headers, ids
    finally:
        db_manager.dispose()


# ==============================================================================
# Section L Scenarios 1–9: Parser + Image Preprocessing + Normalization
# ==============================================================================


@pytest.mark.unit
def test_parser_scenario_1_clean_printed_receipt_with_units_and_charges() -> None:
    """Scenario 1: Clean printed receipt with units, discount, tax, additional fee, store info."""
    parser = IndonesianReceiptParser()
    ocr = _ocr_result_from_lines(
        [
            "TOKO BAHAN KUE SENTOSA JL. MALIOBORO 12",
            "Supplier: CV Sumber Makmur",
            "No Nota: INV-2026-001",
            "Tanggal: 15 November 2026",
            "Tepung Terigu 10 kg @ 12.000 = 120.000",
            "Gula Pasir 5 kg 15.000 75.000",
            "Diskon: Rp 5.000",
            "PPN 11%: Rp 20.900",
            "Ongkos Kirim: Rp 10.000",
            "Grand Total: Rp 220.900",
        ]
    )
    res = parser.parse(ocr, declared_document_type=OCRDocumentType.PURCHASE_RECEIPT)

    assert res.supplier_name == "CV Sumber Makmur"
    assert res.store_info == "TOKO BAHAN KUE SENTOSA JL. MALIOBORO 12"
    assert res.document_number == "INV-2026-001"
    assert res.transaction_date == date(2026, 11, 15)
    assert res.discount_amount == Decimal("5000.00")
    assert res.tax_amount == Decimal("20900.00")
    assert res.additional_fee_amount == Decimal("10000.00")
    assert res.grand_total == Decimal("220900.00")
    assert res.computed_items_sum == Decimal("195000.00")
    assert res.expected_net_total == Decimal("220900.00")
    assert res.arithmetic_valid is True
    assert len(res.items) == 2
    assert res.items[0].unit == "kg"
    assert res.items[0].quantity == 10
    assert res.items[0].unit_price == Decimal("12000.00")
    assert res.items[0].explicit_expiry_date is None
    assert res.items[0].expiry_source == "none"


@pytest.mark.unit
def test_parser_scenario_2_long_15_item_receipt() -> None:
    """Scenario 2: Long multi-item receipt (15 items) parses every line without truncation."""
    parser = IndonesianReceiptParser()
    lines = [
        "Supplier: Grosir Pangan Jaya",
        "No Faktur: FAK-15-ITEMS",
        "Tanggal: 20 November 2026",
    ]
    for idx in range(1, 16):
        lines.append(f"Bahan Baku {idx:02d} {idx} pcs 10.000 {idx * 10_000:,}".replace(",", "."))
    # sum 1..15 * 10000 = 120 * 10000 = 1.200.000
    lines.append("Total Bayar: Rp 1.200.000")

    res = parser.parse(_ocr_result_from_lines(lines))
    assert len(res.items) == 15
    assert res.computed_items_sum == Decimal("1200000.00")
    assert res.arithmetic_valid is True


@pytest.mark.unit
def test_parser_scenario_3_dense_receipt_tight_symbols() -> None:
    """Scenario 3: Compact/dense lines like '5kg@12.000=60.000' and '3dus x 40.000 = 120.000'."""
    parser = IndonesianReceiptParser()
    ocr = _ocr_result_from_lines(
        [
            "Tanggal: 22/11/2026",
            "Gula Pasir 5kg@12.000=60.000",
            "Minyak Goreng 3dus x 40.000 = 120.000",
            "Grand Total: 180.000",
        ]
    )
    res = parser.parse(ocr)
    assert len(res.items) == 2
    assert res.items[0].product_name == "Gula Pasir"
    assert res.items[0].quantity == 5
    assert res.items[0].unit == "kg"
    assert res.items[0].unit_price == Decimal("12000.00")
    assert res.items[0].line_total == Decimal("60000.00")
    assert res.items[1].unit == "dus"
    assert res.items[1].quantity == 3
    assert res.arithmetic_valid is True


@pytest.mark.unit
def test_parser_scenario_4_leading_qty_and_unit_aliases() -> None:
    """Scenario 4: Varied receipt formats (leading qty + unit alias normalization)."""
    parser = IndonesianReceiptParser()
    ocr = _ocr_result_from_lines(
        [
            "4 bks Ragi Instan @ 5.000 20.000",
            "2 klg Susu Kental 15.000 30.000",
            "Total: Rp 50.000",
        ]
    )
    res = parser.parse(ocr)
    assert len(res.items) == 2
    assert res.items[0].unit == "bungkus"
    assert res.items[0].quantity == 4
    assert res.items[1].unit == "kaleng"
    assert res.items[1].quantity == 2
    assert res.arithmetic_valid is True


@pytest.mark.unit
def test_preprocessing_scenario_5_blurry_rejection_and_low_contrast_enhancement() -> None:
    """Scenario 5: Blurry image rejected and low-contrast enhanced via CLAHE."""
    assessor = ImageQualityAssessor()
    preprocessor = ImagePreprocessingEngine()

    blurry = _make_receipt_png(blur_kernel=21)
    blur_report = assessor.assess_bytes(blurry)
    assert blur_report.status == ImageQualityStatus.UNREADABLE
    assert "IMAGE_TOO_BLURRY" in {issue.code for issue in blur_report.issues}

    low_contrast = _make_receipt_png(low_contrast=True)
    contrast_report = assessor.assess_bytes(low_contrast)
    output = preprocessor.preprocess(low_contrast, quality_report=contrast_report)
    assert output.width >= 100
    assert output.height >= 100
    assert "grayscale_conversion" in output.applied_steps
    assert "clahe_contrast_enhancement" in output.applied_steps


@pytest.mark.unit
def test_parser_scenario_6_missing_optional_header_and_price_never_fabricated() -> None:
    """Scenario 6: Missing supplier/invoice/date/prices remain None instead of being guessed."""
    parser = IndonesianReceiptParser()
    ocr = _ocr_result_from_lines(
        [
            "Telur Ayam 30 butir",
            "Garam Halus 2 bungkus 4.000",
        ]
    )
    res = parser.parse(ocr)
    assert res.supplier_name is None
    assert res.document_number is None
    assert res.transaction_date is None
    assert res.grand_total is None
    assert len(res.items) == 2
    assert res.items[0].unit == "butir"
    assert res.items[0].unit_price is None
    assert res.items[0].line_total is None


@pytest.mark.unit
def test_parser_scenario_7_unreadable_tokens_and_fractional_qty_flagged() -> None:
    """Scenario 7: Unreadable tokens and fractional quantities are flagged for review."""
    parser = IndonesianReceiptParser()
    ocr = _ocr_result_from_lines(
        [
            "Margarin ??? 2 kg [buram] 30.000",
            "Keju Parut 1.5 kg @ 40.000 = 60.000",
        ]
    )
    res = parser.parse(ocr)
    assert len(res.items) == 2
    assert res.items[0].validation_status == FieldValidationStatus.UNREADABLE
    assert res.items[1].validation_status == FieldValidationStatus.AMBIGUOUS
    assert res.items[1].quantity is None


@pytest.mark.unit
def test_parser_scenario_8_explicit_expiry_strictly_separated_from_transaction_date() -> None:
    """Scenario 8: Explicit ED/EXP sets expiry while transaction_date is NEVER copied."""
    parser = IndonesianReceiptParser()
    ocr = _ocr_result_from_lines(
        [
            "Tanggal: 28 November 2026",
            "Susu UHT Full Cream 6 kotak @ 18.000 = 108.000 ED: 2027-03-15",
            "Tepung Tapioka 5 kg @ 12.000 = 60.000",
            "Total: Rp 168.000",
        ]
    )
    res = parser.parse(ocr)
    assert res.transaction_date == date(2026, 11, 28)
    assert len(res.items) == 2
    # Item 1 has explicit ED tag
    assert res.items[0].explicit_expiry_date == date(2027, 3, 15)
    assert res.items[0].expiry_source == "ocr_explicit"
    # Item 2 has NO ED/EXP tag -> MUST remain None (never copied from transaction_date)
    assert res.items[1].explicit_expiry_date is None
    assert res.items[1].expiry_source == "none"


# ==============================================================================
# API & End-to-End Integration on Isolated SQLite
# ==============================================================================


@pytest.mark.unit
def test_ocr_to_purchase_and_supplier_inventory_batch_e2e(
    phase3_ctx: tuple[
        TestClient,
        DatabaseManager,
        MockOCRProvider,
        dict[str, dict[str, str]],
        dict[str, uuid.UUID],
    ],
) -> None:
    """Scenario 9 + E2E item edits, Purchase creation, and supplier_id inventory posting."""
    client, db_manager, mock_ocr, headers, ids = phase3_ctx
    owner_a = headers["owner_a"]
    owner_b = headers["owner_b"]

    mock_ocr.enqueue_result(
        OCRProviderResult(
            provider_name="mock",
            model_version="phase3",
            raw_text=(
                "Supplier: CV Sumber Makmur\n"
                "No Nota: INV-E2E-09\n"
                "Tanggal: 2026-11-29\n"
                "Bakpia Kacang Hijau 10 kotak @ 25.000 = 250.000\n"
                "Kardus Packaging Unlisted 5 pcs @ 2.000 = 10.000\n"
                "Diskon: 5.000\n"
                "PPN: 10.000\n"
                "Grand Total: Rp 265.000"
            ),
            regions=[
                OCRTextRegion(
                    text="Supplier: CV Sumber Makmur",
                    confidence=0.95,
                    bounding_box=[10, 10, 400, 30],
                ),
                OCRTextRegion(
                    text="No Nota: INV-E2E-09",
                    confidence=0.95,
                    bounding_box=[10, 40, 400, 60],
                ),
                OCRTextRegion(
                    text="Tanggal: 2026-11-29",
                    confidence=0.95,
                    bounding_box=[10, 70, 400, 90],
                ),
                OCRTextRegion(
                    text="Bakpia Kacang Hijau 10 kotak @ 25.000 = 250.000",
                    confidence=0.94,
                    bounding_box=[10, 100, 500, 120],
                ),
                OCRTextRegion(
                    text="Kardus Packaging Unlisted 5 pcs @ 2.000 = 10.000",
                    confidence=0.92,
                    bounding_box=[10, 130, 500, 150],
                ),
                OCRTextRegion(
                    text="Diskon: 5.000",
                    confidence=0.91,
                    bounding_box=[10, 160, 400, 180],
                ),
                OCRTextRegion(
                    text="PPN: 10.000",
                    confidence=0.91,
                    bounding_box=[10, 190, 400, 210],
                ),
                OCRTextRegion(
                    text="Grand Total: Rp 265.000",
                    confidence=0.96,
                    bounding_box=[10, 220, 400, 240],
                ),
            ],
            overall_confidence=0.93,
            processing_duration_ms=35,
        )
    )

    upload = client.post(
        "/api/v1/ocr/documents",
        headers={**owner_a, "Idempotency-Key": "p3-e2e-upload-1"},
        files={"file": ("nota_p3.png", _make_receipt_png(variant=1), "image/png")},
        data={"document_type": "purchase_receipt"},
    )
    assert upload.status_code == 201, upload.text
    doc_id = upload.json()["id"]

    # Cross-tenant isolation check (Store B cannot access Store A OCR doc)
    forbidden = client.get(f"/api/v1/ocr/documents/{doc_id}/extraction", headers=owner_b)
    assert forbidden.status_code == 403

    proc = client.post(
        f"/api/v1/ocr/documents/{doc_id}/process",
        headers=owner_a,
        json={"force_reprocess": False},
    )
    assert proc.status_code == 200, proc.text
    extraction = proc.json()
    assert len(extraction["line_items"]) == 2
    assert extraction["effective_transaction_date"] == "2026-11-29"
    # Scenario 9: Unlisted product stays unmapped (matched_product_id is None)
    unlisted_row = extraction["line_items"][1]
    assert unlisted_row["matched_product_id"] is None
    assert unlisted_row["product_match_status"] == "not_found"
    # No fabricated expiry date
    assert extraction["line_items"][0]["expiration_date"] is None

    # Edit row 1 unit/expiry, delete row 2, add manual row 3 matched to Tepung Terigu
    patch_resp = client.patch(
        f"/api/v1/ocr/documents/{doc_id}/fields",
        headers=owner_a,
        json={
            "discount_amount": "5000.00",
            "tax_amount": "10000.00",
            "additional_fee_amount": "0.00",
            "grand_total": "325000.00",
            "line_items": [
                {
                    "line_item_id": extraction["line_items"][0]["id"],
                    "unit": "box",
                    "expiration_status": "known",
                    "expiration_date": "2027-01-15",
                },
                {
                    "line_item_id": unlisted_row["id"],
                    "delete": True,
                },
                {
                    "line_item_id": None,
                    "product_name": "Tepung Terigu Protein",
                    "quantity": 5,
                    "unit": "kg",
                    "unit_price": "14000.00",
                    "line_total": "70000.00",
                    "matched_product_id": str(ids["prod_tepung"]),
                },
            ],
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text
    updated = patch_resp.json()
    active_items = [item for item in updated["line_items"] if not item["is_deleted_by_user"]]
    assert len(active_items) == 2
    assert active_items[0]["effective_unit"] == "box"
    assert active_items[0]["expiration_date"] == "2027-01-15"
    assert active_items[1]["entry_source"] == "manual"
    assert updated["arithmetic_valid"] is True

    # Approve with both Purchase record creation and downstream inventory posting
    approve = client.post(
        f"/api/v1/ocr/documents/{doc_id}/approve",
        headers=owner_a,
        json={
            "post_to_downstream": True,
            "create_purchase_record": True,
            "approval_note": "Verified by Phase 3 test",
        },
    )
    assert approve.status_code == 200, approve.text
    approved_doc = approve.json()["document"]
    assert approved_doc["processing_status"] == OCRDocumentStatus.APPROVED.value

    # Verify Purchase record created idempotently & supplier_id persisted into InventoryBatch
    purchases_resp = client.get("/api/v1/purchases", headers=owner_a)
    assert purchases_resp.status_code == 200, purchases_resp.text
    purchases = purchases_resp.json()["items"]
    assert len(purchases) == 1
    purchase = purchases[0]
    assert purchase["ocr_document_id"] == doc_id
    assert purchase["supplier_id"] == str(ids["supplier"])
    assert Decimal(purchase["total_amount"]) == Decimal("325000.00")
    assert purchase["inventory_posting_status"] == "posted_to_inventory"
    assert len(purchase["items"]) == 2
    assert purchase["items"][0]["expiry_source"] == "manual"
    assert purchase["items"][1]["entry_source"] == "manual"

    # Re-verifying Purchase cannot be seen by Store B
    assert client.get(f"/api/v1/purchases/{purchase['id']}", headers=owner_b).status_code == 403

    with db_manager.session_factory() as db:
        batches = db.scalars(
            select(InventoryBatch).where(InventoryBatch.store_id == ids["store_a"])
        ).all()
        assert len(batches) == 2
        assert all(b.supplier_id == ids["supplier"] for b in batches)
        # Ensure transaction_date was never copied into expiry_date on item 2
        tepung_batch = next(b for b in batches if b.product_id == ids["prod_tepung"])
        assert tepung_batch.expiry_date is None


@pytest.mark.unit
def test_manual_draft_fallback_and_standalone_manual_purchase(
    phase3_ctx: tuple[
        TestClient,
        DatabaseManager,
        MockOCRProvider,
        dict[str, dict[str, str]],
        dict[str, uuid.UUID],
    ],
) -> None:
    """Manual fallback flows: uploaded -> manual-draft (keep image) & standalone POST /purchases."""
    client, db_manager, _mock_ocr, headers, ids = phase3_ctx
    owner_a = headers["owner_a"]
    owner_b = headers["owner_b"]

    # 1. Manual draft directly from uploaded image (when OCR service is off/failed)
    up = client.post(
        "/api/v1/ocr/documents",
        headers={**owner_a, "Idempotency-Key": "p3-manual-draft-1"},
        files={"file": ("nota_manual.png", _make_receipt_png(variant=2), "image/png")},
        data={"document_type": "purchase_receipt"},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    draft = client.post(f"/api/v1/ocr/documents/{doc_id}/manual-draft", headers=owner_a)
    assert draft.status_code == 200, draft.text
    draft_body = draft.json()
    assert draft_body["ocr_provider"] == "manual_entry"
    assert draft_body["document"]["processing_status"] == OCRDocumentStatus.NEEDS_REVIEW.value

    # 2. Standalone manual purchase creation with Idempotency-Key replay
    payload: dict[str, Any] = {
        "supplier_id": str(ids["supplier"]),
        "invoice_number": "MAN-2026-007",
        "transaction_date": "2026-12-01",
        "discount_amount": "0.00",
        "tax_amount": "0.00",
        "additional_fee_amount": "5000.00",
        "post_to_inventory": True,
        "items": [
            {
                "product_name": "Bakpia Kacang Hijau",
                "product_id": str(ids["prod_bakpia"]),
                "quantity": 4,
                "unit": "kotak",
                "unit_price": "22000.00",
                "subtotal": "88000.00",
                "expiration_status": "unknown_needs_inspection",
            }
        ],
    }
    p1 = client.post(
        "/api/v1/purchases",
        headers={**owner_a, "Idempotency-Key": "manual-purchase-key-1"},
        json=payload,
    )
    assert p1.status_code == 201, p1.text
    p2 = client.post(
        "/api/v1/purchases",
        headers={**owner_a, "Idempotency-Key": "manual-purchase-key-1"},
        json=payload,
    )
    assert p2.status_code == 201
    assert p1.json()["id"] == p2.json()["id"]
    assert Decimal(p1.json()["total_amount"]) == Decimal("93000.00")
    assert p1.json()["inventory_posting_status"] == "posted_to_inventory"

    # Cross-tenant cancellation forbidden
    assert (
        client.post(
            f"/api/v1/purchases/{p1.json()['id']}/cancel",
            headers=owner_b,
            json={"reason": "Unauthorized cancel"},
        ).status_code
        == 403
    )
    with db_manager.session_factory() as db:
        assert len(db.scalars(select(Purchase)).all()) == 1
        assert len(db.scalars(select(PurchaseItem)).all()) == 1


@pytest.mark.unit
def test_migration_20261209_0013_upgrade_downgrade_isolated_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify 20261207_0012 <-> 20261209_0013 upgrade and downgrade cleanly on isolated SQLite."""
    db_file = tmp_path / "phase3_mig.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", sqlite_url)
    get_settings.cache_clear()
    assert get_settings().alembic_database_url == sqlite_url

    backend_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_root / "alembic.ini"))
    try:
        command.upgrade(cfg, "20261209_0013")
        eng = create_engine(sqlite_url)
        try:
            insp = sa_inspect(eng)
            tables = set(insp.get_table_names())
            assert {"purchases", "purchase_items"} <= tables
            ext_cols = {c["name"] for c in insp.get_columns("ocr_extractions")}
            assert {
                "extracted_discount_amount",
                "extracted_tax_amount",
                "extracted_additional_fee",
                "extracted_store_info",
                "extracted_notes",
            } <= ext_cols
            line_cols = {c["name"] for c in insp.get_columns("ocr_extraction_line_items")}
            assert {
                "extracted_unit",
                "corrected_unit",
                "extracted_expiry_date",
                "expiry_source",
                "entry_source",
            } <= line_cols
        finally:
            eng.dispose()

        command.downgrade(cfg, "20261207_0012")
        eng2 = create_engine(sqlite_url)
        try:
            tables2 = set(sa_inspect(eng2).get_table_names())
            assert "purchases" not in tables2
            assert "purchase_items" not in tables2
        finally:
            eng2.dispose()
    finally:
        get_settings.cache_clear()
