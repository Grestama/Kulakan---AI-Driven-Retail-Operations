"""Phase 7 Smart Restock Engine (rule-based: Target Stock - Projected Available Stock)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.supplier import Supplier
from app.db.models.supplier_product import SupplierProduct
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.units import normalize_unit, resolve_exact_conversion_factor
from app.modules.procurement.price_intelligence_service import PriceIntelligenceService
from app.modules.procurement.schemas import (
    RestockRecommendationItemResponse,
    RestockRecommendationsResponse,
)
from app.modules.procurement.stock_snapshot import (
    ProcurementStockSnapshotService,
    ProductStockState,
)

_TWO_DEC = Decimal("0.01")


class SmartRestockService:
    """Computes transparent, rule-based restock recommendations from live batch stock."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._snapshot_service = ProcurementStockSnapshotService(session)
        self._price_service = PriceIntelligenceService(session)

    def get_recommendations(
        self,
        store_id: uuid.UUID,
        *,
        only_needed: bool = True,
        include_menus: bool = False,
    ) -> RestockRecommendationsResponse:
        now = datetime.now(UTC)
        states = self._snapshot_service.compute_states(store_id, as_of=now)
        if not include_menus:
            states = [s for s in states if s.product.catalog_type != "menu"]

        products = [s.product for s in states]
        latest_prices = self._price_service.get_latest_normalized_prices_by_product(
            store_id, products
        )
        available_suppliers_map = self._load_available_suppliers(store_id, [p.id for p in products])

        items: list[RestockRecommendationItemResponse] = []
        needs_restock_count = 0
        estimated_total_cost = Decimal("0.00")

        for state in states:
            rec = self._evaluate_state(
                state,
                latest_price_entry=latest_prices.get(state.product.id),
                available_suppliers=available_suppliers_map.get(state.product.id, []),
            )
            if rec.recommended_base_quantity > 0:
                needs_restock_count += 1
                if rec.estimated_total_cost is not None:
                    estimated_total_cost += rec.estimated_total_cost
            if not only_needed or rec.recommended_base_quantity > 0:
                items.append(rec)

        priority_order = {"critical": 0, "warning": 1, "ok": 2}
        items.sort(
            key=lambda x: (
                priority_order.get(x.priority, 3),
                -x.recommended_base_quantity,
                x.product_name.lower(),
            )
        )

        return RestockRecommendationsResponse(
            store_id=store_id,
            generated_at=now,
            total_evaluated=len(states),
            needs_restock_count=needs_restock_count,
            estimated_total_procurement_cost=estimated_total_cost.quantize(
                _TWO_DEC, rounding=ROUND_HALF_UP
            ),
            items=items,
        )

    def _evaluate_state(
        self,
        state: ProductStockState,
        *,
        latest_price_entry: tuple[Decimal, str] | None,
        available_suppliers: list[dict[str, str | None]],
    ) -> RestockRecommendationItemResponse:
        prod = state.product
        min_threshold = prod.min_stock_threshold
        target_level = prod.target_stock_level
        projected = state.projected_available_stock

        # Effective target: explicit target_stock_level if set, else min_stock_threshold
        effective_target = target_level if target_level is not None else min_threshold

        recommended_base = 0
        priority = "ok"
        reason_code = "stock_sufficient"
        reason_detail = "Stok proyeksi masih mencukupi batas minimum."

        if effective_target is not None:
            below_min = min_threshold is not None and projected <= min_threshold
            below_target = projected < effective_target
            if below_min or (min_threshold is None and below_target):
                recommended_base = max(0, effective_target - projected)
                if state.usable_stock == 0:
                    priority = "critical"
                    reason_code = "out_of_usable_stock"
                    reason_detail = (
                        f"Stok layak pakai 0 {prod.unit} (stok proyeksi {projected} vs target "
                        f"{effective_target} {prod.unit})."
                    )
                else:
                    priority = "warning"
                    reason_code = "below_min_stock"
                    reason_detail = (
                        f"Stok proyeksi {projected} {prod.unit} berada di bawah/pada batas "
                        f"minimum ({min_threshold}); target {effective_target} {prod.unit}."
                    )
                if state.expired_stock > 0:
                    reason_detail += (
                        f" ({state.expired_stock} {prod.unit} kedaluwarsa "
                        "tidak dihitung layak pakai.)"
                    )
        elif state.usable_stock == 0 and state.expired_stock > 0:
            priority = "warning"
            reason_code = "expired_only_no_threshold"
            reason_detail = (
                f"Seluruh stok ({state.expired_stock} {prod.unit}) kedaluwarsa. "
                "Atur stok minimum & target agar jumlah beli dihitung otomatis."
            )

        purchase_unit = prod.default_purchase_unit or prod.unit
        pack_size = prod.default_purchase_pack_size
        recommended_purchase_qty, unit_factor = self._convert_to_purchase_unit(
            recommended_base=recommended_base,
            base_unit=prod.unit,
            purchase_unit=purchase_unit,
            pack_size=pack_size,
        )

        estimated_unit_price: Decimal | None = None
        estimated_total: Decimal | None = None
        price_basis: str | None = None
        if latest_price_entry is not None:
            base_price, price_basis = latest_price_entry
            estimated_unit_price = (base_price * unit_factor).quantize(
                _TWO_DEC, rounding=ROUND_HALF_UP
            )
            if recommended_purchase_qty > 0:
                estimated_total = (estimated_unit_price * recommended_purchase_qty).quantize(
                    _TWO_DEC, rounding=ROUND_HALF_UP
                )

        return RestockRecommendationItemResponse(
            product_id=prod.id,
            product_name=prod.name,
            category=prod.category,
            base_unit=prod.unit,
            purchase_unit=purchase_unit,
            purchase_pack_size=pack_size,
            total_physical_stock=state.total_physical_stock,
            usable_stock=state.usable_stock,
            expired_stock=state.expired_stock,
            quarantined_stock=state.quarantined_stock,
            needs_inspection_stock=state.needs_inspection_stock,
            reserved_stock=state.reserved_stock,
            confirmed_incoming_stock=state.confirmed_incoming_stock,
            projected_available_stock=projected,
            min_stock_threshold=min_threshold,
            target_stock_level=target_level,
            recommended_base_quantity=recommended_base,
            recommended_purchase_quantity=recommended_purchase_qty,
            priority=priority,
            reason_code=reason_code,
            reason_detail=reason_detail,
            preferred_supplier_id=prod.preferred_supplier_id,
            preferred_supplier_name=state.preferred_supplier_name,
            estimated_unit_price=estimated_unit_price,
            estimated_total_cost=estimated_total,
            price_basis=price_basis,
            available_suppliers=available_suppliers,
        )

    @staticmethod
    def _convert_to_purchase_unit(
        *,
        recommended_base: int,
        base_unit: str,
        purchase_unit: str,
        pack_size: Decimal | None,
    ) -> tuple[Decimal, Decimal]:
        if recommended_base <= 0:
            return Decimal("0"), Decimal("1")
        if normalize_unit(purchase_unit) == normalize_unit(base_unit):
            return Decimal(recommended_base), Decimal("1")
        try:
            factor = resolve_exact_conversion_factor(
                purchase_unit,
                base_unit,
                pack_size=pack_size,
            )
            if factor > 0:
                qty = (Decimal(recommended_base) / factor).to_integral_value(rounding=ROUND_CEILING)
                return qty, factor
        except InvalidInventoryDataError:
            pass
        return Decimal(recommended_base), Decimal("1")

    def _load_available_suppliers(
        self,
        store_id: uuid.UUID,
        product_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, list[dict[str, str | None]]]:
        if not product_ids:
            return {}
        seen: dict[uuid.UUID, dict[uuid.UUID, str]] = {}

        # Suppliers from SupplierProduct links
        sp_rows = self._session.execute(
            select(SupplierProduct.product_id, Supplier.id, Supplier.name)
            .join(Supplier, Supplier.id == SupplierProduct.supplier_id)
            .where(
                SupplierProduct.store_id == store_id,
                SupplierProduct.product_id.in_(product_ids),
                Supplier.cooperation_status == "active",
            )
        ).all()
        for pid, sid, sname in sp_rows:
            seen.setdefault(pid, {})[sid] = sname

        # Suppliers from confirmed purchase history
        ph_rows = self._session.execute(
            select(PurchaseItem.product_id, Supplier.id, Supplier.name)
            .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
            .join(Supplier, Supplier.id == Purchase.supplier_id)
            .where(
                Purchase.store_id == store_id,
                Purchase.status == "confirmed",
                PurchaseItem.product_id.in_(product_ids),
            )
            .distinct()
        ).all()
        for pid, sid, sname in ph_rows:
            if pid is not None:
                seen.setdefault(pid, {})[sid] = sname

        return {
            pid: [{"supplier_id": str(sid), "supplier_name": name} for sid, name in sup_map.items()]
            for pid, sup_map in seen.items()
        }
