"""Unit tests for Subphase 10.1 OCRDocument, OCRExtraction ORM constraints & OCRRepository."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.password import hash_password
from app.db.models import (
    Base,
    OCRDocument,
    OCRDuplicateMatch,
    OCRExtraction,
    OCRExtractionField,
    OCRExtractionLineItem,
    OCRRevisionHistory,
    Store,
    User,
)
from app.modules.ocr.enums import (
    DownstreamPostingStatus,
    OCRDocumentStatus,
    OCRDocumentType,
    is_valid_document_transition,
)
from app.modules.ocr.repository import OCRRepository


def _create_sqlite_session():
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


@pytest.mark.unit
def test_ocr_document_lifecycle_transitions() -> None:
    assert is_valid_document_transition(OCRDocumentStatus.UPLOADED, OCRDocumentStatus.PROCESSING)
    assert is_valid_document_transition(
        OCRDocumentStatus.PROCESSING, OCRDocumentStatus.NEEDS_REVIEW
    )
    assert is_valid_document_transition(OCRDocumentStatus.NEEDS_REVIEW, OCRDocumentStatus.APPROVED)
    assert is_valid_document_transition(OCRDocumentStatus.NEEDS_REVIEW, OCRDocumentStatus.REJECTED)
    assert is_valid_document_transition(OCRDocumentStatus.FAILED, OCRDocumentStatus.PROCESSING)
    # Cannot jump directly from UPLOADED -> APPROVED without extraction & review
    assert not is_valid_document_transition(OCRDocumentStatus.UPLOADED, OCRDocumentStatus.APPROVED)
    # APPROVED & REJECTED are strictly terminal
    for terminal in (OCRDocumentStatus.APPROVED, OCRDocumentStatus.REJECTED):
        for target in OCRDocumentStatus:
            assert not is_valid_document_transition(terminal, target)


@pytest.mark.unit
def test_ocr_database_invariants_and_repository() -> None:
    engine, session_factory = _create_sqlite_session()
    try:
        with session_factory() as db:
            store = Store(name="Toko Oleh-Oleh OCR", status="active")
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="owner@ocr.id",
                full_name="Owner OCR",
                password_hash=hash_password("SecurePass123"),
                role="store_owner",
                is_active=True,
            )
            db.add(owner)
            db.flush()

            # Constraint 1: unapproved document CANNOT have posted_to_inventory status!
            bad_unapproved_post = OCRDocument(
                store_id=store.id,
                uploaded_by=owner.id,
                document_type=OCRDocumentType.PURCHASE_RECEIPT.value,
                original_filename="nota.jpg",
                storage_provider="local",
                storage_key=f"{store.id}/2026/12/bad1.jpg",
                mime_type="image/jpeg",
                file_size_bytes=1024,
                sha256_checksum="a" * 64,
                processing_status=OCRDocumentStatus.NEEDS_REVIEW.value,
                downstream_posting_status=DownstreamPostingStatus.POSTED_TO_INVENTORY.value,
            )
            db.add(bad_unapproved_post)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # Recreate valid baseline
            store = Store(name="Toko Oleh-Oleh OCR 2", status="active")
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="owner2@ocr.id",
                full_name="Owner OCR 2",
                password_hash=hash_password("SecurePass123"),
                role="store_owner",
                is_active=True,
            )
            db.add(owner)
            db.flush()

            doc1 = OCRDocument(
                store_id=store.id,
                uploaded_by=owner.id,
                document_type=OCRDocumentType.PURCHASE_RECEIPT.value,
                document_type_confirmed=True,
                original_filename="nota_pasar.jpg",
                storage_provider="local",
                storage_key=f"{store.id}/2026/12/doc1.jpg",
                mime_type="image/jpeg",
                file_size_bytes=4096,
                sha256_checksum="b" * 64,
                processing_status=OCRDocumentStatus.NEEDS_REVIEW.value,
                upload_idempotency_key="up-key-1",
            )
            doc2 = OCRDocument(
                store_id=store.id,
                uploaded_by=owner.id,
                document_type=OCRDocumentType.PURCHASE_RECEIPT.value,
                original_filename="nota_pasar_copy.jpg",
                storage_provider="local",
                storage_key=f"{store.id}/2026/12/doc2.jpg",
                mime_type="image/jpeg",
                file_size_bytes=4096,
                sha256_checksum="b" * 64,
                processing_status=OCRDocumentStatus.UPLOADED.value,
            )
            db.add_all([doc1, doc2])
            db.flush()

            ext = OCRExtraction(
                store_id=store.id,
                document_id=doc1.id,
                attempt_number=1,
                ocr_provider="mock",
                processing_status="completed",
                raw_extracted_text="Bakpia Kacang Hijau 10 x 25.000 = 250.000",
                extracted_transaction_date=date(2026, 11, 29),
                extracted_grand_total=Decimal("250000.00"),
                created_by=owner.id,
            )
            db.add(ext)
            db.flush()
            doc1.active_extraction_id = ext.id

            fld = OCRExtractionField(
                store_id=store.id,
                document_id=doc1.id,
                extraction_id=ext.id,
                field_name="grand_total",
                extracted_value="250.000",
                normalized_value="250000.00",
                ocr_confidence=Decimal("0.9100"),
            )
            line = OCRExtractionLineItem(
                store_id=store.id,
                document_id=doc1.id,
                extraction_id=ext.id,
                line_number=1,
                raw_line_text="Bakpia Kacang Hijau 10 25.000 250.000",
                extracted_product_name="Bakpia Kacang Hijau",
                extracted_quantity=10,
                extracted_unit_price=Decimal("25000.00"),
                extracted_line_total=Decimal("250000.00"),
            )
            rev = OCRRevisionHistory(
                store_id=store.id,
                document_id=doc1.id,
                extraction_id=ext.id,
                action="document.uploaded",
                new_status=OCRDocumentStatus.UPLOADED.value,
                actor_id=owner.id,
            )
            dup = OCRDuplicateMatch(
                store_id=store.id,
                document_id=doc2.id,
                matched_document_id=doc1.id,
                similarity_score=Decimal("1.0000"),
                match_reasons_json=["exact_file_sha256"],
            )
            db.add_all([fld, line, rev, dup])
            db.commit()

            repo = OCRRepository(db)
            assert repo.get_document_by_upload_idempotency_key(store.id, "up-key-1") is not None
            assert repo.next_extraction_attempt_number(doc1.id) == 2
            active_ext = repo.get_active_or_latest_extraction(doc1)
            assert active_ext is not None
            assert len(active_ext.fields) == 1
            assert len(active_ext.line_items) == 1
            assert (
                len(
                    repo.find_documents_by_checksum(store.id, "b" * 64, exclude_document_id=doc2.id)
                )
                == 1
            )
            assert len(repo.list_duplicate_matches_for_document(doc2.id)) == 1
            assert len(repo.list_revisions_for_document(doc1.id)) == 1

            # Self-duplicate check constraint must fail
            self_dup = OCRDuplicateMatch(
                store_id=store.id,
                document_id=doc1.id,
                matched_document_id=doc1.id,
                similarity_score=Decimal("1.0000"),
                match_reasons_json=["self"],
            )
            db.add(self_dup)
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()
    finally:
        engine.dispose()
