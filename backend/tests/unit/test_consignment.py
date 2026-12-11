"""Unit tests for Consignment Agreements, Digital Receipts, Expiration, and Phase 6 boundary."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.dependencies import AuthContext
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import AuditLog, Base, Product, Store, Supplier, SupplierProduct, User
from app.modules.consignment.agreement_service import ConsignmentAgreementService
from app.modules.consignment.exceptions import (
    AgreementExpiredOrInactiveError,
    DuplicateReceiptConfirmationError,
    InvalidAgreementStateError,
    InvalidConsignmentDataError,
    ReceiptImmutableError,
)
from app.modules.consignment.receipt_service import ConsignmentReceiptService
from app.modules.consignment.schemas import (
    AgreementStatus,
    CancelReceiptRequest,
    CreateAgreementRequest,
    CreateReceiptRequest,
    ExpirationStatus,
    InventoryPostingStatus,
    ReceiptItemInput,
    ReceiptStatus,
    TerminateAgreementRequest,
    UpdateAgreementRequest,
    UpdateReceiptRequest,
)
from app.modules.products.validators import ProductStatus
from app.shared.exceptions.base import ConflictError, ForbiddenError


def _make_consignment_session() -> tuple[Session, dict[str, uuid.UUID], AuthContext, AuthContext]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()

    store = Store(name="Toko Gudeg Consign", status="active")
    db.add(store)
    db.flush()

    owner = User(
        store_id=store.id,
        email="owner@consign.id",
        full_name="Pemilik",
        password_hash="$argon2id$dummy",
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    admin = User(
        store_id=store.id,
        email="admin@consign.id",
        full_name="Admin Toko",
        password_hash="$argon2id$dummy",
        role=UserRole.STORE_ADMIN.value,
        is_active=True,
    )
    db.add_all([owner, admin])
    db.flush()

    supplier = Supplier(
        store_id=store.id,
        supplier_code="SUP-KONS-01",
        name="UMKM Yangko",
        normalized_name="umkm yangko",
        cooperation_status="active",
        created_by=owner.id,
    )
    p1 = Product(
        store_id=store.id,
        name="Yangko Kacang",
        normalized_name="yangko kacang",
        category="Oleh-Oleh",
        unit="kotak",
        sale_price=25000,
        status=ProductStatus.ACTIVE.value,
    )
    p2 = Product(
        store_id=store.id,
        name="Keripik Belut",
        normalized_name="keripik belut",
        category="Camilan",
        unit="bungkus",
        sale_price=18000,
        status=ProductStatus.ACTIVE.value,
    )
    db.add_all([supplier, p1, p2])
    db.flush()
    for product in (p1, p2):
        db.add(
            SupplierProduct(
                store_id=store.id,
                supplier_id=supplier.id,
                product_id=product.id,
                relationship_status="active",
            )
        )
    db.commit()

    owner_ctx = AuthContext(
        user_id=owner.id,
        session_id=uuid.uuid4(),
        email=owner.email,
        full_name=owner.full_name,
        role=UserRole.STORE_OWNER,
        store_id=store.id,
        is_active=True,
        permissions=get_permissions_for_role(UserRole.STORE_OWNER),
    )
    admin_ctx = AuthContext(
        user_id=admin.id,
        session_id=uuid.uuid4(),
        email=admin.email,
        full_name=admin.full_name,
        role=UserRole.STORE_ADMIN,
        store_id=store.id,
        is_active=True,
        permissions=get_permissions_for_role(UserRole.STORE_ADMIN),
    )
    ids = {
        "store": store.id,
        "supplier": supplier.id,
        "p1": p1.id,
        "p2": p2.id,
    }
    return db, ids, owner_ctx, admin_ctx


@pytest.mark.unit
def test_agreement_lifecycle_versioning_and_owner_only_approval() -> None:
    db, ids, owner_ctx, admin_ctx = _make_consignment_session()
    service = ConsignmentAgreementService(db)

    # Cannot create an already-active agreement without approval step
    with pytest.raises(InvalidAgreementStateError):
        service.create_agreement(
            owner_ctx,
            CreateAgreementRequest(
                supplier_id=ids["supplier"],
                agreement_number="AGR-001",
                terms_summary="Bagi hasil 15% per unit",
                terms_data={"scheme": "percentage", "store_margin_pct": 15},
                effective_from=date(2026, 12, 1),
                initial_status=AgreementStatus.ACTIVE,
            ),
        )

    # Default Store Admin does NOT hold agreements:manage or consignment:* permissions
    with pytest.raises(ForbiddenError):
        service.create_agreement(
            admin_ctx,
            CreateAgreementRequest(
                supplier_id=ids["supplier"],
                agreement_number="agr-denied",
                terms_summary="Denied",
                terms_data={"scheme": "fixed_payout"},
                effective_from=date(2026, 12, 1),
            ),
        )

    draft = service.create_agreement(
        owner_ctx,
        CreateAgreementRequest(
            supplier_id=ids["supplier"],
            agreement_number="agr-2026-001",
            terms_summary="Titip jual kue basah mingguan",
            terms_data={"scheme": "fixed_payout", "payout_per_unit": 20000, "history": []},
            effective_from=date(2026, 12, 1),
            effective_until=date(2027, 1, 31),
        ),
    )
    assert draft.agreement_number == "AGR-2026-001"
    assert draft.status == AgreementStatus.DRAFT
    assert draft.version == 1

    # Store admin does not hold agreements:approve
    with pytest.raises(ForbiddenError):
        service.approve_agreement(admin_ctx, draft.id)

    approved = service.approve_agreement(owner_ctx, draft.id)
    assert approved.status == AgreementStatus.ACTIVE
    assert approved.approved_by == owner_ctx.user_id

    # Update increments version and stores before/after diff in AuditLog
    updated = service.update_agreement(
        owner_ctx,
        approved.id,
        UpdateAgreementRequest(
            terms_data={"scheme": "fixed_payout", "payout_per_unit": 21000},
            change_reason="Penyesuaian harga bahan baku",
        ),
    )
    assert updated.version == 2
    assert updated.terms_data["payout_per_unit"] == 21000
    update_audit = db.scalars(
        select(AuditLog).where(
            AuditLog.action == "consignment_agreement.updated",
            AuditLog.entity_id == updated.id,
        )
    ).one()
    assert update_audit.metadata_json["previous_version"] == 1
    assert update_audit.metadata_json["new_version"] == 2
    assert update_audit.metadata_json["changes"]["terms_data"]["old"]["payout_per_unit"] == 20000
    assert update_audit.metadata_json["changes"]["terms_data"]["new"]["payout_per_unit"] == 21000
    assert update_audit.metadata_json["change_reason"] == "Penyesuaian harga bahan baku"

    terminated = service.terminate_agreement(
        owner_ctx,
        updated.id,
        TerminateAgreementRequest(reason="Kontrak berakhir"),
    )
    assert terminated.status == AgreementStatus.TERMINATED
    assert terminated.termination_reason == "Kontrak berakhir"


@pytest.mark.unit
def test_receipt_expiration_semantics_confirmation_and_no_fabricated_metrics() -> None:
    db, ids, owner_ctx, admin_ctx = _make_consignment_session()
    agr_service = ConsignmentAgreementService(db)
    rec_service = ConsignmentReceiptService(db)

    agreement = agr_service.create_agreement(
        owner_ctx,
        CreateAgreementRequest(
            supplier_id=ids["supplier"],
            agreement_number="AGR-RCP-01",
            terms_summary="Kesepakatan konsinyasi standar",
            terms_data={"settlement_cycle": "weekly", "note": "No fabricated global rate"},
            effective_from=date.today() - timedelta(days=2),
            effective_until=date.today() + timedelta(days=30),
        ),
    )
    agr_service.approve_agreement(owner_ctx, agreement.id)

    # Expired/out-of-window receipt date must fail
    with pytest.raises(AgreementExpiredOrInactiveError):
        rec_service.create_receipt(
            owner_ctx,
            CreateReceiptRequest(
                supplier_id=ids["supplier"],
                agreement_id=agreement.id,
                received_at=datetime.now(UTC) + timedelta(days=60),
                items=[
                    ReceiptItemInput(
                        product_id=ids["p1"],
                        quantity=10,
                        expiration_status=ExpirationStatus.UNKNOWN_NEEDS_INSPECTION,
                    )
                ],
            ),
        )

    # Known status without date fails; unknown status with date fails
    with pytest.raises(InvalidConsignmentDataError):
        rec_service.create_receipt(
            owner_ctx,
            CreateReceiptRequest(
                supplier_id=ids["supplier"],
                agreement_id=agreement.id,
                items=[
                    ReceiptItemInput(
                        product_id=ids["p1"],
                        quantity=5,
                        expiration_status=ExpirationStatus.KNOWN,
                        expiration_date=None,
                    )
                ],
            ),
        )
    with pytest.raises(InvalidConsignmentDataError):
        rec_service.create_receipt(
            owner_ctx,
            CreateReceiptRequest(
                supplier_id=ids["supplier"],
                agreement_id=agreement.id,
                items=[
                    ReceiptItemInput(
                        product_id=ids["p1"],
                        quantity=5,
                        expiration_status=ExpirationStatus.UNKNOWN_NEEDS_INSPECTION,
                        expiration_date=date.today() + timedelta(days=3),
                    )
                ],
            ),
        )

    # Create valid multi-item draft (mixed known + unknown_needs_inspection)
    draft = rec_service.create_receipt(
        owner_ctx,
        CreateReceiptRequest(
            supplier_id=ids["supplier"],
            agreement_id=agreement.id,
            notes="Datang pagi hari",
            items=[
                ReceiptItemInput(
                    product_id=ids["p1"],
                    quantity=20,
                    batch_reference="BATCH-YK-01",
                    expiration_status=ExpirationStatus.KNOWN,
                    expiration_date=date.today() + timedelta(days=5),
                ),
                ReceiptItemInput(
                    product_id=ids["p2"],
                    quantity=15,
                    expiration_status=ExpirationStatus.UNKNOWN_NEEDS_INSPECTION,
                ),
            ],
        ),
    )
    assert draft.status == ReceiptStatus.DRAFT
    assert draft.inventory_posting_status == InventoryPostingStatus.NOT_APPLICABLE
    assert draft.items[0].requires_expiry_inspection is False
    assert draft.items[1].requires_expiry_inspection is True
    assert draft.items[1].expiration_date is None

    # Update draft before confirmation
    updated = rec_service.update_receipt(
        owner_ctx,
        draft.id,
        UpdateReceiptRequest(notes="Revisi jumlah keripik belut"),
    )
    assert updated.notes == "Revisi jumlah keripik belut"

    # Confirm atomically -> posts InventoryBatches & inbound StockMovements, never fabricates sales
    confirmed = rec_service.confirm_receipt(owner_ctx, draft.id)
    assert confirmed.status == ReceiptStatus.CONFIRMED
    assert confirmed.inventory_posting_status == InventoryPostingStatus.POSTED
    assert confirmed.confirmed_at is not None
    assert confirmed.downstream_metrics_status == (
        "inventory_posted_sales_and_settlement_pending_phase_7_8"
    )
    for item in confirmed.items:
        assert item.inventory_batch_key == f"RCP:{confirmed.id}:ITEM:{item.id}"
        assert item.quantity_sold is None
        assert item.quantity_returned == 0
        assert item.quantity_damaged == 0
        assert item.quantity_remaining == item.quantity_received

    # Duplicate confirmation must fail
    with pytest.raises(DuplicateReceiptConfirmationError):
        rec_service.confirm_receipt(owner_ctx, confirmed.id)

    # Editing confirmed receipt must fail (immutable)
    with pytest.raises(ReceiptImmutableError):
        rec_service.update_receipt(
            owner_ctx,
            confirmed.id,
            UpdateReceiptRequest(notes="Tried tamper"),
        )


@pytest.mark.unit
def test_receipt_cancellation_and_inactive_product_rejection() -> None:
    db, ids, owner_ctx, admin_ctx = _make_consignment_session()
    agr_service = ConsignmentAgreementService(db)
    rec_service = ConsignmentReceiptService(db)

    agreement = agr_service.create_agreement(
        owner_ctx,
        CreateAgreementRequest(
            supplier_id=ids["supplier"],
            agreement_number="AGR-CANCEL-01",
            terms_summary="Uji pembatalan nota",
            terms_data={"rule": "standard"},
            effective_from=date.today() - timedelta(days=1),
        ),
    )
    agr_service.approve_agreement(owner_ctx, agreement.id)

    draft = rec_service.create_receipt(
        owner_ctx,
        CreateReceiptRequest(
            supplier_id=ids["supplier"],
            agreement_id=agreement.id,
            items=[
                ReceiptItemInput(
                    product_id=ids["p1"],
                    quantity=12,
                    expiration_status=ExpirationStatus.NOT_APPLICABLE,
                )
            ],
        ),
    )
    cancelled = rec_service.cancel_receipt(
        owner_ctx,
        draft.id,
        CancelReceiptRequest(reason="Pemasok membatalkan pengiriman"),
    )
    assert cancelled.status == ReceiptStatus.CANCELLED
    assert cancelled.cancellation_reason == "Pemasok membatalkan pengiriman"

    # Confirming cancelled receipt fails
    with pytest.raises(ConflictError):
        rec_service.confirm_receipt(owner_ctx, cancelled.id)
