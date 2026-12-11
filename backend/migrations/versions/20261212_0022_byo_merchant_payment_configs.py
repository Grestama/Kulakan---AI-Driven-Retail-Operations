"""Add store_payment_configs for BYO-Merchant Midtrans and attempt config linkage.

Revision ID: 20261212_0022
Revises: 20261211_0021
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261212_0022"
down_revision: str | None = "20261211_0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "store_payment_configs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("merchant_account_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "provider",
            sa.String(length=32),
            server_default="midtrans",
            nullable=False,
        ),
        sa.Column("environment", sa.String(length=16), nullable=False),
        sa.Column(
            "credential_version",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column("merchant_id", sa.String(length=64), nullable=False),
        sa.Column("server_key_encrypted", sa.Text(), nullable=False),
        sa.Column("server_key_masked", sa.String(length=64), nullable=False),
        sa.Column(
            "encryption_key_version",
            sa.String(length=16),
            server_default="v1",
            nullable=False,
        ),
        sa.Column("qris_acquirer", sa.String(length=32), nullable=True),
        sa.Column(
            "qris_expiry_minutes",
            sa.Integer(),
            server_default="15",
            nullable=False,
        ),
        sa.Column(
            "is_active_version",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "is_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            server_default="unverified",
            nullable=False,
        ),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_verification_message", sa.String(length=255), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_store_payment_configs"),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_store_payment_configs_store_id_stores",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_store_payment_configs_created_by_users",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("provider IN ('midtrans')", name="valid_provider"),
        sa.CheckConstraint(
            "environment IN ('sandbox', 'production')",
            name="valid_environment",
        ),
        sa.CheckConstraint("credential_version >= 1", name="positive_credential_version"),
        sa.CheckConstraint(
            "qris_expiry_minutes >= 15 AND qris_expiry_minutes <= 1440",
            name="valid_qris_expiry_minutes",
        ),
        sa.CheckConstraint(
            "verification_status IN ('unverified', 'verified', 'invalid')",
            name="valid_verification_status",
        ),
        sa.UniqueConstraint(
            "store_id",
            "provider",
            "environment",
            "credential_version",
            name="uq_store_payment_configs_version",
        ),
    )
    op.create_index(
        "ix_store_payment_configs_store_id",
        "store_payment_configs",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_store_payment_configs_merchant_account_id",
        "store_payment_configs",
        ["merchant_account_id"],
        unique=False,
    )
    op.create_index(
        "ix_store_payment_configs_store_env",
        "store_payment_configs",
        ["store_id", "environment"],
        unique=False,
    )
    op.create_index(
        "uq_store_payment_configs_active_slot",
        "store_payment_configs",
        ["store_id", "provider", "environment"],
        unique=True,
        postgresql_where=sa.text("is_active_version = true AND revoked_at IS NULL"),
        sqlite_where=sa.text("is_active_version = 1 AND revoked_at IS NULL"),
    )
    op.create_index(
        "uq_store_payment_configs_one_enabled_env",
        "store_payment_configs",
        ["store_id", "provider"],
        unique=True,
        postgresql_where=sa.text(
            "is_enabled = true AND is_active_version = true AND revoked_at IS NULL"
        ),
        sqlite_where=sa.text("is_enabled = 1 AND is_active_version = 1 AND revoked_at IS NULL"),
    )

    with op.batch_alter_table("payment_attempts") as batch_op:
        batch_op.add_column(sa.Column("payment_config_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.add_column(sa.Column("gateway_environment", sa.String(length=16), nullable=True))
        batch_op.create_foreign_key(
            "fk_payment_attempts_payment_config_id",
            "store_payment_configs",
            ["payment_config_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "ix_payment_attempts_payment_config_id",
            ["payment_config_id"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("payment_attempts") as batch_op:
        batch_op.drop_index("ix_payment_attempts_payment_config_id")
        batch_op.drop_constraint("fk_payment_attempts_payment_config_id", type_="foreignkey")
        batch_op.drop_column("gateway_environment")
        batch_op.drop_column("payment_config_id")

    op.drop_index(
        "uq_store_payment_configs_one_enabled_env",
        table_name="store_payment_configs",
    )
    op.drop_index(
        "uq_store_payment_configs_active_slot",
        table_name="store_payment_configs",
    )
    op.drop_index("ix_store_payment_configs_store_env", table_name="store_payment_configs")
    op.drop_index(
        "ix_store_payment_configs_merchant_account_id",
        table_name="store_payment_configs",
    )
    op.drop_index("ix_store_payment_configs_store_id", table_name="store_payment_configs")
    op.drop_table("store_payment_configs")
