"""Phase 12 unit & API tests: Smart Receipt, Data Foundation, Jejak Nota & Decision Log."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.api.v1.endpoints.ocr import get_object_storage_dependency, get_ocr_provider_dependency
from app.core.config.settings import Settings, get_settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.base import Base
from app.db.models.audit_log import AuditLog
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.product import Product
from app.db.models.product_alias import ProductAlias
from app.db.models.purchase import Purchase
from app.db.models.store import Store
from app.db.models.user import User
from app.db.session import DatabaseManager
from app.integrations.object_storage import LocalPrivateObjectStorage
from app.integrations.ocr_provider import MockOCRProvider, OCRProviderResult
from app.main import create_app
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, to_business_date


def _make_receipt_png(seed: int = 1) -> bytes:
    img = Image.new("RGB", (900, 1200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    for idx in range(18):
        y = 40 + idx * 55
        draw.rectangle([40, y, 860, y + 18], fill=(20, 20, 20))
        draw.text((60, y + 2), f"NOTA BELANJA DAPUR KULAKAN #{seed}-{idx}", fill=(240, 240, 240))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _login(client: TestClient, email: str, password: str = "Phase12Pass!123") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.unit
def test_phase12_smart_receipt_validation_alias_idempotency_rollback_traceability_and_decision_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "phase12.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", db_url)
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=db_url,
        database_direct_url=db_url,
        storage_provider="local",
        storage_local_root=str(tmp_path / "private_ocr"),
        ocr_provider="mock",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(bind=db_manager.engine)
    storage = LocalPrivateObjectStorage(tmp_path / "private_ocr")
    mock_ocr = MockOCRProvider()

    app = create_app(settings=settings, db_manager=db_manager)
    app.dependency_overrides[get_object_storage_dependency] = lambda: storage
    app.dependency_overrides[get_ocr_provider_dependency] = lambda: mock_ocr

    today = to_business_date(datetime.now(UTC), DEFAULT_BUSINESS_TIMEZONE)
    with db_manager.session_factory() as db:
        store_a = Store(name="Dapur Sate Kulakan", status="active")
        store_b = Store(name="Toko Sebelah", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        owner_a = User(
            store_id=store_a.id,
            email="owner.a@phase12.kulakan.id",
            full_name="Pemilik Dapur A",
            password_hash=hash_password("Phase12Pass!123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        owner_b = User(
            store_id=store_b.id,
            email="owner.b@phase12.kulakan.id",
            full_name="Pemilik Toko B",
            password_hash=hash_password("Phase12Pass!123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        ayam = Product(
            store_id=store_a.id,
            name="Ayam Fillet Segar",
            normalized_name="ayam fillet segar",
            category="Protein",
            catalog_type="ingredient",
            unit="gram",
            sale_price=Decimal("0.00"),
            shelf_life_days=3,
            min_stock_threshold=2000,
            target_stock_level=5000,
            status="active",
        )
        inactive_prod = Product(
            store_id=store_a.id,
            name="Bahan Nonaktif",
            normalized_name="bahan nonaktif",
            category="Lainnya",
            catalog_type="ingredient",
            unit="pcs",
            sale_price=Decimal("0.00"),
            status="inactive",
        )
        db.add_all([owner_a, owner_b, ayam, inactive_prod])
        db.commit()
        store_a_id = store_a.id
        ayam_id = ayam.id
        inactive_id = inactive_prod.id

    with TestClient(app) as client:
        h_a = _login(client, "owner.a@phase12.kulakan.id")
        h_b = _login(client, "owner.b@phase12.kulakan.id")

        # 1. Store business profile separation
        # (culinary store hides consignment without deleting data)
        prof_put = client.put(
            "/api/v1/settings/profile",
            headers=h_a,
            json={
                "business_type": "culinary",
                "consignment_enabled": False,
                "expiry_usable_until_policy": "strict_before_expiry",
            },
        )
        assert prof_put.status_code == 200, prof_put.text
        assert prof_put.json()["business_type"] == "culinary"
        assert prof_put.json()["consignment_enabled"] is False
        assert prof_put.json()["expiry_usable_until_policy"] == "strict_before_expiry"

        # 2. Upload + Process receipt with raw alias "AYM FLT" & arithmetic mismatch
        mock_ocr.enqueue_result(
            OCRProviderResult(
                provider_name="mock",
                raw_text=(
                    "NOTA PASAR PAGI\n"
                    f"Tanggal: {today.isoformat()}\n"
                    "No Nota: NP-1201\n"
                    "AYM FLT  2  35.000  80.000\n"
                    "Grand Total: Rp 80.000"
                ),
                regions=[],
                overall_confidence=0.81,
            )
        )
        up = client.post(
            "/api/v1/ocr/documents",
            headers={**h_a, "Idempotency-Key": "p12-doc-1"},
            files={"file": ("nota1.png", _make_receipt_png(1), "image/png")},
            data={"document_type": "purchase_receipt"},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]

        proc = client.post(f"/api/v1/ocr/documents/{doc_id}/process", headers=h_a, json={})
        assert proc.status_code == 200, proc.text
        ext = proc.json()
        det = ext["deterministic_validation"]
        assert det is not None
        assert det["overall_status"] in {"needs_review", "missing_information"}
        rule_codes = {iss["rule_code"] for iss in det["issues"]}
        assert "MISSING_SUPPLIER_INFO" in rule_codes
        assert "UNMAPPED_PRODUCT" in rule_codes
        assert "LINE_SUBTOTAL_MISMATCH" in rule_codes

        line_id = ext["line_items"][0]["id"]

        # 3. Quick-create store-owned supplier contact directly from receipt (NO supplier account!)
        sup_resp = client.post(
            f"/api/v1/ocr/documents/{doc_id}/quick-supplier",
            headers=h_a,
            json={"name": "Agen Ayam Pasar Beringharjo", "phone": "08123456789"},
        )
        assert sup_resp.status_code == 200, sup_resp.text
        assert sup_resp.json()["matched_supplier_id"] is not None

        # 4. Owner corrects line item (maps product, fixes unit to kg & subtotal to 70000)
        patch_resp = client.patch(
            f"/api/v1/ocr/documents/{doc_id}/fields",
            headers=h_a,
            json={
                "grand_total": "70000.00",
                "line_items": [
                    {
                        "line_item_id": line_id,
                        "quantity": 2,
                        "unit": "kg",
                        "unit_price": "35000.00",
                        "line_total": "70000.00",
                        "matched_product_id": str(ayam_id),
                    }
                ],
                "reason": "Koreksi subtotal & pemetaan ke Ayam Fillet Segar",
            },
        )
        assert patch_resp.status_code == 200, patch_resp.text

        # 5. Apply default shelf-life estimate -> MUST be unconfirmed estimate (never verified fact)
        est_resp = client.post(
            f"/api/v1/ocr/documents/{doc_id}/line-items/{line_id}/apply-default-shelf-life",
            headers=h_a,
        )
        assert est_resp.status_code == 200, est_resp.text
        est_line = est_resp.json()["line_items"][0]
        assert est_line["expiry_source"] == "default_shelf_life_estimated"
        assert est_line["expiry_confirmed"] is False
        assert est_line["expiration_date"] == (today + timedelta(days=3)).isoformat()
        est_rules = {
            iss["rule_code"] for iss in est_resp.json()["deterministic_validation"]["issues"]
        }
        assert "UNCONFIRMED_ESTIMATED_EXPIRY" in est_rules

        # 6. Approve with Idempotency-Key -> atomically creates Purchase + Batch + ProductAlias
        app_resp = client.post(
            f"/api/v1/ocr/documents/{doc_id}/approve",
            headers={**h_a, "Idempotency-Key": "approve-p12-1"},
            json={
                "document_type": "purchase_receipt",
                "post_to_downstream": True,
                "save_confirmed_aliases": True,
                "approval_note": "Disetujui pemilik dapur",
            },
        )
        assert app_resp.status_code == 200, app_resp.text
        assert app_resp.json()["idempotent_replay"] is False
        batch_id = app_resp.json()["document"]["downstream_reference_id"]
        assert batch_id is not None

        # 7. Double-approve with SAME Idempotency-Key -> idempotent replay, ZERO duplicate batches
        replay = client.post(
            f"/api/v1/ocr/documents/{doc_id}/approve",
            headers={**h_a, "Idempotency-Key": "approve-p12-1"},
            json={"document_type": "purchase_receipt", "post_to_downstream": True},
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotent_replay"] is True

        with db_manager.session_factory() as db:
            batches = list(
                db.scalars(
                    select(InventoryBatch).where(InventoryBatch.store_id == store_a_id)
                ).all()
            )
            assert len(batches) == 1
            assert batches[0].remaining_quantity == 2000  # 2 kg -> 2000 gram!
            assert batches[0].expiry_source == "default_shelf_life_estimated"
            assert batches[0].expiry_confirmed is False
            aliases = list(
                db.scalars(select(ProductAlias).where(ProductAlias.product_id == ayam_id)).all()
            )
            assert any("aym flt" in a.normalized_alias for a in aliases)

        # 8. Jejak Nota traceability:
        # Batch -> Purchase -> OCR Receipt -> Corrections -> Approvals
        trace = client.get(f"/api/v1/traceability/batches/{batch_id}", headers=h_a)
        assert trace.status_code == 200, trace.text
        tj = trace.json()
        assert tj["evidence_complete"] is True
        assert tj["batch"]["batch_id"] == batch_id
        assert tj["purchase"] is not None
        assert tj["receipt"]["document_id"] == doc_id
        assert len(tj["corrections"]) >= 1
        assert len(tj["approval_logs"]) >= 1

        # Cross-tenant Jejak Nota MUST return 403
        cross_trace = client.get(f"/api/v1/traceability/batches/{batch_id}", headers=h_b)
        assert cross_trace.status_code == 403

        # 9. Atomic rollback test: inactive product MUST fail cleanly (0 partial Purchase/Batch)
        mock_ocr.enqueue_result(
            OCRProviderResult(
                provider_name="mock",
                raw_text=(
                    f"NOTA\nTanggal: {today.isoformat()}\n"
                    "Bahan Nonaktif 3 x 10.000 = 30.000\nTotal 30.000"
                ),
                regions=[],
                overall_confidence=0.9,
            )
        )
        up2 = client.post(
            "/api/v1/ocr/documents",
            headers={**h_a, "Idempotency-Key": "p12-doc-rollback"},
            files={"file": ("nota2.png", _make_receipt_png(2), "image/png")},
            data={"document_type": "purchase_receipt"},
        )
        doc2_id = up2.json()["id"]
        proc2 = client.post(f"/api/v1/ocr/documents/{doc2_id}/process", headers=h_a, json={})
        line2_id = proc2.json()["line_items"][0]["id"]
        client.patch(
            f"/api/v1/ocr/documents/{doc2_id}/fields",
            headers=h_a,
            json={
                "line_items": [{"line_item_id": line2_id, "matched_product_id": str(inactive_id)}]
            },
        )
        fail_app = client.post(
            f"/api/v1/ocr/documents/{doc2_id}/approve",
            headers=h_a,
            json={"document_type": "purchase_receipt", "post_to_downstream": True},
        )
        assert fail_app.status_code == 409  # Inactive product rejected
        with db_manager.session_factory() as db:
            purchases = list(
                db.scalars(select(Purchase).where(Purchase.store_id == store_a_id)).all()
            )
            assert len(purchases) == 1  # Zero partial purchase created for doc2!

        # 10. Decision Log endpoint + Append-Only AuditLog immutability enforcement
        dlog = client.get("/api/v1/audit-logs/decision-log", headers=h_a)
        assert dlog.status_code == 200, dlog.text
        djson = dlog.json()
        assert djson["total"] >= 4
        assert len(djson["supported_categories"]) == 12
        cats_seen = {item["decision_category"] for item in djson["items"]}
        assert {"receipt_uploaded", "purchase_approved", "batch_generated"}.issubset(cats_seen)

        # Direct ORM UPDATE or DELETE on AuditLog MUST be blocked
        with db_manager.session_factory() as db:
            first_log = db.scalars(select(AuditLog).where(AuditLog.store_id == store_a_id)).first()
            assert first_log is not None
            first_log.action = "tampered.action"
            with pytest.raises(ValueError, match="append-only"):
                db.flush()
            db.rollback()

            first_log2 = db.scalars(select(AuditLog).where(AuditLog.store_id == store_a_id)).first()
            assert first_log2 is not None
            db.delete(first_log2)
            with pytest.raises(ValueError, match="append-only"):
                db.flush()
            db.rollback()

    db_manager.dispose()
