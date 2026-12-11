"""End-to-end integration test verifying all 4 demo accounts & Supabase SQL seed output."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient

from app.core.config.settings import Settings, get_settings
from app.db.session import DatabaseManager
from app.main import create_app
from scripts.seed_demo_supabase import (
    DEMO_PARTNER_TOKEN,
    DEMO_PASSWORD,
    seed_demo_to_session,
)


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEMO_PASSWORD},
    )
    assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.integration
def test_demo_seed_4_accounts_full_operational_flows_and_sql(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "demo_seed_e2e.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", "")
    get_settings.cache_clear()

    backend_root = Path(__file__).resolve().parents[2]
    alembic_cfg = AlembicConfig(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", sqlite_url)
    alembic_command.upgrade(alembic_cfg, "head")

    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=sqlite_url,
        secret_key="demo-seed-verification-secret-key-with-entropy-32b",
    )
    db_manager = DatabaseManager(settings)
    try:
        with db_manager.session_factory() as db:
            first_run = seed_demo_to_session(db)
            second_run = seed_demo_to_session(db)
            assert first_run["inserted"] == first_run["total_records"]
            assert second_run["inserted"] == 0

        app = create_app(settings=settings, db_manager=db_manager)
        with TestClient(app) as client:
            owner_h = _login(client, "owner.demo@kulakan.id")
            admin_h = _login(client, "admin.demo@kulakan.id")
            kasir_h = _login(client, "kasir.demo@kulakan.id")
            supplier_h = _login(client, "supplier.demo@kulakan.id")

            # 1. Owner workspace: dashboard, daily priorities, staff management, partner token, BI
            dash_owner = client.get("/api/v1/dashboard/overview", headers=owner_h)
            assert dash_owner.status_code == 200, dash_owner.text

            prio = client.get("/api/v1/procurement/daily-priorities", headers=owner_h)
            assert prio.status_code == 200, prio.text
            prio_data = prio.json()
            assert len(prio_data["pakai_dulu"]) >= 1
            assert len(prio_data["beli_dulu"]) >= 1
            assert len(prio_data["harga_naik"]) >= 1

            staff = client.get("/api/v1/users", headers=owner_h)
            assert staff.status_code == 200, staff.text
            staff_emails = {u["email"] for u in staff.json()["items"]}
            expected_staff = {
                "owner.demo@kulakan.id",
                "admin.demo@kulakan.id",
                "kasir.demo@kulakan.id",
            }
            assert expected_staff <= staff_emails

            tok_resp = client.get("/api/v1/settings/partner-token", headers=owner_h)
            assert tok_resp.status_code == 200, tok_resp.text
            assert tok_resp.json()["partner_token"] == DEMO_PARTNER_TOKEN

            fin = client.get("/api/v1/financial/analytics", headers=owner_h)
            assert fin.status_code == 200, fin.text

            shl = client.get("/api/v1/procurement/shopping-lists", headers=owner_h)
            assert shl.status_code == 200, shl.text
            assert shl.json()["total"] >= 2

            opn = client.get("/api/v1/stock-counts", headers=owner_h)
            assert opn.status_code == 200, opn.text
            assert opn.json()["total"] >= 2

            wst = client.get("/api/v1/waste", headers=owner_h)
            assert wst.status_code == 200, wst.text
            assert wst.json()["total"] >= 4

            reps = client.get("/api/v1/financial/reports", headers=owner_h)
            assert reps.status_code == 200, reps.text
            assert reps.json()["total"] >= 2

            stls = client.get("/api/v1/financial/settlements", headers=owner_h)
            assert stls.status_code == 200, stls.text
            assert stls.json()["total"] >= 2

            # 2. Administrator workspace: admin-overview & inventory allowed; owner/gw blocked
            assert (
                client.get("/api/v1/dashboard/admin-overview", headers=admin_h).status_code == 200
            )
            assert client.get("/api/v1/dashboard/overview", headers=admin_h).status_code == 403
            batches = client.get("/api/v1/inventory/batches", headers=admin_h)
            assert batches.status_code == 200, batches.text
            assert batches.json()["total"] >= 15
            gw_admin = client.get("/api/v1/settings/payment-gateway", headers=admin_h)
            assert gw_admin.status_code == 403

            # 3. Kasir workspace: cashier-overview, active shift & sales; owner/gw/fin blocked
            assert (
                client.get("/api/v1/dashboard/cashier-overview", headers=kasir_h).status_code == 200
            )
            assert client.get("/api/v1/dashboard/overview", headers=kasir_h).status_code == 403
            shift_cur = client.get("/api/v1/shifts/current", headers=kasir_h)
            assert shift_cur.status_code == 200, shift_cur.text
            assert shift_cur.json()["shift_number"] == "SHF-DEMO-001"
            assert shift_cur.json()["status"] == "open"

            sales = client.get("/api/v1/pos/sales", headers=kasir_h)
            assert sales.status_code == 200, sales.text
            assert sales.json()["total"] >= 25
            gw_kasir = client.get("/api/v1/settings/payment-gateway", headers=kasir_h)
            assert gw_kasir.status_code == 403
            fin_kasir = client.get("/api/v1/financial/analytics", headers=kasir_h)
            assert fin_kasir.status_code == 403

            # 4. Supplier workspace: partner store list, portal summary, and shipments
            partners = client.get("/api/v1/suppliers/me/partners", headers=supplier_h)
            assert partners.status_code == 200, partners.text
            assert any(
                p["store_name"] == "Kedai Kulakan Malioboro (Demo)"
                for p in partners.json()["items"]
            )

            portal = client.get("/api/v1/suppliers/me/portal", headers=supplier_h)
            assert portal.status_code == 200, portal.text

            shipments = client.get("/api/v1/suppliers/me/shipments", headers=supplier_h)
            assert shipments.status_code == 200, shipments.text
            assert shipments.json()["total"] >= 5

        # 5. Verify emitted Supabase SQL file
        sql_file = backend_root / "scripts" / "seed_demo_supabase.sql"
        assert sql_file.exists()
        sql_content = sql_file.read_text(encoding="utf-8")
        assert "BEGIN;" in sql_content and "COMMIT;" in sql_content
        assert "ON CONFLICT DO NOTHING;" in sql_content
        assert "$argon2id$" in sql_content
        for email in (
            "owner.demo@kulakan.id",
            "admin.demo@kulakan.id",
            "kasir.demo@kulakan.id",
            "supplier.demo@kulakan.id",
        ):
            assert email in sql_content
    finally:
        db_manager.dispose()
        get_settings.cache_clear()
