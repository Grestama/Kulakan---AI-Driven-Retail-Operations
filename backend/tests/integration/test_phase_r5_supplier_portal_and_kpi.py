"""Phase R5.1 Integration Tests — Supplier Portal Shipments, Self-Dispute & Supplier KPIs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    AuditLog,
    Base,
    ConsignmentAgreement,
    InventoryBatch,
    Notification,
    Product,
    Purchase,
    PurchaseItem,
    Store,
    Supplier,
    SupplierProduct,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.midtrans.signature import (
    MidtransSignatureVerifier,
    compute_midtrans_signature,
)
from app.main import create_app
from app.modules.inventory.policy import get_business_today
from app.modules.products.validators import normalize_catalog_text

TEST_PASS = "PhaseR5StrongPass!2026"


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASS})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.integration
def test_phase_r5_supplier_portal_shipment_dispute_and_non_price_kpi(tmp_path: Path) -> None:
    db_file = (tmp_path / "phase_r5.db").as_posix()
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url=f"sqlite:///{db_file}",
        secret_key="phase-r5-supplier-portal-integration-secret-key-32bytes",
        midtrans_provider="mock",
        midtrans_merchant_id="M-R5-TEST",
    )
    db_mgr = DatabaseManager(settings)
    Base.metadata.create_all(db_mgr.engine)
    app = create_app(settings=settings, db_manager=db_mgr)
    app.state.payment_signature_verifier = MidtransSignatureVerifier(["r5-midtrans-sig-secret"])
    today = get_business_today("Asia/Jakarta")
    pw_hash = hash_password(TEST_PASS)

    with db_mgr.session_factory() as db:
        store_a = Store(name="Warung Kuliner R5", status="active", timezone="Asia/Jakarta")
        store_b = Store(name="Toko Lain R5", status="active", timezone="Asia/Jakarta")
        db.add_all([store_a, store_b])
        db.flush()

        owner_a = User(
            store_id=store_a.id,
            email="owner.r5@kulakan.id",
            full_name="Owner R5",
            password_hash=pw_hash,
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        sup_u1 = User(
            store_id=store_a.id,
            email="sup1.r5@kulakan.id",
            full_name="Supplier Satu R5",
            password_hash=pw_hash,
            role=UserRole.SUPPLIER.value,
            is_active=True,
        )
        sup_u2 = User(
            store_id=store_a.id,
            email="sup2.r5@kulakan.id",
            full_name="Supplier Dua R5",
            password_hash=pw_hash,
            role=UserRole.SUPPLIER.value,
            is_active=True,
        )
        db.add_all([owner_a, sup_u1, sup_u2])
        db.flush()

        sup1 = Supplier(
            store_id=store_a.id,
            user_id=sup_u1.id,
            supplier_code="SUP-R5-01",
            name="Pemasok Ayam R5",
            normalized_name="pemasok ayam r5",
            cooperation_status="active",
        )
        sup2 = Supplier(
            store_id=store_a.id,
            user_id=sup_u2.id,
            supplier_code="SUP-R5-02",
            name="Pemasok Bumbu R5",
            normalized_name="pemasok bumbu r5",
            cooperation_status="active",
        )
        db.add_all([sup1, sup2])
        db.flush()

        prod_ayam = Product(
            store_id=store_a.id,
            name="Ayam Fillet",
            normalized_name=normalize_catalog_text("Ayam Fillet"),
            category="Protein",
            catalog_type="ingredient",
            unit="kg",
            sale_price=Decimal("45000.00"),
            status="active",
        )
        prod_other = Product(
            store_id=store_a.id,
            name="Bumbu Rahasia",
            normalized_name=normalize_catalog_text("Bumbu Rahasia"),
            category="Bumbu",
            catalog_type="ingredient",
            unit="kg",
            sale_price=Decimal("30000.00"),
            status="active",
        )
        prod_store_b = Product(
            store_id=store_b.id,
            name="Produk Toko B",
            normalized_name="produk toko b",
            category="Umum",
            unit="pcs",
            sale_price=Decimal("10000.00"),
            status="active",
        )
        db.add_all([prod_ayam, prod_other, prod_store_b])
        db.flush()

        db.add_all(
            [
                SupplierProduct(
                    store_id=store_a.id,
                    supplier_id=sup1.id,
                    product_id=prod_ayam.id,
                    relationship_status="active",
                    created_by=owner_a.id,
                ),
                SupplierProduct(
                    store_id=store_a.id,
                    supplier_id=sup2.id,
                    product_id=prod_other.id,
                    relationship_status="active",
                    created_by=owner_a.id,
                ),
            ]
        )
        agr1 = ConsignmentAgreement(
            store_id=store_a.id,
            supplier_id=sup1.id,
            agreement_number="AGR-R5-001",
            terms_summary="Bagi hasil 80/20 - Pembayaran Mingguan",
            effective_from=today - timedelta(days=5),
            status="active",
            version=1,
            terms_data={
                "supplier_share_percentage": "80.00",
                "store_commission_percentage": "20.00",
                "payment_terms": "Mingguan (setiap Senin)",
            },
            created_by=owner_a.id,
            approved_by=owner_a.id,
            approved_at=datetime.now(UTC),
        )
        db.add(agr1)

        # Confirmed purchase from sup1 and sup2 so supplier comparison returns both rows
        for idx, (sup, unit_p) in enumerate(
            ((sup1, Decimal("40000.00")), (sup2, Decimal("42000.00"))),
            1,
        ):
            pur = Purchase(
                store_id=store_a.id,
                supplier_id=sup.id,
                purchase_number=f"PUR-R5-{idx}",
                status="confirmed",
                source_type="manual",
                transaction_date=today,
                confirmed_at=datetime.now(UTC),
                confirmed_by=owner_a.id,
                total_amount=unit_p * 5,
            )
            db.add(pur)
            db.flush()
            db.add(
                PurchaseItem(
                    store_id=store_a.id,
                    purchase_id=pur.id,
                    product_id=prod_ayam.id,
                    line_number=1,
                    normalized_item_name=prod_ayam.name,
                    quantity=5,
                    unit="kg",
                    unit_price=unit_p,
                    subtotal=unit_p * 5,
                    entry_source="manual",
                    mapping_status="mapped",
                )
            )
        db.commit()
        ids = {
            "store_a": store_a.id,
            "sup1": sup1.id,
            "agr1": agr1.id,
            "prod_ayam": prod_ayam.id,
            "prod_other": prod_other.id,
            "prod_store_b": prod_store_b.id,
        }

    try:
        with TestClient(app) as client:
            owner_h = _login(client, "owner.r5@kulakan.id")
            sup1_h = _login(client, "sup1.r5@kulakan.id")
            sup2_h = _login(client, "sup2.r5@kulakan.id")

            # 1. Supplier Web Portal Shipment Submission (POST /suppliers/me/shipments)
            # Owner cannot call supplier-only portal shipment endpoint
            assert (
                client.post(
                    "/api/v1/suppliers/me/shipments",
                    headers=owner_h,
                    json={
                        "items": [
                            {
                                "product_id": str(ids["prod_ayam"]),
                                "product_name": "Ayam Fillet",
                                "quantity": 10,
                                "unit": "kg",
                            }
                        ]
                    },
                ).status_code
                == 403
            )

            # Unlinked or cross-store product must be blocked
            for bad_pid in (ids["prod_other"], ids["prod_store_b"]):
                assert (
                    client.post(
                        "/api/v1/suppliers/me/shipments",
                        headers=sup1_h,
                        json={
                            "items": [
                                {
                                    "product_id": str(bad_pid),
                                    "product_name": "Forbidden",
                                    "quantity": 5,
                                    "unit": "kg",
                                }
                            ]
                        },
                    ).status_code
                    == 403
                )

            # Valid supplier submission creates awaiting_receipt shipment + Batch QR (no stock yet!)
            shp_resp = client.post(
                "/api/v1/suppliers/me/shipments",
                headers=sup1_h,
                json={
                    "agreement_id": str(ids["agr1"]),
                    "notes": "Dikirim via portal web R5",
                    "items": [
                        {
                            "product_id": str(ids["prod_ayam"]),
                            "product_name": "Ayam Fillet",
                            "quantity": 10,
                            "unit": "kg",
                        }
                    ],
                },
            )
            assert shp_resp.status_code == 201, shp_resp.text
            shp = shp_resp.json()
            assert shp["status"] == "awaiting_receipt"
            assert shp["source_channel"] == "manual"
            assert shp["batch_qr_payload"].startswith("KULAKAN:BATCH:V1:")
            assert shp["batch_qr_png_data_uri"].startswith("data:image/png;base64,")
            shp_item_id = shp["items"][0]["id"]

            # Inventory remains 0 before UMKM physical acceptance!
            with db_mgr.session_factory() as db:
                assert len(db.scalars(select(InventoryBatch)).all()) == 0
                notifs = db.scalars(
                    select(Notification).where(
                        Notification.related_entity_type == "consignment_shipment",
                        Notification.related_entity_id == uuid.UUID(shp["id"]),
                    )
                ).all()
                assert len(notifs) == 1

            # UMKM accepts partially (8 accepted, 2 damaged -> Batch 8 kg created)
            acc_resp = client.post(
                f"/api/v1/consignment/shipments/{shp['id']}/accept",
                headers=owner_h,
                json={
                    "items": [
                        {
                            "shipment_item_id": shp_item_id,
                            "accepted_quantity": 8,
                            "damaged_quantity": 2,
                            "rejected_quantity": 0,
                            "expiration_status": "known",
                            "expiration_date": (today + timedelta(days=5)).isoformat(),
                        }
                    ]
                },
            )
            assert acc_resp.status_code == 200, acc_resp.text
            assert acc_resp.json()["status"] == "received_partial"

            # 2. Non-price Supplier KPIs populated dynamically for sup1, 'unknown' for sup2
            cmp_resp = client.get(
                f"/api/v1/procurement/supplier-comparison/{ids['prod_ayam']}",
                headers=owner_h,
            )
            assert cmp_resp.status_code == 200, cmp_resp.text
            suppliers_cmp = cmp_resp.json()["suppliers"]
            row_s1 = next(r for r in suppliers_cmp if r["supplier_id"] == str(ids["sup1"]))
            row_s2 = next(r for r in suppliers_cmp if r["supplier_id"] != str(ids["sup1"]))
            assert row_s1["delivery_reliability"].startswith("100.0%")
            assert "8/10 unit" in row_s1["quality_rating"]
            assert row_s1["payment_terms"] == "Mingguan (setiap Senin)"
            assert row_s2["delivery_reliability"] == "unknown"
            assert row_s2["quality_rating"] == "unknown"
            assert row_s2["payment_terms"] == "unknown"

            # 3. Record paid consignment sale -> approve report -> supplier disputes settlement
            cart = client.post(
                "/api/v1/pos/carts",
                headers=owner_h,
                json={"items": [{"product_id": str(ids["prod_ayam"]), "quantity": 2}]},
            )
            assert cart.status_code == 201, cart.text
            sale_id = cart.json()["id"]
            prep_r = client.post(f"/api/v1/pos/carts/{sale_id}/prepare-checkout", headers=owner_h)
            assert prep_r.status_code == 200
            assert (
                client.post(
                    f"/api/v1/pos/carts/{sale_id}/confirm",
                    headers=owner_h,
                    json={
                        "idempotency_key": f"r5-conf-{sale_id}",
                        "expected_grand_total": "90000.00",
                    },
                ).status_code
                == 200
            )
            qris = client.post(
                "/api/v1/payments/qris",
                headers=owner_h,
                json={"sale_id": sale_id, "idempotency_key": f"r5-qris-{sale_id}"},
            )
            assert qris.status_code == 201, qris.text
            attempt = qris.json()["active_attempt"]
            assert attempt is not None
            gw_order_id = attempt["gateway_order_id"]
            gw_tx_id = attempt["gateway_transaction_id"]
            sig = compute_midtrans_signature(
                order_id=gw_order_id,
                status_code="200",
                gross_amount="90000.00",
                signature_secret_key="r5-midtrans-sig-secret",
            )
            wh = client.post(
                "/api/v1/payments/webhooks/midtrans",
                json={
                    "order_id": gw_order_id,
                    "transaction_id": gw_tx_id,
                    "merchant_id": "M-R5-TEST",
                    "payment_type": "qris",
                    "acquirer": "gopay",
                    "gross_amount": "90000.00",
                    "currency": "IDR",
                    "transaction_status": "settlement",
                    "fraud_status": "accept",
                    "status_code": "200",
                    "status_message": "midtrans payment notification",
                    "transaction_time": f"{today.isoformat()} 14:00:00",
                    "settlement_time": f"{today.isoformat()} 14:01:00",
                    "signature_key": sig,
                },
            )
            assert wh.status_code == 200, wh.text
            assert wh.json()["payment_status"] == "paid"

            rep = client.post(
                "/api/v1/financial/reports",
                headers=owner_h,
                json={
                    "report_type": "daily",
                    "period_start": today.isoformat(),
                    "period_end": today.isoformat(),
                },
            )
            assert rep.status_code == 201, rep.text
            rep_id = rep.json()["id"]
            st_id = rep.json()["settlement_statements"][0]["id"]

            # Draft statement cannot be disputed before approval
            assert (
                client.post(
                    f"/api/v1/suppliers/me/settlements/{st_id}/dispute",
                    headers=sup1_h,
                    json={"reason": "Mencoba dispute saat masih draft"},
                ).status_code
                in {409, 422}
            )

            sub_r = client.post(
                f"/api/v1/financial/reports/{rep_id}/submit",
                headers=owner_h,
            )
            assert sub_r.status_code == 200, sub_r.text

            app_r = client.post(
                f"/api/v1/financial/reports/{rep_id}/approve",
                headers=owner_h,
                json={},
            )
            assert app_r.status_code == 200, app_r.text

            # Other supplier cannot access/dispute sup1 statement
            assert (
                client.post(
                    f"/api/v1/suppliers/me/settlements/{st_id}/dispute",
                    headers=sup2_h,
                    json={"reason": "Sanggahan lintas supplier"},
                ).status_code
                == 404
            )

            # Owner of statement (sup1) disputes ready_for_settlement successfully
            disp = client.post(
                f"/api/v1/suppliers/me/settlements/{st_id}/dispute",
                headers=sup1_h,
                json={"reason": "Selisih 1 kg antara bukti terima dan rekap penjualan."},
            )
            assert disp.status_code == 200, disp.text
            assert disp.json()["status"] == "disputed"

            with db_mgr.session_factory() as db:
                audit_disp = db.scalars(
                    select(AuditLog).where(
                        AuditLog.action == "supplier_settlement.disputed_by_supplier",
                        AuditLog.entity_id == uuid.UUID(st_id),
                    )
                ).all()
                assert len(audit_disp) == 1
    finally:
        db_mgr.dispose()
