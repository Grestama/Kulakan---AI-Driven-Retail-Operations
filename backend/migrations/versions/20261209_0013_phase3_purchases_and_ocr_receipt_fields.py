"""Phase 3 — Purchase Header/Items & OCR Receipt Charge/Unit/Expiry Enhancements.

Revision ID: 20261209_0013
Revises: 20261207_0012
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0013"
down_revision: str | None = "20261207_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend ocr_extractions with optional receipt charges & store context
    with op.batch_alter_table("ocr_extractions") as batch_op:
        batch_op.add_column(
            sa.Column("extracted_discount_amount", sa.Numeric(14, 2), nullable=True)
        )
        batch_op.add_column(sa.Column("extracted_tax_amount", sa.Numeric(14, 2), nullable=True))
        batch_op.add_column(
            sa.Column("extracted_additional_fee", sa.Numeric(14, 2), nullable=True)
        )
        batch_op.add_column(
            sa.Column("extracted_store_info", sa.String(length=300), nullable=True)
        )
        batch_op.add_column(sa.Column("extracted_notes", sa.String(length=500), nullable=True))

    # 2. Extend ocr_extraction_line_items with unit, explicit expiry hint, expiry & entry source
    with op.batch_alter_table("ocr_extraction_line_items") as batch_op:
        batch_op.add_column(sa.Column("extracted_unit", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("corrected_unit", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("extracted_expiry_date", sa.Date(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "expiry_source",
                sa.String(length=24),
                nullable=False,
                server_default="none",
            )
        )
        batch_op.add_column(
            sa.Column(
                "entry_source",
                sa.String(length=24),
                nullable=False,
                server_default="ocr",
            )
        )
        batch_op.create_check_constraint(
            "valid_ocr_line_expiry_source",
            "expiry_source IN ('none', 'ocr_explicit', 'manual')",
        )
        batch_op.create_check_constraint(
            "valid_ocr_line_entry_source",
            "entry_source IN ('ocr', 'ocr_corrected', 'manual')",
        )

    # 3. Create store-scoped purchases header table
    op.create_table(
        "purchases",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ocr_document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("ocr_extraction_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("purchase_number", sa.String(length=64), nullable=False),
        sa.Column("supplier_name_snapshot", sa.String(length=200), nullable=True),
        sa.Column("invoice_number", sa.String(length=100), nullable=True),
        sa.Column("transaction_date", sa.Date(), nullable=True),
        sa.Column("subtotal_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column(
            "discount_amount",
            sa.Numeric(14, 2),
            nullable=True,
            server_default="0.00",
        ),
        sa.Column("tax_amount", sa.Numeric(14, 2), nullable=True, server_default="0.00"),
        sa.Column(
            "additional_fee_amount",
            sa.Numeric(14, 2),
            nullable=True,
            server_default="0.00",
        ),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="IDR"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="confirmed"),
        sa.Column(
            "source_type",
            sa.String(length=24),
            nullable=False,
            server_default="ocr_receipt",
        ),
        sa.Column(
            "inventory_posting_status",
            sa.String(length=32),
            nullable=False,
            server_default="not_posted",
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("confirmed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'awaiting_review', 'confirmed', 'cancelled')",
            name="valid_purchase_status",
        ),
        sa.CheckConstraint(
            "source_type IN ('ocr_receipt', 'manual')",
            name="valid_purchase_source_type",
        ),
        sa.CheckConstraint(
            "inventory_posting_status IN "
            "('not_posted', 'partially_posted', 'posted_to_inventory', 'cancelled')",
            name="valid_inventory_posting_status",
        ),
        sa.CheckConstraint(
            "discount_amount IS NULL OR discount_amount >= 0",
            name="non_negative_discount_amount",
        ),
        sa.CheckConstraint(
            "tax_amount IS NULL OR tax_amount >= 0",
            name="non_negative_tax_amount",
        ),
        sa.CheckConstraint(
            "additional_fee_amount IS NULL OR additional_fee_amount >= 0",
            name="non_negative_additional_fee_amount",
        ),
        sa.CheckConstraint(
            "total_amount IS NULL OR total_amount >= 0",
            name="non_negative_total_amount",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ocr_document_id"], ["ocr_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["ocr_extraction_id"], ["ocr_extractions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["confirmed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["cancelled_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "purchase_number", name="uq_purchases_store_purchase_number"),
    )
    op.create_index("ix_purchases_store_id", "purchases", ["store_id"])
    op.create_index("ix_purchases_ocr_document_id", "purchases", ["ocr_document_id"])
    op.create_index("ix_purchases_supplier_id", "purchases", ["supplier_id"])
    op.create_index("ix_purchases_status", "purchases", ["status"])
    op.create_index(
        "ix_purchases_inventory_posting_status",
        "purchases",
        ["inventory_posting_status"],
    )
    op.create_index(
        "ix_purchases_store_status_created",
        "purchases",
        ["store_id", "status", "created_at"],
    )
    op.create_index(
        "uq_purchases_store_idempotency_key",
        "purchases",
        ["store_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_purchases_store_active_ocr_doc",
        "purchases",
        ["store_id", "ocr_document_id"],
        unique=True,
        postgresql_where=sa.text("ocr_document_id IS NOT NULL AND status != 'cancelled'"),
        sqlite_where=sa.text("ocr_document_id IS NOT NULL AND status != 'cancelled'"),
    )

    # 4. Create purchase_items table
    op.create_table(
        "purchase_items",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("purchase_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ocr_line_item_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("inventory_batch_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("raw_item_name", sa.String(length=255), nullable=True),
        sa.Column("normalized_item_name", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(length=50), nullable=False, server_default="pcs"),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("subtotal", sa.Numeric(14, 2), nullable=True),
        sa.Column(
            "expiration_status",
            sa.String(length=32),
            nullable=False,
            server_default="unknown_needs_inspection",
        ),
        sa.Column("expiration_date", sa.Date(), nullable=True),
        sa.Column("expiry_source", sa.String(length=24), nullable=False, server_default="none"),
        sa.Column("entry_source", sa.String(length=24), nullable=False, server_default="ocr"),
        sa.Column(
            "mapping_status",
            sa.String(length=24),
            nullable=False,
            server_default="unmapped",
        ),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint("line_number >= 1", name="positive_purchase_line_number"),
        sa.CheckConstraint("quantity > 0", name="positive_purchase_item_quantity"),
        sa.CheckConstraint(
            "unit_price IS NULL OR unit_price >= 0",
            name="non_negative_purchase_unit_price",
        ),
        sa.CheckConstraint(
            "subtotal IS NULL OR subtotal >= 0",
            name="non_negative_purchase_subtotal",
        ),
        sa.CheckConstraint(
            "expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')",
            name="valid_purchase_expiration_status",
        ),
        sa.CheckConstraint(
            "(expiration_status = 'known' AND expiration_date IS NOT NULL) "
            "OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') "
            "AND expiration_date IS NULL)",
            name="purchase_expiry_date_matches_status",
        ),
        sa.CheckConstraint(
            "expiry_source IN ('none', 'ocr_explicit', 'manual')",
            name="valid_purchase_expiry_source",
        ),
        sa.CheckConstraint(
            "entry_source IN ('ocr', 'ocr_corrected', 'manual')",
            name="valid_purchase_entry_source",
        ),
        sa.CheckConstraint(
            "mapping_status IN ('mapped', 'unmapped')",
            name="valid_purchase_mapping_status",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["purchase_id"], ["purchases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["ocr_line_item_id"], ["ocr_extraction_line_items.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["inventory_batch_id"], ["inventory_batches.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("purchase_id", "line_number", name="uq_purchase_items_purchase_line"),
    )
    op.create_index("ix_purchase_items_store_id", "purchase_items", ["store_id"])
    op.create_index("ix_purchase_items_purchase_id", "purchase_items", ["purchase_id"])
    op.create_index("ix_purchase_items_product_id", "purchase_items", ["product_id"])
    op.create_index("ix_purchase_items_inventory_batch_id", "purchase_items", ["inventory_batch_id"])


def downgrade() -> None:
    op.drop_index("ix_purchase_items_inventory_batch_id", table_name="purchase_items")
    op.drop_index("ix_purchase_items_product_id", table_name="purchase_items")
    op.drop_index("ix_purchase_items_purchase_id", table_name="purchase_items")
    op.drop_index("ix_purchase_items_store_id", table_name="purchase_items")
    op.drop_table("purchase_items")

    op.drop_index("uq_purchases_store_active_ocr_doc", table_name="purchases")
    op.drop_index("uq_purchases_store_idempotency_key", table_name="purchases")
    op.drop_index("ix_purchases_store_status_created", table_name="purchases")
    op.drop_index("ix_purchases_inventory_posting_status", table_name="purchases")
    op.drop_index("ix_purchases_status", table_name="purchases")
    op.drop_index("ix_purchases_supplier_id", table_name="purchases")
    op.drop_index("ix_purchases_ocr_document_id", table_name="purchases")
    op.drop_index("ix_purchases_store_id", table_name="purchases")
    op.drop_table("purchases")

    with op.batch_alter_table("ocr_extraction_line_items") as batch_op:
        batch_op.drop_constraint("valid_ocr_line_entry_source", type_="check")
        batch_op.drop_constraint("valid_ocr_line_expiry_source", type_="check")
        batch_op.drop_column("entry_source")
        batch_op.drop_column("expiry_source")
        batch_op.drop_column("extracted_expiry_date")
        batch_op.drop_column("corrected_unit")
        batch_op.drop_column("extracted_unit")

    with op.batch_alter_table("ocr_extractions") as batch_op:
        batch_op.drop_column("extracted_notes")
        batch_op.drop_column("extracted_store_info")
        batch_op.drop_column("extracted_additional_fee")
        batch_op.drop_column("extracted_tax_amount")
        batch_op.drop_column("extracted_discount_amount")
