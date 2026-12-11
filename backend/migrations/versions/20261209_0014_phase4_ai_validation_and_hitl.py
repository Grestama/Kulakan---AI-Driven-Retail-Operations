"""Phase 4 — AI Validation, Confidence Granularity & Append-Only HITL Audit Trail.

Revision ID: 20261209_0014
Revises: 20261209_0013
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0014"
down_revision: str | None = "20261209_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GRANULARITY_SQL = "('character', 'word', 'line', 'block', 'none')"
_OLD_STATUS_SQL = (
    "('valid', 'low_confidence', 'unreadable', 'ambiguous', 'mismatch', "
    "'user_corrected', 'user_verified')"
)
_NEW_STATUS_SQL = (
    "('valid', 'low_confidence', 'unreadable', 'missing', 'ambiguous', 'mismatch', "
    "'user_corrected', 'user_verified')"
)
_FAILURE_CATEGORIES_SQL = (
    "('blurry_image', 'cropped_receipt', 'incorrect_character_recognition', "
    "'numeric_recognition_error', 'table_structure_parsing_error', 'item_mapping_error', "
    "'missing_information', 'invalid_extraction', 'provider_failure')"
)


def upgrade() -> None:
    # 1. Provider confidence granularity metadata on ocr_extractions
    with op.batch_alter_table("ocr_extractions") as batch_op:
        batch_op.add_column(
            sa.Column(
                "confidence_granularity",
                sa.String(length=24),
                nullable=False,
                server_default="none",
            )
        )
        batch_op.add_column(
            sa.Column(
                "confidence_available",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        batch_op.create_check_constraint(
            "valid_extraction_confidence_granularity",
            f"confidence_granularity IN {_GRANULARITY_SQL}",
        )

    # 2. Allow 'missing' status & confidence granularity on ocr_extraction_fields
    with op.batch_alter_table("ocr_extraction_fields") as batch_op:
        batch_op.drop_constraint("valid_validation_status", type_="check")
        batch_op.add_column(
            sa.Column(
                "confidence_granularity",
                sa.String(length=24),
                nullable=False,
                server_default="none",
            )
        )
        batch_op.create_check_constraint(
            "valid_validation_status",
            f"validation_status IN {_NEW_STATUS_SQL}",
        )
        batch_op.create_check_constraint(
            "valid_field_confidence_granularity",
            f"confidence_granularity IN {_GRANULARITY_SQL}",
        )

    # 3. Allow 'missing' status & confidence granularity on ocr_extraction_line_items
    with op.batch_alter_table("ocr_extraction_line_items") as batch_op:
        batch_op.drop_constraint("valid_validation_status", type_="check")
        batch_op.add_column(
            sa.Column(
                "confidence_granularity",
                sa.String(length=24),
                nullable=False,
                server_default="none",
            )
        )
        batch_op.create_check_constraint(
            "valid_validation_status",
            f"validation_status IN {_NEW_STATUS_SQL}",
        )
        batch_op.create_check_constraint(
            "valid_line_confidence_granularity",
            f"confidence_granularity IN {_GRANULARITY_SQL}",
        )

    # 4. Append-only ocr_field_corrections table
    op.create_table(
        "ocr_field_corrections",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("extraction_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("line_item_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("field_name", sa.String(length=64), nullable=False),
        sa.Column("original_ocr_value", sa.Text(), nullable=True),
        sa.Column("previous_value", sa.Text(), nullable=True),
        sa.Column("corrected_value", sa.Text(), nullable=True),
        sa.Column(
            "validation_status",
            sa.String(length=24),
            nullable=False,
            server_default="user_corrected",
        ),
        sa.Column("failure_category", sa.String(length=48), nullable=True),
        sa.Column("ocr_confidence_at_edit", sa.Numeric(5, 4), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column(
            "training_consent_status",
            sa.String(length=24),
            nullable=False,
            server_default="not_approved",
        ),
        sa.Column("corrected_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"validation_status IN {_NEW_STATUS_SQL}",
            name="valid_correction_validation_status",
        ),
        sa.CheckConstraint(
            f"failure_category IS NULL OR failure_category IN {_FAILURE_CATEGORIES_SQL}",
            name="valid_correction_failure_category",
        ),
        sa.CheckConstraint(
            "training_consent_status IN "
            "('not_approved', 'pending_review', 'approved_curated', 'excluded')",
            name="valid_training_consent_status",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_id"], ["ocr_documents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["extraction_id"], ["ocr_extractions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["line_item_id"], ["ocr_extraction_line_items.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["corrected_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ocr_field_corrections_store_id", "ocr_field_corrections", ["store_id"])
    op.create_index(
        "ix_ocr_field_corrections_document_id", "ocr_field_corrections", ["document_id"]
    )
    op.create_index(
        "ix_ocr_field_corrections_extraction_id", "ocr_field_corrections", ["extraction_id"]
    )
    op.create_index(
        "ix_ocr_field_corrections_line_item_id", "ocr_field_corrections", ["line_item_id"]
    )
    op.create_index("ix_ocr_field_corrections_created_at", "ocr_field_corrections", ["created_at"])
    op.create_index(
        "ix_ocr_field_corrections_doc_created",
        "ocr_field_corrections",
        ["document_id", "created_at"],
    )
    op.create_index(
        "ix_ocr_field_corrections_store_field",
        "ocr_field_corrections",
        ["store_id", "field_name"],
    )

    # 5. Append-only ocr_failure_records table
    op.create_table(
        "ocr_failure_records",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("extraction_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("failure_category", sa.String(length=48), nullable=False),
        sa.Column("source_stage", sa.String(length=32), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("field_name", sa.String(length=64), nullable=True),
        sa.Column("detail", sa.String(length=500), nullable=True),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"failure_category IN {_FAILURE_CATEGORIES_SQL}",
            name="valid_failure_category",
        ),
        sa.CheckConstraint(
            "source_stage IN ('upload_quality_gate', 'ocr_provider', 'structuring_parser', "
            "'catalog_matching', 'human_correction', 'human_rejection')",
            name="valid_failure_source_stage",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_id"], ["ocr_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["extraction_id"], ["ocr_extractions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ocr_failure_records_store_id", "ocr_failure_records", ["store_id"])
    op.create_index("ix_ocr_failure_records_document_id", "ocr_failure_records", ["document_id"])
    op.create_index("ix_ocr_failure_records_extraction_id", "ocr_failure_records", ["extraction_id"])
    op.create_index("ix_ocr_failure_records_created_at", "ocr_failure_records", ["created_at"])
    op.create_index(
        "ix_ocr_failure_records_store_cat",
        "ocr_failure_records",
        ["store_id", "failure_category"],
    )
    op.create_index(
        "ix_ocr_failure_records_store_created",
        "ocr_failure_records",
        ["store_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_ocr_failure_records_store_created", table_name="ocr_failure_records")
    op.drop_index("ix_ocr_failure_records_store_cat", table_name="ocr_failure_records")
    op.drop_index("ix_ocr_failure_records_created_at", table_name="ocr_failure_records")
    op.drop_index("ix_ocr_failure_records_extraction_id", table_name="ocr_failure_records")
    op.drop_index("ix_ocr_failure_records_document_id", table_name="ocr_failure_records")
    op.drop_index("ix_ocr_failure_records_store_id", table_name="ocr_failure_records")
    op.drop_table("ocr_failure_records")

    op.drop_index("ix_ocr_field_corrections_store_field", table_name="ocr_field_corrections")
    op.drop_index("ix_ocr_field_corrections_doc_created", table_name="ocr_field_corrections")
    op.drop_index("ix_ocr_field_corrections_created_at", table_name="ocr_field_corrections")
    op.drop_index("ix_ocr_field_corrections_line_item_id", table_name="ocr_field_corrections")
    op.drop_index("ix_ocr_field_corrections_extraction_id", table_name="ocr_field_corrections")
    op.drop_index("ix_ocr_field_corrections_document_id", table_name="ocr_field_corrections")
    op.drop_index("ix_ocr_field_corrections_store_id", table_name="ocr_field_corrections")
    op.drop_table("ocr_field_corrections")

    with op.batch_alter_table("ocr_extraction_line_items") as batch_op:
        batch_op.drop_constraint("valid_line_confidence_granularity", type_="check")
        batch_op.drop_constraint("valid_validation_status", type_="check")
        batch_op.drop_column("confidence_granularity")
        batch_op.create_check_constraint(
            "valid_validation_status",
            f"validation_status IN {_OLD_STATUS_SQL}",
        )

    with op.batch_alter_table("ocr_extraction_fields") as batch_op:
        batch_op.drop_constraint("valid_field_confidence_granularity", type_="check")
        batch_op.drop_constraint("valid_validation_status", type_="check")
        batch_op.drop_column("confidence_granularity")
        batch_op.create_check_constraint(
            "valid_validation_status",
            f"validation_status IN {_OLD_STATUS_SQL}",
        )

    with op.batch_alter_table("ocr_extractions") as batch_op:
        batch_op.drop_constraint("valid_extraction_confidence_granularity", type_="check")
        batch_op.drop_column("confidence_available")
        batch_op.drop_column("confidence_granularity")
