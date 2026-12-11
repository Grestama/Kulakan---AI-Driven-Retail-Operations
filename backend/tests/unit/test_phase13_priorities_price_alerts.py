"""Phase 13 tests: Prioritas Hari Ini, Expiry-Aware Beli Dulu, Price Alerts & wa.me."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config.settings import Settings, get_settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.base import Base
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.product import Product
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.db.session import DatabaseManager
from app.main import create_app
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, to_business_date


def _login(client: TestClient, email: str, password: str = "Phase13Pass!123") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.unit
def test_phase13_priorities_expiry_aware_restock_same_supplier_price_alerts_and_wa_share(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "phase13.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_DIRECT_URL", db_url)
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=db_url,
        database_direct_url=db_url,
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(bind=db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    now = datetime.now(UTC)
    today = to_business_date(now, DEFAULT_BUSINESS_TIMEZONE)
    tomorrow = today + timedelta(days=1)

    with db_manager.session_factory() as db:
        store_a = Store(
            name="Warung Soto Kulakan",
            status="active",
            expiry_warning_days=5,
            expiry_usable_until_policy="inclusive_expiry_date",
        )
        store_b = Store(name="Warung Lain", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        owner_a = User(
            store_id=store_a.id,
            email="owner.a@phase13.kulakan.id",
            full_name="Pemilik A",
            password_hash=hash_password("Phase13Pass!123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        owner_b = User(
            store_id=store_b.id,
            email="owner.b@phase13.kulakan.id",
            full_name="Pemilik B",
            password_hash=hash_password("Phase13Pass!123"),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        sup_a = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-A",
            name="Pemasok Ayam A",
            normalized_name="pemasok ayam a",
            cooperation_status="active",
        )
        sup_b = Supplier(
            store_id=store_a.id,
            supplier_code="SUP-B",
            name="Pemasok Ayam B",
            normalized_name="pemasok ayam b",
            cooperation_status="active",
        )
        db.add_all([owner_a, owner_b, sup_a, sup_b])
        db.flush()

        ayam = Product(
            store_id=store_a.id,
            name="Ayam Kampung",
            normalized_name="ayam kampung",
            category="Protein",
            catalog_type="ingredient",
            unit="gram",
            sale_price=Decimal("0.00"),
            min_stock_threshold=3000,
            target_stock_level=5000,
            preferred_supplier_id=sup_a.id,
            default_purchase_unit="kg",
            status="active",
        )
        bumbu = Product(
            store_id=store_a.id,
            name="Bumbu Rahasia",
            normalized_name="bumbu rahasia",
            category="Bumbu",
            catalog_type="ingredient",
            unit="gram",
            sale_price=Decimal("0.00"),
            min_stock_threshold=None,
            target_stock_level=None,
            status="active",
        )
        gula = Product(
            store_id=store_a.id,
            name="Gula Pasir",
            normalized_name="gula pasir",
            category="Bahan Kering",
            catalog_type="ingredient",
            unit="gram",
            sale_price=Decimal("0.00"),
            min_stock_threshold=1000,
            target_stock_level=3000,
            status="active",
        )
        db.add_all([ayam, bumbu, gula])
        db.flush()

        # Batches covering all Pakai Dulu & Beli Dulu scenarios:
        # 1. Expired batch (excluded from normal use & tomorrow usable stock)
        b_exp = InventoryBatch(
            store_id=store_a.id,
            product_id=ayam.id,
            supplier_id=sup_a.id,
            batch_code="AYM-EXPIRED",
            source_type="store_owned",
            origin_classification="verified_purchase",
            product_name_snapshot="Ayam Kampung",
            unit_snapshot="gram",
            received_at=now - timedelta(days=5),
            initial_quantity=2000,
            remaining_quantity=2000,
            unit_cost=Decimal("40.00"),
            expiry_date=today - timedelta(days=1),
            expiration_status="known",
            expiry_source="manual",
            expiry_confirmed=True,
            status="active",
        )
        # 2. Confirmed urgent batch expiring TODAY (usable today, NOT usable tomorrow!)
        b_today = InventoryBatch(
            store_id=store_a.id,
            product_id=ayam.id,
            supplier_id=sup_a.id,
            batch_code="AYM-TODAY",
            source_type="store_owned",
            origin_classification="verified_purchase",
            product_name_snapshot="Ayam Kampung",
            unit_snapshot="gram",
            received_at=now - timedelta(days=2),
            initial_quantity=2500,
            remaining_quantity=2500,
            unit_cost=Decimal("42.00"),
            expiry_date=today,
            expiration_status="known",
            expiry_source="manual",
            expiry_confirmed=True,
            status="active",
        )
        # 3. Estimated batch expiring in 2 days (usable tomorrow, flagged unconfirmed estimate!)
        b_est = InventoryBatch(
            store_id=store_a.id,
            product_id=ayam.id,
            supplier_id=sup_a.id,
            batch_code="AYM-EST",
            source_type="store_owned",
            origin_classification="verified_purchase",
            product_name_snapshot="Ayam Kampung",
            unit_snapshot="gram",
            received_at=now - timedelta(days=1),
            initial_quantity=1000,
            remaining_quantity=1000,
            unit_cost=Decimal("45.00"),
            expiry_date=today + timedelta(days=2),
            expiration_status="known",
            expiry_source="default_shelf_life_estimated",
            expiry_confirmed=False,
            status="active",
        )
        # 4. Unknown expiry batch on Bumbu (unconfigured min/target)
        b_unk = InventoryBatch(
            store_id=store_a.id,
            product_id=bumbu.id,
            batch_code="BMB-UNK",
            source_type="store_owned",
            origin_classification="manual_intake",
            product_name_snapshot="Bumbu Rahasia",
            unit_snapshot="gram",
            received_at=now,
            initial_quantity=500,
            remaining_quantity=500,
            expiry_date=None,
            expiration_status="unknown_needs_inspection",
            expiry_source="none",
            expiry_confirmed=False,
            requires_expiry_inspection=True,
            status="pending_inspection",
        )
        db.add_all([b_exp, b_today, b_est, b_unk])

        # Purchases:
        # - Ayam: 2 confirmed purchases from sup_a (40k -> 46k/kg = +15% same-supplier!)
        # - Gula: 1 confirmed purchase from sup_a (Rp 15.000/kg) and 1 from sup_b (Rp 20.000/kg) ->
        #         CROSS-SUPPLIER ONLY -> MUST NOT trigger a price increase alert!
        # - Draft purchase for Ayam (Rp 99.000/kg) -> MUST BE IGNORED!
        p_a1 = Purchase(
            store_id=store_a.id,
            supplier_id=sup_a.id,
            purchase_number="PO-A1",
            transaction_date=today - timedelta(days=5),
            status="confirmed",
            source_type="manual",
            inventory_posting_status="posted_to_inventory",
            confirmed_at=now - timedelta(days=5),
        )
        p_a2 = Purchase(
            store_id=store_a.id,
            supplier_id=sup_a.id,
            purchase_number="PO-A2",
            transaction_date=today - timedelta(days=1),
            status="confirmed",
            source_type="manual",
            inventory_posting_status="posted_to_inventory",
            confirmed_at=now - timedelta(days=1),
        )
        p_g1 = Purchase(
            store_id=store_a.id,
            supplier_id=sup_a.id,
            purchase_number="PO-G1",
            transaction_date=today - timedelta(days=4),
            status="confirmed",
            source_type="manual",
            inventory_posting_status="posted_to_inventory",
            confirmed_at=now - timedelta(days=4),
        )
        p_g2 = Purchase(
            store_id=store_a.id,
            supplier_id=sup_b.id,
            purchase_number="PO-G2",
            transaction_date=today - timedelta(days=1),
            status="confirmed",
            source_type="manual",
            inventory_posting_status="posted_to_inventory",
            confirmed_at=now - timedelta(days=1),
        )
        p_draft = Purchase(
            store_id=store_a.id,
            supplier_id=sup_a.id,
            purchase_number="PO-DRAFT",
            transaction_date=today,
            status="draft",
            source_type="manual",
            inventory_posting_status="not_posted",
        )
        db.add_all([p_a1, p_a2, p_g1, p_g2, p_draft])
        db.flush()

        db.add_all(
            [
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=p_a1.id,
                    product_id=ayam.id,
                    line_number=1,
                    normalized_item_name="ayam kampung",
                    quantity=2,
                    unit="kg",
                    unit_price=Decimal("40000.00"),
                    subtotal=Decimal("80000.00"),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                ),
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=p_a2.id,
                    product_id=ayam.id,
                    line_number=1,
                    normalized_item_name="ayam kampung",
                    quantity=1000,
                    unit="gram",  # Unit conversion test: 46/g = 46000/kg!
                    unit_price=Decimal("46.00"),
                    subtotal=Decimal("46000.00"),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                ),
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=p_g1.id,
                    product_id=gula.id,
                    line_number=1,
                    normalized_item_name="gula pasir",
                    quantity=2,
                    unit="kg",
                    unit_price=Decimal("15000.00"),
                    subtotal=Decimal("30000.00"),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                ),
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=p_g2.id,
                    product_id=gula.id,
                    line_number=1,
                    normalized_item_name="gula pasir",
                    quantity=2,
                    unit="kg",
                    unit_price=Decimal("20000.00"),
                    subtotal=Decimal("40000.00"),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                ),
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=p_draft.id,
                    product_id=ayam.id,
                    line_number=1,
                    normalized_item_name="ayam kampung",
                    quantity=5,
                    unit="kg",
                    unit_price=Decimal("99000.00"),
                    subtotal=Decimal("495000.00"),
                    mapping_status="mapped",
                    expiration_status="not_applicable",
                ),
            ]
        )
        db.commit()
        ayam_id = ayam.id
        gula_id = gula.id

    with TestClient(app) as client:
        h_a = _login(client, "owner.a@phase13.kulakan.id")
        h_b = _login(client, "owner.b@phase13.kulakan.id")

        # 1. Price alert evaluation: STRICTLY same_supplier ONLY (Ayam +15%, Gula = 0 alerts!)
        eval_resp = client.post("/api/v1/procurement/price-alerts/evaluate", headers=h_a)
        assert eval_resp.status_code == 200, eval_resp.text
        alerts = eval_resp.json()["items"]
        assert len(alerts) == 1
        ayam_alert = alerts[0]
        assert ayam_alert["product_id"] == str(ayam_id)
        assert ayam_alert["comparison_scope"] == "same_supplier"
        assert Decimal(ayam_alert["change_percentage"]) == Decimal("15.00")

        # Gula price history shows insufficient_comparison_data=True (no 2 notes from same supplier)
        gula_hist = client.get(f"/api/v1/procurement/price-history/{gula_id}", headers=h_a)
        assert gula_hist.status_code == 200
        assert gula_hist.json()["insufficient_comparison_data"] is True

        # Cross-supplier comparison remains available read-only on /supplier-comparison
        gula_cmp = client.get(f"/api/v1/procurement/supplier-comparison/{gula_id}", headers=h_a)
        assert gula_cmp.status_code == 200
        assert len(gula_cmp.json()["suppliers"]) == 2

        # 2. Jejak Nota for Price Alert (traces previous & current purchases + tenant isolation)
        pa_trace = client.get(f"/api/v1/traceability/price-alerts/{ayam_alert['id']}", headers=h_a)
        assert pa_trace.status_code == 200, pa_trace.text
        assert (
            pa_trace.json()["price_comparison"]["previous_purchase"]["purchase_number"] == "PO-A1"
        )
        assert pa_trace.json()["purchase"]["purchase_number"] == "PO-A2"
        assert (
            client.get(
                f"/api/v1/traceability/price-alerts/{ayam_alert['id']}", headers=h_b
            ).status_code
            == 403
        )

        # 3. Prioritas Hari Ini (Pakai Dulu + Expiry-Aware Beli Dulu for tomorrow + Harga Naik)
        prio_resp = client.get("/api/v1/procurement/daily-priorities", headers=h_a)
        assert prio_resp.status_code == 200, prio_resp.text
        prio = prio_resp.json()
        assert prio["target_date"] == tomorrow.isoformat()

        pakai = prio["pakai_dulu"]
        assert [p["batch_code"] for p in pakai] == [
            "AYM-EXPIRED",
            "AYM-TODAY",
            "AYM-EST",
            "BMB-UNK",
        ]
        assert pakai[0]["is_usable_normally"] is False  # Expired NEVER recommended for normal use!
        assert pakai[1]["expiry_status_label"] == "confirmed_urgent"
        assert pakai[2]["expiry_status_label"] == "estimated_near"
        assert pakai[3]["expiry_status_label"] == "unknown_expiry"

        # Beli Dulu: for tomorrow, AYM-EXPIRED and AYM-TODAY (expires today) are EXCLUDED!
        # Only AYM-EST (1000g) is usable tomorrow -> target 5000g - 1000g = 4000g = 4 kg!
        beli_ayam = next(b for b in prio["beli_dulu"] if b["product_id"] == str(ayam_id))
        assert beli_ayam["usable_stock_for_target_date"] == 1000
        assert beli_ayam["recommended_base_quantity"] == 4000
        assert Decimal(beli_ayam["recommended_purchase_quantity"]) == Decimal("4")
        assert beli_ayam["has_unverified_expiry_uncertainty"] is True

        # Unconfigured product (Bumbu) flagged for threshold config instead of guessing demand
        assert prio["unconfigured_threshold_products_count"] == 1
        assert len(prio["harga_naik"]) == 1

        # 4. Deterministic Daily Summary Template (zero LLM)
        sum_resp = client.get("/api/v1/procurement/daily-summary", headers=h_a)
        assert sum_resp.status_code == 200, sum_resp.text
        assert sum_resp.json()["generated_by"] == "deterministic_template_engine"
        assert "PAKAI DULU" in sum_resp.json()["summary_text"]
        assert "BELI DULU" in sum_resp.json()["summary_text"]
        assert "HARGA NAIK" in sum_resp.json()["summary_text"]

        # 5. Manual wa.me shopping list share (with missing price + empty list guard)
        sl_empty = client.post(
            "/api/v1/procurement/shopping-lists",
            headers=h_a,
            json={"title": "Kosong", "items": []},
        )
        assert sl_empty.status_code == 201
        empty_share = client.get(
            f"/api/v1/procurement/shopping-lists/{sl_empty.json()['id']}/whatsapp-share",
            headers=h_a,
        )
        assert empty_share.status_code == 422

        sl_mix = client.post(
            "/api/v1/procurement/shopping-lists",
            headers=h_a,
            json={
                "title": "Belanja Besok Pagi",
                "planned_for_date": tomorrow.isoformat(),
                "items": [
                    {
                        "item_name": "Ayam Kampung",
                        "planned_quantity": "4",
                        "unit": "kg",
                        "estimated_unit_price": "46000.00",
                    },
                    {
                        "item_name": "Daun Salam",
                        "planned_quantity": "2",
                        "unit": "ikat",
                        "estimated_unit_price": None,
                    },
                ],
            },
        )
        assert sl_mix.status_code == 201, sl_mix.text
        share = client.get(
            f"/api/v1/procurement/shopping-lists/{sl_mix.json()['id']}/whatsapp-share",
            headers=h_a,
            params={"phone": "0812-3456-7890"},
        )
        assert share.status_code == 200, share.text
        sj = share.json()
        assert sj["whatsapp_url"].startswith("https://wa.me/6281234567890?text=")
        assert sj["auto_sent"] is False
        assert sj["uses_whatsapp_api"] is False
        assert sj["has_missing_prices"] is True
        assert "total estimasi tidak ditampilkan" in sj["message_text"]

    db_manager.dispose()
