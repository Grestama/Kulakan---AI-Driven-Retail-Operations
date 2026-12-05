"""Phase 8 POS sales and sale_items tables with lifecycle and idempotency invariants.

Revision ID: 20261205_0006
Revises: 20261205_0005
Create Date: 2026-12-05 03:40:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261205_0006"
down_revision: str | None = "20261205_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create sales and sale_items tables for Phase 8 POS & Transaction Engine."""
    op.create_table(
        "sales",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("cashier_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_number", sa.String(length=64), nullable=True),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="draft",
            nullable=False,
        ),
        sa.Column(
            "input_source",
            sa.String(length=16),
            server_default="manual",
            nullable=False,
        ),
        sa.Column(
            "transaction_date",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "subtotal",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "grand_total",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default="IDR",
            nullable=False,
        ),
        sa.Column("pricing_snapshot_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_by", sa.Uuid(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.Uuid(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=500), nullable=True),
        sa.Column("cart_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("checkout_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column(
            "stock_deduction_status",
            sa.String(length=24),
            server_default="not_deducted",
            nullable=False,
        ),
        sa.Column("stock_deducted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payment_reference", sa.String(length=128), nullable=True),
        sa.Column("payment_method", sa.String(length=32), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('draft', 'awaiting_confirmation', 'awaiting_payment', "
            "'paid', 'failed', 'expired', 'cancelled')",
            name=op.f("ck_sales_valid_status"),
        ),
        sa.CheckConstraint(
            "input_source IN ('manual', 'voice', 'mixed')",
            name=op.f("ck_sales_valid_input_source"),
        ),
        sa.CheckConstraint(
            "stock_deduction_status IN ('not_deducted', 'deducted')",
            name=op.f("ck_sales_valid_stock_deduction_status"),
        ),
        sa.CheckConstraint("subtotal >= 0", name=op.f("ck_sales_non_negative_subtotal")),
        sa.CheckConstraint("grand_total >= 0", name=op.f("ck_sales_non_negative_grand_total")),
        sa.CheckConstraint(
            "(status IN ('draft', 'awaiting_confirmation') AND transaction_number IS NULL) "
            "OR (status IN ('awaiting_payment', 'paid', 'failed', 'expired') "
            "AND transaction_number IS NOT NULL) "
            "OR (status = 'cancelled')",
            name=op.f("ck_sales_transaction_number_matches_lifecycle"),
        ),
        sa.CheckConstraint(
            "status != 'paid' OR paid_at IS NOT NULL",
            name=op.f("ck_sales_paid_requires_paid_at"),
        ),
        sa.CheckConstraint(
            "stock_deduction_status != 'deducted' OR status = 'paid'",
            name=op.f("ck_sales_stock_deduction_requires_paid"),
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by"],
            ["users.id"],
            name=op.f("fk_sales_cancelled_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["cashier_id"],
            ["users.id"],
            name=op.f("fk_sales_cashier_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["users.id"],
            name=op.f("fk_sales_confirmed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_sales_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sales")),
    )
    op.create_index(op.f("ix_sales_cashier_id"), "sales", ["cashier_id"], unique=False)
    op.create_index(op.f("ix_sales_status"), "sales", ["status"], unique=False)
    op.create_index(op.f("ix_sales_store_id"), "sales", ["store_id"], unique=False)
    op.create_index(op.f("ix_sales_transaction_date"), "sales", ["transaction_date"], unique=False)
    op.create_index(
        "ix_sales_store_status_created",
        "sales",
        ["store_id", "status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_sales_store_cashier_status",
        "sales",
        ["store_id", "cashier_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_sales_store_transaction_date",
        "sales",
        ["store_id", "transaction_date"],
        unique=False,
    )
    op.create_index(
        "uq_sales_transaction_number",
        "sales",
        ["transaction_number"],
        unique=True,
        postgresql_where=sa.text("transaction_number IS NOT NULL"),
        sqlite_where=sa.text("transaction_number IS NOT NULL"),
    )
    op.create_index(
        "uq_sales_store_cart_idempotency_key",
        "sales",
        ["store_id", "cart_idempotency_key"],
        unique=True,
        postgresql_where=sa.text("cart_idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("cart_idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_sales_store_checkout_idempotency_key",
        "sales",
        ["store_id", "checkout_idempotency_key"],
        unique=True,
        postgresql_where=sa.text("checkout_idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("checkout_idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "sale_items",
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("product_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("product_category_snapshot", sa.String(length=100), nullable=False),
        sa.Column("unit_snapshot", sa.String(length=50), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_snapshot", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("subtotal", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "item_source",
            sa.String(length=16),
            server_default="manual",
            nullable=False,
        ),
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
        sa.CheckConstraint("line_number >= 1", name=op.f("ck_sale_items_positive_line_number")),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_sale_items_positive_quantity")),
        sa.CheckConstraint(
            "unit_price_snapshot >= 0",
            name=op.f("ck_sale_items_non_negative_unit_price"),
        ),
        sa.CheckConstraint("subtotal >= 0", name=op.f("ck_sale_items_non_negative_subtotal")),
        sa.CheckConstraint(
            "item_source IN ('manual', 'voice')",
            name=op.f("ck_sale_items_valid_item_source"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_sale_items_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sale_id"],
            ["sales.id"],
            name=op.f("fk_sale_items_sale_id_sales"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sale_items")),
        sa.UniqueConstraint("sale_id", "line_number", name="uq_sale_items_sale_id_line_number"),
        sa.UniqueConstraint("sale_id", "product_id", name="uq_sale_items_sale_id_product_id"),
    )
    op.create_index(op.f("ix_sale_items_product_id"), "sale_items", ["product_id"], unique=False)
    op.create_index(op.f("ix_sale_items_sale_id"), "sale_items", ["sale_id"], unique=False)
    op.create_index(
        "ix_sale_items_sale_id_line_number",
        "sale_items",
        ["sale_id", "line_number"],
        unique=False,
    )


def downgrade() -> None:
    """Drop sale_items and sales tables cleanly back to Phase 6 schema."""
    op.drop_index("ix_sale_items_sale_id_line_number", table_name="sale_items")
    op.drop_index(op.f("ix_sale_items_sale_id"), table_name="sale_items")
    op.drop_index(op.f("ix_sale_items_product_id"), table_name="sale_items")
    op.drop_table("sale_items")

    op.drop_index("uq_sales_store_checkout_idempotency_key", table_name="sales")
    op.drop_index("uq_sales_store_cart_idempotency_key", table_name="sales")
    op.drop_index("uq_sales_transaction_number", table_name="sales")
    op.drop_index("ix_sales_store_transaction_date", table_name="sales")
    op.drop_index("ix_sales_store_cashier_status", table_name="sales")
    op.drop_index("ix_sales_store_status_created", table_name="sales")
    op.drop_index(op.f("ix_sales_transaction_date"), table_name="sales")
    op.drop_index(op.f("ix_sales_store_id"), table_name="sales")
    op.drop_index(op.f("ix_sales_status"), table_name="sales")
    op.drop_index(op.f("ix_sales_cashier_id"), table_name="sales")
    op.drop_table("sales")
