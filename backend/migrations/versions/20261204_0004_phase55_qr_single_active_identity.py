"""Phase 5.5 enforce at most one active QR identity per supplier.

Revision ID: 20261204_0004
Revises: 20261204_0003
Create Date: 2026-12-04 23:50:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261204_0004"
down_revision: str | None = "20261204_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX_NAME = "uq_supplier_qr_identities_one_active_per_supplier"


def upgrade() -> None:
    """Add a partial unique index so concurrent regeneration cannot yield two active QRs."""
    op.create_index(
        INDEX_NAME,
        "supplier_qr_identities",
        ["supplier_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
        sqlite_where=sa.text("is_active"),
    )


def downgrade() -> None:
    """Drop the partial unique index (non-destructive to data)."""
    op.drop_index(INDEX_NAME, table_name="supplier_qr_identities")
