"""Unified OCRService facade coordinating upload, processing, verification, duplicates & queries."""

import uuid
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core.config.settings import Settings, get_settings
from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.integrations.object_storage import ObjectStorageProvider
from app.integrations.ocr_provider import OCRProvider
from app.modules.ocr.downstream_ports import ExpenseDocumentHandoffPort
from app.modules.ocr.duplicate_service import DuplicateDocumentDetector
from app.modules.ocr.enums import (
    DownstreamPostingStatus,
    DuplicateDocumentStatus,
    DuplicateMatchReviewStatus,
    ImageQualityStatus,
    OCRDocumentStatus,
    OCRDocumentType,
    OCRExtractionStatus,
)
from app.modules.ocr.exceptions import InvalidOCRStateError, OCRDocumentNotFoundError
from app.modules.ocr.processing_service import OCRProcessingService
from app.modules.ocr.repository import OCRRepository
from app.modules.ocr.schemas import (
    ApproveOCRDocumentRequest,
    OCRDocumentListResponse,
    OCRDocumentResponse,
    OCRDocumentStatusResponse,
    OCRDuplicateListResponse,
    OCRDuplicateMatchResponse,
    OCRExtractionRawResponse,
    OCRProcessingHistoryResponse,
    OCRStructuredExtractionResponse,
    RejectOCRDocumentRequest,
    ReviewDuplicateMatchRequest,
    SubmitVerificationRequest,
    UpdateOCRFieldsRequest,
)
from app.modules.ocr.serializers import (
    to_document_response,
    to_raw_extraction_response,
    to_revision_response,
    to_structured_extraction_response,
)
from app.modules.ocr.upload_service import OCRUploadService
from app.modules.ocr.verification_service import OCRVerificationService
from app.shared.exceptions.base import ForbiddenError


