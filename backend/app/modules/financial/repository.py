"""SQLAlchemy repository for Phase 11 Expenses, Financial Reports & Supplier Settlements."""

import uuid
from datetime import date, datetime

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import get_cached_store
from app.db.models.consignment_receipt import ConsignmentReceipt
from app.db.models.financial import (
    Expense,
    FinancialReport,
    FinancialReportRevision,
    SupplierSettlementStatement,
)
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.payment import Payment
from app.db.models.sale import Sale
from app.db.models.stock_movement import StockMovement
from app.db.models.store import Store
from app.modules.financial.enums import (
    ExpenseCategory,
    ExpenseStatus,
    FinancialReportStatus,
    FinancialReportType,
    SettlementStatus,
)


class FinancialRepository:
    """Data access layer for expenses, financial reports, settlements, and source aggregates."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @property
    def is_postgresql(self) -> bool:
        bind = self._session.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def get_store(self, store_id: uuid.UUID) -> Store | None:
        return get_cached_store(self._session, store_id)

    # ---- Expenses ----

    def get_expense_by_id(
        self,
        expense_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Expense | None:
        stmt = select(Expense).where(Expense.id == expense_id)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self._session.scalars(stmt).first()

    def get_expense_by_idempotency_key(
        self,
        store_id: uuid.UUID,
        idempotency_key: str,
    ) -> Expense | None:
        stmt = select(Expense).where(
            Expense.store_id == store_id,
            Expense.idempotency_key == idempotency_key,
        )
        return self._session.scalars(stmt).first()

    def get_expense_by_ocr_document_id(self, ocr_document_id: uuid.UUID) -> Expense | None:
        stmt = select(Expense).where(Expense.ocr_document_id == ocr_document_id)
        return self._session.scalars(stmt).first()

    def list_expenses(
        self,
        *,
        store_id: uuid.UUID,
        period_start: date | None = None,
        period_end: date | None = None,
        category: ExpenseCategory | None = None,
        status: ExpenseStatus | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[Expense], int]:
        filters = [Expense.store_id == store_id]
        if period_start is not None:
            filters.append(Expense.expense_date >= period_start)
        if period_end is not None:
            filters.append(Expense.expense_date <= period_end)
        if category is not None:
            filters.append(Expense.category == category.value)
        if status is not None:
            filters.append(Expense.status == status.value)

        total = int(
            self._session.scalar(select(func.count()).select_from(Expense).where(*filters)) or 0
        )
        stmt = (
            select(Expense)
            .where(*filters)
            .order_by(Expense.expense_date.desc(), Expense.created_at.desc(), Expense.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self._session.scalars(stmt).all()), total

    def list_recorded_expenses_in_period(
        self,
        *,
        store_id: uuid.UUID,
        period_start: date,
        period_end: date,
    ) -> list[Expense]:
        stmt = (
            select(Expense)
            .where(
                Expense.store_id == store_id,
                Expense.status == ExpenseStatus.RECORDED.value,
                Expense.expense_date >= period_start,
                Expense.expense_date <= period_end,
            )
            .order_by(Expense.expense_date.asc(), Expense.created_at.asc(), Expense.id.asc())
        )
        return list(self._session.scalars(stmt).all())

    # ---- Source Transactional Queries for Financial Calculation ----

    def list_sales_in_utc_window(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
    ) -> list[Sale]:
        """Fetch all non-draft sales in a UTC timestamp window with SaleItems eagerly loaded."""
        stmt = (
            select(Sale)
            .options(selectinload(Sale.items))
            .where(
                Sale.store_id == store_id,
                Sale.status != "draft",
                Sale.transaction_date >= start_utc,
                Sale.transaction_date < end_utc,
            )
            .order_by(Sale.transaction_date.asc(), Sale.id.asc())
        )
        return list(self._session.scalars(stmt).all())

    def list_paid_sales_by_paid_at_window(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
    ) -> list[Sale]:
        """Fetch paid sales whose verified payment timestamp falls within the reporting window."""
        stmt = (
            select(Sale)
            .options(selectinload(Sale.items))
            .where(
                Sale.store_id == store_id,
                Sale.status == "paid",
                Sale.paid_at.is_not(None),
                Sale.paid_at >= start_utc,
                Sale.paid_at < end_utc,
            )
            .order_by(Sale.paid_at.asc(), Sale.id.asc())
        )
        return list(self._session.scalars(stmt).all())

    def get_payments_by_sale_ids(self, sale_ids: list[uuid.UUID]) -> dict[uuid.UUID, Payment]:
        if not sale_ids:
            return {}
        stmt = select(Payment).where(Payment.sale_id.in_(sale_ids))
        return {p.sale_id: p for p in self._session.scalars(stmt).all()}

    def list_sale_deduction_movements(
        self,
        *,
        store_id: uuid.UUID,
        sale_ids: list[uuid.UUID],
    ) -> list[StockMovement]:
        """Fetch FEFO sale_deduction movements with Batch -> Receipt -> Agreement eager loaded."""
        if not sale_ids:
            return []
        str_ids = [str(sid) for sid in sale_ids]
        stmt = (
            select(StockMovement)
            .options(
                selectinload(StockMovement.batch)
                .selectinload(InventoryBatch.consignment_receipt)
                .selectinload(ConsignmentReceipt.agreement),
                selectinload(StockMovement.batch).selectinload(InventoryBatch.supplier),
                selectinload(StockMovement.product),
            )
            .where(
                StockMovement.store_id == store_id,
                StockMovement.movement_type == "sale_deduction",
                StockMovement.reference_type == "sale",
                StockMovement.reference_id.in_(str_ids),
            )
            .order_by(StockMovement.created_at.asc(), StockMovement.id.asc())
        )
        return list(self._session.scalars(stmt).all())

    def list_period_adjustment_movements(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
    ) -> list[StockMovement]:
        """Fetch damaged, supplier_return, customer_return & expired movements in period."""
        stmt = (
            select(StockMovement)
            .options(
                selectinload(StockMovement.batch)
                .selectinload(InventoryBatch.consignment_receipt)
                .selectinload(ConsignmentReceipt.agreement),
                selectinload(StockMovement.batch).selectinload(InventoryBatch.supplier),
                selectinload(StockMovement.product),
            )
            .where(
                StockMovement.store_id == store_id,
                StockMovement.movement_type.in_(
                    ["damaged", "supplier_return", "customer_return", "expired"]
                ),
                StockMovement.created_at >= start_utc,
                StockMovement.created_at < end_utc,
            )
            .order_by(StockMovement.created_at.asc(), StockMovement.id.asc())
        )
        return list(self._session.scalars(stmt).all())

    def list_non_paid_sales_in_utc_window(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
    ) -> list[tuple[uuid.UUID, str | None]]:
        """Return lightweight (id, transaction_number) tuples for non-draft, non-paid sales."""
        stmt = (
            select(Sale.id, Sale.transaction_number)
            .where(
                Sale.store_id == store_id,
                Sale.status.not_in(["draft", "paid"]),
                Sale.transaction_date >= start_utc,
                Sale.transaction_date < end_utc,
            )
            .order_by(Sale.transaction_date.asc(), Sale.id.asc())
        )
        return [(row[0], row[1]) for row in self._session.execute(stmt).all()]

    def list_active_store_batches(self, store_id: uuid.UUID) -> list[InventoryBatch]:
        stmt = (
            select(InventoryBatch)
            .where(
                InventoryBatch.store_id == store_id,
                InventoryBatch.remaining_quantity > 0,
            )
            .order_by(InventoryBatch.expiry_date.asc(), InventoryBatch.received_at.asc())
        )
        return list(self._session.scalars(stmt).all())

    def aggregate_active_store_batches_snapshot(
        self,
        *,
        store_id: uuid.UUID,
        period_end: date,
        expiry_cutoff: date,
    ) -> tuple[int, int, int, int]:
        """Compute (batch_count, remaining_units, near_expiry_count, expired_count) in 1 SQL."""
        is_near = (
            InventoryBatch.expiry_date.is_not(None)
            & (InventoryBatch.expiry_date >= period_end)
            & (InventoryBatch.expiry_date <= expiry_cutoff)
        )
        is_expired = InventoryBatch.expiry_date.is_not(None) & (
            InventoryBatch.expiry_date < period_end
        )
        stmt = select(
            func.count(InventoryBatch.id),
            func.coalesce(func.sum(InventoryBatch.remaining_quantity), 0),
            func.coalesce(func.sum(case((is_near, 1), else_=0)), 0),
            func.coalesce(func.sum(case((is_expired, 1), else_=0)), 0),
        ).where(
            InventoryBatch.store_id == store_id,
            InventoryBatch.remaining_quantity > 0,
        )
        row = self._session.execute(stmt).one()
        return int(row[0] or 0), int(row[1] or 0), int(row[2] or 0), int(row[3] or 0)

    # ---- Financial Reports ----

    def get_report_by_id(
        self,
        report_id: uuid.UUID,
        *,
        include_children: bool = False,
        for_update: bool = False,
    ) -> FinancialReport | None:
        stmt = select(FinancialReport).where(FinancialReport.id == report_id)
        if include_children:
            stmt = stmt.options(
                selectinload(FinancialReport.settlement_statements).selectinload(
                    SupplierSettlementStatement.lines
                ),
                selectinload(FinancialReport.settlement_statements).selectinload(
                    SupplierSettlementStatement.supplier
                ),
                selectinload(FinancialReport.revisions),
            ).execution_options(populate_existing=True)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self._session.scalars(stmt).first()

    def get_report_by_idempotency_key(
        self,
        store_id: uuid.UUID,
        idempotency_key: str,
    ) -> FinancialReport | None:
        stmt = select(FinancialReport).where(
            FinancialReport.store_id == store_id,
            FinancialReport.idempotency_key == idempotency_key,
        )
        return self._session.scalars(stmt).first()

    def get_approved_report_for_period(
        self,
        *,
        store_id: uuid.UUID,
        report_type: FinancialReportType,
        period_start: date,
        period_end: date,
    ) -> FinancialReport | None:
        stmt = select(FinancialReport).where(
            FinancialReport.store_id == store_id,
            FinancialReport.report_type == report_type.value,
            FinancialReport.period_start == period_start,
            FinancialReport.period_end == period_end,
            FinancialReport.status == FinancialReportStatus.APPROVED.value,
        )
        return self._session.scalars(stmt).first()

    def list_reports(
        self,
        *,
        store_id: uuid.UUID,
        report_type: FinancialReportType | None = None,
        status: FinancialReportStatus | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[FinancialReport], int]:
        filters = [FinancialReport.store_id == store_id]
        if report_type is not None:
            filters.append(FinancialReport.report_type == report_type.value)
        if status is not None:
            filters.append(FinancialReport.status == status.value)
        if period_start is not None:
            filters.append(FinancialReport.period_end >= period_start)
        if period_end is not None:
            filters.append(FinancialReport.period_start <= period_end)

        total = int(
            self._session.scalar(select(func.count()).select_from(FinancialReport).where(*filters))
            or 0
        )
        stmt = (
            select(FinancialReport)
            .where(*filters)
            .order_by(
                FinancialReport.period_end.desc(),
                FinancialReport.version.desc(),
                FinancialReport.created_at.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
        return list(self._session.scalars(stmt).all()), total

    def list_revisions_for_report(self, report_id: uuid.UUID) -> list[FinancialReportRevision]:
        stmt = (
            select(FinancialReportRevision)
            .where(FinancialReportRevision.financial_report_id == report_id)
            .order_by(FinancialReportRevision.created_at.asc(), FinancialReportRevision.id.asc())
        )
        return list(self._session.scalars(stmt).all())

    # ---- Supplier Settlement Statements ----

    def get_settlement_by_id(
        self,
        statement_id: uuid.UUID,
        *,
        include_lines: bool = True,
        for_update: bool = False,
    ) -> SupplierSettlementStatement | None:
        stmt = select(SupplierSettlementStatement).where(
            SupplierSettlementStatement.id == statement_id
        )
        if include_lines:
            stmt = stmt.options(
                selectinload(SupplierSettlementStatement.lines),
                selectinload(SupplierSettlementStatement.supplier),
                selectinload(SupplierSettlementStatement.financial_report),
            ).execution_options(populate_existing=True)
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self._session.scalars(stmt).first()

    def list_settlements(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID | None = None,
        financial_report_id: uuid.UUID | None = None,
        status: SettlementStatus | None = None,
        approved_reports_only: bool = False,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[SupplierSettlementStatement], int]:
        stmt_base = select(SupplierSettlementStatement)
        filters = [SupplierSettlementStatement.store_id == store_id]
        if supplier_id is not None:
            filters.append(SupplierSettlementStatement.supplier_id == supplier_id)
        if financial_report_id is not None:
            filters.append(SupplierSettlementStatement.financial_report_id == financial_report_id)
        if status is not None:
            filters.append(SupplierSettlementStatement.status == status.value)
        if approved_reports_only:
            stmt_base = stmt_base.join(
                FinancialReport,
                FinancialReport.id == SupplierSettlementStatement.financial_report_id,
            )
            filters.append(FinancialReport.status == FinancialReportStatus.APPROVED.value)

        count_stmt = select(func.count()).select_from(stmt_base.where(*filters).subquery())
        total = int(self._session.scalar(count_stmt) or 0)

        data_stmt = (
            stmt_base.options(
                selectinload(SupplierSettlementStatement.supplier),
                selectinload(SupplierSettlementStatement.financial_report),
            )
            .where(*filters)
            .order_by(
                SupplierSettlementStatement.period_end.desc(),
                SupplierSettlementStatement.created_at.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
        return list(self._session.scalars(data_stmt).all()), total
