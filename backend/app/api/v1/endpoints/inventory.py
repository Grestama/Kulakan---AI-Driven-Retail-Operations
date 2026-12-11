"""Version 1 Inventory, Stock Movement, Expiry Monitoring & FEFO API (/api/v1/inventory/*)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.inventory.adjustment_service import InventoryAdjustmentService
from app.modules.inventory.expiry_service import ExpiryMonitoringService
from app.modules.inventory.fefo_service import FEFOAllocationService
from app.modules.inventory.receiving_service import InventoryReceivingService
from app.modules.inventory.schemas import (
    BatchOriginClassification,
    BatchSourceType,
    BatchStatus,
    CreateStoreOwnedBatchRequest,
    ExpiryBucket,
    ExpiryMonitorResponse,
    ExpiryOverviewResponse,
    FEFOConsumeRequest,
    FEFOConsumptionResponse,
    FEFOPlanRequest,
    FEFOPlanResponse,
    InspectBatchExpiryRequest,
    InventoryAdjustmentRequest,
    InventoryBatchDetailResponse,
    InventoryBatchListResponse,
    InventoryBatchResponse,
    InventoryReconciliationResponse,
    InventorySettingsResponse,
    ProductStockOverviewListResponse,
    ProductStockSummaryResponse,
    StockMovementListResponse,
    StockMovementResponse,
    StockMovementType,
    UpdateInventorySettingsRequest,
)
from app.modules.inventory.service import InventoryQueryService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_inventory_read = require_permissions(Permission.INVENTORY_READ)
_require_inventory_manage = require_permissions(Permission.INVENTORY_MANAGE)
_require_settings_manage = require_permissions(Permission.SETTINGS_MANAGE)
_require_inventory_read_or_own = require_any_permission(
    Permission.INVENTORY_READ,
    Permission.CONSIGNMENT_READ_OWN,
)
_require_fefo_plan = require_any_permission(
    Permission.INVENTORY_READ,
    Permission.SALES_CREATE,
)
_require_fefo_consume = require_any_permission(
    Permission.INVENTORY_MANAGE,
    Permission.SALES_CREATE,
)


@router.get(
    "/settings",
    response_model=InventorySettingsResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_inventory_settings(
    actor: AuthContext = Depends(_require_inventory_read),
    db: Session = Depends(get_db_session),
) -> InventorySettingsResponse:
    """Retrieve the authenticated store's expiry warning threshold and business timezone."""
    return ExpiryMonitoringService(db).get_settings(actor)


@router.patch(
    "/settings",
    response_model=InventorySettingsResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_inventory_settings(
    payload: UpdateInventorySettingsRequest,
    actor: AuthContext = Depends(_require_settings_manage),
    db: Session = Depends(get_db_session),
) -> InventorySettingsResponse:
    """Configure store expiry monitoring threshold and business timezone."""
    return ExpiryMonitoringService(db).update_settings(actor, payload)


@router.post(
    "/batches",
    response_model=InventoryBatchResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_store_owned_batch(
    payload: CreateStoreOwnedBatchRequest,
    actor: AuthContext = Depends(_require_inventory_manage),
    db: Session = Depends(get_db_session),
) -> InventoryBatchResponse:
    """Create a store-owned (non-consignment) inventory batch with inbound StockMovement."""
    return InventoryReceivingService(db).create_store_owned_batch(actor, payload)


@router.get(
    "/batches",
    response_model=InventoryBatchListResponse,
)
def list_inventory_batches(
    store_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    source_type: BatchSourceType | None = Query(default=None),
    batch_status: BatchStatus | None = Query(default=None, alias="status"),
    origin_classification: BatchOriginClassification | None = Query(default=None),
    expiry_bucket: ExpiryBucket | None = Query(default=None),
    received_from: date | None = Query(default=None),
    received_to: date | None = Query(default=None),
    include_depleted: bool = Query(default=True),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_inventory_read_or_own),
    db: Session = Depends(get_db_session),
) -> InventoryBatchListResponse:
    """List inventory batches strictly scoped to the authorized store or linked supplier."""
    return InventoryQueryService(db).list_batches(
        actor,
        store_id_filter=store_id,
        product_id=product_id,
        supplier_id=supplier_id,
        source_type=source_type,
        status=batch_status,
        origin_classification=origin_classification,
        expiry_bucket=expiry_bucket,
        received_from=received_from,
        received_to=received_to,
        include_depleted=include_depleted,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/products/summary",
    response_model=ProductStockOverviewListResponse,
)
def list_products_stock_overview(
    store_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    include_zero_stock: bool = Query(default=True),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_inventory_read_or_own),
    db: Session = Depends(get_db_session),
) -> ProductStockOverviewListResponse:
    """List per-ingredient stock totals with ordered batch breakdowns (zero N+1)."""
    return InventoryQueryService(db).list_products_stock_overview(
        actor,
        store_id_filter=store_id,
        product_id=product_id,
        supplier_id=supplier_id,
        include_zero_stock=include_zero_stock,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/reconciliation",
    response_model=InventoryReconciliationResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_inventory_reconciliation(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_inventory_read),
    db: Session = Depends(get_db_session),
) -> InventoryReconciliationResponse:
    """Verify batch balances against append-only StockMovement sums & lineage counts."""
    return InventoryQueryService(db).get_reconciliation_report(actor, store_id_filter=store_id)


