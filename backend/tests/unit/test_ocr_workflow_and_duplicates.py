"""Unit tests for Subphases 10.7–10.8 OCR Verification, Downstream Posting & Duplicate Detection."""

import io
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import (
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    InventoryBatch,
    Product,
    StockMovement,
    Store,
    Supplier,
    SupplierProduct,
    User,
)
from app.integrations.object_storage import LocalPrivateObjectStorage
from app.integrations.ocr_provider import MockOCRProvider, OCRProviderResult, OCRTextRegion
from app.modules.consignment.schemas import ExpirationStatus
from app.modules.ocr.enums import (
    DownstreamPostingStatus,
    DuplicateDocumentStatus,
    DuplicateMatchReviewStatus,
    OCRDocumentStatus,
    OCRDocumentType,
)
from app.modules.ocr.exceptions import InvalidOCRStateError
from app.modules.ocr.schemas import (
    ApproveOCRDocumentRequest,
    LineItemCorrectionInput,
    RejectOCRDocumentRequest,
    ReviewDuplicateMatchRequest,
    SubmitVerificationRequest,
    UpdateOCRFieldsRequest,
)
from app.modules.ocr.service import OCRService
from app.shared.exceptions.base import ConflictError


def _create_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _make_clean_receipt_png(*, variant: int = 0) -> bytes:
    img = Image.new("RGB", (640, 820), color=(248, 248, 248))
    draw = ImageDraw.Draw(img)
    lines = [
        f"NOTA PEMBELIAN #{variant}",
        "Supplier: Bakpia Pathok Sentosa",
        f"No Nota: INV-2026-00{variant + 1}",
        "Tanggal: 29 November 2026",
        "----------------------------------",
        "Bakpia Kacang Hijau  10 x 25.000 = 250.000",
        "Grand Total: Rp 250.000",
    ]
    y = 70 + (variant * 5)
    for line in lines:
        draw.text((60, y), line, fill=(18, 18, 18))
        y += 45
    draw.rectangle([40, 40, 600, 760], outline=(35, 35, 35), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.unit
def test_six_layer_separation_corrections_approval_downstream_posting_and_rollback(
    tmp_path: Path,
) -> None:
    engine, session_factory = _create_db()
    storage = LocalPrivateObjectStorage(tmp_path / "private_ocr")
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        storage_provider="local",
        storage_local_root=str(tmp_path / "private_ocr"),
        ocr_provider="mock",
    )

    try:
        with session_factory() as db:
            store = Store(name="Toko Oleh-Oleh Tugu", status="active")
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="owner_tugu@kulakan.id",
                full_name="Pemilik Tugu",
                password_hash="hashed",
                role=UserRole.STORE_OWNER.value,
                is_active=True,
            )
            p_active = Product(
                store_id=store.id,
                name="Bakpia Kacang Hijau",
                normalized_name="bakpia kacang hijau",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("25000.00"),
                status="active",
            )
            p_inactive = Product(
                store_id=store.id,
                name="Bakpia Musiman",
                normalized_name="bakpia musiman",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("30000.00"),
                status="inactive",
            )
            supplier = Supplier(
                store_id=store.id,
                supplier_code="SUP-TUGU-01",
                name="Bakpia Pathok Sentosa",
                normalized_name="bakpia pathok sentosa",
                cooperation_status="active",
            )
            db.add_all([owner, p_active, p_inactive, supplier])
            db.flush()

            agreement = ConsignmentAgreement(
                store_id=store.id,
                supplier_id=supplier.id,
                agreement_number="AGR-2026-01",
                terms_summary="Bagi hasil 80/20",
                terms_data={"commission_pct": 20},
                effective_from=date(2026, 1, 1),
                effective_until=date(2026, 12, 31),
                status="active",
                version=1,
            )
            link = SupplierProduct(
                store_id=store.id,
                supplier_id=supplier.id,
                product_id=p_active.id,
                relationship_status="active",
            )
            db.add_all([agreement, link])
            db.commit()

            actor = AuthContext(
                user_id=owner.id,
                session_id=uuid.uuid4(),
                email=owner.email,
                full_name=owner.full_name,
                role=UserRole.STORE_OWNER,
                store_id=store.id,
                is_active=True,
                permissions=get_permissions_for_role(UserRole.STORE_OWNER),
            )

            mock_ocr = MockOCRProvider()
            for res in [
                # Response 1: Purchase receipt with wrong OCR total (needs manual fix)
                OCRProviderResult(
                    provider_name="mock",
                    raw_text=(
                        "NOTA PEMBELIAN\n"
                        "Supplier: Bakpia Pathok Sentosa\n"
                        "No Nota: INV-2026-101\n"
                        "Tanggal: 29 November 2026\n"
                        "Bakpia Kacang Hijau  10  25.000  240.000\n"
                        "Grand Total: Rp 240.000"
                    ),
                    regions=[
                        OCRTextRegion(text="NOTA PEMBELIAN", confidence=0.98, line_index=0),
                        OCRTextRegion(
                            text="Supplier: Bakpia Pathok Sentosa", confidence=0.95, line_index=1
                        ),
                        OCRTextRegion(text="No Nota: INV-2026-101", confidence=0.96, line_index=2),
                        OCRTextRegion(
                            text="Tanggal: 29 November 2026", confidence=0.97, line_index=3
                        ),
                        OCRTextRegion(
                            text="Bakpia Kacang Hijau  10  25.000  240.000",
                            confidence=0.72,
                            line_index=4,
                        ),
                        OCRTextRegion(
                            text="Grand Total: Rp 240.000", confidence=0.80, line_index=5
                        ),
                    ],
                    overall_confidence=0.89,
                ),
                # Response 2: Consignment handover receipt
                OCRProviderResult(
                    provider_name="mock",
                    raw_text=(
                        "SERAH TERIMA TITIPAN KONSINYASI\n"
                        "Supplier: Bakpia Pathok Sentosa\n"
                        "No Nota: KNS-2026-009\n"
                        "Tanggal: 29 November 2026\n"
                        "Bakpia Kacang Hijau  15 x 25.000 = 375.000\n"
                        "Grand Total: Rp 375.000"
                    ),
                    regions=[],
                    overall_confidence=0.94,
                ),
                # Response 3: Expense receipt (Phase 11 handoff)
                OCRProviderResult(
                    provider_name="mock",
                    raw_text=(
                        "KWITANSI BIAYA PENGELUARAN LISTRIK\n"
                        "No Nota: EXP-2026-01\n"
                        "Tanggal: 29 November 2026\n"
                        "Grand Total: Rp 450.000"
                    ),
                    regions=[],
                    overall_confidence=0.92,
                ),
                # Response 4: Atomic rollback purchase receipt (valid item + inactive product)
                OCRProviderResult(
                    provider_name="mock",
                    raw_text=(
                        "NOTA PEMBELIAN\n"
                        "No Nota: INV-ROLLBACK-01\n"
                        "Tanggal: 29 November 2026\n"
                        "Bakpia Kacang Hijau  5 x 25.000 = 125.000\n"
                        "Grand Total: Rp 125.000"
                    ),
                    regions=[],
                    overall_confidence=0.95,
                ),
            ]:
                mock_ocr.enqueue_result(res)
            svc = OCRService(
                db,
                settings=settings,
                storage_provider=storage,
                ocr_provider=mock_ocr,
            )

            # 1) Purchase Receipt: Upload -> Process -> Verify unapproved writes ZERO inventory!
            doc1 = svc.upload_document(
                actor,
                file_bytes=_make_clean_receipt_png(variant=0),
                filename="nota_beli_1.png",
                declared_mime_type="image/png",
                idempotency_key="idem-purchase-1",
            )
            assert doc1.processing_status == OCRDocumentStatus.UPLOADED
            ext1 = svc.process_document(actor, doc1.id)
            assert ext1.document.processing_status == OCRDocumentStatus.NEEDS_REVIEW
            assert ext1.arithmetic_valid is False
            assert len(db.scalars(select(InventoryBatch)).all()) == 0

            # Capture immutable raw OCR before human edit
            raw_before = svc.get_raw_extraction(actor, doc1.id)
            assert "240.000" in (raw_before.raw_extracted_text or "")

            # Human corrects line total + grand total
            line1 = ext1.line_items[0]
            edited = svc.update_extracted_data(
                actor,
                doc1.id,
                UpdateOCRFieldsRequest(
                    grand_total=Decimal("250000.00"),
                    line_items=[
                        LineItemCorrectionInput(
                            line_item_id=line1.id,
                            line_total=Decimal("250000.00"),
                            matched_product_id=p_active.id,
                        )
                    ],
                    reason="Koreksi salah baca digit 4 -> 5",
                ),
            )
            assert edited.arithmetic_valid is True
            assert edited.effective_grand_total == Decimal("250000.00")
            assert edited.extracted_grand_total == Decimal("240000.00")  # Raw preserved!
            raw_after = svc.get_raw_extraction(actor, doc1.id)
            assert raw_after.raw_extracted_text == raw_before.raw_extracted_text

            # Submit verification -> STILL zero inventory batches!
            verified = svc.submit_verification(
                actor,
                doc1.id,
                SubmitVerificationRequest(notes="Sudah dicek fisik"),
            )
            assert verified.document.verified_at is not None
            assert len(db.scalars(select(InventoryBatch)).all()) == 0

            # Approve + post to Phase 6 -> creates pending_inspection batch (no invented expiry!)
            approved1 = svc.approve_document(
                actor,
                doc1.id,
                ApproveOCRDocumentRequest(
                    document_type=OCRDocumentType.PURCHASE_RECEIPT,
                    post_to_downstream=True,
                    approval_note="Disetujui pemilik toko",
                ),
            )
            assert approved1.document.processing_status == OCRDocumentStatus.APPROVED
            assert (
                approved1.document.downstream_posting_status
                == DownstreamPostingStatus.POSTED_TO_INVENTORY
            )
            batches = list(db.scalars(select(InventoryBatch)).all())
            assert len(batches) == 1
            assert batches[0].product_id == p_active.id
            assert batches[0].initial_quantity == 10
            assert batches[0].expiry_date is None  # NEVER fabricated!
            assert batches[0].expiration_status == ExpirationStatus.UNKNOWN_NEEDS_INSPECTION.value
            assert batches[0].status == "pending_inspection"
            movements = list(db.scalars(select(StockMovement)).all())
            assert len(movements) == 1

            # 2) Consignment Handover: Approve + post -> creates Phase 5 DRAFT ConsignmentReceipt
            doc2 = svc.upload_document(
                actor,
                file_bytes=_make_clean_receipt_png(variant=1),
                filename="nota_konsinyasi.png",
                declared_mime_type="image/png",
            )
            svc.process_document(actor, doc2.id)
            approved2 = svc.approve_document(
                actor,
                doc2.id,
                ApproveOCRDocumentRequest(
                    document_type=OCRDocumentType.CONSIGNMENT_HANDOVER,
                    post_to_downstream=True,
                    consignment_agreement_id=agreement.id,
                ),
            )
            assert (
                approved2.document.downstream_posting_status
                == DownstreamPostingStatus.POSTED_TO_CONSIGNMENT
            )
            receipts = list(db.scalars(select(ConsignmentReceipt)).all())
            assert len(receipts) == 1
            assert receipts[0].status == "draft"  # Human confirmation still enforced in Phase 5!
            assert receipts[0].supplier_id == supplier.id

            # 3) Expense Receipt -> cleanly hands off to Phase 11 boundary without Phase 11 tables
            doc3 = svc.upload_document(
                actor,
                file_bytes=_make_clean_receipt_png(variant=2),
                filename="kwitansi_listrik.png",
                declared_mime_type="image/png",
            )
            svc.process_document(actor, doc3.id)
            approved3 = svc.approve_document(
                actor,
                doc3.id,
                ApproveOCRDocumentRequest(
                    document_type=OCRDocumentType.EXPENSE_RECEIPT,
                    post_to_downstream=True,
                ),
            )
            assert (
                approved3.document.downstream_posting_status
                == DownstreamPostingStatus.READY_FOR_EXPENSE_PHASE11
            )

            # 4) Atomic Rollback Check: if item #2 fails Phase 6 validation (inactive product),
            # item #1's batch MUST also roll back AND document MUST remain needs_review!
            doc4 = svc.upload_document(
                actor,
                file_bytes=_make_clean_receipt_png(variant=3),
                filename="nota_rollback.png",
                declared_mime_type="image/png",
            )
            svc.process_document(actor, doc4.id)
            svc.update_extracted_data(
                actor,
                doc4.id,
                UpdateOCRFieldsRequest(
                    line_items=[
                        LineItemCorrectionInput(
                            product_name="Bakpia Musiman",
                            quantity=3,
                            unit_price=Decimal("30000.00"),
                            matched_product_id=p_inactive.id,
                        )
                    ]
                ),
            )
            batch_count_before = len(db.scalars(select(InventoryBatch)).all())
            with pytest.raises(ConflictError):
                svc.approve_document(
                    actor,
                    doc4.id,
                    ApproveOCRDocumentRequest(
                        document_type=OCRDocumentType.PURCHASE_RECEIPT,
                        post_to_downstream=True,
                    ),
                )
            assert len(db.scalars(select(InventoryBatch)).all()) == batch_count_before
            reloaded4 = svc.get_document(actor, doc4.id)
            assert reloaded4.processing_status == OCRDocumentStatus.NEEDS_REVIEW

            # Rejection cleanly blocks approval and creates zero records
            rejected4 = svc.reject_document(
                actor,
                doc4.id,
                RejectOCRDocumentRequest(reason="Produk tidak aktif / nota salah kirim"),
            )
            assert rejected4.processing_status == OCRDocumentStatus.REJECTED
            with pytest.raises(InvalidOCRStateError):
                svc.approve_document(
                    actor,
                    doc4.id,
                    ApproveOCRDocumentRequest(document_type=OCRDocumentType.PURCHASE_RECEIPT),
                )
    finally:
        engine.dispose()


