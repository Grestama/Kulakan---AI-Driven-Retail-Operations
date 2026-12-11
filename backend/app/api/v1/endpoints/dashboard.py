"""Version 1 Operational Dashboard endpoints (/api/v1/dashboard/* — Phase 12 FR-034)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_store_parameter_matches_scope,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.dashboard.enums import DashboardPeriodPreset
from app.modules.dashboard.schemas import (
    AdminDashboardOverviewResponse,
    CashierDashboardOverviewResponse,
    DashboardConsignmentSummaryResponse,
    DashboardExpirySummaryResponse,
    DashboardInventorySummaryResponse,
    DashboardOverviewResponse,
    DashboardPaymentSummaryResponse,
)
from app.modules.dashboard.service import DashboardService
from app.modules.kitchen.analytics_service import KitchenAnalyticsService
from app.modules.kitchen.schemas import KitchenOperationalSummaryResponse
from app.modules.procurement.dashboard_service import ProcurementDashboardService
from app.modules.procurement.schemas import ProcurementDashboardSummaryResponse
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_dashboard_read = require_permissions(
    Permission.DASHBOARD_READ,
    Permission.REPORTS_READ,
)
_require_admin_dashboard_read = require_permissions(Permission.DASHBOARD_READ)
_require_cashier_dashboard_read = require_permissions(Permission.POS_ACCESS)
_require_inventory_dashboard = require_any_permission(
    Permission.DASHBOARD_READ,
    Permission.INVENTORY_READ,
)
_require_consignment_dashboard = require_any_permission(
    Permission.DASHBOARD_READ,
    Permission.REPORTS_READ,
    Permission.CONSIGNMENT_READ_OWN,
)
_require_payment_dashboard = require_any_permission(
    Permission.DASHBOARD_READ,
    Permission.SALES_READ,
)


@router.get(
    "/overview",
    response_model=DashboardOverviewResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_dashboard_overview(
    period: DashboardPeriodPreset = Query(default=DashboardPeriodPreset.TODAY),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_dashboard_read),
    db: Session = Depends(get_db_session),
) -> DashboardOverviewResponse:
    """Return all 8 FR-034 operational dashboard metrics for the authorized store."""
    service = DashboardService(db)
    return service.get_overview(
        actor,
        preset=period,
        start_date=start_date,
        end_date=end_date,
        store_id=store_id,
    )


@router.get(
    "/admin-overview",
    response_model=AdminDashboardOverviewResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_admin_dashboard_overview(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_admin_dashboard_read),
    db: Session = Depends(get_db_session),
) -> AdminDashboardOverviewResponse:
    """Return operational-only Administrator dashboard data (zero profit/COGS/margin)."""
    return DashboardService(db).get_admin_overview(actor, store_id=store_id)


@router.get(
    "/cashier-overview",
    response_model=CashierDashboardOverviewResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_cashier_dashboard_overview(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_cashier_dashboard_read),
    db: Session = Depends(get_db_session),
) -> CashierDashboardOverviewResponse:
    """Return shift-focused Cashier dashboard data scoped strictly to the signed-in cashier."""
    return DashboardService(db).get_cashier_overview(actor, store_id=store_id)


@router.get(
    "/inventory-summary",
    response_model=DashboardInventorySummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_dashboard_inventory_summary(
    low_stock_only: bool = Query(default=False),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_inventory_dashboard),
    db: Session = Depends(get_db_session),
) -> DashboardInventorySummaryResponse:
    """Return batch-backed sellable stock and critical-stock summary (read-only)."""
    service = DashboardService(db)
    return service.get_inventory_summary(
        actor,
        low_stock_only=low_stock_only,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/expiry-summary",
    response_model=DashboardExpirySummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_dashboard_expiry_summary(
    threshold_days: int | None = Query(default=None, ge=1, le=365),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_inventory_dashboard),
    db: Session = Depends(get_db_session),
) -> DashboardExpirySummaryResponse:
    """Return near-expiry and expired batches using Phase 6 expiry thresholds."""
    service = DashboardService(db)
    return service.get_expiry_summary(
        actor,
        threshold_days=threshold_days,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/consignment-summary",
    response_model=DashboardConsignmentSummaryResponse,
)
def get_dashboard_consignment_summary(
    period: DashboardPeriodPreset = Query(default=DashboardPeriodPreset.TODAY),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_consignment_dashboard),
    db: Session = Depends(get_db_session),
) -> DashboardConsignmentSummaryResponse:
    """Return consignment sales & estimated entitlements (supplier sees own approved data only)."""
    service = DashboardService(db)
    return service.get_consignment_summary(
        actor,
        preset=period,
        start_date=start_date,
        end_date=end_date,
        supplier_id=supplier_id,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/payment-summary",
    response_model=DashboardPaymentSummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_dashboard_payment_summary(
    period: DashboardPeriodPreset = Query(default=DashboardPeriodPreset.TODAY),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_payment_dashboard),
    db: Session = Depends(get_db_session),
) -> DashboardPaymentSummaryResponse:
    """Return validated payment and transaction status summary (owner, admin, cashier)."""
    service = DashboardService(db)
    return service.get_payment_summary(
        actor,
        preset=period,
        start_date=start_date,
        end_date=end_date,
        store_id=store_id,
    )


@router.get(
    "/kitchen-summary",
    response_model=KitchenOperationalSummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_dashboard_kitchen_summary(
    period: DashboardPeriodPreset = Query(default=DashboardPeriodPreset.TODAY),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_inventory_dashboard),
    db: Session = Depends(get_db_session),
) -> KitchenOperationalSummaryResponse:
    """Return actual kitchen ingredient consumption, waste, opname variance & incomplete recipes."""
    return KitchenAnalyticsService(db).get_kitchen_operational_summary(
        actor,
        preset=period,
        start_date=start_date,
        end_date=end_date,
        store_id=store_id,
    )


@router.get(
    "/procurement-summary",
    response_model=ProcurementDashboardSummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_dashboard_procurement_summary(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_inventory_dashboard),
    db: Session = Depends(get_db_session),
) -> ProcurementDashboardSummaryResponse:
    """Return Phase 7 restock alerts, comparable price alerts, shopping lists & readiness audit."""
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return ProcurementDashboardService(db).get_summary(target_store_id)
