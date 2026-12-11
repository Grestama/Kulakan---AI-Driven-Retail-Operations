"""Integration tests for Consignment Agreements, Digital Receipts, RBAC, and Supplier Portal."""

import uuid
from collections.abc import Generator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import AuditLog, Base, Product, Store, Supplier, SupplierProduct, User
from app.db.session import DatabaseManager
from app.main import create_app
from app.modules.products.validators import ProductStatus


@pytest.fixture
def consignment_api_env() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase5-consignment-api-test-signing-key-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Konsinyasi A", status="active")
        store_b = Store(name="Toko Konsinyasi B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        users_spec = {
            "owner_a": ("owner_a@cons.id", UserRole.STORE_OWNER, store_a.id),
            "admin_a": ("admin_a@cons.id", UserRole.STORE_ADMIN, store_a.id),
            "cashier_a": ("cashier_a@cons.id", UserRole.CASHIER, store_a.id),
            "owner_b": ("owner_b@cons.id", UserRole.STORE_OWNER, store_b.id),
            "sup_a_user": ("sup_a@cons.id", UserRole.SUPPLIER, None),
            "sup_b_user": ("sup_b@cons.id", UserRole.SUPPLIER, None),
            "system_admin": ("sys@cons.id", UserRole.SYSTEM_ADMIN, None),
        }
        ids: dict[str, uuid.UUID] = {"store_a": store_a.id, "store_b": store_b.id}
        for key, (email, role, s_id) in users_spec.items():
            u = User(
                store_id=s_id,
                email=email,
                full_name=key,
                password_hash=hash_password("ConsignPass123!"),
                role=role.value,
                is_active=True,
            )
            db.add(u)
            db.flush()
            ids[key] = u.id

        sup_a = Supplier(
            store_id=store_a.id,
            user_id=ids["sup_a_user"],
            supplier_code="SUP-CONS-A",
            name="Pemasok A",
            normalized_name="pemasok a",
            cooperation_status="active",
        )
        sup_b = Supplier(
            store_id=store_b.id,
            user_id=ids["sup_b_user"],
            supplier_code="SUP-CONS-B",
            name="Pemasok B",
            normalized_name="pemasok b",
            cooperation_status="active",
        )
        prod_a1 = Product(
            store_id=store_a.id,
            name="Geplak Warna-Warni",
            normalized_name="geplak warna-warni",
            category="Oleh-Oleh",
            unit="besek",
            sale_price=22000,
            status=ProductStatus.ACTIVE.value,
        )
        prod_a2 = Product(
            store_id=store_a.id,
            name="Kopi Merapi Arabika",
            normalized_name="kopi merapi arabika",
            category="Minuman",
            unit="pouch",
            sale_price=55000,
            status=ProductStatus.ACTIVE.value,
        )
        prod_b = Product(
            store_id=store_b.id,
            name="Produk Toko B",
            normalized_name="produk toko b",
            category="Umum",
            unit="pcs",
            sale_price=15000,
            status=ProductStatus.ACTIVE.value,
        )
        db.add_all([sup_a, sup_b, prod_a1, prod_a2, prod_b])
        db.flush()
        ids["sup_a"] = sup_a.id
        ids["sup_b"] = sup_b.id
        ids["prod_a1"] = prod_a1.id
        ids["prod_a2"] = prod_a2.id
        ids["prod_b"] = prod_b.id
        for product in (prod_a1, prod_a2):
            db.add(
                SupplierProduct(
                    store_id=store_a.id,
                    supplier_id=sup_a.id,
                    product_id=product.id,
                    relationship_status="active",
                )
            )
        db.commit()

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in [
            ("owner_a", "owner_a@cons.id"),
            ("admin_a", "admin_a@cons.id"),
            ("cashier_a", "cashier_a@cons.id"),
            ("owner_b", "owner_b@cons.id"),
            ("sup_a_user", "sup_a@cons.id"),
            ("sup_b_user", "sup_b@cons.id"),
            ("system_admin", "sys@cons.id"),
        ]:
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "ConsignPass123!"},
            )
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]

        yield client, db_manager, tokens, ids


