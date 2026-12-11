"""Phase 6 — Recipes (Versioning), Consumption Tracking, Reversals, Kitchen Waste & Stock Opname.

Revision ID: 20261209_0016
Revises: 20261209_0015
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0016"
down_revision: str | None = "20261209_0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_MOVEMENT_TYPES_SQL = (
    "('stock_in', 'stock_out', 'sale_deduction', 'damaged', "
    "'supplier_return', 'customer_return', 'expired', 'physical_correction')"
)
_NEW_MOVEMENT_TYPES_SQL = (
    "('stock_in', 'stock_out', 'sale_deduction', 'damaged', "
    "'supplier_return', 'customer_return', 'expired', 'physical_correction', "
    "'recipe_consumption', 'consumption_reversal', 'consumption_adjustment', "
    "'kitchen_waste', 'stock_opname')"
)


def upgrade() -> None:
    # 1. Extend existing products, sales, and stock_movements non-destructively
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(
            sa.Column(
                "catalog_type",
                sa.String(length=20),
                nullable=False,
                server_default="standard",
            )
        )
        batch_op.create_check_constraint(
            "valid_catalog_type",
            "catalog_type IN ('standard', 'menu', 'ingredient')",
        )
        batch_op.create_index("ix_products_catalog_type", ["catalog_type"], unique=False)

    with op.batch_alter_table("sales") as batch_op:
        batch_op.add_column(
            sa.Column(
                "ingredient_deduction_status",
                sa.String(length=24),
                nullable=False,
                server_default="not_applicable",
            )
        )
        batch_op.add_column(
            sa.Column(
                "refund_status",
                sa.String(length=24),
                nullable=False,
                server_default="none",
            )
        )
        batch_op.create_check_constraint(
            "valid_ingredient_deduction_status",
            "ingredient_deduction_status IN ('not_applicable', 'pending', 'completed', "
            "'requires_review', 'partially_reversed', 'reversed')",
        )
        batch_op.create_check_constraint(
            "valid_refund_status",
            "refund_status IN ('none', 'partially_refunded', 'refunded', 'cancelled_post_sale')",
        )
        batch_op.create_index(
            "ix_sales_ingredient_deduction_status",
            ["ingredient_deduction_status"],
            unique=False,
        )
        batch_op.create_index("ix_sales_refund_status", ["refund_status"], unique=False)

    with op.batch_alter_table("stock_movements") as batch_op:
        batch_op.drop_constraint("valid_movement_type", type_="check")
        batch_op.create_check_constraint(
            "valid_movement_type",
            f"movement_type IN {_NEW_MOVEMENT_TYPES_SQL}",
        )

    # 2. Recipes & Recipe Ingredients
    op.create_table(
        "recipes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("menu_product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("recipe_version", sa.Integer(), nullable=False),
        sa.Column(
            "output_quantity",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            server_default=sa.text("1.000"),
        ),
        sa.Column(
            "output_unit",
            sa.String(length=50),
            nullable=False,
            server_default="porsi",
        ),
        sa.Column(
            "effective_from",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("effective_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="draft",
        ),
        sa.Column("change_note", sa.String(length=500), nullable=True),
        sa.Column(
            "is_complete",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("activated_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint("recipe_version >= 1", name="ck_recipes_positive_recipe_version"),
        sa.CheckConstraint("output_quantity > 0", name="ck_recipes_positive_output_quantity"),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'superseded', 'archived')",
            name="ck_recipes_valid_recipe_status",
        ),
        sa.CheckConstraint(
            "effective_until IS NULL OR effective_until >= effective_from",
            name="ck_recipes_valid_effective_window",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["menu_product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["activated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_recipes"),
        sa.UniqueConstraint(
            "store_id",
            "menu_product_id",
            "recipe_version",
            name="uq_recipes_store_menu_version",
        ),
    )
    op.create_index("ix_recipes_store_id", "recipes", ["store_id"], unique=False)
    op.create_index("ix_recipes_menu_product_id", "recipes", ["menu_product_id"], unique=False)
    op.create_index("ix_recipes_status", "recipes", ["status"], unique=False)
    op.create_index(
        "uq_recipes_one_active_per_menu",
        "recipes",
        ["store_id", "menu_product_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "ix_recipes_store_menu_effective",
        "recipes",
        ["store_id", "menu_product_id", "effective_from"],
        unique=False,
    )

    op.create_table(
        "recipe_ingredients",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("recipe_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ingredient_product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=14, scale=3), nullable=False),
        sa.Column("unit", sa.String(length=50), nullable=False),
        sa.Column("pack_size", sa.Numeric(precision=14, scale=3), nullable=True),
        sa.Column("preparation_notes", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint("line_number >= 1", name="ck_recipe_ingredients_positive_line_number"),
        sa.CheckConstraint("quantity > 0", name="ck_recipe_ingredients_positive_quantity"),
        sa.CheckConstraint(
            "pack_size IS NULL OR pack_size > 0",
            name="ck_recipe_ingredients_positive_pack_size",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["ingredient_product_id"], ["products.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_recipe_ingredients"),
        sa.UniqueConstraint(
            "recipe_id",
            "ingredient_product_id",
            name="uq_recipe_ingredients_recipe_ingredient",
        ),
        sa.UniqueConstraint(
            "recipe_id",
            "line_number",
            name="uq_recipe_ingredients_recipe_line",
        ),
    )
    op.create_index(
        "ix_recipe_ingredients_store_id", "recipe_ingredients", ["store_id"], unique=False
    )
    op.create_index(
        "ix_recipe_ingredients_recipe_id", "recipe_ingredients", ["recipe_id"], unique=False
    )
    op.create_index(
        "ix_recipe_ingredients_ingredient_product_id",
        "recipe_ingredients",
        ["ingredient_product_id"],
        unique=False,
    )

    # 3. Sale Consumption Header, Lines, Allocations & Reversals
    op.create_table(
        "sale_consumptions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sale_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("sale_transaction_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "total_items_evaluated",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "total_ingredient_lines",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "completed_lines_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "pending_lines_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "review_lines_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("processed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "status IN ('completed', 'pending', 'requires_review', "
            "'partially_reversed', 'reversed', 'not_applicable')",
            name="ck_sale_consumptions_valid_sale_consumption_status",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["processed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_sale_consumptions"),
        sa.UniqueConstraint("sale_id", name="uq_sale_consumptions_sale_id"),
        sa.UniqueConstraint("store_id", "idempotency_key", name="uq_sc_store_idempotency"),
    )
    op.create_index(
        "ix_sale_consumptions_store_id", "sale_consumptions", ["store_id"], unique=False
    )
    op.create_index(
        "ix_sale_consumptions_status", "sale_consumptions", ["status"], unique=False
    )
    op.create_index(
        "ix_sale_consumptions_sale_transaction_date",
        "sale_consumptions",
        ["sale_transaction_date"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumptions_store_status_date",
        "sale_consumptions",
        ["store_id", "status", "sale_transaction_date"],
        unique=False,
    )

    op.create_table(
        "sale_consumption_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("consumption_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sale_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sale_item_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("menu_product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("menu_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("menu_quantity_sold", sa.Integer(), nullable=False),
        sa.Column("recipe_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("recipe_version_snapshot", sa.Integer(), nullable=True),
        sa.Column(
            "recipe_output_quantity_snapshot",
            sa.Numeric(precision=12, scale=3),
            nullable=True,
        ),
        sa.Column("ingredient_product_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("ingredient_name_snapshot", sa.String(length=200), nullable=True),
        sa.Column(
            "recipe_quantity_per_output",
            sa.Numeric(precision=14, scale=3),
            nullable=True,
        ),
        sa.Column("recipe_unit", sa.String(length=50), nullable=True),
        sa.Column("conversion_factor", sa.Numeric(precision=14, scale=6), nullable=True),
        sa.Column("base_unit", sa.String(length=50), nullable=True),
        sa.Column(
            "required_quantity_recipe_unit",
            sa.Numeric(precision=14, scale=3),
            nullable=True,
        ),
        sa.Column(
            "required_quantity_base_decimal",
            sa.Numeric(precision=16, scale=6),
            nullable=True,
        ),
        sa.Column("required_quantity_base_int", sa.Integer(), nullable=True),
        sa.Column(
            "deducted_quantity_base",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "reversed_quantity_base",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "available_quantity_snapshot",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "shortage_quantity_base",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("issue_code", sa.String(length=64), nullable=True),
        sa.Column("issue_message", sa.String(length=500), nullable=True),
        sa.Column("resolution_note", sa.String(length=500), nullable=True),
        sa.Column("resolved_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "menu_quantity_sold > 0",
            name="ck_sale_consumption_lines_positive_menu_qty",
        ),
        sa.CheckConstraint(
            "required_quantity_base_int IS NULL OR required_quantity_base_int >= 0",
            name="ck_sale_consumption_lines_non_negative_req_base_int",
        ),
        sa.CheckConstraint(
            "deducted_quantity_base >= 0",
            name="ck_sale_consumption_lines_non_negative_deducted",
        ),
        sa.CheckConstraint(
            "reversed_quantity_base >= 0",
            name="ck_sale_consumption_lines_non_negative_reversed",
        ),
        sa.CheckConstraint(
            "available_quantity_snapshot >= 0",
            name="ck_sale_consumption_lines_non_negative_avail",
        ),
        sa.CheckConstraint(
            "shortage_quantity_base >= 0",
            name="ck_sale_consumption_lines_non_negative_shortage",
        ),
        sa.CheckConstraint(
            "status IN ('completed', 'pending_insufficient_stock', 'requires_review', "
            "'recipe_not_configured', 'manually_resolved', 'partially_reversed', 'reversed')",
            name="ck_sale_consumption_lines_valid_scl_status",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["consumption_id"], ["sale_consumptions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sale_item_id"], ["sale_items.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["menu_product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["ingredient_product_id"], ["products.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_sale_consumption_lines"),
    )
    op.create_index(
        "ix_sale_consumption_lines_store_id",
        "sale_consumption_lines",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_lines_consumption_id",
        "sale_consumption_lines",
        ["consumption_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_lines_sale_id", "sale_consumption_lines", ["sale_id"], unique=False
    )
    op.create_index(
        "ix_sale_consumption_lines_sale_item_id",
        "sale_consumption_lines",
        ["sale_item_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_lines_menu_product_id",
        "sale_consumption_lines",
        ["menu_product_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_lines_recipe_id",
        "sale_consumption_lines",
        ["recipe_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_lines_ingredient_product_id",
        "sale_consumption_lines",
        ["ingredient_product_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_lines_status", "sale_consumption_lines", ["status"], unique=False
    )
    op.create_index(
        "uq_scl_item_ingredient",
        "sale_consumption_lines",
        ["sale_item_id", "ingredient_product_id"],
        unique=True,
        postgresql_where=sa.text("ingredient_product_id IS NOT NULL"),
        sqlite_where=sa.text("ingredient_product_id IS NOT NULL"),
    )
    op.create_index(
        "uq_scl_item_unconfigured",
        "sale_consumption_lines",
        ["sale_item_id"],
        unique=True,
        postgresql_where=sa.text("ingredient_product_id IS NULL"),
        sqlite_where=sa.text("ingredient_product_id IS NULL"),
    )

    op.create_table(
        "sale_consumption_allocations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("consumption_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("consumption_line_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sale_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("batch_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("batch_code_snapshot", sa.String(length=64), nullable=False),
        sa.Column("expiry_date_snapshot", sa.Date(), nullable=True),
        sa.Column("unit_cost_snapshot", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("movement_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("allocated_quantity_base", sa.Integer(), nullable=False),
        sa.Column(
            "reversed_quantity_base",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "allocation_source",
            sa.String(length=24),
            nullable=False,
            server_default="fefo_auto",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "allocated_quantity_base > 0",
            name="ck_sale_consumption_allocations_positive_allocated_qty",
        ),
        sa.CheckConstraint(
            "reversed_quantity_base >= 0",
            name="ck_sale_consumption_allocations_non_negative_reversed_qty",
        ),
        sa.CheckConstraint(
            "reversed_quantity_base <= allocated_quantity_base",
            name="ck_sale_consumption_allocations_reversed_within_allocated",
        ),
        sa.CheckConstraint(
            "allocation_source IN ('fefo_auto', 'manual_retry', 'manual_adjustment')",
            name="ck_sale_consumption_allocations_valid_allocation_source",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["consumption_id"], ["sale_consumptions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["consumption_line_id"], ["sale_consumption_lines.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["batch_id"], ["inventory_batches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["movement_id"], ["stock_movements.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_sale_consumption_allocations"),
        sa.UniqueConstraint("movement_id", name="uq_sca_movement_id"),
    )
    op.create_index(
        "ix_sale_consumption_allocations_store_id",
        "sale_consumption_allocations",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_allocations_consumption_id",
        "sale_consumption_allocations",
        ["consumption_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_allocations_consumption_line_id",
        "sale_consumption_allocations",
        ["consumption_line_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_allocations_sale_id",
        "sale_consumption_allocations",
        ["sale_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_allocations_batch_id",
        "sale_consumption_allocations",
        ["batch_id"],
        unique=False,
    )

    op.create_table(
        "sale_consumption_reversals",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sale_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("consumption_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("allocation_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("original_movement_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("compensating_movement_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("batch_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("reversal_type", sa.String(length=24), nullable=False),
        sa.Column("quantity_base", sa.Integer(), nullable=False),
        sa.Column(
            "restocked",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("skip_restock_reason", sa.String(length=255), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("operation_key", sa.String(length=128), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "quantity_base > 0", name="ck_sale_consumption_reversals_positive_reversal_qty"
        ),
        sa.CheckConstraint(
            "reversal_type IN ('cancellation', 'refund', 'partial_refund')",
            name="ck_sale_consumption_reversals_valid_reversal_type",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["consumption_id"], ["sale_consumptions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["allocation_id"], ["sale_consumption_allocations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["original_movement_id"], ["stock_movements.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["compensating_movement_id"], ["stock_movements.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["batch_id"], ["inventory_batches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_sale_consumption_reversals"),
        sa.UniqueConstraint(
            "compensating_movement_id", name="uq_scr_compensating_movement_id"
        ),
        sa.UniqueConstraint("store_id", "idempotency_key", name="uq_scr_store_idempotency"),
    )
    op.create_index(
        "ix_sale_consumption_reversals_store_id",
        "sale_consumption_reversals",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_reversals_sale_id",
        "sale_consumption_reversals",
        ["sale_id"],
        unique=False,
    )
    op.create_index(
        "ix_sale_consumption_reversals_operation_key",
        "sale_consumption_reversals",
        ["operation_key"],
        unique=False,
    )
    op.create_index(
        "ix_scr_store_sale_created",
        "sale_consumption_reversals",
        ["store_id", "sale_id", "created_at"],
        unique=False,
    )

    # 4. Kitchen Waste Records
    op.create_table(
        "kitchen_waste_records",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ingredient_product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ingredient_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("batch_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("batch_code_snapshot", sa.String(length=64), nullable=True),
        sa.Column("allocation_status", sa.String(length=32), nullable=False),
        sa.Column("quantity_input", sa.Numeric(precision=14, scale=3), nullable=False),
        sa.Column("unit_input", sa.String(length=50), nullable=False),
        sa.Column("pack_size", sa.Numeric(precision=14, scale=3), nullable=True),
        sa.Column("conversion_factor", sa.Numeric(precision=14, scale=6), nullable=False),
        sa.Column("quantity_base", sa.Integer(), nullable=False),
        sa.Column("base_unit", sa.String(length=50), nullable=False),
        sa.Column("waste_category", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("unit_cost_snapshot", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("estimated_cost_value", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("movement_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("recorded_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("resolved_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint("quantity_input > 0", name="ck_kwr_positive_qty_input"),
        sa.CheckConstraint("quantity_base > 0", name="ck_kwr_positive_qty_base"),
        sa.CheckConstraint("conversion_factor > 0", name="ck_kwr_positive_factor"),
        sa.CheckConstraint("pack_size IS NULL OR pack_size > 0", name="ck_kwr_positive_pack"),
        sa.CheckConstraint(
            "estimated_cost_value IS NULL OR estimated_cost_value >= 0",
            name="ck_kwr_non_negative_cost",
        ),
        sa.CheckConstraint(
            "waste_category IN ('damaged', 'expired', 'contaminated', "
            "'prep_loss', 'cooking_error', 'unused', 'other')",
            name="ck_kwr_valid_waste_category",
        ),
        sa.CheckConstraint(
            "allocation_status IN ('allocated', 'unidentified_allocation')",
            name="ck_kwr_valid_allocation_status",
        ),
        sa.CheckConstraint(
            "(allocation_status = 'allocated' AND batch_id IS NOT NULL) "
            "OR (allocation_status = 'unidentified_allocation' AND batch_id IS NULL)",
            name="ck_kwr_batch_matches_status",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["ingredient_product_id"], ["products.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["batch_id"], ["inventory_batches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["movement_id"], ["stock_movements.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_kitchen_waste_records"),
        sa.UniqueConstraint("movement_id", name="uq_kwr_movement_id"),
    )
    op.create_index(
        "ix_kitchen_waste_records_store_id", "kitchen_waste_records", ["store_id"], unique=False
    )
    op.create_index(
        "ix_kitchen_waste_records_ingredient_product_id",
        "kitchen_waste_records",
        ["ingredient_product_id"],
        unique=False,
    )
    op.create_index(
        "ix_kitchen_waste_records_waste_category",
        "kitchen_waste_records",
        ["waste_category"],
        unique=False,
    )
    op.create_index(
        "ix_kitchen_waste_records_allocation_status",
        "kitchen_waste_records",
        ["allocation_status"],
        unique=False,
    )
    op.create_index(
        "ix_kitchen_waste_store_recorded",
        "kitchen_waste_records",
        ["store_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        "uq_kitchen_waste_store_idempotency_key",
        "kitchen_waste_records",
        ["store_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    # 5. End-of-Day Stock Count Sessions & Items
    op.create_table(
        "stock_count_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("count_number", sa.String(length=64), nullable=False),
        sa.Column("count_date", sa.Date(), nullable=False),
        sa.Column("period_start_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="draft",
        ),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("approved_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("cancelled_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'awaiting_approval', 'approved', 'cancelled')",
            name="ck_scs_valid_stock_count_status",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["cancelled_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_stock_count_sessions"),
        sa.UniqueConstraint("store_id", "count_number", name="uq_scs_store_count_number"),
    )
    op.create_index(
        "ix_stock_count_sessions_store_id", "stock_count_sessions", ["store_id"], unique=False
    )
    op.create_index(
        "ix_stock_count_sessions_count_date", "stock_count_sessions", ["count_date"], unique=False
    )
    op.create_index(
        "ix_stock_count_sessions_status", "stock_count_sessions", ["status"], unique=False
    )
    op.create_index(
        "ix_scs_store_date_status",
        "stock_count_sessions",
        ["store_id", "count_date", "status"],
        unique=False,
    )
    op.create_index(
        "uq_scs_store_idempotency_key",
        "stock_count_sessions",
        ["store_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "stock_count_items",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("product_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("batch_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("product_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("batch_code_snapshot", sa.String(length=64), nullable=True),
        sa.Column("unit_snapshot", sa.String(length=50), nullable=False),
        sa.Column("opening_stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("purchase_receipt_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("adjustment_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sales_consumption_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("waste_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("other_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("theoretical_closing_stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("system_current_stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("physical_closing_stock", sa.Integer(), nullable=True),
        sa.Column("variance_quantity", sa.Integer(), nullable=True),
        sa.Column("variance_reason", sa.String(length=500), nullable=True),
        sa.Column("adjustment_movement_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "physical_closing_stock IS NULL OR physical_closing_stock >= 0",
            name="ck_sci_non_negative_physical_closing",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["session_id"], ["stock_count_sessions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["batch_id"], ["inventory_batches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["adjustment_movement_id"], ["stock_movements.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_stock_count_items"),
        sa.UniqueConstraint("adjustment_movement_id", name="uq_sci_adjustment_movement_id"),
    )
    op.create_index("ix_stock_count_items_store_id", "stock_count_items", ["store_id"])
    op.create_index("ix_stock_count_items_session_id", "stock_count_items", ["session_id"])
    op.create_index("ix_stock_count_items_product_id", "stock_count_items", ["product_id"])
    op.create_index("ix_stock_count_items_batch_id", "stock_count_items", ["batch_id"])
    op.create_index(
        "uq_sci_session_batch",
        "stock_count_items",
        ["session_id", "batch_id"],
        unique=True,
        postgresql_where=sa.text("batch_id IS NOT NULL"),
        sqlite_where=sa.text("batch_id IS NOT NULL"),
    )
    op.create_index(
        "uq_sci_session_product_nobatch",
        "stock_count_items",
        ["session_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("batch_id IS NULL"),
        sqlite_where=sa.text("batch_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("stock_count_items")
    op.drop_table("stock_count_sessions")
    op.drop_table("kitchen_waste_records")
    op.drop_table("sale_consumption_reversals")
    op.drop_table("sale_consumption_allocations")
    op.drop_table("sale_consumption_lines")
    op.drop_table("sale_consumptions")
    op.drop_table("recipe_ingredients")
    op.drop_table("recipes")

    with op.batch_alter_table("stock_movements") as batch_op:
        batch_op.drop_constraint("valid_movement_type", type_="check")
        batch_op.create_check_constraint(
            "valid_movement_type",
            f"movement_type IN {_OLD_MOVEMENT_TYPES_SQL}",
        )

    with op.batch_alter_table("sales") as batch_op:
        batch_op.drop_index("ix_sales_refund_status")
        batch_op.drop_index("ix_sales_ingredient_deduction_status")
        batch_op.drop_constraint("valid_refund_status", type_="check")
        batch_op.drop_constraint("valid_ingredient_deduction_status", type_="check")
        batch_op.drop_column("refund_status")
        batch_op.drop_column("ingredient_deduction_status")

    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_index("ix_products_catalog_type")
        batch_op.drop_constraint("valid_catalog_type", type_="check")
        batch_op.drop_column("catalog_type")
