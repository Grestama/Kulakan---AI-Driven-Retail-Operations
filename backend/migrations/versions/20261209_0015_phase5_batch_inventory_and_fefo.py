"""Phase 5 — Batch Inventory Lineage, Origin Classification, Unit Conversion & StockMovement Unit.

Revision ID: 20261209_0015
Revises: 20261209_0014
Create Date: 2026-12-09

Legacy Data Migration Strategy:
- Preserves 100% of existing inventory_batches & stock_movements rows.
- Backfills purchase_id and purchase_item_id when traceable via purchase_items.inventory_batch_id.
- Tags existing batches without purchase_id or consignment_receipt_id as 'legacy_unclassified'
  without inventing fake purchase records or fake expiry dates.
- Fully reversible downgrade without destroying legacy inventory rows.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0015"
down_revision: str | None = "20261209_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORIGIN_CLASSIFICATIONS_SQL = (
    "('verified_purchase', 'verified_consignment', 'manual_intake', 'legacy_unclassified')"
)


def upgrade() -> None:
    with op.batch_alter_table("inventory_batches") as batch_op:
        batch_op.add_column(sa.Column("purchase_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.add_column(sa.Column("purchase_item_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.add_column(sa.Column("lot_sequence", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "origin_classification",
                sa.String(length=32),
                nullable=False,
                server_default="manual_intake",
            )
        )
        batch_op.add_column(
            sa.Column("transaction_quantity", sa.Numeric(precision=14, scale=3), nullable=True)
        )
        batch_op.add_column(sa.Column("transaction_unit", sa.String(length=50), nullable=True))
        batch_op.add_column(
            sa.Column(
                "unit_conversion_factor",
                sa.Numeric(precision=14, scale=6),
                nullable=True,
            )
        )
        batch_op.create_foreign_key(
            "fk_inventory_batches_purchase_id_purchases",
            "purchases",
            ["purchase_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_inventory_batches_purchase_item_id_purchase_items",
            "purchase_items",
            ["purchase_item_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_check_constraint(
            "valid_origin_classification",
            f"origin_classification IN {_ORIGIN_CLASSIFICATIONS_SQL}",
        )
        batch_op.create_check_constraint(
            "positive_lot_sequence",
            "lot_sequence IS NULL OR lot_sequence >= 1",
        )
        batch_op.create_check_constraint(
            "positive_transaction_quantity",
            "transaction_quantity IS NULL OR transaction_quantity > 0",
        )
        batch_op.create_check_constraint(
            "positive_unit_conversion_factor",
            "unit_conversion_factor IS NULL OR unit_conversion_factor > 0",
        )
        batch_op.create_index("ix_inventory_batches_purchase_id", ["purchase_id"], unique=False)
        batch_op.create_index(
            "ix_inventory_batches_purchase_item_id",
            ["purchase_item_id"],
            unique=False,
        )
        batch_op.create_index(
            "ix_inventory_batches_origin_classification",
            ["origin_classification"],
            unique=False,
        )

    with op.batch_alter_table("stock_movements") as batch_op:
        batch_op.add_column(sa.Column("unit_snapshot", sa.String(length=50), nullable=True))

    # Idempotent legacy data classification & snapshot backfill (never alters expiry_date)
    op.execute(
        sa.text(
            """
            UPDATE inventory_batches
            SET
                purchase_id = COALESCE(
                    purchase_id,
                    (
                        SELECT pi.purchase_id
                        FROM purchase_items AS pi
                        WHERE pi.inventory_batch_id = inventory_batches.id
                        ORDER BY pi.created_at ASC
                        LIMIT 1
                    )
                ),
                purchase_item_id = COALESCE(
                    purchase_item_id,
                    (
                        SELECT pi.id
                        FROM purchase_items AS pi
                        WHERE pi.inventory_batch_id = inventory_batches.id
                        ORDER BY pi.created_at ASC
                        LIMIT 1
                    )
                )
            WHERE EXISTS (
                SELECT 1
                FROM purchase_items AS pi
                WHERE pi.inventory_batch_id = inventory_batches.id
            )
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE inventory_batches
            SET origin_classification = CASE
                WHEN purchase_id IS NOT NULL THEN 'verified_purchase'
                WHEN consignment_receipt_id IS NOT NULL THEN 'verified_consignment'
                ELSE 'legacy_unclassified'
            END
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE inventory_batches
            SET
                transaction_quantity = initial_quantity,
                transaction_unit = unit_snapshot,
                unit_conversion_factor = 1
            WHERE transaction_quantity IS NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE stock_movements
            SET unit_snapshot = (
                SELECT ib.unit_snapshot
                FROM inventory_batches AS ib
                WHERE ib.id = stock_movements.batch_id
            )
            WHERE unit_snapshot IS NULL
            """
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("stock_movements") as batch_op:
        batch_op.drop_column("unit_snapshot")

    with op.batch_alter_table("inventory_batches") as batch_op:
        batch_op.drop_index("ix_inventory_batches_origin_classification")
        batch_op.drop_index("ix_inventory_batches_purchase_item_id")
        batch_op.drop_index("ix_inventory_batches_purchase_id")
        batch_op.drop_constraint("positive_unit_conversion_factor", type_="check")
        batch_op.drop_constraint("positive_transaction_quantity", type_="check")
        batch_op.drop_constraint("positive_lot_sequence", type_="check")
        batch_op.drop_constraint("valid_origin_classification", type_="check")
        batch_op.drop_constraint(
            "fk_inventory_batches_purchase_item_id_purchase_items",
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            "fk_inventory_batches_purchase_id_purchases",
            type_="foreignkey",
        )
        batch_op.drop_column("unit_conversion_factor")
        batch_op.drop_column("transaction_unit")
        batch_op.drop_column("transaction_quantity")
        batch_op.drop_column("origin_classification")
        batch_op.drop_column("lot_sequence")
        batch_op.drop_column("purchase_item_id")
        batch_op.drop_column("purchase_id")
