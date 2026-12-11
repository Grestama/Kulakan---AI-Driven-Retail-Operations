"""Add unique 6-char store partner_token and per-store supplier user linkage.

Revision ID: 20261211_0021
Revises: 20261210_0020
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision: str = "20261211_0021"
down_revision: str | None = "20261210_0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add unique 6-character partner_token & timestamp to stores
    with op.batch_alter_table("stores") as batch_op:
        batch_op.add_column(sa.Column("partner_token", sa.String(length=16), nullable=True))
        batch_op.add_column(
            sa.Column("partner_token_updated_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_index("ix_stores_partner_token", ["partner_token"], unique=True)

    # 2. Allow a supplier User account to link to multiple distinct UMKM stores (unique per store)
    if context.is_offline_mode():
        existing_indexes = {"ix_suppliers_user_id": {}}
        existing_uniques: dict[str, dict[str, list[str]]] = {}
    else:
        bind = op.get_bind()
        inspector = sa.inspect(bind)
        existing_indexes = {idx["name"]: idx for idx in inspector.get_indexes("suppliers")}
        existing_uniques = {uc["name"]: uc for uc in inspector.get_unique_constraints("suppliers")}

    with op.batch_alter_table("suppliers") as batch_op:
        if "ix_suppliers_user_id" in existing_indexes:
            batch_op.drop_index("ix_suppliers_user_id")
        for uc_name, uc_info in existing_uniques.items():
            if uc_name and uc_info.get("column_names") == ["user_id"]:
                batch_op.drop_constraint(uc_name, type_="unique")
        batch_op.create_index("ix_suppliers_user_id", ["user_id"], unique=False)
        batch_op.create_index(
            "uq_suppliers_store_user_id",
            ["store_id", "user_id"],
            unique=True,
            postgresql_where=sa.text("user_id IS NOT NULL"),
            sqlite_where=sa.text("user_id IS NOT NULL"),
        )


def downgrade() -> None:
    with op.batch_alter_table("suppliers") as batch_op:
        batch_op.drop_index("uq_suppliers_store_user_id")
        batch_op.drop_index("ix_suppliers_user_id")
        batch_op.create_index("ix_suppliers_user_id", ["user_id"], unique=True)

    with op.batch_alter_table("stores") as batch_op:
        batch_op.drop_index("ix_stores_partner_token")
        batch_op.drop_column("partner_token_updated_at")
        batch_op.drop_column("partner_token")
