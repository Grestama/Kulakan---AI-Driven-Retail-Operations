"""Deterministic backend Pricing Engine sourcing prices exclusively from Product Catalog."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.db.models.product import Product
from app.db.models.sale import Sale
from app.modules.pos.enums import EDITABLE_CART_STATUSES, SaleStatus
from app.modules.pos.exceptions import (
    InactiveProductSaleError,
    InvalidCatalogPriceError,
    InvalidPOSDataError,
    InvalidSaleStateError,
)
from app.modules.pos.repository import POSRepository
from app.modules.pos.schemas import CartPricingSummary, PriceDriftItem
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.validators import ProductStatus, validate_sale_price

MONEY_QUANT = Decimal("0.01")


def quantize_money(amount: Decimal) -> Decimal:
    """Quantize a Decimal monetary value to exact 2-decimal precision (ROUND_HALF_UP)."""
    if not isinstance(amount, Decimal) or not amount.is_finite():
        raise InvalidPOSDataError("Monetary amount must be a finite Decimal.")
    return amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def compute_line_subtotal(unit_price: Decimal, quantity: int) -> Decimal:
    """Deterministically calculate exact line subtotal = unit_price * quantity."""
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise InvalidPOSDataError("Item quantity must be a positive integer.")
    if isinstance(unit_price, bool) or not isinstance(unit_price, Decimal):
        raise InvalidPOSDataError("Unit price must be a Decimal value from the product catalog.")
    validated_price = validate_sale_price(unit_price)
    return quantize_money(validated_price * Decimal(quantity))


def compute_grand_total(subtotals: Sequence[Decimal]) -> Decimal:
    """Deterministically calculate exact transaction total = sum(subtotals)."""
    total = Decimal("0.00")
    for value in subtotals:
        if isinstance(value, bool) or not isinstance(value, Decimal) or not value.is_finite():
            raise InvalidPOSDataError("Subtotal must be a finite Decimal value.")
        if value < Decimal("0.00"):
            raise InvalidPOSDataError("Subtotal cannot be negative.")
        total += quantize_money(value)
    return quantize_money(total)


class PricingService:
    """Authoritative catalog pricing, snapshot management, and checkout price-drift detection.

    No discount, tax, surcharge, or promotion logic is invented here because none is defined
    in the PRD for MVP POS checkout.
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = POSRepository(session)

    def resolve_active_catalog_product(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
        require_positive_price: bool = True,
    ) -> Product:
        """Fetch an active, store-owned Product and validate its official catalog sale_price."""
        product = self._repo.get_product_by_id(product_id)
        if product is None:
            raise ProductNotFoundError(f"Catalog product '{product_id}' was not found.")
        if product.store_id != store_id:
            raise ProductNotFoundError(f"Catalog product '{product_id}' was not found.")
        if product.status != ProductStatus.ACTIVE.value:
            raise InactiveProductSaleError(
                f"Product '{product.name}' is inactive and cannot be used in POS transactions."
            )

        official_price = quantize_money(Decimal(product.sale_price))
        if require_positive_price and official_price <= Decimal("0.00"):
            raise InvalidCatalogPriceError(
                f"Product '{product.name}' does not have a valid positive catalog price."
            )
        return product

    def evaluate_cart_pricing(
        self,
        sale: Sale,
        *,
        refresh_snapshots: bool = False,
        require_positive_price: bool = True,
    ) -> CartPricingSummary:
        """Compare cart snapshots against live catalog prices and compute exact totals.

        When ``refresh_snapshots=True`` on an editable cart, updates each SaleItem's catalog
        snapshots and recalculates ``sale.subtotal`` and ``sale.grand_total`` in place (without
        committing). Confirmed or completed sales are never mutated.
        """
        current_status = SaleStatus(sale.status)
        if refresh_snapshots and current_status not in EDITABLE_CART_STATUSES:
            raise InvalidSaleStateError(
                "Cannot recalculate or overwrite prices on a confirmed or finalized transaction."
            )

        if not sale.items:
            if refresh_snapshots:
                sale.subtotal = Decimal("0.00")
                sale.grand_total = Decimal("0.00")
                sale.pricing_snapshot_at = datetime.now(UTC)
            return CartPricingSummary(
                currency=sale.currency,
                subtotal=Decimal("0.00"),
                grand_total=Decimal("0.00"),
                has_price_changes=False,
                price_changes=[],
            )

        product_ids = [item.product_id for item in sale.items]
        products_map = self._repo.get_products_by_ids(product_ids)

        price_changes: list[PriceDriftItem] = []
        computed_subtotals: list[Decimal] = []

        for item in sale.items:
            product = products_map.get(item.product_id)
            if product is None or product.store_id != sale.store_id:
                raise ProductNotFoundError(f"Catalog product '{item.product_id}' was not found.")
            if product.status != ProductStatus.ACTIVE.value:
                raise InactiveProductSaleError(
                    f"Product '{product.name}' is inactive and cannot be used in POS transactions."
                )

            official_price = quantize_money(Decimal(product.sale_price))
            if require_positive_price and official_price <= Decimal("0.00"):
                raise InvalidCatalogPriceError(
                    f"Product '{product.name}' does not have a valid positive catalog price."
                )

            stored_price = quantize_money(Decimal(item.unit_price_snapshot))
            stored_subtotal = quantize_money(Decimal(item.subtotal))
            current_subtotal = compute_line_subtotal(official_price, item.quantity)

            if stored_price != official_price:
                price_changes.append(
                    PriceDriftItem(
                        sale_item_id=item.id,
                        product_id=item.product_id,
                        product_name=product.name,
                        quantity=item.quantity,
                        previous_unit_price=stored_price,
                        current_unit_price=official_price,
                        previous_subtotal=stored_subtotal,
                        current_subtotal=current_subtotal,
                    )
                )

            if refresh_snapshots:
                item.product_name_snapshot = product.name
                item.product_category_snapshot = product.category
                item.unit_snapshot = product.unit
                item.unit_price_snapshot = official_price
                item.subtotal = current_subtotal

            computed_subtotals.append(current_subtotal)

        grand_total = compute_grand_total(computed_subtotals)
        if refresh_snapshots:
            sale.subtotal = grand_total
            sale.grand_total = grand_total
            sale.pricing_snapshot_at = datetime.now(UTC)

        return CartPricingSummary(
            currency=sale.currency,
            subtotal=grand_total,
            grand_total=grand_total,
            has_price_changes=bool(price_changes),
            price_changes=price_changes,
        )

    @staticmethod
    def recalculate_from_stored_snapshots(sale: Sale) -> tuple[Decimal, Decimal]:
        """Recompute and synchronize sale.subtotal & sale.grand_total from current SaleItem rows."""
        subtotals: list[Decimal] = []
        for item in sale.items:
            expected_sub = compute_line_subtotal(
                quantize_money(Decimal(item.unit_price_snapshot)),
                item.quantity,
            )
            item.subtotal = expected_sub
            subtotals.append(expected_sub)
        total = compute_grand_total(subtotals)
        sale.subtotal = total
        sale.grand_total = total
        return total, total
