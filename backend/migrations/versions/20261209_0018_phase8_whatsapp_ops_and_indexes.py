"""Phase 8 & 10 — Compliant WhatsApp Operational Channel Tables + Composite Query Indexes.

Revision ID: 20261209_0018
Revises: 20261209_0017
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0018"
down_revision: str | None = "20261209_0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. whatsapp_user_links
    op.create_table(
        "whatsapp_user_links",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("phone_e164", sa.String(length=32), nullable=False),
        sa.Column("verification_code_hash", sa.String(length=128), nullable=True),
        sa.Column("verification_code_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="pending_verification",
        ),
        sa.Column(
            "opt_in_notifications",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unlinked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_interaction_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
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
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "status IN ('pending_verification', 'verified', 'unlinked', 'revoked')",
            name="ck_whatsapp_user_links_valid_wa_link_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_whatsapp_user_links_store_id", "whatsapp_user_links", ["store_id"], unique=False
    )
    op.create_index(
        "ix_whatsapp_user_links_user_id", "whatsapp_user_links", ["user_id"], unique=False
    )
    op.create_index(
        "ix_whatsapp_user_links_status", "whatsapp_user_links", ["status"], unique=False
    )
    op.create_index(
        "ix_wa_user_links_phone_status",
        "whatsapp_user_links",
        ["phone_e164", "status"],
        unique=False,
    )
    op.create_index(
        "uq_wa_user_links_store_verified_phone",
        "whatsapp_user_links",
        ["store_id", "phone_e164"],
        unique=True,
        postgresql_where=sa.text("status = 'verified'"),
        sqlite_where=sa.text("status = 'verified'"),
    )
    op.create_index(
        "uq_wa_user_links_store_active_user",
        "whatsapp_user_links",
        ["store_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending_verification', 'verified')"),
        sqlite_where=sa.text("status IN ('pending_verification', 'verified')"),
    )

    # 2. whatsapp_message_templates
    op.create_table(
        "whatsapp_message_templates",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("template_name", sa.String(length=128), nullable=False),
        sa.Column("purpose_code", sa.String(length=48), nullable=False),
        sa.Column("category", sa.String(length=24), nullable=False, server_default="utility"),
        sa.Column("language_code", sa.String(length=16), nullable=False, server_default="id"),
        sa.Column("body_preview", sa.Text(), nullable=False),
        sa.Column(
            "meta_approval_status",
            sa.String(length=24),
            nullable=False,
            server_default="draft",
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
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
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "category IN ('utility', 'authentication', 'marketing', 'service')",
            name="ck_whatsapp_message_templates_valid_wa_template_category",
        ),
        sa.CheckConstraint(
            "meta_approval_status IN ('draft', 'pending_meta_review', 'approved', 'rejected')",
            name="ck_whatsapp_message_templates_valid_wa_template_approval_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "store_id",
            "template_name",
            "language_code",
            name="uq_wa_templates_store_name_lang",
        ),
    )
    op.create_index(
        "ix_whatsapp_message_templates_store_id",
        "whatsapp_message_templates",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_message_templates_purpose_code",
        "whatsapp_message_templates",
        ["purpose_code"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_message_templates_meta_approval_status",
        "whatsapp_message_templates",
        ["meta_approval_status"],
        unique=False,
    )

    # 3. whatsapp_usage_records
    op.create_table(
        "whatsapp_usage_records",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_link_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("wamid", sa.String(length=160), nullable=True),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("channel_mode", sa.String(length=16), nullable=False),
        sa.Column("message_category", sa.String(length=24), nullable=False),
        sa.Column("template_name", sa.String(length=128), nullable=True),
        sa.Column("command_name", sa.String(length=48), nullable=True),
        sa.Column(
            "delivery_status",
            sa.String(length=24),
            nullable=False,
            server_default="received",
        ),
        sa.Column("failure_reason", sa.String(length=500), nullable=True),
        sa.Column(
            "estimated_cost_idr",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column("billable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("within_free_tier", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["user_link_id"], ["whatsapp_user_links.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "direction IN ('inbound', 'outbound')",
            name="ck_whatsapp_usage_records_valid_wa_usage_direction",
        ),
        sa.CheckConstraint(
            "channel_mode IN ('production', 'demo')",
            name="ck_whatsapp_usage_records_valid_wa_usage_channel_mode",
        ),
        sa.CheckConstraint(
            "message_category IN ('service', 'utility', 'authentication', "
            "'marketing', 'inbound_free')",
            name="ck_whatsapp_usage_records_valid_wa_usage_category",
        ),
        sa.CheckConstraint(
            "delivery_status IN ('received', 'queued', 'sent', 'delivered', "
            "'read', 'failed', 'simulated')",
            name="ck_whatsapp_usage_records_valid_wa_usage_delivery_status",
        ),
        sa.CheckConstraint(
            "estimated_cost_idr >= 0",
            name="ck_whatsapp_usage_records_non_negative_wa_estimated_cost",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("wamid", name="uq_whatsapp_usage_records_wamid"),
    )
    op.create_index(
        "ix_whatsapp_usage_records_store_id", "whatsapp_usage_records", ["store_id"], unique=False
    )
    op.create_index(
        "ix_whatsapp_usage_records_user_link_id",
        "whatsapp_usage_records",
        ["user_link_id"],
        unique=False,
    )
    op.create_index(
        "ix_whatsapp_usage_records_wamid", "whatsapp_usage_records", ["wamid"], unique=True
    )
    op.create_index(
        "ix_whatsapp_usage_records_delivery_status",
        "whatsapp_usage_records",
        ["delivery_status"],
        unique=False,
    )
    op.create_index(
        "ix_wa_usage_store_created_mode",
        "whatsapp_usage_records",
        ["store_id", "created_at", "channel_mode"],
        unique=False,
    )

    # 4. whatsapp_store_quotas
    op.create_table(
        "whatsapp_store_quotas",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("monthly_outbound_limit", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("monthly_utility_limit", sa.Integer(), nullable=False, server_default="300"),
        sa.Column(
            "monthly_budget_cap_idr",
            sa.Numeric(precision=14, scale=2),
            nullable=False,
            server_default="150000.00",
        ),
        sa.Column(
            "free_service_monthly_allowance", sa.Integer(), nullable=False, server_default="1000"
        ),
        sa.Column(
            "allow_proactive_alerts",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("alert_on_quota_pct", sa.Integer(), nullable=False, server_default="80"),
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
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "monthly_outbound_limit >= 0",
            name="ck_whatsapp_store_quotas_non_negative_outbound_limit",
        ),
        sa.CheckConstraint(
            "monthly_utility_limit >= 0",
            name="ck_whatsapp_store_quotas_non_negative_utility_limit",
        ),
        sa.CheckConstraint(
            "monthly_budget_cap_idr >= 0",
            name="ck_whatsapp_store_quotas_non_negative_budget_cap",
        ),
        sa.CheckConstraint(
            "free_service_monthly_allowance >= 0",
            name="ck_whatsapp_store_quotas_non_negative_free_service_allowance",
        ),
        sa.CheckConstraint(
            "alert_on_quota_pct >= 10 AND alert_on_quota_pct <= 100",
            name="ck_whatsapp_store_quotas_valid_alert_quota_pct",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", name="uq_wa_store_quotas_store_id"),
    )
    op.create_index(
        "ix_whatsapp_store_quotas_store_id", "whatsapp_store_quotas", ["store_id"], unique=False
    )

    # 5. Phase 10 Composite Performance Indexes
    op.create_index(
        "ix_stock_movements_store_type_created",
        "stock_movements",
        ["store_id", "movement_type", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_purchase_items_store_product_mapping",
        "purchase_items",
        ["store_id", "product_id", "mapping_status"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_batches_store_product_remaining",
        "inventory_batches",
        ["store_id", "product_id", "remaining_quantity"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_inventory_batches_store_product_remaining", table_name="inventory_batches")
    op.drop_index("ix_purchase_items_store_product_mapping", table_name="purchase_items")
    op.drop_index("ix_stock_movements_store_type_created", table_name="stock_movements")
    op.drop_table("whatsapp_store_quotas")
    op.drop_table("whatsapp_usage_records")
    op.drop_table("whatsapp_message_templates")
    op.drop_table("whatsapp_user_links")
