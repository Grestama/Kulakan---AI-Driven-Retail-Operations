"""SQLAlchemy repository for store-scoped OCRDocuments, Extractions, Revisions & Duplicates."""

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.ocr_document import (
    OCRDocument,
    OCRDuplicateMatch,
    OCRExtraction,
    OCRExtractionField,
    OCRExtractionLineItem,
    OCRFailureRecord,
    OCRFieldCorrection,
    OCRRevisionHistory,
)
from app.db.repositories.base import BaseRepository
from app.modules.ocr.enums import OCRDocumentStatus, OCRDocumentType


class OCRRepository(BaseRepository[OCRDocument]):
    """Data access layer for Phase 10 Vision OCR documents, extractions, and review audit."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, OCRDocument)

    @property
    def is_postgresql(self) -> bool:
        bind = self.session.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def get_document_by_id(
        self,
        document_id: uuid.UUID,
        *,
        include_extractions: bool = False,
        include_revisions: bool = False,
        for_update: bool = False,
    ) -> OCRDocument | None:
        """Fetch an OCRDocument by ID with optional eager loading and PostgreSQL row locking."""
        stmt = select(OCRDocument).where(OCRDocument.id == document_id)
        if include_extractions:
            stmt = stmt.options(
                selectinload(OCRDocument.extractions).selectinload(OCRExtraction.fields),
                selectinload(OCRDocument.extractions)
                .selectinload(OCRExtraction.line_items)
                .selectinload(OCRExtractionLineItem.matched_product),
            )
        if include_revisions:
            stmt = stmt.options(selectinload(OCRDocument.revisions))
        if include_extractions or include_revisions or for_update:
            stmt = stmt.execution_options(populate_existing=True)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_document_by_upload_idempotency_key(
        self,
        store_id: uuid.UUID,
        idempotency_key: str,
    ) -> OCRDocument | None:
        """Look up an existing OCRDocument uploaded with the given store-scoped idempotency key."""
        stmt = select(OCRDocument).where(
            OCRDocument.store_id == store_id,
            OCRDocument.upload_idempotency_key == idempotency_key,
        )
        return self.session.scalars(stmt).first()

    def list_documents(
        self,
        *,
        store_id: uuid.UUID,
        processing_status: OCRDocumentStatus | None = None,
        document_type: OCRDocumentType | None = None,
        duplicate_only: bool = False,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[OCRDocument], int]:
        """List store-scoped OCRDocuments with deterministic newest-first pagination."""
        filters = [OCRDocument.store_id == store_id]
        if processing_status is not None:
            filters.append(OCRDocument.processing_status == processing_status.value)
        if document_type is not None:
            filters.append(OCRDocument.document_type == document_type.value)
        if duplicate_only:
            filters.append(OCRDocument.duplicate_status.in_(["suspected", "confirmed_duplicate"]))

        count_stmt = select(func.count()).select_from(OCRDocument).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        data_stmt = (
            select(OCRDocument)
            .where(*filters)
            .order_by(OCRDocument.created_at.desc(), OCRDocument.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(data_stmt).all()), total

    def next_extraction_attempt_number(self, document_id: uuid.UUID) -> int:
        """Return max(attempt_number) + 1 so re-extractions preserve monotonic history."""
        stmt = select(func.max(OCRExtraction.attempt_number)).where(
            OCRExtraction.document_id == document_id
        )
        current_max = self.session.scalar(stmt)
        return int(current_max or 0) + 1

    def get_extraction_by_id(
        self,
        extraction_id: uuid.UUID,
        *,
        include_children: bool = True,
        for_update: bool = False,
    ) -> OCRExtraction | None:
        """Fetch an OCRExtraction with its fields and line items."""
        stmt = select(OCRExtraction).where(OCRExtraction.id == extraction_id)
        if include_children:
            stmt = stmt.options(
                selectinload(OCRExtraction.fields),
                selectinload(OCRExtraction.line_items).selectinload(
                    OCRExtractionLineItem.matched_product
                ),
            )
            stmt = stmt.execution_options(populate_existing=True)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_active_or_latest_extraction(
        self,
        document: OCRDocument,
        *,
        include_children: bool = True,
        for_update: bool = False,
    ) -> OCRExtraction | None:
        """Return the document's active extraction or most recent attempt."""
        if document.active_extraction_id is not None:
            found = self.get_extraction_by_id(
                document.active_extraction_id,
                include_children=include_children,
                for_update=for_update,
            )
            if found is not None:
                return found

        stmt = (
            select(OCRExtraction)
            .where(OCRExtraction.document_id == document.id)
            .order_by(OCRExtraction.attempt_number.desc())
        )
        if include_children:
            stmt = stmt.options(
                selectinload(OCRExtraction.fields),
                selectinload(OCRExtraction.line_items).selectinload(
                    OCRExtractionLineItem.matched_product
                ),
            ).execution_options(populate_existing=True)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def list_extractions_for_document(self, document_id: uuid.UUID) -> list[OCRExtraction]:
        """List all historical extraction attempts for a document oldest -> newest."""
        stmt = (
            select(OCRExtraction)
            .options(
                selectinload(OCRExtraction.fields),
                selectinload(OCRExtraction.line_items),
            )
            .where(OCRExtraction.document_id == document_id)
            .order_by(OCRExtraction.attempt_number.asc())
            .execution_options(populate_existing=True)
        )
        return list(self.session.scalars(stmt).all())

    def get_field_by_name(
        self,
        extraction_id: uuid.UUID,
        field_name: str,
    ) -> OCRExtractionField | None:
        stmt = select(OCRExtractionField).where(
            OCRExtractionField.extraction_id == extraction_id,
            OCRExtractionField.field_name == field_name,
        )
        return self.session.scalars(stmt).first()

    def get_line_item_by_id(
        self,
        extraction_id: uuid.UUID,
        line_item_id: uuid.UUID,
    ) -> OCRExtractionLineItem | None:
        stmt = select(OCRExtractionLineItem).where(
            OCRExtractionLineItem.extraction_id == extraction_id,
            OCRExtractionLineItem.id == line_item_id,
        )
        return self.session.scalars(stmt).first()

    def next_line_number(self, extraction_id: uuid.UUID) -> int:
        stmt = select(func.max(OCRExtractionLineItem.line_number)).where(
            OCRExtractionLineItem.extraction_id == extraction_id
        )
        return int(self.session.scalar(stmt) or 0) + 1

    def list_revisions_for_document(self, document_id: uuid.UUID) -> list[OCRRevisionHistory]:
        stmt = (
            select(OCRRevisionHistory)
            .where(OCRRevisionHistory.document_id == document_id)
            .order_by(OCRRevisionHistory.created_at.asc(), OCRRevisionHistory.id.asc())
        )
        return list(self.session.scalars(stmt).all())

    def find_documents_by_checksum(
        self,
        store_id: uuid.UUID,
        sha256_checksum: str,
        *,
        exclude_document_id: uuid.UUID | None = None,
    ) -> list[OCRDocument]:
        """Find other store documents with identical SHA-256 content checksum (FR-023)."""
        filters = [
            OCRDocument.store_id == store_id,
            OCRDocument.sha256_checksum == sha256_checksum,
        ]
        if exclude_document_id is not None:
            filters.append(OCRDocument.id != exclude_document_id)
        stmt = select(OCRDocument).where(*filters).order_by(OCRDocument.created_at.desc())
        return list(self.session.scalars(stmt).all())

    def find_candidate_extractions_for_duplicate_check(
        self,
        *,
        store_id: uuid.UUID,
        exclude_document_id: uuid.UUID,
        document_number: str | None = None,
        transaction_date: date | None = None,
        matched_supplier_id: uuid.UUID | None = None,
        limit: int = 100,
    ) -> list[OCRExtraction]:
        """Fetch recent active store extractions matching duplicate heuristics (FR-023)."""
        stmt = (
            select(OCRExtraction)
            .join(OCRDocument, OCRDocument.active_extraction_id == OCRExtraction.id)
            .options(
                selectinload(OCRExtraction.fields),
                selectinload(OCRExtraction.line_items),
                selectinload(OCRExtraction.document),
            )
            .where(
                OCRExtraction.store_id == store_id,
                OCRExtraction.document_id != exclude_document_id,
                OCRDocument.processing_status != OCRDocumentStatus.REJECTED.value,
            )
            .order_by(OCRDocument.created_at.desc())
            .limit(limit)
        )
        _ = (document_number, transaction_date, matched_supplier_id)
        return list(self.session.scalars(stmt).all())

    def get_duplicate_match_by_pair(
        self,
        document_id: uuid.UUID,
        matched_document_id: uuid.UUID,
    ) -> OCRDuplicateMatch | None:
        stmt = select(OCRDuplicateMatch).where(
            OCRDuplicateMatch.document_id == document_id,
            OCRDuplicateMatch.matched_document_id == matched_document_id,
        )
        return self.session.scalars(stmt).first()

    def get_duplicate_match_by_id(self, match_id: uuid.UUID) -> OCRDuplicateMatch | None:
        return self.session.get(OCRDuplicateMatch, match_id)

    def list_duplicate_matches_for_document(
        self,
        document_id: uuid.UUID,
    ) -> list[OCRDuplicateMatch]:
        stmt = (
            select(OCRDuplicateMatch)
            .options(selectinload(OCRDuplicateMatch.matched_document))
            .where(OCRDuplicateMatch.document_id == document_id)
            .order_by(
                OCRDuplicateMatch.similarity_score.desc(), OCRDuplicateMatch.created_at.desc()
            )
            .execution_options(populate_existing=True)
        )
        return list(self.session.scalars(stmt).all())

    def list_field_corrections_for_document(
        self,
        document_id: uuid.UUID,
    ) -> list[OCRFieldCorrection]:
        stmt = (
            select(OCRFieldCorrection)
            .where(OCRFieldCorrection.document_id == document_id)
            .order_by(OCRFieldCorrection.created_at.asc(), OCRFieldCorrection.id.asc())
        )
        return list(self.session.scalars(stmt).all())

    def list_failure_records_for_store(
        self,
        store_id: uuid.UUID,
    ) -> list[OCRFailureRecord]:
        stmt = (
            select(OCRFailureRecord)
            .where(OCRFailureRecord.store_id == store_id)
            .order_by(OCRFailureRecord.created_at.desc(), OCRFailureRecord.id.desc())
        )
        return list(self.session.scalars(stmt).all())
