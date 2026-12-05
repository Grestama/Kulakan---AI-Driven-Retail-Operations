"""Unit tests for Subphase 11.1 Financial Domain Models, Check Constraints & Transitions."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import (
    Base,
    Expense,
    FinancialReport,
    Store,
    Supplier,
    SupplierSettlementStatement,
    User,
)
from app.modules.financial.enums import (
    FinancialReportStatus,
    is_valid_report_transition,
)


def _create_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.mark.unit
def test_financial_report_lifecycle_transition_guards() -> None:
    assert is_valid_report_transition(
        FinancialReportStatus.DRAFT, FinancialReportStatus.PENDING_APPROVAL
    )
    assert is_valid_report_transition(FinancialReportStatus.DRAFT, FinancialReportStatus.APPROVED)
    assert is_valid_report_transition(
        FinancialReportStatus.APPROVED, FinancialReportStatus.SUPERSEDED
    )
    assert not is_valid_report_transition(
        FinancialReportStatus.APPROVED, FinancialReportStatus.DRAFT
    )
    assert not is_valid_report_transition(
        FinancialReportStatus.SUPERSEDED, FinancialReportStatus.APPROVED
    )


@pytest.mark.unit
def test_financial_database_constraints_prevent_invalid_amounts_and_duplicate_approvals() -> None:
    engine, session_factory = _create_db()
    try:
        with session_factory() as db:
            store = Store(name="Toko Oleh-Oleh Finansial", status="active")
            db.add(store)
            db.flush()
            owner = User(
                store_id=store.id,
                email="fin_owner@kulakan.id",
                full_name="Pemilik Finansial",
                password_hash="hashed",
                role="store_owner",
                is_active=True,
            )
            supplier = Supplier(
                store_id=store.id,
                supplier_code="SUP-FIN-01",
                name="Bakpia Pathok Finansial",
                normalized_name="bakpia pathok finansial",
                cooperation_status="active",
            )
            db.add_all([owner, supplier])
            db.commit()

            # 1. Non-positive expense amount rejected at DB layer
            with pytest.raises(IntegrityError):
                db.add(
                    Expense(
                        store_id=store.id,
                        expense_number="EXP-20261205-0001",
                        expense_date=date(2026, 12, 5),
                        category="utilities",
                        description="Listrik",
                        amount=Decimal("0.00"),
                    )
                )
                db.flush()
            db.rollback()

            # 2. Approved report without approver/timestamp rejected at DB layer
            with pytest.raises(IntegrityError):
                db.add(
                    FinancialReport(
                        store_id=store.id,
                        report_number="FIN-20261205-0001",
                        report_type="daily",
                        period_start=date(2026, 12, 5),
                        period_end=date(2026, 12, 5),
                        status="approved",
                        approved_by=None,
                        approved_at=None,
                    )
                )
                db.flush()
            db.rollback()

            # 3. Valid approved report succeeds; second approved report for same period rejected!
            now = datetime.now(UTC)
            rep1 = FinancialReport(
                store_id=store.id,
                report_number="FIN-20261205-0002",
                report_type="daily",
                period_start=date(2026, 12, 5),
                period_end=date(2026, 12, 5),
                status="approved",
                approved_by=owner.id,
                approved_at=now,
            )
            db.add(rep1)
            db.commit()

            with pytest.raises(IntegrityError):
                db.add(
                    FinancialReport(
                        store_id=store.id,
                        report_number="FIN-20261205-0003",
                        report_type="daily",
                        period_start=date(2026, 12, 5),
                        period_end=date(2026, 12, 5),
                        status="approved",
                        approved_by=owner.id,
                        approved_at=now,
                    )
                )
                db.flush()
            db.rollback()

            # 4. Settled statement without settled_by/settled_at rejected at DB layer
            with pytest.raises(IntegrityError):
                db.add(
                    SupplierSettlementStatement(
                        store_id=store.id,
                        financial_report_id=rep1.id,
                        supplier_id=supplier.id,
                        statement_number="STL-20261205-0001",
                        period_start=date(2026, 12, 5),
                        period_end=date(2026, 12, 5),
                        status="settled",
                        settled_by=None,
                        settled_at=None,
                    )
                )
                db.flush()
            db.rollback()
    finally:
        engine.dispose()