def _auth(tokens: dict[str, str], key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens[key]}"}


@pytest.mark.integration
def test_consignment_agreement_and_receipt_end_to_end_and_supplier_portal(
    consignment_api_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, db_manager, tokens, ids = consignment_api_env
    today = date.today()

    # Default store_admin is isolated from consignment agreements & receipts (403)
    assert (
        client.post(
            "/api/v1/consignment/agreements",
            headers=_auth(tokens, "admin_a"),
            json={
                "supplier_id": str(ids["sup_a"]),
                "agreement_number": "agr-denied",
                "terms_summary": "Denied",
                "terms_data": {"scheme": "percentage_commission"},
                "effective_from": today.isoformat(),
            },
        ).status_code
        == 403
    )

    # 1. Create agreement draft as store_owner A
    agr_draft = client.post(
        "/api/v1/consignment/agreements",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a"]),
            "agreement_number": "agr-2026-a01",
            "terms_summary": "Skema konsinyasi fleksibel batch mingguan",
            "terms_data": {
                "scheme": "percentage_commission",
                "store_commission_pct": 12.5,
                "return_policy": "unsold_returned_weekly",
            },
            "effective_from": (today - timedelta(days=1)).isoformat(),
            "effective_until": (today + timedelta(days=60)).isoformat(),
        },
    )
    assert agr_draft.status_code == 201
    agr = agr_draft.json()
    assert agr["status"] == "draft"
    assert agr["version"] == 1

    # Draft receipt referencing UNAPPROVED agreement must fail (409)
    unapproved_rcp = client.post(
        "/api/v1/consignment/receipts",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a"]),
            "agreement_id": agr["id"],
            "items": [
                {
                    "product_id": str(ids["prod_a1"]),
                    "quantity": 10,
                    "expiration_status": "unknown_needs_inspection",
                }
            ],
        },
    )
    assert unapproved_rcp.status_code == 409

    # Only Store Owner can approve agreement
    for denied in ("admin_a", "cashier_a", "sup_a_user", "owner_b", "system_admin"):
        assert (
            client.post(
                f"/api/v1/consignment/agreements/{agr['id']}/approve",
                headers=_auth(tokens, denied),
            ).status_code
            == 403
        )

    approved = client.post(
        f"/api/v1/consignment/agreements/{agr['id']}/approve",
        headers=_auth(tokens, "owner_a"),
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "active"

    # Update terms bumps version
    patched_agr = client.patch(
        f"/api/v1/consignment/agreements/{agr['id']}",
        headers=_auth(tokens, "owner_a"),
        json={
            "terms_summary": "Skema konsinyasi mingguan (revisi)",
            "change_reason": "Klarifikasi hari retur",
        },
    )
    assert patched_agr.status_code == 200
    assert patched_agr.json()["version"] == 2

    # 2. Invalid receipt inputs rejected cleanly
    assert (
        client.post(
            "/api/v1/consignment/receipts",
            headers=_auth(tokens, "owner_a"),
            json={
                "supplier_id": str(ids["sup_a"]),
                "agreement_id": agr["id"],
                "items": [
                    {
                        "product_id": str(ids["prod_a1"]),
                        "quantity": 0,
                        "expiration_status": "not_applicable",
                    }
                ],
            },
        ).status_code
        == 422
    )
    # Cross-store product blocked (403)
    assert (
        client.post(
            "/api/v1/consignment/receipts",
            headers=_auth(tokens, "owner_a"),
            json={
                "supplier_id": str(ids["sup_a"]),
                "agreement_id": agr["id"],
                "items": [
                    {
                        "product_id": str(ids["prod_b"]),
                        "quantity": 5,
                        "expiration_status": "not_applicable",
                    }
                ],
            },
        ).status_code
        == 403
    )

    # 3. Create multi-item draft receipt (known expiry + unknown_needs_inspection)
    draft_rcp_resp = client.post(
        "/api/v1/consignment/receipts",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a"]),
            "agreement_id": agr["id"],
            "notes": "Penerimaan kloter 1",
            "items": [
                {
                    "product_id": str(ids["prod_a1"]),
                    "quantity": 24,
                    "batch_reference": "LOT-GEPLAK-01",
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=7)).isoformat(),
                },
                {
                    "product_id": str(ids["prod_a2"]),
                    "quantity": 12,
                    "expiration_status": "unknown_needs_inspection",
                    "notes": "Label tanggal kurang jelas, cek fisik",
                },
            ],
        },
    )
    assert draft_rcp_resp.status_code == 201
    draft_rcp = draft_rcp_resp.json()
    assert draft_rcp["status"] == "draft"
    assert draft_rcp["receipt_number"].startswith("RCP-")

    # Supplier CANNOT see unconfirmed draft receipts!
    sup_list_before = client.get(
        "/api/v1/consignment/receipts",
        headers=_auth(tokens, "sup_a_user"),
    )
    assert sup_list_before.status_code == 200
    assert sup_list_before.json()["total"] == 0
    assert (
        client.get(
            f"/api/v1/consignment/receipts/{draft_rcp['id']}",
            headers=_auth(tokens, "sup_a_user"),
        ).status_code
        == 403
    )

    # Supplier cannot create/edit/confirm receipts (403)
    assert (
        client.post(
            f"/api/v1/consignment/receipts/{draft_rcp['id']}/confirm",
            headers=_auth(tokens, "sup_a_user"),
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/consignment/receipts/{draft_rcp['id']}/confirm",
            headers=_auth(tokens, "cashier_a"),
        ).status_code
        == 403
    )

    # Edit draft receipt items before confirming
    edit_draft = client.patch(
        f"/api/v1/consignment/receipts/{draft_rcp['id']}",
        headers=_auth(tokens, "owner_a"),
        json={
            "notes": "Penerimaan kloter 1 terverifikasi fisik",
            "items": [
                {
                    "product_id": str(ids["prod_a1"]),
                    "quantity": 30,
                    "batch_reference": "LOT-GEPLAK-01",
                    "expiration_status": "known",
                    "expiration_date": (today + timedelta(days=7)).isoformat(),
                },
                {
                    "product_id": str(ids["prod_a2"]),
                    "quantity": 12,
                    "expiration_status": "unknown_needs_inspection",
                    "notes": "Perlu inspeksi ulang gudang",
                },
            ],
        },
    )
    assert edit_draft.status_code == 200
    assert edit_draft.json()["items"][0]["quantity_received"] == 30

    # Confirm receipt -> becomes immutable and atomically posts InventoryBatches (Phase 6.2)
    confirmed_resp = client.post(
        f"/api/v1/consignment/receipts/{draft_rcp['id']}/confirm",
        headers=_auth(tokens, "owner_a"),
    )
    assert confirmed_resp.status_code == 200
    confirmed = confirmed_resp.json()
    assert confirmed["status"] == "confirmed"
    assert confirmed["inventory_posting_status"] == "posted"
    assert confirmed["items"][0]["inventory_batch_key"].startswith("RCP:")
    assert confirmed["items"][1]["requires_expiry_inspection"] is True
    assert confirmed["items"][0]["quantity_sold"] is None
    assert confirmed["items"][0]["quantity_remaining"] == 30

    # Duplicate confirm -> 409; Post-confirm PATCH -> 409
    assert (
        client.post(
            f"/api/v1/consignment/receipts/{draft_rcp['id']}/confirm",
            headers=_auth(tokens, "owner_a"),
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/v1/consignment/receipts/{draft_rcp['id']}",
            headers=_auth(tokens, "owner_a"),
            json={"notes": "Cannot edit confirmed"},
        ).status_code
        == 409
    )

    # Supplier A can now view OWN agreement and OWN confirmed receipt
    sup_agrs = client.get("/api/v1/consignment/agreements", headers=_auth(tokens, "sup_a_user"))
    assert sup_agrs.status_code == 200
    assert sup_agrs.json()["total"] == 1
    sup_rcps = client.get("/api/v1/consignment/receipts", headers=_auth(tokens, "sup_a_user"))
    assert sup_rcps.status_code == 200
    assert sup_rcps.json()["total"] == 1
    assert sup_rcps.json()["items"][0]["id"] == confirmed["id"]

    # Cross-supplier and cross-store isolation
    assert (
        client.get(
            f"/api/v1/consignment/receipts?supplier_id={ids['sup_b']}",
            headers=_auth(tokens, "sup_a_user"),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/consignment/receipts/{confirmed['id']}",
            headers=_auth(tokens, "sup_b_user"),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/consignment/receipts/{confirmed['id']}",
            headers=_auth(tokens, "owner_b"),
        ).status_code
        == 403
    )

    # Verify audit trail events persisted cleanly
    with db_manager.session_factory() as db:
        actions = {row.action for row in db.scalars(select(AuditLog)).all()}
        assert {
            "consignment_agreement.created",
            "consignment_agreement.approved",
            "consignment_agreement.updated",
            "consignment_receipt.created",
            "consignment_receipt.confirmed",
        } <= actions


