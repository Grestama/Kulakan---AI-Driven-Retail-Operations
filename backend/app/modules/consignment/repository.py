"""SQLAlchemy repository for store-scoped ConsignmentAgreements and Receipts."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.consignment_receipt import ConsignmentReceipt
from app.db.models.product import Product
from app.db.models.supplier import Supplier
from app.db.models.supplier_product import SupplierProduct
from app.db.repositories.base import BaseRepository
from app.modules.consignment.schemas import AgreementStatus, ReceiptStatus


class ConsignmentRepository(BaseRepository[ConsignmentAgreement]):
    """Data access layer for consignment agreements and digital receipts."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, ConsignmentAgreement)

    def get_supplier_by_id(self, supplier_id: uuid.UUID) -> Supplier | None:
        """Fetch a Supplier by ID."""
        return self.session.get(Supplier, supplier_id)

    def get_product_by_id(self, product_id: uuid.UUID) -> Product | None:
        """Fetch a catalog Product by ID."""
        return self.session.get(Product, product_id)

    def get_products_by_ids(self, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, Product]:
        """Batch-fetch Products by IDs without N+1 queries."""
        if not product_ids:
            return {}
        stmt = select(Product).where(Product.id.in_(product_ids))
        products = list(self.session.scalars(stmt).all())
        return {p.id: p for p in products}

    def get_supplier_product_links(
        self,
        supplier_id: uuid.UUID,
        product_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, SupplierProduct]:
        """Batch-fetch SupplierProduct records for a supplier and product ID set."""
        if not product_ids:
            return {}
        stmt = select(SupplierProduct).where(
            SupplierProduct.supplier_id == supplier_id,
            SupplierProduct.product_id.in_(product_ids),
        )
        links = list(self.session.scalars(stmt).all())
        return {link.product_id: link for link in links}

    def get_agreement_by_id(self, agreement_id: uuid.UUID) -> ConsignmentAgreement | None:
        """Fetch a ConsignmentAgreement by ID."""
        return self.session.get(ConsignmentAgreement, agreement_id)

    def get_agreement_by_number(
        self,
        store_id: uuid.UUID,
        agreement_number: str,
    ) -> ConsignmentAgreement | None:
        """Fetch an agreement by store and unique agreement_number."""
        stmt = select(ConsignmentAgreement).where(
            ConsignmentAgreement.store_id == store_id,
            ConsignmentAgreement.agreement_number == agreement_number,
        )
        return self.session.scalars(stmt).first()

    def list_agreements(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID | None = None,
        status: AgreementStatus | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[ConsignmentAgreement], int]:
        """List store-scoped consignment agreements with optional supplier/status filters."""
        filters = [ConsignmentAgreement.store_id == store_id]
        if supplier_id is not None:
            filters.append(ConsignmentAgreement.supplier_id == supplier_id)
        if status is not None:
            filters.append(ConsignmentAgreement.status == status.value)

        count_stmt = select(func.count()).select_from(ConsignmentAgreement).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        data_stmt = (
            select(ConsignmentAgreement)
            .where(*filters)
            .order_by(
                ConsignmentAgreement.created_at.desc(),
                ConsignmentAgreement.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
        items = list(self.session.scalars(data_stmt).all())
        return items, total

    def get_receipt_by_id(self, receipt_id: uuid.UUID) -> ConsignmentReceipt | None:
        """Fetch a ConsignmentReceipt by ID with eager-loaded items."""
        stmt = (
            select(ConsignmentReceipt)
            .options(selectinload(ConsignmentReceipt.items))
            .where(ConsignmentReceipt.id == receipt_id)
        )
        return self.session.scalars(stmt).first()

    def list_receipts(
        self,
        *,
        store_id: uuid.UUID,
        supplier_id: uuid.UUID | None = None,
        agreement_id: uuid.UUID | None = None,
        status: ReceiptStatus | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[ConsignmentReceipt], int]:
        """List store-scoped receipts with eager-loaded items and pagination."""
        filters = [ConsignmentReceipt.store_id == store_id]
        if supplier_id is not None:
            filters.append(ConsignmentReceipt.supplier_id == supplier_id)
        if agreement_id is not None:
            filters.append(ConsignmentReceipt.agreement_id == agreement_id)
        if status is not None:
            filters.append(ConsignmentReceipt.status == status.value)

        count_stmt = select(func.count()).select_from(ConsignmentReceipt).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        data_stmt = (
            select(ConsignmentReceipt)
            .options(selectinload(ConsignmentReceipt.items))
            .where(*filters)
            .order_by(
                ConsignmentReceipt.received_at.desc(),
                ConsignmentReceipt.created_at.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
        items = list(self.session.scalars(data_stmt).all())
        return items, total
