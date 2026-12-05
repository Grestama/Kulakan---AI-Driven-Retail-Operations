"""Version 1 Supplier Management and Supplier-Product endpoints (/api/v1/suppliers/*)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.suppliers.schemas import (
    AddSupplierProductRequest,
    CreateSupplierRequest,
    LinkSupplierAccountRequest,
    SupplierAccountLinkResponse,
    SupplierListResponse,
    SupplierProductListResponse,
    SupplierProductResponse,
    SupplierResponse,
    UpdateSupplierRequest,
)
from app.modules.suppliers.service import SupplierService
from app.modules.suppliers.validators import CooperationStatus
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_suppliers_read = require_permissions(Permission.SUPPLIERS_READ)
_require_suppliers_manage = require_permissions(Permission.SUPPLIERS_MANAGE)
_require_supplier_account_link = require_permissions(
    Permission.SUPPLIERS_MANAGE,
    Permission.USERS_MANAGE,
)
_require_supplier_own_profile = require_permissions(Permission.CONSIGNMENT_READ_OWN)
_require_suppliers_read_or_own = require_any_permission(
    Permission.SUPPLIERS_READ,
    Permission.CONSIGNMENT_READ_OWN,
)


@router.get(
    "/me",
    response_model=SupplierResponse,
)
def get_my_supplier_profile(
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Retrieve the authenticated supplier user's own linked supplier profile."""
    service = SupplierService(db)
    return service.get_my_supplier_profile(actor)


@router.post(
    "",
    response_model=SupplierResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_supplier(
    payload: CreateSupplierRequest,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Register a new supplier within the authenticated user's store."""
    service = SupplierService(db)
    return service.create_supplier(actor, payload)


@router.get(
    "",
    response_model=SupplierListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_suppliers(
    store_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    cooperation_status: CooperationStatus | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_suppliers_read),
    db: Session = Depends(get_db_session),
) -> SupplierListResponse:
    """List suppliers belonging to the authenticated user's authorized store."""
    service = SupplierService(db)
    return service.list_suppliers(
        actor,
        store_id_filter=store_id,
        search=search,
        cooperation_status=cooperation_status,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/{supplier_id}",
    response_model=SupplierResponse,
)
def get_supplier(
    supplier_id: uuid.UUID,
    actor: AuthContext = Depends(_require_suppliers_read_or_own),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Retrieve a supplier profile for authorized store staff or the linked supplier user."""
    service = SupplierService(db)
    return service.get_supplier(actor, supplier_id)


@router.patch(
    "/{supplier_id}",
    response_model=SupplierResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_supplier(
    supplier_id: uuid.UUID,
    payload: UpdateSupplierRequest,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Update supplier profile details or cooperation status within the authorized store."""
    service = SupplierService(db)
    return service.update_supplier(actor, supplier_id, payload)


@router.post(
    "/{supplier_id}/deactivate",
    response_model=SupplierResponse,
    dependencies=[Depends(require_store_scope)],
)
def deactivate_supplier(
    supplier_id: uuid.UUID,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Softly deactivate a supplier and revoke its active QR while preserving history."""
    service = SupplierService(db)
    return service.deactivate_supplier(actor, supplier_id)


@router.post(
    "/{supplier_id}/account",
    response_model=SupplierAccountLinkResponse,
    dependencies=[Depends(require_store_scope)],
)
def link_supplier_account(
    supplier_id: uuid.UUID,
    payload: LinkSupplierAccountRequest,
    actor: AuthContext = Depends(_require_supplier_account_link),
    db: Session = Depends(get_db_session),
) -> SupplierAccountLinkResponse:
    """Provision or link a 1-to-1 supplier login account (Store Owner only)."""
    service = SupplierService(db)
    return service.link_supplier_account(actor, supplier_id, payload)


@router.post(
    "/{supplier_id}/products",
    response_model=SupplierProductResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def add_supplier_product(
    supplier_id: uuid.UUID,
    payload: AddSupplierProductRequest,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierProductResponse:
    """Link an existing active store catalog product to the specified supplier."""
    service = SupplierService(db)
    return service.add_supplier_product(actor, supplier_id, payload)


@router.get(
    "/{supplier_id}/products",
    response_model=SupplierProductListResponse,
)
def list_supplier_products(
    supplier_id: uuid.UUID,
    include_inactive: bool = Query(default=False),
    actor: AuthContext = Depends(_require_suppliers_read_or_own),
    db: Session = Depends(get_db_session),
) -> SupplierProductListResponse:
    """List catalog products supplied by the specified supplier."""
    service = SupplierService(db)
    return service.list_supplier_products(actor, supplier_id, include_inactive=include_inactive)


@router.delete(
    "/{supplier_id}/products/{product_id}",
    response_model=SupplierProductResponse,
    dependencies=[Depends(require_store_scope)],
)
def remove_supplier_product(
    supplier_id: uuid.UUID,
    product_id: uuid.UUID,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierProductResponse:
    """Softly deactivate a supplier-product link while preserving consignment history."""
    service = SupplierService(db)
    return service.deactivate_supplier_product(actor, supplier_id, product_id)


@router.post(
    "/{supplier_id}/products/{product_id}/deactivate",
    response_model=SupplierProductResponse,
    dependencies=[Depends(require_store_scope)],
)
def deactivate_supplier_product(
    supplier_id: uuid.UUID,
    product_id: uuid.UUID,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierProductResponse:
    """Softly deactivate a supplier-product link while preserving consignment history."""
    service = SupplierService(db)
    return service.deactivate_supplier_product(actor, supplier_id, product_id)
