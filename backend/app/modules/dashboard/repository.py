"""Optimized SQL aggregation queries for Phase 12 Operational Dashboard (zero N+1)."""

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.core.security.dependencies import get_cached_store
from app.db.models.cashier_shift import CashierShift
from app.db.models.financial import (
    Expense,
    FinancialReport,
    SupplierSettlementStatement,
)
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.kitchen_tracking import StockCountSession
from app.db.models.notification import Notification
from app.db.models.ocr_document import OCRDocument
from app.db.models.payment import Payment
from app.db.models.product import Product
from app.db.models.sale import Sale
from app.db.models.stock_movement import StockMovement
from app.db.models.stock_reservation import StockReservation
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.modules.financial.enums import (
    ExpenseStatus,
    FinancialReportStatus,
    SettlementStatus,
)
from app.modules.inventory.policy import TREAT_SAME_DAY_AS_EXPIRED


class DashboardRepository:
    """Read-only database aggregation layer for Operational Dashboard metrics."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_store_by_id(self, store_id: uuid.UUID) -> Store | None:
        return get_cached_store(self._session, store_id)

    def aggregate_sales_by_status(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
        cashier_id: uuid.UUID | None = None,
    ) -> list[tuple[str, int, Decimal]]:
        """Group sales counts & grand totals using paid_at (for paid) or transaction_date."""
        effective_ts = func.coalesce(Sale.paid_at, Sale.transaction_date)
        stmt = (
            select(
                Sale.status,
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
            )
            .where(
                Sale.store_id == store_id,
                effective_ts >= start_utc,
                effective_ts < end_utc,
            )
        )
        if cashier_id is not None:
            stmt = stmt.where(Sale.cashier_id == cashier_id)
        stmt = stmt.group_by(Sale.status)
        rows = self._session.execute(stmt).all()
        return [(str(r[0]), int(r[1]), Decimal(str(r[2]))) for r in rows]

    def aggregate_payments_by_status_and_method(
        self,
        *,
        store_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
        cashier_id: uuid.UUID | None = None,
    ) -> list[tuple[str, str, str, int, Decimal]]:
        """Group verified payment statuses, methods, and reconciliation states in one query."""
        effective_ts = func.coalesce(Payment.paid_at, Payment.created_at)
        stmt = select(
            Payment.status,
            Payment.payment_method,
            Payment.reconciliation_status,
            func.count(Payment.id),
            func.coalesce(func.sum(Payment.amount), Decimal("0.00")),
        )
        if cashier_id is not None:
            stmt = stmt.join(Sale, Sale.id == Payment.sale_id).where(Sale.cashier_id == cashier_id)
        stmt = stmt.where(
            Payment.store_id == store_id,
            effective_ts >= start_utc,
            effective_ts < end_utc,
        ).group_by(Payment.status, Payment.payment_method, Payment.reconciliation_status)
        rows = self._session.execute(stmt).all()
        return [(str(r[0]), str(r[1]), str(r[2]), int(r[3]), Decimal(str(r[4]))) for r in rows]

    def aggregate_expenses_summary(
        self,
        *,
        store_id: uuid.UUID,
        period_start: date,
        period_end: date,
    ) -> tuple[int, Decimal, dict[str, Decimal]]:
        """Aggregate recorded (non-voided) expenses by category in a single SQL query."""
        stmt = (
            select(
                Expense.category,
                func.count(Expense.id),
                func.coalesce(func.sum(Expense.amount), Decimal("0.00")),
            )
            .where(
                Expense.store_id == store_id,
                Expense.status == ExpenseStatus.RECORDED.value,
                Expense.expense_date >= period_start,
                Expense.expense_date <= period_end,
            )
            .group_by(Expense.category)
        )
        rows = self._session.execute(stmt).all()
        total_count = 0
        total_amount = Decimal("0.00")
        by_category: dict[str, Decimal] = {}
        for cat, cnt, amt in rows:
            dec_amt = Decimal(str(amt)).quantize(Decimal("0.01"))
            total_count += int(cnt)
            total_amount += dec_amt
            by_category[str(cat)] = dec_amt
        return total_count, total_amount.quantize(Decimal("0.01")), by_category

    def aggregate_inventory_by_product(
        self,
        *,
        store_id: uuid.UUID,
        reference_date: date,
    ) -> list[dict[str, Any]]:
        """Compute per-product batch availability excluding expired/pending & active locks."""
        is_sellable = and_(
            InventoryBatch.status == "active",
            InventoryBatch.remaining_quantity > 0,
            or_(
                InventoryBatch.expiry_date.is_(None),
                InventoryBatch.expiry_date >= reference_date,
            ),
        )
        is_expired = and_(
            InventoryBatch.remaining_quantity > 0,
            or_(
                InventoryBatch.status == "expired",
                and_(
                    InventoryBatch.expiry_date.is_not(None),
                    InventoryBatch.expiry_date < reference_date,
                ),
            ),
        )
        is_pending_insp = and_(
            InventoryBatch.status == "pending_inspection",
            InventoryBatch.remaining_quantity > 0,
        )

        batch_agg = (
            select(
                InventoryBatch.product_id.label("product_id"),
                func.coalesce(
                    func.sum(case((is_sellable, InventoryBatch.remaining_quantity), else_=0)),
                    0,
                ).label("on_hand_sellable"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(is_sellable, InventoryBatch.source_type == "store_owned"),
                                InventoryBatch.remaining_quantity,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("store_owned_on_hand"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(is_sellable, InventoryBatch.source_type == "consignment"),
                                InventoryBatch.remaining_quantity,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("consignment_on_hand"),
                func.coalesce(
                    func.sum(case((is_expired, InventoryBatch.remaining_quantity), else_=0)),
                    0,
                ).label("expired_units"),
                func.coalesce(
                    func.sum(case((is_pending_insp, InventoryBatch.remaining_quantity), else_=0)),
                    0,
                ).label("pending_inspection_units"),
                func.coalesce(
                    func.sum(case((is_sellable, 1), else_=0)),
                    0,
                ).label("active_batch_count"),
            )
            .where(InventoryBatch.store_id == store_id)
            .group_by(InventoryBatch.product_id)
            .subquery()
        )

        res_agg = (
            select(
                StockReservation.product_id.label("product_id"),
                func.coalesce(func.sum(StockReservation.reserved_quantity), 0).label(
                    "reserved_units"
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                InventoryBatch.source_type == "store_owned",
                                StockReservation.reserved_quantity,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("store_owned_reserved"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                InventoryBatch.source_type == "consignment",
                                StockReservation.reserved_quantity,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("consignment_reserved"),
            )
            .join(InventoryBatch, InventoryBatch.id == StockReservation.batch_id)
            .where(
                StockReservation.store_id == store_id,
                StockReservation.status == "active",
            )
            .group_by(StockReservation.product_id)
            .subquery()
        )

        stmt = (
            select(
                Product.id,
                Product.name,
                Product.category,
                Product.unit,
                Product.min_stock_threshold,
                func.coalesce(batch_agg.c.on_hand_sellable, 0),
                func.coalesce(batch_agg.c.store_owned_on_hand, 0),
                func.coalesce(batch_agg.c.consignment_on_hand, 0),
                func.coalesce(batch_agg.c.expired_units, 0),
                func.coalesce(batch_agg.c.pending_inspection_units, 0),
                func.coalesce(batch_agg.c.active_batch_count, 0),
                func.coalesce(res_agg.c.reserved_units, 0),
                func.coalesce(res_agg.c.store_owned_reserved, 0),
                func.coalesce(res_agg.c.consignment_reserved, 0),
            )
            .outerjoin(batch_agg, batch_agg.c.product_id == Product.id)
            .outerjoin(res_agg, res_agg.c.product_id == Product.id)
            .where(
                Product.store_id == store_id,
                Product.status == "active",
            )
            .order_by(Product.name.asc())
        )
        rows = self._session.execute(stmt).all()
        results: list[dict[str, Any]] = []
        for r in rows:
            on_hand = int(r[5])
            reserved = int(r[11])
            store_owned_avail = max(0, int(r[6]) - int(r[12]))
            consign_avail = max(0, int(r[7]) - int(r[13]))
            results.append(
                {
                    "product_id": r[0],
                    "product_name": str(r[1]),
                    "category": str(r[2]),
                    "unit": str(r[3]),
                    "min_stock_threshold": r[4],
                    "on_hand_units": on_hand,
                    "reserved_units": reserved,
                    "available_sellable_units": max(0, on_hand - reserved),
                    "store_owned_available_units": store_owned_avail,
                    "consignment_available_units": consign_avail,
                    "expired_units": int(r[8]),
                    "pending_inspection_units": int(r[9]),
                    "active_batch_count": int(r[10]),
                }
            )
        return results

    def count_unknown_expiry_batches(self, *, store_id: uuid.UUID) -> int:
        stmt = select(func.count(InventoryBatch.id)).where(
            InventoryBatch.store_id == store_id,
            InventoryBatch.remaining_quantity > 0,
            InventoryBatch.expiration_status == "unknown_needs_inspection",
        )
        return int(self._session.scalar(stmt) or 0)

    def count_active_suppliers(self, *, store_id: uuid.UUID) -> int:
        stmt = select(func.count(Supplier.id)).where(
            Supplier.store_id == store_id,
            Supplier.cooperation_status == "active",
        )
        return int(self._session.scalar(stmt) or 0)

    def get_reconciliation_queue_counts(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID | None = None,
    ) -> dict[str, int]:
        """Count pending approval reports & ready/disputed supplier settlement statements."""
        pending_reports = int(
            self._session.scalar(
                select(func.count(FinancialReport.id)).where(
                    FinancialReport.store_id == store_id,
                    FinancialReport.status == FinancialReportStatus.PENDING_APPROVAL.value,
                )
            )
            or 0
        )

        st_stmt = (
            select(
                SupplierSettlementStatement.status,
                func.count(SupplierSettlementStatement.id),
            )
            .join(
                FinancialReport,
                FinancialReport.id == SupplierSettlementStatement.financial_report_id,
            )
            .where(
                SupplierSettlementStatement.store_id == store_id,
                FinancialReport.status == FinancialReportStatus.APPROVED.value,
            )
        )
        if supplier_id is not None:
            st_stmt = st_stmt.where(SupplierSettlementStatement.supplier_id == supplier_id)
        st_stmt = st_stmt.group_by(SupplierSettlementStatement.status)
        st_counts = {str(r[0]): int(r[1]) for r in self._session.execute(st_stmt).all()}
        return {
            "pending_approval_reports_count": pending_reports,
            "ready_settlement_statements_count": st_counts.get(
                SettlementStatus.READY_FOR_SETTLEMENT.value, 0
            ),
            "disputed_settlement_statements_count": st_counts.get(
                SettlementStatus.DISPUTED.value, 0
            ),
        }

    def aggregate_consignment_stock_by_supplier(
        self,
        *,
        store_id: uuid.UUID,
        reference_date: date,
        supplier_id: uuid.UUID | None = None,
    ) -> dict[uuid.UUID, dict[str, Any]]:
        """Aggregate consignment received & active remaining units per supplier."""
        is_active_remaining = and_(
            InventoryBatch.status == "active",
            InventoryBatch.remaining_quantity > 0,
            or_(
                InventoryBatch.expiry_date.is_(None),
                InventoryBatch.expiry_date >= reference_date,
            ),
        )
        stmt = (
            select(
                Supplier.id,
                Supplier.supplier_code,
                Supplier.name,
                func.coalesce(func.sum(InventoryBatch.initial_quantity), 0),
                func.coalesce(
                    func.sum(
                        case((is_active_remaining, InventoryBatch.remaining_quantity), else_=0)
                    ),
                    0,
                ),
            )
            .outerjoin(
                InventoryBatch,
                and_(
                    InventoryBatch.supplier_id == Supplier.id,
                    InventoryBatch.store_id == store_id,
                    InventoryBatch.source_type == "consignment",
                ),
            )
            .where(Supplier.store_id == store_id)
        )
        if supplier_id is not None:
            stmt = stmt.where(Supplier.id == supplier_id)
        stmt = stmt.group_by(Supplier.id, Supplier.supplier_code, Supplier.name)
        rows = self._session.execute(stmt).all()
        return {
            r[0]: {
                "supplier_id": r[0],
                "supplier_code": str(r[1]) if r[1] else None,
                "supplier_name": str(r[2]) if r[2] else None,
                "units_received_total": int(r[3]),
                "units_remaining_active": int(r[4]),
            }
            for r in rows
        }

    def list_approved_supplier_settlements_in_period(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID,
        period_start: date,
        period_end: date,
    ) -> list[SupplierSettlementStatement]:
        """Fetch approved-report statements overlapping the requested period for a supplier."""
        stmt = (
            select(SupplierSettlementStatement)
            .join(
                FinancialReport,
                FinancialReport.id == SupplierSettlementStatement.financial_report_id,
            )
            .where(
                SupplierSettlementStatement.store_id == store_id,
                SupplierSettlementStatement.supplier_id == supplier_id,
                FinancialReport.status == FinancialReportStatus.APPROVED.value,
                SupplierSettlementStatement.period_end >= period_start,
                SupplierSettlementStatement.period_start <= period_end,
            )
            .order_by(SupplierSettlementStatement.period_end.desc())
        )
        return list(self._session.scalars(stmt).all())

    def aggregate_supplier_period_adjustments(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
    ) -> dict[str, int]:
        """Count supplier consignment return & damage units in period from StockMovements."""
        stmt = (
            select(
                StockMovement.movement_type,
                func.coalesce(func.sum(func.abs(StockMovement.quantity_change)), 0),
            )
            .where(
                StockMovement.store_id == store_id,
                StockMovement.supplier_id == supplier_id,
                StockMovement.movement_type.in_(["damaged", "supplier_return", "customer_return"]),
                StockMovement.created_at >= start_utc,
                StockMovement.created_at < end_utc,
            )
            .group_by(StockMovement.movement_type)
        )
        rows = self._session.execute(stmt).all()
        return {str(r[0]): int(r[1]) for r in rows}

    def aggregate_expiry_metrics(
        self,
        *,
        store_id: uuid.UUID,
        reference_date: date,
        threshold_days: int,
    ) -> dict[str, int]:
        """Compute near-expiry, expiring-today, expired, and unknown expiry counters in 1 SQL."""
        cutoff_end = reference_date + timedelta(days=threshold_days)
        lower_bound_cond = (
            InventoryBatch.expiry_date > reference_date
            if TREAT_SAME_DAY_AS_EXPIRED
            else InventoryBatch.expiry_date >= reference_date
        )
        is_near = and_(
            InventoryBatch.expiry_date.is_not(None),
            lower_bound_cond,
            InventoryBatch.expiry_date <= cutoff_end,
            InventoryBatch.status.in_(["active", "quarantined"]),
        )
        is_expiring_today = and_(is_near, InventoryBatch.expiry_date == reference_date)
        past_cond = (
            InventoryBatch.expiry_date <= reference_date
            if TREAT_SAME_DAY_AS_EXPIRED
            else InventoryBatch.expiry_date < reference_date
        )
        is_expired = or_(
            and_(InventoryBatch.expiry_date.is_not(None), past_cond),
            InventoryBatch.status == "expired",
        )
        is_unknown = InventoryBatch.expiration_status == "unknown_needs_inspection"

        stmt = select(
            func.coalesce(func.sum(case((is_near, 1), else_=0)), 0),
            func.coalesce(
                func.sum(case((is_near, InventoryBatch.remaining_quantity), else_=0)),
                0,
            ),
            func.coalesce(func.sum(case((is_expiring_today, 1), else_=0)), 0),
            func.coalesce(func.sum(case((is_expired, 1), else_=0)), 0),
            func.coalesce(
                func.sum(case((is_expired, InventoryBatch.remaining_quantity), else_=0)),
                0,
            ),
            func.coalesce(func.sum(case((is_unknown, 1), else_=0)), 0),
        ).where(
            InventoryBatch.store_id == store_id,
            InventoryBatch.remaining_quantity > 0,
        )
        row = self._session.execute(stmt).one()
        return {
            "near_expiry_batches_count": int(row[0] or 0),
            "near_expiry_units": int(row[1] or 0),
            "expiring_today_batches_count": int(row[2] or 0),
            "expired_batches_count": int(row[3] or 0),
            "expired_units": int(row[4] or 0),
            "unknown_expiry_batches_count": int(row[5] or 0),
        }

    def aggregate_actor_notifications_summary(
        self,
        *,
        store_id: uuid.UUID,
        recipient_user_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Compute unread and unresolved alert counters for the actor in one SQL query."""
        is_unresolved_col = case((Notification.resolved_at.is_(None), 1), else_=0)
        rows = self._session.execute(
            select(
                Notification.notification_type,
                Notification.severity,
                Notification.is_read,
                is_unresolved_col,
                func.count(Notification.id),
            )
            .where(
                Notification.store_id == store_id,
                Notification.recipient_user_id == recipient_user_id,
                or_(
                    Notification.is_read.is_(False),
                    Notification.resolved_at.is_(None),
                ),
            )
            .group_by(
                Notification.notification_type,
                Notification.severity,
                Notification.is_read,
                is_unresolved_col,
            )
        ).all()

        unread_count = 0
        unresolved_total = 0
        critical_total = 0
        by_type: dict[str, int] = {}
        for n_type, sev, is_read, is_unresolved, cnt in rows:
            c = int(cnt)
            if not is_read:
                unread_count += c
            if is_unresolved:
                unresolved_total += c
                if str(sev) == "critical":
                    critical_total += c
                by_type[str(n_type)] = by_type.get(str(n_type), 0) + c

        return {
            "unread_notifications_count": unread_count,
            "unresolved_alerts_count": unresolved_total,
            "critical_unresolved_count": critical_total,
            "by_type": by_type,
        }

    def list_recent_stock_movements(
        self,
        *,
        store_id: uuid.UUID,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Fetch latest stock movement activity without cost or margin fields."""
        stmt = (
            select(
                StockMovement.id,
                StockMovement.product_id,
                Product.name,
                Product.unit,
                StockMovement.movement_type,
                StockMovement.quantity_change,
                StockMovement.reason,
                StockMovement.created_at,
            )
            .join(Product, Product.id == StockMovement.product_id)
            .where(StockMovement.store_id == store_id)
            .order_by(StockMovement.created_at.desc())
            .limit(limit)
        )
        rows = self._session.execute(stmt).all()
        return [
            {
                "id": r[0],
                "product_id": r[1],
                "product_name": str(r[2]),
                "unit": str(r[3]),
                "movement_type": str(r[4]),
                "quantity_change": int(r[5]),
                "reason": str(r[6]) if r[6] else None,
                "created_at": r[7],
            }
            for r in rows
        ]

    def count_pending_ocr_documents(self, *, store_id: uuid.UUID) -> int:
        stmt = select(func.count(OCRDocument.id)).where(
            OCRDocument.store_id == store_id,
            OCRDocument.processing_status.in_(
                ["uploaded", "processing", "extracted", "review_required", "verified"]
            ),
        )
        return int(self._session.scalar(stmt) or 0)

    def count_open_stock_counts(self, *, store_id: uuid.UUID) -> int:
        stmt = select(func.count(StockCountSession.id)).where(
            StockCountSession.store_id == store_id,
            StockCountSession.status == "draft",
        )
        return int(self._session.scalar(stmt) or 0)

    def list_open_shifts_summary(self, *, store_id: uuid.UUID) -> list[dict[str, Any]]:
        """Fetch currently open cashier shifts with live transaction counts."""
        tx_subq = (
            select(
                Sale.shift_id.label("shift_id"),
                func.count(Sale.id).label("tx_count"),
            )
            .where(
                Sale.store_id == store_id,
                Sale.shift_id.is_not(None),
                Sale.status == "paid",
            )
            .group_by(Sale.shift_id)
            .subquery()
        )
        stmt = (
            select(
                CashierShift.id,
                CashierShift.shift_number,
                CashierShift.cashier_id,
                User.full_name,
                CashierShift.opened_at,
                func.coalesce(tx_subq.c.tx_count, 0),
            )
            .join(User, User.id == CashierShift.cashier_id)
            .outerjoin(tx_subq, tx_subq.c.shift_id == CashierShift.id)
            .where(
                CashierShift.store_id == store_id,
                CashierShift.status == "open",
            )
            .order_by(CashierShift.opened_at.asc())
        )
        return [
            {
                "shift_id": r[0],
                "shift_number": str(r[1]),
                "cashier_id": r[2],
                "cashier_name": str(r[3]),
                "opened_at": r[4],
                "total_transactions_count": int(r[5]),
            }
            for r in self._session.execute(stmt).all()
        ]

    def get_cashier_open_shift_summary(
        self,
        *,
        store_id: uuid.UUID,
        cashier_id: uuid.UUID,
    ) -> dict[str, Any] | None:
        shift = self._session.scalars(
            select(CashierShift).where(
                CashierShift.store_id == store_id,
                CashierShift.cashier_id == cashier_id,
                CashierShift.status == "open",
            )
        ).first()
        if shift is None:
            return None

        rows = self._session.execute(
            select(
                Sale.status,
                Sale.payment_method,
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
            )
            .where(
                Sale.store_id == store_id,
                Sale.shift_id == shift.id,
                Sale.status.in_(["paid", "awaiting_payment"]),
            )
            .group_by(Sale.status, Sale.payment_method)
        ).all()

        cash_total = Decimal("0.00")
        qris_total = Decimal("0.00")
        paid_cnt = 0
        pending_cnt = 0
        for st_val, pm_val, cnt, amt in rows:
            dec_amt = Decimal(str(amt)).quantize(Decimal("0.01"))
            if st_val == "paid":
                paid_cnt += int(cnt)
                if pm_val == "cash":
                    cash_total += dec_amt
                else:
                    qris_total += dec_amt
            elif st_val == "awaiting_payment":
                pending_cnt += int(cnt)

        opening_cash = Decimal(shift.opening_cash).quantize(Decimal("0.01"))
        return {
            "shift_id": shift.id,
            "shift_number": shift.shift_number,
            "opened_at": shift.opened_at,
            "opening_cash": opening_cash,
            "cash_sales_total": cash_total.quantize(Decimal("0.01")),
            "qris_sales_total": qris_total.quantize(Decimal("0.01")),
            "expected_cash": (opening_cash + cash_total).quantize(Decimal("0.01")),
            "transactions_count": paid_cnt,
            "pending_transactions_count": pending_cnt,
        }

    def list_cashier_sales_in_period(
        self,
        *,
        store_id: uuid.UUID,
        cashier_id: uuid.UUID,
        start_utc: datetime,
        end_utc: datetime,
        limit: int = 10,
    ) -> tuple[dict[str, Any], list[Sale], list[Sale]]:
        """Compute today's cashier-scoped metrics, unfinished orders, and recent sales."""
        from sqlalchemy.orm import selectinload

        effective_ts = func.coalesce(Sale.paid_at, Sale.transaction_date)
        agg_rows = self._session.execute(
            select(
                Sale.status,
                Sale.payment_method,
                func.count(Sale.id),
                func.coalesce(func.sum(Sale.grand_total), Decimal("0.00")),
            )
            .where(
                Sale.store_id == store_id,
                Sale.cashier_id == cashier_id,
                Sale.status.not_in(["draft", "awaiting_confirmation"]),
                effective_ts >= start_utc,
                effective_ts < end_utc,
            )
            .group_by(Sale.status, Sale.payment_method)
        ).all()

        total_orders = 0
        paid_count = 0
        awaiting_count = 0
        cancelled_count = 0
        cash_total = Decimal("0.00")
        qris_total = Decimal("0.00")
        for st_val, pm_val, cnt, amt in agg_rows:
            c = int(cnt)
            dec_amt = Decimal(str(amt)).quantize(Decimal("0.01"))
            total_orders += c
            if st_val == "paid":
                paid_count += c
                if pm_val == "cash":
                    cash_total += dec_amt
                else:
                    qris_total += dec_amt
            elif st_val == "awaiting_payment":
                awaiting_count += c
            elif st_val == "cancelled":
                cancelled_count += c

        unfinished = list(
            self._session.scalars(
                select(Sale)
                .options(selectinload(Sale.items))
                .where(
                    Sale.store_id == store_id,
                    Sale.cashier_id == cashier_id,
                    Sale.status == "awaiting_payment",
                )
                .order_by(Sale.transaction_date.desc())
                .limit(5)
            ).all()
        )
        recent = list(
            self._session.scalars(
                select(Sale)
                .options(selectinload(Sale.items))
                .where(
                    Sale.store_id == store_id,
                    Sale.cashier_id == cashier_id,
                    Sale.status.not_in(["draft", "awaiting_confirmation"]),
                )
                .order_by(Sale.transaction_date.desc())
                .limit(limit)
            ).all()
        )
        summary = {
            "total_orders": total_orders,
            "paid_count": paid_count,
            "awaiting_payment_count": awaiting_count,
            "cancelled_count": cancelled_count,
            "cash_total": cash_total.quantize(Decimal("0.01")),
            "qris_total": qris_total.quantize(Decimal("0.01")),
            "total_collected": (cash_total + qris_total).quantize(Decimal("0.01")),
        }
        return summary, unfinished, recent
