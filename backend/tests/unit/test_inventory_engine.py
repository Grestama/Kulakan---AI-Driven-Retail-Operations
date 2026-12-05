"""Unit tests for Phase 6 InventoryBatch, StockMovement, Adjustments, FEFO, Expiry & Concurrency."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.dependencies import AuthContext
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import (
    AuditLog,
    Base,
    ConsignmentAgreement,
    ConsignmentReceipt,
    InventoryBatch,
    Product,
    StockMovement,
    Store,
    Supplier,
    SupplierProduct,
    User,
)
from app.modules.consignment.receipt_service import ConsignmentReceiptService
from app.modules.consignment.schemas import (
    CreateReceiptRequest,
    ExpirationStatus,
    ReceiptItemInput,
    ReceiptStatus,
)
from app.modules.inventory.adjustment_service import InventoryAdjustmentService
from app.modules.inventory.exceptions import (
    DuplicateBatchError,
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidInventoryDataError,
    InvalidInventoryStateError,
    PaymentNotVerifiedError,
)
from app.modules.inventory.expiry_service import ExpiryMonitoringService
from app.modules.inventory.fefo_service import FEFOAllocationService
from app.modules.inventory.policy import get_business_today
from app.modules.inventory.receiving_service import InventoryReceivingService
from app.modules.inventory.schemas import (
    AdjustmentReason,
    BatchSourceType,
    BatchStatus,
    CreateStoreOwnedBatchRequest,
    FEFOConsumeRequest,
    FEFOPlanRequest,
    InspectBatchExpiryRequest,
    InventoryAdjustmentRequest,
    StockMovementType,
    UpdateInventorySettingsRequest,
)
from app.modules.products.validators import ProductStatus


def _make_engine(sqlite_url: str = "sqlite+pysqlite:///:memory:"):
    kwargs: dict[str, object] = {"connect_args": {"check_same_thread": False, "timeout": 15}}
    if ":memory:" in sqlite_url:
        kwargs["poolclass"] = StaticPool
    engine = create_engine(sqlite_url, **kwargs)
    Base.metadata.create_all(engine)
    return engine


def _seed_store(db: Session) -> tuple[dict[str, uuid.UUID], AuthContext]:
    store = Store(name="Toko Oleh-Oleh Jogja", status="active")
    db.add(store)
    db.flush()

    owner = User(
        store_id=store.id,
        email="owner@inv.id",
        full_name="Pemilik Toko",
        password_hash="$argon2id$dummy",
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    supplier = Supplier(
        store_id=store.id,
        supplier_code="SUP-INV-01",
        name="UMKM Bakpia",
        normalized_name="umkm bakpia",
        cooperation_status="active",
    )
    bakpia = Product(
        store_id=store.id,
        name="Bakpia Original",
        normalized_name="bakpia original",
        category="Oleh-Oleh",
        unit="kotak",
        sale_price=35000,
        status=ProductStatus.ACTIVE.value,
    )
    souvenir = Product(
        store_id=store.id,
        name="Gantungan Kunci Malioboro",
        normalized_name="gantungan kunci malioboro",
        category="Suvenir",
        unit="pcs",
        sale_price=15000,
        status=ProductStatus.ACTIVE.value,
    )
    db.add_all([owner, supplier, bakpia, souvenir])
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
    ids = {
        "store": store.id,
        "owner": owner.id,
        "supplier": supplier.id,
        "bakpia": bakpia.id,
        "souvenir": souvenir.id,
    }
    return ids, owner_ctx


def _insert_batch(
    db: Session,
    *,
    store_id: uuid.UUID,
    product_id: uuid.UUID,
    batch_code: str,
    qty: int,
    received_at: datetime,
    expiry_date: date | None,
    expiration_status: ExpirationStatus,
    source_type: BatchSourceType = BatchSourceType.STORE_OWNED,
    supplier_id: uuid.UUID | None = None,
    status: BatchStatus = BatchStatus.ACTIVE,
) -> InventoryBatch:
    requires_inspection = expiration_status == ExpirationStatus.UNKNOWN_NEEDS_INSPECTION
    batch = InventoryBatch(
        store_id=store_id,
        product_id=product_id,
        supplier_id=supplier_id,
        batch_code=batch_code,
        source_type=source_type.value,
        product_name_snapshot="Bakpia Original",
        unit_snapshot="kotak",
        received_at=received_at,
        initial_quantity=qty,
        remaining_quantity=qty,
        expiry_date=expiry_date,
        expiration_status=expiration_status.value,
        requires_expiry_inspection=requires_inspection,
        status=status.value,
    )
    db.add(batch)
    db.commit()
    return batch


@pytest.mark.unit
def test_fefo_single_batch_allocation() -> None:
    """Verify FEFO single-batch planning and atomic consumption leave batch active when partial."""
    engine = _make_engine()
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    ids, owner_ctx = _seed_store(db)
    ref_date = date(2026, 12, 5)

    b001 = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="SINGLE-B1",
        qty=30,
        received_at=datetime(2026, 12, 4, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 10),
        expiration_status=ExpirationStatus.KNOWN,
    )
    b002 = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="SINGLE-B2",
        qty=40,
        received_at=datetime(2026, 12, 4, 9, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 15),
        expiration_status=ExpirationStatus.KNOWN,
    )

    fefo = FEFOAllocationService(db)
    plan = fefo.plan_allocation(
        owner_ctx,
        FEFOPlanRequest(product_id=ids["bakpia"], quantity=12, as_of_date=ref_date),
    )
    assert plan.can_fulfill is True
    assert [(a.batch_code, a.allocated_quantity, a.remaining_after) for a in plan.allocations] == [
        ("SINGLE-B1", 12, 18)
    ]

    consumed = fefo.consume_allocation(
        owner_ctx,
        FEFOConsumeRequest(
            product_id=ids["bakpia"],
            quantity=12,
            reference_id="ORD-SINGLE-1",
            idempotency_key="sale-single-1",
            payment_verified=True,
            as_of_date=ref_date,
        ),
    )
    assert consumed.consumed_quantity == 12
    assert len(consumed.allocations) == 1
    assert len(consumed.movements) == 1
    db.expire_all()
    assert db.get(InventoryBatch, b001.id).remaining_quantity == 18
    assert db.get(InventoryBatch, b001.id).status == BatchStatus.ACTIVE.value
    assert db.get(InventoryBatch, b002.id).remaining_quantity == 40


@pytest.mark.unit
def test_fefo_prd_bakpia_multi_batch_and_same_expiry_tiebreak() -> None:
    """Verify PRD FR-026 exact multi-batch example (30+40+25, demand 35 -> 30+5+0) & tiebreak."""
    engine = _make_engine()
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    ids, owner_ctx = _seed_store(db)

    ref_date = date(2026, 12, 5)
    b001 = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="B001",
        qty=30,
        received_at=datetime(2026, 12, 4, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 10),
        expiration_status=ExpirationStatus.KNOWN,
    )
    b002_later = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="B002-LATE",
        qty=20,
        received_at=datetime(2026, 12, 4, 14, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 12),
        expiration_status=ExpirationStatus.KNOWN,
    )
    b002_early = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="B002-EARLY",
        qty=20,
        received_at=datetime(2026, 12, 4, 9, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 12),
        expiration_status=ExpirationStatus.KNOWN,
    )
    b003 = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="B003",
        qty=25,
        received_at=datetime(2026, 12, 5, 7, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 15),
        expiration_status=ExpirationStatus.KNOWN,
    )
    # Expired batch must NEVER be allocated for normal sales
    expired_batch = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="B-EXPIRED",
        qty=100,
        received_at=datetime(2026, 12, 1, 7, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 4),
        expiration_status=ExpirationStatus.KNOWN,
    )

    fefo = FEFOAllocationService(db)

    # 1. Read-only planning does NOT modify stock
    plan = fefo.plan_allocation(
        owner_ctx,
        FEFOPlanRequest(product_id=ids["bakpia"], quantity=35, as_of_date=ref_date),
    )
    assert plan.can_fulfill is True
    assert plan.shortage_quantity == 0
    assert plan.total_available_quantity == 95  # excludes B-EXPIRED (100)
    assert [(a.batch_code, a.allocated_quantity) for a in plan.allocations] == [
        ("B001", 30),
        ("B002-EARLY", 5),  # same expiry Dec 12 -> earlier received_at wins!
    ]
    db.refresh(b001)
    assert b001.remaining_quantity == 30  # plan never reduces stock!

    # 2. Unverified payment must be rejected (PRD 22.5.3)
    with pytest.raises(PaymentNotVerifiedError):
        fefo.consume_allocation(
            owner_ctx,
            FEFOConsumeRequest(
                product_id=ids["bakpia"],
                quantity=35,
                reference_id="ORD-UNPAID-1",
                idempotency_key="sale-unpaid-1",
                payment_verified=False,
                as_of_date=ref_date,
            ),
        )

    # 3. Payment-verified FEFO consumption deducts atomically
    consumed = fefo.consume_allocation(
        owner_ctx,
        FEFOConsumeRequest(
            product_id=ids["bakpia"],
            quantity=35,
            reference_id="ORD-001",
            idempotency_key="sale-ord-001",
            payment_verified=True,
            as_of_date=ref_date,
        ),
    )
    assert consumed.idempotent_replay is False
    assert consumed.consumed_quantity == 35
    assert [
        (a.batch_code, a.allocated_quantity, a.remaining_after) for a in consumed.allocations
    ] == [
        ("B001", 30, 0),
        ("B002-EARLY", 5, 15),
    ]
    assert len(consumed.movements) == 2
    assert all(m.movement_type == StockMovementType.SALE_DEDUCTION for m in consumed.movements)

    db.expire_all()
    assert db.get(InventoryBatch, b001.id).remaining_quantity == 0
    assert db.get(InventoryBatch, b001.id).status == BatchStatus.DEPLETED.value
    assert db.get(InventoryBatch, b002_early.id).remaining_quantity == 15
    assert db.get(InventoryBatch, b002_later.id).remaining_quantity == 20
    assert db.get(InventoryBatch, b003.id).remaining_quantity == 25
    assert db.get(InventoryBatch, expired_batch.id).remaining_quantity == 100

    # 4. Idempotent replay with same key returns same result and deducts ZERO additional stock
    replay = fefo.consume_allocation(
        owner_ctx,
        FEFOConsumeRequest(
            product_id=ids["bakpia"],
            quantity=35,
            reference_id="ORD-001",
            idempotency_key="sale-ord-001",
            payment_verified=True,
            as_of_date=ref_date,
        ),
    )
    assert replay.idempotent_replay is True
    assert replay.consumed_quantity == 35
    assert db.get(InventoryBatch, b002_early.id).remaining_quantity == 15

    # 5. Reusing key with mismatched payload fails with 409 conflict
    with pytest.raises(IdempotencyConflictError):
        fefo.consume_allocation(
            owner_ctx,
            FEFOConsumeRequest(
                product_id=ids["bakpia"],
                quantity=10,
                reference_id="ORD-001",
                idempotency_key="sale-ord-001",
                payment_verified=True,
                as_of_date=ref_date,
            ),
        )

    # 6. Demand exceeding available stock fails cleanly with ZERO partial deduction
    with pytest.raises(InsufficientStockError):
        fefo.consume_allocation(
            owner_ctx,
            FEFOConsumeRequest(
                product_id=ids["bakpia"],
                quantity=61,  # only 60 left
                reference_id="ORD-TOO-BIG",
                idempotency_key="sale-ord-too-big",
                payment_verified=True,
                as_of_date=ref_date,
            ),
        )
    assert db.get(InventoryBatch, b002_early.id).remaining_quantity == 15


@pytest.mark.unit
def test_fefo_null_expiry_sorting_and_pending_inspection_quarantine() -> None:
    """Verify NULL expiry sorts NULLS LAST (FIFO) and pending_inspection is excluded."""
    engine = _make_engine()
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    ids, owner_ctx = _seed_store(db)

    ref_date = date(2026, 12, 5)
    # Non-perishable batch (no expiry date) received earlier
    undated_old = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["souvenir"],
        batch_code="NO-EXP-1",
        qty=10,
        received_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        expiry_date=None,
        expiration_status=ExpirationStatus.NOT_APPLICABLE,
    )
    # Dated batch received later -> still allocated BEFORE undated batch (NULLS LAST)
    dated = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["souvenir"],
        batch_code="DATED-1",
        qty=5,
        received_at=datetime(2026, 12, 4, 9, 0, tzinfo=UTC),
        expiry_date=date(2027, 1, 1),
        expiration_status=ExpirationStatus.KNOWN,
    )
    # Unknown expiry batch held in pending_inspection -> excluded until inspected!
    uninspected = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["souvenir"],
        batch_code="PENDING-1",
        qty=50,
        received_at=datetime(2026, 12, 2, 9, 0, tzinfo=UTC),
        expiry_date=None,
        expiration_status=ExpirationStatus.UNKNOWN_NEEDS_INSPECTION,
        status=BatchStatus.PENDING_INSPECTION,
    )

    fefo = FEFOAllocationService(db)
    plan = fefo.plan_allocation(
        owner_ctx,
        FEFOPlanRequest(product_id=ids["souvenir"], quantity=12, as_of_date=ref_date),
    )
    assert plan.can_fulfill is True
    assert plan.total_available_quantity == 15  # excludes PENDING-1 (50)
    assert [(a.batch_code, a.allocated_quantity) for a in plan.allocations] == [
        ("DATED-1", 5),
        ("NO-EXP-1", 7),
    ]
    assert undated_old.expiry_date is None and dated.expiry_date == date(2027, 1, 1)

    # Resolving inspection makes PENDING-1 allocatable without fabricating dates
    inspected = InventoryReceivingService(db).inspect_batch_expiry(
        owner_ctx,
        uninspected.id,
        InspectBatchExpiryRequest(
            expiration_status=ExpirationStatus.NOT_APPLICABLE,
            notes="Verified non-perishable souvenir",
        ),
    )
    assert inspected.status == BatchStatus.ACTIVE
    assert inspected.expiry_date is None
    plan_after = fefo.plan_allocation(
        owner_ctx,
        FEFOPlanRequest(product_id=ids["souvenir"], quantity=20, as_of_date=ref_date),
    )
    assert plan_after.total_available_quantity == 65


@pytest.mark.unit
def test_inventory_adjustments_all_fr027_reasons_and_negative_stock_guard() -> None:
    """Verify damaged, expired, supplier_return, customer_return, and physical_correction."""
    engine = _make_engine()
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    ids, owner_ctx = _seed_store(db)

    today = get_business_today()
    consign_batch = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="CONS-ADJ-1",
        qty=20,
        received_at=datetime.now(UTC) - timedelta(hours=2),
        expiry_date=today + timedelta(days=5),
        expiration_status=ExpirationStatus.KNOWN,
        source_type=BatchSourceType.CONSIGNMENT,
        supplier_id=ids["supplier"],
    )
    store_batch = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="STORE-ADJ-1",
        qty=10,
        received_at=datetime.now(UTC) - timedelta(hours=2),
        expiry_date=today + timedelta(days=5),
        expiration_status=ExpirationStatus.KNOWN,
        source_type=BatchSourceType.STORE_OWNED,
    )
    expired_batch = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="EXP-ADJ-1",
        qty=8,
        received_at=datetime.now(UTC) - timedelta(days=5),
        expiry_date=today - timedelta(days=1),
        expiration_status=ExpirationStatus.KNOWN,
        source_type=BatchSourceType.CONSIGNMENT,
        supplier_id=ids["supplier"],
    )

    adj = InventoryAdjustmentService(db)

    # 1. Damaged (-3) -> 17
    m1 = adj.adjust_stock(
        owner_ctx,
        InventoryAdjustmentRequest(
            batch_id=consign_batch.id,
            adjustment_reason=AdjustmentReason.DAMAGED,
            quantity_change=-3,
            description="Kemasan penyok",
            idempotency_key="dmg-1",
        ),
    )
    assert (m1.quantity_before, m1.quantity_change, m1.quantity_after) == (20, -3, 17)
    # Idempotent replay on adjustment
    m1_replay = adj.adjust_stock(
        owner_ctx,
        InventoryAdjustmentRequest(
            batch_id=consign_batch.id,
            adjustment_reason=AdjustmentReason.DAMAGED,
            quantity_change=-3,
            idempotency_key="dmg-1",
        ),
    )
    assert m1_replay.id == m1.id

    # 2. Supplier return (-5) -> 12; blocked on store_owned batch
    m2 = adj.adjust_stock(
        owner_ctx,
        InventoryAdjustmentRequest(
            batch_id=consign_batch.id,
            adjustment_reason=AdjustmentReason.SUPPLIER_RETURN,
            quantity_change=-5,
        ),
    )
    assert m2.quantity_after == 12
    with pytest.raises(InvalidInventoryStateError):
        adj.adjust_stock(
            owner_ctx,
            InventoryAdjustmentRequest(
                batch_id=store_batch.id,
                adjustment_reason=AdjustmentReason.SUPPLIER_RETURN,
                quantity_change=-1,
            ),
        )

    # 3. Customer return (+2) -> 14; blocked on expired batch
    m3 = adj.adjust_stock(
        owner_ctx,
        InventoryAdjustmentRequest(
            batch_id=consign_batch.id,
            adjustment_reason=AdjustmentReason.CUSTOMER_RETURN,
            quantity_change=2,
        ),
    )
    assert m3.quantity_after == 14
    with pytest.raises(InvalidInventoryStateError):
        adj.adjust_stock(
            owner_ctx,
            InventoryAdjustmentRequest(
                batch_id=expired_batch.id,
                adjustment_reason=AdjustmentReason.CUSTOMER_RETURN,
                quantity_change=1,
            ),
        )

    # 4. Physical correction (+10 -> 24, then -2 -> 22, both positive & negative supported)
    m4 = adj.adjust_stock(
        owner_ctx,
        InventoryAdjustmentRequest(
            batch_id=consign_batch.id,
            adjustment_reason=AdjustmentReason.PHYSICAL_CORRECTION,
            quantity_change=10,
            description="Stock opname menemukan 10 kotak ekstra",
        ),
    )
    assert m4.quantity_after == 24
    m4b = adj.adjust_stock(
        owner_ctx,
        InventoryAdjustmentRequest(
            batch_id=consign_batch.id,
            adjustment_reason=AdjustmentReason.PHYSICAL_CORRECTION,
            quantity_change=-2,
            description="Selisih hitung fisik berkurang 2 kotak",
        ),
    )
    assert m4b.quantity_after == 22

    # 5. Expired write-off (-8 -> 0, batch marked expired)
    m5 = adj.adjust_stock(
        owner_ctx,
        InventoryAdjustmentRequest(
            batch_id=expired_batch.id,
            adjustment_reason=AdjustmentReason.EXPIRED,
            quantity_change=-8,
            description="Pemusnahan produk kedaluwarsa",
        ),
    )
    assert m5.quantity_after == 0
    db.expire_all()
    assert db.get(InventoryBatch, expired_batch.id).status == BatchStatus.EXPIRED.value

    # 6. Negative stock and invalid direction rejected cleanly
    with pytest.raises(InsufficientStockError):
        adj.adjust_stock(
            owner_ctx,
            InventoryAdjustmentRequest(
                batch_id=store_batch.id,
                adjustment_reason=AdjustmentReason.DAMAGED,
                quantity_change=-11,
            ),
        )
    with pytest.raises(InvalidInventoryDataError):
        adj.adjust_stock(
            owner_ctx,
            InventoryAdjustmentRequest(
                batch_id=store_batch.id,
                adjustment_reason=AdjustmentReason.DAMAGED,
                quantity_change=2,
            ),
        )


@pytest.mark.unit
def test_expiry_monitoring_configurable_threshold_and_null_expiry() -> None:
    engine = _make_engine()
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    ids, owner_ctx = _seed_store(db)

    ref_date = date(2026, 12, 5)
    _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="EXP-PAST",
        qty=5,
        received_at=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 4),
        expiration_status=ExpirationStatus.KNOWN,
    )
    _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="EXP-TODAY",
        qty=5,
        received_at=datetime(2026, 12, 2, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 5),
        expiration_status=ExpirationStatus.KNOWN,
    )
    _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="EXP-IN-4D",
        qty=5,
        received_at=datetime(2026, 12, 3, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 9),
        expiration_status=ExpirationStatus.KNOWN,
    )
    _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["souvenir"],
        batch_code="NO-EXP",
        qty=5,
        received_at=datetime(2026, 12, 3, 8, 0, tzinfo=UTC),
        expiry_date=None,
        expiration_status=ExpirationStatus.NOT_APPLICABLE,
    )

    monitor = ExpiryMonitoringService(db)
    # Default threshold is 3 days -> only EXP-TODAY (0d) appears, NOT EXP-IN-4D or NO-EXP
    near_default = monitor.list_near_expiry(owner_ctx, as_of_date=ref_date)
    assert [i.batch_code for i in near_default.items] == ["EXP-TODAY"]
    assert near_default.items[0].expiry_state == "expiring_today"

    # Configure store threshold to 5 days -> both EXP-TODAY and EXP-IN-4D appear
    updated = monitor.update_settings(
        owner_ctx,
        UpdateInventorySettingsRequest(expiry_warning_days=5, timezone="Asia/Jakarta"),
    )
    assert updated.expiry_warning_days == 5
    near_5d = monitor.list_near_expiry(owner_ctx, as_of_date=ref_date)
    assert [i.batch_code for i in near_5d.items] == ["EXP-TODAY", "EXP-IN-4D"]

    # Expired check returns EXP-PAST only and does not mutate remaining_quantity
    expired = monitor.list_expired(owner_ctx, as_of_date=ref_date)
    assert [i.batch_code for i in expired.items] == ["EXP-PAST"]
    assert expired.items[0].remaining_quantity == 5


@pytest.mark.unit
def test_concurrent_fefo_deduction_prevents_overselling(tmp_path: Path) -> None:
    """Two concurrent threads each requesting 20 units from a 30-unit batch: strictly 1 succeeds."""
    db_file = tmp_path / "concurrent_fefo.db"
    engine = _make_engine(f"sqlite+pysqlite:///{db_file.as_posix()}")
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    with factory() as setup_db:
        ids, owner_ctx = _seed_store(setup_db)
        batch = _insert_batch(
            setup_db,
            store_id=ids["store"],
            product_id=ids["bakpia"],
            batch_code="CONC-B1",
            qty=30,
            received_at=datetime.now(UTC) - timedelta(hours=1),
            expiry_date=get_business_today() + timedelta(days=5),
            expiration_status=ExpirationStatus.KNOWN,
        )
        batch_id = batch.id

    barrier = threading.Barrier(2)

    def _worker(idx: int) -> str:
        with factory() as worker_db:
            barrier.wait()
            try:
                FEFOAllocationService(worker_db).consume_allocation(
                    owner_ctx,
                    FEFOConsumeRequest(
                        product_id=ids["bakpia"],
                        quantity=20,
                        reference_id=f"CONC-ORD-{idx}",
                        idempotency_key=f"conc-key-{idx}",
                        payment_verified=True,
                    ),
                )
                return "ok"
            except InsufficientStockError:
                return "insufficient"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_worker, [1, 2]))

    assert sorted(outcomes) == ["insufficient", "ok"]
    with factory() as verify_db:
        final_batch = verify_db.get(InventoryBatch, batch_id)
        assert final_batch is not None
        assert final_batch.remaining_quantity == 10
        moves = verify_db.scalars(
            select(StockMovement).where(StockMovement.batch_id == batch_id)
        ).all()
        assert len(moves) == 1
        assert moves[0].quantity_change == -20
    engine.dispose()


@pytest.mark.unit
def test_fefo_database_rollback_leaves_zero_partial_deduction_or_audit() -> None:
    """Failure during multi-batch FEFO deduction rolls back batch 1 and audit logs completely."""
    engine = _make_engine()
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    ids, owner_ctx = _seed_store(db)
    ref_date = date(2026, 12, 5)

    b1 = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="RB-1",
        qty=10,
        received_at=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 10),
        expiration_status=ExpirationStatus.KNOWN,
    )
    b2 = _insert_batch(
        db,
        store_id=ids["store"],
        product_id=ids["bakpia"],
        batch_code="RB-2",
        qty=10,
        received_at=datetime(2026, 12, 2, 8, 0, tzinfo=UTC),
        expiry_date=date(2026, 12, 12),
        expiration_status=ExpirationStatus.KNOWN,
    )

    fefo = FEFOAllocationService(db)
    with (
        patch.object(db, "commit", side_effect=RuntimeError("Simulated DB crash on commit")),
        pytest.raises(RuntimeError, match="Simulated DB crash"),
    ):
        fefo.consume_allocation(
            owner_ctx,
            FEFOConsumeRequest(
                product_id=ids["bakpia"],
                quantity=15,
                reference_id="ORD-CRASH",
                idempotency_key="crash-key-1",
                payment_verified=True,
                as_of_date=ref_date,
            ),
        )

    db.expire_all()
    assert db.get(InventoryBatch, b1.id).remaining_quantity == 10
    assert db.get(InventoryBatch, b2.id).remaining_quantity == 10
    assert db.scalars(select(StockMovement)).all() == []
    assert db.scalars(select(AuditLog)).all() == []


@pytest.mark.unit
def test_store_owned_intake_idempotency_and_db_negative_constraint() -> None:
    engine = _make_engine()
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    ids, owner_ctx = _seed_store(db)

    rec = InventoryReceivingService(db)
    first = rec.create_store_owned_batch(
        owner_ctx,
        CreateStoreOwnedBatchRequest(
            product_id=ids["souvenir"],
            quantity=15,
            batch_code="OWN-001",
            expiration_status=ExpirationStatus.NOT_APPLICABLE,
            idempotency_key="intake-001",
        ),
    )
    replay = rec.create_store_owned_batch(
        owner_ctx,
        CreateStoreOwnedBatchRequest(
            product_id=ids["souvenir"],
            quantity=15,
            batch_code="OWN-001",
            expiration_status=ExpirationStatus.NOT_APPLICABLE,
            idempotency_key="intake-001",
        ),
    )
    assert replay.id == first.id

    # Duplicate batch_code without same idempotency_key is strictly rejected
    with pytest.raises(DuplicateBatchError):
        rec.create_store_owned_batch(
            owner_ctx,
            CreateStoreOwnedBatchRequest(
                product_id=ids["souvenir"],
                quantity=5,
                batch_code="OWN-001",
                expiration_status=ExpirationStatus.NOT_APPLICABLE,
            ),
        )

    # Reusing idempotency_key with different payload raises IdempotencyConflictError
    with pytest.raises(IdempotencyConflictError):
        rec.create_store_owned_batch(
            owner_ctx,
            CreateStoreOwnedBatchRequest(
                product_id=ids["souvenir"],
                quantity=20,
                batch_code="OWN-001",
                expiration_status=ExpirationStatus.NOT_APPLICABLE,
                idempotency_key="intake-001",
            ),
        )

    # Database-level check constraint rejects negative remaining_quantity directly
    batch = db.get(InventoryBatch, first.id)
    assert batch is not None
    batch.remaining_quantity = -1
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


@pytest.mark.unit
def test_receipt_confirmation_rollback_on_inventory_posting_failure() -> None:
    """Failure during receipt->batch posting rolls back receipt status, batches & audits."""
    engine = _make_engine()
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    ids, owner_ctx = _seed_store(db)
    today = get_business_today()

    agreement = ConsignmentAgreement(
        store_id=ids["store"],
        supplier_id=ids["supplier"],
        agreement_number="AGR-RB-1",
        terms_summary="Rollback test",
        terms_data={"scheme": "fixed"},
        effective_from=today - timedelta(days=1),
        effective_until=today + timedelta(days=30),
        status="active",
        version=1,
        approved_by=ids["owner"],
        approved_at=datetime.now(UTC),
    )
    link = SupplierProduct(
        store_id=ids["store"],
        supplier_id=ids["supplier"],
        product_id=ids["bakpia"],
        relationship_status="active",
    )
    db.add_all([agreement, link])
    db.commit()

    receipt_svc = ConsignmentReceiptService(db)
    draft = receipt_svc.create_receipt(
        owner_ctx,
        CreateReceiptRequest(
            supplier_id=ids["supplier"],
            agreement_id=agreement.id,
            items=[
                ReceiptItemInput(
                    product_id=ids["bakpia"],
                    quantity=25,
                    expiration_status=ExpirationStatus.KNOWN,
                    expiration_date=today + timedelta(days=4),
                )
            ],
        ),
    )
    audit_count_before = len(db.scalars(select(AuditLog)).all())

    with (
        patch.object(
            InventoryReceivingService,
            "post_confirmed_receipt_in_tx",
            side_effect=RuntimeError("Simulated posting crash"),
        ),
        pytest.raises(RuntimeError, match="Simulated posting crash"),
    ):
        receipt_svc.confirm_receipt(owner_ctx, draft.id)

    db.expire_all()
    persisted = db.get(ConsignmentReceipt, draft.id)
    assert persisted is not None
    assert persisted.status == ReceiptStatus.DRAFT.value
    assert persisted.inventory_posting_status == "not_applicable"
    assert db.scalars(select(InventoryBatch)).all() == []
    assert db.scalars(select(StockMovement)).all() == []
    assert len(db.scalars(select(AuditLog)).all()) == audit_count_before
