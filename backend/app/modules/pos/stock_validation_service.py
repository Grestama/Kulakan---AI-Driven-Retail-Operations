"""Read-only POS Inventory Validation Service wrapping Phase 6 FEFO Allocation Engine."""

import uuid
from datetime import date

from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.db.models.sale import Sale
from app.modules.inventory.fefo_service import _compute_fefo_slices
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, get_business_today
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import BatchSourceType, FEFOAllocationLine
from app.modules.pos.exceptions import (
    EmptyCartError,
    InactiveProductSaleError,
    POSInsufficientStockError,
    SaleNotFoundError,
)
from app.modules.pos.payment_contract import StockReservationPort
from app.modules.pos.repository import POSRepository
from app.modules.pos.schemas import CartStockValidationResponse, StockValidationItemResult
from app.modules.products.validators import ProductStatus
from app.shared.exceptions.base import ForbiddenError


class StockValidationService:
    """Validates cart stock eligibility via Phase 6 FEFO planning WITHOUT mutating stock.

    Strictly enforces:
    - All products in the cart must exist, belong to the store, and be active.
    - Every item's quantity must be fulfillable from non-expired, non-quarantined, inspected
      batches using Phase 6 FEFO ordering and slicing semantics.
    - Never decrements ``InventoryBatch.remaining_quantity`` and never writes ``StockMovement``.
    """

    def __init__(
        self,
        session: Session,
        *,
        reservation_port: StockReservationPort | None = None,
    ) -> None:
        self._session = session
        self._repo = POSRepository(session)
        self._inv_repo = InventoryRepository(session)
        if reservation_port is not None:
            self._reservation_port: StockReservationPort = reservation_port
        else:
            from app.modules.payments.reservation_port import DatabaseStockReservationPort

            self._reservation_port = DatabaseStockReservationPort(session)

    def _get_reserved_quantities_map(
        self,
        *,
        store_id: uuid.UUID,
        product_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, int]:
        bulk_fn = getattr(self._reservation_port, "get_reserved_quantities_bulk", None)
        if callable(bulk_fn):
            return bulk_fn(store_id=store_id, product_ids=product_ids)
        return {
            pid: self._reservation_port.get_reserved_quantity(
                store_id=store_id,
                product_id=pid,
            )
            for pid in product_ids
        }

    def validate_sale_stock(
        self,
        actor: AuthContext,
        sale: Sale,
        *,
        as_of_date: date | None = None,
    ) -> CartStockValidationResponse:
        """Run all-item read-only FEFO availability checks on an already loaded Sale/cart."""
        if not (
            actor.has_permission(Permission.SALES_CREATE)
            or actor.has_permission(Permission.INVENTORY_READ)
        ):
            raise ForbiddenError("Insufficient permissions to validate POS cart stock.")
        assert_same_store(actor, sale.store_id)

        if not sale.items:
            raise EmptyCartError("Cannot validate stock for an empty cart.")

        product_ids = [item.product_id for item in sale.items]
        products_map = self._repo.get_products_by_ids(product_ids)

        active_product_ids = list(
            dict.fromkeys(
                item.product_id
                for item in sale.items
                if (product := products_map.get(item.product_id)) is not None
                and product.store_id == sale.store_id
                and product.status == ProductStatus.ACTIVE.value
            )
        )

        from app.modules.kitchen.recipe_service import RecipeService

        recipe_or_menu_ids = (
            RecipeService(self._session).get_recipe_or_menu_product_ids(
                store_id=sale.store_id,
                product_ids=active_product_ids,
                at_timestamp=sale.transaction_date,
            )
            if active_product_ids
            else set()
        )
        direct_active_ids = [pid for pid in active_product_ids if pid not in recipe_or_menu_ids]

        effective_as_of_date = as_of_date
        candidates_by_product = {}
        reserved_by_product: dict[uuid.UUID, int] = {}
        if effective_as_of_date is None and active_product_ids:
            store = self._inv_repo.get_store_by_id(sale.store_id)
            tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
            effective_as_of_date = get_business_today(tz_name)
        if direct_active_ids:
            assert effective_as_of_date is not None
            candidates_by_product = self._inv_repo.list_fefo_candidates_bulk(
                store_id=sale.store_id,
                product_ids=direct_active_ids,
                reference_date=effective_as_of_date,
                for_update=False,
            )
            reserved_by_product = self._get_reserved_quantities_map(
                store_id=sale.store_id,
                product_ids=direct_active_ids,
            )

        results: list[StockValidationItemResult] = []
        errors: list[str] = []

        for item in sale.items:
            product = products_map.get(item.product_id)
            if product is None or product.store_id != sale.store_id:
                msg = f"Produk '{item.product_name_snapshot}' tidak ditemukan di katalog toko."
                results.append(
                    StockValidationItemResult(
                        sale_item_id=item.id,
                        product_id=item.product_id,
                        product_name=item.product_name_snapshot,
                        product_status="missing",
                        requested_quantity=item.quantity,
                        total_available_quantity=0,
                        can_fulfill=False,
                        shortage_quantity=item.quantity,
                        issue_code="PRODUCT_NOT_FOUND",
                        message=msg,
                        planned_allocations=[],
                    )
                )
                errors.append(msg)
                continue

            if product.status != ProductStatus.ACTIVE.value:
                msg = (
                    f"Produk '{product.name}' berstatus tidak aktif dan tidak dapat diproses "
                    "untuk transaksi."
                )
                results.append(
                    StockValidationItemResult(
                        sale_item_id=item.id,
                        product_id=product.id,
                        product_name=product.name,
                        product_status=product.status,
                        requested_quantity=item.quantity,
                        total_available_quantity=0,
                        can_fulfill=False,
                        shortage_quantity=item.quantity,
                        issue_code="INACTIVE_PRODUCT",
                        message=msg,
                        planned_allocations=[],
                    )
                )
                errors.append(msg)
                continue

            if product.id in recipe_or_menu_ids:
                results.append(
                    StockValidationItemResult(
                        sale_item_id=item.id,
                        product_id=product.id,
                        product_name=product.name,
                        product_status=product.status,
                        requested_quantity=item.quantity,
                        total_available_quantity=item.quantity,
                        can_fulfill=True,
                        shortage_quantity=0,
                        issue_code=None,
                        message=(
                            "Menu dapur/resep: pengurangan bahan baku dijalankan saat pembayaran "
                            "terkonfirmasi."
                        ),
                        as_of_date=effective_as_of_date,
                        planned_allocations=[],
                    )
                )
                continue

            # Reuse Phase 6 deterministic FEFO slicing over bulk-fetched candidate batches
            chosen, total_available, plan_shortage = _compute_fefo_slices(
                candidates_by_product.get(product.id, []),
                item.quantity,
            )
            reserved_qty = max(0, reserved_by_product.get(product.id, 0))
            effective_available = max(0, total_available - reserved_qty)
            shortage = max(0, item.quantity - effective_available)
            can_fulfill = (plan_shortage == 0) and (shortage == 0)

            issue_code: str | None = None
            message: str | None = None
            if not can_fulfill:
                issue_code = (
                    "NO_ALLOCATABLE_STOCK" if effective_available == 0 else "INSUFFICIENT_STOCK"
                )
                message = (
                    f"Stok layak jual (FEFO) untuk '{product.name}' tidak mencukupi: "
                    f"diminta {item.quantity}, tersedia {effective_available}."
                )
                errors.append(message)

            planned_allocations = (
                [
                    FEFOAllocationLine(
                        batch_id=batch.id,
                        batch_code=batch.batch_code,
                        supplier_id=batch.supplier_id,
                        source_type=BatchSourceType(batch.source_type),
                        expiry_date=batch.expiry_date,
                        received_at=batch.received_at,
                        available_before=batch.remaining_quantity,
                        allocated_quantity=take,
                        remaining_after=batch.remaining_quantity - take,
                    )
                    for batch, take in chosen
                ]
                if can_fulfill
                else []
            )

            results.append(
                StockValidationItemResult(
                    sale_item_id=item.id,
                    product_id=product.id,
                    product_name=product.name,
                    product_status=product.status,
                    requested_quantity=item.quantity,
                    total_available_quantity=effective_available,
                    can_fulfill=can_fulfill,
                    shortage_quantity=shortage,
                    issue_code=issue_code,
                    message=message,
                    as_of_date=effective_as_of_date,
                    planned_allocations=planned_allocations,
                )
            )

        return CartStockValidationResponse(
            sale_id=sale.id,
            store_id=sale.store_id,
            is_valid=(len(errors) == 0),
            stock_deducted=False,
            reservation_policy_status=self._reservation_port.policy_status,
            items=results,
            errors=errors,
        )

    def validate_cart_by_id(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
    ) -> CartStockValidationResponse:
        """Load a store-scoped cart/sale by ID and run read-only FEFO stock validation."""
        sale = self._repo.get_sale_by_id(sale_id, include_items=True)
        if sale is None:
            raise SaleNotFoundError("POS cart or transaction was not found.")
        return self.validate_sale_stock(actor, sale, as_of_date=as_of_date)

    def assert_sale_stock_valid(
        self,
        actor: AuthContext,
        sale: Sale,
        *,
        as_of_date: date | None = None,
    ) -> CartStockValidationResponse:
        """Validate all items and raise a domain conflict error if ANY item fails."""
        validation = self.validate_sale_stock(actor, sale, as_of_date=as_of_date)
        if not validation.is_valid:
            inactive_items = [i for i in validation.items if i.issue_code == "INACTIVE_PRODUCT"]
            if inactive_items:
                raise InactiveProductSaleError(
                    inactive_items[0].message or "Cart contains inactive products.",
                    details=[
                        i.model_dump(mode="json") for i in validation.items if not i.can_fulfill
                    ],
                )
            raise POSInsufficientStockError(
                "Validasi stok gagal: satu atau lebih produk tidak memiliki stok FEFO mencukupi.",
                details=[i.model_dump(mode="json") for i in validation.items if not i.can_fulfill],
            )
        return validation
