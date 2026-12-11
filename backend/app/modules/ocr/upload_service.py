"""FR-019 (P0) Receipt Image Upload, Quality Gating & Private Storage Lifecycle Service."""

import contextlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import BinaryIO

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.ocr import ImageQualityAssessor, ReceiptImageValidator
from app.core.config.settings import Settings, get_settings
from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.db.models.ocr_document import OCRDocument, OCRFailureRecord, OCRRevisionHistory
from app.integrations.object_storage import (
    ObjectStorageProvider,
    build_private_storage_key,
    create_object_storage_provider,
)
from app.modules.audit.service import AuditService
from app.modules.ocr.duplicate_service import DuplicateDocumentDetector
from app.modules.ocr.enums import (
    DownstreamPostingStatus,
    ImageQualityStatus,
    OCRDocumentStatus,
    OCRDocumentType,
    OCRFailureCategory,
)
from app.modules.ocr.exceptions import (
    InvalidOCRDataError,
    OCRDocumentNotFoundError,
    OCRIdempotencyConflictError,
    UnreadableImageError,
)
from app.modules.ocr.repository import OCRRepository
from app.modules.ocr.schemas import OCRDocumentResponse
from app.modules.ocr.serializers import to_document_response
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError

DEFAULT_RETENTION_POLICY_CODE = "kulakan_receipt_5y"
DEFAULT_RETENTION_DAYS = 365 * 5


