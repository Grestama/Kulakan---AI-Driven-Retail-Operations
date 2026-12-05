"""Phase 9 Midtrans QRIS payments, attempts, webhooks, history, and stock reservations.

Revision ID: 20261205_0007
Revises: 20261205_0006
Create Date: 2026-12-05 09:15:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261205_0007"
down_revision: str | None = "20261205_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Phase 9 payment, webhook inbox, status audit, and stock reservation tables."""
    op.create_table(
        "payments",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("payment_method", sa.String(length=32), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="IDR", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="pending", nullable=False),
        sa.Column(
            "reconciliation_status",
            sa.String(length=48),
            server_default="none",
            nullable=False,
        ),
        sa.Column("active_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("gateway_order_id", sa.String(length=64), nullable=True),
        sa.Column("gateway_transaction_id", sa.String(length=128), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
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
            "status IN ('pending', 'reconciliation_required', 'paid', "
            "'failed', 'expired', 'cancelled')",
            name=op.f("ck_payments_valid_status"),
        ),
        sa.CheckConstraint(
            "reconciliation_status IN ('none', 'reconciliation_required', "
            "'reconciled', 'manual_stock_reconciliation_required')",
            name=op.f("ck_payments_valid_reconciliation_status"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payments_positive_amount")),
        sa.CheckConstraint(
            "status != 'paid' OR paid_at IS NOT NULL",
            name=op.f("ck_payments_paid_requires_paid_at"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_payments_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["sale_id"],
            ["sales.id"],
            name=op.f("fk_payments_sale_id_sales"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_payments_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
    )
    op.create_index(op.f("ix_payments_active_attempt_id"), "payments", ["active_attempt_id"])
    op.create_index(op.f("ix_payments_gateway_order_id"), "payments", ["gateway_order_id"])
    op.create_index(
        op.f("ix_payments_gateway_transaction_id"),
        "payments",
        ["gateway_transaction_id"],
    )
    op.create_index(
        op.f("ix_payments_reconciliation_status"),
        "payments",
        ["reconciliation_status"],
    )
    op.create_index(op.f("ix_payments_sale_id"), "payments", ["sale_id"], unique=True)
    op.create_index(op.f("ix_payments_status"), "payments", ["status"])
    op.create_index(op.f("ix_payments_store_id"), "payments", ["store_id"])
    op.create_index(
        "ix_payments_store_status_created",
        "payments",
        ["store_id", "status", "created_at"],
    )
    op.create_index(
        "ix_payments_store_reconciliation",
        "payments",
        ["store_id", "reconciliation_status"],
    )

    op.create_table(
        "payment_attempts",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("payment_method", sa.String(length=32), nullable=False),
        sa.Column("acquirer", sa.String(length=64), nullable=True),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="IDR", nullable=False),
        sa.Column("gateway_order_id", sa.String(length=64), nullable=False),
        sa.Column("gateway_transaction_id", sa.String(length=128), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="initiating", nullable=False),
        sa.Column("gateway_transaction_status", sa.String(length=32), nullable=True),
        sa.Column("fraud_status", sa.String(length=32), nullable=True),
        sa.Column("qr_string", sa.Text(), nullable=True),
        sa.Column("qr_code_url", sa.String(length=1000), nullable=True),
        sa.Column("qris_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("gateway_status_code", sa.String(length=16), nullable=True),
        sa.Column("gateway_status_message", sa.String(length=500), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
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
            "attempt_number >= 1",
            name=op.f("ck_payment_attempts_positive_attempt_number"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payment_attempts_positive_amount")),
        sa.CheckConstraint(
            "status IN ('initiating', 'pending', 'reconciliation_required', "
            "'paid', 'failed', 'expired', 'cancelled')",
            name=op.f("ck_payment_attempts_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_payment_attempts_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_payment_attempts_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sale_id"],
            ["sales.id"],
            name=op.f("fk_payment_attempts_sale_id_sales"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_payment_attempts_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_attempts")),
        sa.UniqueConstraint(
            "payment_id",
            "attempt_number",
            name="uq_payment_attempts_payment_id_attempt_number",
        ),
        sa.UniqueConstraint(
            "store_id",
            "idempotency_key",
            name="uq_payment_attempts_store_id_idempotency_key",
        ),
    )
    op.create_index(
        op.f("ix_payment_attempts_gateway_order_id"),
        "payment_attempts",
        ["gateway_order_id"],
        unique=True,
    )
    op.create_index(op.f("ix_payment_attempts_payment_id"), "payment_attempts", ["payment_id"])
    op.create_index(op.f("ix_payment_attempts_sale_id"), "payment_attempts", ["sale_id"])
    op.create_index(op.f("ix_payment_attempts_status"), "payment_attempts", ["status"])
    op.create_index(op.f("ix_payment_attempts_store_id"), "payment_attempts", ["store_id"])
    op.create_index(
        "ix_payment_attempts_store_status",
        "payment_attempts",
        ["store_id", "status", "created_at"],
    )
    op.create_index(
        "uq_payment_attempts_gateway_transaction_id",
        "payment_attempts",
        ["gateway_transaction_id"],
        unique=True,
        postgresql_where=sa.text("gateway_transaction_id IS NOT NULL"),
        sqlite_where=sa.text("gateway_transaction_id IS NOT NULL"),
    )
    op.create_index(
        "uq_payment_attempts_one_active_per_payment",
        "payment_attempts",
        ["payment_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('initiating', 'pending', 'reconciliation_required')"),
        sqlite_where=sa.text("status IN ('initiating', 'pending', 'reconciliation_required')"),
    )

    op.create_table(
        "payment_notification_events",
        sa.Column("store_id", sa.Uuid(), nullable=True),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("payment_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("event_dedup_key", sa.String(length=255), nullable=False),
        sa.Column("gateway_order_id", sa.String(length=64), nullable=False),
        sa.Column("gateway_transaction_id", sa.String(length=128), nullable=True),
        sa.Column("notification_type", sa.String(length=64), nullable=False),
        sa.Column("gateway_transaction_status", sa.String(length=32), nullable=True),
        sa.Column("gateway_status_code", sa.String(length=16), nullable=True),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column(
            "processing_status",
            sa.String(length=32),
            server_default="received",
            nullable=False,
        ),
        sa.Column("processing_note", sa.String(length=500), nullable=True),
        sa.Column("minimal_payload_json", sa.JSON(), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "verification_status IN ('verified', 'rejected_invalid_signature', "
            "'rejected_mismatch')",
            name=op.f("ck_payment_notification_events_valid_verification_status"),
        ),
        sa.CheckConstraint(
            "processing_status IN ('received', 'processed', 'ignored_duplicate', "
            "'ignored_out_of_order', 'failed')",
            name=op.f("ck_payment_notification_events_valid_processing_status"),
        ),
        sa.ForeignKeyConstraint(
            ["payment_attempt_id"],
            ["payment_attempts.id"],
            name=op.f("fk_payment_notification_events_payment_attempt_id_payment_attempts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_payment_notification_events_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_payment_notification_events_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_notification_events")),
    )
    op.create_index(
        op.f("ix_payment_notification_events_event_dedup_key"),
        "payment_notification_events",
        ["event_dedup_key"],
        unique=True,
    )
    op.create_index(
        op.f("ix_payment_notification_events_gateway_order_id"),
        "payment_notification_events",
        ["gateway_order_id"],
    )
    op.create_index(
        op.f("ix_payment_notification_events_gateway_transaction_id"),
        "payment_notification_events",
        ["gateway_transaction_id"],
    )
    op.create_index(
        op.f("ix_payment_notification_events_payment_attempt_id"),
        "payment_notification_events",
        ["payment_attempt_id"],
    )
    op.create_index(
        op.f("ix_payment_notification_events_payment_id"),
        "payment_notification_events",
        ["payment_id"],
    )
    op.create_index(
        op.f("ix_payment_notification_events_processing_status"),
        "payment_notification_events",
        ["processing_status"],
    )
    op.create_index(
        op.f("ix_payment_notification_events_received_at"),
        "payment_notification_events",
        ["received_at"],
    )
    op.create_index(
        op.f("ix_payment_notification_events_store_id"),
        "payment_notification_events",
        ["store_id"],
    )
    op.create_index(
        op.f("ix_payment_notification_events_verification_status"),
        "payment_notification_events",
        ["verification_status"],
    )
    op.create_index(
        "ix_payment_notifications_order_received",
        "payment_notification_events",
        ["gateway_order_id", "received_at"],
    )

    op.create_table(
        "payment_status_histories",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("payment_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("gateway_transaction_status", sa.String(length=32), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name=op.f("fk_payment_status_histories_actor_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["payment_attempt_id"],
            ["payment_attempts.id"],
            name=op.f("fk_payment_status_histories_payment_attempt_id_payment_attempts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_payment_status_histories_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_payment_status_histories_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_status_histories")),
    )
    op.create_index(
        op.f("ix_payment_status_histories_created_at"),
        "payment_status_histories",
        ["created_at"],
    )
    op.create_index(
        op.f("ix_payment_status_histories_payment_attempt_id"),
        "payment_status_histories",
        ["payment_attempt_id"],
    )
    op.create_index(
        op.f("ix_payment_status_histories_payment_id"),
        "payment_status_histories",
        ["payment_id"],
    )
    op.create_index(
        op.f("ix_payment_status_histories_store_id"),
        "payment_status_histories",
        ["store_id"],
    )
    op.create_index(
        "ix_payment_status_histories_payment_created",
        "payment_status_histories",
        ["payment_id", "created_at"],
    )

    op.create_table(
        "stock_reservations",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("sale_item_id", sa.Uuid(), nullable=False),
        sa.Column("payment_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("reserved_quantity", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("release_reason", sa.String(length=255), nullable=True),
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
            "reserved_quantity > 0",
            name=op.f("ck_stock_reservations_positive_reserved_quantity"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'consumed', 'released')",
            name=op.f("ck_stock_reservations_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["inventory_batches.id"],
            name=op.f("fk_stock_reservations_batch_id_inventory_batches"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_attempt_id"],
            ["payment_attempts.id"],
            name=op.f("fk_stock_reservations_payment_attempt_id_payment_attempts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stock_reservations_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sale_id"],
            ["sales.id"],
            name=op.f("fk_stock_reservations_sale_id_sales"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sale_item_id"],
            ["sale_items.id"],
            name=op.f("fk_stock_reservations_sale_item_id_sale_items"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stock_reservations_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_reservations")),
        sa.UniqueConstraint(
            "payment_attempt_id",
            "sale_item_id",
            "batch_id",
            name="uq_stock_reservations_attempt_item_batch",
        ),
    )
    op.create_index(op.f("ix_stock_reservations_batch_id"), "stock_reservations", ["batch_id"])
    op.create_index(
        op.f("ix_stock_reservations_payment_attempt_id"),
        "stock_reservations",
        ["payment_attempt_id"],
    )
    op.create_index(op.f("ix_stock_reservations_product_id"), "stock_reservations", ["product_id"])
    op.create_index(op.f("ix_stock_reservations_sale_id"), "stock_reservations", ["sale_id"])
    op.create_index(
        op.f("ix_stock_reservations_sale_item_id"),
        "stock_reservations",
        ["sale_item_id"],
    )
    op.create_index(op.f("ix_stock_reservations_status"), "stock_reservations", ["status"])
    op.create_index(op.f("ix_stock_reservations_store_id"), "stock_reservations", ["store_id"])
    op.create_index(
        "ix_stock_reservations_store_product_status",
        "stock_reservations",
        ["store_id", "product_id", "status"],
    )
    op.create_index(
        "ix_stock_reservations_batch_status",
        "stock_reservations",
        ["batch_id", "status"],
    )
    op.create_index(
        "ix_stock_reservations_attempt_status",
        "stock_reservations",
        ["payment_attempt_id", "status"],
    )


def downgrade() -> None:
    """Drop Phase 9 payment and stock reservation tables cleanly back to Phase 8 schema."""
    op.drop_index("ix_stock_reservations_attempt_status", table_name="stock_reservations")
    op.drop_index("ix_stock_reservations_batch_status", table_name="stock_reservations")
    op.drop_index("ix_stock_reservations_store_product_status", table_name="stock_reservations")
    op.drop_index(op.f("ix_stock_reservations_store_id"), table_name="stock_reservations")
    op.drop_index(op.f("ix_stock_reservations_status"), table_name="stock_reservations")
    op.drop_index(op.f("ix_stock_reservations_sale_item_id"), table_name="stock_reservations")
    op.drop_index(op.f("ix_stock_reservations_sale_id"), table_name="stock_reservations")
    op.drop_index(op.f("ix_stock_reservations_product_id"), table_name="stock_reservations")
    op.drop_index(
        op.f("ix_stock_reservations_payment_attempt_id"),
        table_name="stock_reservations",
    )
    op.drop_index(op.f("ix_stock_reservations_batch_id"), table_name="stock_reservations")
    op.drop_table("stock_reservations")

    op.drop_index(
        "ix_payment_status_histories_payment_created",
        table_name="payment_status_histories",
    )
    op.drop_index(
        op.f("ix_payment_status_histories_store_id"),
        table_name="payment_status_histories",
    )
    op.drop_index(
        op.f("ix_payment_status_histories_payment_id"),
        table_name="payment_status_histories",
    )
    op.drop_index(
        op.f("ix_payment_status_histories_payment_attempt_id"),
        table_name="payment_status_histories",
    )
    op.drop_index(
        op.f("ix_payment_status_histories_created_at"),
        table_name="payment_status_histories",
    )
    op.drop_table("payment_status_histories")

    op.drop_index(
        "ix_payment_notifications_order_received",
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_verification_status"),
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_store_id"),
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_received_at"),
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_processing_status"),
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_payment_id"),
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_payment_attempt_id"),
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_gateway_transaction_id"),
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_gateway_order_id"),
        table_name="payment_notification_events",
    )
    op.drop_index(
        op.f("ix_payment_notification_events_event_dedup_key"),
        table_name="payment_notification_events",
    )
    op.drop_table("payment_notification_events")

    op.drop_index("uq_payment_attempts_one_active_per_payment", table_name="payment_attempts")
    op.drop_index("uq_payment_attempts_gateway_transaction_id", table_name="payment_attempts")
    op.drop_index("ix_payment_attempts_store_status", table_name="payment_attempts")
    op.drop_index(op.f("ix_payment_attempts_store_id"), table_name="payment_attempts")
    op.drop_index(op.f("ix_payment_attempts_status"), table_name="payment_attempts")
    op.drop_index(op.f("ix_payment_attempts_sale_id"), table_name="payment_attempts")
    op.drop_index(op.f("ix_payment_attempts_payment_id"), table_name="payment_attempts")
    op.drop_index(op.f("ix_payment_attempts_gateway_order_id"), table_name="payment_attempts")
    op.drop_table("payment_attempts")

    op.drop_index("ix_payments_store_reconciliation", table_name="payments")
    op.drop_index("ix_payments_store_status_created", table_name="payments")
    op.drop_index(op.f("ix_payments_store_id"), table_name="payments")
    op.drop_index(op.f("ix_payments_status"), table_name="payments")
    op.drop_index(op.f("ix_payments_sale_id"), table_name="payments")
    op.drop_index(op.f("ix_payments_reconciliation_status"), table_name="payments")
    op.drop_index(op.f("ix_payments_gateway_transaction_id"), table_name="payments")
    op.drop_index(op.f("ix_payments_gateway_order_id"), table_name="payments")
    op.drop_index(op.f("ix_payments_active_attempt_id"), table_name="payments")
    op.drop_table("payments")
