"""Phase 5 suppliers, supplier QR identities, supplier-products, agreements, and receipts.

Revision ID: 20261204_0003
Revises: 20261204_0002
Create Date: 2026-12-04 23:12:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261204_0003"
down_revision: str | None = "20261204_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create suppliers, supplier_qr_identities, supplier_products, agreements, and receipts."""
    op.create_table(
        "suppliers",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("supplier_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("normalized_name", sa.String(length=200), nullable=False),
        sa.Column("contact_person", sa.String(length=200), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("business_location", sa.String(length=255), nullable=True),
        sa.Column(
            "cooperation_status",
            sa.String(length=32),
            server_default="active",
            nullable=False,
        ),
        sa.Column("qr_code_id", sa.String(length=128), nullable=True),
        sa.Column(
            "qr_is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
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
            "cooperation_status IN ('active', 'suspended', 'inactive')",
            name=op.f("ck_suppliers_valid_cooperation_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_suppliers_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_suppliers_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_suppliers_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_suppliers_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suppliers")),
        sa.UniqueConstraint(
            "store_id",
            "supplier_code",
            name="uq_suppliers_store_id_supplier_code",
        ),
    )
    op.create_index(
        op.f("ix_suppliers_cooperation_status"),
        "suppliers",
        ["cooperation_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_suppliers_normalized_name"),
        "suppliers",
        ["normalized_name"],
        unique=False,
    )
    op.create_index(op.f("ix_suppliers_qr_code_id"), "suppliers", ["qr_code_id"], unique=True)
    op.create_index(op.f("ix_suppliers_qr_is_active"), "suppliers", ["qr_is_active"], unique=False)
    op.create_index(op.f("ix_suppliers_store_id"), "suppliers", ["store_id"], unique=False)
    op.create_index(
        "ix_suppliers_store_id_status",
        "suppliers",
        ["store_id", "cooperation_status"],
        unique=False,
    )
    op.create_index(op.f("ix_suppliers_user_id"), "suppliers", ["user_id"], unique=True)

    op.create_table(
        "supplier_qr_identities",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("qr_code_id", sa.String(length=128), nullable=False),
        sa.Column(
            "payload_version",
            sa.String(length=16),
            server_default="V1",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(length=64), nullable=True),
        sa.Column("issued_by", sa.Uuid(), nullable=True),
        sa.Column("revoked_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["issued_by"],
            ["users.id"],
            name=op.f("fk_supplier_qr_identities_issued_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by"],
            ["users.id"],
            name=op.f("fk_supplier_qr_identities_revoked_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_supplier_qr_identities_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_supplier_qr_identities_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_qr_identities")),
    )
    op.create_index(
        op.f("ix_supplier_qr_identities_is_active"),
        "supplier_qr_identities",
        ["is_active"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_qr_identities_qr_code_id"),
        "supplier_qr_identities",
        ["qr_code_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_supplier_qr_identities_store_id"),
        "supplier_qr_identities",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_supplier_qr_identities_supplier_active",
        "supplier_qr_identities",
        ["supplier_id", "is_active"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_qr_identities_supplier_id"),
        "supplier_qr_identities",
        ["supplier_id"],
        unique=False,
    )

    op.create_table(
        "supplier_products",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column(
            "relationship_status",
            sa.String(length=32),
            server_default="active",
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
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
            "relationship_status IN ('active', 'inactive')",
            name=op.f("ck_supplier_products_valid_relationship_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_supplier_products_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_supplier_products_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_supplier_products_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_supplier_products_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_products")),
        sa.UniqueConstraint(
            "supplier_id",
            "product_id",
            name="uq_supplier_products_supplier_id_product_id",
        ),
    )
    op.create_index(
        op.f("ix_supplier_products_product_id"),
        "supplier_products",
        ["product_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_products_relationship_status"),
        "supplier_products",
        ["relationship_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_products_store_id"),
        "supplier_products",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_supplier_products_store_supplier_status",
        "supplier_products",
        ["store_id", "supplier_id", "relationship_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_products_supplier_id"),
        "supplier_products",
        ["supplier_id"],
        unique=False,
    )

    op.create_table(
        "consignment_agreements",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("agreement_number", sa.String(length=64), nullable=False),
        sa.Column("terms_summary", sa.String(length=1000), nullable=False),
        sa.Column(
            "terms_data",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="draft", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("terminated_by", sa.Uuid(), nullable=True),
        sa.Column("terminated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("termination_reason", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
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
            "status IN ('draft', 'pending_approval', 'active', 'suspended', 'expired', 'terminated')",
            name=op.f("ck_consignment_agreements_valid_agreement_status"),
        ),
        sa.CheckConstraint(
            "effective_until IS NULL OR effective_until >= effective_from",
            name=op.f("ck_consignment_agreements_valid_effective_dates"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"],
            ["users.id"],
            name=op.f("fk_consignment_agreements_approved_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_consignment_agreements_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_consignment_agreements_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_consignment_agreements_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["terminated_by"],
            ["users.id"],
            name=op.f("fk_consignment_agreements_terminated_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_consignment_agreements_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consignment_agreements")),
        sa.UniqueConstraint(
            "store_id",
            "agreement_number",
            name="uq_consignment_agreements_store_id_agreement_number",
        ),
    )
    op.create_index(
        op.f("ix_consignment_agreements_effective_from"),
        "consignment_agreements",
        ["effective_from"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_agreements_effective_until"),
        "consignment_agreements",
        ["effective_until"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_agreements_status"),
        "consignment_agreements",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_agreements_store_id"),
        "consignment_agreements",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_consignment_agreements_store_supplier_status",
        "consignment_agreements",
        ["store_id", "supplier_id", "status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_agreements_supplier_id"),
        "consignment_agreements",
        ["supplier_id"],
        unique=False,
    )

    op.create_table(
        "consignment_receipts",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("agreement_id", sa.Uuid(), nullable=False),
        sa.Column("receipt_number", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="draft", nullable=False),
        sa.Column(
            "inventory_posting_status",
            sa.String(length=32),
            server_default="not_applicable",
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=1000), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("confirmed_by", sa.Uuid(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.Uuid(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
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
            "status IN ('draft', 'confirmed', 'cancelled')",
            name=op.f("ck_consignment_receipts_valid_receipt_status"),
        ),
        sa.CheckConstraint(
            "inventory_posting_status IN ('not_applicable', 'pending_inventory', 'posted')",
            name=op.f("ck_consignment_receipts_valid_inventory_posting_status"),
        ),
        sa.ForeignKeyConstraint(
            ["agreement_id"],
            ["consignment_agreements.id"],
            name=op.f("fk_consignment_receipts_agreement_id_consignment_agreements"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by"],
            ["users.id"],
            name=op.f("fk_consignment_receipts_cancelled_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["users.id"],
            name=op.f("fk_consignment_receipts_confirmed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_consignment_receipts_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_consignment_receipts_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_consignment_receipts_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_consignment_receipts_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consignment_receipts")),
        sa.UniqueConstraint(
            "store_id",
            "receipt_number",
            name="uq_consignment_receipts_store_id_receipt_number",
        ),
    )
    op.create_index(
        op.f("ix_consignment_receipts_agreement_id"),
        "consignment_receipts",
        ["agreement_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipts_inventory_posting_status"),
        "consignment_receipts",
        ["inventory_posting_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipts_received_at"),
        "consignment_receipts",
        ["received_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipts_status"),
        "consignment_receipts",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipts_store_id"),
        "consignment_receipts",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_consignment_receipts_store_supplier_status",
        "consignment_receipts",
        ["store_id", "supplier_id", "status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipts_supplier_id"),
        "consignment_receipts",
        ["supplier_id"],
        unique=False,
    )

    op.create_table(
        "consignment_receipt_items",
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("product_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("unit_snapshot", sa.String(length=50), nullable=False),
        sa.Column("batch_reference", sa.String(length=100), nullable=True),
        sa.Column("expiration_date", sa.Date(), nullable=True),
        sa.Column("expiration_status", sa.String(length=32), nullable=False),
        sa.Column(
            "requires_expiry_inspection",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("inventory_batch_key", sa.String(length=128), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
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
            "quantity > 0",
            name=op.f("ck_consignment_receipt_items_positive_quantity"),
        ),
        sa.CheckConstraint(
            "expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')",
            name=op.f("ck_consignment_receipt_items_valid_expiration_status"),
        ),
        sa.CheckConstraint(
            "(expiration_status = 'known' AND expiration_date IS NOT NULL) "
            "OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') "
            "AND expiration_date IS NULL)",
            name=op.f("ck_consignment_receipt_items_expiration_date_matches_status"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_consignment_receipt_items_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["receipt_id"],
            ["consignment_receipts.id"],
            name=op.f("fk_consignment_receipt_items_receipt_id_consignment_receipts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consignment_receipt_items")),
        sa.UniqueConstraint(
            "receipt_id",
            "line_number",
            name="uq_receipt_items_receipt_id_line_number",
        ),
    )
    op.create_index(
        op.f("ix_consignment_receipt_items_batch_reference"),
        "consignment_receipt_items",
        ["batch_reference"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipt_items_expiration_date"),
        "consignment_receipt_items",
        ["expiration_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipt_items_expiration_status"),
        "consignment_receipt_items",
        ["expiration_status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipt_items_inventory_batch_key"),
        "consignment_receipt_items",
        ["inventory_batch_key"],
        unique=True,
    )
    op.create_index(
        op.f("ix_consignment_receipt_items_product_id"),
        "consignment_receipt_items",
        ["product_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_consignment_receipt_items_receipt_id"),
        "consignment_receipt_items",
        ["receipt_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop Phase 5 consignment receipt, agreement, supplier-product, QR, and supplier tables."""
    op.drop_index(
        op.f("ix_consignment_receipt_items_receipt_id"),
        table_name="consignment_receipt_items",
    )
    op.drop_index(
        op.f("ix_consignment_receipt_items_product_id"),
        table_name="consignment_receipt_items",
    )
    op.drop_index(
        op.f("ix_consignment_receipt_items_inventory_batch_key"),
        table_name="consignment_receipt_items",
    )
    op.drop_index(
        op.f("ix_consignment_receipt_items_expiration_status"),
        table_name="consignment_receipt_items",
    )
    op.drop_index(
        op.f("ix_consignment_receipt_items_expiration_date"),
        table_name="consignment_receipt_items",
    )
    op.drop_index(
        op.f("ix_consignment_receipt_items_batch_reference"),
        table_name="consignment_receipt_items",
    )
    op.drop_table("consignment_receipt_items")

    op.drop_index(
        op.f("ix_consignment_receipts_supplier_id"), table_name="consignment_receipts"
    )
    op.drop_index(
        "ix_consignment_receipts_store_supplier_status",
        table_name="consignment_receipts",
    )
    op.drop_index(op.f("ix_consignment_receipts_store_id"), table_name="consignment_receipts")
    op.drop_index(op.f("ix_consignment_receipts_status"), table_name="consignment_receipts")
    op.drop_index(
        op.f("ix_consignment_receipts_received_at"), table_name="consignment_receipts"
    )
    op.drop_index(
        op.f("ix_consignment_receipts_inventory_posting_status"),
        table_name="consignment_receipts",
    )
    op.drop_index(
        op.f("ix_consignment_receipts_agreement_id"), table_name="consignment_receipts"
    )
    op.drop_table("consignment_receipts")

    op.drop_index(
        op.f("ix_consignment_agreements_supplier_id"),
        table_name="consignment_agreements",
    )
    op.drop_index(
        "ix_consignment_agreements_store_supplier_status",
        table_name="consignment_agreements",
    )
    op.drop_index(
        op.f("ix_consignment_agreements_store_id"),
        table_name="consignment_agreements",
    )
    op.drop_index(
        op.f("ix_consignment_agreements_status"),
        table_name="consignment_agreements",
    )
    op.drop_index(
        op.f("ix_consignment_agreements_effective_until"),
        table_name="consignment_agreements",
    )
    op.drop_index(
        op.f("ix_consignment_agreements_effective_from"),
        table_name="consignment_agreements",
    )
    op.drop_table("consignment_agreements")

    op.drop_index(op.f("ix_supplier_products_supplier_id"), table_name="supplier_products")
    op.drop_index(
        "ix_supplier_products_store_supplier_status",
        table_name="supplier_products",
    )
    op.drop_index(op.f("ix_supplier_products_store_id"), table_name="supplier_products")
    op.drop_index(
        op.f("ix_supplier_products_relationship_status"), table_name="supplier_products"
    )
    op.drop_index(op.f("ix_supplier_products_product_id"), table_name="supplier_products")
    op.drop_table("supplier_products")

    op.drop_index(
        op.f("ix_supplier_qr_identities_supplier_id"),
        table_name="supplier_qr_identities",
    )
    op.drop_index(
        "ix_supplier_qr_identities_supplier_active",
        table_name="supplier_qr_identities",
    )
    op.drop_index(
        op.f("ix_supplier_qr_identities_store_id"),
        table_name="supplier_qr_identities",
    )
    op.drop_index(
        op.f("ix_supplier_qr_identities_qr_code_id"),
        table_name="supplier_qr_identities",
    )
    op.drop_index(
        op.f("ix_supplier_qr_identities_is_active"),
        table_name="supplier_qr_identities",
    )
    op.drop_table("supplier_qr_identities")

    op.drop_index(op.f("ix_suppliers_user_id"), table_name="suppliers")
    op.drop_index("ix_suppliers_store_id_status", table_name="suppliers")
    op.drop_index(op.f("ix_suppliers_store_id"), table_name="suppliers")
    op.drop_index(op.f("ix_suppliers_qr_is_active"), table_name="suppliers")
    op.drop_index(op.f("ix_suppliers_qr_code_id"), table_name="suppliers")
    op.drop_index(op.f("ix_suppliers_normalized_name"), table_name="suppliers")
    op.drop_index(op.f("ix_suppliers_cooperation_status"), table_name="suppliers")
    op.drop_table("suppliers")
