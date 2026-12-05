"""Phase 6 inventory_batches, stock_movements, and store expiry/timezone settings.

Revision ID: 20261205_0005
Revises: 20261204_0004
Create Date: 2026-12-05 02:45:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261205_0005"
down_revision: str | None = "20261204_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add store inventory settings, inventory_batches, and stock_movements tables."""
    with op.batch_alter_table("stores", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "timezone",
                sa.String(length=64),
                nullable=False,
                server_default="Asia/Jakarta",
            )
        )
        batch_op.add_column(
            sa.Column(
                "expiry_warning_days",
                sa.Integer(),
                nullable=False,
                server_default="3",
            )
        )
        batch_op.create_check_constraint(
            "ck_stores_valid_expiry_warning_days",
            "expiry_warning_days >= 1 AND expiry_warning_days <= 365",
        )

    op.create_table(
        "inventory_batches",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=True),
        sa.Column("consignment_receipt_id", sa.Uuid(), nullable=True),
        sa.Column("consignment_receipt_item_id", sa.Uuid(), nullable=True),
        sa.Column("batch_code", sa.String(length=64), nullable=False),
        sa.Column("source_batch_key", sa.String(length=128), nullable=True),
        sa.Column(
            "source_type",
            sa.String(length=32),
            server_default="consignment",
            nullable=False,
        ),
        sa.Column("batch_reference", sa.String(length=100), nullable=True),
        sa.Column("product_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("unit_snapshot", sa.String(length=50), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("initial_quantity", sa.Integer(), nullable=False),
        sa.Column("remaining_quantity", sa.Integer(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("expiration_status", sa.String(length=32), nullable=False),
        sa.Column(
            "requires_expiry_inspection",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="active",
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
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
            "source_type IN ('consignment', 'store_owned')",
            name=op.f("ck_inventory_batches_valid_source_type"),
        ),
        sa.CheckConstraint(
            "source_type != 'consignment' OR supplier_id IS NOT NULL",
            name=op.f("ck_inventory_batches_consignment_requires_supplier"),
        ),
        sa.CheckConstraint(
            "initial_quantity > 0",
            name=op.f("ck_inventory_batches_positive_initial_quantity"),
        ),
        sa.CheckConstraint(
            "remaining_quantity >= 0",
            name=op.f("ck_inventory_batches_non_negative_remaining_quantity"),
        ),
        sa.CheckConstraint(
            "expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')",
            name=op.f("ck_inventory_batches_valid_expiration_status"),
        ),
        sa.CheckConstraint(
            "(expiration_status = 'known' AND expiry_date IS NOT NULL) "
            "OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') "
            "AND expiry_date IS NULL)",
            name=op.f("ck_inventory_batches_expiry_date_matches_status"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'depleted', 'expired', 'quarantined', 'pending_inspection')",
            name=op.f("ck_inventory_batches_valid_batch_status"),
        ),
        sa.ForeignKeyConstraint(
            ["consignment_receipt_id"],
            ["consignment_receipts.id"],
            name=op.f("fk_inventory_batches_consignment_receipt_id_consignment_receipts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["consignment_receipt_item_id"],
            ["consignment_receipt_items.id"],
            name=op.f(
                "fk_inventory_batches_consignment_receipt_item_id_consignment_receipt_items"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_inventory_batches_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_inventory_batches_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_inventory_batches_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_inventory_batches_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_inventory_batches_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inventory_batches")),
        sa.UniqueConstraint(
            "store_id",
            "batch_code",
            name="uq_inventory_batches_store_id_batch_code",
        ),
    )
    op.create_index(
        op.f("ix_inventory_batches_batch_reference"),
        "inventory_batches",
        ["batch_reference"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_consignment_receipt_id"),
        "inventory_batches",
        ["consignment_receipt_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_consignment_receipt_item_id"),
        "inventory_batches",
        ["consignment_receipt_item_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_inventory_batches_expiration_status"),
        "inventory_batches",
        ["expiration_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_expiry_date"),
        "inventory_batches",
        ["expiry_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_product_id"),
        "inventory_batches",
        ["product_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_received_at"),
        "inventory_batches",
        ["received_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_source_batch_key"),
        "inventory_batches",
        ["source_batch_key"],
        unique=True,
    )
    op.create_index(
        op.f("ix_inventory_batches_source_type"),
        "inventory_batches",
        ["source_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_status"),
        "inventory_batches",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_store_id"),
        "inventory_batches",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_batches_supplier_id"),
        "inventory_batches",
        ["supplier_id"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_batches_store_expiry_status",
        "inventory_batches",
        ["store_id", "expiry_date", "status"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_batches_store_product_fefo",
        "inventory_batches",
        ["store_id", "product_id", "status", "expiry_date", "received_at"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_batches_store_supplier_status",
        "inventory_batches",
        ["store_id", "supplier_id", "status"],
        unique=False,
    )

    op.create_table(
        "stock_movements",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=True),
        sa.Column("movement_type", sa.String(length=32), nullable=False),
        sa.Column("quantity_change", sa.Integer(), nullable=False),
        sa.Column("quantity_before", sa.Integer(), nullable=False),
        sa.Column("quantity_after", sa.Integer(), nullable=False),
        sa.Column("reference_type", sa.String(length=64), nullable=False),
        sa.Column("reference_id", sa.String(length=128), nullable=True),
        sa.Column("reason", sa.String(length=128), nullable=True),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("operation_key", sa.String(length=128), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "movement_type IN ('stock_in', 'stock_out', 'sale_deduction', 'damaged', "
            "'supplier_return', 'customer_return', 'expired', 'physical_correction')",
            name=op.f("ck_stock_movements_valid_movement_type"),
        ),
        sa.CheckConstraint(
            "quantity_change != 0",
            name=op.f("ck_stock_movements_non_zero_change"),
        ),
        sa.CheckConstraint(
            "quantity_before >= 0",
            name=op.f("ck_stock_movements_non_negative_before"),
        ),
        sa.CheckConstraint(
            "quantity_after >= 0",
            name=op.f("ck_stock_movements_non_negative_after"),
        ),
        sa.CheckConstraint(
            "quantity_after = quantity_before + quantity_change",
            name=op.f("ck_stock_movements_consistent_balance"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name=op.f("fk_stock_movements_actor_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["inventory_batches.id"],
            name=op.f("fk_stock_movements_batch_id_inventory_batches"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stock_movements_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stock_movements_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_stock_movements_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_movements")),
    )
    op.create_index(
        op.f("ix_stock_movements_actor_id"), "stock_movements", ["actor_id"], unique=False
    )
    op.create_index(
        op.f("ix_stock_movements_batch_id"), "stock_movements", ["batch_id"], unique=False
    )
    op.create_index(
        op.f("ix_stock_movements_created_at"), "stock_movements", ["created_at"], unique=False
    )
    op.create_index(
        op.f("ix_stock_movements_idempotency_key"),
        "stock_movements",
        ["idempotency_key"],
        unique=False,
    )
    op.create_index(
        op.f("ix_stock_movements_movement_type"),
        "stock_movements",
        ["movement_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_stock_movements_operation_key"),
        "stock_movements",
        ["operation_key"],
        unique=False,
    )
    op.create_index(
        op.f("ix_stock_movements_product_id"), "stock_movements", ["product_id"], unique=False
    )
    op.create_index(
        op.f("ix_stock_movements_reference_id"), "stock_movements", ["reference_id"], unique=False
    )
    op.create_index(
        op.f("ix_stock_movements_reference_type"),
        "stock_movements",
        ["reference_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_stock_movements_store_id"), "stock_movements", ["store_id"], unique=False
    )
    op.create_index(
        op.f("ix_stock_movements_supplier_id"), "stock_movements", ["supplier_id"], unique=False
    )
    op.create_index(
        "ix_stock_movements_store_batch_created",
        "stock_movements",
        ["store_id", "batch_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_stock_movements_store_operation_key",
        "stock_movements",
        ["store_id", "operation_key"],
        unique=False,
    )
    op.create_index(
        "ix_stock_movements_store_product_created",
        "stock_movements",
        ["store_id", "product_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_stock_movements_store_supplier_created",
        "stock_movements",
        ["store_id", "supplier_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_stock_movements_store_idempotency_key",
        "stock_movements",
        ["store_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    """Drop stock_movements, inventory_batches, and store inventory settings columns."""
    op.drop_index("uq_stock_movements_store_idempotency_key", table_name="stock_movements")
    op.drop_index("ix_stock_movements_store_supplier_created", table_name="stock_movements")
    op.drop_index("ix_stock_movements_store_product_created", table_name="stock_movements")
    op.drop_index("ix_stock_movements_store_operation_key", table_name="stock_movements")
    op.drop_index("ix_stock_movements_store_batch_created", table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_supplier_id"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_store_id"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_reference_type"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_reference_id"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_product_id"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_operation_key"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_movement_type"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_idempotency_key"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_created_at"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_batch_id"), table_name="stock_movements")
    op.drop_index(op.f("ix_stock_movements_actor_id"), table_name="stock_movements")
    op.drop_table("stock_movements")

    op.drop_index("ix_inventory_batches_store_supplier_status", table_name="inventory_batches")
    op.drop_index("ix_inventory_batches_store_product_fefo", table_name="inventory_batches")
    op.drop_index("ix_inventory_batches_store_expiry_status", table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_supplier_id"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_store_id"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_status"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_source_type"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_source_batch_key"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_received_at"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_product_id"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_expiry_date"), table_name="inventory_batches")
    op.drop_index(op.f("ix_inventory_batches_expiration_status"), table_name="inventory_batches")
    op.drop_index(
        op.f("ix_inventory_batches_consignment_receipt_item_id"),
        table_name="inventory_batches",
    )
    op.drop_index(
        op.f("ix_inventory_batches_consignment_receipt_id"),
        table_name="inventory_batches",
    )
    op.drop_index(op.f("ix_inventory_batches_batch_reference"), table_name="inventory_batches")
    op.drop_table("inventory_batches")

    with op.batch_alter_table("stores", schema=None) as batch_op:
        batch_op.drop_constraint("ck_stores_valid_expiry_warning_days", type_="check")
        batch_op.drop_column("expiry_warning_days")
        batch_op.drop_column("timezone")
