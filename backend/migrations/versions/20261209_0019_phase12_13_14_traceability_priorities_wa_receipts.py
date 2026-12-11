"""Phase 12-14 — Store Business Profile, Expiry Provenance & WhatsApp Receipt Intake.

Revision ID: 20261209_0019
Revises: 20261209_0018
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0019"
down_revision: str | None = "20261209_0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_EXPIRY_SOURCES = "('none', 'ocr_explicit', 'manual')"
_NEW_EXPIRY_SOURCES = "('none', 'ocr_explicit', 'manual', 'default_shelf_life_estimated')"


def upgrade() -> None:
    # 1. Extend stores with explicit business_type, consignment toggle & expiry policy
    with op.batch_alter_table("stores") as batch_op:
        batch_op.add_column(
            sa.Column(
                "business_type",
                sa.String(length=32),
                nullable=False,
                server_default="culinary",
            )
        )
        batch_op.add_column(
            sa.Column(
                "consignment_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("true"),
            )
        )
        batch_op.add_column(
            sa.Column(
                "expiry_usable_until_policy",
                sa.String(length=32),
                nullable=False,
                server_default="inclusive_expiry_date",
            )
        )
        batch_op.create_check_constraint(
            "valid_store_business_type",
            "business_type IN ('culinary', 'retail_consignment', 'hybrid')",
        )
        batch_op.create_check_constraint(
            "valid_expiry_usable_until_policy",
            "expiry_usable_until_policy IN ('inclusive_expiry_date', 'strict_before_expiry')",
        )

    # 2. Extend inventory_batches with expiry_source & expiry_confirmed provenance
    with op.batch_alter_table("inventory_batches") as batch_op:
        batch_op.add_column(
            sa.Column(
                "expiry_source",
                sa.String(length=32),
                nullable=False,
                server_default="none",
            )
        )
        batch_op.add_column(
            sa.Column(
                "expiry_confirmed",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        batch_op.create_check_constraint(
            "valid_batch_expiry_source",
            f"expiry_source IN {_NEW_EXPIRY_SOURCES}",
        )

    # 3. Extend purchase_items expiry_source check & width
    with op.batch_alter_table("purchase_items") as batch_op:
        batch_op.alter_column(
            "expiry_source",
            existing_type=sa.String(length=24),
            type_=sa.String(length=32),
            existing_nullable=False,
            existing_server_default="none",
        )
        batch_op.drop_constraint("valid_purchase_expiry_source", type_="check")
        batch_op.create_check_constraint(
            "valid_purchase_expiry_source",
            f"expiry_source IN {_NEW_EXPIRY_SOURCES}",
        )

    # 4. Extend ocr_documents (approval_idempotency_key) & ocr_extraction_line_items
    with op.batch_alter_table("ocr_documents") as batch_op:
        batch_op.add_column(
            sa.Column("approval_idempotency_key", sa.String(length=128), nullable=True)
        )

    with op.batch_alter_table("ocr_extraction_line_items") as batch_op:
        batch_op.alter_column(
            "expiry_source",
            existing_type=sa.String(length=24),
            type_=sa.String(length=32),
            existing_nullable=False,
            existing_server_default="none",
        )
        batch_op.add_column(
            sa.Column(
                "expiry_confirmed",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        batch_op.drop_constraint("valid_ocr_line_expiry_source", type_="check")
        batch_op.create_check_constraint(
            "valid_ocr_line_expiry_source",
            f"expiry_source IN {_NEW_EXPIRY_SOURCES}",
        )

    # 5. Phase 14 whatsapp_receipt_intakes (idempotent WhatsApp image -> OCRDocument link)
    op.create_table(
        "whatsapp_receipt_intakes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("user_link_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("ocr_document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("wamid", sa.String(length=160), nullable=False),
        sa.Column("sender_phone_e164", sa.String(length=32), nullable=False),
        sa.Column(
            "channel_mode",
            sa.String(length=16),
            nullable=False,
            server_default="production",
        ),
        sa.Column("media_id", sa.String(length=160), nullable=True),
        sa.Column("media_mime_type", sa.String(length=100), nullable=True),
        sa.Column("media_sha256", sa.String(length=128), nullable=True),
        sa.Column("caption", sa.String(length=500), nullable=True),
        sa.Column(
            "intake_status",
            sa.String(length=32),
            nullable=False,
            server_default="received",
        ),
        sa.Column("review_path", sa.String(length=255), nullable=True),
        sa.Column("reply_wamid", sa.String(length=160), nullable=True),
        sa.Column(
            "reply_delivery_status",
            sa.String(length=24),
            nullable=False,
            server_default="not_sent",
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["user_link_id"], ["whatsapp_user_links.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["ocr_document_id"], ["ocr_documents.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint(
            "channel_mode IN ('production', 'demo')",
            name="ck_whatsapp_receipt_intakes_valid_wa_receipt_channel_mode",
        ),
        sa.CheckConstraint(
            "intake_status IN ('received', 'media_failed', 'validation_failed', "
            "'ocr_ready_for_review', 'ocr_failed', 'reply_failed', 'duplicate')",
            name="ck_whatsapp_receipt_intakes_valid_wa_receipt_intake_status",
        ),
        sa.CheckConstraint(
            "reply_delivery_status IN ('not_sent', 'queued', 'sent', 'delivered', "
            "'read', 'failed', 'simulated')",
            name="ck_whatsapp_receipt_intakes_valid_wa_receipt_reply_delivery_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("wamid", name="uq_wa_receipt_intakes_wamid"),
    )
    op.create_index(
        "ix_whatsapp_receipt_intakes_store_id",
        "whatsapp_receipt_intakes",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_receipt_intakes_user_link_id",
        "whatsapp_receipt_intakes",
        ["user_link_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_receipt_intakes_ocr_document_id",
        "whatsapp_receipt_intakes",
        ["ocr_document_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_receipt_intakes_wamid",
        "whatsapp_receipt_intakes",
        ["wamid"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_receipt_intakes_sender_phone_e164",
        "whatsapp_receipt_intakes",
        ["sender_phone_e164"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_receipt_intakes_intake_status",
        "whatsapp_receipt_intakes",
        ["intake_status"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_receipt_intakes_reply_wamid",
        "whatsapp_receipt_intakes",
        ["reply_wamid"],
        unique=False,
    )
    op.create_index(
        "ix_wa_receipt_intakes_store_created",
        "whatsapp_receipt_intakes",
        ["store_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("whatsapp_receipt_intakes")

    with op.batch_alter_table("ocr_extraction_line_items") as batch_op:
        batch_op.drop_constraint("valid_ocr_line_expiry_source", type_="check")
        batch_op.create_check_constraint(
            "valid_ocr_line_expiry_source",
            f"expiry_source IN {_OLD_EXPIRY_SOURCES}",
        )
        batch_op.drop_column("expiry_confirmed")
        batch_op.alter_column(
            "expiry_source",
            existing_type=sa.String(length=32),
            type_=sa.String(length=24),
            existing_nullable=False,
            existing_server_default="none",
        )

    with op.batch_alter_table("ocr_documents") as batch_op:
        batch_op.drop_column("approval_idempotency_key")

    with op.batch_alter_table("purchase_items") as batch_op:
        batch_op.drop_constraint("valid_purchase_expiry_source", type_="check")
        batch_op.create_check_constraint(
            "valid_purchase_expiry_source",
            f"expiry_source IN {_OLD_EXPIRY_SOURCES}",
        )
        batch_op.alter_column(
            "expiry_source",
            existing_type=sa.String(length=32),
            type_=sa.String(length=24),
            existing_nullable=False,
            existing_server_default="none",
        )

    with op.batch_alter_table("inventory_batches") as batch_op:
        batch_op.drop_constraint("valid_batch_expiry_source", type_="check")
        batch_op.drop_column("expiry_confirmed")
        batch_op.drop_column("expiry_source")

    with op.batch_alter_table("stores") as batch_op:
        batch_op.drop_constraint("valid_expiry_usable_until_policy", type_="check")
        batch_op.drop_constraint("valid_store_business_type", type_="check")
        batch_op.drop_column("expiry_usable_until_policy")
        batch_op.drop_column("consignment_enabled")
        batch_op.drop_column("business_type")
