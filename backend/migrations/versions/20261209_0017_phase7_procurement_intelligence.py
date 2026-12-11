"""Phase 7 — Procurement Intelligence: Reorder Fields, Shopping Lists & Price Change Alerts.

Revision ID: 20261209_0017
Revises: 20261209_0016
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0017"
down_revision: str | None = "20261209_0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend products with optional reorder / procurement metadata
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(sa.Column("target_stock_level", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("preferred_supplier_id", sa.Uuid(as_uuid=True), nullable=True)
        )
        batch_op.add_column(sa.Column("reorder_lead_time_days", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("default_purchase_unit", sa.String(length=50), nullable=True))
        batch_op.add_column(
            sa.Column(
                "default_purchase_pack_size",
                sa.Numeric(precision=14, scale=3),
                nullable=True,
            )
        )
        batch_op.add_column(sa.Column("reorder_notes", sa.String(length=500), nullable=True))
        batch_op.create_foreign_key(
            "fk_products_preferred_supplier_id_suppliers",
            "suppliers",
            ["preferred_supplier_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_check_constraint(
            "non_negative_target_stock_level",
            "target_stock_level IS NULL OR target_stock_level >= 0",
        )
        batch_op.create_check_constraint(
            "valid_target_vs_min_stock",
            "target_stock_level IS NULL OR min_stock_threshold IS NULL "
            "OR target_stock_level >= min_stock_threshold",
        )
        batch_op.create_check_constraint(
            "non_negative_lead_time",
            "reorder_lead_time_days IS NULL OR reorder_lead_time_days >= 0",
        )
        batch_op.create_check_constraint(
            "positive_default_purchase_pack_size",
            "default_purchase_pack_size IS NULL OR default_purchase_pack_size > 0",
        )
        batch_op.create_index(
            "ix_products_preferred_supplier_id",
            ["preferred_supplier_id"],
            unique=False,
        )

    # 2. Extend purchase_items with optional pack_size for comparable unit-price normalization
    with op.batch_alter_table("purchase_items") as batch_op:
        batch_op.add_column(
            sa.Column("pack_size", sa.Numeric(precision=14, scale=3), nullable=True)
        )
        batch_op.create_check_constraint(
            "positive_purchase_pack_size",
            "pack_size IS NULL OR pack_size > 0",
        )

    # 3. shopping_lists
    op.create_table(
        "shopping_lists",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("list_number", sa.String(length=48), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("planned_for_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column(
            "total_estimated_cost",
            sa.Numeric(precision=14, scale=2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column("linked_purchase_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("approved_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by", sa.Uuid(as_uuid=True), nullable=True),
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
        sa.ForeignKeyConstraint(["linked_purchase_id"], ["purchases.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "status IN ('draft', 'ready_for_review', 'approved', "
            "'partially_purchased', 'purchased', 'cancelled')",
            name="ck_shopping_lists_valid_shopping_list_status",
        ),
        sa.CheckConstraint(
            "total_estimated_cost >= 0",
            name="ck_shopping_lists_non_negative_total_estimated_cost",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "list_number", name="uq_shopping_lists_store_list_number"),
    )
    op.create_index("ix_shopping_lists_store_id", "shopping_lists", ["store_id"], unique=False)
    op.create_index("ix_shopping_lists_status", "shopping_lists", ["status"], unique=False)
    op.create_index(
        "ix_shopping_lists_linked_purchase_id",
        "shopping_lists",
        ["linked_purchase_id"],
        unique=False,
    )
    op.create_index(
        "ix_shopping_lists_store_status_created",
        "shopping_lists",
        ["store_id", "status", "created_at"],
        unique=False,
    )

    # 4. shopping_list_items
    op.create_table(
        "shopping_list_items",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("shopping_list_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("item_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("preferred_supplier_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "recommended_quantity",
            sa.Numeric(precision=14, scale=3),
            nullable=False,
            server_default="0.000",
        ),
        sa.Column("planned_quantity", sa.Numeric(precision=14, scale=3), nullable=False),
        sa.Column(
            "purchased_quantity",
            sa.Numeric(precision=14, scale=3),
            nullable=False,
            server_default="0.000",
        ),
        sa.Column("unit", sa.String(length=50), nullable=False),
        sa.Column("estimated_unit_price", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("estimated_subtotal", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("reason_code", sa.String(length=48), nullable=False, server_default="manual"),
        sa.Column("reason_detail", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("linked_purchase_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("linked_purchase_item_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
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
        sa.ForeignKeyConstraint(["shopping_list_id"], ["shopping_lists.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["preferred_supplier_id"], ["suppliers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["linked_purchase_id"], ["purchases.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["linked_purchase_item_id"], ["purchase_items.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint("line_number >= 1", name="ck_shopping_list_items_positive_line_number"),
        sa.CheckConstraint(
            "recommended_quantity >= 0",
            name="ck_shopping_list_items_non_negative_recommended_qty",
        ),
        sa.CheckConstraint(
            "planned_quantity > 0",
            name="ck_shopping_list_items_positive_planned_qty",
        ),
        sa.CheckConstraint(
            "purchased_quantity >= 0",
            name="ck_shopping_list_items_non_negative_purchased_qty",
        ),
        sa.CheckConstraint(
            "estimated_unit_price IS NULL OR estimated_unit_price >= 0",
            name="ck_shopping_list_items_non_negative_estimated_unit_price",
        ),
        sa.CheckConstraint(
            "estimated_subtotal IS NULL OR estimated_subtotal >= 0",
            name="ck_shopping_list_items_non_negative_estimated_subtotal",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'partially_purchased', 'purchased', 'cancelled')",
            name="ck_shopping_list_items_valid_shopping_list_item_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "shopping_list_id",
            "line_number",
            name="uq_shopping_list_items_list_line",
        ),
    )
    op.create_index(
        "ix_shopping_list_items_store_id", "shopping_list_items", ["store_id"], unique=False
    )
    op.create_index(
        "ix_shopping_list_items_shopping_list_id",
        "shopping_list_items",
        ["shopping_list_id"],
        unique=False,
    )
    op.create_index(
        "ix_shopping_list_items_product_id", "shopping_list_items", ["product_id"], unique=False
    )
    op.create_index(
        "ix_shopping_list_items_preferred_supplier_id",
        "shopping_list_items",
        ["preferred_supplier_id"],
        unique=False,
    )
    op.create_index(
        "ix_shopping_list_items_status", "shopping_list_items", ["status"], unique=False
    )
    op.create_index(
        "ix_shopping_list_items_list_status",
        "shopping_list_items",
        ["shopping_list_id", "status"],
        unique=False,
    )

    # 5. price_change_alerts
    op.create_table(
        "price_change_alerts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("comparison_scope", sa.String(length=24), nullable=False),
        sa.Column("baseline_purchase_item_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("latest_purchase_item_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("normalized_unit", sa.String(length=50), nullable=False),
        sa.Column("previous_unit_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("current_unit_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("price_delta", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("change_percentage", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="info"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
        sa.Column("dedup_key", sa.String(length=160), nullable=False),
        sa.Column("acknowledged_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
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
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["baseline_purchase_item_id"], ["purchase_items.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["latest_purchase_item_id"], ["purchase_items.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["acknowledged_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "comparison_scope IN ('same_supplier', 'cross_supplier')",
            name="ck_price_change_alerts_valid_comparison_scope",
        ),
        sa.CheckConstraint(
            "direction IN ('increase', 'decrease')",
            name="ck_price_change_alerts_valid_price_direction",
        ),
        sa.CheckConstraint(
            "severity IN ('info', 'warning', 'high')",
            name="ck_price_change_alerts_valid_alert_severity",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'dismissed')",
            name="ck_price_change_alerts_valid_alert_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "dedup_key", name="uq_price_change_alerts_store_dedup"),
    )
    op.create_index(
        "ix_price_change_alerts_store_id", "price_change_alerts", ["store_id"], unique=False
    )
    op.create_index(
        "ix_price_change_alerts_product_id", "price_change_alerts", ["product_id"], unique=False
    )
    op.create_index(
        "ix_price_change_alerts_supplier_id", "price_change_alerts", ["supplier_id"], unique=False
    )
    op.create_index(
        "ix_price_change_alerts_status", "price_change_alerts", ["status"], unique=False
    )
    op.create_index(
        "ix_price_change_alerts_store_status",
        "price_change_alerts",
        ["store_id", "status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("price_change_alerts")
    op.drop_table("shopping_list_items")
    op.drop_table("shopping_lists")

    with op.batch_alter_table("purchase_items") as batch_op:
        batch_op.drop_constraint("positive_purchase_pack_size", type_="check")
        batch_op.drop_column("pack_size")

    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_index("ix_products_preferred_supplier_id")
        batch_op.drop_constraint("positive_default_purchase_pack_size", type_="check")
        batch_op.drop_constraint("non_negative_lead_time", type_="check")
        batch_op.drop_constraint("valid_target_vs_min_stock", type_="check")
        batch_op.drop_constraint("non_negative_target_stock_level", type_="check")
        batch_op.drop_constraint("fk_products_preferred_supplier_id_suppliers", type_="foreignkey")
        batch_op.drop_column("reorder_notes")
        batch_op.drop_column("default_purchase_pack_size")
        batch_op.drop_column("default_purchase_unit")
        batch_op.drop_column("reorder_lead_time_days")
        batch_op.drop_column("preferred_supplier_id")
        batch_op.drop_column("target_stock_level")
