"""Phase 10 — Reproducible API Latency & SQL Query Count Benchmark (SQLite isolated).

Measures p50/p95 HTTP latency and SQL statement counts across core Kulakan operational
endpoints before and after the Phase 10 composite indexes (`0018`):
  - ix_stock_movements_store_type_created
  - ix_purchase_items_store_product_mapping
  - ix_inventory_batches_store_product_remaining
"""

from __future__ import annotations

import json
import statistics
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event, text

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.db.models import (
    Base,
    InventoryBatch,
    Product,
    Purchase,
    PurchaseItem,
    StockMovement,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.main import create_app

_PHASE10_INDEXES = (
    "ix_stock_movements_store_type_created",
    "ix_purchase_items_store_product_mapping",
    "ix_inventory_batches_store_product_remaining",
)


def _seed_dataset(db_manager: DatabaseManager) -> tuple[str, str]:
    pw = "BenchPass123!"
    email = "bench@phase10.kulakan.id"
    now = datetime.now(UTC)
    today = now.date()

    with db_manager.session_factory() as db:
        store = Store(name="Warung Benchmark Phase 10", status="active")
        db.add(store)
        db.flush()

        owner = User(
            store_id=store.id,
            full_name="Owner Bench",
            email=email,
            password_hash=hash_password(pw),
            role="store_owner",
            is_active=True,
            account_status="active",
        )
        sup = Supplier(
            store_id=store.id,
            supplier_code="SUP-BENCH",
            name="Pemasok Benchmark",
            normalized_name="pemasok benchmark",
            cooperation_status="active",
        )
        db.add_all([owner, sup])
        db.flush()

        products: list[Product] = []
        for idx in range(30):
            p = Product(
                store_id=store.id,
                name=f"Bahan Baku {idx + 1:02d}",
                normalized_name=f"bahan baku {idx + 1:02d}",
                category="Bahan",
                unit="gram",
                catalog_type="ingredient",
                sale_price=Decimal("0"),
                min_stock_threshold=1500,
                target_stock_level=4000,
                preferred_supplier_id=sup.id,
                status="active",
            )
            products.append(p)
        db.add_all(products)
        db.flush()

        # 120 inventory batches (4 per product) + 600 stock movements + 90 confirmed purchases
        for p_idx, p in enumerate(products):
            for b_idx in range(4):
                batch = InventoryBatch(
                    store_id=store.id,
                    product_id=p.id,
                    batch_code=f"BCH-{p_idx:02d}-{b_idx}",
                    source_type="store_owned",
                    origin_classification="verified_purchase",
                    product_name_snapshot=p.name,
                    unit_snapshot="gram",
                    received_at=now - timedelta(days=b_idx + 1),
                    initial_quantity=500,
                    remaining_quantity=300 if b_idx > 0 else 0,
                    unit_cost=Decimal("35.00"),
                    expiry_date=today + timedelta(days=(b_idx * 5) - 1),
                    expiration_status="known",
                    status="active" if b_idx > 0 else "depleted",
                )
                db.add(batch)
                db.flush()
                for m_idx in range(5):
                    db.add(
                        StockMovement(
                            store_id=store.id,
                            product_id=p.id,
                            batch_id=batch.id,
                            movement_type="stock_in" if m_idx == 0 else "recipe_consumption",
                            quantity_change=500 if m_idx == 0 else -50,
                            quantity_before=0 if m_idx == 0 else (500 - (m_idx - 1) * 50),
                            quantity_after=500 if m_idx == 0 else (500 - m_idx * 50),
                            unit_snapshot="gram",
                            reference_type="benchmark",
                            actor_id=owner.id,
                        )
                    )

        for pur_idx in range(90):
            pur = Purchase(
                store_id=store.id,
                supplier_id=sup.id,
                purchase_number=f"PUR-B-{pur_idx:03d}",
                transaction_date=today - timedelta(days=90 - pur_idx),
                status="confirmed",
                source_type="manual",
                inventory_posting_status="posted_to_inventory",
                confirmed_at=now - timedelta(days=90 - pur_idx),
            )
            db.add(pur)
            db.flush()
            prod = products[pur_idx % len(products)]
            db.add(
                PurchaseItem(
                    store_id=store.id,
                    purchase_id=pur.id,
                    product_id=prod.id,
                    line_number=1,
                    normalized_item_name=prod.normalized_name,
                    quantity=2,
                    unit="kg",
                    unit_price=Decimal(str(35000 + (pur_idx % 5) * 1500)),
                    subtotal=Decimal(str((35000 + (pur_idx % 5) * 1500) * 2)),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                )
            )
        db.commit()
    return email, pw


def _measure_endpoints(
    client: TestClient,
    engine: object,
    headers: dict[str, str],
    endpoints: list[str],
    runs: int = 15,
) -> dict[str, dict[str, float | int]]:
    query_counter = {"count": 0}

    def _before_cursor_execute(*_args: object) -> None:
        query_counter["count"] += 1

    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    results: dict[str, dict[str, float | int]] = {}
    try:
        for ep in endpoints:
            # Warmup 1 call
            assert client.get(ep, headers=headers).status_code == 200
            latencies_ms: list[float] = []
            sql_counts: list[int] = []
            for _ in range(runs):
                query_counter["count"] = 0
                t0 = time.perf_counter()
                r = client.get(ep, headers=headers)
                elapsed = (time.perf_counter() - t0) * 1000.0
                assert r.status_code == 200
                latencies_ms.append(elapsed)
                sql_counts.append(query_counter["count"])
            latencies_ms.sort()
            p50 = statistics.median(latencies_ms)
            p95 = latencies_ms[int(len(latencies_ms) * 0.95)]
            results[ep] = {
                "p50_ms": round(p50, 2),
                "p95_ms": round(p95, 2),
                "avg_ms": round(statistics.mean(latencies_ms), 2),
                "sql_queries_per_req": int(statistics.median(sql_counts)),
            }
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)
    return results


