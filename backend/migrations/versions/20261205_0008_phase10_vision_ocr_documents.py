"""Phase 10 Vision OCR documents, extractions, fields, line items, revisions & duplicate matches.

Revision ID: 20261205_0008
Revises: 20261205_0007
Create Date: 2026-12-05 09:46:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261205_0008"
down_revision: str | None = "20261205_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Phase 10 Vision OCR tables enforcing human-verification & storage separation."""
    op.create_table(
        "ocr_documents",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column("document_type", sa.String(length=32), server_default="unknown", nullable=False),
        sa.Column(
            "document_type_confirmed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_provider", sa.String(length=32), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column("image_width", sa.Integer(), nullable=True),
        sa.Column("image_height", sa.Integer(), nullable=True),
        sa.Column(
            "image_quality_status",
            sa.String(length=24),
            server_default="not_evaluated",
            nullable=False,
        ),
        sa.Column("image_quality_report_json", sa.JSON(), nullable=True),
        sa.Column(
            "processing_status",
            sa.String(length=24),
            server_default="uploaded",
            nullable=False,
        ),
        sa.Column(
            "duplicate_status",
            sa.String(length=24),
            server_default="not_checked",
            nullable=False,
        ),
        sa.Column("active_extraction_id", sa.Uuid(), nullable=True),
        sa.Column("upload_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("verified_by", sa.Uuid(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_by", sa.Uuid(), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column(
            "downstream_posting_status",
            sa.String(length=32),
            server_default="not_posted",
            nullable=False,
        ),
        sa.Column("downstream_reference_type", sa.String(length=64), nullable=True),
        sa.Column("downstream_reference_id", sa.String(length=128), nullable=True),
        sa.Column("downstream_posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retention_policy_code", sa.String(length=64), nullable=True),
        sa.Column("retention_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("file_size_bytes > 0", name=op.f("ck_ocr_documents_positive_file_size")),
        sa.CheckConstraint(
            "document_type IN ('purchase_receipt', 'supplier_document', "
            "'consignment_handover', 'expense_receipt', 'unknown')",
            name=op.f("ck_ocr_documents_valid_document_type"),
        ),
        sa.CheckConstraint(
            "processing_status IN ('uploaded', 'validating', 'processing', "
            "'extracted', 'needs_review', 'approved', 'rejected', 'failed')",
            name=op.f("ck_ocr_documents_valid_processing_status"),
        ),
        sa.CheckConstraint(
            "image_quality_status IN ('not_evaluated', 'acceptable', 'warning', 'unreadable')",
            name=op.f("ck_ocr_documents_valid_image_quality_status"),
        ),
        sa.CheckConstraint(
            "duplicate_status IN ('not_checked', 'none', 'suspected', "
            "'confirmed_duplicate', 'confirmed_distinct')",
            name=op.f("ck_ocr_documents_valid_duplicate_status"),
        ),
        sa.CheckConstraint(
            "downstream_posting_status IN ('not_posted', 'pending_downstream_action', "
            "'posted_to_inventory', 'posted_to_consignment', 'ready_for_expense_phase11', "
            "'posting_failed')",
            name=op.f("ck_ocr_documents_valid_downstream_posting_status"),
        ),
        sa.CheckConstraint(
            "processing_status != 'approved' OR approved_at IS NOT NULL",
            name=op.f("ck_ocr_documents_approved_requires_approved_at"),
        ),
        sa.CheckConstraint(
            "processing_status != 'rejected' OR rejected_at IS NOT NULL",
            name=op.f("ck_ocr_documents_rejected_requires_rejected_at"),
        ),
        sa.CheckConstraint(
            "downstream_posting_status IN ('not_posted', 'pending_downstream_action') "
            "OR processing_status = 'approved'",
            name=op.f("ck_ocr_documents_downstream_posting_requires_approval"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"],
            ["users.id"],
            name=op.f("fk_ocr_documents_approved_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["rejected_by"],
            ["users.id"],
            name=op.f("fk_ocr_documents_rejected_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_ocr_documents_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"],
            ["users.id"],
            name=op.f("fk_ocr_documents_uploaded_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"],
            ["users.id"],
            name=op.f("fk_ocr_documents_verified_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ocr_documents")),
    )
    op.create_index(
        op.f("ix_ocr_documents_active_extraction_id"),
        "ocr_documents",
        ["active_extraction_id"],
    )
    op.create_index(op.f("ix_ocr_documents_document_type"), "ocr_documents", ["document_type"])
    op.create_index(
        op.f("ix_ocr_documents_downstream_posting_status"),
        "ocr_documents",
        ["downstream_posting_status"],
    )
    op.create_index(
        op.f("ix_ocr_documents_duplicate_status"),
        "ocr_documents",
        ["duplicate_status"],
    )
    op.create_index(
        op.f("ix_ocr_documents_image_quality_status"),
        "ocr_documents",
        ["image_quality_status"],
    )
    op.create_index(
        op.f("ix_ocr_documents_processing_status"),
        "ocr_documents",
        ["processing_status"],
    )
    op.create_index(op.f("ix_ocr_documents_sha256_checksum"), "ocr_documents", ["sha256_checksum"])
    op.create_index(
        op.f("ix_ocr_documents_storage_key"),
        "ocr_documents",
        ["storage_key"],
        unique=True,
    )
    op.create_index(op.f("ix_ocr_documents_store_id"), "ocr_documents", ["store_id"])
    op.create_index(op.f("ix_ocr_documents_uploaded_by"), "ocr_documents", ["uploaded_by"])
    op.create_index(
        "ix_ocr_documents_store_status_created",
        "ocr_documents",
        ["store_id", "processing_status", "created_at"],
    )
    op.create_index(
        "ix_ocr_documents_store_checksum",
        "ocr_documents",
        ["store_id", "sha256_checksum"],
    )
    op.create_index(
        "ix_ocr_documents_store_duplicate",
        "ocr_documents",
        ["store_id", "duplicate_status"],
    )
    op.create_index(
        "uq_ocr_documents_store_upload_idempotency_key",
        "ocr_documents",
        ["store_id", "upload_idempotency_key"],
        unique=True,
        postgresql_where=sa.text("upload_idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("upload_idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "ocr_extractions",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("ocr_provider", sa.String(length=64), nullable=False),
        sa.Column("ocr_model_version", sa.String(length=128), nullable=True),
        sa.Column(
            "processing_status",
            sa.String(length=24),
            server_default="processing",
            nullable=False,
        ),
        sa.Column("raw_extracted_text", sa.Text(), nullable=True),
        sa.Column("raw_regions_json", sa.JSON(), nullable=True),
        sa.Column("preprocessing_metadata_json", sa.JSON(), nullable=True),
        sa.Column("structured_extraction_json", sa.JSON(), nullable=True),
        sa.Column("verified_data_json", sa.JSON(), nullable=True),
        sa.Column("extracted_document_number", sa.String(length=100), nullable=True),
        sa.Column("extracted_transaction_date", sa.Date(), nullable=True),
        sa.Column("extracted_supplier_name", sa.String(length=200), nullable=True),
        sa.Column("matched_supplier_id", sa.Uuid(), nullable=True),
        sa.Column(
            "supplier_match_status",
            sa.String(length=24),
            server_default="not_applicable",
            nullable=False,
        ),
        sa.Column("supplier_match_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("supplier_match_candidates_json", sa.JSON(), nullable=True),
        sa.Column("extracted_grand_total", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("arithmetic_valid", sa.Boolean(), nullable=True),
        sa.Column("arithmetic_warnings_json", sa.JSON(), nullable=True),
        sa.Column("overall_ocr_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("processing_duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "attempt_number >= 1",
            name=op.f("ck_ocr_extractions_positive_attempt_number"),
        ),
        sa.CheckConstraint(
            "processing_status IN ('processing', 'completed', 'partial', 'failed')",
            name=op.f("ck_ocr_extractions_valid_processing_status"),
        ),
        sa.CheckConstraint(
            "supplier_match_status IN ('matched', 'ambiguous', 'not_found', 'not_applicable')",
            name=op.f("ck_ocr_extractions_valid_supplier_match_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_ocr_extractions_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["ocr_documents.id"],
            name=op.f("fk_ocr_extractions_document_id_ocr_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["matched_supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_ocr_extractions_matched_supplier_id_suppliers"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_ocr_extractions_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ocr_extractions")),
        sa.UniqueConstraint(
            "document_id",
            "attempt_number",
            name="uq_ocr_extractions_document_id_attempt_number",
        ),
    )
    op.create_index(op.f("ix_ocr_extractions_document_id"), "ocr_extractions", ["document_id"])
    op.create_index(
        op.f("ix_ocr_extractions_matched_supplier_id"),
        "ocr_extractions",
        ["matched_supplier_id"],
    )
    op.create_index(
        op.f("ix_ocr_extractions_processing_status"),
        "ocr_extractions",
        ["processing_status"],
    )
    op.create_index(op.f("ix_ocr_extractions_store_id"), "ocr_extractions", ["store_id"])
    op.create_index(
        "ix_ocr_extractions_store_doc_num",
        "ocr_extractions",
        ["store_id", "extracted_document_number"],
    )
    op.create_index(
        "ix_ocr_extractions_store_tx_date",
        "ocr_extractions",
        ["store_id", "extracted_transaction_date"],
    )

    op.create_table(
        "ocr_extraction_fields",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_id", sa.Uuid(), nullable=False),
        sa.Column("field_name", sa.String(length=64), nullable=False),
        sa.Column("extracted_value", sa.Text(), nullable=True),
        sa.Column("normalized_value", sa.Text(), nullable=True),
        sa.Column("corrected_value", sa.Text(), nullable=True),
        sa.Column("ocr_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("extraction_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("source_text", sa.Text(), nullable=True),
        sa.Column("bounding_box_json", sa.JSON(), nullable=True),
        sa.Column(
            "validation_status",
            sa.String(length=24),
            server_default="valid",
            nullable=False,
        ),
        sa.Column("validation_note", sa.String(length=500), nullable=True),
        sa.Column("corrected_by", sa.Uuid(), nullable=True),
        sa.Column("corrected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "validation_status IN ('valid', 'low_confidence', 'unreadable', "
            "'ambiguous', 'mismatch', 'user_corrected', 'user_verified')",
            name=op.f("ck_ocr_extraction_fields_valid_validation_status"),
        ),
        sa.ForeignKeyConstraint(
            ["corrected_by"],
            ["users.id"],
            name=op.f("fk_ocr_extraction_fields_corrected_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["ocr_documents.id"],
            name=op.f("fk_ocr_extraction_fields_document_id_ocr_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["extraction_id"],
            ["ocr_extractions.id"],
            name=op.f("fk_ocr_extraction_fields_extraction_id_ocr_extractions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_ocr_extraction_fields_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ocr_extraction_fields")),
        sa.UniqueConstraint(
            "extraction_id",
            "field_name",
            name="uq_ocr_extraction_fields_extraction_field_name",
        ),
    )
    op.create_index(
        op.f("ix_ocr_extraction_fields_document_id"),
        "ocr_extraction_fields",
        ["document_id"],
    )
    op.create_index(
        op.f("ix_ocr_extraction_fields_extraction_id"),
        "ocr_extraction_fields",
        ["extraction_id"],
    )
    op.create_index(
        op.f("ix_ocr_extraction_fields_store_id"),
        "ocr_extraction_fields",
        ["store_id"],
    )

    op.create_table(
        "ocr_extraction_line_items",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_id", sa.Uuid(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("raw_line_text", sa.Text(), nullable=True),
        sa.Column("extracted_product_name", sa.String(length=255), nullable=True),
        sa.Column("extracted_quantity", sa.Integer(), nullable=True),
        sa.Column("extracted_unit_price", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("extracted_line_total", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("corrected_product_name", sa.String(length=255), nullable=True),
        sa.Column("corrected_quantity", sa.Integer(), nullable=True),
        sa.Column("corrected_unit_price", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("corrected_line_total", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("expiration_status", sa.String(length=32), nullable=True),
        sa.Column("expiration_date", sa.Date(), nullable=True),
        sa.Column("matched_product_id", sa.Uuid(), nullable=True),
        sa.Column(
            "product_match_status",
            sa.String(length=24),
            server_default="not_found",
            nullable=False,
        ),
        sa.Column("product_match_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("product_match_candidates_json", sa.JSON(), nullable=True),
        sa.Column("ocr_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("extraction_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("bounding_box_json", sa.JSON(), nullable=True),
        sa.Column("arithmetic_consistent", sa.Boolean(), nullable=True),
        sa.Column(
            "validation_status",
            sa.String(length=24),
            server_default="valid",
            nullable=False,
        ),
        sa.Column("validation_note", sa.String(length=500), nullable=True),
        sa.Column(
            "is_deleted_by_user",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("corrected_by", sa.Uuid(), nullable=True),
        sa.Column("corrected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "line_number >= 1",
            name=op.f("ck_ocr_extraction_line_items_positive_line_number"),
        ),
        sa.CheckConstraint(
            "product_match_status IN ('matched', 'ambiguous', 'not_found', 'not_applicable')",
            name=op.f("ck_ocr_extraction_line_items_valid_product_match_status"),
        ),
        sa.CheckConstraint(
            "validation_status IN ('valid', 'low_confidence', 'unreadable', "
            "'ambiguous', 'mismatch', 'user_corrected', 'user_verified')",
            name=op.f("ck_ocr_extraction_line_items_valid_validation_status"),
        ),
        sa.CheckConstraint(
            "expiration_status IS NULL OR expiration_status IN "
            "('known', 'unknown_needs_inspection', 'not_applicable')",
            name=op.f("ck_ocr_extraction_line_items_valid_expiration_status"),
        ),
        sa.ForeignKeyConstraint(
            ["corrected_by"],
            ["users.id"],
            name=op.f("fk_ocr_extraction_line_items_corrected_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["ocr_documents.id"],
            name=op.f("fk_ocr_extraction_line_items_document_id_ocr_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["extraction_id"],
            ["ocr_extractions.id"],
            name=op.f("fk_ocr_extraction_line_items_extraction_id_ocr_extractions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["matched_product_id"],
            ["products.id"],
            name=op.f("fk_ocr_extraction_line_items_matched_product_id_products"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_ocr_extraction_line_items_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ocr_extraction_line_items")),
        sa.UniqueConstraint(
            "extraction_id",
            "line_number",
            name="uq_ocr_extraction_line_items_extraction_line",
        ),
    )
    op.create_index(
        op.f("ix_ocr_extraction_line_items_document_id"),
        "ocr_extraction_line_items",
        ["document_id"],
    )
    op.create_index(
        op.f("ix_ocr_extraction_line_items_extraction_id"),
        "ocr_extraction_line_items",
        ["extraction_id"],
    )
    op.create_index(
        op.f("ix_ocr_extraction_line_items_matched_product_id"),
        "ocr_extraction_line_items",
        ["matched_product_id"],
    )
    op.create_index(
        op.f("ix_ocr_extraction_line_items_store_id"),
        "ocr_extraction_line_items",
        ["store_id"],
    )

    op.create_table(
        "ocr_revision_histories",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=True),
        sa.Column("changed_fields_json", sa.JSON(), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name=op.f("fk_ocr_revision_histories_actor_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["ocr_documents.id"],
            name=op.f("fk_ocr_revision_histories_document_id_ocr_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["extraction_id"],
            ["ocr_extractions.id"],
            name=op.f("fk_ocr_revision_histories_extraction_id_ocr_extractions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_ocr_revision_histories_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ocr_revision_histories")),
    )
    op.create_index(op.f("ix_ocr_revision_histories_action"), "ocr_revision_histories", ["action"])
    op.create_index(
        op.f("ix_ocr_revision_histories_created_at"),
        "ocr_revision_histories",
        ["created_at"],
    )
    op.create_index(
        op.f("ix_ocr_revision_histories_document_id"),
        "ocr_revision_histories",
        ["document_id"],
    )
    op.create_index(
        op.f("ix_ocr_revision_histories_extraction_id"),
        "ocr_revision_histories",
        ["extraction_id"],
    )
    op.create_index(
        op.f("ix_ocr_revision_histories_store_id"),
        "ocr_revision_histories",
        ["store_id"],
    )
    op.create_index(
        "ix_ocr_revisions_document_created",
        "ocr_revision_histories",
        ["document_id", "created_at"],
    )

    op.create_table(
        "ocr_duplicate_matches",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("matched_document_id", sa.Uuid(), nullable=False),
        sa.Column("similarity_score", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("match_reasons_json", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=True),
        sa.Column(
            "review_status",
            sa.String(length=24),
            server_default="suspected",
            nullable=False,
        ),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "document_id != matched_document_id",
            name=op.f("ck_ocr_duplicate_matches_distinct_documents"),
        ),
        sa.CheckConstraint(
            "review_status IN ('suspected', 'confirmed_duplicate', 'confirmed_distinct')",
            name=op.f("ck_ocr_duplicate_matches_valid_review_status"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["ocr_documents.id"],
            name=op.f("fk_ocr_duplicate_matches_document_id_ocr_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["matched_document_id"],
            ["ocr_documents.id"],
            name=op.f("fk_ocr_duplicate_matches_matched_document_id_ocr_documents"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_ocr_duplicate_matches_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_ocr_duplicate_matches_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ocr_duplicate_matches")),
        sa.UniqueConstraint(
            "document_id",
            "matched_document_id",
            name="uq_ocr_duplicate_matches_pair",
        ),
    )
    op.create_index(
        op.f("ix_ocr_duplicate_matches_document_id"),
        "ocr_duplicate_matches",
        ["document_id"],
    )
    op.create_index(
        op.f("ix_ocr_duplicate_matches_matched_document_id"),
        "ocr_duplicate_matches",
        ["matched_document_id"],
    )
    op.create_index(
        op.f("ix_ocr_duplicate_matches_review_status"),
        "ocr_duplicate_matches",
        ["review_status"],
    )
    op.create_index(
        op.f("ix_ocr_duplicate_matches_store_id"),
        "ocr_duplicate_matches",
        ["store_id"],
    )
    op.create_index(
        "ix_ocr_duplicate_matches_store_doc",
        "ocr_duplicate_matches",
        ["store_id", "document_id"],
    )


def downgrade() -> None:
    """Drop Phase 10 Vision OCR tables cleanly back to Phase 9 schema."""
    op.drop_index("ix_ocr_duplicate_matches_store_doc", table_name="ocr_duplicate_matches")
    op.drop_index(op.f("ix_ocr_duplicate_matches_store_id"), table_name="ocr_duplicate_matches")
    op.drop_index(
        op.f("ix_ocr_duplicate_matches_review_status"),
        table_name="ocr_duplicate_matches",
    )
    op.drop_index(
        op.f("ix_ocr_duplicate_matches_matched_document_id"),
        table_name="ocr_duplicate_matches",
    )
    op.drop_index(op.f("ix_ocr_duplicate_matches_document_id"), table_name="ocr_duplicate_matches")
    op.drop_table("ocr_duplicate_matches")

    op.drop_index("ix_ocr_revisions_document_created", table_name="ocr_revision_histories")
    op.drop_index(op.f("ix_ocr_revision_histories_store_id"), table_name="ocr_revision_histories")
    op.drop_index(
        op.f("ix_ocr_revision_histories_extraction_id"),
        table_name="ocr_revision_histories",
    )
    op.drop_index(
        op.f("ix_ocr_revision_histories_document_id"),
        table_name="ocr_revision_histories",
    )
    op.drop_index(op.f("ix_ocr_revision_histories_created_at"), table_name="ocr_revision_histories")
    op.drop_index(op.f("ix_ocr_revision_histories_action"), table_name="ocr_revision_histories")
    op.drop_table("ocr_revision_histories")

    op.drop_index(
        op.f("ix_ocr_extraction_line_items_store_id"),
        table_name="ocr_extraction_line_items",
    )
    op.drop_index(
        op.f("ix_ocr_extraction_line_items_matched_product_id"),
        table_name="ocr_extraction_line_items",
    )
    op.drop_index(
        op.f("ix_ocr_extraction_line_items_extraction_id"),
        table_name="ocr_extraction_line_items",
    )
    op.drop_index(
        op.f("ix_ocr_extraction_line_items_document_id"),
        table_name="ocr_extraction_line_items",
    )
    op.drop_table("ocr_extraction_line_items")

    op.drop_index(op.f("ix_ocr_extraction_fields_store_id"), table_name="ocr_extraction_fields")
    op.drop_index(
        op.f("ix_ocr_extraction_fields_extraction_id"),
        table_name="ocr_extraction_fields",
    )
    op.drop_index(op.f("ix_ocr_extraction_fields_document_id"), table_name="ocr_extraction_fields")
    op.drop_table("ocr_extraction_fields")

    op.drop_index("ix_ocr_extractions_store_tx_date", table_name="ocr_extractions")
    op.drop_index("ix_ocr_extractions_store_doc_num", table_name="ocr_extractions")
    op.drop_index(op.f("ix_ocr_extractions_store_id"), table_name="ocr_extractions")
    op.drop_index(op.f("ix_ocr_extractions_processing_status"), table_name="ocr_extractions")
    op.drop_index(op.f("ix_ocr_extractions_matched_supplier_id"), table_name="ocr_extractions")
    op.drop_index(op.f("ix_ocr_extractions_document_id"), table_name="ocr_extractions")
    op.drop_table("ocr_extractions")

    op.drop_index("uq_ocr_documents_store_upload_idempotency_key", table_name="ocr_documents")
    op.drop_index("ix_ocr_documents_store_duplicate", table_name="ocr_documents")
    op.drop_index("ix_ocr_documents_store_checksum", table_name="ocr_documents")
    op.drop_index("ix_ocr_documents_store_status_created", table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_uploaded_by"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_store_id"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_storage_key"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_sha256_checksum"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_processing_status"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_image_quality_status"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_duplicate_status"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_downstream_posting_status"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_document_type"), table_name="ocr_documents")
    op.drop_index(op.f("ix_ocr_documents_active_extraction_id"), table_name="ocr_documents")
    op.drop_table("ocr_documents")
