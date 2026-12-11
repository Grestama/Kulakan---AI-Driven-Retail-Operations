"""Read-only Kitchen Operational Summary Analytics (Phase 6 Section L)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import AuthContext, assert_store_parameter_matches_scope
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc
from app.db.models.kitchen_tracking import (
    SaleConsumption,
    SaleConsumptionAllocation,
    SaleConsumptionLine,
    StockCountItem,
    StockCountSession,
)
from app.modules.dashboard.enums import DashboardPeriodPreset
from app.modules.dashboard.service import resolve_dashboard_period
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE
from app.modules.inventory.repository import InventoryRepository
from app.modules.kitchen.recipe_service import RecipeService
from app.modules.kitchen.schemas import (
    DashboardConsumedIngredientItem,
    DashboardMenuConsumptionItem,
    DashboardPendingConsumptionSaleItem,
    DashboardTopConsumedBatchItem,
    DashboardVarianceItemSummary,
    KitchenOperationalSummaryResponse,
    MenuRecipeOverviewResponse,
    SaleConsumptionLineStatus,
    SaleConsumptionStatus,
    StockCountStatus,
)
from app.modules.kitchen.waste_service import KitchenWasteService
from app.shared.exceptions.base import ForbiddenError


class KitchenAnalyticsService:
    """Computes read-only Phase 6 dashboard metrics strictly from real ledger & tracking rows."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._inv_repo = InventoryRepository(session)
        self._recipe_svc = RecipeService(session)
        self._waste_svc = KitchenWasteService(session)

    def get_kitchen_operational_summary(
        self,
        actor: AuthContext,
        *,
        preset: DashboardPeriodPreset = DashboardPeriodPreset.TODAY,
        start_date: date | None = None,
        end_date: date | None = None,
        store_id: uuid.UUID | None = None,
    ) -> KitchenOperationalSummaryResponse:
        if not (
            actor.has_permission(Permission.DASHBOARD_READ)
            or actor.has_permission(Permission.INVENTORY_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view kitchen operational summary.")
        scoped_store = assert_store_parameter_matches_scope(actor, store_id)

        store = self._inv_repo.get_store_by_id(scoped_store)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        period_start, period_end, start_utc, end_utc = resolve_dashboard_period(
            preset=preset,
            timezone_name=tz_name,
            start_date=start_date,
            end_date=end_date,
        )

        # 1. Consumed ingredients & by-menu breakdown within period
        consumptions = list(
            self._session.scalars(
                select(SaleConsumption)
                .options(
                    selectinload(SaleConsumption.sale),
                    selectinload(SaleConsumption.lines).selectinload(
                        SaleConsumptionLine.allocations
                    ),
                )
                .where(
                    SaleConsumption.store_id == scoped_store,
                    SaleConsumption.sale_transaction_date >= start_utc,
                    SaleConsumption.sale_transaction_date < end_utc,
                )
                .order_by(SaleConsumption.sale_transaction_date.desc())
            ).all()
        )

        ing_agg: dict[uuid.UUID, dict[str, object]] = {}
        menu_agg: dict[uuid.UUID, dict[str, object]] = {}
        batch_agg: dict[uuid.UUID, dict[str, object]] = {}

        for sc in consumptions:
            seen_menus_in_sale: set[uuid.UUID] = set()
            for ln in sc.lines:
                m_entry = menu_agg.setdefault(
                    ln.menu_product_id,
                    {
                        "name": ln.menu_name_snapshot,
                        "portions": 0,
                        "lines": 0,
                        "pending": 0,
                        "counted_items": set(),
                    },
                )
                counted_items = m_entry["counted_items"]
                assert isinstance(counted_items, set)
                if ln.sale_item_id not in counted_items:
                    counted_items.add(ln.sale_item_id)
                    m_entry["portions"] = int(m_entry["portions"]) + ln.menu_quantity_sold  # type: ignore[arg-type]
                seen_menus_in_sale.add(ln.menu_product_id)
                m_entry["lines"] = int(m_entry["lines"]) + 1  # type: ignore[arg-type]
                if ln.status == SaleConsumptionLineStatus.PENDING_INSUFFICIENT_STOCK.value:
                    m_entry["pending"] = int(m_entry["pending"]) + 1  # type: ignore[arg-type]

                if ln.ingredient_product_id is not None and ln.deducted_quantity_base > 0:
                    i_entry = ing_agg.setdefault(
                        ln.ingredient_product_id,
                        {
                            "name": ln.ingredient_name_snapshot or "Bahan",
                            "unit": ln.base_unit or "-",
                            "gross": 0,
                            "rev": 0,
                        },
                    )
                    i_entry["gross"] = int(i_entry["gross"]) + ln.deducted_quantity_base  # type: ignore[arg-type]
                    i_entry["rev"] = int(i_entry["rev"]) + ln.reversed_quantity_base  # type: ignore[arg-type]

                for al in ln.allocations:
                    net_al = al.allocated_quantity_base - al.reversed_quantity_base
                    if net_al <= 0:
                        continue
                    b_entry = batch_agg.setdefault(
                        al.batch_id,
                        {
                            "code": al.batch_code_snapshot,
                            "ing": ln.ingredient_name_snapshot or "Bahan",
                            "unit": ln.base_unit or "-",
                            "cnt": 0,
                            "qty": 0,
                        },
                    )
                    b_entry["cnt"] = int(b_entry["cnt"]) + 1  # type: ignore[arg-type]
                    b_entry["qty"] = int(b_entry["qty"]) + net_al  # type: ignore[arg-type]

        # 2. Waste summary for period
        waste_summary = self._waste_svc.build_summary_for_store(
            store_id=scoped_store,
            date_from=period_start,
            date_to=period_end,
        )

        # 3. Top stock variances from approved StockCountSessions in period
        approved_sessions = list(
            self._session.scalars(
                select(StockCountSession)
                .options(selectinload(StockCountSession.items))
                .where(
                    StockCountSession.store_id == scoped_store,
                    StockCountSession.status == StockCountStatus.APPROVED.value,
                    StockCountSession.count_date >= period_start,
                    StockCountSession.count_date <= period_end,
                )
                .order_by(StockCountSession.count_date.desc())
            ).all()
        )
        variance_rows: list[DashboardVarianceItemSummary] = []
        for sess in approved_sessions:
            for it in sess.items:
                if (
                    it.physical_closing_stock is not None
                    and it.variance_quantity is not None
                    and it.variance_quantity != 0
                ):
                    variance_rows.append(
                        DashboardVarianceItemSummary(
                            session_id=sess.id,
                            count_number=sess.count_number,
                            count_date=sess.count_date,
                            product_id=it.product_id,
                            product_name=it.product_name_snapshot,
                            batch_id=it.batch_id,
                            batch_code=it.batch_code_snapshot,
                            unit_snapshot=it.unit_snapshot,
                            theoretical_closing_stock=it.theoretical_closing_stock,
                            physical_closing_stock=it.physical_closing_stock,
                            variance_quantity=it.variance_quantity,
                            variance_reason=it.variance_reason,
                        )
                    )
        variance_rows.sort(key=lambda r: abs(r.variance_quantity), reverse=True)

        # 4. Incomplete / unconfigured recipes (live state regardless of period)
        recipe_ov: MenuRecipeOverviewResponse = self._recipe_svc.get_recipe_status_overview(actor)
        incomplete_recipes = [
            it for it in recipe_ov.items if it.recipe_status == "draft_incomplete"
        ]
        menus_without_recipe = [
            it
            for it in recipe_ov.items
            if it.catalog_type == "menu" and it.recipe_status == "recipe_not_configured"
        ]

        # 5. Live unresolved sales consumption backlog (all periods so nothing slips away)
        pending_sales_models = list(
            self._session.scalars(
                select(SaleConsumption)
                .options(selectinload(SaleConsumption.sale))
                .where(
                    SaleConsumption.store_id == scoped_store,
                    SaleConsumption.status.in_(
                        [
                            SaleConsumptionStatus.PENDING.value,
                            SaleConsumptionStatus.REQUIRES_REVIEW.value,
                        ]
                    ),
                )
                .order_by(SaleConsumption.sale_transaction_date.desc())
            ).all()
        )

        # Keep unused imports cleanly referenced or avoid unused imports
        _ = (SaleConsumptionAllocation, StockCountItem)

        return KitchenOperationalSummaryResponse(
            store_id=scoped_store,
            timezone=tz_name,
            currency="IDR",
            period_preset=preset,
            period_start=period_start,
            period_end=period_end,
            generated_at=datetime.now(UTC),
            consumed_ingredients=[
                DashboardConsumedIngredientItem(
                    ingredient_product_id=pid,
                    ingredient_name=str(v["name"]),
                    base_unit=str(v["unit"]),
                    gross_consumed_quantity=int(v["gross"]),  # type: ignore[arg-type]
                    reversed_quantity=int(v["rev"]),  # type: ignore[arg-type]
                    net_consumed_quantity=max(
                        0,
                        int(v["gross"]) - int(v["rev"]),  # type: ignore[arg-type]
                    ),
                )
                for pid, v in sorted(ing_agg.items(), key=lambda x: -int(x[1]["gross"]))  # type: ignore[arg-type]
            ],
            consumption_by_menu=[
                DashboardMenuConsumptionItem(
                    menu_product_id=mid,
                    menu_name=str(v["name"]),
                    portions_sold=int(v["portions"]),  # type: ignore[arg-type]
                    ingredient_lines_count=int(v["lines"]),  # type: ignore[arg-type]
                    pending_lines_count=int(v["pending"]),  # type: ignore[arg-type]
                )
                for mid, v in sorted(menu_agg.items(), key=lambda x: -int(x[1]["portions"]))  # type: ignore[arg-type]
            ],
            waste_summary=waste_summary,
            top_variance_items=variance_rows[:20],
            top_consumed_batches=[
                DashboardTopConsumedBatchItem(
                    batch_id=bid,
                    batch_code=str(v["code"]),
                    ingredient_name=str(v["ing"]),
                    base_unit=str(v["unit"]),
                    allocation_count=int(v["cnt"]),  # type: ignore[arg-type]
                    total_consumed_quantity=int(v["qty"]),  # type: ignore[arg-type]
                )
                for bid, v in sorted(batch_agg.items(), key=lambda x: -int(x[1]["qty"]))[:20]  # type: ignore[arg-type]
            ],
            incomplete_recipes_count=len(incomplete_recipes),
            menus_without_recipe_count=len(menus_without_recipe),
            incomplete_recipes=incomplete_recipes,
            menus_without_recipe=menus_without_recipe,
            pending_deduction_sales_count=sum(
                1 for s in pending_sales_models if s.status == SaleConsumptionStatus.PENDING.value
            ),
            requires_review_sales_count=sum(
                1
                for s in pending_sales_models
                if s.status == SaleConsumptionStatus.REQUIRES_REVIEW.value
            ),
            pending_sales=[
                DashboardPendingConsumptionSaleItem(
                    sale_id=s.sale_id,
                    transaction_number=s.sale.transaction_number if s.sale else None,
                    sale_transaction_date=ensure_utc(s.sale_transaction_date),
                    consumption_status=SaleConsumptionStatus(s.status),
                    pending_lines_count=s.pending_lines_count,
                    review_lines_count=s.review_lines_count,
                )
                for s in pending_sales_models[:25]
            ],
            data_disclaimer=(
                "Seluruh angka konsumsi, waste, dan opname bersumber langsung dari transaksi "
                "final, ledger pergerakan stok, serta sesi opname tercatat (tanpa prediksi AI)."
            ),
        )
