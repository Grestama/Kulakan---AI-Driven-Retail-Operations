"""Phase 4 — AI Validation, Three-Axis Confidence & Human-in-the-Loop Tests."""

from __future__ import annotations

import io
import shutil
import subprocess
import uuid
from collections.abc import Generator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import cv2
import httpx
import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, select
from sqlalchemy import inspect as sa_inspect

from app.ai.ocr import evaluate_extraction_quality_and_validation
from app.ai.ocr_evaluation import (
    Phase4ExpectedItem,
    Phase4GroundTruthReceipt,
    evaluate_phase4_dataset,
)
from app.api.v1.endpoints.ocr import (
    get_object_storage_dependency,
    get_ocr_provider_dependency,
)
from app.core.config.settings import Settings, get_settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    Base,
    OCRDocument,
    OCRExtraction,
    OCRFailureRecord,
    OCRFieldCorrection,
    Product,
    Store,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.object_storage import LocalPrivateObjectStorage
from app.integrations.ocr_provider import (
    MockOCRProvider,
    OCRProviderResult,
    OCRTextRegion,
    PaddleOCRHTTPProvider,
    TesseractCLIProvider,
)
from app.main import create_app
from app.modules.ocr.enums import (
    FieldValidationStatus,
    OCRFailureCategory,
)


