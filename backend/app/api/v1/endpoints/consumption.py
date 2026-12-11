"""Version 1 Ingredient Consumption, Adjustments & Reversals endpoints (/api/v1/consumption/*)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.kitchen.consumption_service import RecipeConsumptionService
from app.modules.kitchen.schemas import (
    ManualConsumptionAdjustmentRequest,
    ManualConsumptionAdjustmentResponse,
    PreviewConsumptionResponse,
    ReverseSaleConsumptionRequest,
    SaleConsumptionListResponse,
    SaleConsumptionResponse,
    SaleConsumptionReversalResponse,
    SaleConsumptionStatus,
)
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_consumption_read = require_any_permission(
    Permission.INVENTORY_READ,
    Permission.SALES_READ,
)
_require_inventory_manage = require_permissions(Permission.INVENTORY_MANAGE)


@router.get(
    "/sales",
    response_model=SaleConsumptionListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_sale_consumptions(
    consumption_status: SaleConsumptionStatus | None = Query(default=None, alias="status"),
    store_id: uuid.UUID | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_consumption_read),
    db: Session = Depends(get_db_session),
) -> SaleConsumptionListResponse:
    return RecipeConsumptionService(db).list_consumptions(
        actor,
        status=consumption_status,
        store_id=store_id,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/sales/{sale_id}/preview",
    response_model=PreviewConsumptionResponse,
    dependencies=[Depends(require_store_scope)],
)
def preview_sale_consumption(
    sale_id: uuid.UUID,
    as_of_date: date | None = Query(default=None),
    actor: AuthContext = Depends(_require_consumption_read),
    db: Session = Depends(get_db_session),
) -> PreviewConsumptionResponse:
    return RecipeConsumptionService(db).preview_sale_consumption(
        actor,
        sale_id,
        as_of_date=as_of_date,
    )


@router.get(
    "/sales/{sale_id}",
    response_model=SaleConsumptionResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_sale_consumption(
    sale_id: uuid.UUID,
    actor: AuthContext = Depends(_require_consumption_read),
    db: Session = Depends(get_db_session),
) -> SaleConsumptionResponse:
    return RecipeConsumptionService(db).get_sale_consumption(actor, sale_id)


@router.post(
    "/sales/{sale_id}/deduct",
    response_model=SaleConsumptionResponse,
    dependencies=[Depends(require_store_scope)],
)
def deduct_for_paid_sale(
    sale_id: uuid.UUID,
    as_of_date: date | None = Query(default=None),
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_inventory_manage),
    db: Session = Depends(get_db_session),
) -> SaleConsumptionResponse:
    return RecipeConsumptionService(db).deduct_for_paid_sale(
        actor,
        sale_id,
        as_of_date=as_of_date,
        idempotency_key=idempotency_key_header,
    )


@router.post(
    "/sales/{sale_id}/retry-deduction",
    response_model=SaleConsumptionResponse,
    dependencies=[Depends(require_store_scope)],
)
def retry_pending_deduction(
    sale_id: uuid.UUID,
    as_of_date: date | None = Query(default=None),
    actor: AuthContext = Depends(_require_inventory_manage),
    db: Session = Depends(get_db_session),
) -> SaleConsumptionResponse:
    return RecipeConsumptionService(db).retry_pending_deduction(
        actor,
        sale_id,
        as_of_date=as_of_date,
    )


@router.post(
    "/sales/{sale_id}/reverse",
    response_model=SaleConsumptionReversalResponse,
    dependencies=[Depends(require_store_scope)],
)
def reverse_sale_consumption(
    sale_id: uuid.UUID,
    payload: ReverseSaleConsumptionRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_inventory_manage),
    db: Session = Depends(get_db_session),
) -> SaleConsumptionReversalResponse:
    return RecipeConsumptionService(db).reverse_sale_consumption(
        actor,
        sale_id,
        payload,
        header_idempotency_key=idempotency_key_header,
    )


@router.post(
    "/adjustments",
    response_model=ManualConsumptionAdjustmentResponse,
    dependencies=[Depends(require_store_scope)],
)
def record_manual_consumption_adjustment(
    payload: ManualConsumptionAdjustmentRequest,
    actor: AuthContext = Depends(_require_inventory_manage),
    db: Session = Depends(get_db_session),
) -> ManualConsumptionAdjustmentResponse:
    return RecipeConsumptionService(db).record_manual_consumption_adjustment(actor, payload)
