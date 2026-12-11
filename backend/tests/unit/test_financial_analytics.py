"""Comprehensive unit tests for Financial Intelligence Dashboard BI engine & APIs."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.dependencies import AuthContext
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import (
    AuditLog,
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
from app.modules.financial.analytics_schemas import (
    AnalyticsGranularity,
    AnalyticsPeriodMode,
    InputSourceFilter,
    ProductSortMetric,
    StockSourceFilter,
)
from app.modules.financial.calculation_engine import FinancialCalculationEngine
from app.modules.financial.enums import (
    ExpenseCategory,
    ExpensePaymentMethod,
    ReportExportFormat,
)
from app.modules.financial.schemas import CreateExpenseRequest, VoidExpenseRequest
from app.modules.financial.service import FinancialService
from app.shared.exceptions.base import ForbiddenError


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


def _actor(user: User, role: UserRole) -> AuthContext:
    return AuthContext(
        user_id=user.id,
        session_id=uuid.uuid4(),
        store_id=user.store_id,
        supplier_id=None,
        role=role,
        email=user.email,
        full_name=user.full_name,
        is_active=True,
        permissions=frozenset(get_permissions_for_role(role)),
    )


def _seed_rich_store(db):
    """Seed deterministic multi-period store data (Nov & Dec 2026, Asia/Jakarta)."""
    store = Store(
        name="Toko Oleh-Oleh Nusantara",
        status="active",
        timezone="Asia/Jakarta",
    )
    db.add(store)
    db.flush()

    owner = User(
        store_id=store.id,
        email="owner_bi@kulakan.id",
        full_name="Pemilik BI",
        password_hash="hashed",
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    cashier = User(
        store_id=store.id,
        email="kasir_bi@kulakan.id",
        full_name="Kasir BI",
        password_hash="hashed",
        role=UserRole.CASHIER.value,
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
        name="Bakpia Pathok",
        normalized_name="bakpia pathok",
        category="Bakpia",
        unit="kotak",
        sale_price=Decimal("30000.00"),
        status="active",
    )
    p_zero = Product(
        store_id=store.id,
        name="Keripik Tempe Zero",
        normalized_name="keripik tempe zero",
        category="Camilan",
        unit="pak",
        sale_price=Decimal("18000.00"),
        status="active",
    )
    supplier = Supplier(
        store_id=store.id,
        supplier_code="SUP-BI-01",
        name="=CMD|Bakpia UMKM",  # Tests CSV formula neutralization in analytics export
        normalized_name="cmd bakpia umkm",
        cooperation_status="active",
    )
    db.add_all([owner, cashier, p_owned, p_consign, p_zero, supplier])
    db.flush()

    agreement = ConsignmentAgreement(
        store_id=store.id,
        supplier_id=supplier.id,
        agreement_number="AGR-BI-01",
        terms_summary="80% pemasok, 20% toko, retur potong penjualan",
        terms_data={
            "supplier_percentage": 80,
            "store_commission_percentage": 20,
            "return_policy": "deduct_from_sales",
            "damage_policy": "supplier_bears_loss",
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
        receipt_number="RCP-BI-01",
        received_at=datetime(2026, 11, 1, 2, 0, tzinfo=UTC),
        status="confirmed",
        inventory_posting_status="posted",
    )
    db.add(receipt)
    db.flush()

    rcp_item = ConsignmentReceiptItem(
        receipt_id=receipt.id,
        product_id=p_consign.id,
        line_number=1,
        quantity=50,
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
        batch_code="BTH-BI-OWN-01",
        source_type="store_owned",
        product_name_snapshot=p_owned.name,
        unit_snapshot=p_owned.unit,
        received_at=datetime(2026, 11, 1, 1, 0, tzinfo=UTC),
        initial_quantity=50,
        remaining_quantity=40,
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
        batch_code="BTH-BI-CNS-01",
        source_type="consignment",
        product_name_snapshot=p_consign.name,
        unit_snapshot=p_consign.unit,
        received_at=datetime(2026, 11, 1, 2, 0, tzinfo=UTC),
        initial_quantity=50,
        remaining_quantity=43,
        expiration_status="not_applicable",
        status="active",
    )
    db.add_all([b_owned, b_consign])
    db.flush()

    # ---- Current period (Dec 2026) ----
    # Sale 1 (Dec 5, 11:00 WIB): Manual QRIS — 4x Kopi (100k) + 5x Bakpia (150k) = 250k
    t_dec5 = datetime(2026, 12, 5, 4, 0, tzinfo=UTC)
    s1 = Sale(
        store_id=store.id,
        cashier_id=owner.id,
        transaction_number="TRX-20261205-0001",
        status="paid",
        input_source="manual",
        transaction_date=t_dec5,
        subtotal=Decimal("250000.00"),
        grand_total=Decimal("250000.00"),
        stock_deduction_status="deducted",
        paid_at=t_dec5,
        payment_method="qris",
    )
    # Sale 2 (Dec 6, 15:00 WIB): Voice Cash with 10k discount — 4x Kopi (100k gross -> 90k net)
    t_dec6 = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)
    s2 = Sale(
        store_id=store.id,
        cashier_id=owner.id,
        transaction_number="TRX-20261206-0001",
        status="paid",
        input_source="voice",
        transaction_date=t_dec6,
        subtotal=Decimal("100000.00"),
        grand_total=Decimal("90000.00"),
        stock_deduction_status="deducted",
        paid_at=t_dec6,
        payment_method="cash",
    )
    # Sale 3 (Dec 6): Unverified awaiting_payment -> MUST BE EXCLUDED from revenue KPIs
    s_unpaid = Sale(
        store_id=store.id,
        cashier_id=owner.id,
        transaction_number="TRX-20261206-9001",
        status="awaiting_payment",
        input_source="manual",
        transaction_date=t_dec6,
        subtotal=Decimal("500000.00"),
        grand_total=Decimal("500000.00"),
        payment_method="qris",
    )
    # Sale 4 (Dec 6): Status mismatch (sale paid, payment pending) -> MUST BE EXCLUDED
    s_mismatch = Sale(
        store_id=store.id,
        cashier_id=owner.id,
        transaction_number="TRX-20261206-9002",
        status="paid",
        input_source="manual",
        transaction_date=t_dec6,
        subtotal=Decimal("300000.00"),
        grand_total=Decimal("300000.00"),
        paid_at=t_dec6,
        payment_method="qris",
    )
    # ---- Previous period (Nov 2026) ----
    # Sale Prev (Nov 10, 10:00 WIB): 2x Kopi (50k) + 2x Bakpia (60k) = 110k
    t_nov10 = datetime(2026, 11, 10, 3, 0, tzinfo=UTC)
    s_prev = Sale(
        store_id=store.id,
        cashier_id=owner.id,
        transaction_number="TRX-20261110-0001",
        status="paid",
        input_source="manual",
        transaction_date=t_nov10,
        subtotal=Decimal("110000.00"),
        grand_total=Decimal("110000.00"),
        stock_deduction_status="deducted",
        paid_at=t_nov10,
        payment_method="cash",
    )
    db.add_all([s1, s2, s_unpaid, s_mismatch, s_prev])
    db.flush()

    db.add_all(
        [
            SaleItem(
                sale_id=s1.id,
                product_id=p_owned.id,
                line_number=1,
                product_name_snapshot=p_owned.name,
                product_category_snapshot=p_owned.category,
                unit_snapshot=p_owned.unit,
                quantity=4,
                unit_price_snapshot=Decimal("25000.00"),
                subtotal=Decimal("100000.00"),
                item_source="manual",
            ),
            SaleItem(
                sale_id=s1.id,
                product_id=p_consign.id,
                line_number=2,
                product_name_snapshot=p_consign.name,
                product_category_snapshot=p_consign.category,
                unit_snapshot=p_consign.unit,
                quantity=5,
                unit_price_snapshot=Decimal("30000.00"),
                subtotal=Decimal("150000.00"),
                item_source="manual",
            ),
            SaleItem(
                sale_id=s2.id,
                product_id=p_owned.id,
                line_number=1,
                product_name_snapshot=p_owned.name,
                product_category_snapshot=p_owned.category,
                unit_snapshot=p_owned.unit,
                quantity=4,
                unit_price_snapshot=Decimal("25000.00"),
                subtotal=Decimal("100000.00"),
                item_source="voice",
            ),
            SaleItem(
                sale_id=s_unpaid.id,
                product_id=p_owned.id,
                line_number=1,
                product_name_snapshot=p_owned.name,
                product_category_snapshot=p_owned.category,
                unit_snapshot=p_owned.unit,
                quantity=20,
                unit_price_snapshot=Decimal("25000.00"),
                subtotal=Decimal("500000.00"),
                item_source="manual",
            ),
            SaleItem(
                sale_id=s_prev.id,
                product_id=p_owned.id,
                line_number=1,
                product_name_snapshot=p_owned.name,
                product_category_snapshot=p_owned.category,
                unit_snapshot=p_owned.unit,
                quantity=2,
                unit_price_snapshot=Decimal("25000.00"),
                subtotal=Decimal("50000.00"),
                item_source="manual",
            ),
            SaleItem(
                sale_id=s_prev.id,
                product_id=p_consign.id,
                line_number=2,
                product_name_snapshot=p_consign.name,
                product_category_snapshot=p_consign.category,
                unit_snapshot=p_consign.unit,
                quantity=2,
                unit_price_snapshot=Decimal("30000.00"),
                subtotal=Decimal("60000.00"),
                item_source="manual",
            ),
        ]
    )

    db.add_all(
        [
            Payment(
                store_id=store.id,
                sale_id=s1.id,
                provider="midtrans",
                payment_method="qris",
                amount=Decimal("250000.00"),
                status="paid",
                paid_at=t_dec5,
            ),
            Payment(
                store_id=store.id,
                sale_id=s_unpaid.id,
                provider="midtrans",
                payment_method="qris",
                amount=Decimal("500000.00"),
                status="pending",
            ),
            Payment(
                store_id=store.id,
                sale_id=s_mismatch.id,
                provider="midtrans",
                payment_method="qris",
                amount=Decimal("300000.00"),
                status="pending",
            ),
        ]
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
                quantity_before=50,
                quantity_after=46,
                reference_type="sale",
                reference_id=str(s1.id),
                created_at=t_dec5,
            ),
            StockMovement(
                store_id=store.id,
                batch_id=b_consign.id,
                product_id=p_consign.id,
                supplier_id=supplier.id,
                movement_type="sale_deduction",
                quantity_change=-5,
                quantity_before=50,
                quantity_after=45,
                reference_type="sale",
                reference_id=str(s1.id),
                created_at=t_dec5,
            ),
            StockMovement(
                store_id=store.id,
                batch_id=b_owned.id,
                product_id=p_owned.id,
                supplier_id=None,
                movement_type="sale_deduction",
                quantity_change=-4,
                quantity_before=46,
                quantity_after=42,
                reference_type="sale",
                reference_id=str(s2.id),
                created_at=t_dec6,
            ),
            # Customer return of 1 consignment unit on Dec 6 (-30k sales, -24k supplier, -6k comm)
            StockMovement(
                store_id=store.id,
                batch_id=b_consign.id,
                product_id=p_consign.id,
                supplier_id=supplier.id,
                movement_type="customer_return",
                quantity_change=1,
                quantity_before=45,
                quantity_after=46,
                reference_type="return",
                reference_id="RET-BI-01",
                created_at=t_dec6,
            ),
            # Previous month stock deductions
            StockMovement(
                store_id=store.id,
                batch_id=b_owned.id,
                product_id=p_owned.id,
                supplier_id=None,
                movement_type="sale_deduction",
                quantity_change=-2,
                quantity_before=42,
                quantity_after=40,
                reference_type="sale",
                reference_id=str(s_prev.id),
                created_at=t_nov10,
            ),
            StockMovement(
                store_id=store.id,
                batch_id=b_consign.id,
                product_id=p_consign.id,
                supplier_id=supplier.id,
                movement_type="sale_deduction",
                quantity_change=-2,
                quantity_before=46,
                quantity_after=44,
                reference_type="sale",
                reference_id=str(s_prev.id),
                created_at=t_nov10,
            ),
        ]
    )
    db.commit()

    owner_ctx = _actor(owner, UserRole.STORE_OWNER)
    cashier_ctx = _actor(cashier, UserRole.CASHIER)
    svc = FinancialService(db)

    # Dec expenses: 40k utilities + 15k packaging = 55k (plus 1 voided 99k excluded!)
    svc.create_expense(
        owner_ctx,
        CreateExpenseRequest(
            expense_date=date(2026, 12, 5),
            category=ExpenseCategory.UTILITIES,
            description="Listrik toko",
            amount=Decimal("40000.00"),
            payment_method=ExpensePaymentMethod.CASH,
        ),
    )
    svc.create_expense(
        owner_ctx,
        CreateExpenseRequest(
            expense_date=date(2026, 12, 6),
            category=ExpenseCategory.PACKAGING,
            description="Kardus oleh-oleh",
            amount=Decimal("15000.00"),
            payment_method=ExpensePaymentMethod.CASH,
        ),
    )
    to_void = svc.create_expense(
        owner_ctx,
        CreateExpenseRequest(
            expense_date=date(2026, 12, 6),
            category=ExpenseCategory.OTHER,
            description="Salah input",
            amount=Decimal("99000.00"),
            payment_method=ExpensePaymentMethod.CASH,
        ),
    )
    svc.void_expense(owner_ctx, to_void.id, VoidExpenseRequest(reason="Duplikat catatan"))

    # Nov expense: 20k utilities (lower than Dec 55k -> Dec expense delta is UP / NEGATIVE!)
    svc.create_expense(
        owner_ctx,
        CreateExpenseRequest(
            expense_date=date(2026, 11, 10),
            category=ExpenseCategory.UTILITIES,
            description="Listrik Nov",
            amount=Decimal("20000.00"),
            payment_method=ExpensePaymentMethod.CASH,
        ),
    )

    return {
        "store": store,
        "owner_ctx": owner_ctx,
        "cashier_ctx": cashier_ctx,
        "p_owned": p_owned,
        "p_consign": p_consign,
        "p_zero": p_zero,
        "supplier": supplier,
        "svc": svc,
    }


@pytest.mark.unit
def test_analytics_parity_with_canonical_calculation_engine() -> None:
    engine, sf = _create_db()
    try:
        with sf() as db:
            fx = _seed_rich_store(db)
            svc: FinancialService = fx["svc"]
            owner_ctx: AuthContext = fx["owner_ctx"]
            store: Store = fx["store"]

            canon = FinancialCalculationEngine(db).compute(
                store_id=store.id,
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
            )
            bi = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                compare=True,
            )

            # Exact cent-for-cent parity against FinancialCalculationEngine
            assert bi.profitability.gross_sales == canon.gross_sales == Decimal("350000.00")
            assert bi.profitability.discount_total == canon.discount_total == Decimal("10000.00")
            assert (
                bi.profitability.returns_adjustment_total
                == canon.returns_adjustment_total
                == Decimal("30000.00")
            )
            assert bi.profitability.net_sales == canon.net_sales == Decimal("310000.00")
            assert (
                bi.profitability.store_owned_net_sales
                == canon.store_owned_net_sales
                == Decimal("190000.00")
            )
            assert (
                bi.profitability.consignment_net_sales
                == canon.consignment_net_sales
                == Decimal("120000.00")
            )
            assert (
                bi.profitability.store_owned_cogs == canon.store_owned_cogs == Decimal("120000.00")
            )
            assert (
                bi.profitability.supplier_entitlement_total
                == canon.supplier_entitlement_total
                == Decimal("96000.00")
            )
            assert (
                bi.profitability.store_consignment_commission
                == canon.store_consignment_commission
                == Decimal("24000.00")
            )
            # Gross profit = (190k - 120k) + 24k = 94k
            assert bi.profitability.gross_profit == canon.gross_profit == Decimal("94000.00")
            assert (
                bi.profitability.total_operating_expenses
                == canon.total_operating_expenses
                == Decimal("55000.00")
            )
            # Est net profit = 94k - 55k = 39k
            assert (
                bi.profitability.estimated_net_profit
                == canon.estimated_net_profit
                == Decimal("39000.00")
            )
            assert bi.verified_transaction_count == canon.verified_transaction_count == 2
            assert bi.excluded_unverified_transaction_count == 2
            assert bi.total_units_sold == canon.total_units_sold == 13

            # Explicit supplier entitlement separation inside profitability waterfall
            wf_keys = [step.key for step in bi.profitability.waterfall]
            assert wf_keys == [
                "net_sales",
                "cogs",
                "supplier_entitlement",
                "gross_profit",
                "operating_expenses",
                "estimated_net_profit",
            ]
            wf_by_key = {step.key: step for step in bi.profitability.waterfall}
            assert wf_by_key["supplier_entitlement"].amount == Decimal("96000.00")
            assert wf_by_key["operating_expenses"].amount == Decimal("55000.00")
            assert wf_by_key["gross_profit"].running_end == Decimal("94000.00")
            assert wf_by_key["estimated_net_profit"].running_end == Decimal("39000.00")
            assert any(w.code == "PAYMENT_STATUS_MISMATCH" for w in bi.warnings)
    finally:
        engine.dispose()


@pytest.mark.unit
def test_period_modes_comparison_deltas_and_honest_expense_polarity() -> None:
    engine, sf = _create_db()
    try:
        with sf() as db:
            fx = _seed_rich_store(db)
            svc: FinancialService = fx["svc"]
            owner_ctx: AuthContext = fx["owner_ctx"]

            daily = svc.get_analytics(
                owner_ctx, mode=AnalyticsPeriodMode.DAILY, anchor_date=date(2026, 12, 5)
            )
            assert daily.period.granularity == AnalyticsGranularity.HOUR
            assert len(daily.sales_trend) == 24
            assert daily.profitability.net_sales == Decimal("250000.00")

            weekly = svc.get_analytics(
                owner_ctx, mode=AnalyticsPeriodMode.WEEKLY, anchor_date=date(2026, 12, 6)
            )
            assert weekly.period.granularity == AnalyticsGranularity.DAY
            assert len(weekly.sales_trend) == 7

            monthly_day = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                monthly_granularity="day",
                compare=True,
            )
            assert monthly_day.period.granularity == AnalyticsGranularity.DAY
            assert len(monthly_day.sales_trend) == 31

            # Honest polarity: rising expenses (20k -> 55k) & COGS (30k -> 120k) are NEGATIVE!
            kpi_map = {k.key: k for k in monthly_day.kpis}
            assert len(kpi_map) == 8
            assert kpi_map["net_sales"].direction == "up"
            assert kpi_map["net_sales"].sentiment == "positive"
            assert kpi_map["operating_expenses"].is_higher_better is False
            assert kpi_map["operating_expenses"].direction == "up"
            assert kpi_map["operating_expenses"].sentiment == "negative"
            assert kpi_map["operating_expenses"].previous_value == Decimal("20000.00")
            assert kpi_map["cogs"].is_higher_better is False
            assert kpi_map["cogs"].direction == "up"
            assert kpi_map["cogs"].sentiment == "negative"

            monthly_wk = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                monthly_granularity="week",
            )
            assert monthly_wk.period.granularity == AnalyticsGranularity.WEEK
            assert len(monthly_wk.sales_trend) == 5

            yearly = svc.get_analytics(
                owner_ctx, mode=AnalyticsPeriodMode.YEARLY, anchor_date=date(2026, 12, 6)
            )
            assert yearly.period.granularity == AnalyticsGranularity.MONTH
            assert len(yearly.sales_trend) == 12
            assert yearly.profitability.net_sales == Decimal("420000.00")

            custom = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.CUSTOM,
                period_start=date(2026, 12, 5),
                period_end=date(2026, 12, 6),
            )
            assert custom.period.period_start == date(2026, 12, 5)
            assert custom.period.period_end == date(2026, 12, 6)
            assert len(custom.sales_trend) == 2
    finally:
        engine.dispose()


@pytest.mark.unit
def test_empty_period_zero_division_safety_and_zero_sale_products() -> None:
    engine, sf = _create_db()
    try:
        with sf() as db:
            fx = _seed_rich_store(db)
            svc: FinancialService = fx["svc"]
            owner_ctx: AuthContext = fx["owner_ctx"]

            empty = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 1, 15),
                include_zero_sales=True,
            )
            assert empty.verified_transaction_count == 0
            assert empty.gross_profit_margin_pct is None
            assert empty.estimated_net_profit_margin_pct is None
            kpi_map = {k.key: k for k in empty.kpis}
            assert kpi_map["aov"].value is None
            assert empty.zero_sale_products_count == 3
            assert len(empty.lowest_products) == 3
            assert all(r.is_zero_sale for r in empty.lowest_products)

            no_zero = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 1, 15),
                include_zero_sales=False,
            )
            assert no_zero.lowest_products == []
    finally:
        engine.dispose()


@pytest.mark.unit
def test_global_filters_and_expenses_scope_disclosure() -> None:
    engine, sf = _create_db()
    try:
        with sf() as db:
            fx = _seed_rich_store(db)
            svc: FinancialService = fx["svc"]
            owner_ctx: AuthContext = fx["owner_ctx"]

            voice_only = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                input_source=InputSourceFilter.VOICE,
            )
            assert voice_only.verified_transaction_count == 1
            assert voice_only.profitability.net_sales == Decimal("90000.00")
            assert voice_only.filters.expenses_scope == "store_period"

            consign_only = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                stock_source=StockSourceFilter.CONSIGNMENT,
                supplier_id=fx["supplier"].id,
            )
            assert consign_only.filters.item_level_filtered is True
            assert consign_only.filters.expenses_scope == "store_level_unallocated"
            assert consign_only.profitability.store_owned_net_sales == Decimal("0.00")
            assert consign_only.profitability.consignment_net_sales == Decimal("120000.00")
            assert consign_only.consignment.total_supplier_entitlement == Decimal("96000.00")
            assert consign_only.consignment.total_store_commission == Decimal("24000.00")

            rev_sorted = svc.get_analytics(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                category="Minuman",
                product_sort=ProductSortMetric.REVENUE,
            )
            assert len(rev_sorted.top_products) == 1
            assert rev_sorted.top_products[0].product_name == "Kopi Merapi"
            assert rev_sorted.top_products[0].units_sold == 8
    finally:
        engine.dispose()


@pytest.mark.unit
def test_drilldown_transactions_pagination_search_sort_and_bucket() -> None:
    engine, sf = _create_db()
    try:
        with sf() as db:
            fx = _seed_rich_store(db)
            svc: FinancialService = fx["svc"]
            owner_ctx: AuthContext = fx["owner_ctx"]

            all_rows = svc.list_drilldown_transactions(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                tx_status="all",
                sort_by="net_sales",
                sort_order="desc",
            )
            assert all_rows.total == 3  # 2 verified paid + 1 awaiting_payment
            assert all_rows.filtered_verified_count == 2
            assert all_rows.filtered_verified_net_sales == Decimal("340000.00")

            pending_only = svc.list_drilldown_transactions(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                tx_status="awaiting_payment",
            )
            assert pending_only.total == 1
            assert pending_only.items[0].included_in_revenue is False

            bucket_dec5 = svc.list_drilldown_transactions(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                bucket_key="2026-12-05",
            )
            assert bucket_dec5.total == 1
            assert bucket_dec5.items[0].transaction_number == "TRX-20261205-0001"

            searched = svc.list_drilldown_transactions(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                search="bakpia",
            )
            assert searched.total == 1
            assert searched.items[0].transaction_number == "TRX-20261205-0001"

            page2 = svc.list_drilldown_transactions(
                owner_ctx,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                sort_by="date",
                sort_order="asc",
                offset=1,
                limit=1,
            )
            assert page2.total == 2
            assert len(page2.items) == 1
            assert page2.items[0].transaction_number == "TRX-20261206-0001"
    finally:
        engine.dispose()


@pytest.mark.unit
def test_filtered_analytics_exports_csv_pdf_audit_and_rbac() -> None:
    engine, sf = _create_db()
    try:
        with sf() as db:
            fx = _seed_rich_store(db)
            svc: FinancialService = fx["svc"]
            owner_ctx: AuthContext = fx["owner_ctx"]
            cashier_ctx: AuthContext = fx["cashier_ctx"]

            # RBAC: cashier cannot access financial analytics, drilldown, or export
            with pytest.raises(ForbiddenError):
                svc.get_analytics(cashier_ctx)
            with pytest.raises(ForbiddenError):
                svc.list_drilldown_transactions(cashier_ctx)
            with pytest.raises(ForbiddenError):
                svc.export_analytics(cashier_ctx, export_format=ReportExportFormat.CSV)

            # CSV export: UTF-8 BOM + formula-injection neutralization
            csv_bytes, csv_ct, csv_name = svc.export_analytics(
                owner_ctx,
                export_format=ReportExportFormat.CSV,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
            )
            assert csv_ct.startswith("text/csv")
            assert csv_name.endswith(".csv")
            assert csv_bytes.startswith(b"\xef\xbb\xbf")
            csv_text = csv_bytes.decode("utf-8-sig")
            assert "310000.00" in csv_text
            assert "'=CMD|Bakpia UMKM" in csv_text

            # PDF export: valid PDF 1.4 header
            pdf_bytes, pdf_ct, pdf_name = svc.export_analytics(
                owner_ctx,
                export_format=ReportExportFormat.PDF,
                mode=AnalyticsPeriodMode.MONTHLY,
                anchor_date=date(2026, 12, 6),
                supplier_id=fx["supplier"].id,
            )
            assert pdf_ct == "application/pdf"
            assert pdf_name.endswith(".pdf")
            assert pdf_bytes.startswith(b"%PDF-1.4")

            # Audit trail captured both exports
            audit_rows = list(
                db.scalars(
                    select(AuditLog).where(AuditLog.action == "financial.analytics.exported")
                ).all()
            )
            assert len(audit_rows) == 2
    finally:
        engine.dispose()
