r"""Multi-worker-safe scheduled CLI runner for Kulakan operational alerts (Phase 12 Step 5.4).

Intended to be executed via cron, Cloud Scheduler, systemd timer, or Kubernetes CronJob instead
of in-process background threads. Deduplication is enforced transactionally in PostgreSQL via
``uq_notifications_store_recipient_active_dedup``.

Usage (from ``backend/``):
    .\.venv\Scripts\python.exe -m scripts.run_alert_checks
    .\.venv\Scripts\python.exe -m scripts.run_alert_checks --store-id <STORE_UUID>
"""

import argparse
import json
import sys
import uuid
from datetime import date
from typing import Any

from app.core.config.settings import get_settings
from app.db.session import DatabaseManager
from app.modules.notifications.alert_engine import OperationalAlertEngine
from app.modules.notifications.repository import NotificationRepository


def main(argv: list[str] | None = None) -> int:
    """Execute idempotent operational alert evaluation across one or all active stores."""
    parser = argparse.ArgumentParser(
        description="Run idempotent expiry, critical stock, and reconciliation alert checks."
    )
    parser.add_argument(
        "--store-id",
        type=str,
        default=None,
        help="Optional store UUID to evaluate (defaults to all active stores).",
    )
    parser.add_argument(
        "--as-of-date",
        type=str,
        default=None,
        help="Optional ISO date (YYYY-MM-DD) override for deterministic scheduled runs.",
    )
    args = parser.parse_args(argv)

    target_store_id = uuid.UUID(args.store_id) if args.store_id else None
    as_of = date.fromisoformat(args.as_of_date) if args.as_of_date else None

    settings = get_settings()
    db_manager = DatabaseManager(settings)
    summaries: list[dict[str, Any]] = []
    try:
        with db_manager.session_factory() as session:
            repo = NotificationRepository(session)
            engine = OperationalAlertEngine(session)
            store_ids = (
                [target_store_id]
                if target_store_id is not None
                else [store.id for store in repo.list_active_stores()]
            )
            for sid in store_ids:
                res = engine.evaluate_store_alerts(sid, as_of_date=as_of, commit=True)
                summaries.append(res.model_dump(mode="json"))
    finally:
        db_manager.dispose()

    print(json.dumps({"evaluated_stores": len(summaries), "results": summaries}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
