"""Unit tests for Product validation, normalization, service business logic, and audit logs."""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.dependencies import AuthContext
from app.core.security.permissions import Permission, UserRole, get_permissions_for_role
from app.db.models import AuditLog, Base, Store, User
from app.modules.products.exceptions import (
    DuplicateProductError,
    InvalidProductDataError,
)
from app.modules.products.schemas import CreateProductRequest, UpdateProductRequest
from app.modules.products.service import ProductService
from app.modules.products.validators import (
    ProductStatus,
    clean_display_text,
    normalize_catalog_text,
    validate_sale_price,
    validate_shelf_life_days,
)
from app.shared.exceptions.base import ForbiddenError


def _make_session() -> tuple[Session, uuid.UUID, AuthContext, AuthContext]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()

    store = Store(name="Toko Oleh-Oleh Jogja", status="active")
    db.add(store)
    db.flush()

    owner = User(
        store_id=store.id,
        email="owner@jogja.id",
        full_name="Pemilik Toko",
        password_hash="$argon2id$dummy",
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    cashier = User(
        store_id=store.id,
        email="cashier@jogja.id",
        full_name="Kasir Satu",
        password_hash="$argon2id$dummy",
        role=UserRole.CASHIER.value,
        is_active=True,
    )
    db.add_all([owner, cashier])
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
    cashier_ctx = AuthContext(
        user_id=cashier.id,
        session_id=uuid.uuid4(),
        email=cashier.email,
        full_name=cashier.full_name,
        role=UserRole.CASHIER,
        store_id=store.id,
        is_active=True,
        permissions=get_permissions_for_role(UserRole.CASHIER),
    )
    return db, store.id, owner_ctx, cashier_ctx


@pytest.mark.unit
def test_catalog_normalization_and_validation_rules() -> None:
    assert normalize_catalog_text("Bakpia Original") == "bakpia original"
    assert normalize_catalog_text("  bakpia   original ") == "bakpia original"
    assert normalize_catalog_text("BAKPIA ORIGINAL") == "bakpia original"
    assert normalize_catalog_text("Bakpia Cokelat") != normalize_catalog_text("Bakpia Original")

    assert validate_sale_price(Decimal("25000")) == Decimal("25000.00")
    assert validate_sale_price("12500.50") == Decimal("12500.50")
    assert validate_sale_price(Decimal("0")) == Decimal("0.00")

    for bad_price in (
        Decimal("-1.00"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("100.123"),
        12.5,
        True,
    ):
        with pytest.raises(InvalidProductDataError):
            validate_sale_price(bad_price)

    assert validate_shelf_life_days(None) is None
    assert validate_shelf_life_days(7) == 7
    for bad_days in (0, -3, 3651, True):
        with pytest.raises(InvalidProductDataError):
            validate_shelf_life_days(bad_days)

    with pytest.raises(InvalidProductDataError):
        clean_display_text("   ", field_name="Product name", max_length=200)
    with pytest.raises(InvalidProductDataError):
        clean_display_text("Bakpia\x00Bad", field_name="Product name", max_length=200)


@pytest.mark.unit
def test_product_lifecycle_updates_deactivation_and_audit_events() -> None:
    db, store_id, owner_ctx, cashier_ctx = _make_session()
    try:
        service = ProductService(db)

        created = service.create_product(
            owner_ctx,
            CreateProductRequest(
                name="  Bakpia   Original ",
                category=" Kue Basah ",
                unit=" kotAk ",
                sale_price=Decimal("35000"),
                shelf_life_days=7,
                aliases=["Bakpia ori"],
            ),
        )
        assert created.name == "Bakpia Original"
        assert created.normalized_name == "bakpia original"
        assert created.category == "Kue Basah"
        assert created.unit == "kotAk"
        assert created.sale_price == Decimal("35000.00")
        assert created.status == ProductStatus.ACTIVE
        assert created.shelf_life_days == 7
        assert len(created.aliases) == 1

        # Duplicate normalized name rejected
        with pytest.raises(DuplicateProductError):
            service.create_product(
                owner_ctx,
                CreateProductRequest(
                    name="BAKPIA ORIGINAL",
                    category="Kue Basah",
                    unit="kotak",
                    sale_price=Decimal("35000"),
                ),
            )

        # Price update + clearing nullable shelf life
        updated = service.update_product(
            owner_ctx,
            created.id,
            UpdateProductRequest(
                sale_price=Decimal("37500.00"),
                shelf_life_days=None,
            ),
        )
        assert updated.sale_price == Decimal("37500.00")
        assert updated.shelf_life_days is None

        # No-op update produces zero additional audit rows
        audit_count_before_noop = len(db.scalars(select(AuditLog)).all())
        service.update_product(
            owner_ctx,
            created.id,
            UpdateProductRequest(sale_price=Decimal("37500.00")),
        )
        assert len(db.scalars(select(AuditLog)).all()) == audit_count_before_noop

        # Deactivate preserves record & aliases, hides from cashier
        deactivated = service.deactivate_product(owner_ctx, created.id)
        assert deactivated.status == ProductStatus.INACTIVE
        assert len(deactivated.aliases) == 1

        # Idempotent second deactivation does not double-log
        audit_count_after_deact = len(db.scalars(select(AuditLog)).all())
        service.deactivate_product(owner_ctx, created.id)
        assert len(db.scalars(select(AuditLog)).all()) == audit_count_after_deact

        assert Permission.PRODUCTS_READ in cashier_ctx.permissions
        with pytest.raises(ForbiddenError):
            service.get_product(cashier_ctx, created.id)

        actions = [
            row.action
            for row in db.scalars(
                select(AuditLog).where(AuditLog.store_id == store_id).order_by(AuditLog.created_at)
            ).all()
        ]
        assert actions == [
            "product.created",
            "product_alias.created",
            "product.price_changed",
            "product.updated",
            "product.deactivated",
        ]

        price_audit = db.scalars(
            select(AuditLog).where(AuditLog.action == "product.price_changed")
        ).first()
        assert price_audit is not None
        assert price_audit.metadata_json == {
            "previous_sale_price": "35000.00",
            "new_sale_price": "37500.00",
        }
    finally:
        db.close()


@pytest.mark.unit
def test_failed_commit_rolls_back_audit_and_emits_no_misleading_success_log(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from sqlalchemy.exc import IntegrityError

    from app.modules.audit.service import AuditService

    db, store_id, owner_ctx, _ = _make_session()
    try:
        # Ensure secret values in AuditService metadata are sanitized
        audit = AuditService(db)
        entry = audit.record_event(
            store_id=store_id,
            actor_id=owner_ctx.user_id,
            action="product.updated",
            entity_type="product",
            entity_id=uuid.uuid4(),
            metadata={"access_token": "leaked-tok-999", "note": "safe-note"},
        )
        assert entry.metadata_json == {"access_token": "[REDACTED]", "note": "safe-note"}
        db.rollback()
        audit.discard_pending_events()

        # Simulate concurrent DB unique constraint race at commit time
        service = ProductService(db)

        def fail_commit() -> None:
            raise IntegrityError("INSERT INTO products", {}, Exception("duplicate key"))

        monkeypatch.setattr(db, "commit", fail_commit)
        with caplog.at_level("INFO", logger="app.security.audit"):
            caplog.clear()
            with pytest.raises(DuplicateProductError):
                service.create_product(
                    owner_ctx,
                    CreateProductRequest(
                        name="Concurrent Bakpia",
                        category="Kue",
                        unit="kotak",
                        sale_price=Decimal("30000"),
                    ),
                )
            # Zero misleading success log events emitted on failed commit
            assert caplog.records == []

        assert db.scalars(select(AuditLog)).all() == []
    finally:
        db.close()
