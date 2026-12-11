"""Role workspaces: permission overrides, store role quotas, and cashier shifts.

Revision ID: 20261210_0020
Revises: 20261209_0019
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261210_0020"
down_revision: str | None = "20261209_0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend users with per-user permission_overrides_json
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column(
                "permission_overrides_json",
                sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
                nullable=True,
            )
        )

    # 2. Extend stores with configurable role account quotas (default 1 store_admin, 3 cashiers)
    with op.batch_alter_table("stores") as batch_op:
        batch_op.add_column(
            sa.Column(
                "max_store_admins",
                sa.Integer(),
                nullable=False,
                server_default="1",
            )
        )
        batch_op.add_column(
            sa.Column(
                "max_cashiers",
                sa.Integer(),
                nullable=False,
                server_default="3",
            )
        )
        batch_op.create_check_constraint(
            "valid_max_store_admins",
            "max_store_admins >= 1 AND max_store_admins <= 20",
        )
        batch_op.create_check_constraint(
            "valid_max_cashiers",
            "max_cashiers >= 1 AND max_cashiers <= 50",
        )

    # 3. Create cashier_shifts table
    op.create_table(
        "cashier_shifts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("cashier_id", sa.Uuid(), nullable=False),
        sa.Column("shift_number", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        sa.Column(
            "opened_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "opening_cash",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column("expected_cash", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("actual_cash", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("cash_variance", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column(
            "cash_sales_total",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "qris_sales_total",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "total_transactions_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("opening_notes", sa.String(length=500), nullable=True),
        sa.Column("closing_notes", sa.String(length=500), nullable=True),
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
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_cashier_shifts_valid_status"),
        sa.CheckConstraint("opening_cash >= 0", name="ck_cashier_shifts_non_negative_opening_cash"),
        sa.CheckConstraint(
            "actual_cash IS NULL OR actual_cash >= 0",
            name="ck_cashier_shifts_non_negative_actual_cash",
        ),
        sa.ForeignKeyConstraint(
            ["cashier_id"],
            ["users.id"],
            name="fk_cashier_shifts_cashier_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_cashier_shifts_store_id_stores",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_cashier_shifts"),
    )
    op.create_index(
        "ix_cashier_shifts_store_id", "cashier_shifts", ["store_id"], unique=False
    )
    op.create_index(
        "ix_cashier_shifts_cashier_id", "cashier_shifts", ["cashier_id"], unique=False
    )
    op.create_index(
        "ix_cashier_shifts_shift_number", "cashier_shifts", ["shift_number"], unique=True
    )
    op.create_index("ix_cashier_shifts_status", "cashier_shifts", ["status"], unique=False)
    op.create_index(
        "ix_cashier_shifts_store_status",
        "cashier_shifts",
        ["store_id", "status", "opened_at"],
        unique=False,
    )
    op.create_index(
        "ix_cashier_shifts_store_cashier",
        "cashier_shifts",
        ["store_id", "cashier_id", "opened_at"],
        unique=False,
    )
    op.create_index(
        "uq_cashier_shifts_one_open_per_cashier",
        "cashier_shifts",
        ["store_id", "cashier_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
        sqlite_where=sa.text("status = 'open'"),
    )

    # 4. Link sales to cashier_shifts via nullable shift_id
    with op.batch_alter_table("sales") as batch_op:
        batch_op.add_column(sa.Column("shift_id", sa.Uuid(), nullable=True))
        batch_op.create_index("ix_sales_shift_id", ["shift_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_sales_shift_id_cashier_shifts",
            "cashier_shifts",
            ["shift_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("sales") as batch_op:
        batch_op.drop_constraint("fk_sales_shift_id_cashier_shifts", type_="foreignkey")
        batch_op.drop_index("ix_sales_shift_id")
        batch_op.drop_column("shift_id")

    op.drop_index("uq_cashier_shifts_one_open_per_cashier", table_name="cashier_shifts")
    op.drop_index("ix_cashier_shifts_store_cashier", table_name="cashier_shifts")
    op.drop_index("ix_cashier_shifts_store_status", table_name="cashier_shifts")
    op.drop_index("ix_cashier_shifts_status", table_name="cashier_shifts")
    op.drop_index("ix_cashier_shifts_shift_number", table_name="cashier_shifts")
    op.drop_index("ix_cashier_shifts_cashier_id", table_name="cashier_shifts")
    op.drop_index("ix_cashier_shifts_store_id", table_name="cashier_shifts")
    op.drop_table("cashier_shifts")

    with op.batch_alter_table("stores") as batch_op:
        batch_op.drop_constraint("valid_max_cashiers", type_="check")
        batch_op.drop_constraint("valid_max_store_admins", type_="check")
        batch_op.drop_column("max_cashiers")
        batch_op.drop_column("max_store_admins")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("permission_overrides_json")
