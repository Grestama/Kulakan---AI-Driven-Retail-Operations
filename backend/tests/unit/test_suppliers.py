"""Unit tests for Supplier validation, service lifecycle, and SupplierProduct relationships."""

import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security.dependencies import AuthContext
from app.core.security.permissions import UserRole, get_permissions_for_role
from app.db.models import AuditLog, Base, Product, Store, User
from app.modules.products.validators import ProductStatus
from app.modules.suppliers.exceptions import (
    DuplicateSupplierCodeError,
    DuplicateSupplierProductError,
    InvalidSupplierDataError,
    SupplierAccountAlreadyLinkedError,
    SupplierInactiveError,
)
from app.modules.suppliers.schemas import (
    AddSupplierProductRequest,
    CreateSupplierRequest,
    LinkSupplierAccountRequest,
    UpdateSupplierRequest,
)
from app.modules.suppliers.service import SupplierService
from app.modules.suppliers.validators import (
    CooperationStatus,
    RelationshipStatus,
    validate_phone,
    validate_supplier_code,
)
from app.shared.exceptions.base import ForbiddenError, ValidationAppError


def _make_supplier_session() -> tuple[Session, dict[str, uuid.UUID], AuthContext, AuthContext]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()

    store_a = Store(name="Toko Oleh-Oleh A", status="active")
    store_b = Store(name="Toko Batik B", status="active")
    db.add_all([store_a, store_b])
    db.flush()

    owner_a = User(
        store_id=store_a.id,
        email="owner_a@jogja.id",
        full_name="Pemilik A",
        password_hash="$argon2id$dummy",
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    owner_b = User(
        store_id=store_b.id,
        email="owner_b@solo.id",
        full_name="Pemilik B",
        password_hash="$argon2id$dummy",
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    db.add_all([owner_a, owner_b])
    db.flush()

    product_a = Product(
        store_id=store_a.id,
        name="Bakpia Pathok 25",
        normalized_name="bakpia pathok 25",
        category="Oleh-Oleh",
        unit="kotak",
        sale_price=45000,
        status=ProductStatus.ACTIVE.value,
    )
    product_b = Product(
        store_id=store_b.id,
        name="Batik Tulis",
        normalized_name="batik tulis",
        category="Pakaian",
        unit="pcs",
        sale_price=250000,
        status=ProductStatus.ACTIVE.value,
    )
    db.add_all([product_a, product_b])
    db.commit()

    actor_a = AuthContext(
        user_id=owner_a.id,
        session_id=uuid.uuid4(),
        email=owner_a.email,
        full_name=owner_a.full_name,
        role=UserRole.STORE_OWNER,
        store_id=store_a.id,
        is_active=True,
        permissions=get_permissions_for_role(UserRole.STORE_OWNER),
    )
    actor_b = AuthContext(
        user_id=owner_b.id,
        session_id=uuid.uuid4(),
        email=owner_b.email,
        full_name=owner_b.full_name,
        role=UserRole.STORE_OWNER,
        store_id=store_b.id,
        is_active=True,
        permissions=get_permissions_for_role(UserRole.STORE_OWNER),
    )
    ids = {
        "store_a": store_a.id,
        "store_b": store_b.id,
        "product_a": product_a.id,
        "product_b": product_b.id,
    }
    return db, ids, actor_a, actor_b


@pytest.mark.unit
def test_supplier_code_and_phone_validators() -> None:
    assert validate_supplier_code("  sup-jogja_01 ") == "SUP-JOGJA_01"
    with pytest.raises(InvalidSupplierDataError):
        validate_supplier_code("  ")
    with pytest.raises(InvalidSupplierDataError):
        validate_supplier_code("x")
    with pytest.raises(InvalidSupplierDataError):
        validate_supplier_code("SUP INVALID CODE!")

    assert validate_phone("  +62 812-3456-7890  ") == "+62 812-3456-7890"
    assert validate_phone(None) is None
    with pytest.raises(InvalidSupplierDataError):
        validate_phone("12345")
    with pytest.raises(InvalidSupplierDataError):
        validate_phone("not-a-phone-abc")


@pytest.mark.unit
def test_supplier_crud_duplicate_code_and_deactivation_revokes_qr() -> None:
    db, ids, actor_a, actor_b = _make_supplier_session()
    service = SupplierService(db)

    created = service.create_supplier(
        actor_a,
        CreateSupplierRequest(
            supplier_code="sup-bakpia-01",
            name="  UMKM   Bakpia Lestari ",
            contact_person="Ibu Sari",
            phone="+62 811-2233-4455",
            email="sari@bakpia.id",
            business_location="Pathuk, Yogyakarta",
        ),
    )
    assert created.supplier_code == "SUP-BAKPIA-01"
    assert created.name == "UMKM Bakpia Lestari"
    assert created.cooperation_status == CooperationStatus.ACTIVE

    # Same store cannot reuse supplier_code
    with pytest.raises(DuplicateSupplierCodeError):
        service.create_supplier(
            actor_a,
            CreateSupplierRequest(supplier_code="SUP-BAKPIA-01", name="Duplicate Supplier"),
        )

    # Another store CAN use the same supplier_code independently
    created_b = service.create_supplier(
        actor_b,
        CreateSupplierRequest(supplier_code="SUP-BAKPIA-01", name="Pemasok Toko B"),
    )
    assert created_b.store_id == ids["store_b"]

    # Generate QR then deactivate supplier -> QR gets revoked automatically
    qr = service.generate_qr(actor_a, created.id)
    assert qr.is_active is True

    deactivated = service.deactivate_supplier(actor_a, created.id)
    assert deactivated.cooperation_status == CooperationStatus.INACTIVE
    assert deactivated.qr_is_active is False

    # Generating QR for inactive supplier must fail
    with pytest.raises(SupplierInactiveError):
        service.generate_qr(actor_a, created.id)

    actions = {row.action for row in db.scalars(select(AuditLog)).all()}
    assert {"supplier.created", "supplier.qr_generated", "supplier.deactivated"} <= actions


@pytest.mark.unit
def test_supplier_product_mapping_supports_multiple_suppliers_and_soft_deactivation() -> None:
    db, ids, actor_a, actor_b = _make_supplier_session()
    service = SupplierService(db)

    sup1 = service.create_supplier(
        actor_a,
        CreateSupplierRequest(supplier_code="SUP-001", name="Pemasok Satu"),
    )
    sup2 = service.create_supplier(
        actor_a,
        CreateSupplierRequest(supplier_code="SUP-002", name="Pemasok Dua"),
    )

    # Both Store A suppliers may supply the same Store A catalog product
    link1 = service.add_supplier_product(
        actor_a,
        sup1.id,
        AddSupplierProductRequest(product_id=ids["product_a"], notes="Batch pagi"),
    )
    link2 = service.add_supplier_product(
        actor_a,
        sup2.id,
        AddSupplierProductRequest(product_id=ids["product_a"], notes="Batch siang"),
    )
    assert link1.product_id == ids["product_a"]
    assert link2.product_id == ids["product_a"]

    # Duplicate active link fails cleanly
    with pytest.raises(DuplicateSupplierProductError):
        service.add_supplier_product(
            actor_a,
            sup1.id,
            AddSupplierProductRequest(product_id=ids["product_a"]),
        )

    # Linking product from Store B is rejected for Store A
    with pytest.raises(ForbiddenError):
        service.add_supplier_product(
            actor_a,
            sup1.id,
            AddSupplierProductRequest(product_id=ids["product_b"]),
        )

    # Soft deactivation hides from active list, keeps history with include_inactive=True
    deactivated = service.deactivate_supplier_product(actor_a, sup1.id, ids["product_a"])
    assert deactivated.relationship_status == RelationshipStatus.INACTIVE
    assert service.list_supplier_products(actor_a, sup1.id).total == 0
    assert service.list_supplier_products(actor_a, sup1.id, include_inactive=True).total == 1

    # Re-linking reactivates cleanly without integrity error
    reactivated = service.add_supplier_product(
        actor_a,
        sup1.id,
        AddSupplierProductRequest(product_id=ids["product_a"], notes="Aktif kembali"),
    )
    assert reactivated.relationship_status == RelationshipStatus.ACTIVE


@pytest.mark.unit
def test_supplier_account_linkage_enforces_one_to_one_and_role_constraints() -> None:
    db, _ids, actor_a, _actor_b = _make_supplier_session()
    service = SupplierService(db)

    sup1 = service.create_supplier(
        actor_a,
        CreateSupplierRequest(supplier_code="SUP-PORTAL-1", name="Pemasok Portal"),
    )
    sup2 = service.create_supplier(
        actor_a,
        CreateSupplierRequest(supplier_code="SUP-PORTAL-2", name="Pemasok Lain"),
    )

    linked = service.link_supplier_account(
        actor_a,
        sup1.id,
        LinkSupplierAccountRequest(
            email="portal1@vendor.id",
            full_name="Akun Vendor 1",
            password="VendorPass123!",
        ),
    )
    assert linked.role == UserRole.SUPPLIER.value
    assert linked.supplier_id == sup1.id

    # Linking another account to already linked supplier raises conflict
    with pytest.raises(SupplierAccountAlreadyLinkedError):
        service.link_supplier_account(
            actor_a,
            sup1.id,
            LinkSupplierAccountRequest(
                email="other@vendor.id",
                full_name="Other",
                password="VendorPass123!",
            ),
        )

    # Reusing the same supplier user_id for a second supplier profile raises conflict
    with pytest.raises(SupplierAccountAlreadyLinkedError):
        service.link_supplier_account(
            actor_a,
            sup2.id,
            LinkSupplierAccountRequest(existing_user_id=linked.user_id),
        )

    # Update email rejection on blank contact_person
    with pytest.raises(ValidationAppError):
        service.update_supplier(actor_a, sup1.id, UpdateSupplierRequest(contact_person="   "))