@router.get(
    "/batches/{batch_id}",
    response_model=InventoryBatchDetailResponse,
)
def get_inventory_batch_detail(
    batch_id: uuid.UUID,
    actor: AuthContext = Depends(_require_inventory_read_or_own),
    db: Session = Depends(get_db_session),
) -> InventoryBatchDetailResponse:
    """Retrieve a single inventory batch along with its immutable StockMovement history."""
    return InventoryQueryService(db).get_batch_detail(actor, batch_id)


@router.post(
    "/batches/{batch_id}/inspect-expiry",
    response_model=InventoryBatchResponse,
    dependencies=[Depends(require_store_scope)],
)
def inspect_batch_expiry(
    batch_id: uuid.UUID,
    payload: InspectBatchExpiryRequest,
    actor: AuthContext = Depends(_require_inventory_manage),
    db: Session = Depends(get_db_session),
) -> InventoryBatchResponse:
    """Resolve expiry inspection for a batch marked unknown_needs_inspection."""
    return InventoryReceivingService(db).inspect_batch_expiry(actor, batch_id, payload)


@router.post(
    "/receipts/{receipt_id}/post",
    response_model=list[InventoryBatchResponse],
    dependencies=[Depends(require_store_scope)],
)
def post_confirmed_receipt_to_inventory(
    receipt_id: uuid.UUID,
    actor: AuthContext = Depends(_require_inventory_manage),
    db: Session = Depends(get_db_session),
) -> list[InventoryBatchResponse]:
    """Idempotently post a confirmed consignment receipt into InventoryBatch records."""
    return InventoryReceivingService(db).post_confirmed_receipt(actor, receipt_id)


@router.get(
    "/products/{product_id}/stock",
    response_model=ProductStockSummaryResponse,
)
def get_product_stock_summary(
    product_id: uuid.UUID,
    actor: AuthContext = Depends(_require_inventory_read_or_own),
    db: Session = Depends(get_db_session),
) -> ProductStockSummaryResponse:
    """Return real-time product stock totals dynamically aggregated across all batches."""
    return InventoryQueryService(db).get_product_stock_summary(actor, product_id)


