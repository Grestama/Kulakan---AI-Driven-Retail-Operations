"""Version 1 Procurement Intelligence endpoints (/api/v1/procurement/* — Phase 7)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_store_parameter_matches_scope,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.procurement.capacity_service import ProcurementCapacityAndReadinessService
from app.modules.procurement.dashboard_service import ProcurementDashboardService
from app.modules.procurement.planning_service import ProcurementPlanningService
from app.modules.procurement.price_intelligence_service import PriceIntelligenceService
from app.modules.procurement.priority_service import DailyPriorityService
from app.modules.procurement.restock_service import SmartRestockService
from app.modules.procurement.schemas import (
    BelanjaBesokCapacityResponse,
    CreateShoppingListItemInput,
    CreateShoppingListRequest,
    DailyPrioritiesResponse,
    DailySummaryTemplateResponse,
    ForecastingReadinessResponse,
    LinkPurchaseToShoppingListRequest,
    PriceAlertListResponse,
    PriceAlertStatus,
    PriceAlertUpdateRequest,
    PriceChangeAlertResponse,
    ProcurementDashboardSummaryResponse,
    ProductPriceHistoryResponse,
    RestockRecommendationsResponse,
    ShoppingListResponse,
    ShoppingListStatus,
    ShoppingListSummaryListResponse,
    ShoppingListWhatsAppShareResponse,
    StockSnapshotResponse,
    SupplierComparisonResponse,
    UpdateShoppingListItemRequest,
    UpdateShoppingListRequest,
)
from app.modules.procurement.stock_snapshot import ProcurementStockSnapshotService
from app.shared.dependencies.database import get_db_session

router = APIRouter()


def resolve_authorized_store_id(actor: AuthContext, store_id: uuid.UUID | None) -> uuid.UUID:
    return assert_store_parameter_matches_scope(actor, store_id)


_require_procurement_read = require_any_permission(
    Permission.INVENTORY_READ,
    Permission.DASHBOARD_READ,
)
_require_procurement_write = require_permissions(Permission.INVENTORY_MANAGE)


@router.get(
    "/stock-snapshot",
    response_model=StockSnapshotResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_procurement_stock_snapshot(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> StockSnapshotResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementStockSnapshotService(db).get_snapshot_response(target_store_id)


@router.get(
    "/recommendations",
    response_model=RestockRecommendationsResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_restock_recommendations(
    only_needed: bool = Query(default=True),
    include_menus: bool = Query(default=False),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> RestockRecommendationsResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return SmartRestockService(db).get_recommendations(
        target_store_id,
        only_needed=only_needed,
        include_menus=include_menus,
    )


@router.get(
    "/shopping-lists",
    response_model=ShoppingListSummaryListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_shopping_lists(
    list_status: ShoppingListStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> ShoppingListSummaryListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementPlanningService(db).list_shopping_lists(
        target_store_id,
        status=list_status,
        limit=limit,
    )


@router.post(
    "/shopping-lists",
    response_model=ShoppingListResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_shopping_list(
    payload: CreateShoppingListRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_write),
    db: Session = Depends(get_db_session),
) -> ShoppingListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementPlanningService(db).create_shopping_list(
        target_store_id,
        payload,
        actor_user_id=actor.user_id,
    )


@router.get(
    "/shopping-lists/{list_id}",
    response_model=ShoppingListResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_shopping_list(
    list_id: uuid.UUID,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> ShoppingListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementPlanningService(db).get_shopping_list(target_store_id, list_id)


@router.patch(
    "/shopping-lists/{list_id}",
    response_model=ShoppingListResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_shopping_list(
    list_id: uuid.UUID,
    payload: UpdateShoppingListRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_write),
    db: Session = Depends(get_db_session),
) -> ShoppingListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementPlanningService(db).update_shopping_list(
        target_store_id,
        list_id,
        payload,
        actor_user_id=actor.user_id,
    )


@router.post(
    "/shopping-lists/{list_id}/items",
    response_model=ShoppingListResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def add_shopping_list_item(
    list_id: uuid.UUID,
    payload: CreateShoppingListItemInput,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_write),
    db: Session = Depends(get_db_session),
) -> ShoppingListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementPlanningService(db).add_item(
        target_store_id,
        list_id,
        payload,
        actor_user_id=actor.user_id,
    )


@router.patch(
    "/shopping-lists/{list_id}/items/{item_id}",
    response_model=ShoppingListResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_shopping_list_item(
    list_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: UpdateShoppingListItemRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_write),
    db: Session = Depends(get_db_session),
) -> ShoppingListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementPlanningService(db).update_item(
        target_store_id,
        list_id,
        item_id,
        payload,
        actor_user_id=actor.user_id,
    )


@router.delete(
    "/shopping-lists/{list_id}/items/{item_id}",
    response_model=ShoppingListResponse,
    dependencies=[Depends(require_store_scope)],
)
def delete_shopping_list_item(
    list_id: uuid.UUID,
    item_id: uuid.UUID,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_write),
    db: Session = Depends(get_db_session),
) -> ShoppingListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementPlanningService(db).remove_item(
        target_store_id,
        list_id,
        item_id,
        actor_user_id=actor.user_id,
    )


@router.post(
    "/shopping-lists/{list_id}/link-purchase",
    response_model=ShoppingListResponse,
    dependencies=[Depends(require_store_scope)],
)
def link_purchase_to_shopping_list(
    list_id: uuid.UUID,
    payload: LinkPurchaseToShoppingListRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_write),
    db: Session = Depends(get_db_session),
) -> ShoppingListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementPlanningService(db).link_purchase(
        target_store_id,
        list_id,
        payload,
        actor_user_id=actor.user_id,
    )


@router.get(
    "/shopping-lists/{list_id}/whatsapp-share",
    response_model=ShoppingListWhatsAppShareResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_shopping_list_whatsapp_share(
    list_id: uuid.UUID,
    phone: str | None = Query(default=None, max_length=32),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> ShoppingListWhatsAppShareResponse:
    """Build manual wa.me share URL for a shopping list (zero auto-send, zero paid WA API)."""
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return DailyPriorityService(db).build_whatsapp_share_link(
        target_store_id,
        list_id,
        phone=phone,
    )


@router.get(
    "/price-history/{product_id}",
    response_model=ProductPriceHistoryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_product_price_history(
    product_id: uuid.UUID,
    supplier_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> ProductPriceHistoryResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return PriceIntelligenceService(db).get_product_price_history(
        target_store_id,
        product_id,
        supplier_id=supplier_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/supplier-comparison/{product_id}",
    response_model=SupplierComparisonResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_supplier_price_comparison(
    product_id: uuid.UUID,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> SupplierComparisonResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return PriceIntelligenceService(db).get_supplier_comparison(target_store_id, product_id)


@router.get(
    "/price-alerts",
    response_model=PriceAlertListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_price_alerts(
    alert_status: PriceAlertStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> PriceAlertListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return PriceIntelligenceService(db).list_price_alerts(
        target_store_id,
        status=alert_status,
        limit=limit,
    )


@router.post(
    "/price-alerts/evaluate",
    response_model=PriceAlertListResponse,
    dependencies=[Depends(require_store_scope)],
)
def evaluate_price_alerts(
    threshold_pct: Decimal = Query(default=Decimal("5.00"), ge=Decimal("0.10"), le=Decimal("100")),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_write),
    db: Session = Depends(get_db_session),
) -> PriceAlertListResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return PriceIntelligenceService(db).evaluate_price_alerts(
        target_store_id,
        threshold_pct=threshold_pct,
    )


@router.patch(
    "/price-alerts/{alert_id}",
    response_model=PriceChangeAlertResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_price_alert(
    alert_id: uuid.UUID,
    payload: PriceAlertUpdateRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_write),
    db: Session = Depends(get_db_session),
) -> PriceChangeAlertResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return PriceIntelligenceService(db).update_price_alert(
        target_store_id,
        alert_id,
        payload,
        actor_user_id=actor.user_id,
    )


@router.get(
    "/belanja-besok-capacity",
    response_model=BelanjaBesokCapacityResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_belanja_besok_capacity(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> BelanjaBesokCapacityResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementCapacityAndReadinessService(db).get_belanja_besok_capacity(target_store_id)


@router.get(
    "/forecasting-readiness",
    response_model=ForecastingReadinessResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_forecasting_readiness(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> ForecastingReadinessResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementCapacityAndReadinessService(db).get_forecasting_readiness(target_store_id)


@router.get(
    "/summary",
    response_model=ProcurementDashboardSummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_procurement_summary(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> ProcurementDashboardSummaryResponse:
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return ProcurementDashboardService(db).get_summary(target_store_id)


@router.get(
    "/daily-priorities",
    response_model=DailyPrioritiesResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_daily_priorities(
    as_of_date: date | None = Query(default=None),
    target_date: date | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> DailyPrioritiesResponse:
    """Return Phase 13 Prioritas Hari Ini: Pakai Dulu, expiry-aware Beli Dulu & Harga Naik."""
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return DailyPriorityService(db).get_daily_priorities(
        target_store_id,
        as_of_date=as_of_date,
        target_date=target_date,
    )


@router.get(
    "/daily-summary",
    response_model=DailySummaryTemplateResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_daily_summary_template(
    as_of_date: date | None = Query(default=None),
    target_date: date | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_procurement_read),
    db: Session = Depends(get_db_session),
) -> DailySummaryTemplateResponse:
    """Return deterministic zero-LLM daily kitchen & procurement summary template."""
    target_store_id = resolve_authorized_store_id(actor, store_id)
    return DailyPriorityService(db).get_daily_summary_template(
        target_store_id,
        as_of_date=as_of_date,
        target_date=target_date,
    )
