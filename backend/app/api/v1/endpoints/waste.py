"""Version 1 Kitchen Waste Tracking endpoints (/api/v1/waste/* — Phase 6)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, require_permissions, require_store_scope
from app.core.security.permissions import Permission
from app.modules.kitchen.schemas import (
    KitchenWasteListResponse,
    KitchenWasteResponse,
    RecordWasteRequest,
    ResolveWasteBatchRequest,
    WasteAllocationStatus,
    WasteCategory,
    WasteSummaryResponse,
)
from app.modules.kitchen.waste_service import KitchenWasteService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_inv_read = require_permissions(Permission.INVENTORY_READ)
_require_waste_write = require_permissions(Permission.WASTE_RECORD)


@router.get(
    "",
    response_model=KitchenWasteListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_waste(
    ingredient_product_id: uuid.UUID | None = Query(default=None),
    waste_category: WasteCategory | None = Query(default=None),
    allocation_status: WasteAllocationStatus | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_inv_read),
    db: Session = Depends(get_db_session),
) -> KitchenWasteListResponse:
    return KitchenWasteService(db).list_waste(
        actor,
        ingredient_product_id=ingredient_product_id,
        waste_category=waste_category,
        allocation_status=allocation_status,
        date_from=date_from,
        date_to=date_to,
        store_id=store_id,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/summary",
    response_model=WasteSummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_waste_summary(
    ingredient_product_id: uuid.UUID | None = Query(default=None),
    waste_category: WasteCategory | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_inv_read),
    db: Session = Depends(get_db_session),
) -> WasteSummaryResponse:
    return KitchenWasteService(db).get_waste_summary(
        actor,
        ingredient_product_id=ingredient_product_id,
        waste_category=waste_category,
        date_from=date_from,
        date_to=date_to,
        store_id=store_id,
    )


@router.post(
    "",
    response_model=KitchenWasteResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def record_waste(
    payload: RecordWasteRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_waste_write),
    db: Session = Depends(get_db_session),
) -> KitchenWasteResponse:
    effective = (
        payload.model_copy(update={"idempotency_key": idempotency_key_header})
        if payload.idempotency_key is None and idempotency_key_header
        else payload
    )
    return KitchenWasteService(db).record_waste(actor, effective)


@router.post(
    "/{waste_id}/resolve-batch",
    response_model=KitchenWasteResponse,
    dependencies=[Depends(require_store_scope)],
)
def resolve_waste_batch(
    waste_id: uuid.UUID,
    payload: ResolveWasteBatchRequest,
    actor: AuthContext = Depends(_require_waste_write),
    db: Session = Depends(get_db_session),
) -> KitchenWasteResponse:
    return KitchenWasteService(db).resolve_unidentified_batch(actor, waste_id, payload)
