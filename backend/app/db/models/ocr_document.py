"""Phase 10 Vision OCR ORM models enforcing strict 6-layer human-verification separation."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    event,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.product import Product
    from app.db.models.store import Store
    from app.db.models.supplier import Supplier


class OCRDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Original uploaded receipt document metadata & verification lifecycle (PRD §15.2).

    Binary image content is stored strictly in private object storage referenced by
    ``storage_key`` — never embedded as Base64 in PostgreSQL.
    """

    __tablename__ = "ocr_documents"
    __table_args__ = (
        CheckConstraint("file_size_bytes > 0", name="positive_file_size"),
        CheckConstraint(
            "document_type IN ('purchase_receipt', 'supplier_document', "
            "'consignment_handover', 'expense_receipt', 'unknown')",
            name="valid_document_type",
        ),
        CheckConstraint(
            "processing_status IN ('uploaded', 'validating', 'processing', "
            "'extracted', 'needs_review', 'approved', 'rejected', 'failed')",
            name="valid_processing_status",
        ),
        CheckConstraint(
            "image_quality_status IN ('not_evaluated', 'acceptable', 'warning', 'unreadable')",
            name="valid_image_quality_status",
        ),
        CheckConstraint(
            "duplicate_status IN ('not_checked', 'none', 'suspected', "
            "'confirmed_duplicate', 'confirmed_distinct')",
            name="valid_duplicate_status",
        ),
        CheckConstraint(
            "downstream_posting_status IN ('not_posted', 'pending_downstream_action', "
            "'posted_to_inventory', 'posted_to_consignment', 'ready_for_expense_phase11', "
            "'posting_failed')",
            name="valid_downstream_posting_status",
        ),
        CheckConstraint(
            "processing_status != 'approved' OR approved_at IS NOT NULL",
            name="approved_requires_approved_at",
        ),
        CheckConstraint(
            "processing_status != 'rejected' OR rejected_at IS NOT NULL",
            name="rejected_requires_rejected_at",
        ),
        CheckConstraint(
            "downstream_posting_status IN ('not_posted', 'pending_downstream_action') "
            "OR processing_status = 'approved'",
            name="downstream_posting_requires_approval",
        ),
        Index(
            "uq_ocr_documents_store_upload_idempotency_key",
            "store_id",
            "upload_idempotency_key",
            unique=True,
            postgresql_where=text("upload_idempotency_key IS NOT NULL"),
            sqlite_where=text("upload_idempotency_key IS NOT NULL"),
        ),
        Index(
            "ix_ocr_documents_store_status_created",
            "store_id",
            "processing_status",
            "created_at",
        ),
        Index("ix_ocr_documents_store_checksum", "store_id", "sha256_checksum"),
        Index("ix_ocr_documents_store_duplicate", "store_id", "duplicate_status"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    document_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unknown",
        server_default="unknown",
        index=True,
    )
    document_type_confirmed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_provider: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True, index=True)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    image_width: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    image_height: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    image_quality_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_evaluated",
        server_default="not_evaluated",
        index=True,
    )
    image_quality_report_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    processing_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="uploaded",
        server_default="uploaded",
        index=True,
    )
    duplicate_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_checked",
        server_default="not_checked",
        index=True,
    )
    active_extraction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
        default=None,
        index=True,
    )
    upload_idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    rejected_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    rejection_reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )
    downstream_posting_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="not_posted",
        server_default="not_posted",
        index=True,
    )
    downstream_reference_type: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    downstream_reference_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    downstream_posted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    retention_policy_code: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    retention_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    approval_idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    store: Mapped["Store"] = relationship()
    extractions: Mapped[list["OCRExtraction"]] = relationship(
        back_populates="document",
        order_by="OCRExtraction.attempt_number.asc()",
    )
    revisions: Mapped[list["OCRRevisionHistory"]] = relationship(
        back_populates="document",
        order_by="OCRRevisionHistory.created_at.asc()",
    )


