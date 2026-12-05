"""Phase 11 Financial Reporting, Operational Expenses & Supplier Settlement ORM models."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.consignment_agreement import ConsignmentAgreement
    from app.db.models.inventory_batch import InventoryBatch
    from app.db.models.ocr_document import OCRDocument
    from app.db.models.product import Product
    from app.db.models.sale import Sale
    from app.db.models.store import Store
    from app.db.models.supplier import Supplier


class Expense(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Store operational expense record supporting manual entry and verified OCR handoff."""

    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="positive_amount"),
        CheckConstraint(
            "category IN ('utilities', 'packaging', 'supplies', 'rent', 'transport', "
            "'labor', 'maintenance', 'marketing', 'store_purchase', 'other')",
            name="valid_category",
        ),
        CheckConstraint(
            "payment_method IN ('cash', 'bank_transfer', 'qris', 'e_wallet', 'other')",
            name="valid_payment_method",
        ),
        CheckConstraint(
            "status IN ('recorded', 'voided')",
            name="valid_status",
        ),
        CheckConstraint(
            "status != 'voided' OR voided_at IS NOT NULL",
            name="voided_requires_voided_at",
        ),
        UniqueConstraint(
            "store_id",
            "expense_number",
            name="uq_expenses_store_id_expense_number",
        ),
        Index(
            "uq_expenses_ocr_document_id",
            "ocr_document_id",
            unique=True,
            postgresql_where=text("ocr_document_id IS NOT NULL"),
            sqlite_where=text("ocr_document_id IS NOT NULL"),
        ),
        Index(
            "uq_expenses_store_idempotency_key",
            "store_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_expenses_store_date_status", "store_id", "expense_date", "status"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    expense_number: Mapped[str] = mapped_column(String(64), nullable=False)
    expense_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    vendor_name: Mapped[str | None] = mapped_column(String(200), nullable=True, default=None)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="IDR",
        server_default="IDR",
    )
    payment_method: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="cash",
        server_default="cash",
    )
    reference_number: Mapped[str | None] = mapped_column(String(100), nullable=True, default=None)
    ocr_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ocr_documents.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="recorded",
        server_default="recorded",
        index=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    voided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    void_reason: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    store: Mapped["Store"] = relationship()
    ocr_document: Mapped["OCRDocument | None"] = relationship()


class FinancialReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Operational period financial report with immutable snapshot & auditable approval chain."""

    __tablename__ = "financial_reports"
    __table_args__ = (
        CheckConstraint(
            "report_type IN ('daily', 'weekly', 'monthly', 'custom')",
            name="valid_report_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'superseded')",
            name="valid_status",
        ),
        CheckConstraint(
            "cogs_completeness_status IN ('complete', 'incomplete_missing_unit_cost', "
            "'not_applicable')",
            name="valid_cogs_completeness",
        ),
        CheckConstraint("period_end >= period_start", name="valid_period_range"),
        CheckConstraint("version >= 1", name="positive_version"),
        CheckConstraint("verified_transaction_count >= 0", name="non_negative_tx_count"),
        CheckConstraint(
            "excluded_unverified_transaction_count >= 0",
            name="non_negative_excluded_tx_count",
        ),
        CheckConstraint("total_units_sold >= 0", name="non_negative_units_sold"),
        CheckConstraint("missing_cost_units_count >= 0", name="non_negative_missing_cost_units"),
        CheckConstraint(
            "status != 'approved' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name="approved_requires_approver_and_timestamp",
        ),
        UniqueConstraint(
            "store_id",
            "report_number",
            name="uq_financial_reports_store_id_report_number",
        ),
        Index(
            "uq_financial_reports_one_approved_per_period",
            "store_id",
            "report_type",
            "period_start",
            "period_end",
            unique=True,
            postgresql_where=text("status = 'approved'"),
            sqlite_where=text("status = 'approved'"),
        ),
        Index(
            "uq_financial_reports_store_idempotency_key",
            "store_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "ix_financial_reports_store_period_status",
            "store_id",
            "period_start",
            "period_end",
            "status",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    report_number: Mapped[str] = mapped_column(String(64), nullable=False)
    report_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    period_end: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Jakarta",
        server_default="Asia/Jakarta",
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="IDR",
        server_default="IDR",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    parent_report_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financial_reports.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    revision_reason: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    # Core deterministic period aggregates (fixed-point Numeric(14, 2) — never float)
    verified_transaction_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    excluded_unverified_transaction_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    total_units_sold: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    gross_sales: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    discount_total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    returns_adjustment_total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    net_sales: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    cash_payments_received: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    digital_payments_received: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    total_payments_received: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    store_owned_net_sales: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    consignment_net_sales: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    store_owned_cogs: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    supplier_entitlement_total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    store_consignment_commission: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    gross_profit: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    total_operating_expenses: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    estimated_net_profit: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    cogs_completeness_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="not_applicable",
        server_default="not_applicable",
    )
    missing_cost_units_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    has_unresolved_issues: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    data_quality_warnings_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    report_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    prepared_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    prepared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    approval_note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    superseded_by_report_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
        default=None,
    )
    superseded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    store: Mapped["Store"] = relationship()
    settlement_statements: Mapped[list["SupplierSettlementStatement"]] = relationship(
        back_populates="financial_report",
        cascade="all, delete-orphan",
        order_by="SupplierSettlementStatement.statement_number.asc()",
    )
    revisions: Mapped[list["FinancialReportRevision"]] = relationship(
        back_populates="financial_report",
        cascade="all, delete-orphan",
        order_by="FinancialReportRevision.created_at.asc()",
    )


class SupplierSettlementStatement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-supplier consignment reconciliation statement (PRD SettlementStatement)."""

    __tablename__ = "supplier_settlement_statements"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'ready_for_settlement', 'settled', 'disputed', 'superseded')",
            name="valid_status",
        ),
        CheckConstraint(
            "settlement_method IS NULL OR settlement_method IN "
            "('cash', 'bank_transfer_manual', 'other')",
            name="valid_settlement_method",
        ),
        CheckConstraint("period_end >= period_start", name="valid_period_range"),
        CheckConstraint(
            "status != 'settled' OR (settled_by IS NOT NULL AND settled_at IS NOT NULL)",
            name="settled_requires_actor_and_timestamp",
        ),
        UniqueConstraint(
            "store_id",
            "statement_number",
            name="uq_supplier_settlement_store_statement_number",
        ),
        UniqueConstraint(
            "financial_report_id",
            "supplier_id",
            name="uq_supplier_settlement_report_supplier",
        ),
        Index(
            "ix_supplier_settlement_store_supplier_period",
            "store_id",
            "supplier_id",
            "period_start",
            "period_end",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    financial_report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financial_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    statement_number: Mapped[str] = mapped_column(String(64), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="IDR",
        server_default="IDR",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )
    consignment_units_sold: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    consignment_units_returned: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    consignment_units_damaged: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    gross_consignment_sales: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    discount_adjustment: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    return_damage_adjustment: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    net_consignment_sales: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    supplier_entitlement_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    store_commission_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    has_unresolved_terms: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    unresolved_issues_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    agreement_snapshots_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    settled_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    settlement_method: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    settlement_reference: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        default=None,
    )
    settlement_note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    financial_report: Mapped["FinancialReport"] = relationship(
        back_populates="settlement_statements"
    )
    supplier: Mapped["Supplier"] = relationship()
    lines: Mapped[list["SupplierSettlementLine"]] = relationship(
        back_populates="statement",
        cascade="all, delete-orphan",
        order_by="SupplierSettlementLine.created_at.asc()",
    )


class SupplierSettlementLine(UUIDPrimaryKeyMixin, Base):
    """Line-level transaction and batch provenance behind a SupplierSettlementStatement."""

    __tablename__ = "supplier_settlement_lines"
    __table_args__ = (
        CheckConstraint(
            "line_type IN ('sale', 'damage_adjustment', 'return_adjustment', 'unresolved')",
            name="valid_line_type",
        ),
        Index("ix_supplier_settlement_lines_statement", "statement_id"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    statement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("supplier_settlement_statements.id", ondelete="CASCADE"),
        nullable=False,
    )
    sale_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
        index=True,
    )
    sale_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_items.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    stock_movement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    agreement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consignment_agreements.id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    agreement_version: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    line_type: Mapped[str] = mapped_column(String(24), nullable=False)
    product_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_sale_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    sharing_scheme: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    supplier_rate_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 3),
        nullable=True,
        default=None,
    )
    store_rate_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 3),
        nullable=True,
        default=None,
    )
    supplier_share_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    store_commission_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    statement: Mapped["SupplierSettlementStatement"] = relationship(back_populates="lines")
    sale: Mapped["Sale | None"] = relationship()
    batch: Mapped["InventoryBatch | None"] = relationship()
    product: Mapped["Product"] = relationship()
    agreement: Mapped["ConsignmentAgreement | None"] = relationship()


class FinancialReportRevision(UUIDPrimaryKeyMixin, Base):
    """Append-only audit trail recording report preparation, approvals, revisions & settlements."""

    __tablename__ = "financial_report_revisions"
    __table_args__ = (
        Index("ix_financial_report_revisions_report_created", "financial_report_id", "created_at"),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    financial_report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financial_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    new_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    changed_data_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    financial_report: Mapped["FinancialReport"] = relationship(back_populates="revisions")
