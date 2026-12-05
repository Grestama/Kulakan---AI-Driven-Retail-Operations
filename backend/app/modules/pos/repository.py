"""SQLAlchemy repository for store-scoped Sale (draft carts & orders) and SaleItem queries."""

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.product import Product
from app.db.models.sale import Sale
from app.db.models.sale_item import SaleItem
from app.db.models.store import Store
from app.db.models.user import User
from app.db.repositories.base import BaseRepository
from app.modules.pos.enums import SaleStatus


class POSRepository(BaseRepository[Sale]):
    """Data access layer for POS carts, orders, line items, and supporting store/catalog reads."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, Sale)

    @property
    def is_postgresql(self) -> bool:
        """Return True when the active session dialect supports row-level FOR UPDATE."""
        bind = self.session.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def get_store_by_id(self, store_id: uuid.UUID) -> Store | None:
        return self.session.get(Store, store_id)

    def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        return self.session.get(User, user_id)

    def get_product_by_id(self, product_id: uuid.UUID) -> Product | None:
        return self.session.get(Product, product_id)

    def get_products_by_ids(self, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, Product]:
        """Batch-fetch Products in one query to prevent N+1 queries on multi-item carts."""
        if not product_ids:
            return {}
        stmt = select(Product).where(Product.id.in_(product_ids))
        products = list(self.session.scalars(stmt).all())
        return {p.id: p for p in products}

    def get_sale_by_id(
        self,
        sale_id: uuid.UUID,
        *,
        include_items: bool = True,
        include_relations: bool = False,
        for_update: bool = False,
    ) -> Sale | None:
        """Fetch a Sale/cart by ID with optional eager loading and row locking."""
        stmt = select(Sale).where(Sale.id == sale_id)
        if include_items:
            stmt = stmt.options(selectinload(Sale.items))
        if include_relations:
            stmt = stmt.options(selectinload(Sale.store), selectinload(Sale.cashier))
        if for_update and self.is_postgresql:
            stmt = stmt.with_for_update()
        return self.session.scalars(stmt).first()

    def get_sale_by_transaction_number(
        self,
        transaction_number: str,
        *,
        include_items: bool = True,
    ) -> Sale | None:
        """Fetch a confirmed Sale order by its globally unique transaction_number."""
        stmt = select(Sale).where(Sale.transaction_number == transaction_number)
        if include_items:
            stmt = stmt.options(selectinload(Sale.items))
        return self.session.scalars(stmt).first()

    def get_sale_by_cart_idempotency_key(
        self,
        store_id: uuid.UUID,
        idempotency_key: str,
    ) -> Sale | None:
        """Fetch an existing cart/sale created with the given store-scoped cart idempotency key."""
        stmt = (
            select(Sale)
            .options(selectinload(Sale.items))
            .where(
                Sale.store_id == store_id,
                Sale.cart_idempotency_key == idempotency_key,
            )
        )
        return self.session.scalars(stmt).first()

    def get_sale_by_checkout_idempotency_key(
        self,
        store_id: uuid.UUID,
        idempotency_key: str,
    ) -> Sale | None:
        """Fetch an existing order confirmed with the given checkout idempotency key."""
        stmt = (
            select(Sale)
            .options(selectinload(Sale.items))
            .where(
                Sale.store_id == store_id,
                Sale.checkout_idempotency_key == idempotency_key,
            )
        )
        return self.session.scalars(stmt).first()

    def get_sale_item_by_id(
        self,
        sale_id: uuid.UUID,
        item_id: uuid.UUID,
    ) -> SaleItem | None:
        """Fetch a single SaleItem strictly scoped to its parent Sale."""
        stmt = select(SaleItem).where(
            SaleItem.sale_id == sale_id,
            SaleItem.id == item_id,
        )
        return self.session.scalars(stmt).first()

    def get_sale_item_by_product(
        self,
        sale_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> SaleItem | None:
        """Fetch an existing line for product_id inside the given cart/sale."""
        stmt = select(SaleItem).where(
            SaleItem.sale_id == sale_id,
            SaleItem.product_id == product_id,
        )
        return self.session.scalars(stmt).first()

    def next_line_number(self, sale_id: uuid.UUID) -> int:
        """Return max(line_number) + 1 for a Sale so line numbering stays monotonic."""
        stmt = select(func.max(SaleItem.line_number)).where(SaleItem.sale_id == sale_id)
        current_max = self.session.scalar(stmt)
        return int(current_max or 0) + 1

    def list_sales(
        self,
        *,
        store_id: uuid.UUID,
        statuses: list[SaleStatus] | None = None,
        exclude_statuses: list[SaleStatus] | None = None,
        cashier_id: uuid.UUID | None = None,
        transaction_number: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[Sale], int]:
        """List store-scoped sales or carts with filtering and deterministic pagination."""
        filters = [Sale.store_id == store_id]
        if statuses:
            filters.append(Sale.status.in_([s.value for s in statuses]))
        if exclude_statuses:
            filters.append(Sale.status.not_in([s.value for s in exclude_statuses]))
        if cashier_id is not None:
            filters.append(Sale.cashier_id == cashier_id)
        if transaction_number is not None:
            filters.append(Sale.transaction_number == transaction_number)
        if date_from is not None:
            filters.append(Sale.transaction_date >= date_from)
        if date_to is not None:
            filters.append(Sale.transaction_date <= date_to)

        count_stmt = select(func.count()).select_from(Sale).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        data_stmt = (
            select(Sale)
            .options(selectinload(Sale.items))
            .where(*filters)
            .order_by(Sale.transaction_date.desc(), Sale.created_at.desc(), Sale.id.desc())
            .offset(offset)
            .limit(limit)
        )
        items = list(self.session.scalars(data_stmt).all())
        return items, total
