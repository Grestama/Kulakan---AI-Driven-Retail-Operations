"""Version 1 Purchase Header & Line Item endpoints (/api/v1/purchases/*)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.purchases.schemas import (
    CancelPurchaseRequest,
    CreateManualPurchaseRequest,
    PostPurchaseToInventoryRequest,
    PurchaseListResponse,
    PurchaseResponse,
    PurchaseStatus,
)
from app.modules.purchases.service import PurchaseService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_purchase_read = require_any_permission(Permission.OCR_PROCESS, Permission.INVENTORY_READ)
_require_purchase_write = require_any_permission(
    Permission.OCR_PROCESS,
    Permission.INVENTORY_MANAGE,
)
_require_purchase_approve = require_permissions(Permission.PURCHASES_APPROVE)


@router.get(
    "",
    response_model=PurchaseListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_purchases(
    purchase_status: PurchaseStatus | None = Query(default=None, alias="status"),
    supplier_id: uuid.UUID | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_purchase_read),
    db: Session = Depends(get_db_session),
) -> PurchaseListResponse:
    """List confirmed, draft, or cancelled store purchases."""
    return PurchaseService(db).list_purchases(
        actor,
        status=purchase_status,
        supplier_id=supplier_id,
        store_id=store_id,
        offset=offset,
        limit=limit,
    )


@router.post(
    "",
    response_model=PurchaseResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_manual_purchase(
    payload: CreateManualPurchaseRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_purchase_write),
    db: Session = Depends(get_db_session),
) -> PurchaseResponse:
    """Create a manual confirmed purchase record (fallback when OCR is unavailable/bypassed)."""
    return PurchaseService(db).create_manual_purchase(
        actor,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get(
    "/{purchase_id}",
    response_model=PurchaseResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_purchase(
    purchase_id: uuid.UUID,
    actor: AuthContext = Depends(_require_purchase_read),
    db: Session = Depends(get_db_session),
) -> PurchaseResponse:
    """Retrieve a store-scoped purchase header with all normalized items."""
    return PurchaseService(db).get_purchase(actor, purchase_id)


@router.post(
    "/{purchase_id}/post-to-inventory",
    response_model=PurchaseResponse,
    dependencies=[Depends(require_store_scope)],
)
def post_purchase_to_inventory(
    purchase_id: uuid.UUID,
    payload: PostPurchaseToInventoryRequest | None = Body(default=None),
    actor: AuthContext = Depends(_require_purchase_approve),
    db: Session = Depends(get_db_session),
) -> PurchaseResponse:
    """Post mapped items from a confirmed purchase into store-owned inventory batches."""
    return PurchaseService(db).post_purchase_to_inventory(actor, purchase_id, payload)


@router.post(
    "/{purchase_id}/cancel",
    response_model=PurchaseResponse,
    dependencies=[Depends(require_store_scope)],
)
def cancel_purchase(
    purchase_id: uuid.UUID,
    payload: CancelPurchaseRequest,
    actor: AuthContext = Depends(_require_purchase_write),
    db: Session = Depends(get_db_session),
) -> PurchaseResponse:
    """Cancel an unposted purchase record before it affects inventory."""
    return PurchaseService(db).cancel_purchase(actor, purchase_id, payload.reason)