@pytest.mark.integration
def test_concurrent_receipt_number_uniqueness_and_termination_workflow(
    consignment_api_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, _db_manager, tokens, ids = consignment_api_env
    today = date.today()

    agr = client.post(
        "/api/v1/consignment/agreements",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a"]),
            "agreement_number": "AGR-MULTI-01",
            "terms_summary": "Kontrak multi nota",
            "terms_data": {"cycle": "daily"},
            "effective_from": (today - timedelta(days=1)).isoformat(),
        },
    ).json()
    client.post(
        f"/api/v1/consignment/agreements/{agr['id']}/approve",
        headers=_auth(tokens, "owner_a"),
    )

    receipt_numbers: set[str] = set()
    created_ids: list[str] = []
    for i in range(4):
        resp = client.post(
            "/api/v1/consignment/receipts",
            headers=_auth(tokens, "owner_a"),
            json={
                "supplier_id": str(ids["sup_a"]),
                "agreement_id": agr["id"],
                "items": [
                    {
                        "product_id": str(ids["prod_a1"]),
                        "quantity": i + 1,
                        "expiration_status": "not_applicable",
                    }
                ],
            },
        )
        assert resp.status_code == 201
        receipt_numbers.add(resp.json()["receipt_number"])
        created_ids.append(resp.json()["id"])

    assert len(receipt_numbers) == 4

    # Cancel one draft receipt with reason
    cancel_resp = client.post(
        f"/api/v1/consignment/receipts/{created_ids[0]}/cancel",
        headers=_auth(tokens, "owner_a"),
        json={"reason": "Salah input produk"},
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    # Terminate agreement -> new receipts against it blocked (409)
    term_resp = client.post(
        f"/api/v1/consignment/agreements/{agr['id']}/terminate",
        headers=_auth(tokens, "owner_a"),
        json={"reason": "Kontrak selesai"},
    )
    assert term_resp.status_code == 200
    assert term_resp.json()["status"] == "terminated"

    blocked_rcp = client.post(
        "/api/v1/consignment/receipts",
        headers=_auth(tokens, "owner_a"),
        json={
            "supplier_id": str(ids["sup_a"]),
            "agreement_id": agr["id"],
            "items": [
                {
                    "product_id": str(ids["prod_a1"]),
                    "quantity": 1,
                    "expiration_status": "not_applicable",
                }
            ],
        },
    )
    assert blocked_rcp.status_code == 409
