"""Phase 7 Rule-Based Belanja Besok Capacity & Honest Forecasting Readiness Audit."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import ROUND_FLOOR, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.product import Product
from app.db.models.purchase import Purchase
from app.db.models.recipe import Recipe, RecipeIngredient
from app.db.models.sale import Sale
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.units import convert_quantity_exact_decimal
from app.modules.procurement.schemas import (
    BelanjaBesokCapacityResponse,
    ForecastingReadinessResponse,
    LimitingIngredientCapacityResponse,
    MenuCapacityItemResponse,
)
from app.modules.procurement.stock_snapshot import ProcurementStockSnapshotService

_MIN_REQUIRED_SALES_DAYS = 30
_MIN_REQUIRED_PURCHASES = 10


class ProcurementCapacityAndReadinessService:
    """Computes theoretical menu capacity from current usable stock (zero demand forecasting)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._snapshot_service = ProcurementStockSnapshotService(session)

    def get_belanja_besok_capacity(self, store_id: uuid.UUID) -> BelanjaBesokCapacityResponse:
        now = datetime.now(UTC)
        active_recipes = list(
            self._session.scalars(
                select(Recipe)
                .options(
                    selectinload(Recipe.menu_product),
                    selectinload(Recipe.ingredients).selectinload(
                        RecipeIngredient.ingredient_product
                    ),
                )
                .where(
                    Recipe.store_id == store_id,
                    Recipe.status == "active",
                    Recipe.is_complete.is_(True),
                )
            ).all()
        )

        # Count menu catalog products without an active complete recipe
        active_menu_ids = {r.menu_product_id for r in active_recipes}
        total_menu_products = int(
            self._session.scalar(
                select(func.count(Product.id)).where(
                    Product.store_id == store_id,
                    Product.status == "active",
                    Product.catalog_type == "menu",
                )
            )
            or 0
        )
        unconfigured_menu_count = max(0, total_menu_products - len(active_menu_ids))

        ingredient_ids = list(
            {ing.ingredient_product_id for r in active_recipes for ing in r.ingredients}
        )
        stock_states = self._snapshot_service.compute_states(
            store_id,
            product_ids=ingredient_ids,
            as_of=now,
        )
        usable_map = {s.product.id: s.usable_stock for s in stock_states}

        menu_items: list[MenuCapacityItemResponse] = []
        for recipe in active_recipes:
            if not recipe.ingredients:
                continue
            ing_capacities: list[LimitingIngredientCapacityResponse] = []
            for ing in recipe.ingredients:
                ing_prod = ing.ingredient_product
                usable_qty = usable_map.get(ing.ingredient_product_id, 0)
                try:
                    req_total_base, _ = convert_quantity_exact_decimal(
                        ing.quantity,
                        ing.unit,
                        ing_prod.unit,
                        pack_size=ing.pack_size,
                    )
                    req_per_output = req_total_base / recipe.output_quantity
                except (InvalidInventoryDataError, ZeroDivisionError):
                    req_per_output = Decimal("0")

                if req_per_output <= 0:
                    max_out = 0
                else:
                    max_out = int(
                        (Decimal(usable_qty) / req_per_output).to_integral_value(
                            rounding=ROUND_FLOOR
                        )
                    )
                ing_capacities.append(
                    LimitingIngredientCapacityResponse(
                        ingredient_product_id=ing_prod.id,
                        ingredient_name=ing_prod.name,
                        base_unit=ing_prod.unit,
                        usable_stock=usable_qty,
                        required_per_menu_output=req_per_output.normalize(),
                        max_producible_outputs=max(0, max_out),
                    )
                )

            limiting = min(ing_capacities, key=lambda x: x.max_producible_outputs)
            menu_items.append(
                MenuCapacityItemResponse(
                    menu_product_id=recipe.menu_product_id,
                    menu_name=recipe.menu_product.name,
                    recipe_id=recipe.id,
                    recipe_version=recipe.recipe_version,
                    output_unit=recipe.output_unit,
                    max_producible_portions=limiting.max_producible_outputs,
                    limiting_ingredient=limiting,
                    ingredients=ing_capacities,
                )
            )

        menu_items.sort(key=lambda m: (m.max_producible_portions, m.menu_name.lower()))
        return BelanjaBesokCapacityResponse(
            store_id=store_id,
            generated_at=now,
            disclaimer=(
                "Perhitungan kapasitas produksi teoretis berbasis stok layak pakai saat ini "
                "dan resep aktif (rule-based). Bukan prediksi permintaan atau forecast penjualan."
            ),
            menus=menu_items,
            unconfigured_menu_count=unconfigured_menu_count,
        )

    def get_forecasting_readiness(self, store_id: uuid.UUID) -> ForecastingReadinessResponse:
        paid_dates = self._session.scalars(
            select(Sale.created_at).where(
                Sale.store_id == store_id,
                Sale.status == "paid",
            )
        ).all()
        active_sales_days = len({dt.date() for dt in paid_dates if dt is not None})

        confirmed_purchases = int(
            self._session.scalar(
                select(func.count(Purchase.id)).where(
                    Purchase.store_id == store_id,
                    Purchase.status == "confirmed",
                )
            )
            or 0
        )
        active_recipes = int(
            self._session.scalar(
                select(func.count(Recipe.id)).where(
                    Recipe.store_id == store_id,
                    Recipe.status == "active",
                    Recipe.is_complete.is_(True),
                )
            )
            or 0
        )

        is_ready_baseline = (
            active_sales_days >= _MIN_REQUIRED_SALES_DAYS
            and confirmed_purchases >= _MIN_REQUIRED_PURCHASES
        )
        status = "preliminary_baseline_only" if is_ready_baseline else "not_ready_insufficient_data"

        recs: list[str] = []
        if active_sales_days < _MIN_REQUIRED_SALES_DAYS:
            recs.append(
                f"Kumpulkan minimal {_MIN_REQUIRED_SALES_DAYS} hari transaksi penjualan final "
                f"(saat ini: {active_sales_days} hari)."
            )
        if confirmed_purchases < _MIN_REQUIRED_PURCHASES:
            recs.append(
                f"Konfirmasi minimal {_MIN_REQUIRED_PURCHASES} nota pembelian historis "
                f"(saat ini: {confirmed_purchases} nota)."
            )
        if active_recipes == 0:
            recs.append(
                "Aktifkan resep bahan baku pada menu agar pemakaian bahan "
                "dapat dihubungkan ke penjualan."
            )
        if not recs:
            recs.append(
                "Data historis awal tersedia untuk evaluasi moving-average offline; "
                "gunakan rekomendasi stok minimum berbasis aturan untuk keputusan harian."
            )

        explanation = (
            "Dataset transaksi dan pembelian belum memenuhi ambang minimum untuk model prediksi "
            "permintaan statistik/ML. Kulakan secara sengaja menggunakan aturan stok minimum & "
            "kapasitas bahan aktual agar tidak menghasilkan angka prediksi yang menyesatkan."
            if not is_ready_baseline
            else "Data historis minimum telah tercapai untuk analisis tren sederhana, namun "
            "operasional utama tetap menggunakan aturan stok minimum yang transparan."
        )

        return ForecastingReadinessResponse(
            store_id=store_id,
            readiness_status=status,
            active_sales_days=active_sales_days,
            minimum_required_sales_days=_MIN_REQUIRED_SALES_DAYS,
            confirmed_purchase_count=confirmed_purchases,
            minimum_required_purchases=_MIN_REQUIRED_PURCHASES,
            active_recipe_count=active_recipes,
            explanation=explanation,
            recommendations=recs,
        )
