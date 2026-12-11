"""FR-020 / FR-021 / FR-023 OCR Processing Orchestrator (Preprocess -> OCR -> Structure -> Match).

Strictly enforces:
- Original receipt image bytes in private storage are NEVER overwritten.
- Raw OCR output and initial structured machine extraction are stored immutably.
- Every extracted document transitions to ``needs_review`` (never auto-approved!).
- OCR timeout or provider failures persist traceable failed extraction attempts and set
  ``OCRDocument.processing_status = 'failed'`` without touching official business tables.
"""

import time
import uuid
from decimal import Decimal

from sqlalchemy.orm import Session

from app.ai.document_structuring import (
    IndonesianReceiptParser,
    ReceiptMasterDataMatcher,
)
from app.ai.ocr import ImagePreprocessingEngine, ImageQualityReport
from app.core.config.settings import Settings, get_settings
from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.db.models.ocr_document import (
    OCRExtraction,
    OCRExtractionField,
    OCRExtractionLineItem,
    OCRFailureRecord,
    OCRRevisionHistory,
)
from app.integrations.object_storage import (
    ObjectStorageProvider,
    create_object_storage_provider,
)
from app.integrations.ocr_provider import OCRProvider, create_ocr_provider
from app.modules.audit.service import AuditService
from app.modules.ocr.duplicate_service import DuplicateDocumentDetector
from app.modules.ocr.enums import (
    FieldValidationStatus,
    OCRDocumentStatus,
    OCRDocumentType,
    OCRExtractionStatus,
    OCRFailureCategory,
)
from app.modules.ocr.exceptions import (
    InvalidOCRStateError,
    OCRDocumentNotFoundError,
    OCRInferenceDisabledError,
    OCRProviderError,
    OCRProviderNotConfiguredError,
    OCRProviderTimeoutError,
)
from app.modules.ocr.repository import OCRRepository
from app.modules.ocr.schemas import OCRStructuredExtractionResponse
from app.modules.ocr.serializers import to_structured_extraction_response
from app.shared.exceptions.base import ForbiddenError


def _to_score_decimal(value: float | None) -> Decimal | None:
    if value is None:
        return None
    clamped = max(0.0, min(1.0, float(value)))
    return Decimal(f"{clamped:.4f}")


