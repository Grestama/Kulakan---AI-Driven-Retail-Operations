"""Phase 7 Procurement Dashboard Summary aggregator."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.procurement import ShoppingList
from app.modules.procurement.capacity_service import ProcurementCapacityAndReadinessService
from app.modules.procurement.price_intelligence_service import PriceIntelligenceService
from app.modules.procurement.restock_service import SmartRestockService
from app.modules.procurement.schemas import (
    PriceAlertStatus,
    ProcurementDashboardSummaryResponse,
)
from app.modules.procurement.stock_snapshot import ProcurementStockSnapshotService


class ProcurementDashboardService:
    """Aggregates restock alerts, price alerts, shopping lists, and forecasting readiness."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._snapshot = ProcurementStockSnapshotService(session)
        self._restock = SmartRestockService(session)
        self._prices = PriceIntelligenceService(session)
        self._capacity = ProcurementCapacityAndReadinessService(session)

    def get_summary(self, store_id: uuid.UUID) -> ProcurementDashboardSummaryResponse:
        now = datetime.now(UTC)
        recs = self._restock.get_recommendations(store_id, only_needed=True)
        states = self._snapshot.compute_states(store_id, as_of=now)
        expired_product_count = sum(1 for s in states if s.expired_stock > 0)

        alerts = self._prices.list_price_alerts(
            store_id,
            status=PriceAlertStatus.OPEN,
            limit=5,
        )
        active_list_count = int(
            self._session.scalar(
                select(func.count(ShoppingList.id)).where(
                    ShoppingList.store_id == store_id,
                    ShoppingList.status.in_(
                        ("draft", "ready_for_review", "approved", "partially_purchased")
                    ),
                )
            )
            or 0
        )
        readiness = self._capacity.get_forecasting_readiness(store_id)

        return ProcurementDashboardSummaryResponse(
            store_id=store_id,
            generated_at=now,
            below_min_stock_count=recs.needs_restock_count,
            expired_stock_product_count=expired_product_count,
            open_price_alert_count=alerts.open_count,
            active_shopping_list_count=active_list_count,
            estimated_restock_cost=recs.estimated_total_procurement_cost,
            top_restock_items=recs.items[:5],
            recent_price_alerts=alerts.items[:5],
            forecasting_readiness=readiness,
        )
