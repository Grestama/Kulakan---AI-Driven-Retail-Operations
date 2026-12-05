"""Phase 12 — Dashboard thresholds, Notification table, and Activity Logging extensions.

Revision ID: 20261205_0010
Revises: 20261205_0009
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261205_0010"
down_revision: str | None = "20261205_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    # 1. Extend stores with configurable nullable default_min_stock_threshold & notification prefs
    with op.batch_alter_table("stores") as batch_op:
        batch_op.add_column(
            sa.Column("default_min_stock_threshold", sa.Integer(), nullable=True),
        )
        batch_op.add_column(
            sa.Column("notification_preferences_json", _json_type(), nullable=True),
        )
        batch_op.create_check_constraint(
            "ck_stores_non_negative_default_min_stock_threshold",
            "default_min_stock_threshold IS NULL OR default_min_stock_threshold >= 0",
        )

    # 2. Extend products with optional per-product nullable min_stock_threshold
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(
            sa.Column("min_stock_threshold", sa.Integer(), nullable=True),
        )
        batch_op.create_check_constraint(
            "ck_products_non_negative_min_stock_threshold",
            "min_stock_threshold IS NULL OR min_stock_threshold >= 0",
        )

    # 3. Extend audit_logs for FR-037 structured before/after values, actor role & correlation ID
    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.add_column(sa.Column("actor_role", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("previous_value", _json_type(), nullable=True))
        batch_op.add_column(sa.Column("new_value", _json_type(), nullable=True))
        batch_op.add_column(sa.Column("correlation_id", sa.String(length=64), nullable=True))
        batch_op.create_index("ix_audit_logs_actor_role", ["actor_role"], unique=False)
        batch_op.create_index("ix_audit_logs_correlation_id", ["correlation_id"], unique=False)
        batch_op.create_index(
            "ix_audit_logs_store_action_created",
            ["store_id", "action", "created_at"],
            unique=False,
        )
        batch_op.create_index(
            "ix_audit_logs_store_actor_created",
            ["store_id", "actor_id", "created_at"],
            unique=False,
        )

    # 4. Create persistent notifications table with active-alert deduplication partial unique index
    op.create_table(
        "notifications",
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("recipient_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("recipient_role", sa.String(length=32), nullable=False),
        sa.Column("notification_type", sa.String(length=40), nullable=False),
        sa.Column(
            "severity",
            sa.String(length=16),
            nullable=False,
            server_default="warning",
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=False),
        sa.Column("related_entity_type", sa.String(length=64), nullable=True),
        sa.Column("related_entity_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("deduplication_key", sa.String(length=255), nullable=False),
        sa.Column(
            "channel",
            sa.String(length=32),
            nullable=False,
            server_default="in_app",
        ),
        sa.Column("metadata_json", _json_type(), nullable=True),
        sa.Column(
            "is_read",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("resolution_reason", sa.String(length=255), nullable=True),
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
        sa.CheckConstraint(
            "notification_type IN ('expiry_warning', 'low_stock', "
            "'reconciliation_review', 'report_approval_required', 'transaction_status')",
            name="ck_notifications_valid_notification_type",
        ),
        sa.CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name="ck_notifications_valid_severity",
        ),
        sa.CheckConstraint(
            "channel IN ('in_app')",
            name="ck_notifications_valid_channel",
        ),
        sa.CheckConstraint(
            "(NOT is_read AND read_at IS NULL) OR (is_read AND read_at IS NOT NULL)",
            name="ck_notifications_consistent_read_state",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_notifications_store_id_stores",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recipient_user_id"],
            ["users.id"],
            name="fk_notifications_recipient_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by"],
            ["users.id"],
            name="fk_notifications_resolved_by_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
    )
    op.create_index("ix_notifications_store_id", "notifications", ["store_id"], unique=False)
    op.create_index(
        "ix_notifications_recipient_user_id",
        "notifications",
        ["recipient_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_recipient_role",
        "notifications",
        ["recipient_role"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_notification_type",
        "notifications",
        ["notification_type"],
        unique=False,
    )
    op.create_index("ix_notifications_severity", "notifications", ["severity"], unique=False)
    op.create_index(
        "ix_notifications_deduplication_key",
        "notifications",
        ["deduplication_key"],
        unique=False,
    )
    op.create_index("ix_notifications_is_read", "notifications", ["is_read"], unique=False)
    op.create_index("ix_notifications_resolved_at", "notifications", ["resolved_at"], unique=False)
    op.create_index(
        "uq_notifications_store_recipient_active_dedup",
        "notifications",
        ["store_id", "recipient_user_id", "deduplication_key"],
        unique=True,
        postgresql_where=sa.text("resolved_at IS NULL"),
        sqlite_where=sa.text("resolved_at IS NULL"),
    )
    op.create_index(
        "ix_notifications_recipient_read_created",
        "notifications",
        ["store_id", "recipient_user_id", "is_read", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_store_type_resolved",
        "notifications",
        ["store_id", "notification_type", "resolved_at"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_store_entity",
        "notifications",
        ["store_id", "related_entity_type", "related_entity_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_notifications_store_entity", table_name="notifications")
    op.drop_index("ix_notifications_store_type_resolved", table_name="notifications")
    op.drop_index("ix_notifications_recipient_read_created", table_name="notifications")
    op.drop_index("uq_notifications_store_recipient_active_dedup", table_name="notifications")
    op.drop_index("ix_notifications_resolved_at", table_name="notifications")
    op.drop_index("ix_notifications_is_read", table_name="notifications")
    op.drop_index("ix_notifications_deduplication_key", table_name="notifications")
    op.drop_index("ix_notifications_severity", table_name="notifications")
    op.drop_index("ix_notifications_notification_type", table_name="notifications")
    op.drop_index("ix_notifications_recipient_role", table_name="notifications")
    op.drop_index("ix_notifications_recipient_user_id", table_name="notifications")
    op.drop_index("ix_notifications_store_id", table_name="notifications")
    op.drop_table("notifications")

    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.drop_index("ix_audit_logs_store_actor_created")
        batch_op.drop_index("ix_audit_logs_store_action_created")
        batch_op.drop_index("ix_audit_logs_correlation_id")
        batch_op.drop_index("ix_audit_logs_actor_role")
        batch_op.drop_column("correlation_id")
        batch_op.drop_column("new_value")
        batch_op.drop_column("previous_value")
        batch_op.drop_column("actor_role")

    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_constraint("ck_products_non_negative_min_stock_threshold", type_="check")
        batch_op.drop_column("min_stock_threshold")

    with op.batch_alter_table("stores") as batch_op:
        batch_op.drop_constraint(
            "ck_stores_non_negative_default_min_stock_threshold",
            type_="check",
        )
        batch_op.drop_column("notification_preferences_json")
        batch_op.drop_column("default_min_stock_threshold")