class OCRService:
    """Primary application service facade for Phase 10 Vision OCR & Document Processing."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        storage_provider: ObjectStorageProvider | None = None,
        ocr_provider: OCRProvider | None = None,
        expense_handoff_port: ExpenseDocumentHandoffPort | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._repo = OCRRepository(session)
        self._upload = OCRUploadService(
            session,
            settings=self._settings,
            storage_provider=storage_provider,
        )
        self._processing = OCRProcessingService(
            session,
            settings=self._settings,
            storage_provider=storage_provider,
            ocr_provider=ocr_provider,
        )
        self._verification = OCRVerificationService(
            session,
            expense_handoff_port=expense_handoff_port,
        )
        self._duplicates = DuplicateDocumentDetector(session)

    def upload_document(
        self,
        actor: AuthContext,
        *,
        file_bytes: bytes | None = None,
        file_stream: BinaryIO | None = None,
        filename: str | None = None,
        declared_mime_type: str | None = None,
        document_type: OCRDocumentType = OCRDocumentType.UNKNOWN,
        notes: str | None = None,
        idempotency_key: str | None = None,
        store_id: uuid.UUID | None = None,
    ) -> OCRDocumentResponse:
        return self._upload.upload_document(
            actor,
            file_bytes=file_bytes,
            file_stream=file_stream,
            filename=filename,
            declared_mime_type=declared_mime_type,
            document_type=document_type,
            notes=notes,
            idempotency_key=idempotency_key,
            store_id=store_id,
        )

    def retrieve_original_file(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> tuple[bytes, str, str]:
        return self._upload.retrieve_original_file(actor, document_id)

    def process_document(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        *,
        force_reprocess: bool = False,
    ) -> OCRStructuredExtractionResponse:
        return self._processing.process_document(
            actor,
            document_id,
            force_reprocess=force_reprocess,
        )

    def update_extracted_data(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: UpdateOCRFieldsRequest,
    ) -> OCRStructuredExtractionResponse:
        return self._verification.update_extracted_data(actor, document_id, payload)

    def submit_verification(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: SubmitVerificationRequest,
    ) -> OCRStructuredExtractionResponse:
        return self._verification.submit_verification(actor, document_id, payload)

    def approve_document(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: ApproveOCRDocumentRequest,
    ) -> OCRStructuredExtractionResponse:
        return self._verification.approve_document(actor, document_id, payload)

    def reject_document(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: RejectOCRDocumentRequest,
    ) -> OCRDocumentResponse:
        return self._verification.reject_document(actor, document_id, payload)

    def list_duplicates(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> OCRDuplicateListResponse:
        return self._duplicates.list_duplicates(actor, document_id)

    def review_duplicate_match(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        match_id: uuid.UUID,
        payload: ReviewDuplicateMatchRequest,
    ) -> OCRDuplicateMatchResponse:
        return self._duplicates.review_duplicate_match(actor, document_id, match_id, payload)

    def list_documents(
        self,
        actor: AuthContext,
        *,
        processing_status: OCRDocumentStatus | None = None,
        document_type: OCRDocumentType | None = None,
        duplicate_only: bool = False,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
    ) -> OCRDocumentListResponse:
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to list OCR documents.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        docs, total = self._repo.list_documents(
            store_id=scoped_store_id,
            processing_status=processing_status,
            document_type=document_type,
            duplicate_only=duplicate_only,
            offset=offset,
            limit=limit,
        )
        return OCRDocumentListResponse(
            items=[to_document_response(d) for d in docs],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_document(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> OCRDocumentResponse:
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to inspect OCR documents.")
        document = self._repo.get_document_by_id(document_id)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)
        return to_document_response(document)

    def get_document_status(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> OCRDocumentStatusResponse:
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to inspect OCR document status.")
        document = self._repo.get_document_by_id(document_id)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        extractions = self._repo.list_extractions_for_document(document.id)
        latest = extractions[-1] if extractions else None
        active = (
            next((e for e in extractions if e.id == document.active_extraction_id), None)
            if document.active_extraction_id is not None
            else latest
        )
        duplicates = self._repo.list_duplicate_matches_for_document(document.id)
        suspected_count = sum(
            1 for m in duplicates if m.review_status == DuplicateMatchReviewStatus.SUSPECTED.value
        )

        status_enum = OCRDocumentStatus(document.processing_status)
        return OCRDocumentStatusResponse(
            document_id=document.id,
            store_id=document.store_id,
            document_type=OCRDocumentType(document.document_type),
            document_type_confirmed=document.document_type_confirmed,
            processing_status=status_enum,
            image_quality_status=ImageQualityStatus(document.image_quality_status),
            duplicate_status=DuplicateDocumentStatus(document.duplicate_status),
            downstream_posting_status=DownstreamPostingStatus(document.downstream_posting_status),
            downstream_reference_type=document.downstream_reference_type,
            downstream_reference_id=document.downstream_reference_id,
            active_extraction_id=document.active_extraction_id,
            active_extraction_status=(
                OCRExtractionStatus(active.processing_status) if active is not None else None
            ),
            attempt_count=len(extractions),
            requires_human_verification=(
                status_enum in {OCRDocumentStatus.EXTRACTED, OCRDocumentStatus.NEEDS_REVIEW}
            ),
            is_verified=document.verified_at is not None,
            is_approved=status_enum == OCRDocumentStatus.APPROVED,
            is_rejected=status_enum == OCRDocumentStatus.REJECTED,
            suspected_duplicate_count=suspected_count,
            last_error_code=latest.error_code if latest is not None else None,
            last_error_message=latest.error_message if latest is not None else None,
            updated_at=document.updated_at,
        )

    def get_raw_extraction(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> OCRExtractionRawResponse:
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to view raw OCR text.")
        document = self._repo.get_document_by_id(document_id)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)
        extraction = self._repo.get_active_or_latest_extraction(document, include_children=False)
        if extraction is None:
            raise InvalidOCRStateError("No OCR extraction exists for this document yet.")
        return to_raw_extraction_response(extraction)

    def get_structured_extraction(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> OCRStructuredExtractionResponse:
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to view OCR extracted data.")
        document = self._repo.get_document_by_id(document_id)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)
        extraction = self._repo.get_active_or_latest_extraction(document, include_children=True)
        if extraction is None:
            raise InvalidOCRStateError("No OCR extraction exists for this document yet.")
        duplicates = self._repo.list_duplicate_matches_for_document(document.id)
        return to_structured_extraction_response(document, extraction, duplicates)

    def get_processing_history(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> OCRProcessingHistoryResponse:
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to view OCR processing history.")
        document = self._repo.get_document_by_id(document_id)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        extractions = self._repo.list_extractions_for_document(document.id)
        revisions = self._repo.list_revisions_for_document(document.id)
        return OCRProcessingHistoryResponse(
            document_id=document.id,
            extractions=[to_raw_extraction_response(e) for e in extractions],
            revisions=[to_revision_response(r) for r in revisions],
        )
