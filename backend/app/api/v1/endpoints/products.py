"""Version 1 Product Catalog and Product Alias endpoints (/api/v1/products/*)."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.products.schemas import (
    CreateProductAliasRequest,
    CreateProductRequest,
    ProductAliasListResponse,
    ProductAliasMutationResponse,
    ProductAliasResponse,
    ProductCandidateLookupResponse,
    ProductListResponse,
    ProductResponse,
    UpdateProductAliasRequest,
    UpdateProductRequest,
)
from app.modules.products.service import ProductService
from app.modules.products.validators import ProductCatalogType, ProductSortField, ProductStatus
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_products_read = require_permissions(Permission.PRODUCTS_READ)
_require_products_manage = require_permissions(Permission.PRODUCTS_MANAGE)


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_product(
    payload: CreateProductRequest,
    actor: AuthContext = Depends(_require_products_manage),
    db: Session = Depends(get_db_session),
) -> ProductResponse:
    """Register a new product in the authenticated user's store catalog."""
    service = ProductService(db)
    return service.create_product(actor, payload)


@router.get(
    "",
    response_model=ProductListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_products(
    store_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    category: str | None = Query(default=None, max_length=100),
    product_status: ProductStatus | None = Query(default=None, alias="status"),
    catalog_type: ProductCatalogType | None = Query(default=None),
    sort_by: ProductSortField = Query(default=ProductSortField.CREATED_AT),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_products_read),
    db: Session = Depends(get_db_session),
) -> ProductListResponse:
    """List products belonging to the authenticated user's authorized store."""
    service = ProductService(db)
    return service.list_products(
        actor,
        store_id_filter=store_id,
        search=search,
        category=category,
        status=product_status,
        catalog_type=catalog_type,
        sort_by=sort_by,
        sort_order=sort_order,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/lookup",
    response_model=ProductCandidateLookupResponse,
    dependencies=[Depends(require_store_scope)],
)
def lookup_product_candidates(
    q: str = Query(min_length=1, max_length=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_products_read),
    db: Session = Depends(get_db_session),
) -> ProductCandidateLookupResponse:
    """Look up active product candidates deterministically by exact name or alias."""
    service = ProductService(db)
    return service.lookup_candidates(actor, query=q, store_id_filter=store_id)


@router.get(
    "/{product_id}",
    response_model=ProductResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_product(
    product_id: uuid.UUID,
    actor: AuthContext = Depends(_require_products_read),
    db: Session = Depends(get_db_session),
) -> ProductResponse:
    """Retrieve a single product within the authenticated user's authorized store."""
    service = ProductService(db)
    return service.get_product(actor, product_id)


@router.patch(
    "/{product_id}",
    response_model=ProductResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_product(
    product_id: uuid.UUID,
    payload: UpdateProductRequest,
    actor: AuthContext = Depends(_require_products_manage),
    db: Session = Depends(get_db_session),
) -> ProductResponse:
    """Update product attributes and prices within the authenticated user's store."""
    service = ProductService(db)
    return service.update_product(actor, product_id, payload)


@router.post(
    "/{product_id}/deactivate",
    response_model=ProductResponse,
    dependencies=[Depends(require_store_scope)],
)
def deactivate_product(
    product_id: uuid.UUID,
    actor: AuthContext = Depends(_require_products_manage),
    db: Session = Depends(get_db_session),
) -> ProductResponse:
    """Softly deactivate a product while preserving catalog history."""
    service = ProductService(db)
    return service.deactivate_product(actor, product_id)


@router.get(
    "/{product_id}/aliases",
    response_model=ProductAliasListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_product_aliases(
    product_id: uuid.UUID,
    include_inactive: bool = Query(default=False),
    actor: AuthContext = Depends(_require_products_read),
    db: Session = Depends(get_db_session),
) -> ProductAliasListResponse:
    """List aliases registered for an authorized store product."""
    service = ProductService(db)
    return service.list_aliases(actor, product_id, include_inactive=include_inactive)


@router.post(
    "/{product_id}/aliases",
    response_model=ProductAliasMutationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_product_alias(
    product_id: uuid.UUID,
    payload: CreateProductAliasRequest,
    actor: AuthContext = Depends(_require_products_manage),
    db: Session = Depends(get_db_session),
) -> ProductAliasMutationResponse:
    """Add an alternative alias for a product in the authenticated user's store."""
    service = ProductService(db)
    return service.create_alias(actor, product_id, payload)


@router.patch(
    "/{product_id}/aliases/{alias_id}",
    response_model=ProductAliasMutationResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_product_alias(
    product_id: uuid.UUID,
    alias_id: uuid.UUID,
    payload: UpdateProductAliasRequest,
    actor: AuthContext = Depends(_require_products_manage),
    db: Session = Depends(get_db_session),
) -> ProductAliasMutationResponse:
    """Update an existing alias on an authorized store product."""
    service = ProductService(db)
    return service.update_alias(actor, product_id, alias_id, payload)


@router.post(
    "/{product_id}/aliases/{alias_id}/deactivate",
    response_model=ProductAliasResponse,
    dependencies=[Depends(require_store_scope)],
)
def deactivate_product_alias(
    product_id: uuid.UUID,
    alias_id: uuid.UUID,
    actor: AuthContext = Depends(_require_products_manage),
    db: Session = Depends(get_db_session),
) -> ProductAliasResponse:
    """Deactivate an alias while preserving historical product and alias records."""
    service = ProductService(db)
    return service.deactivate_alias(actor, product_id, alias_id)
