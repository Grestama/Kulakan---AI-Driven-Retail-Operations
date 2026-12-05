"""SQLAlchemy repository for store-scoped Suppliers, SupplierProducts, and QR identities."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.product import Product
from app.db.models.store import Store
from app.db.models.supplier import Supplier, SupplierQRIdentity
from app.db.models.supplier_product import SupplierProduct
from app.db.models.user import User
from app.db.repositories.base import BaseRepository
from app.modules.suppliers.validators import CooperationStatus, RelationshipStatus


class SupplierRepository(BaseRepository[Supplier]):
    """Data access layer for store-scoped suppliers, product mappings, and QR tokens."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, Supplier)

    def get_store_by_id(self, store_id: uuid.UUID) -> Store | None:
        """Fetch a Store tenant entity by ID."""
        return self.session.get(Store, store_id)

    def get_by_supplier_code(self, store_id: uuid.UUID, supplier_code: str) -> Supplier | None:
        """Look up a supplier within a store by unique supplier_code."""
        stmt = select(Supplier).where(
            Supplier.store_id == store_id,
            Supplier.supplier_code == supplier_code,
        )
        return self.session.scalars(stmt).first()

    def get_by_user_id(self, user_id: uuid.UUID) -> Supplier | None:
        """Look up a supplier linked to a specific User ID."""
        stmt = select(Supplier).where(Supplier.user_id == user_id)
        return self.session.scalars(stmt).first()

    def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        """Fetch a User account by ID."""
        return self.session.get(User, user_id)

    def get_user_by_email(self, normalized_email: str) -> User | None:
        """Fetch a User account by normalized lowercase email."""
        stmt = select(User).where(User.email == normalized_email)
        return self.session.scalars(stmt).first()

    def get_product_by_id(self, product_id: uuid.UUID) -> Product | None:
        """Fetch a catalog Product by ID."""
        return self.session.get(Product, product_id)

    def list_suppliers(
        self,
        *,
        store_id: uuid.UUID,
        normalized_search: str | None = None,
        cooperation_status: CooperationStatus | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[Supplier], int]:
        """List store-scoped suppliers with escaped search, status filter, and pagination."""
        filters = [Supplier.store_id == store_id]
        if cooperation_status is not None:
            filters.append(Supplier.cooperation_status == cooperation_status.value)
        if normalized_search:
            filters.append(
                or_(
                    Supplier.normalized_name.contains(normalized_search, autoescape=True),
                    func.lower(Supplier.supplier_code).contains(normalized_search, autoescape=True),
                )
            )

        count_stmt = select(func.count()).select_from(Supplier).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        data_stmt = (
            select(Supplier)
            .where(*filters)
            .order_by(Supplier.name.asc(), Supplier.id.asc())
            .offset(offset)
            .limit(limit)
        )
        items = list(self.session.scalars(data_stmt).all())
        return items, total

    def get_supplier_product(
        self,
        supplier_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> SupplierProduct | None:
        """Fetch a supplier-product link strictly scoped to supplier and product."""
        stmt = (
            select(SupplierProduct)
            .options(selectinload(SupplierProduct.product))
            .where(
                SupplierProduct.supplier_id == supplier_id,
                SupplierProduct.product_id == product_id,
            )
        )
        return self.session.scalars(stmt).first()

    def list_supplier_products(
        self,
        supplier_id: uuid.UUID,
        *,
        active_only: bool = True,
    ) -> list[SupplierProduct]:
        """List products linked to a supplier without N+1 product loading."""
        stmt = (
            select(SupplierProduct)
            .options(selectinload(SupplierProduct.product))
            .where(SupplierProduct.supplier_id == supplier_id)
        )
        if active_only:
            stmt = stmt.where(
                SupplierProduct.relationship_status == RelationshipStatus.ACTIVE.value
            )
        stmt = stmt.order_by(SupplierProduct.created_at.asc())
        return list(self.session.scalars(stmt).all())

    def get_qr_identity_by_code(self, qr_code_id: str) -> SupplierQRIdentity | None:
        """Fetch a QR identity record by its opaque identifier."""
        stmt = select(SupplierQRIdentity).where(SupplierQRIdentity.qr_code_id == qr_code_id)
        return self.session.scalars(stmt).first()

    def get_active_qr_identity(self, supplier_id: uuid.UUID) -> SupplierQRIdentity | None:
        """Fetch the active QR identity belonging to a supplier, if any."""
        stmt = select(SupplierQRIdentity).where(
            SupplierQRIdentity.supplier_id == supplier_id,
            SupplierQRIdentity.is_active.is_(True),
            SupplierQRIdentity.revoked_at.is_(None),
        )
        return self.session.scalars(stmt).first()

    def list_qr_identities(self, supplier_id: uuid.UUID) -> list[SupplierQRIdentity]:
        """List all historical and active QR identities for a supplier."""
        stmt = (
            select(SupplierQRIdentity)
            .where(SupplierQRIdentity.supplier_id == supplier_id)
            .order_by(SupplierQRIdentity.issued_at.desc())
        )
        return list(self.session.scalars(stmt).all())
