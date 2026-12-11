"""Version 1 Cashier Shift Management endpoints (/api/v1/shifts/*)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, require_permissions, require_store_scope
from app.core.security.permissions import Permission
from app.modules.shifts.schemas import (
    CashierShiftDetailResponse,
    CashierShiftListResponse,
    CashierShiftResponse,
    CloseShiftRequest,
    OpenShiftRequest,
    ShiftStatus,
)
from app.modules.shifts.service import ShiftService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_shifts_manage = require_permissions(Permission.SHIFTS_MANAGE)


@router.get(
    "/current",
    response_model=CashierShiftResponse | None,
    dependencies=[Depends(require_store_scope)],
)
def get_current_shift(
    actor: AuthContext = Depends(_require_shifts_manage),
    db: Session = Depends(get_db_session),
) -> CashierShiftResponse | None:
    """Return the signed-in user's currently open shift, or null when no shift is open."""
    return ShiftService(db).get_current_shift(actor)


@router.post(
    "/open",
    response_model=CashierShiftResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def open_shift(
    payload: OpenShiftRequest,
    actor: AuthContext = Depends(_require_shifts_manage),
    db: Session = Depends(get_db_session),
) -> CashierShiftResponse:
    """Start a new cashier shift with initial cash float (prevents duplicate open shifts)."""
    return ShiftService(db).open_shift(actor, payload)


@router.post(
    "/{shift_id}/close",
    response_model=CashierShiftResponse,
    dependencies=[Depends(require_store_scope)],
)
def close_shift(
    shift_id: uuid.UUID,
    payload: CloseShiftRequest,
    actor: AuthContext = Depends(_require_shifts_manage),
    db: Session = Depends(get_db_session),
) -> CashierShiftResponse:
    """Close an active shift after physical cash verification (excludes QRIS from cash drawer)."""
    return ShiftService(db).close_shift(actor, shift_id, payload)


@router.get(
    "",
    response_model=CashierShiftListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_shifts(
    store_id: uuid.UUID | None = Query(default=None),
    cashier_id: uuid.UUID | None = Query(default=None),
    shift_status: ShiftStatus | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_shifts_manage),
    db: Session = Depends(get_db_session),
) -> CashierShiftListResponse:
    """List shifts within store scope (Cashier sees own shifts only)."""
    return ShiftService(db).list_shifts(
        actor,
        store_id_filter=store_id,
        cashier_id=cashier_id,
        status=shift_status,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/{shift_id}",
    response_model=CashierShiftDetailResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_shift_detail(
    shift_id: uuid.UUID,
    actor: AuthContext = Depends(_require_shifts_manage),
    db: Session = Depends(get_db_session),
) -> CashierShiftDetailResponse:
    """Retrieve a shift summary along with linked transactions."""
    return ShiftService(db).get_shift_detail(actor, shift_id)