def main() -> None:
    tmp_db = Path(__file__).resolve().parent / "_phase10_bench.sqlite"
    if tmp_db.exists():
        tmp_db.unlink()

    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=f"sqlite:///{tmp_db.as_posix()}",
        secret_key="phase10-bench-signing-key-32bytes-minimum",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    email, pw = _seed_dataset(db_manager)
    app = create_app(settings=settings, db_manager=db_manager)

    endpoints = [
        "/api/v1/dashboard/overview",
        "/api/v1/dashboard/kitchen-summary",
        "/api/v1/dashboard/procurement-summary",
        "/api/v1/procurement/stock-snapshot",
        "/api/v1/procurement/recommendations",
        "/api/v1/inventory/batches",
        "/api/v1/whatsapp/ops/usage",
    ]

    with TestClient(app) as client:
        login = client.post("/api/v1/auth/login", json={"email": email, "password": pw})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # Measure WITH Phase 10 composite indexes
        with_idx = _measure_endpoints(client, db_manager.engine, headers, endpoints)

        # Drop the 3 Phase 10 indexes to measure baseline WITHOUT them
        with db_manager.engine.begin() as conn:
            for idx_name in _PHASE10_INDEXES:
                conn.execute(text(f"DROP INDEX IF EXISTS {idx_name}"))

        without_idx = _measure_endpoints(client, db_manager.engine, headers, endpoints)

    db_manager.dispose()
    if tmp_db.exists():
        tmp_db.unlink()

    print(
        json.dumps(
            {
                "dataset": {
                    "products": 30,
                    "batches": 120,
                    "movements": 600,
                    "confirmed_purchases": 90,
                },
                "baseline_without_phase10_indexes": without_idx,
                "optimized_with_phase10_indexes": with_idx,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