@router.get(
    "/movements",
    response_model=StockMovementListResponse,
)
def list_stock_movements(
    store_id: uuid.UUID | None = Query(default=None),
    batch_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    movement_type: StockMovementType | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_inventory_read_or_own),
    db: Session = Depends(get_db_session),
) -> StockMovementListResponse:
    """List immutable stock movement history strictly within authorized store or supplier scope."""
    return InventoryQueryService(db).list_movements(
        actor,
        store_id_filter=store_id,
        batch_id=batch_id,
        product_id=product_id,
        supplier_id=supplier_id,
        movement_type=movement_type,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/adjustments",
    response_model=StockMovementResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_inventory_adjustment(
    payload: InventoryAdjustmentRequest,
    actor: AuthContext = Depends(_require_inventory_manage),
    db: Session = Depends(get_db_session),
) -> StockMovementResponse:
    """Record a validated stock adjustment (damaged, return, expired, physical correction)."""
    return InventoryAdjustmentService(db).adjust_stock(actor, payload)


@router.get(
    "/expiry/overview",
    response_model=ExpiryOverviewResponse,
)
def get_expiry_overview(
    store_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    batch_id: uuid.UUID | None = Query(default=None),
    threshold_days: int | None = Query(default=None, ge=1, le=365),
    as_of_date: date | None = Query(default=None),
    include_zero_stock: bool = Query(default=False),
    actor: AuthContext = Depends(_require_inventory_read_or_own),
    db: Session = Depends(get_db_session),
) -> ExpiryOverviewResponse:
    """Return 4-category expiry monitoring overview (expired, today, near, unknown)."""
    return ExpiryMonitoringService(db).get_expiry_overview(
        actor,
        store_id_filter=store_id,
        product_id=product_id,
        supplier_id=supplier_id,
        batch_id=batch_id,
        threshold_days=threshold_days,
        as_of_date=as_of_date,
        include_zero_stock=include_zero_stock,
    )


@router.get(
    "/expiry/near",
    response_model=ExpiryMonitorResponse,
)
def list_near_expiry_batches(
    store_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    batch_id: uuid.UUID | None = Query(default=None),
    threshold_days: int | None = Query(default=None, ge=1, le=365),
    as_of_date: date | None = Query(default=None),
    include_zero_stock: bool = Query(default=False),
    actor: AuthContext = Depends(_require_inventory_read_or_own),
    db: Session = Depends(get_db_session),
) -> ExpiryMonitorResponse:
    """Identify non-expired batches approaching expiry within the configured threshold."""
    return ExpiryMonitoringService(db).list_near_expiry(
        actor,
        store_id_filter=store_id,
        product_id=product_id,
        supplier_id=supplier_id,
        batch_id=batch_id,
        threshold_days=threshold_days,
        as_of_date=as_of_date,
        include_zero_stock=include_zero_stock,
    )


@router.get(
    "/expiry/expired",
    response_model=ExpiryMonitorResponse,
)
def list_expired_batches(
    store_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    batch_id: uuid.UUID | None = Query(default=None),
    as_of_date: date | None = Query(default=None),
    include_zero_stock: bool = Query(default=False),
    actor: AuthContext = Depends(_require_inventory_read_or_own),
    db: Session = Depends(get_db_session),
) -> ExpiryMonitorResponse:
    """Identify batches that have passed their expiration boundary without mutating stock."""
    return ExpiryMonitoringService(db).list_expired(
        actor,
        store_id_filter=store_id,
        product_id=product_id,
        supplier_id=supplier_id,
        batch_id=batch_id,
        as_of_date=as_of_date,
        include_zero_stock=include_zero_stock,
    )


@router.post(
    "/fefo/plan",
    response_model=FEFOPlanResponse,
    dependencies=[Depends(require_store_scope)],
)
def plan_fefo_allocation(
    payload: FEFOPlanRequest,
    actor: AuthContext = Depends(_require_fefo_plan),
    db: Session = Depends(get_db_session),
) -> FEFOPlanResponse:
    """Compute a read-only FEFO allocation plan without modifying inventory quantities."""
    return FEFOAllocationService(db).plan_allocation(actor, payload)


@router.post(
    "/fefo/consume",
    response_model=FEFOConsumptionResponse,
    dependencies=[Depends(require_store_scope)],
)
def consume_fefo_allocation(
    payload: FEFOConsumeRequest,
    actor: AuthContext = Depends(_require_fefo_consume),
    db: Session = Depends(get_db_session),
) -> FEFOConsumptionResponse:
    """Atomically deduct inventory in FEFO order for a payment-verified transaction."""
    return FEFOAllocationService(db).consume_allocation(actor, payload)
