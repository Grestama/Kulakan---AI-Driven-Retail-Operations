"""Version 1 Vision OCR & Document Processing endpoints (/api/v1/ocr/*)."""

import uuid

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.core.security.rate_limit import rate_limit_ocr
from app.integrations.object_storage import ObjectStorageProvider, create_object_storage_provider
from app.integrations.ocr_provider import OCRProvider, create_ocr_provider
from app.modules.ocr.enums import OCRDocumentStatus, OCRDocumentType
from app.modules.ocr.schemas import (
    ApproveOCRDocumentRequest,
    OCRDocumentListResponse,
    OCRDocumentResponse,
    OCRDocumentStatusResponse,
    OCRDuplicateListResponse,
    OCRDuplicateMatchResponse,
    OCRExtractionRawResponse,
    OCRFieldCorrectionListResponse,
    OCRProcessingHistoryResponse,
    OCRQualityAnalyticsResponse,
    OCRStructuredExtractionResponse,
    ProcessOCRRequest,
    QuickCreateSupplierContactRequest,
    RejectOCRDocumentRequest,
    ReviewDuplicateMatchRequest,
    SubmitVerificationRequest,
    UpdateOCRFieldsRequest,
)
from app.modules.ocr.service import OCRService
from app.modules.ocr.validation_rules import DeterministicReceiptValidationResponse
from app.shared.dependencies.database import get_db_session, get_settings_dependency

router = APIRouter()

_require_ocr_access = require_permissions(Permission.OCR_PROCESS)
_require_ocr_approve = require_permissions(
    Permission.OCR_PROCESS,
    Permission.PURCHASES_APPROVE,
)


def get_object_storage_dependency(
    settings: Settings = Depends(get_settings_dependency),
) -> ObjectStorageProvider:
    """Resolve the configured ObjectStorageProvider (cleanly overridable in tests)."""
    return create_object_storage_provider(settings)


def get_ocr_provider_dependency(
    settings: Settings = Depends(get_settings_dependency),
) -> OCRProvider:
    """Resolve the configured OCRProvider (cleanly overridable in tests)."""
    return create_ocr_provider(settings)


