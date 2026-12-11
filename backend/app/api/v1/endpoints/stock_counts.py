"""Version 1 End-of-Day Stock Count (Opname) endpoints (/api/v1/stock-counts/* — Phase 6)."""

import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, require_permissions, require_store_scope
from app.core.security.permissions import Permission
from app.modules.kitchen.schemas import (
    ApproveStockCountSessionRequest,
    CancelStockCountSessionRequest,
    CreateStockCountSessionRequest,
    StockCountSessionListResponse,
    StockCountSessionResponse,
    StockCountStatus,
    UpdateStockCountItemsRequest,
)
from app.modules.kitchen.stock_count_service import StockCountService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_inv_read = require_permissions(Permission.INVENTORY_READ)
_require_inv_manage = require_permissions(Permission.INVENTORY_MANAGE)
_require_opname_approve = require_permissions(Permission.STOCK_OPNAME_APPROVE)


@router.get(
    "",
    response_model=StockCountSessionListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_stock_count_sessions(
    session_status: StockCountStatus | None = Query(default=None, alias="status"),
    store_id: uuid.UUID | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_inv_read),
    db: Session = Depends(get_db_session),
) -> StockCountSessionListResponse:
    return StockCountService(db).list_sessions(
        actor,
        status=session_status,
        store_id=store_id,
        offset=offset,
        limit=limit,
    )


@router.post(
    "",
    response_model=StockCountSessionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_stock_count_session(
    payload: CreateStockCountSessionRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_inv_manage),
    db: Session = Depends(get_db_session),
) -> StockCountSessionResponse:
    effective = (
        payload.model_copy(update={"idempotency_key": idempotency_key_header})
        if payload.idempotency_key is None and idempotency_key_header
        else payload
    )
    return StockCountService(db).create_session(actor, effective)


@router.get(
    "/{session_id}",
    response_model=StockCountSessionResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_stock_count_session(
    session_id: uuid.UUID,
    actor: AuthContext = Depends(_require_inv_read),
    db: Session = Depends(get_db_session),
) -> StockCountSessionResponse:
    return StockCountService(db).get_session(actor, session_id)


@router.patch(
    "/{session_id}/items",
    response_model=StockCountSessionResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_stock_count_items(
    session_id: uuid.UUID,
    payload: UpdateStockCountItemsRequest,
    actor: AuthContext = Depends(_require_inv_manage),
    db: Session = Depends(get_db_session),
) -> StockCountSessionResponse:
    return StockCountService(db).update_session_items(actor, session_id, payload)


@router.post(
    "/{session_id}/approve",
    response_model=StockCountSessionResponse,
    dependencies=[Depends(require_store_scope)],
)
def approve_stock_count_session(
    session_id: uuid.UUID,
    payload: ApproveStockCountSessionRequest | None = None,
    actor: AuthContext = Depends(_require_opname_approve),
    db: Session = Depends(get_db_session),
) -> StockCountSessionResponse:
    return StockCountService(db).approve_session(actor, session_id, payload)


@router.post(
    "/{session_id}/cancel",
    response_model=StockCountSessionResponse,
    dependencies=[Depends(require_store_scope)],
)
def cancel_stock_count_session(
    session_id: uuid.UUID,
    payload: CancelStockCountSessionRequest,
    actor: AuthContext = Depends(_require_inv_manage),
    db: Session = Depends(get_db_session),
) -> StockCountSessionResponse:
    return StockCountService(db).cancel_session(actor, session_id, payload)
