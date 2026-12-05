"""Unit tests for Subphases 11.2–11.7 Financial Calculations, Consignment Rules & Exports."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.dependencies import AuthContext
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import (
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    ConsignmentReceiptItem,
    InventoryBatch,
    Payment,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    Store,
    Supplier,
    User,
)
from app.modules.financial.consignment_rules import (
    compute_consignment_line_share,
    parse_consignment_terms,
)
from app.modules.financial.enums import (
    COGSCompletenessStatus,
    ExpenseCategory,
    ExpensePaymentMethod,
    FinancialReportStatus,
    FinancialReportType,
    ReportExportFormat,
    SettlementMethod,
    SettlementStatus,
)
from app.modules.financial.exceptions import (
    ReportImmutableError,
    SettlementRequiresApprovedReportError,
)
from app.modules.financial.schemas import (
    ApproveFinancialReportRequest,
    CreateExpenseRequest,
    PrepareFinancialReportRequest,
    RecordSettlementRequest,
    ReviseApprovedReportRequest,
    VoidExpenseRequest,
)
from app.modules.financial.service import FinancialService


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
def test_consignment_terms_interpreter_never_invents_defaults() -> None:
    pid = uuid.uuid4()

    # 1. Explicit percentage split (80/20)
    t1 = parse_consignment_terms({"supplier_percentage": 80, "store_commission_percentage": 20})
    assert t1.is_valid and t1.scheme == "percentage"
    s1 = compute_consignment_line_share(
        terms=t1,
        product_id=pid,
        quantity=3,
        gross_amount=Decimal("100000.00"),
        net_amount=Decimal("100000.00"),
    )
    assert s1.resolved is True
    assert s1.supplier_share_amount == Decimal("80000.00")
    assert s1.store_commission_amount == Decimal("20000.00")

    # 2. Fractional percentage split preserves exact total (zero rounding loss)
    t_frac = parse_consignment_terms({"supplier_percentage": "66.667", "commission_pct": "33.333"})
    assert t_frac.is_valid
    s_frac = compute_consignment_line_share(
        terms=t_frac,
        product_id=pid,
        quantity=1,
        gross_amount=Decimal("10000.00"),
        net_amount=Decimal("10000.00"),
    )
    assert s_frac.supplier_share_amount + s_frac.store_commission_amount == Decimal("10000.00")

    # 3. Missing sharing scheme -> unresolved (NEVER fabricates default %)
    t_missing = parse_consignment_terms({"settlement_cycle": "weekly"})
    assert t_missing.is_valid is False
    assert t_missing.scheme == "unresolved"

    # 4. Contradictory percentages (!= 100) -> unresolved
    t_bad = parse_consignment_terms({"supplier_percentage": 60, "store_commission_percentage": 30})
    assert t_bad.is_valid is False

    # 5. Fixed unit price scheme
    t_fixed = parse_consignment_terms({"scheme": "fixed_unit_price", "supplier_unit_price": 18000})
    assert t_fixed.is_valid and t_fixed.scheme == "fixed_unit_price"
    s_fixed = compute_consignment_line_share(
        terms=t_fixed,
        product_id=pid,
        quantity=5,
        gross_amount=Decimal("125000.00"),
        net_amount=Decimal("125000.00"),
    )
    assert s_fixed.resolved is True
    assert s_fixed.supplier_share_amount == Decimal("90000.00")
    assert s_fixed.store_commission_amount == Decimal("35000.00")


@pytest.mark.unit
def test_profit_engine_supplier_reconciliation_approval_revision_and_exports() -> None:
    engine, session_factory = _create_db()
    try:
        with session_factory() as db:
            store = Store(
                name="Toko Oleh-Oleh Malioboro",
                status="active",
                timezone="Asia/Jakarta",
            )
            db.add(store)
            db.flush()

            owner = User(
                store_id=store.id,
                email="owner_fin@kulakan.id",
                full_name="Pemilik Toko",
                password_hash="hashed",
                role=UserRole.STORE_OWNER.value,
                is_active=True,
            )
            p_owned = Product(
                store_id=store.id,
                name="Kopi Merapi",
                normalized_name="kopi merapi",
                category="Minuman",
                unit="bungkus",
                sale_price=Decimal("25000.00"),
                status="active",
            )
            p_consign = Product(
                store_id=store.id,
                name="Bakpia Pathok Asli",
                normalized_name="bakpia pathok asli",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("30000.00"),
                status="active",
            )
            supplier = Supplier(
                store_id=store.id,
                supplier_code="SUP-BP-01",
                name="=FormulaInjected Bakpia",  # Also exercises CSV formula neutralization!
                normalized_name="formulainjected bakpia",
                cooperation_status="active",
            )
            db.add_all([owner, p_owned, p_consign, supplier])
            db.flush()

            agreement = ConsignmentAgreement(
                store_id=store.id,
                supplier_id=supplier.id,
                agreement_number="AGR-FIN-01",
                terms_summary="80% pemasok, 20% toko, rusak ditanggung toko",
                terms_data={
                    "supplier_percentage": 80,
                    "store_commission_percentage": 20,
                    "damage_policy": "store_bears_loss",
                    "return_policy": "deduct_from_sales",
                },
                effective_from=date(2026, 1, 1),
                effective_until=date(2026, 12, 31),
                status="active",
                version=1,
            )
            db.add(agreement)
            db.flush()

            receipt = ConsignmentReceipt(
                store_id=store.id,
                supplier_id=supplier.id,
                agreement_id=agreement.id,
                receipt_number="RCP-FIN-01",
                received_at=datetime(2026, 12, 5, 2, 0, tzinfo=UTC),
                status="confirmed",
                inventory_posting_status="posted",
            )
            db.add(receipt)
            db.flush()

            rcp_item = ConsignmentReceiptItem(
                receipt_id=receipt.id,
                product_id=p_consign.id,
                line_number=1,
                quantity=20,
                product_name_snapshot=p_consign.name,
                unit_snapshot=p_consign.unit,
                expiration_status="not_applicable",
            )
            db.add(rcp_item)
            db.flush()

            b_owned = InventoryBatch(
                store_id=store.id,
                product_id=p_owned.id,
                supplier_id=None,
                batch_code="BTH-OWN-01",
                source_type="store_owned",
                product_name_snapshot=p_owned.name,
                unit_snapshot=p_owned.unit,
                received_at=datetime(2026, 12, 5, 1, 0, tzinfo=UTC),
                initial_quantity=20,
                remaining_quantity=16,
                unit_cost=Decimal("15000.00"),
                expiration_status="not_applicable",
                status="active",
            )
            b_consign = InventoryBatch(
                store_id=store.id,
                product_id=p_consign.id,
                supplier_id=supplier.id,
                consignment_receipt_id=receipt.id,
                consignment_receipt_item_id=rcp_item.id,
                batch_code="BTH-CNS-01",
                source_type="consignment",
                product_name_snapshot=p_consign.name,
                unit_snapshot=p_consign.unit,
                received_at=datetime(2026, 12, 5, 2, 0, tzinfo=UTC),
                initial_quantity=20,
                remaining_quantity=15,
                expiration_status="not_applicable",
                status="active",
            )
            db.add_all([b_owned, b_consign])
            db.flush()

            # Verified Paid Sale: 4 x Kopi Merapi (100,000) + 5 x Bakpia (150,000) = 250,000
            sale_time = datetime(2026, 12, 5, 4, 0, tzinfo=UTC)  # 11:00 WIB on 2026-12-05
            paid_sale = Sale(
                store_id=store.id,
                cashier_id=owner.id,
                transaction_number="TRX-20261205-0001",
                status="paid",
                transaction_date=sale_time,
                subtotal=Decimal("250000.00"),
                grand_total=Decimal("250000.00"),
                stock_deduction_status="deducted",
                paid_at=sale_time,
                payment_method="qris",
            )
            unpaid_sale = Sale(
                store_id=store.id,
                cashier_id=owner.id,
                transaction_number="TRX-20261205-0002",
                status="awaiting_payment",
                transaction_date=sale_time,
                subtotal=Decimal("999000.00"),
                grand_total=Decimal("999000.00"),
            )
            db.add_all([paid_sale, unpaid_sale])
            db.flush()

            si_owned = SaleItem(
                sale_id=paid_sale.id,
                product_id=p_owned.id,
                line_number=1,
                product_name_snapshot=p_owned.name,
                product_category_snapshot=p_owned.category,
                unit_snapshot=p_owned.unit,
                quantity=4,
                unit_price_snapshot=Decimal("25000.00"),
                subtotal=Decimal("100000.00"),
            )
            si_consign = SaleItem(
                sale_id=paid_sale.id,
                product_id=p_consign.id,
                line_number=2,
                product_name_snapshot=p_consign.name,
                product_category_snapshot=p_consign.category,
                unit_snapshot=p_consign.unit,
                quantity=5,
                unit_price_snapshot=Decimal("30000.00"),
                subtotal=Decimal("150000.00"),
            )
            db.add_all([si_owned, si_consign])
            db.add(
                Payment(
                    store_id=store.id,
                    sale_id=paid_sale.id,
                    provider="midtrans",
                    payment_method="qris",
                    amount=Decimal("250000.00"),
                    status="paid",
                    paid_at=sale_time,
                )
            )
            db.add_all(
                [
                    StockMovement(
                        store_id=store.id,
                        batch_id=b_owned.id,
                        product_id=p_owned.id,
                        supplier_id=None,
                        movement_type="sale_deduction",
                        quantity_change=-4,
                        quantity_before=20,
                        quantity_after=16,
                        reference_type="sale",
                        reference_id=str(paid_sale.id),
                    ),
                    StockMovement(
                        store_id=store.id,
                        batch_id=b_consign.id,
                        product_id=p_consign.id,
                        supplier_id=supplier.id,
                        movement_type="sale_deduction",
                        quantity_change=-5,
                        quantity_before=20,
                        quantity_after=15,
                        reference_type="sale",
                        reference_id=str(paid_sale.id),
                    ),
                ]
            )
            db.commit()

            actor = AuthContext(
                user_id=owner.id,
                session_id=uuid.uuid4(),
                email=owner.email,
                full_name=owner.full_name,
                role=UserRole.STORE_OWNER,
                store_id=store.id,
                is_active=True,
                permissions=get_permissions_for_role(UserRole.STORE_OWNER),
            )
            svc = FinancialService(db)

            # Record one valid expense (25,000) and one voided expense (50,000)
            svc.create_expense(
                actor,
                CreateExpenseRequest(
                    expense_date=date(2026, 12, 5),
                    category=ExpenseCategory.PACKAGING,
                    description="Kantong kertas & pita",
                    amount=Decimal("25000.00"),
                    payment_method=ExpensePaymentMethod.CASH,
                    idempotency_key="exp-1",
                ),
            )
            exp_void = svc.create_expense(
                actor,
                CreateExpenseRequest(
                    expense_date=date(2026, 12, 5),
                    category=ExpenseCategory.OTHER,
                    description="Salah catat",
                    amount=Decimal("50000.00"),
                ),
            )
            svc.void_expense(actor, exp_void.id, VoidExpenseRequest(reason="Input ganda"))

            # Empty period returns clean zeros without errors
            empty_sum = svc.get_sales_summary(
                actor,
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 1),
            )
            assert empty_sum.verified_transaction_count == 0
            assert empty_sum.net_sales == Decimal("0.00")

            # Prepare daily report for 2026-12-05
            rep = svc.prepare_report(
                actor,
                PrepareFinancialReportRequest(
                    report_type=FinancialReportType.DAILY,
                    period_start=date(2026, 12, 5),
                    period_end=date(2026, 12, 5),
                    idempotency_key="rep-daily-20261205",
                ),
            )
            assert rep.status == FinancialReportStatus.DRAFT
            assert rep.verified_transaction_count == 1
            assert rep.excluded_unverified_transaction_count == 1  # unpaid_sale excluded!
            assert rep.gross_sales == Decimal("250000.00")
            assert rep.net_sales == Decimal("250000.00")
            assert rep.digital_payments_received == Decimal("250000.00")
            assert rep.cash_payments_received == Decimal("0.00")
            assert rep.store_owned_net_sales == Decimal("100000.00")
            assert rep.consignment_net_sales == Decimal("150000.00")
            assert rep.store_owned_cogs == Decimal("60000.00")
            assert rep.cogs_completeness_status == COGSCompletenessStatus.COMPLETE
            assert rep.supplier_entitlement_total == Decimal("120000.00")
            assert rep.store_consignment_commission == Decimal("30000.00")
            assert rep.gross_profit == Decimal("70000.00")
            assert rep.total_operating_expenses == Decimal("25000.00")
            assert rep.estimated_net_profit == Decimal("45000.00")
            assert len(rep.settlement_statements) == 1
            st = rep.settlement_statements[0]
            assert st.status == SettlementStatus.DRAFT
            assert st.supplier_entitlement_amount == Decimal("120000.00")

            # Settlement CANNOT be finalized before report approval!
            with pytest.raises(SettlementRequiresApprovedReportError):
                svc.record_settlement(
                    actor,
                    st.id,
                    RecordSettlementRequest(settlement_method=SettlementMethod.CASH),
                )

            # Approve report -> statement transitions to ready_for_settlement
            approved = svc.approve_report(
                actor,
                rep.id,
                ApproveFinancialReportRequest(approval_note="Siap tutup harian"),
            )
            assert approved.status == FinancialReportStatus.APPROVED
            assert approved.approved_by == owner.id
            assert approved.settlement_statements[0].status == SettlementStatus.READY_FOR_SETTLEMENT

            # Approved report is immutable in place
            with pytest.raises(ReportImmutableError):
                svc.refresh_draft_report(actor, approved.id)

            # Record supplier settlement AFTER approval succeeds!
            settled = svc.record_settlement(
                actor,
                st.id,
                RecordSettlementRequest(
                    settlement_method=SettlementMethod.BANK_TRANSFER_MANUAL,
                    settlement_reference="TRF-BRI-8899",
                    settlement_note="Transfer manual ke pemasok",
                ),
            )
            assert settled.status == SettlementStatus.SETTLED
            assert settled.settlement_reference == "TRF-BRI-8899"

            # Exports: CSV (formula neutralized + BOM) & PDF (valid PDF 1.4 structure)
            csv_bytes, csv_mime, csv_name = svc.export_report(
                actor, approved.id, export_format=ReportExportFormat.CSV
            )
            assert csv_mime == "text/csv; charset=utf-8"
            assert csv_name.endswith(".csv")
            assert csv_bytes.startswith(b"\xef\xbb\xbf")
            csv_text = csv_bytes.decode("utf-8-sig")
            assert "45000.00" in csv_text
            assert "'=FormulaInjected Bakpia" in csv_text  # formula prefix strictly neutralized

            pdf_bytes, pdf_mime, pdf_name = svc.export_report(
                actor, approved.id, export_format=ReportExportFormat.PDF
            )
            assert pdf_mime == "application/pdf"
            assert pdf_name.endswith(".pdf")
            assert pdf_bytes.startswith(b"%PDF-1.4")
            assert b"xref" in pdf_bytes
            assert pdf_bytes.rstrip().endswith(b"%%EOF")
            assert b"STATUS: APPROVED" in pdf_bytes

            # Auditable post-approval revision creates v2 draft and supersedes v1 safely
            revised = svc.revise_approved_report(
                actor,
                approved.id,
                ReviseApprovedReportRequest(reason="Penambahan nota biaya operasional terlambat"),
            )
            assert revised.version == 2
            assert revised.parent_report_id == approved.id
            assert revised.status == FinancialReportStatus.DRAFT
            # Flags warning because v1 had an already-settled supplier statement!
            assert any(
                w["code"] == "PRIOR_STATEMENT_ALREADY_SETTLED"
                for w in revised.data_quality_warnings
            )
            old_reloaded = svc.get_report(actor, approved.id)
            assert old_reloaded.status == FinancialReportStatus.SUPERSEDED
            assert old_reloaded.superseded_by_report_id == revised.id
    finally:
        engine.dispose()