@pytest.mark.unit
def test_duplicate_detection_exact_logical_anti_false_positive_and_human_review(
    tmp_path: Path,
) -> None:
    engine, session_factory = _create_db()
    storage = LocalPrivateObjectStorage(tmp_path / "dup_ocr")
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        storage_provider="local",
        storage_local_root=str(tmp_path / "dup_ocr"),
        ocr_provider="mock",
    )
    try:
        with session_factory() as db:
            store = Store(name="Toko Malioboro", status="active")
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="owner_dup@kulakan.id",
                full_name="Pemilik",
                password_hash="hashed",
                role=UserRole.STORE_OWNER.value,
                is_active=True,
            )
            supplier = Supplier(
                store_id=store.id,
                supplier_code="SUP-DUP-01",
                name="Bakpia Pathok Sentosa",
                normalized_name="bakpia pathok sentosa",
                cooperation_status="active",
            )
            db.add_all([owner, supplier])
            db.commit()

            actor = AuthContext(
                user_id=owner.id,
                session_id=uuid.uuid4(),
                email=owner.email,
                full_name=owner.full_name,
                role=UserRole.STORE_OWNER,
                store_id=store.id,
                is_active=True,
                permissions=get_permissions_for_role(UserRole.STORE_OWNER),
            )

            mock_ocr = MockOCRProvider()
            for res in [
                # Doc A: Original invoice INV-DUP-777
                OCRProviderResult(
                    provider_name="mock",
                    raw_text=(
                        "NOTA PEMBELIAN\n"
                        "Supplier: Bakpia Pathok Sentosa\n"
                        "No Nota: INV-DUP-777\n"
                        "Tanggal: 29 November 2026\n"
                        "Bakpia Kacang Hijau  10 x 25.000 = 250.000\n"
                        "Grand Total: Rp 250.000"
                    ),
                ),
                # Doc B: Exact same image bytes re-uploaded without Idempotency-Key
                OCRProviderResult(
                    provider_name="mock",
                    raw_text=(
                        "NOTA PEMBELIAN\n"
                        "Supplier: Bakpia Pathok Sentosa\n"
                        "No Nota: INV-DUP-777\n"
                        "Tanggal: 29 November 2026\n"
                        "Bakpia Kacang Hijau  10 x 25.000 = 250.000\n"
                        "Grand Total: Rp 250.000"
                    ),
                ),
                # Doc C: Different image bytes, SAME supplier + SAME date, DIFFERENT invoice & total
                # MUST NOT be falsely flagged!
                OCRProviderResult(
                    provider_name="mock",
                    raw_text=(
                        "NOTA PEMBELIAN\n"
                        "Supplier: Bakpia Pathok Sentosa\n"
                        "No Nota: INV-SECOND-DELIVERY-888\n"
                        "Tanggal: 29 November 2026\n"
                        "Wingko Babat  20 x 15.000 = 300.000\n"
                        "Grand Total: Rp 300.000"
                    ),
                ),
            ]:
                mock_ocr.enqueue_result(res)
            svc = OCRService(
                db,
                settings=settings,
                storage_provider=storage,
                ocr_provider=mock_ocr,
            )

            img_a = _make_clean_receipt_png(variant=0)
            doc_a = svc.upload_document(
                actor, file_bytes=img_a, filename="a.png", declared_mime_type="image/png"
            )
            svc.process_document(actor, doc_a.id)

            # Doc B: identical bytes -> flagged SUSPECTED on upload (not auto-deleted!)
            doc_b = svc.upload_document(
                actor, file_bytes=img_a, filename="a_copy.png", declared_mime_type="image/png"
            )
            assert doc_b.duplicate_status == DuplicateDocumentStatus.SUSPECTED
            svc.process_document(actor, doc_b.id)

            dups_b = svc.list_duplicates(actor, doc_b.id)
            assert len(dups_b.matches) == 1
            assert "exact_file_sha256" in dups_b.matches[0].match_reasons
            assert "invoice_number_match" in dups_b.matches[0].match_reasons

            # Approval blocked while suspected duplicate is unreviewed
            with pytest.raises(InvalidOCRStateError):
                svc.approve_document(
                    actor,
                    doc_b.id,
                    ApproveOCRDocumentRequest(document_type=OCRDocumentType.PURCHASE_RECEIPT),
                )

            # Human confirms duplicate -> approval permanently blocked, file preserved!
            reviewed = svc.review_duplicate_match(
                actor,
                doc_b.id,
                dups_b.matches[0].id,
                ReviewDuplicateMatchRequest(
                    decision=DuplicateMatchReviewStatus.CONFIRMED_DUPLICATE,
                    note="Foto nota yang sama terunggah dua kali",
                ),
            )
            assert reviewed.review_status == DuplicateMatchReviewStatus.CONFIRMED_DUPLICATE
            assert svc.get_document(actor, doc_b.id).duplicate_status == (
                DuplicateDocumentStatus.CONFIRMED_DUPLICATE
            )
            with pytest.raises(InvalidOCRStateError):
                svc.approve_document(
                    actor,
                    doc_b.id,
                    ApproveOCRDocumentRequest(
                        document_type=OCRDocumentType.PURCHASE_RECEIPT,
                        confirm_duplicate_override=True,
                    ),
                )

            # Doc C: Same supplier + same date ONLY -> zero false-positive duplicate warnings!
            doc_c = svc.upload_document(
                actor,
                file_bytes=_make_clean_receipt_png(variant=4),
                filename="second_delivery.png",
                declared_mime_type="image/png",
            )
            ext_c = svc.process_document(actor, doc_c.id)
            assert ext_c.document.duplicate_status == DuplicateDocumentStatus.NONE
            assert ext_c.duplicate_matches == []
    finally:
        engine.dispose()