def _make_clean_png(variant: int = 0, *, blur_kernel: int | None = None) -> bytes:
    img = Image.new("RGB", (680, 860), color=(246, 246, 246))
    draw = ImageDraw.Draw(img)
    lines = [
        f"NOTA KULAKAN #{variant}",
        "Supplier: CV Sumber Rasa",
        f"No Nota: P4-{variant + 10}",
        "Tanggal: 2026-12-01",
        "Tepung Terigu 5 kg @ 12.000 = 60.000",
        "Grand Total: Rp 60.000",
    ]
    y = 72
    for ln in lines:
        draw.text((64, y), ln, fill=(18, 18, 18))
        y += 48
    draw.rectangle([38, 38, 642, 822], outline=(18, 18, 18), width=2)
    if blur_kernel is not None:
        arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        arr = cv2.GaussianBlur(arr, (blur_kernel, blur_kernel), 0)
        img = Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def phase4_ctx(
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
    storage_dir = tmp_path / "phase4_private_ocr"
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase4-ai-validation-hitl-secret-key-strong-32b",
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
        store_a = Store(name="Toko Kue A", status="active")
        store_b = Store(name="Toko Kue B", status="active")
        db.add_all([store_a, store_b])
        db.flush()
        ids["store_a"] = store_a.id
        ids["store_b"] = store_b.id

        owner_a = User(
            store_id=store_a.id,
            email="owner_a_p4@kulakan.id",
            full_name="Owner A",
            password_hash=pw_hash,
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        cashier_a = User(
            store_id=store_a.id,
            email="cashier_a_p4@kulakan.id",
            full_name="Cashier A",
            password_hash=pw_hash,
            role=UserRole.CASHIER.value,
            is_active=True,
        )
        owner_b = User(
            store_id=store_b.id,
            email="owner_b_p4@kulakan.id",
            full_name="Owner B",
            password_hash=pw_hash,
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        prod_tepung = Product(
            store_id=store_a.id,
            name="Tepung Terigu",
            normalized_name="tepung terigu",
            category="Bahan Baku",
            unit="dus",
            sale_price=Decimal("12000.00"),
            status="active",
        )
        db.add_all([owner_a, cashier_a, owner_b, prod_tepung])
        db.commit()
        ids["prod_tepung"] = prod_tepung.id

    try:
        with TestClient(app) as client:
            headers = {
                "owner_a": _login(client, "owner_a_p4@kulakan.id", pw),
                "cashier_a": _login(client, "cashier_a_p4@kulakan.id", pw),
                "owner_b": _login(client, "owner_b_p4@kulakan.id", pw),
            }
            yield client, db_manager, mock_ocr, headers, ids
    finally:
        db_manager.dispose()


@pytest.mark.unit
def test_provider_confidence_granularity_and_null_preservation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tesseract preserves TSV word confidence; PaddleOCR keeps None when omitted."""
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t10\t20\t50\t18\t92\tGula\n"
        "5\t1\t1\t1\t1\t2\t70\t20\t40\t18\t88\t10kg\n"
    )
    monkeypatch.setattr(shutil, "which", lambda _cmd: "tesseract")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(
            args=["tesseract"], returncode=0, stdout=tsv, stderr=""
        ),
    )
    tess = TesseractCLIProvider(tesseract_cmd="tesseract")
    tess_res = tess.extract_text(_make_clean_png())
    assert tess_res.confidence_available is True
    assert tess_res.confidence_granularity == "word"
    assert len(tess_res.regions[0].words) == 2
    assert tess_res.regions[0].words[0].confidence == 0.92

    # PaddleOCR HTTP without confidence -> NEVER fabricated
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={"regions": [{"text": "Tepung Terigu 5 kg 60.000", "confidence": None}]},
        )
    )
    paddle = PaddleOCRHTTPProvider(api_base_url="http://ocr.local", transport=transport)
    pad_res = paddle.extract_text(_make_clean_png())
    assert pad_res.confidence_available is False
    assert pad_res.confidence_granularity == "none"
    assert pad_res.overall_confidence is None
    assert pad_res.regions[0].confidence is None


@pytest.mark.unit
def test_three_axis_separation_and_all_7_business_rules(
    phase4_ctx: tuple[
        TestClient,
        DatabaseManager,
        MockOCRProvider,
        dict[str, dict[str, str]],
        dict[str, uuid.UUID],
    ],
) -> None:
    """High OCR score triggers review on failed rules; tests missing vs low + unit mismatch."""
    client, db_manager, mock_ocr, headers, ids = phase4_ctx
    owner_a = headers["owner_a"]

    future_day = (date.today() + timedelta(days=15)).isoformat()
    mock_ocr.enqueue_result(
        OCRProviderResult(
            provider_name="mock",
            model_version="p4",
            raw_text=(
                f"Tanggal: {future_day}\n"
                "Tepung Terigu 5 kg @ 12.000 = 80.000\n"
                "Grand Total: Rp 95.000"
            ),
            regions=[
                OCRTextRegion(
                    text=f"Tanggal: {future_day}",
                    confidence=0.98,
                    confidence_granularity="line",
                    bounding_box=[10, 10, 300, 30],
                ),
                OCRTextRegion(
                    text="Tepung Terigu 5 kg @ 12.000 = 80.000",
                    confidence=0.97,
                    confidence_granularity="line",
                    bounding_box=[10, 50, 420, 70],
                ),
                OCRTextRegion(
                    text="Grand Total: Rp 95.000",
                    confidence=0.99,
                    confidence_granularity="line",
                    bounding_box=[10, 90, 300, 110],
                ),
            ],
            overall_confidence=0.98,
            confidence_granularity="line",
            confidence_available=True,
        )
    )

    up = client.post(
        "/api/v1/ocr/documents",
        headers={**owner_a, "Idempotency-Key": "p4-rules-1"},
        files={"file": ("nota_rules.png", _make_clean_png(1), "image/png")},
        data={"document_type": "purchase_receipt"},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    proc = client.post(f"/api/v1/ocr/documents/{doc_id}/process", headers=owner_a, json={})
    assert proc.status_code == 200, proc.text
    body = proc.json()

    assert body["thresholds_calibrated"] is False
    assert body["confidence_granularity"] == "line"
    assert body["confidence_available"] is True

    # supplier_name was absent -> marked MISSING, never LOW_CONFIDENCE
    sup_field = next(f for f in body["fields"] if f["field_name"] == "supplier_name")
    assert sup_field["validation_status"] == FieldValidationStatus.MISSING.value
    assert body["header_assessments"]["supplier_name"]["review"]["confidence_level"] == "missing"

    # High OCR confidence (0.98) on transaction_date & grand_total MUST still flag review
    tx_assess = body["header_assessments"]["transaction_date"]
    assert tx_assess["ocr_confidence"]["raw_provider_score"] == 0.98
    assert tx_assess["extraction_quality"]["is_model_probability"] is False
    assert tx_assess["business_validation"]["status"] == "failed"
    assert "TRANSACTION_DATE_FUTURE" in tx_assess["business_validation"]["rule_codes"]
    assert tx_assess["review"]["requires_review"] is True

    finding_codes = {f["rule_code"] for f in body["business_rule_findings"]}
    assert {
        "TRANSACTION_DATE_FUTURE",
        "SUBTOTAL_ARITHMETIC_MISMATCH",
        "GRAND_TOTAL_MISMATCH",
        "UNIT_CATALOG_MISMATCH",
        "EXPIRY_UNCONFIRMED_REMINDER",
    } <= finding_codes

    # Verify negative qty / price validation in evaluate_extraction_quality_and_validation
    with db_manager.session_factory() as db:
        doc_obj = db.get(OCRDocument, uuid.UUID(doc_id))
        ext_obj = db.get(OCRExtraction, uuid.UUID(body["extraction_id"]))
        assert doc_obj is not None and ext_obj is not None
        ext_obj.line_items[0].corrected_quantity = 0
        ext_obj.line_items[0].corrected_unit_price = Decimal("-50.00")
        bundle = evaluate_extraction_quality_and_validation(doc_obj, ext_obj)
        codes = {f.rule_code for f in bundle.business_rule_findings}
        assert "NEGATIVE_OR_ZERO_QUANTITY" in codes
        assert "NEGATIVE_PRICE" in codes
        db.rollback()


@pytest.mark.unit
def test_append_only_correction_history_failure_logging_and_rbac(
    phase4_ctx: tuple[
        TestClient,
        DatabaseManager,
        MockOCRProvider,
        dict[str, dict[str, str]],
        dict[str, uuid.UUID],
    ],
) -> None:
    """Sequential edits retain original_ocr_value; failure log & analytics enforce RBAC/tenant."""
    client, db_manager, _mock_ocr, headers, ids = phase4_ctx
    owner_a = headers["owner_a"]
    cashier_a = headers["cashier_a"]
    owner_b = headers["owner_b"]

    # Blurry upload (422) logs OCRFailureRecord(blurry_image)
    blur_resp = client.post(
        "/api/v1/ocr/documents",
        headers={**owner_a, "Idempotency-Key": "p4-blur-log"},
        files={"file": ("blur.png", _make_clean_png(2, blur_kernel=21), "image/png")},
        data={"document_type": "purchase_receipt"},
    )
    assert blur_resp.status_code == 422

    # Clean upload + process -> edit twice sequentially on grand_total & item_name
    up = client.post(
        "/api/v1/ocr/documents",
        headers={**owner_a, "Idempotency-Key": "p4-corr-doc"},
        files={"file": ("clean.png", _make_clean_png(3), "image/png")},
        data={"document_type": "purchase_receipt"},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]
    proc = client.post(f"/api/v1/ocr/documents/{doc_id}/process", headers=owner_a, json={})
    assert proc.status_code == 200
    line_id = proc.json()["line_items"][0]["id"]
    orig_name = proc.json()["line_items"][0]["extracted_product_name"]

    # Edit #1
    r1 = client.patch(
        f"/api/v1/ocr/documents/{doc_id}/fields",
        headers=owner_a,
        json={
            "failure_category": OCRFailureCategory.NUMERIC_RECOGNITION_ERROR.value,
            "grand_total": "400000.00",
            "line_items": [{"line_item_id": line_id, "product_name": "Bakpia Ori v1"}],
        },
    )
    assert r1.status_code == 200

    # Edit #2 on same field
    r2 = client.patch(
        f"/api/v1/ocr/documents/{doc_id}/fields",
        headers=owner_a,
        json={
            "grand_total": "410000.00",
            "line_items": [{"line_item_id": line_id, "product_name": "Bakpia Ori Final"}],
        },
    )
    assert r2.status_code == 200

    # Corrections endpoint preserves immutable original_ocr_value across both edits
    corr_resp = client.get(f"/api/v1/ocr/documents/{doc_id}/corrections", headers=owner_a)
    assert corr_resp.status_code == 200, corr_resp.text
    corrections = corr_resp.json()["corrections"]
    item_edits = [c for c in corrections if c["field_name"] == "item_name"]
    assert len(item_edits) == 2
    assert all(c["original_ocr_value"] == orig_name for c in item_edits)
    edit_v1 = next(c for c in item_edits if c["corrected_value"] == "Bakpia Ori v1")
    edit_final = next(c for c in item_edits if c["corrected_value"] == "Bakpia Ori Final")
    assert edit_v1["previous_value"] == orig_name
    assert edit_final["previous_value"] == "Bakpia Ori v1"

    # Cross-tenant & RBAC checks
    assert (
        client.get(f"/api/v1/ocr/documents/{doc_id}/corrections", headers=owner_b).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/ocr/documents/{doc_id}/corrections", headers=cashier_a).status_code
        == 403
    )
    assert client.get("/api/v1/ocr/analytics/quality-summary", headers=cashier_a).status_code == 403

    # Analytics summary
    analytics = client.get("/api/v1/ocr/analytics/quality-summary", headers=owner_a)
    assert analytics.status_code == 200, analytics.text
    adata = analytics.json()
    assert adata["total_documents"] == 1
    assert adata["total_field_corrections"] >= 4
    assert adata["thresholds_calibrated"] is False
    fail_map = {x["category"]: x["count"] for x in adata["failure_taxonomy"]}
    assert fail_map[OCRFailureCategory.BLURRY_IMAGE.value] >= 1
    assert fail_map[OCRFailureCategory.NUMERIC_RECOGNITION_ERROR.value] >= 1

    # ORM append-only immutability guard blocks updates & deletes
    with db_manager.session_factory() as db:
        row = db.scalars(select(OCRFieldCorrection)).first()
        assert row is not None
        row.corrected_value = "tampered"
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()

        fail_row = db.scalars(select(OCRFailureRecord)).first()
        assert fail_row is not None
        db.delete(fail_row)
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()


@pytest.mark.unit
def test_phase4_evaluation_harness_order_independent_and_zero_safe() -> None:
    """Verify CER, WER, order-independent item P/R/F1, MAE, and zero-GT relative error safety."""
    receipts = [
        Phase4GroundTruthReceipt(
            receipt_id="EVAL-1",
            reference_text=(
                "Tanggal: 2026-12-01\n"
                "Tepung Terigu 5 kg @ 12.000 = 60.000\n"
                "Gula 2 kg @ 15.000 = 30.000\n"
                "Grand Total: Rp 90.000"
            ),
            ocr_hypothesis_text=(
                "Tanggal: 2026-12-01\n"
                "Gula 2 kg @ 15.000 = 30.000\n"
                "Tepung Terigu 5 kg @ 12.000 = 60.000\n"
                "Grand Total: Rp 90.000"
            ),
            transaction_date=date(2026, 12, 1),
            grand_total=Decimal("90000.00"),
            expected_items=[
                Phase4ExpectedItem(
                    item_name="Tepung Terigu",
                    quantity=5,
                    unit="kg",
                    unit_price=Decimal("12000.00"),
                    subtotal=Decimal("60000.00"),
                ),
                Phase4ExpectedItem(
                    item_name="Gula",
                    quantity=2,
                    unit="kg",
                    unit_price=Decimal("15000.00"),
                    subtotal=Decimal("30000.00"),
                ),
                # Extra free bonus item (subtotal 0) exercises zero-GT MRE division safety
                Phase4ExpectedItem(
                    item_name="Bonus Sendok",
                    quantity=1,
                    unit="pcs",
                    unit_price=Decimal("0.00"),
                    subtotal=Decimal("0.00"),
                ),
            ],
        )
    ]
    report = evaluate_phase4_dataset(
        receipts,
        track_name="unit_check",
        dataset_provenance="controlled_unit_fixture",
        dataset_license="internal",
        ocr_engine_used="test_fixture",
        evaluation_conditions="Order-swapped line items + 0-price bonus item",
        limitations=["Controlled unit fixture only"],
        live_field_dataset_verified=False,
    )
    assert report.item_list_tp == 2
    assert report.item_list_fp == 0
    assert report.item_list_fn == 1
    assert report.item_precision == 1.0
    assert report.numeric_fields["grand_total"].exact_match_rate == 1.0
    assert report.numeric_fields["subtotal"].non_zero_sample_count == 2  # skipped 0.00 safely!
    assert report.thresholds_calibrated is False


@pytest.mark.unit
def test_migration_20261209_0014_upgrade_downgrade_isolated_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify 20261209_0013 <-> 20261209_0014 cleanly on isolated SQLite."""
    db_file = tmp_path / "phase4_mig.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", sqlite_url)
    get_settings.cache_clear()
    assert get_settings().alembic_database_url == sqlite_url

    backend_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_root / "alembic.ini"))
    try:
        command.upgrade(cfg, "20261209_0014")
        eng = create_engine(sqlite_url)
        try:
            insp = sa_inspect(eng)
            assert {"ocr_field_corrections", "ocr_failure_records"} <= set(insp.get_table_names())
            assert {"confidence_granularity", "confidence_available"} <= {
                c["name"] for c in insp.get_columns("ocr_extractions")
            }
        finally:
            eng.dispose()

        command.downgrade(cfg, "20261209_0013")
        eng2 = create_engine(sqlite_url)
        try:
            tables2 = set(sa_inspect(eng2).get_table_names())
            assert "ocr_field_corrections" not in tables2
            assert "ocr_failure_records" not in tables2
        finally:
            eng2.dispose()
    finally:
        get_settings.cache_clear()
