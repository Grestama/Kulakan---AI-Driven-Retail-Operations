"""Comprehensive Phase 13 unit & API isolation tests for Supplier Portal & QR Identity Gate."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.core.security.tokens import create_access_token
from app.db.models import (
    AuditLog,
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    ConsignmentReceiptItem,
    FinancialReport,
    InventoryBatch,
    Payment,
    Product,
    Sale,
    SaleItem,
    StockMovement,
    Store,
    Supplier,
    SupplierProduct,
    SupplierQRIdentity,
    SupplierSettlementStatement,
    User,
    UserSession,
)
from app.integrations.supplier_qr.validator import (
    InvalidSupplierQRPayloadError,
    build_supplier_qr_payload,
)
from app.main import create_app
from app.modules.suppliers.exceptions import (
    RevokedSupplierQRError,
    SupplierProductNotFoundError,
)
from app.modules.suppliers.portal_schemas import SupplierPortalPeriodPreset
from app.modules.suppliers.portal_service import SupplierPortalService
from app.shared.dependencies.database import get_db_session, get_settings_dependency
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


def _make_actor(user: User, role: UserRole, supplier_id: uuid.UUID | None = None) -> AuthContext:
    return AuthContext(
        user_id=user.id,
        session_id=uuid.uuid4(),
        store_id=user.store_id,
        supplier_id=supplier_id,
        role=role,
        email=user.email,
        full_name=user.full_name,
        is_active=True,
        permissions=frozenset(get_permissions_for_role(role)),
    )


def _seed_dual_supplier_store(db):
    """Seed one active store with Owner, Supplier A (active QR), Supplier B (active QR)."""
    store = Store(
        id=uuid.uuid4(),
        name="Toko Oleh-Oleh Malioboro",
        status="active",
        timezone="Asia/Jakarta",
        expiry_warning_days=5,
    )
    owner = User(
        id=uuid.uuid4(),
        store_id=store.id,
        email="owner@malioboro.id",
        full_name="Pemilik Toko",
        password_hash=hash_password("StrongPass123!"),
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    user_a = User(
        id=uuid.uuid4(),
        store_id=store.id,
        email="busari@umkm.id",
        full_name="Bu Sari",
        password_hash=hash_password("StrongPass123!"),
        role=UserRole.SUPPLIER.value,
        is_active=True,
    )
    user_b = User(
        id=uuid.uuid4(),
        store_id=store.id,
        email="pakharjo@umkm.id",
        full_name="Pak Harjo",
        password_hash=hash_password("StrongPass123!"),
        role=UserRole.SUPPLIER.value,
        is_active=True,
    )
    qr_code_a = "SUPA_OPAQUE_TOKEN_1234567890ABCDEF"
    qr_code_a_old = "SUPA_REVOKED_TOKEN_9876543210ZYXWV"
    qr_code_b = "SUPB_OPAQUE_TOKEN_1122334455667788"

    sup_a = Supplier(
        id=uuid.uuid4(),
        store_id=store.id,
        user_id=user_a.id,
        supplier_code="SUP-A01",
        name="Bakpia Bu Sari",
        normalized_name="bakpia bu sari",
        contact_person="Ibu Sari",
        phone="081200001111",
        email="busari@umkm.id",
        address="Jl. Pathok No. 10 Yogyakarta",
        cooperation_status="active",
        qr_code_id=qr_code_a,
        qr_is_active=True,
        created_by=owner.id,
    )
    sup_b = Supplier(
        id=uuid.uuid4(),
        store_id=store.id,
        user_id=user_b.id,
        supplier_code="SUP-B02",
        name="Geplak Pak Harjo",
        normalized_name="geplak pak harjo",
        contact_person="Pak Harjo",
        phone="081200002222",
        email="pakharjo@umkm.id",
        cooperation_status="active",
        qr_code_id=qr_code_b,
        qr_is_active=True,
        created_by=owner.id,
    )
    db.add(store)
    db.flush()
    db.add_all([owner, user_a, user_b])
    db.flush()
    db.add_all([sup_a, sup_b])
    db.flush()

    qr_a_old = SupplierQRIdentity(
        store_id=store.id,
        supplier_id=sup_a.id,
        qr_code_id=qr_code_a_old,
        payload_version="V1",
        is_active=False,
        issued_at=datetime(2026, 11, 1, 2, 0, tzinfo=UTC),
        revoked_at=datetime(2026, 11, 15, 2, 0, tzinfo=UTC),
        revoked_reason="regenerated",
    )
    qr_a = SupplierQRIdentity(
        store_id=store.id,
        supplier_id=sup_a.id,
        qr_code_id=qr_code_a,
        payload_version="V1",
        is_active=True,
        issued_at=datetime(2026, 11, 15, 2, 0, tzinfo=UTC),
    )
    qr_b = SupplierQRIdentity(
        store_id=store.id,
        supplier_id=sup_b.id,
        qr_code_id=qr_code_b,
        payload_version="V1",
        is_active=True,
        issued_at=datetime(2026, 11, 15, 2, 0, tzinfo=UTC),
    )

    prod_a = Product(
        id=uuid.uuid4(),
        store_id=store.id,
        name="Bakpia Kacang Hijau",
        normalized_name="bakpia kacang hijau",
        category="Oleh-Oleh",
        unit="kotak",
        sale_price=Decimal("40000.00"),
        status="active",
    )
    prod_b = Product(
        id=uuid.uuid4(),
        store_id=store.id,
        name="Geplak Bantul",
        normalized_name="geplak bantul",
        category="Oleh-Oleh",
        unit="pak",
        sale_price=Decimal("25000.00"),
        status="active",
    )
    prod_store = Product(
        id=uuid.uuid4(),
        store_id=store.id,
        name="Kopi Merapi Toko",
        normalized_name="kopi merapi toko",
        category="Minuman",
        unit="bungkus",
        sale_price=Decimal("50000.00"),
        status="active",
    )
    db.add_all([qr_a_old, qr_a, qr_b, prod_a, prod_b, prod_store])
    db.flush()

    db.add_all(
        [
            SupplierProduct(
                store_id=store.id,
                supplier_id=sup_a.id,
                product_id=prod_a.id,
                relationship_status="active",
            ),
            SupplierProduct(
                store_id=store.id,
                supplier_id=sup_b.id,
                product_id=prod_b.id,
                relationship_status="active",
            ),
        ]
    )

    # Active agreement (80% supplier / 20% store) + Draft agreement (MUST be hidden from supplier!)
    ag_a = ConsignmentAgreement(
        id=uuid.uuid4(),
        store_id=store.id,
        supplier_id=sup_a.id,
        agreement_number="AGR-A-001",
        terms_summary="Bagi hasil 80% pemasok, 20% komisi toko",
        terms_data={
            "supplier_percentage": 80,
            "store_commission_percentage": 20,
            "damage_policy": "supplier_bears_loss",
            "return_policy": "deduct_from_sales",
            "discount_policy": "shared_proportionally",
        },
        effective_from=date(2026, 1, 1),
        status="active",
        version=1,
    )
    ag_a_draft = ConsignmentAgreement(
        id=uuid.uuid4(),
        store_id=store.id,
        supplier_id=sup_a.id,
        agreement_number="AGR-A-DRAFT",
        terms_summary="Internal draft negotiation",
        terms_data={"supplier_percentage": 75},
        effective_from=date(2026, 12, 1),
        status="draft",
        version=2,
    )
    ag_b = ConsignmentAgreement(
        id=uuid.uuid4(),
        store_id=store.id,
        supplier_id=sup_b.id,
        agreement_number="AGR-B-001",
        terms_summary="Bagi hasil 70% pemasok",
        terms_data={"supplier_percentage": 70},
        effective_from=date(2026, 1, 1),
        status="active",
        version=1,
    )
    db.add_all([ag_a, ag_a_draft, ag_b])
    db.flush()

    recv_dt = datetime(2026, 12, 2, 3, 0, tzinfo=UTC)
    rec_a = ConsignmentReceipt(
        id=uuid.uuid4(),
        store_id=store.id,
        supplier_id=sup_a.id,
        agreement_id=ag_a.id,
        receipt_number="RCP-A-001",
        received_at=recv_dt,
        confirmed_at=recv_dt,
        status="confirmed",
        inventory_posting_status="posted",
    )
    rec_a_draft = ConsignmentReceipt(
        id=uuid.uuid4(),
        store_id=store.id,
        supplier_id=sup_a.id,
        agreement_id=ag_a.id,
        receipt_number="RCP-A-DRAFT",
        received_at=recv_dt,
        status="draft",
        inventory_posting_status="not_applicable",
    )
    rec_b = ConsignmentReceipt(
        id=uuid.uuid4(),
        store_id=store.id,
        supplier_id=sup_b.id,
        agreement_id=ag_b.id,
        receipt_number="RCP-B-001",
        received_at=recv_dt,
        confirmed_at=recv_dt,
        status="confirmed",
        inventory_posting_status="posted",
    )
    db.add_all([rec_a, rec_a_draft, rec_b])
    db.flush()

    ri_a = ConsignmentReceiptItem(
        id=uuid.uuid4(),
        receipt_id=rec_a.id,
        product_id=prod_a.id,
        line_number=1,
        quantity=20,
        product_name_snapshot=prod_a.name,
        unit_snapshot=prod_a.unit,
        batch_reference="LOT-A1",
        expiration_date=date(2026, 12, 10),
        expiration_status="known",
    )
    ri_b = ConsignmentReceiptItem(
        id=uuid.uuid4(),
        receipt_id=rec_b.id,
        product_id=prod_b.id,
        line_number=1,
        quantity=15,
        product_name_snapshot=prod_b.name,
        unit_snapshot=prod_b.unit,
        expiration_date=date(2026, 12, 20),
        expiration_status="known",
    )
    db.add_all([ri_a, ri_b])
    db.flush()

    batch_a = InventoryBatch(
        id=uuid.uuid4(),
        store_id=store.id,
        product_id=prod_a.id,
        supplier_id=sup_a.id,
        consignment_receipt_id=rec_a.id,
        consignment_receipt_item_id=ri_a.id,
        batch_code="BCH-A-01",
        source_type="consignment",
        batch_reference="LOT-A1",
        product_name_snapshot=prod_a.name,
        unit_snapshot=prod_a.unit,
        received_at=recv_dt,
        initial_quantity=20,
        remaining_quantity=11,  # 20 - 6 sold - 2 returned - 1 damaged = 11
        expiry_date=date(2026, 12, 10),
        expiration_status="known",
        status="active",
    )
    batch_b = InventoryBatch(
        id=uuid.uuid4(),
        store_id=store.id,
        product_id=prod_b.id,
        supplier_id=sup_b.id,
        consignment_receipt_id=rec_b.id,
        consignment_receipt_item_id=ri_b.id,
        batch_code="BCH-B-01",
        source_type="consignment",
        product_name_snapshot=prod_b.name,
        unit_snapshot=prod_b.unit,
        received_at=recv_dt,
        initial_quantity=15,
        remaining_quantity=10,
        expiry_date=date(2026, 12, 20),
        expiration_status="known",
        status="active",
    )
    db.add_all([batch_a, batch_b])
    db.flush()

    # Verified PAID sale: Supplier A (6x40k=240k), Supplier B (5x25k=125k), Store (2x50k=100k)
    sale_dt = datetime(2026, 12, 5, 5, 0, tzinfo=UTC)
    sale = Sale(
        id=uuid.uuid4(),
        store_id=store.id,
        cashier_id=owner.id,
        transaction_number="TRX-20261205-0001",
        status="paid",
        input_source="manual",
        transaction_date=sale_dt,
        paid_at=sale_dt,
        subtotal=Decimal("465000.00"),
        grand_total=Decimal("465000.00"),
        currency="IDR",
        stock_deduction_status="deducted",
        payment_method="qris",
    )
    db.add(sale)
    db.flush()

    db.add_all(
        [
            SaleItem(
                sale_id=sale.id,
                product_id=prod_a.id,
                line_number=1,
                product_name_snapshot=prod_a.name,
                product_category_snapshot=prod_a.category,
                unit_snapshot=prod_a.unit,
                quantity=6,
                unit_price_snapshot=Decimal("40000.00"),
                subtotal=Decimal("240000.00"),
                item_source="manual",
            ),
            SaleItem(
                sale_id=sale.id,
                product_id=prod_b.id,
                line_number=2,
                product_name_snapshot=prod_b.name,
                product_category_snapshot=prod_b.category,
                unit_snapshot=prod_b.unit,
                quantity=5,
                unit_price_snapshot=Decimal("25000.00"),
                subtotal=Decimal("125000.00"),
                item_source="manual",
            ),
            SaleItem(
                sale_id=sale.id,
                product_id=prod_store.id,
                line_number=3,
                product_name_snapshot=prod_store.name,
                product_category_snapshot=prod_store.category,
                unit_snapshot=prod_store.unit,
                quantity=2,
                unit_price_snapshot=Decimal("50000.00"),
                subtotal=Decimal("100000.00"),
                item_source="manual",
            ),
            Payment(
                store_id=store.id,
                sale_id=sale.id,
                provider="midtrans",
                payment_method="qris",
                amount=Decimal("465000.00"),
                currency="IDR",
                status="paid",
                reconciliation_status="reconciled",
                paid_at=sale_dt,
            ),
        ]
    )

    # StockMovement ledger rows (consistent balance!)
    db.add_all(
        [
            StockMovement(
                store_id=store.id,
                batch_id=batch_a.id,
                product_id=prod_a.id,
                supplier_id=sup_a.id,
                movement_type="stock_in",
                quantity_change=20,
                quantity_before=0,
                quantity_after=20,
                reference_type="consignment_receipt",
                reference_id=str(rec_a.id),
                created_at=recv_dt,
            ),
            StockMovement(
                store_id=store.id,
                batch_id=batch_a.id,
                product_id=prod_a.id,
                supplier_id=sup_a.id,
                movement_type="sale_deduction",
                quantity_change=-6,
                quantity_before=20,
                quantity_after=14,
                reference_type="sale",
                reference_id=str(sale.id),
                created_at=sale_dt,
            ),
            StockMovement(
                store_id=store.id,
                batch_id=batch_a.id,
                product_id=prod_a.id,
                supplier_id=sup_a.id,
                movement_type="supplier_return",
                quantity_change=-2,
                quantity_before=14,
                quantity_after=12,
                reference_type="manual_adjustment",
                reason="Retur mendekati expired",
                created_at=datetime(2026, 12, 6, 4, 0, tzinfo=UTC),
            ),
            StockMovement(
                store_id=store.id,
                batch_id=batch_a.id,
                product_id=prod_a.id,
                supplier_id=sup_a.id,
                movement_type="damaged",
                quantity_change=-1,
                quantity_before=12,
                quantity_after=11,
                reference_type="manual_adjustment",
                reason="Kemasan penyok",
                created_at=datetime(2026, 12, 6, 5, 0, tzinfo=UTC),
            ),
            StockMovement(
                store_id=store.id,
                batch_id=batch_b.id,
                product_id=prod_b.id,
                supplier_id=sup_b.id,
                movement_type="stock_in",
                quantity_change=15,
                quantity_before=0,
                quantity_after=15,
                reference_type="consignment_receipt",
                reference_id=str(rec_b.id),
                created_at=recv_dt,
            ),
            StockMovement(
                store_id=store.id,
                batch_id=batch_b.id,
                product_id=prod_b.id,
                supplier_id=sup_b.id,
                movement_type="sale_deduction",
                quantity_change=-5,
                quantity_before=15,
                quantity_after=10,
                reference_type="sale",
                reference_id=str(sale.id),
                created_at=sale_dt,
            ),
        ]
    )

    # Approved report + settlement (visible) vs Draft report + settlement (MUST be hidden!)
    rep_approved = FinancialReport(
        id=uuid.uuid4(),
        store_id=store.id,
        report_number="RPT-202612-APP",
        report_type="weekly",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 6),
        status="approved",
        approved_by=owner.id,
        approved_at=datetime(2026, 12, 6, 10, 0, tzinfo=UTC),
    )
    rep_draft = FinancialReport(
        id=uuid.uuid4(),
        store_id=store.id,
        report_number="RPT-202612-DRF",
        report_type="daily",
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 7),
        status="draft",
    )
    db.add_all([rep_approved, rep_draft])
    db.flush()

    db.add_all(
        [
            SupplierSettlementStatement(
                store_id=store.id,
                financial_report_id=rep_approved.id,
                supplier_id=sup_a.id,
                statement_number="STL-A-APP-001",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 6),
                status="ready_for_settlement",
                consignment_units_sold=6,
                consignment_units_returned=2,
                consignment_units_damaged=1,
                gross_consignment_sales=Decimal("240000.00"),
                net_consignment_sales=Decimal("240000.00"),
                supplier_entitlement_amount=Decimal("192000.00"),
                store_commission_amount=Decimal("48000.00"),
            ),
            SupplierSettlementStatement(
                store_id=store.id,
                financial_report_id=rep_draft.id,
                supplier_id=sup_a.id,
                statement_number="STL-A-DRAFT-999",
                period_start=date(2026, 12, 7),
                period_end=date(2026, 12, 7),
                status="draft",
                consignment_units_sold=1,
                net_consignment_sales=Decimal("40000.00"),
                supplier_entitlement_amount=Decimal("32000.00"),
            ),
            SupplierSettlementStatement(
                store_id=store.id,
                financial_report_id=rep_approved.id,
                supplier_id=sup_b.id,
                statement_number="STL-B-APP-001",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 6),
                status="settled",
                consignment_units_sold=5,
                net_consignment_sales=Decimal("125000.00"),
                supplier_entitlement_amount=Decimal("87500.00"),
                settled_by=owner.id,
                settled_at=datetime(2026, 12, 6, 11, 0, tzinfo=UTC),
                settlement_method="cash",
            ),
        ]
    )
    db.commit()

    return {
        "store": store,
        "owner": owner,
        "user_a": user_a,
        "user_b": user_b,
        "sup_a": sup_a,
        "sup_b": sup_b,
        "prod_a": prod_a,
        "prod_b": prod_b,
        "qr_payload_a": build_supplier_qr_payload(qr_code_a),
        "qr_payload_a_old": build_supplier_qr_payload(qr_code_a_old),
        "qr_payload_b": build_supplier_qr_payload(qr_code_b),
    }


@pytest.mark.unit
def test_public_qr_resolve_never_exposes_sensitive_ids_or_financials_and_rejects_qris():
    engine, session_local = _create_db()
    with session_local() as db:
        seed = _seed_dual_supplier_store(db)
        svc = SupplierPortalService(db)

        # 1. Active QR returns minimal safe display identity only
        res = svc.public_resolve_qr_identity(raw_payload=seed["qr_payload_a"])
        assert res.valid is True
        assert res.status == "active"
        assert res.requires_authentication is True
        assert res.store_name == "Toko Oleh-Oleh Malioboro"
        assert res.supplier_name == "Bakpia Bu Sari"
        assert res.supplier_code == "SUP-A01"
        assert res.has_portal_account is True
        dumped = res.model_dump_json()
        assert str(seed["sup_a"].id) not in dumped
        assert str(seed["store"].id) not in dumped
        assert "081200001111" not in dumped
        assert "busari@umkm.id" not in dumped
        assert "192000" not in dumped

        # 2. Revoked QR is clearly flagged revoked
        rev = svc.public_resolve_qr_identity(raw_payload=seed["qr_payload_a_old"])
        assert rev.valid is False
        assert rev.status == "revoked"
        assert rev.supplier_name is None

        # 3. Unknown opaque QR returns not_found
        unk = svc.public_resolve_qr_identity(
            raw_payload=build_supplier_qr_payload("UNKNOWN_OPAQUE_TOKEN_00000000000000")
        )
        assert unk.valid is False
        assert unk.status == "not_found"

        # 4. Payment QRIS payload is strictly rejected
        with pytest.raises(InvalidSupplierQRPayloadError):
            svc.public_resolve_qr_identity(raw_payload="00020101021226660014ID.CO.QRIS.WWW5802ID")

        # 5. Inactive supplier QR returns inactive
        seed["sup_a"].cooperation_status = "suspended"
        db.commit()
        susp = svc.public_resolve_qr_identity(raw_payload=seed["qr_payload_a"])
        assert susp.valid is False
        assert susp.status == "inactive"
    engine.dispose()


@pytest.mark.unit
def test_verify_my_qr_blocks_cross_supplier_and_revoked_and_audits_success():
    engine, session_local = _create_db()
    with session_local() as db:
        seed = _seed_dual_supplier_store(db)
        svc = SupplierPortalService(db)
        actor_a = _make_actor(seed["user_a"], UserRole.SUPPLIER, seed["sup_a"].id)
        actor_owner = _make_actor(seed["owner"], UserRole.STORE_OWNER, None)

        # Valid own QR verifies & logs audit event
        ok = svc.verify_my_qr(actor_a, raw_payload=seed["qr_payload_a"])
        assert ok.verified is True
        assert ok.supplier_code == "SUP-A01"
        audit_row = db.scalars(
            select(AuditLog).where(AuditLog.action == "supplier.qr_portal_verified")
        ).first()
        assert audit_row is not None

        # Cross-supplier QR strictly forbidden
        with pytest.raises(ForbiddenError):
            svc.verify_my_qr(actor_a, raw_payload=seed["qr_payload_b"])

        # Own revoked QR rejected with 409 RevokedSupplierQRError
        with pytest.raises(RevokedSupplierQRError):
            svc.verify_my_qr(actor_a, raw_payload=seed["qr_payload_a_old"])

        # Store owner cannot call supplier self-verification
        with pytest.raises(ForbiddenError):
            svc.verify_my_qr(actor_owner, raw_payload=seed["qr_payload_a"])
    engine.dispose()


@pytest.mark.unit
def test_supplier_portal_overview_and_product_detail_strict_isolation_and_consistency():
    engine, session_local = _create_db()
    with session_local() as db:
        seed = _seed_dual_supplier_store(db)
        svc = SupplierPortalService(db)
        actor_a = _make_actor(seed["user_a"], UserRole.SUPPLIER, seed["sup_a"].id)
        actor_b = _make_actor(seed["user_b"], UserRole.SUPPLIER, seed["sup_b"].id)
        actor_owner = _make_actor(seed["owner"], UserRole.STORE_OWNER, None)

        overview_a = svc.get_my_portal_overview(
            actor_a,
            preset=SupplierPortalPeriodPreset.CURRENT_MONTH,
            as_of_date=date(2026, 12, 7),
        )

        # 5 KPI consistency checks strictly for Supplier A
        assert overview_a.profile.store_name == "Toko Oleh-Oleh Malioboro"
        assert overview_a.kpis.units_received_total == 20
        assert overview_a.kpis.units_received_in_period == 20
        assert overview_a.kpis.units_sold_in_period == 6
        assert overview_a.kpis.units_remaining_active == 11
        assert overview_a.kpis.units_returned_in_period == 2
        assert overview_a.kpis.units_damaged_in_period == 1
        assert overview_a.kpis.units_returned_or_damaged_in_period == 3
        assert overview_a.kpis.live_net_consignment_sales == Decimal("240000.00")
        assert overview_a.kpis.live_estimated_entitlement == Decimal("192000.00")  # 80% * 240,000
        assert overview_a.kpis.approved_settlement_entitlement == Decimal("192000.00")

        # Strict isolation: ZERO Supplier B or store-owned records or drafts!
        assert [p.product_name for p in overview_a.products] == ["Bakpia Kacang Hijau"]
        assert [r.receipt_number for r in overview_a.receipts] == ["RCP-A-001"]
        assert [a.agreement_number for a in overview_a.agreements] == ["AGR-A-001"]
        assert overview_a.agreements[0].supplier_rate_pct == Decimal("80.000")
        assert overview_a.agreements[0].store_rate_pct == Decimal("20.000")
        assert [s.statement_number for s in overview_a.settlements] == ["STL-A-APP-001"]
        assert all(sl.product_name == "Bakpia Kacang Hijau" for sl in overview_a.sales_history)
        assert len(overview_a.activities) >= 4

        # Period presets: current_year & custom work cleanly
        yearly_a = svc.get_my_portal_overview(
            actor_a,
            preset=SupplierPortalPeriodPreset.CURRENT_YEAR,
            as_of_date=date(2026, 12, 7),
        )
        assert yearly_a.period_start == date(2026, 1, 1)
        assert yearly_a.kpis.units_sold_in_period == 6

        custom_a = svc.get_my_portal_overview(
            actor_a,
            preset=SupplierPortalPeriodPreset.CUSTOM,
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 4),
            as_of_date=date(2026, 12, 7),
        )
        assert custom_a.kpis.units_received_in_period == 20
        assert custom_a.kpis.units_sold_in_period == 0

        # Product detail lifecycle & StockMovement traceability
        detail_a = svc.get_my_product_detail(
            actor_a,
            seed["prod_a"].id,
            preset=SupplierPortalPeriodPreset.CURRENT_MONTH,
            as_of_date=date(2026, 12, 7),
        )
        assert detail_a.lifecycle.received_total == 20
        assert detail_a.lifecycle.available_active == 11
        assert detail_a.lifecycle.sold_total == 6
        assert detail_a.lifecycle.returned_total == 2
        assert detail_a.lifecycle.damaged_total == 1
        assert len(detail_a.movements) == 4  # stock_in, sale_deduction, supplier_return, damaged

        # Supplier A CANNOT read Supplier B's product detail
        with pytest.raises(SupplierProductNotFoundError):
            svc.get_my_product_detail(actor_a, seed["prod_b"].id, as_of_date=date(2026, 12, 7))

        # Supplier B sees ONLY Supplier B (70% * 125,000 = 87,500)
        overview_b = svc.get_my_portal_overview(
            actor_b,
            preset=SupplierPortalPeriodPreset.CURRENT_MONTH,
            as_of_date=date(2026, 12, 7),
        )
        assert [p.product_name for p in overview_b.products] == ["Geplak Bantul"]
        assert overview_b.kpis.live_estimated_entitlement == Decimal("87500.00")
        assert overview_b.kpis.paid_settlement_entitlement == Decimal("87500.00")

        # Store owner cannot access supplier self-portal endpoint
        with pytest.raises(ForbiddenError):
            svc.get_my_portal_overview(actor_owner, as_of_date=date(2026, 12, 7))
    engine.dispose()


@pytest.mark.unit
def test_http_rbac_supplier_blocked_from_umkm_endpoints_and_unauthenticated_blocked():
    engine, session_local = _create_db()
    test_settings = Settings(
        app_env="test",
        jwt_secret_key="test-secret-key-for-phase13-rbac-unit-tests-only-1234567890",
        rate_limit_enabled=False,
    )
    app = create_app(test_settings)

    def _override_db():
        with session_local() as db:
            yield db

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_settings_dependency] = lambda: test_settings

    with session_local() as db:
        seed = _seed_dual_supplier_store(db)
        now = datetime.now(UTC)
        sess_a = UserSession(
            id=uuid.uuid4(),
            user_id=seed["user_a"].id,
            expires_at=now + timedelta(hours=1),
            last_used_at=now,
        )
        sess_owner = UserSession(
            id=uuid.uuid4(),
            user_id=seed["owner"].id,
            expires_at=now + timedelta(hours=1),
            last_used_at=now,
        )
        db.add_all([sess_a, sess_owner])
        db.commit()

        token_a, _ = create_access_token(
            user_id=seed["user_a"].id,
            session_id=sess_a.id,
            role=UserRole.SUPPLIER,
            store_id=seed["store"].id,
            settings=test_settings,
        )
        token_owner, _ = create_access_token(
            user_id=seed["owner"].id,
            session_id=sess_owner.id,
            role=UserRole.STORE_OWNER,
            store_id=seed["store"].id,
            settings=test_settings,
        )
        qr_a = seed["qr_payload_a"]
        qr_b = seed["qr_payload_b"]
        prod_a_id = str(seed["prod_a"].id)

    client = TestClient(app)

    # Unauthenticated blocked on private portal routes
    assert client.get("/api/v1/suppliers/me/portal").status_code == 401
    assert client.get(f"/api/v1/suppliers/me/products/{prod_a_id}").status_code == 401
    assert client.post("/api/v1/suppliers/me/verify-qr", json={"payload": qr_a}).status_code == 401

    # Public QR resolve works unauthenticated without leaking secrets
    pub_resp = client.post("/api/v1/suppliers/qr/resolve-identity", json={"payload": qr_a})
    assert pub_resp.status_code == 200
    assert pub_resp.json()["requires_authentication"] is True
    assert pub_resp.json()["supplier_code"] == "SUP-A01"

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_owner = {"Authorization": f"Bearer {token_owner}"}

    # Supplier accesses own portal & verifies own QR
    assert client.get("/api/v1/suppliers/me/portal", headers=headers_a).status_code == 200
    assert (
        client.get(f"/api/v1/suppliers/me/products/{prod_a_id}", headers=headers_a).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/suppliers/me/verify-qr",
            json={"payload": qr_a},
            headers=headers_a,
        ).status_code
        == 200
    )
    # Cross-supplier QR verify -> 403
    assert (
        client.post(
            "/api/v1/suppliers/me/verify-qr",
            json={"payload": qr_b},
            headers=headers_a,
        ).status_code
        == 403
    )

    # Supplier MUST be denied (403) on ALL UMKM-exclusive operational & analytics endpoints
    for umkm_path in (
        "/api/v1/dashboard/overview",
        "/api/v1/dashboard/payment-summary",
        "/api/v1/pos/sales",
        "/api/v1/products",
        "/api/v1/ocr/documents",
        "/api/v1/financial/analytics",
        "/api/v1/financial/expenses",
        "/api/v1/financial/reports",
        "/api/v1/suppliers",
        "/api/v1/audit-logs",
        "/api/v1/users",
    ):
        resp = client.get(umkm_path, headers=headers_a)
        assert resp.status_code == 403, (
            f"Expected 403 for supplier on {umkm_path}, got {resp.status_code}"
        )

    # Owner retains UMKM access (200) and is excluded from supplier self-portal (403)
    assert client.get("/api/v1/dashboard/overview", headers=headers_owner).status_code == 200
    assert client.get("/api/v1/suppliers", headers=headers_owner).status_code == 200
    assert client.get("/api/v1/suppliers/me/portal", headers=headers_owner).status_code == 403

    engine.dispose()