@router.post(
    "/documents",
    response_model=OCRDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope), Depends(rate_limit_ocr)],
)
def upload_ocr_document(
    file: UploadFile = File(...),
    document_type: OCRDocumentType = Form(default=OCRDocumentType.UNKNOWN),
    notes: str | None = Form(default=None, max_length=500),
    store_id: uuid.UUID | None = Form(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    storage_provider: ObjectStorageProvider = Depends(get_object_storage_dependency),
) -> OCRDocumentResponse:
    """Upload a physical receipt image for validation, quality assessment & private storage."""
    service = OCRService(
        db,
        settings=settings,
        storage_provider=storage_provider,
    )
    try:
        return service.upload_document(
            actor,
            file_stream=file.file,
            filename=file.filename,
            declared_mime_type=file.content_type,
            document_type=document_type,
            notes=notes,
            idempotency_key=idempotency_key,
            store_id=store_id,
        )
    finally:
        file.file.close()


@router.get(
    "/documents",
    response_model=OCRDocumentListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_ocr_documents(
    processing_status: OCRDocumentStatus | None = Query(default=None),
    document_type: OCRDocumentType | None = Query(default=None),
    duplicate_only: bool = Query(default=False),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRDocumentListResponse:
    """List store-scoped uploaded receipt documents with status and duplicate filters."""
    service = OCRService(db, settings=settings)
    return service.list_documents(
        actor,
        processing_status=processing_status,
        document_type=document_type,
        duplicate_only=duplicate_only,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/documents/{document_id}",
    response_model=OCRDocumentResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_ocr_document(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRDocumentResponse:
    """Retrieve store-scoped OCR document metadata and verification lifecycle summary."""
    service = OCRService(db, settings=settings)
    return service.get_document(actor, document_id)


@router.get(
    "/documents/{document_id}/status",
    response_model=OCRDocumentStatusResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_ocr_document_status(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRDocumentStatusResponse:
    """Retrieve processing, quality, verification, duplicate, and downstream posting status."""
    service = OCRService(db, settings=settings)
    return service.get_document_status(actor, document_id)


@router.post(
    "/documents/{document_id}/process",
    response_model=OCRStructuredExtractionResponse,
    dependencies=[Depends(require_store_scope), Depends(rate_limit_ocr)],
)
def process_ocr_document(
    document_id: uuid.UUID,
    payload: ProcessOCRRequest | None = None,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    storage_provider: ObjectStorageProvider = Depends(get_object_storage_dependency),
    ocr_provider: OCRProvider = Depends(get_ocr_provider_dependency),
) -> OCRStructuredExtractionResponse:
    """Run OpenCV preprocessing, OCR extraction, structuring, matching, and duplicate scan."""
    service = OCRService(
        db,
        settings=settings,
        storage_provider=storage_provider,
        ocr_provider=ocr_provider,
    )
    force_reprocess = payload.force_reprocess if payload is not None else False
    return service.process_document(actor, document_id, force_reprocess=force_reprocess)


@router.post(
    "/documents/{document_id}/manual-draft",
    response_model=OCRStructuredExtractionResponse,
    dependencies=[Depends(require_store_scope)],
)
def open_manual_ocr_draft(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRStructuredExtractionResponse:
    """Open an editable manual-entry draft workspace alongside the original receipt photo."""
    service = OCRService(db, settings=settings)
    return service.create_manual_draft(actor, document_id)


@router.get(
    "/documents/{document_id}/raw",
    response_model=OCRExtractionRawResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_ocr_document_raw(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRExtractionRawResponse:
    """Retrieve immutable Layer 2 raw OCR text, regions, bounding boxes & provider scores."""
    service = OCRService(db, settings=settings)
    return service.get_raw_extraction(actor, document_id)


@router.get(
    "/documents/{document_id}/extraction",
    response_model=OCRStructuredExtractionResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_ocr_document_extraction(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRStructuredExtractionResponse:
    """Retrieve structured machine extraction, human edits, product/supplier matches & warnings."""
    service = OCRService(db, settings=settings)
    return service.get_structured_extraction(actor, document_id)


@router.get(
    "/documents/{document_id}/file",
    dependencies=[Depends(require_store_scope)],
)
def download_ocr_document_file(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    storage_provider: ObjectStorageProvider = Depends(get_object_storage_dependency),
) -> Response:
    """Serve original private receipt bytes strictly through authenticated store-scoped access."""
    service = OCRService(
        db,
        settings=settings,
        storage_provider=storage_provider,
    )
    content, mime_type, filename = service.retrieve_original_file(actor, document_id)
    safe_name = filename.replace('"', "").replace("\r", "").replace("\n", "")
    return Response(
        content=content,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch(
    "/documents/{document_id}/fields",
    response_model=OCRStructuredExtractionResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_ocr_document_fields(
    document_id: uuid.UUID,
    payload: UpdateOCRFieldsRequest,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRStructuredExtractionResponse:
    """Apply human verification corrections while preserving immutable raw OCR output."""
    service = OCRService(db, settings=settings)
    return service.update_extracted_data(actor, document_id, payload)


@router.post(
    "/documents/{document_id}/verify",
    response_model=OCRStructuredExtractionResponse,
    dependencies=[Depends(require_store_scope)],
)
def verify_ocr_document(
    document_id: uuid.UUID,
    payload: SubmitVerificationRequest,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRStructuredExtractionResponse:
    """Record human verification checkpoint prior to explicit approval."""
    service = OCRService(db, settings=settings)
    return service.submit_verification(actor, document_id, payload)


@router.post(
    "/documents/{document_id}/approve",
    response_model=OCRStructuredExtractionResponse,
    dependencies=[Depends(require_store_scope)],
)
def approve_ocr_document(
    document_id: uuid.UUID,
    payload: ApproveOCRDocumentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_ocr_approve),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRStructuredExtractionResponse:
    """Explicitly approve verified OCR data and optionally post into Phase 5/6/11 handoff."""
    effective_payload = (
        payload.model_copy(update={"idempotency_key": idempotency_key})
        if idempotency_key and payload.idempotency_key is None
        else payload
    )
    service = OCRService(db, settings=settings)
    return service.approve_document(actor, document_id, effective_payload)


@router.get(
    "/documents/{document_id}/validation",
    response_model=DeterministicReceiptValidationResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_ocr_deterministic_validation(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> DeterministicReceiptValidationResponse:
    """Return Phase 12F deterministic rule-based validation status & explainable findings."""
    service = OCRService(db, settings=settings)
    structured = service.get_structured_extraction(actor, document_id)
    assert structured.deterministic_validation is not None
    return structured.deterministic_validation


@router.post(
    "/documents/{document_id}/quick-supplier",
    response_model=OCRStructuredExtractionResponse,
    dependencies=[Depends(require_store_scope)],
)
def quick_create_supplier_from_receipt(
    document_id: uuid.UUID,
    payload: QuickCreateSupplierContactRequest,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRStructuredExtractionResponse:
    """Create & link a store-owned supplier contact directly from receipt review."""
    service = OCRService(db, settings=settings)
    return service.quick_create_supplier_contact(actor, document_id, payload)


@router.post(
    "/documents/{document_id}/line-items/{line_item_id}/apply-default-shelf-life",
    response_model=OCRStructuredExtractionResponse,
    dependencies=[Depends(require_store_scope)],
)
def apply_default_shelf_life_to_line_item(
    document_id: uuid.UUID,
    line_item_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRStructuredExtractionResponse:
    """Apply product default shelf life as an UNVERIFIED estimated expiry on a receipt line."""
    service = OCRService(db, settings=settings)
    return service.apply_default_shelf_life_estimate(actor, document_id, line_item_id)


@router.post(
    "/documents/{document_id}/reject",
    response_model=OCRDocumentResponse,
    dependencies=[Depends(require_store_scope)],
)
def reject_ocr_document(
    document_id: uuid.UUID,
    payload: RejectOCRDocumentRequest,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRDocumentResponse:
    """Explicitly reject an OCR document without creating any downstream business records."""
    service = OCRService(db, settings=settings)
    return service.reject_document(actor, document_id, payload)


@router.get(
    "/documents/{document_id}/duplicates",
    response_model=OCRDuplicateListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_ocr_document_duplicates(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRDuplicateListResponse:
    """Inspect suspected or resolved duplicate warnings for an OCR document (FR-023)."""
    service = OCRService(db, settings=settings)
    return service.list_duplicates(actor, document_id)


@router.post(
    "/documents/{document_id}/duplicates/{match_id}/review",
    response_model=OCRDuplicateMatchResponse,
    dependencies=[Depends(require_store_scope)],
)
def review_ocr_document_duplicate(
    document_id: uuid.UUID,
    match_id: uuid.UUID,
    payload: ReviewDuplicateMatchRequest,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRDuplicateMatchResponse:
    """Record human decision resolving a suspected duplicate warning (FR-023)."""
    service = OCRService(db, settings=settings)
    return service.review_duplicate_match(actor, document_id, match_id, payload)


@router.get(
    "/documents/{document_id}/history",
    response_model=OCRProcessingHistoryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_ocr_document_history(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRProcessingHistoryResponse:
    """Retrieve complete extraction attempts and append-only verification revision history."""
    service = OCRService(db, settings=settings)
    return service.get_processing_history(actor, document_id)


@router.get(
    "/documents/{document_id}/corrections",
    response_model=OCRFieldCorrectionListResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_ocr_document_corrections(
    document_id: uuid.UUID,
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRFieldCorrectionListResponse:
    """Retrieve immutable append-only field correction history for a single OCR receipt."""
    service = OCRService(db, settings=settings)
    return service.get_field_corrections(actor, document_id)


@router.get(
    "/analytics/quality-summary",
    response_model=OCRQualityAnalyticsResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_ocr_quality_analytics(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ocr_access),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OCRQualityAnalyticsResponse:
    """Retrieve store-scoped Phase 4 OCR quality, correction, and failure taxonomy summary."""
    service = OCRService(db, settings=settings)
    return service.get_quality_analytics(actor, store_id=store_id)