class OCRProcessingService:
    """Orchestrates preprocessing, OCR execution, structuring, matching & duplicate scan."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        storage_provider: ObjectStorageProvider | None = None,
        ocr_provider: OCRProvider | None = None,
        preprocessor: ImagePreprocessingEngine | None = None,
        parser: IndonesianReceiptParser | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._storage = storage_provider
        self._ocr_provider = ocr_provider
        self._preprocessor = preprocessor or ImagePreprocessingEngine()
        self._parser = parser or IndonesianReceiptParser()
        self._repo = OCRRepository(session)
        self._audit = AuditService(session)
        self._duplicates = DuplicateDocumentDetector(session)

    def _get_storage(self) -> ObjectStorageProvider:
        if self._storage is None:
            self._storage = create_object_storage_provider(self._settings)
        return self._storage

    def _get_ocr_provider(self) -> OCRProvider:
        if self._ocr_provider is None:
            self._ocr_provider = create_ocr_provider(self._settings)
        return self._ocr_provider

    def process_document(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        *,
        force_reprocess: bool = False,
    ) -> OCRStructuredExtractionResponse:
        """Execute end-to-end OCR pipeline for an authorized store document."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to execute OCR processing.")

        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        current_status = OCRDocumentStatus(document.processing_status)
        if current_status == OCRDocumentStatus.PROCESSING:
            raise InvalidOCRStateError(
                "OCR document is already being processed; concurrent duplicate processing blocked."
            )
        if current_status in {OCRDocumentStatus.APPROVED, OCRDocumentStatus.REJECTED}:
            raise InvalidOCRStateError(
                f"OCR document in terminal status '{current_status.value}' cannot be reprocessed."
            )

        # Idempotent protection against accidental duplicate processing unless forced
        if (
            current_status in {OCRDocumentStatus.EXTRACTED, OCRDocumentStatus.NEEDS_REVIEW}
            and not force_reprocess
            and document.active_extraction_id is not None
        ):
            existing = self._repo.get_extraction_by_id(document.active_extraction_id)
            if existing is not None:
                duplicates = self._repo.list_duplicate_matches_for_document(document.id)
                return to_structured_extraction_response(document, existing, duplicates)

        # Enforce Phase 16 Manual AI Execution Guard before touching storage or OCR providers
        effective_ocr_provider_name = (
            self._ocr_provider.provider_name
            if self._ocr_provider is not None
            else self._settings.ocr_provider
        )
        if not self._settings.is_ai_inference_allowed(provider_name=effective_ocr_provider_name):
            raise OCRInferenceDisabledError(
                "Layanan OCR AI belum diaktifkan secara manual (AI_INFERENCE_ENABLED=false). "
                "Dokumen tetap tersimpan aman; aktifkan layanan OCR AI secara manual atau "
                "lakukan pencatatan manual terlebih dahulu.",
                details={
                    "ai_inference_enabled": False,
                    "fallback": "manual_input",
                    "retryable": False,
                },
            )

        # Resolve providers & fetch untouched original image bytes before opening attempt row
        storage = self._get_storage()
        original_bytes, _stored_mime = storage.get_bytes(document.storage_key)

        provider = self._get_ocr_provider()
        started = time.perf_counter()

        previous_status = document.processing_status
        attempt_number = self._repo.next_extraction_attempt_number(document.id)
        extraction = OCRExtraction(
            store_id=document.store_id,
            document_id=document.id,
            attempt_number=attempt_number,
            ocr_provider=provider.provider_name,
            ocr_model_version=provider.model_version,
            processing_status=OCRExtractionStatus.PROCESSING.value,
            created_by=actor.user_id,
        )
        document.processing_status = OCRDocumentStatus.PROCESSING.value
        self._session.add(extraction)
        self._session.flush()

        quality_report: ImageQualityReport | None = None
        if document.image_quality_report_json:
            try:
                quality_report = ImageQualityReport.model_validate(
                    document.image_quality_report_json
                )
            except Exception:
                quality_report = None

        try:
            preprocessed = self._preprocessor.preprocess(
                original_bytes,
                quality_report=quality_report,
            )
            ocr_result = provider.extract_text(
                preprocessed.image_bytes,
                mime_type=preprocessed.mime_type,
                language="id",
            )
        except (OCRProviderTimeoutError, OCRProviderNotConfiguredError, OCRProviderError) as exc:
            duration_ms = max(1, int((time.perf_counter() - started) * 1000))
            extraction.processing_status = OCRExtractionStatus.FAILED.value
            extraction.error_code = exc.error_code
            extraction.error_message = str(exc.message)[:500]
            extraction.processing_duration_ms = duration_ms
            document.processing_status = OCRDocumentStatus.FAILED.value

            self._session.add(
                OCRFailureRecord(
                    store_id=document.store_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    failure_category=OCRFailureCategory.PROVIDER_FAILURE.value,
                    source_stage="ocr_provider",
                    error_code=exc.error_code,
                    detail=str(exc.message)[:500],
                    actor_id=actor.user_id,
                )
            )
            self._session.add(
                OCRRevisionHistory(
                    store_id=document.store_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    action="ocr_processing_failed",
                    previous_status=previous_status,
                    new_status=document.processing_status,
                    changed_fields_json={
                        "attempt_number": attempt_number,
                        "ocr_provider": provider.provider_name,
                        "error_code": exc.error_code,
                    },
                    reason=str(exc.message)[:500],
                    actor_id=actor.user_id,
                )
            )
            self._audit.record_event(
                store_id=document.store_id,
                actor_id=actor.user_id,
                action="ocr_document.processing_failed",
                entity_type="ocr_document",
                entity_id=document.id,
                metadata={
                    "extraction_id": str(extraction.id),
                    "attempt_number": attempt_number,
                    "ocr_provider": provider.provider_name,
                    "error_code": exc.error_code,
                },
            )
            try:
                self._session.commit()
            except Exception:
                self._session.rollback()
                self._audit.discard_pending_events()
                raise
            self._audit.emit_committed_events()
            raise

        # Subphases 10.5–10.6: Deterministic structuring + store-scoped product & supplier matching
        declared_type = OCRDocumentType(document.document_type)
        structured = self._parser.parse(
            ocr_result,
            declared_document_type=declared_type,
        )
        matcher = ReceiptMasterDataMatcher.from_session(
            self._session,
            store_id=document.store_id,
        )
        structured = matcher.enrich(structured)

        duration_ms = max(1, int((time.perf_counter() - started) * 1000))

        # Layer 2: Immutable Raw OCR output
        extraction.ocr_provider = ocr_result.provider_name
        extraction.ocr_model_version = ocr_result.model_version or provider.model_version
        extraction.raw_extracted_text = ocr_result.raw_text
        extraction.raw_regions_json = [r.model_dump(mode="json") for r in ocr_result.regions]
        extraction.preprocessing_metadata_json = {
            "width": preprocessed.width,
            "height": preprocessed.height,
            "applied_steps": preprocessed.applied_steps,
            "skipped_steps": preprocessed.skipped_steps,
            "used_original": preprocessed.used_original,
            "duration_ms": preprocessed.duration_ms,
            "memory_estimate_bytes": preprocessed.memory_estimate_bytes,
            "detected_document_bounds": preprocessed.detected_document_bounds,
        }
        # Layer 3: Immutable initial structured machine snapshot
        extraction.structured_extraction_json = structured.model_dump(mode="json")
        extraction.extracted_document_number = structured.document_number
        extraction.extracted_transaction_date = structured.transaction_date
        extraction.extracted_supplier_name = structured.supplier_name
        extraction.matched_supplier_id = structured.supplier_match.matched_supplier_id
        extraction.supplier_match_status = structured.supplier_match.status.value
        extraction.supplier_match_score = _to_score_decimal(
            structured.supplier_match.supplier_match_score
        )
        extraction.supplier_match_candidates_json = [
            c.model_dump(mode="json") for c in structured.supplier_match.candidates
        ]
        extraction.extracted_grand_total = structured.grand_total
        extraction.extracted_discount_amount = structured.discount_amount
        extraction.extracted_tax_amount = structured.tax_amount
        extraction.extracted_additional_fee = structured.additional_fee_amount
        extraction.extracted_store_info = structured.store_info
        extraction.extracted_notes = structured.receipt_notes
        extraction.arithmetic_valid = structured.arithmetic_valid
        extraction.arithmetic_warnings_json = list(structured.arithmetic_warnings)
        extraction.overall_ocr_confidence = _to_score_decimal(ocr_result.overall_confidence)
        extraction.confidence_granularity = structured.confidence_granularity.value
        extraction.confidence_available = structured.confidence_available
        extraction.processing_duration_ms = duration_ms

        has_unreadable_or_missing = (
            not structured.items
            or any(
                f.validation_status
                in {FieldValidationStatus.UNREADABLE, FieldValidationStatus.MISSING}
                for f in structured.fields
            )
            or any(
                item.validation_status
                in {FieldValidationStatus.UNREADABLE, FieldValidationStatus.MISSING}
                for item in structured.items
            )
        )
        extraction.processing_status = (
            OCRExtractionStatus.PARTIAL.value
            if has_unreadable_or_missing
            else OCRExtractionStatus.COMPLETED.value
        )

        # Log structured parsing / missing field diagnostics for Phase 4 analytics
        if not structured.items:
            raw_has_text = bool((ocr_result.raw_text or "").strip())
            self._session.add(
                OCRFailureRecord(
                    store_id=document.store_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    failure_category=(
                        OCRFailureCategory.TABLE_STRUCTURE_PARSING_ERROR.value
                        if raw_has_text
                        else OCRFailureCategory.INVALID_EXTRACTION.value
                    ),
                    source_stage="structuring_parser",
                    error_code="NO_ITEMS_EXTRACTED" if raw_has_text else "EMPTY_OCR_TEXT",
                    detail=(
                        "Teks mentah tersedia namun tidak ada baris item yang cocok "
                        "dengan pola tabel."
                        if raw_has_text
                        else "Mesin OCR tidak menghasilkan teks terbaca dari dokumen."
                    ),
                    actor_id=actor.user_id,
                )
            )

        # Persist editable header fields (always exposing canonical fields cleanly)
        fields_by_name = {f.field_name: f for f in structured.fields}
        for canonical_name in (
            "document_number",
            "transaction_date",
            "supplier_name",
            "grand_total",
        ):
            dto = fields_by_name.get(canonical_name)
            if dto is not None:
                if dto.validation_status == FieldValidationStatus.MISSING:
                    self._session.add(
                        OCRFailureRecord(
                            store_id=document.store_id,
                            document_id=document.id,
                            extraction_id=extraction.id,
                            failure_category=OCRFailureCategory.MISSING_INFORMATION.value,
                            source_stage="structuring_parser",
                            error_code="FIELD_MISSING",
                            field_name=canonical_name,
                            detail=(
                                f"Field '{canonical_name}' tidak ditemukan pada hasil ekstraksi."
                            ),
                            actor_id=actor.user_id,
                        )
                    )
                self._session.add(
                    OCRExtractionField(
                        store_id=document.store_id,
                        document_id=document.id,
                        extraction_id=extraction.id,
                        field_name=dto.field_name,
                        extracted_value=dto.extracted_value,
                        normalized_value=dto.normalized_value,
                        ocr_confidence=_to_score_decimal(dto.ocr_confidence),
                        confidence_granularity=dto.confidence_granularity.value,
                        extraction_confidence=_to_score_decimal(dto.extraction_confidence),
                        source_text=dto.source_text,
                        bounding_box_json={"box": dto.bounding_box} if dto.bounding_box else None,
                        validation_status=dto.validation_status.value,
                        validation_note=dto.validation_note,
                    )
                )
            else:
                self._session.add(
                    OCRFailureRecord(
                        store_id=document.store_id,
                        document_id=document.id,
                        extraction_id=extraction.id,
                        failure_category=OCRFailureCategory.MISSING_INFORMATION.value,
                        source_stage="structuring_parser",
                        error_code="FIELD_MISSING",
                        field_name=canonical_name,
                        detail=(f"Field '{canonical_name}' tidak ditemukan pada hasil ekstraksi."),
                        actor_id=actor.user_id,
                    )
                )
                self._session.add(
                    OCRExtractionField(
                        store_id=document.store_id,
                        document_id=document.id,
                        extraction_id=extraction.id,
                        field_name=canonical_name,
                        extracted_value=None,
                        normalized_value=None,
                        ocr_confidence=None,
                        confidence_granularity="none",
                        extraction_confidence=None,
                        validation_status=FieldValidationStatus.MISSING.value,
                        validation_note=(
                            f"Field '{canonical_name}' tidak ditemukan pada hasil OCR; "
                            "lengkapi secara manual bila tersedia pada nota."
                        ),
                    )
                )

        # Persist line items (NEVER inventing expiry dates!)
        for item_dto in structured.items:
            if item_dto.validation_status == FieldValidationStatus.UNREADABLE:
                self._session.add(
                    OCRFailureRecord(
                        store_id=document.store_id,
                        document_id=document.id,
                        extraction_id=extraction.id,
                        failure_category=OCRFailureCategory.INCORRECT_CHARACTER_RECOGNITION.value,
                        source_stage="structuring_parser",
                        error_code="UNREADABLE_LINE_ITEM",
                        field_name="item_name",
                        detail=(item_dto.raw_line_text or "Baris item tidak terbaca")[:500],
                        actor_id=actor.user_id,
                    )
                )
            self._session.add(
                OCRExtractionLineItem(
                    store_id=document.store_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    line_number=item_dto.line_number,
                    raw_line_text=item_dto.raw_line_text,
                    extracted_product_name=item_dto.product_name,
                    extracted_quantity=item_dto.quantity,
                    extracted_unit=item_dto.unit,
                    extracted_unit_price=item_dto.unit_price,
                    extracted_line_total=item_dto.line_total,
                    extracted_expiry_date=item_dto.explicit_expiry_date,
                    expiry_source=item_dto.expiry_source,
                    entry_source="ocr",
                    expiration_status=None,
                    expiration_date=None,
                    matched_product_id=item_dto.matched_product_id,
                    product_match_status=item_dto.product_match_status.value,
                    product_match_score=_to_score_decimal(item_dto.product_match_score),
                    product_match_candidates_json=[
                        c.model_dump(mode="json") for c in item_dto.product_match_candidates
                    ],
                    ocr_confidence=_to_score_decimal(item_dto.ocr_confidence),
                    confidence_granularity=item_dto.confidence_granularity.value,
                    extraction_confidence=_to_score_decimal(item_dto.extraction_confidence),
                    bounding_box_json={"box": item_dto.bounding_box}
                    if item_dto.bounding_box
                    else None,
                    arithmetic_consistent=item_dto.arithmetic_consistent,
                    validation_status=item_dto.validation_status.value,
                    validation_note=item_dto.validation_note,
                )
            )

        # Update inferred document_type ONLY if still unknown (human confirmation still required)
        if (
            document.document_type == OCRDocumentType.UNKNOWN.value
            and structured.inferred_document_type != OCRDocumentType.UNKNOWN
        ):
            document.document_type = structured.inferred_document_type.value
            document.document_type_confirmed = False

        # Every extracted document MUST enter human verification — NEVER auto-approved!
        document.active_extraction_id = extraction.id
        document.processing_status = OCRDocumentStatus.NEEDS_REVIEW.value
        document.verified_by = None
        document.verified_at = None
        self._session.flush()

        # Reload children before duplicate scan & serialization
        loaded_extraction = self._repo.get_extraction_by_id(extraction.id)
        assert loaded_extraction is not None

        # Subphase 10.8: Multi-signal duplicate scan (FR-023)
        self._duplicates.scan_after_extraction_in_tx(document, loaded_extraction)

        self._session.add(
            OCRRevisionHistory(
                store_id=document.store_id,
                document_id=document.id,
                extraction_id=extraction.id,
                action="ocr_extracted",
                previous_status=previous_status,
                new_status=document.processing_status,
                changed_fields_json={
                    "attempt_number": attempt_number,
                    "ocr_provider": extraction.ocr_provider,
                    "item_count": len(structured.items),
                    "inferred_document_type": structured.inferred_document_type.value,
                    "arithmetic_valid": extraction.arithmetic_valid,
                    "duplicate_status": document.duplicate_status,
                },
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="ocr_document.extracted",
            entity_type="ocr_document",
            entity_id=document.id,
            metadata={
                "extraction_id": str(extraction.id),
                "attempt_number": attempt_number,
                "ocr_provider": extraction.ocr_provider,
                "item_count": len(structured.items),
                "duplicate_status": document.duplicate_status,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        reloaded_doc = self._repo.get_document_by_id(document.id)
        reloaded_ext = self._repo.get_extraction_by_id(extraction.id)
        assert reloaded_doc is not None and reloaded_ext is not None
        duplicates = self._repo.list_duplicate_matches_for_document(reloaded_doc.id)
        return to_structured_extraction_response(reloaded_doc, reloaded_ext, duplicates)