class OCRUploadService:
    """Validates, quality-checks, privately stores, and retrieves uploaded receipt images."""

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings | None = None,
        storage_provider: ObjectStorageProvider | None = None,
        validator: ReceiptImageValidator | None = None,
        quality_assessor: ImageQualityAssessor | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._storage = storage_provider
        self._validator = validator or ReceiptImageValidator(self._settings)
        self._quality = quality_assessor or ImageQualityAssessor()
        self._repo = OCRRepository(session)
        self._audit = AuditService(session)
        self._duplicates = DuplicateDocumentDetector(session)

    def _get_storage(self) -> ObjectStorageProvider:
        if self._storage is None:
            self._storage = create_object_storage_provider(self._settings)
        return self._storage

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
        """Validate receipt image, assess quality, store privately, and persist OCRDocument."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to upload receipt documents for OCR.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)

        cleaned_idem: str | None = None
        if idempotency_key is not None:
            cleaned_idem = idempotency_key.strip()
            if not cleaned_idem:
                raise InvalidOCRDataError("Idempotency-Key cannot be blank whitespace.")
            if len(cleaned_idem) > 128:
                raise InvalidOCRDataError("Idempotency-Key must be at most 128 characters.")

        if file_stream is not None:
            validated = self._validator.validate_stream(
                file_stream,
                filename=filename,
                declared_mime_type=declared_mime_type,
            )
        elif file_bytes is not None:
            validated = self._validator.validate_bytes(
                file_bytes,
                filename=filename,
                declared_mime_type=declared_mime_type,
            )
        else:
            raise InvalidOCRDataError("File gambar nota wajib disertakan.")

        # Idempotent replay or conflict detection before writing to private storage
        if cleaned_idem is not None:
            existing = self._repo.get_document_by_upload_idempotency_key(
                scoped_store_id,
                cleaned_idem,
            )
            if existing is not None:
                if existing.sha256_checksum != validated.sha256_checksum:
                    raise OCRIdempotencyConflictError(
                        "Idempotency-Key sudah digunakan untuk file gambar yang berbeda."
                    )
                return to_document_response(existing)

        # Computer vision readability assessment prior to storage & OCR
        quality_report = self._quality.assess_bytes(
            validated.data,
            exif_orientation=validated.exif_orientation,
        )
        if quality_report.status == ImageQualityStatus.UNREADABLE:
            blocking_messages = [
                issue.message for issue in quality_report.issues if issue.severity == "blocking"
            ]
            blocking_actions = [
                issue.recommended_action
                for issue in quality_report.issues
                if issue.severity == "blocking"
            ]
            summary_msg = (
                blocking_messages[0]
                if blocking_messages
                else "Gambar nota tidak terbaca untuk pemrosesan OCR."
            )
            blocking_codes = {
                issue.code for issue in quality_report.issues if issue.severity == "blocking"
            }
            if "IMAGE_TOO_BLURRY" in blocking_codes:
                fail_cat = OCRFailureCategory.BLURRY_IMAGE
            elif blocking_codes & {"DOCUMENT_CROPPED", "IMAGE_CROPPED", "IMAGE_EDGES_CLIPPED"}:
                fail_cat = OCRFailureCategory.CROPPED_RECEIPT
            else:
                fail_cat = OCRFailureCategory.INVALID_EXTRACTION
            primary_code = next(iter(sorted(blocking_codes)), "UNREADABLE_IMAGE")
            self._session.add(
                OCRFailureRecord(
                    store_id=scoped_store_id,
                    document_id=None,
                    extraction_id=None,
                    failure_category=fail_cat.value,
                    source_stage="upload_quality_gate",
                    error_code=primary_code,
                    detail=summary_msg[:500],
                    actor_id=actor.user_id,
                )
            )
            try:
                self._session.commit()
            except Exception:
                self._session.rollback()
            raise UnreadableImageError(
                summary_msg,
                details={
                    "image_quality_status": quality_report.status.value,
                    "quality_report": quality_report.model_dump(mode="json"),
                    "recommended_actions": blocking_actions,
                },
            )

        cleaned_notes = (
            clean_display_text(notes, field_name="Notes", max_length=500)
            if notes is not None
            else None
        )

        storage = self._get_storage()
        now = datetime.now(UTC)
        storage_key = build_private_storage_key(
            store_id=scoped_store_id,
            extension=validated.extension,
            now=now,
        )

        # Store original binary bytes privately FIRST (never mutated by preprocessing)
        stored_meta = storage.put_bytes(
            storage_key=storage_key,
            data=validated.data,
            content_type=validated.mime_type,
        )

        document = OCRDocument(
            store_id=scoped_store_id,
            uploaded_by=actor.user_id,
            document_type=document_type.value,
            document_type_confirmed=(document_type != OCRDocumentType.UNKNOWN),
            original_filename=validated.sanitized_filename,
            storage_provider=stored_meta.storage_provider,
            storage_key=stored_meta.storage_key,
            mime_type=validated.mime_type,
            file_size_bytes=validated.size_bytes,
            sha256_checksum=validated.sha256_checksum,
            image_width=validated.width,
            image_height=validated.height,
            image_quality_status=quality_report.status.value,
            image_quality_report_json=quality_report.model_dump(mode="json"),
            processing_status=OCRDocumentStatus.UPLOADED.value,
            duplicate_status="not_checked",
            upload_idempotency_key=cleaned_idem,
            downstream_posting_status=DownstreamPostingStatus.NOT_POSTED.value,
            retention_policy_code=DEFAULT_RETENTION_POLICY_CODE,
            retention_expires_at=now + timedelta(days=DEFAULT_RETENTION_DAYS),
            notes=cleaned_notes,
        )

        try:
            self._session.add(document)
            self._session.flush()

            # Immediate exact-checksum duplicate check (FR-023) without deleting either file
            self._duplicates.scan_exact_checksum_in_tx(document)

            revision = OCRRevisionHistory(
                store_id=scoped_store_id,
                document_id=document.id,
                extraction_id=None,
                action="document_uploaded",
                previous_status=None,
                new_status=document.processing_status,
                changed_fields_json={
                    "original_filename": document.original_filename,
                    "document_type": document.document_type,
                    "image_quality_status": document.image_quality_status,
                    "duplicate_status": document.duplicate_status,
                },
                actor_id=actor.user_id,
            )
            self._session.add(revision)

            self._audit.record_event(
                store_id=scoped_store_id,
                actor_id=actor.user_id,
                action="ocr_document.uploaded",
                entity_type="ocr_document",
                entity_id=document.id,
                metadata={
                    "document_type": document.document_type,
                    "mime_type": document.mime_type,
                    "file_size_bytes": document.file_size_bytes,
                    "image_quality_status": document.image_quality_status,
                    "duplicate_status": document.duplicate_status,
                },
            )
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            # Best-effort cleanup of orphaned private object when DB transaction fails
            with contextlib.suppress(Exception):
                storage.delete_object(stored_meta.storage_key)
            if cleaned_idem is not None:
                existing = self._repo.get_document_by_upload_idempotency_key(
                    scoped_store_id,
                    cleaned_idem,
                )
                if existing is not None:
                    if existing.sha256_checksum != validated.sha256_checksum:
                        raise OCRIdempotencyConflictError(
                            "Idempotency-Key sudah digunakan untuk file gambar yang berbeda."
                        ) from exc
                    return to_document_response(existing)
            raise
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            with contextlib.suppress(Exception):
                storage.delete_object(stored_meta.storage_key)
            raise

        self._audit.emit_committed_events()
        return to_document_response(document)

    def retrieve_original_file(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> tuple[bytes, str, str]:
        """Authorized private retrieval of original uploaded receipt bytes (never public URLs)."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to access receipt document files.")
        document = self._repo.get_document_by_id(document_id)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        storage = self._get_storage()
        raw_bytes, _stored_mime = storage.get_bytes(document.storage_key)
        return raw_bytes, document.mime_type, document.original_filename
