"""Phase 15 — Invite-only Supplier Activation, Consignment Shipments & Dual-Mode WhatsApp Chatbot.

Revision ID: 20261207_0012
Revises: 20261207_0011
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261207_0012"
down_revision: str | None = "20261207_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    # 1. Extend suppliers with verified WhatsApp identity columns
    with op.batch_alter_table("suppliers") as batch_op:
        batch_op.add_column(sa.Column("whatsapp_phone_e164", sa.String(length=32), nullable=True))
        batch_op.add_column(
            sa.Column(
                "whatsapp_phone_verified",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        batch_op.add_column(
            sa.Column("whatsapp_verified_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(sa.Column("whatsapp_verified_by", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.create_index("ix_suppliers_whatsapp_phone_e164", ["whatsapp_phone_e164"])
        batch_op.create_index(
            "ix_suppliers_whatsapp_phone_verified",
            ["whatsapp_phone_verified"],
        )
        batch_op.create_foreign_key(
            "fk_suppliers_whatsapp_verified_by_users",
            "users",
            ["whatsapp_verified_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "uq_suppliers_store_whatsapp_e164",
            ["store_id", "whatsapp_phone_e164"],
            unique=True,
            postgresql_where=sa.text("whatsapp_phone_e164 IS NOT NULL"),
            sqlite_where=sa.text("whatsapp_phone_e164 IS NOT NULL"),
        )

    # 2. Single-use expiring revocable Supplier Activation QR invitations
    op.create_table(
        "supplier_activation_invitations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("token_preview", sa.String(length=24), nullable=False),
        sa.Column("invited_email", sa.String(length=320), nullable=True),
        sa.Column("invited_whatsapp_e164", sa.String(length=32), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("revoke_reason", sa.String(length=120), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("notes", sa.String(length=255), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_supplier_activation_invitations"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["used_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["revoked_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("token_hash", name="uq_supplier_activation_invitations_token_hash"),
        sa.CheckConstraint(
            "status IN ('pending', 'used', 'revoked', 'expired')",
            name="ck_supplier_activation_invitations_valid_supplier_activation_status",
        ),
    )
    op.create_index(
        "ix_supplier_activation_invitations_store_id",
        "supplier_activation_invitations",
        ["store_id"],
    )
    op.create_index(
        "ix_supplier_activation_invitations_supplier_id",
        "supplier_activation_invitations",
        ["supplier_id"],
    )
    op.create_index(
        "ix_supplier_activation_invitations_invited_email",
        "supplier_activation_invitations",
        ["invited_email"],
    )
    op.create_index(
        "ix_supplier_activation_invitations_status",
        "supplier_activation_invitations",
        ["status"],
    )
    op.create_index(
        "ix_supplier_activation_invitations_supplier_status",
        "supplier_activation_invitations",
        ["supplier_id", "status"],
    )
    op.create_index(
        "ix_supplier_activation_invitations_store_status",
        "supplier_activation_invitations",
        ["store_id", "status"],
    )

    # 3. Consignment Shipments (pre-receipt supplier batches & Batch Delivery QR)
    op.create_table(
        "consignment_shipments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("agreement_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("shipment_number", sa.String(length=48), nullable=False),
        sa.Column("batch_qr_code", sa.String(length=128), nullable=False),
        sa.Column(
            "source_channel",
            sa.String(length=32),
            nullable=False,
            server_default="whatsapp",
        ),
        sa.Column(
            "is_demo",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="awaiting_receipt",
        ),
        sa.Column("whatsapp_sender_e164", sa.String(length=32), nullable=True),
        sa.Column("raw_message_text", sa.Text(), nullable=True),
        sa.Column("confirmation_message_text", sa.Text(), nullable=True),
        sa.Column("confirmed_by_supplier_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_receipt_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("accepted_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("demo_inventory_preview_json", _json_type(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_consignment_shipments"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["agreement_id"], ["consignment_agreements.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["received_receipt_id"], ["consignment_receipts.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["accepted_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("shipment_number", name="uq_consignment_shipments_number"),
        sa.UniqueConstraint("batch_qr_code", name="uq_consignment_shipments_batch_qr_code"),
        sa.CheckConstraint(
            "source_channel IN ('whatsapp', 'whatsapp_demo', 'manual')",
            name="ck_consignment_shipments_valid_shipment_source_channel",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'awaiting_receipt', 'received_full', "
            "'received_partial', 'pending_inspection', 'rejected', 'cancelled')",
            name="ck_consignment_shipments_valid_shipment_status",
        ),
        sa.CheckConstraint(
            "NOT (is_demo AND received_receipt_id IS NOT NULL)",
            name="ck_consignment_shipments_demo_shipment_never_posts_real_receipt",
        ),
    )
    op.create_index("ix_consignment_shipments_store_id", "consignment_shipments", ["store_id"])
    op.create_index(
        "ix_consignment_shipments_supplier_id",
        "consignment_shipments",
        ["supplier_id"],
    )
    op.create_index("ix_consignment_shipments_is_demo", "consignment_shipments", ["is_demo"])
    op.create_index("ix_consignment_shipments_status", "consignment_shipments", ["status"])
    op.create_index(
        "ix_consignment_shipments_store_status",
        "consignment_shipments",
        ["store_id", "status"],
    )
    op.create_index(
        "ix_consignment_shipments_supplier_status",
        "consignment_shipments",
        ["supplier_id", "status"],
    )

    op.create_table(
        "consignment_shipment_items",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("shipment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("declared_product_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("declared_product_name", sa.String(length=200), nullable=False),
        sa.Column("declared_quantity", sa.Integer(), nullable=False),
        sa.Column(
            "declared_unit",
            sa.String(length=40),
            nullable=False,
            server_default="pcs",
        ),
        sa.Column("received_product_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("received_product_name_snapshot", sa.String(length=200), nullable=True),
        sa.Column("accepted_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("damaged_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expiration_date", sa.Date(), nullable=True),
        sa.Column(
            "expiration_status",
            sa.String(length=32),
            nullable=False,
            server_default="unknown_needs_inspection",
        ),
        sa.Column(
            "inspection_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("consignment_receipt_item_id", sa.Uuid(as_uuid=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_consignment_shipment_items"),
        sa.ForeignKeyConstraint(["shipment_id"], ["consignment_shipments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["declared_product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["received_product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["consignment_receipt_item_id"],
            ["consignment_receipt_items.id"],
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "shipment_id",
            "line_number",
            name="uq_consignment_shipment_items_line",
        ),
        sa.CheckConstraint(
            "declared_quantity > 0",
            name="ck_consignment_shipment_items_shipment_item_declared_qty_positive",
        ),
        sa.CheckConstraint(
            "accepted_quantity >= 0",
            name="ck_consignment_shipment_items_shipment_item_accepted_qty_nonneg",
        ),
        sa.CheckConstraint(
            "damaged_quantity >= 0",
            name="ck_consignment_shipment_items_shipment_item_damaged_qty_nonneg",
        ),
        sa.CheckConstraint(
            "rejected_quantity >= 0",
            name="ck_consignment_shipment_items_shipment_item_rejected_qty_nonneg",
        ),
        sa.CheckConstraint(
            "expiration_status IN ('known', 'unknown_needs_inspection', 'no_expiry')",
            name="ck_consignment_shipment_items_valid_shipment_item_expiration_status",
        ),
        sa.CheckConstraint(
            "inspection_status IN ('pending', 'accepted', 'partial', "
            "'substituted', 'rejected', 'pending_inspection')",
            name="ck_consignment_shipment_items_valid_shipment_item_inspection_status",
        ),
    )
    op.create_index(
        "ix_consignment_shipment_items_shipment_id",
        "consignment_shipment_items",
        ["shipment_id"],
    )

    op.create_table(
        "consignment_shipment_revisions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("shipment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "actor_type",
            sa.String(length=32),
            nullable=False,
            server_default="umkm_user",
        ),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("changes_json", _json_type(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_consignment_shipment_revisions"),
        sa.ForeignKeyConstraint(["shipment_id"], ["consignment_shipments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "actor_type IN ('supplier_whatsapp', 'supplier_portal', 'umkm_user', 'system')",
            name="ck_consignment_shipment_revisions_valid_shipment_revision_actor_type",
        ),
    )
    op.create_index(
        "ix_shipment_revisions_shipment_created",
        "consignment_shipment_revisions",
        ["shipment_id", "created_at"],
    )

    # 4. Dual-mode WhatsApp conversation sessions & message ledger
    op.create_table(
        "whatsapp_conversation_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_key", sa.String(length=140), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("sender_phone_e164", sa.String(length=32), nullable=False),
        sa.Column(
            "channel_mode",
            sa.String(length=16),
            nullable=False,
            server_default="demo",
        ),
        sa.Column(
            "state",
            sa.String(length=32),
            nullable=False,
            server_default="idle",
        ),
        sa.Column("draft_payload_json", _json_type(), nullable=True),
        sa.Column("last_shipment_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_whatsapp_conversation_sessions"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["last_shipment_id"],
            ["consignment_shipments.id"],
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("session_key", name="uq_whatsapp_conversation_sessions_key"),
        sa.CheckConstraint(
            "channel_mode IN ('demo', 'production')",
            name="ck_whatsapp_conversation_sessions_valid_wa_session_channel_mode",
        ),
        sa.CheckConstraint(
            "state IN ('idle', 'awaiting_confirmation', 'completed', 'cancelled', 'unverified')",
            name="ck_whatsapp_conversation_sessions_valid_wa_session_state",
        ),
    )
    op.create_index(
        "ix_wa_sessions_sender_mode",
        "whatsapp_conversation_sessions",
        ["sender_phone_e164", "channel_mode"],
    )

    op.create_table(
        "whatsapp_inbound_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("store_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "channel_mode",
            sa.String(length=16),
            nullable=False,
            server_default="demo",
        ),
        sa.Column("provider_message_id", sa.String(length=128), nullable=False),
        sa.Column("sender_phone_e164", sa.String(length=32), nullable=False),
        sa.Column(
            "direction",
            sa.String(length=16),
            nullable=False,
            server_default="inbound",
        ),
        sa.Column("message_text", sa.Text(), nullable=False),
        sa.Column("raw_payload_json", _json_type(), nullable=True),
        sa.Column(
            "signature_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "processing_status",
            sa.String(length=32),
            nullable=False,
            server_default="processed",
        ),
        sa.Column("shipment_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_whatsapp_inbound_messages"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["shipment_id"], ["consignment_shipments.id"], ondelete="SET NULL"),
        sa.UniqueConstraint(
            "channel_mode",
            "direction",
            "provider_message_id",
            name="uq_wa_inbound_messages_mode_dir_provider",
        ),
        sa.CheckConstraint(
            "channel_mode IN ('demo', 'production')",
            name="ck_whatsapp_inbound_messages_valid_wa_msg_channel_mode",
        ),
        sa.CheckConstraint(
            "direction IN ('inbound', 'outbound')",
            name="ck_whatsapp_inbound_messages_valid_wa_msg_direction",
        ),
        sa.CheckConstraint(
            "NOT (channel_mode = 'demo' AND signature_verified)",
            name="ck_whatsapp_inbound_messages_demo_message_never_marked_signature_verified",
        ),
    )
    op.create_index(
        "ix_wa_messages_store_mode_created",
        "whatsapp_inbound_messages",
        ["store_id", "channel_mode", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_wa_messages_store_mode_created", table_name="whatsapp_inbound_messages")
    op.drop_table("whatsapp_inbound_messages")

    op.drop_index("ix_wa_sessions_sender_mode", table_name="whatsapp_conversation_sessions")
    op.drop_table("whatsapp_conversation_sessions")

    op.drop_index(
        "ix_shipment_revisions_shipment_created", table_name="consignment_shipment_revisions"
    )
    op.drop_table("consignment_shipment_revisions")

    op.drop_index(
        "ix_consignment_shipment_items_shipment_id", table_name="consignment_shipment_items"
    )
    op.drop_table("consignment_shipment_items")

    op.drop_index("ix_consignment_shipments_supplier_status", table_name="consignment_shipments")
    op.drop_index("ix_consignment_shipments_store_status", table_name="consignment_shipments")
    op.drop_index("ix_consignment_shipments_status", table_name="consignment_shipments")
    op.drop_index("ix_consignment_shipments_is_demo", table_name="consignment_shipments")
    op.drop_index("ix_consignment_shipments_supplier_id", table_name="consignment_shipments")
    op.drop_index("ix_consignment_shipments_store_id", table_name="consignment_shipments")
    op.drop_table("consignment_shipments")

    op.drop_index(
        "ix_supplier_activation_invitations_store_status",
        table_name="supplier_activation_invitations",
    )
    op.drop_index(
        "ix_supplier_activation_invitations_supplier_status",
        table_name="supplier_activation_invitations",
    )
    op.drop_index(
        "ix_supplier_activation_invitations_status",
        table_name="supplier_activation_invitations",
    )
    op.drop_index(
        "ix_supplier_activation_invitations_invited_email",
        table_name="supplier_activation_invitations",
    )
    op.drop_index(
        "ix_supplier_activation_invitations_supplier_id",
        table_name="supplier_activation_invitations",
    )
    op.drop_index(
        "ix_supplier_activation_invitations_store_id",
        table_name="supplier_activation_invitations",
    )
    op.drop_table("supplier_activation_invitations")

    with op.batch_alter_table("suppliers") as batch_op:
        batch_op.drop_index("uq_suppliers_store_whatsapp_e164")
        batch_op.drop_constraint("fk_suppliers_whatsapp_verified_by_users", type_="foreignkey")
        batch_op.drop_index("ix_suppliers_whatsapp_phone_verified")
        batch_op.drop_index("ix_suppliers_whatsapp_phone_e164")
        batch_op.drop_column("whatsapp_verified_by")
        batch_op.drop_column("whatsapp_verified_at")
        batch_op.drop_column("whatsapp_phone_verified")
        batch_op.drop_column("whatsapp_phone_e164")
