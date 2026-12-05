"""Read-only POS Inventory Validation Service wrapping Phase 6 FEFO Allocation Engine."""

import uuid
from datetime import date

from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.db.models.sale import Sale
from app.modules.inventory.fefo_service import FEFOAllocationService
from app.modules.inventory.schemas import FEFOPlanRequest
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
      batches via Phase 6 ``FEFOAllocationService.plan_allocation``.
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
        self._fefo = FEFOAllocationService(session)
        if reservation_port is not None:
            self._reservation_port: StockReservationPort = reservation_port
        else:
            from app.modules.payments.reservation_port import DatabaseStockReservationPort

            self._reservation_port = DatabaseStockReservationPort(session)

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

            # Delegate FEFO calculation directly to Phase 6 (read-only plan_allocation)
            plan = self._fefo.plan_allocation(
                actor,
                FEFOPlanRequest(
                    product_id=product.id,
                    quantity=item.quantity,
                    as_of_date=as_of_date,
                ),
            )
            reserved_qty = max(
                0,
                self._reservation_port.get_reserved_quantity(
                    store_id=sale.store_id,
                    product_id=product.id,
                ),
            )
            effective_available = max(0, plan.total_available_quantity - reserved_qty)
            shortage = max(0, item.quantity - effective_available)
            can_fulfill = plan.can_fulfill and shortage == 0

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
                    as_of_date=plan.as_of_date,
                    planned_allocations=plan.allocations if can_fulfill else [],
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
