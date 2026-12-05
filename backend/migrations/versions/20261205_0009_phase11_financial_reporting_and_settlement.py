"""Phase 11 Financial Reporting, Operational Expenses & Supplier Settlement schema.

Revision ID: 20261205_0009
Revises: 20261205_0008
Create Date: 2026-12-05 11:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261205_0009"
down_revision: str | None = "20261205_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add optional nullable unit_cost to inventory_batches for traceable store-owned COGS
    with op.batch_alter_table("inventory_batches") as batch_op:
        batch_op.add_column(sa.Column("unit_cost", sa.Numeric(12, 2), nullable=True))
        batch_op.create_check_constraint(
            "ck_inventory_batches_non_negative_unit_cost",
            "unit_cost IS NULL OR unit_cost >= 0",
        )

    # 2. expenses (FR-029)
    op.create_table(
        "expenses",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "store_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("expense_number", sa.String(length=64), nullable=False),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("vendor_name", sa.String(length=200), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="IDR"),
        sa.Column("payment_method", sa.String(length=32), nullable=False, server_default="cash"),
        sa.Column("reference_number", sa.String(length=100), nullable=True),
        sa.Column(
            "ocr_document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="recorded"),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column(
            "created_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "voided_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("void_reason", sa.String(length=500), nullable=True),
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
        sa.CheckConstraint("amount > 0", name="ck_expenses_positive_amount"),
        sa.CheckConstraint(
            "category IN ('utilities', 'packaging', 'supplies', 'rent', 'transport', "
            "'labor', 'maintenance', 'marketing', 'store_purchase', 'other')",
            name="ck_expenses_valid_category",
        ),
        sa.CheckConstraint(
            "payment_method IN ('cash', 'bank_transfer', 'qris', 'e_wallet', 'other')",
            name="ck_expenses_valid_payment_method",
        ),
        sa.CheckConstraint("status IN ('recorded', 'voided')", name="ck_expenses_valid_status"),
        sa.CheckConstraint(
            "status != 'voided' OR voided_at IS NOT NULL",
            name="ck_expenses_voided_requires_voided_at",
        ),
        sa.UniqueConstraint(
            "store_id",
            "expense_number",
            name="uq_expenses_store_id_expense_number",
        ),
    )
    op.create_index("ix_expenses_store_id", "expenses", ["store_id"])
    op.create_index("ix_expenses_expense_date", "expenses", ["expense_date"])
    op.create_index("ix_expenses_category", "expenses", ["category"])
    op.create_index("ix_expenses_status", "expenses", ["status"])
    op.create_index(
        "ix_expenses_store_date_status",
        "expenses",
        ["store_id", "expense_date", "status"],
    )
    op.create_index(
        "uq_expenses_ocr_document_id",
        "expenses",
        ["ocr_document_id"],
        unique=True,
        postgresql_where=sa.text("ocr_document_id IS NOT NULL"),
        sqlite_where=sa.text("ocr_document_id IS NOT NULL"),
    )
    op.create_index(
        "uq_expenses_store_idempotency_key",
        "expenses",
        ["store_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # 3. financial_reports (FR-028, FR-030, FR-032)
    op.create_table(
        "financial_reports",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "store_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("report_number", sa.String(length=64), nullable=False),
        sa.Column("report_type", sa.String(length=24), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="Asia/Jakarta"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="IDR"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "parent_report_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financial_reports.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("revision_reason", sa.String(length=500), nullable=True),
        sa.Column("verified_transaction_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "excluded_unverified_transaction_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("total_units_sold", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("gross_sales", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column(
            "discount_total", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")
        ),
        sa.Column(
            "returns_adjustment_total",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column("net_sales", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column(
            "cash_payments_received",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "digital_payments_received",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "total_payments_received",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "store_owned_net_sales",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "consignment_net_sales",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "store_owned_cogs",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "supplier_entitlement_total",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "store_consignment_commission",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "gross_profit", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")
        ),
        sa.Column(
            "total_operating_expenses",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "estimated_net_profit",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "cogs_completeness_status",
            sa.String(length=32),
            nullable=False,
            server_default="not_applicable",
        ),
        sa.Column("missing_cost_units_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "has_unresolved_issues",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("data_quality_warnings_json", sa.JSON(), nullable=False),
        sa.Column("report_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column(
            "prepared_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "prepared_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "approved_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_note", sa.String(length=500), nullable=True),
        sa.Column("superseded_by_report_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "report_type IN ('daily', 'weekly', 'monthly', 'custom')",
            name="ck_financial_reports_valid_report_type",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'superseded')",
            name="ck_financial_reports_valid_status",
        ),
        sa.CheckConstraint(
            "cogs_completeness_status IN ('complete', 'incomplete_missing_unit_cost', "
            "'not_applicable')",
            name="ck_financial_reports_valid_cogs_completeness",
        ),
        sa.CheckConstraint("period_end >= period_start", name="ck_financial_reports_valid_period_range"),
        sa.CheckConstraint("version >= 1", name="ck_financial_reports_positive_version"),
        sa.CheckConstraint(
            "verified_transaction_count >= 0",
            name="ck_financial_reports_non_negative_tx_count",
        ),
        sa.CheckConstraint(
            "excluded_unverified_transaction_count >= 0",
            name="ck_financial_reports_non_negative_excluded_tx_count",
        ),
        sa.CheckConstraint(
            "total_units_sold >= 0",
            name="ck_financial_reports_non_negative_units_sold",
        ),
        sa.CheckConstraint(
            "missing_cost_units_count >= 0",
            name="ck_financial_reports_non_negative_missing_cost_units",
        ),
        sa.CheckConstraint(
            "status != 'approved' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name="ck_financial_reports_approved_requires_approver_and_timestamp",
        ),
        sa.UniqueConstraint(
            "store_id",
            "report_number",
            name="uq_financial_reports_store_id_report_number",
        ),
    )
    op.create_index("ix_financial_reports_store_id", "financial_reports", ["store_id"])
    op.create_index("ix_financial_reports_report_type", "financial_reports", ["report_type"])
    op.create_index("ix_financial_reports_period_start", "financial_reports", ["period_start"])
    op.create_index("ix_financial_reports_period_end", "financial_reports", ["period_end"])
    op.create_index("ix_financial_reports_status", "financial_reports", ["status"])
    op.create_index(
        "ix_financial_reports_parent_report_id",
        "financial_reports",
        ["parent_report_id"],
    )
    op.create_index(
        "ix_financial_reports_store_period_status",
        "financial_reports",
        ["store_id", "period_start", "period_end", "status"],
    )
    op.create_index(
        "uq_financial_reports_one_approved_per_period",
        "financial_reports",
        ["store_id", "report_type", "period_start", "period_end"],
        unique=True,
        postgresql_where=sa.text("status = 'approved'"),
        sqlite_where=sa.text("status = 'approved'"),
    )
    op.create_index(
        "uq_financial_reports_store_idempotency_key",
        "financial_reports",
        ["store_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # 4. supplier_settlement_statements (FR-031)
    op.create_table(
        "supplier_settlement_statements",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "store_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "financial_report_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financial_reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "supplier_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("suppliers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("statement_number", sa.String(length=64), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="IDR"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("consignment_units_sold", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consignment_units_returned", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consignment_units_damaged", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "gross_consignment_sales",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "discount_adjustment",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "return_damage_adjustment",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "net_consignment_sales",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "supplier_entitlement_amount",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "store_commission_amount",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
        sa.Column(
            "has_unresolved_terms",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("unresolved_issues_json", sa.JSON(), nullable=False),
        sa.Column("agreement_snapshots_json", sa.JSON(), nullable=False),
        sa.Column(
            "settled_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("settlement_method", sa.String(length=32), nullable=True),
        sa.Column("settlement_reference", sa.String(length=128), nullable=True),
        sa.Column("settlement_note", sa.String(length=500), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('draft', 'ready_for_settlement', 'settled', 'disputed', 'superseded')",
            name="ck_supplier_settlement_statements_valid_status",
        ),
        sa.CheckConstraint(
            "settlement_method IS NULL OR settlement_method IN "
            "('cash', 'bank_transfer_manual', 'other')",
            name="ck_supplier_settlement_statements_valid_settlement_method",
        ),
        sa.CheckConstraint(
            "period_end >= period_start",
            name="ck_supplier_settlement_statements_valid_period_range",
        ),
        sa.CheckConstraint(
            "status != 'settled' OR (settled_by IS NOT NULL AND settled_at IS NOT NULL)",
            name="ck_supplier_settlement_statements_settled_requires_actor_and_timestamp",
        ),
        sa.UniqueConstraint(
            "store_id",
            "statement_number",
            name="uq_supplier_settlement_store_statement_number",
        ),
        sa.UniqueConstraint(
            "financial_report_id",
            "supplier_id",
            name="uq_supplier_settlement_report_supplier",
        ),
    )
    op.create_index(
        "ix_supplier_settlement_statements_store_id",
        "supplier_settlement_statements",
        ["store_id"],
    )
    op.create_index(
        "ix_supplier_settlement_statements_financial_report_id",
        "supplier_settlement_statements",
        ["financial_report_id"],
    )
    op.create_index(
        "ix_supplier_settlement_statements_supplier_id",
        "supplier_settlement_statements",
        ["supplier_id"],
    )
    op.create_index(
        "ix_supplier_settlement_statements_status",
        "supplier_settlement_statements",
        ["status"],
    )
    op.create_index(
        "ix_supplier_settlement_store_supplier_period",
        "supplier_settlement_statements",
        ["store_id", "supplier_id", "period_start", "period_end"],
    )

    # 5. supplier_settlement_lines
    op.create_table(
        "supplier_settlement_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "store_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "statement_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("supplier_settlement_statements.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sale_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("sales.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "sale_item_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("sale_items.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "stock_movement_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("stock_movements.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "batch_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "product_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "agreement_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("consignment_agreements.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("agreement_version", sa.Integer(), nullable=True),
        sa.Column("line_type", sa.String(length=24), nullable=False),
        sa.Column("product_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_sale_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("gross_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("net_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("sharing_scheme", sa.String(length=32), nullable=True),
        sa.Column("supplier_rate_pct", sa.Numeric(6, 3), nullable=True),
        sa.Column("store_rate_pct", sa.Numeric(6, 3), nullable=True),
        sa.Column("supplier_share_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("store_commission_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "line_type IN ('sale', 'damage_adjustment', 'return_adjustment', 'unresolved')",
            name="ck_supplier_settlement_lines_valid_line_type",
        ),
    )
    op.create_index(
        "ix_supplier_settlement_lines_store_id",
        "supplier_settlement_lines",
        ["store_id"],
    )
    op.create_index(
        "ix_supplier_settlement_lines_statement",
        "supplier_settlement_lines",
        ["statement_id"],
    )
    op.create_index(
        "ix_supplier_settlement_lines_sale_id",
        "supplier_settlement_lines",
        ["sale_id"],
    )

    # 6. financial_report_revisions
    op.create_table(
        "financial_report_revisions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "store_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "financial_report_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("financial_reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=True),
        sa.Column("changed_data_json", sa.JSON(), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column(
            "actor_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_financial_report_revisions_store_id",
        "financial_report_revisions",
        ["store_id"],
    )
    op.create_index(
        "ix_financial_report_revisions_financial_report_id",
        "financial_report_revisions",
        ["financial_report_id"],
    )
    op.create_index(
        "ix_financial_report_revisions_action",
        "financial_report_revisions",
        ["action"],
    )
    op.create_index(
        "ix_financial_report_revisions_created_at",
        "financial_report_revisions",
        ["created_at"],
    )
    op.create_index(
        "ix_financial_report_revisions_report_created",
        "financial_report_revisions",
        ["financial_report_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("financial_report_revisions")
    op.drop_table("supplier_settlement_lines")
    op.drop_table("supplier_settlement_statements")
    op.drop_table("financial_reports")
    op.drop_table("expenses")
    with op.batch_alter_table("inventory_batches") as batch_op:
        batch_op.drop_constraint("ck_inventory_batches_non_negative_unit_cost", type_="check")
        batch_op.drop_column("unit_cost")
