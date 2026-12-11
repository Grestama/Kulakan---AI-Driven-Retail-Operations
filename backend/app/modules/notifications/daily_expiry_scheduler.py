"""Additional Requirement — Single Lightweight Daily Expiry Monitoring Scheduler.

Integrates directly with FastAPI lifespan and reuses EXISTING OperationalAlertEngine
(no duplicate scheduler, no duplicate notification engine).

Guarantees:
1. Evaluates expiry status against actual system/store business date.
2. Separates confirmed, estimated, and missing expiry batches cleanly.
3. Never treats estimated expiry as verified fact.
4. Idempotent across repeated executions (zero duplicate notifications).
5. Synced with the manual "Periksa Peringatan" button (`POST /api/v1/notifications/evaluate`).
6. If the background scheduler encounters an error, manual evaluation remains fully operational.
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select

from app.core.logging.logger import get_logger
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.store import Store
from app.db.session import DatabaseManager
from app.modules.notifications.alert_engine import OperationalAlertEngine

logger = get_logger("app.modules.notifications.daily_expiry_scheduler")

DEFAULT_DAILY_EXPIRY_INTERVAL_SECONDS = 24 * 60 * 60  # 24 hours


class DailyExpirySchedulerStatusResponse(BaseModel):
    """Health & audit status of the single Daily Expiry Monitoring scheduler."""

    scheduler_name: str = "kulakan_daily_expiry_monitoring"
    running: bool
    enabled: bool
    interval_seconds: int
    last_run_at: datetime | None = None
    last_run_status: str = "never_run"  # never_run | ok | partial_error | error
    last_run_stores_evaluated: int = 0
    last_run_alerts_created: int = 0
    last_run_alerts_deduplicated: int = 0
    last_run_alerts_resolved: int = 0
    last_run_confirmed_batches_checked: int = 0
    last_run_estimated_batches_checked: int = 0
    last_run_missing_expiry_batches: int = 0
    last_error: str | None = None
    total_runs: int = 0
    manual_fallback_endpoint: str = "/api/v1/notifications/evaluate"
    manual_fallback_note: str = (
        "Jika scheduler otomatis gagal atau Anda ingin memeriksa segera, "
        "gunakan tombol 'Periksa Peringatan' (POST /api/v1/notifications/evaluate)."
    )


class DailyExpiryMonitoringScheduler:
    """Single daily expiry sweep scheduler integrated with FastAPI lifespan."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        *,
        enabled: bool = True,
        interval_seconds: int = DEFAULT_DAILY_EXPIRY_INTERVAL_SECONDS,
    ) -> None:
        self._db_manager = db_manager
        self._enabled = enabled
        self._interval_seconds = max(60, int(interval_seconds))
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        self._last_run_at: datetime | None = None
        self._last_run_status: str = "never_run"
        self._last_run_summary: dict[str, int] = {}
        self._last_error: str | None = None
        self._total_runs: int = 0

    def get_status(self) -> DailyExpirySchedulerStatusResponse:
        return DailyExpirySchedulerStatusResponse(
            running=self._task is not None and not self._task.done(),
            enabled=self._enabled,
            interval_seconds=self._interval_seconds,
            last_run_at=self._last_run_at,
            last_run_status=self._last_run_status,
            last_run_stores_evaluated=self._last_run_summary.get("stores_evaluated", 0),
            last_run_alerts_created=self._last_run_summary.get("created", 0),
            last_run_alerts_deduplicated=self._last_run_summary.get("deduplicated", 0),
            last_run_alerts_resolved=self._last_run_summary.get("resolved", 0),
            last_run_confirmed_batches_checked=self._last_run_summary.get("confirmed_batches", 0),
            last_run_estimated_batches_checked=self._last_run_summary.get("estimated_batches", 0),
            last_run_missing_expiry_batches=self._last_run_summary.get("missing_expiry_batches", 0),
            last_error=self._last_error,
            total_runs=self._total_runs,
        )

    def run_once(self, *, as_of_date: date | None = None) -> dict[str, Any]:
        """Run one idempotent expiry monitoring sweep across all stores synchronously."""
        now = datetime.now(UTC)
        summary = {
            "stores_evaluated": 0,
            "created": 0,
            "deduplicated": 0,
            "resolved": 0,
            "confirmed_batches": 0,
            "estimated_batches": 0,
            "missing_expiry_batches": 0,
        }
        store_errors: list[str] = []

        try:
            with self._db_manager.session_factory() as db:
                stores = list(db.scalars(select(Store)).all())
                engine = OperationalAlertEngine(db)
                for store in stores:
                    try:
                        # Count provenance separation explicitly (confirmed vs estimated vs missing)
                        active_batches = list(
                            db.scalars(
                                select(InventoryBatch).where(
                                    InventoryBatch.store_id == store.id,
                                    InventoryBatch.remaining_quantity > 0,
                                )
                            ).all()
                        )
                        for b in active_batches:
                            if b.expiration_status == "not_applicable":
                                continue
                            if (
                                b.expiry_date is None
                                or b.expiration_status == "unknown_needs_inspection"
                            ):
                                summary["missing_expiry_batches"] += 1
                            elif getattr(
                                b, "expiry_source", None
                            ) == "default_shelf_life_estimated" and not bool(
                                getattr(b, "expiry_confirmed", False)
                            ):
                                summary["estimated_batches"] += 1
                            else:
                                summary["confirmed_batches"] += 1

                        stats = engine.evaluate_expiry_alerts(
                            store.id,
                            as_of_date=as_of_date,
                            store=store,
                        )
                        summary["stores_evaluated"] += 1
                        summary["created"] += stats.created
                        summary["deduplicated"] += stats.deduplicated
                        summary["resolved"] += stats.resolved
                    except Exception as exc:
                        logger.warning(
                            "Daily expiry sweep failed for store %s: %s",
                            store.id,
                            exc,
                        )
                        store_errors.append(f"{store.id}: {exc}")
                db.commit()
        except Exception as exc:
            self._last_run_at = now
            self._last_run_status = "error"
            self._last_error = str(exc)[:500]
            self._total_runs += 1
            logger.error("Daily expiry monitoring sweep failed: %s", exc)
            return {"status": "error", "error": self._last_error, **summary}

        self._last_run_at = now
        self._last_run_summary = summary
        self._total_runs += 1
        if store_errors:
            self._last_run_status = "partial_error"
            self._last_error = "; ".join(store_errors)[:500]
        else:
            self._last_run_status = "ok"
            self._last_error = None

        return {"status": self._last_run_status, **summary}

    async def _loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                await asyncio.to_thread(self.run_once)
            except Exception as exc:
                self._last_run_status = "error"
                self._last_error = str(exc)[:500]
                logger.error("Unexpected error in daily expiry monitoring loop: %s", exc)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self._interval_seconds,
                )
            except TimeoutError:
                continue

    def start(self) -> None:
        if not self._enabled:
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._loop(), name="kulakan-daily-expiry-monitoring")
        logger.info(
            "Started Daily Expiry Monitoring scheduler (interval=%ss)",
            self._interval_seconds,
        )

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
