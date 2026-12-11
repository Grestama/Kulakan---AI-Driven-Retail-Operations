"""SQLAlchemy repository for store-scoped Product and ProductAlias queries."""

import uuid
from typing import Literal

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.product import Product
from app.db.models.product_alias import ProductAlias
from app.db.repositories.base import BaseRepository
from app.modules.products.validators import ProductCatalogType, ProductSortField, ProductStatus

_SORT_COLUMNS = {
    ProductSortField.NAME: Product.name,
    ProductSortField.CATEGORY: Product.category,
    ProductSortField.SALE_PRICE: Product.sale_price,
    ProductSortField.STATUS: Product.status,
    ProductSortField.CREATED_AT: Product.created_at,
    ProductSortField.UPDATED_AT: Product.updated_at,
}


class ProductRepository(BaseRepository[Product]):
    """Data access layer for store-scoped products and product aliases."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, Product)

    def get_by_id_with_aliases(self, product_id: uuid.UUID) -> Product | None:
        """Fetch a product by ID with aliases eagerly loaded."""
        stmt = (
            select(Product).options(selectinload(Product.aliases)).where(Product.id == product_id)
        )
        return self.session.scalars(stmt).first()

    def get_by_normalized_name(
        self,
        store_id: uuid.UUID,
        normalized_name: str,
    ) -> Product | None:
        """Fetch a store product matching an exact normalized name."""
        stmt = select(Product).where(
            Product.store_id == store_id,
            Product.normalized_name == normalized_name,
        )
        return self.session.scalars(stmt).first()

    def list_products(
        self,
        *,
        store_id: uuid.UUID,
        normalized_search: str | None = None,
        normalized_category: str | None = None,
        status: ProductStatus | None = None,
        catalog_type: ProductCatalogType | None = None,
        sort_by: ProductSortField = ProductSortField.CREATED_AT,
        sort_order: Literal["asc", "desc"] = "desc",
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[Product], int]:
        """List store-scoped products with filtering, search, safe sorting, and pagination."""
        filters = [Product.store_id == store_id]
        if normalized_category:
            filters.append(func.lower(Product.category) == normalized_category)
        if status is not None:
            filters.append(Product.status == status.value)
        if catalog_type is not None:
            filters.append(Product.catalog_type == catalog_type.value)
        if normalized_search:
            alias_match_exists = exists(
                select(ProductAlias.id).where(
                    ProductAlias.product_id == Product.id,
                    ProductAlias.is_active.is_(True),
                    ProductAlias.normalized_alias.contains(normalized_search, autoescape=True),
                )
            )
            filters.append(
                or_(
                    Product.normalized_name.contains(normalized_search, autoescape=True),
                    alias_match_exists,
                )
            )

        count_stmt = select(func.count()).select_from(Product).where(*filters)
        total = int(self.session.scalar(count_stmt) or 0)

        sort_column = _SORT_COLUMNS.get(sort_by, Product.created_at)
        primary_order = sort_column.asc() if sort_order == "asc" else sort_column.desc()

        data_stmt = (
            select(Product)
            .options(selectinload(Product.aliases))
            .where(*filters)
            .order_by(primary_order, Product.name.asc(), Product.id.asc())
            .offset(offset)
            .limit(limit)
        )
        items = list(self.session.scalars(data_stmt).all())
        return items, total

    def list_aliases(
        self,
        product_id: uuid.UUID,
        *,
        active_only: bool = False,
    ) -> list[ProductAlias]:
        """List aliases belonging to a single product."""
        stmt = select(ProductAlias).where(ProductAlias.product_id == product_id)
        if active_only:
            stmt = stmt.where(ProductAlias.is_active.is_(True))
        stmt = stmt.order_by(ProductAlias.created_at.asc(), ProductAlias.alias.asc())
        return list(self.session.scalars(stmt).all())

    def get_alias_by_id(
        self,
        alias_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> ProductAlias | None:
        """Fetch an alias strictly scoped to its parent product."""
        stmt = select(ProductAlias).where(
            ProductAlias.id == alias_id,
            ProductAlias.product_id == product_id,
        )
        return self.session.scalars(stmt).first()

    def get_alias_by_normalized(
        self,
        product_id: uuid.UUID,
        normalized_alias: str,
    ) -> ProductAlias | None:
        """Check whether a normalized alias already exists on the same product."""
        stmt = select(ProductAlias).where(
            ProductAlias.product_id == product_id,
            ProductAlias.normalized_alias == normalized_alias,
        )
        return self.session.scalars(stmt).first()

    def find_products_matching_term(
        self,
        store_id: uuid.UUID,
        normalized_term: str,
        *,
        active_only: bool = True,
        exclude_product_id: uuid.UUID | None = None,
    ) -> list[Product]:
        """Find all products in a store matching an exact normalized name or active alias."""
        alias_exact_exists = exists(
            select(ProductAlias.id).where(
                ProductAlias.product_id == Product.id,
                ProductAlias.is_active.is_(True),
                ProductAlias.normalized_alias == normalized_term,
            )
        )
        filters = [
            Product.store_id == store_id,
            or_(
                Product.normalized_name == normalized_term,
                alias_exact_exists,
            ),
        ]
        if active_only:
            filters.append(Product.status == ProductStatus.ACTIVE.value)
        if exclude_product_id is not None:
            filters.append(Product.id != exclude_product_id)

        stmt = (
            select(Product)
            .options(selectinload(Product.aliases))
            .where(*filters)
            .order_by(Product.name.asc(), Product.id.asc())
        )
        return list(self.session.scalars(stmt).all())

    def list_active_catalog_for_matching(self, store_id: uuid.UUID) -> list[Product]:
        """Load all active products with aliases for a single store in one query (read-only)."""
        stmt = (
            select(Product)
            .options(selectinload(Product.aliases))
            .where(
                Product.store_id == store_id,
                Product.status == ProductStatus.ACTIVE.value,
            )
            .order_by(Product.name.asc(), Product.id.asc())
        )
        return list(self.session.scalars(stmt).all())