class OCRExtraction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single OCR extraction attempt preserving immutable raw OCR separate from verified data."""

    __tablename__ = "ocr_extractions"
    __table_args__ = (
        CheckConstraint("attempt_number >= 1", name="positive_attempt_number"),
        CheckConstraint(
            "processing_status IN ('processing', 'completed', 'partial', 'failed')",
            name="valid_processing_status",
        ),
        CheckConstraint(
            "supplier_match_status IN ('matched', 'ambiguous', 'not_found', 'not_applicable')",
            name="valid_supplier_match_status",
        ),
        CheckConstraint(
            "confidence_granularity IN ('character', 'word', 'line', 'block', 'none')",
            name="valid_extraction_confidence_granularity",
        ),
        UniqueConstraint(
            "document_id",
            "attempt_number",
            name="uq_ocr_extractions_document_id_attempt_number",
        ),
        Index(
            "ix_ocr_extractions_store_doc_num",
            "store_id",
            "extracted_document_number",
        ),
        Index(
            "ix_ocr_extractions_store_tx_date",
            "store_id",
            "extracted_transaction_date",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    ocr_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    ocr_model_version: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    processing_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="processing",
        server_default="processing",
        index=True,
    )
    # Layer 2: Immutable Raw OCR Output (never overwritten by human edits)
    raw_extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    raw_regions_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    preprocessing_metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    # Layer 3: Immutable initial structured machine extraction
    structured_extraction_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    # Layer 4/5: Separate human-corrected / approved structured snapshot
    verified_data_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    extracted_document_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        default=None,
    )
    extracted_transaction_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        default=None,
    )
    extracted_supplier_name: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        default=None,
    )
    matched_supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    supplier_match_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_applicable",
        server_default="not_applicable",
    )
    supplier_match_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        default=None,
    )
    supplier_match_candidates_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    extracted_grand_total: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    extracted_discount_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    extracted_tax_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    extracted_additional_fee: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    extracted_store_info: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
        default=None,
    )
    extracted_notes: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )
    arithmetic_valid: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=None)
    arithmetic_warnings_json: Mapped[list[str] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    overall_ocr_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        default=None,
    )
    confidence_granularity: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="none",
        server_default="none",
    )
    confidence_available: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    processing_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    document: Mapped["OCRDocument"] = relationship(back_populates="extractions")
    matched_supplier: Mapped["Supplier | None"] = relationship()
    fields: Mapped[list["OCRExtractionField"]] = relationship(
        back_populates="extraction",
        cascade="all, delete-orphan",
        order_by="OCRExtractionField.field_name.asc()",
    )
    line_items: Mapped[list["OCRExtractionLineItem"]] = relationship(
        back_populates="extraction",
        cascade="all, delete-orphan",
        order_by="OCRExtractionLineItem.line_number.asc()",
    )


class OCRExtractionField(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-field extraction metadata separating raw OCR value from user-corrected value."""

    __tablename__ = "ocr_extraction_fields"
    __table_args__ = (
        CheckConstraint(
            "validation_status IN ('valid', 'low_confidence', 'unreadable', 'missing', "
            "'ambiguous', 'mismatch', 'user_corrected', 'user_verified')",
            name="valid_validation_status",
        ),
        CheckConstraint(
            "confidence_granularity IN ('character', 'word', 'line', 'block', 'none')",
            name="valid_field_confidence_granularity",
        ),
        UniqueConstraint(
            "extraction_id",
            "field_name",
            name="uq_ocr_extraction_fields_extraction_field_name",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    extraction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_extractions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    extracted_value: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    corrected_value: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    ocr_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        default=None,
    )
    confidence_granularity: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="none",
        server_default="none",
    )
    extraction_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        default=None,
    )
    source_text: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    bounding_box_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="valid",
        server_default="valid",
    )
    validation_note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    corrected_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    corrected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    extraction: Mapped["OCRExtraction"] = relationship(back_populates="fields")


class OCRExtractionLineItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Multi-item receipt line storing raw OCR values, product match, and separate user edits."""

    __tablename__ = "ocr_extraction_line_items"
    __table_args__ = (
        CheckConstraint("line_number >= 1", name="positive_line_number"),
        CheckConstraint(
            "product_match_status IN ('matched', 'ambiguous', 'not_found', 'not_applicable')",
            name="valid_product_match_status",
        ),
        CheckConstraint(
            "validation_status IN ('valid', 'low_confidence', 'unreadable', 'missing', "
            "'ambiguous', 'mismatch', 'user_corrected', 'user_verified')",
            name="valid_validation_status",
        ),
        CheckConstraint(
            "confidence_granularity IN ('character', 'word', 'line', 'block', 'none')",
            name="valid_line_confidence_granularity",
        ),
        CheckConstraint(
            "expiration_status IS NULL OR expiration_status IN "
            "('known', 'unknown_needs_inspection', 'not_applicable')",
            name="valid_expiration_status",
        ),
        CheckConstraint(
            "expiry_source IN ('none', 'ocr_explicit', 'manual', 'default_shelf_life_estimated')",
            name="valid_ocr_line_expiry_source",
        ),
        CheckConstraint(
            "entry_source IN ('ocr', 'ocr_corrected', 'manual')",
            name="valid_ocr_line_entry_source",
        ),
        UniqueConstraint(
            "extraction_id",
            "line_number",
            name="uq_ocr_extraction_line_items_extraction_line",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    extraction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_extractions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_line_text: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    extracted_product_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        default=None,
    )
    extracted_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    extracted_unit: Mapped[str | None] = mapped_column(String(50), nullable=True, default=None)
    extracted_unit_price: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    extracted_line_total: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    corrected_product_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        default=None,
    )
    corrected_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    corrected_unit: Mapped[str | None] = mapped_column(String(50), nullable=True, default=None)
    corrected_unit_price: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    corrected_line_total: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
        default=None,
    )
    # Expiry fields are NEVER fabricated from transaction date; extracted_expiry_date is only
    # populated from explicit ED/EXP labels on the receipt and stays unconfirmed until review.
    extracted_expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    expiry_source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="none",
        server_default="none",
    )
    expiry_confirmed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    entry_source: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="ocr",
        server_default="ocr",
    )
    expiration_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    expiration_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    matched_product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    product_match_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_found",
        server_default="not_found",
    )
    product_match_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        default=None,
    )
    product_match_candidates_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    ocr_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        default=None,
    )
    confidence_granularity: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="none",
        server_default="none",
    )
    extraction_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        default=None,
    )
    bounding_box_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    arithmetic_consistent: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        default=None,
    )
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="valid",
        server_default="valid",
    )
    validation_note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    is_deleted_by_user: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    corrected_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    corrected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    extraction: Mapped["OCRExtraction"] = relationship(back_populates="line_items")
    matched_product: Mapped["Product | None"] = relationship()


class OCRRevisionHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only revision and decision audit trail for every OCR document lifecycle action."""

    __tablename__ = "ocr_revision_histories"
    __table_args__ = (Index("ix_ocr_revisions_document_created", "document_id", "created_at"),)

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    extraction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_extractions.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    new_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    changed_fields_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    document: Mapped["OCRDocument"] = relationship(back_populates="revisions")


class OCRDuplicateMatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Suspected duplicate document pairs flagged for human confirmation (FR-023 P1)."""

    __tablename__ = "ocr_duplicate_matches"
    __table_args__ = (
        CheckConstraint("document_id != matched_document_id", name="distinct_documents"),
        CheckConstraint(
            "review_status IN ('suspected', 'confirmed_duplicate', 'confirmed_distinct')",
            name="valid_review_status",
        ),
        UniqueConstraint(
            "document_id",
            "matched_document_id",
            name="uq_ocr_duplicate_matches_pair",
        ),
        Index("ix_ocr_duplicate_matches_store_doc", "store_id", "document_id"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    matched_document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    similarity_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    match_reasons_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    evidence_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    review_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="suspected",
        server_default="suspected",
        index=True,
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    document: Mapped["OCRDocument"] = relationship(foreign_keys=[document_id])
    matched_document: Mapped["OCRDocument"] = relationship(foreign_keys=[matched_document_id])


_FAILURE_CATEGORIES_SQL = (
    "('blurry_image', 'cropped_receipt', 'incorrect_character_recognition', "
    "'numeric_recognition_error', 'table_structure_parsing_error', 'item_mapping_error', "
    "'missing_information', 'invalid_extraction', 'provider_failure')"
)


class OCRFieldCorrection(UUIDPrimaryKeyMixin, Base):
    """Append-only field-level audit trail preserving raw OCR value alongside user corrections."""

    __tablename__ = "ocr_field_corrections"
    __table_args__ = (
        CheckConstraint(
            "validation_status IN ('valid', 'low_confidence', 'unreadable', 'missing', "
            "'ambiguous', 'mismatch', 'user_corrected', 'user_verified')",
            name="valid_correction_validation_status",
        ),
        CheckConstraint(
            f"failure_category IS NULL OR failure_category IN {_FAILURE_CATEGORIES_SQL}",
            name="valid_correction_failure_category",
        ),
        CheckConstraint(
            "training_consent_status IN "
            "('not_approved', 'pending_review', 'approved_curated', 'excluded')",
            name="valid_training_consent_status",
        ),
        Index("ix_ocr_field_corrections_doc_created", "document_id", "created_at"),
        Index("ix_ocr_field_corrections_store_field", "store_id", "field_name"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    extraction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_extractions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_extraction_line_items.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    original_ocr_value: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    previous_value: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    corrected_value: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    validation_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="user_corrected",
        server_default="user_corrected",
    )
    failure_category: Mapped[str | None] = mapped_column(String(48), nullable=True, default=None)
    ocr_confidence_at_edit: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        default=None,
    )
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    training_consent_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="not_approved",
        server_default="not_approved",
    )
    corrected_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )


class OCRFailureRecord(UUIDPrimaryKeyMixin, Base):
    """Append-only structured OCR error & failure taxonomy log for Phase 4 quality analytics."""

    __tablename__ = "ocr_failure_records"
    __table_args__ = (
        CheckConstraint(
            f"failure_category IN {_FAILURE_CATEGORIES_SQL}",
            name="valid_failure_category",
        ),
        CheckConstraint(
            "source_stage IN ('upload_quality_gate', 'ocr_provider', 'structuring_parser', "
            "'catalog_matching', 'human_correction', 'human_rejection')",
            name="valid_failure_source_stage",
        ),
        Index("ix_ocr_failure_records_store_cat", "store_id", "failure_category"),
        Index("ix_ocr_failure_records_store_created", "store_id", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    extraction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_extractions.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    failure_category: Mapped[str] = mapped_column(String(48), nullable=False)
    source_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    field_name: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    detail: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )


def _block_immutable_mutation(_mapper: Any, _connection: Any, target: Any) -> None:
    raise ValueError(
        f"{type(target).__name__} records are strictly append-only "
        "and cannot be updated or deleted."
    )


for _immutable_cls in (OCRFieldCorrection, OCRFailureRecord):
    event.listen(_immutable_cls, "before_update", _block_immutable_mutation)
    event.listen(_immutable_cls, "before_delete", _block_immutable_mutation)
