"""Query service and unified facade for the Phase 6 Inventory & FEFO Engine."""

import uuid

from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
    assert_supplier_ownership,
)
from app.core.security.permissions import Permission, UserRole
from app.modules.inventory.adjustment_service import InventoryAdjustmentService
from app.modules.inventory.exceptions import InventoryBatchNotFoundError
from app.modules.inventory.expiry_service import ExpiryMonitoringService
from app.modules.inventory.fefo_service import FEFOAllocationService
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    DEFAULT_EXPIRY_WARNING_DAYS,
    get_business_today,
)
from app.modules.inventory.receiving_service import InventoryReceivingService
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import (
    BatchSourceType,
    BatchStatus,
    InventoryBatchDetailResponse,
    InventoryBatchListResponse,
    ProductStockSummaryResponse,
    StockMovementListResponse,
    StockMovementType,
)
from app.modules.inventory.serializers import (
    to_batch_detail_response,
    to_batch_response,
    to_movement_response,
)
from app.modules.products.exceptions import ProductNotFoundError
from app.shared.exceptions.base import ForbiddenError


class InventoryQueryService:
    """Read-only store- and supplier-scoped inventory queries (single source of truth)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = InventoryRepository(session)

    def _get_store_policy(self, store_id: uuid.UUID) -> tuple[str, int]:
        store = self._repo.get_store_by_id(store_id)
        if store is None:
            return DEFAULT_BUSINESS_TIMEZONE, DEFAULT_EXPIRY_WARNING_DAYS
        return store.timezone, store.expiry_warning_days

    def _resolve_read_scope(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None,
        supplier_id_filter: uuid.UUID | None,
    ) -> tuple[uuid.UUID, uuid.UUID | None]:
        if actor.role == UserRole.SUPPLIER:
            if actor.supplier_id is None or actor.store_id is None:
                raise ForbiddenError(
                    "Supplier account is not linked to an active supplier profile."
                )
            if supplier_id_filter is not None and supplier_id_filter != actor.supplier_id:
                raise ForbiddenError("Cannot access inventory belonging to another supplier.")
            if store_id_filter is not None and store_id_filter != actor.store_id:
                raise ForbiddenError("Client-supplied store_id does not match authorized store.")
            return actor.store_id, actor.supplier_id

        if not actor.has_permission(Permission.INVENTORY_READ):
            raise ForbiddenError("Insufficient permissions to view inventory records.")
        effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
        return effective_store_id, supplier_id_filter

    def list_batches(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        source_type: BatchSourceType | None = None,
        status: BatchStatus | None = None,
        include_depleted: bool = True,
        offset: int = 0,
        limit: int = 50,
    ) -> InventoryBatchListResponse:
        effective_store_id, effective_supplier_id = self._resolve_read_scope(
            actor,
            store_id_filter=store_id_filter,
            supplier_id_filter=supplier_id,
        )
        effective_source_type = source_type
        if actor.role == UserRole.SUPPLIER:
            if source_type == BatchSourceType.STORE_OWNED:
                raise ForbiddenError("Supplier accounts cannot view store-owned batches.")
            effective_source_type = BatchSourceType.CONSIGNMENT

        tz_name, warning_days = self._get_store_policy(effective_store_id)
        today = get_business_today(tz_name)
        batches, total = self._repo.list_batches(
            store_id=effective_store_id,
            product_id=product_id,
            supplier_id=effective_supplier_id,
            source_type=effective_source_type,
            status=status,
            include_depleted=include_depleted,
            offset=offset,
            limit=limit,
        )
        return InventoryBatchListResponse(
            items=[
                to_batch_response(b, reference_date=today, threshold_days=warning_days)
                for b in batches
            ],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_batch_detail(
        self,
        actor: AuthContext,
        batch_id: uuid.UUID,
    ) -> InventoryBatchDetailResponse:
        batch = self._repo.get_batch_by_id(batch_id, include_movements=True)
        if batch is None:
            raise InventoryBatchNotFoundError("Inventory batch was not found.")

        if actor.role == UserRole.SUPPLIER:
            assert_supplier_ownership(actor, resource_supplier_id=batch.supplier_id)
        else:
            if not actor.has_permission(Permission.INVENTORY_READ):
                raise ForbiddenError("Insufficient permissions to view inventory batch details.")
            assert_same_store(actor, batch.store_id)

        tz_name, warning_days = self._get_store_policy(batch.store_id)
        today = get_business_today(tz_name)
        return to_batch_detail_response(batch, reference_date=today, threshold_days=warning_days)

    def get_product_stock_summary(
        self,
        actor: AuthContext,
        product_id: uuid.UUID,
    ) -> ProductStockSummaryResponse:
        """Aggregate real-time product stock dynamically across all authorized batches."""
        product = self._repo.get_product_by_id(product_id)
        if product is None:
            raise ProductNotFoundError("Product was not found.")

        supplier_scope: uuid.UUID | None = None
        if actor.role == UserRole.SUPPLIER:
            if actor.supplier_id is None or actor.store_id is None:
                raise ForbiddenError(
                    "Supplier account is not linked to an active supplier profile."
                )
            if product.store_id != actor.store_id:
                raise ForbiddenError("Cannot access products belonging to another store.")
            if not self._repo.supplier_has_product_access(
                store_id=actor.store_id,
                supplier_id=actor.supplier_id,
                product_id=product.id,
            ):
                raise ForbiddenError(
                    "Supplier account does not have consignment access to this product."
                )
            supplier_scope = actor.supplier_id
        else:
            if not actor.has_permission(Permission.INVENTORY_READ):
                raise ForbiddenError("Insufficient permissions to view product inventory.")
            assert_same_store(actor, product.store_id)

        tz_name, warning_days = self._get_store_policy(product.store_id)
        today = get_business_today(tz_name)
        batches = self._repo.list_product_batches_for_summary(
            store_id=product.store_id,
            product_id=product.id,
            supplier_id=supplier_scope,
        )
        mapped = [
            to_batch_response(b, reference_date=today, threshold_days=warning_days) for b in batches
        ]

        total_remaining = sum(b.remaining_quantity for b in mapped)
        allocatable = sum(b.remaining_quantity for b in mapped if b.is_allocatable)
        expired_qty = sum(
            b.remaining_quantity
            for b in mapped
            if b.expiry_state == "expired" or b.status == BatchStatus.EXPIRED
        )
        pending_inspection_qty = sum(
            b.remaining_quantity for b in mapped if b.status == BatchStatus.PENDING_INSPECTION
        )
        quarantined_qty = sum(
            b.remaining_quantity for b in mapped if b.status == BatchStatus.QUARANTINED
        )
        consignment_qty = sum(
            b.remaining_quantity for b in mapped if b.source_type == BatchSourceType.CONSIGNMENT
        )
        store_owned_qty = sum(
            b.remaining_quantity for b in mapped if b.source_type == BatchSourceType.STORE_OWNED
        )
        active_batch_count = sum(1 for b in mapped if b.is_allocatable)

        return ProductStockSummaryResponse(
            store_id=product.store_id,
            product_id=product.id,
            product_name=product.name,
            product_unit=product.unit,
            product_status=product.status,
            total_remaining_quantity=total_remaining,
            allocatable_quantity=allocatable,
            expired_quantity=expired_qty,
            pending_inspection_quantity=pending_inspection_qty,
            quarantined_quantity=quarantined_qty,
            consignment_remaining_quantity=consignment_qty,
            store_owned_remaining_quantity=store_owned_qty,
            active_batch_count=active_batch_count,
            batches=mapped,
        )

    def list_movements(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        batch_id: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        movement_type: StockMovementType | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> StockMovementListResponse:
        effective_store_id, effective_supplier_id = self._resolve_read_scope(
            actor,
            store_id_filter=store_id_filter,
            supplier_id_filter=supplier_id,
        )
        if batch_id is not None:
            target_batch = self._repo.get_batch_by_id(batch_id)
            if target_batch is None:
                raise InventoryBatchNotFoundError("Inventory batch was not found.")
            if actor.role == UserRole.SUPPLIER:
                assert_supplier_ownership(actor, resource_supplier_id=target_batch.supplier_id)
            else:
                assert_same_store(actor, target_batch.store_id)

        movements, total = self._repo.list_movements(
            store_id=effective_store_id,
            batch_id=batch_id,
            product_id=product_id,
            supplier_id=effective_supplier_id,
            movement_type=movement_type,
            offset=offset,
            limit=limit,
        )
        return StockMovementListResponse(
            items=[to_movement_response(m) for m in movements],
            total=total,
            offset=offset,
            limit=limit,
        )


__all__ = [
    "ExpiryMonitoringService",
    "FEFOAllocationService",
    "InventoryAdjustmentService",
    "InventoryQueryService",
    "InventoryReceivingService",
]
