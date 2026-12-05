"""End-to-end integration tests for Phase 8 POS API, Voice->POS, FEFO, RBAC & Rollback."""

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.api.v1.endpoints.voice import get_asr_provider_dependency
from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import (
    AuditLog,
    Base,
    InventoryBatch,
    Product,
    ProductAlias,
    Sale,
    StockMovement,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.integrations.speech_provider import MockASRProvider
from app.main import create_app
from app.modules.pos.enums import SaleStatus, StockDeductionStatus
from tests.unit.test_voice_speech import make_test_wav


@pytest.fixture
def pos_api_ctx() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID], date],
    None,
    None,
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase8-pos-integration-secret-key-with-strong-entropy-32b",
        speech_provider="mock",
        nlu_provider="rule_based",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    today = date(2026, 12, 5)
    now = datetime.now(UTC)

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Oleh-Oleh Malioboro", status="active", timezone="Asia/Jakarta")
        store_b = Store(
            name="Toko Oleh-Oleh Prawirotaman", status="active", timezone="Asia/Jakarta"
        )
        db.add_all([store_a, store_b])
        db.flush()

        accounts = {
            "owner_a": ("owner@toko-a.id", "Owner A", UserRole.STORE_OWNER, store_a.id),
            "cashier_a": ("cashier@toko-a.id", "Kasir A", UserRole.CASHIER, store_a.id),
            "admin_a": ("admin@toko-a.id", "Admin A", UserRole.STORE_ADMIN, store_a.id),
            "supplier_a": ("supplier@toko-a.id", "Supplier A", UserRole.SUPPLIER, None),
            "sysadmin": ("sysadmin@kulakan.id", "SysAdmin", UserRole.SYSTEM_ADMIN, None),
            "cashier_b": ("cashier@toko-b.id", "Kasir B", UserRole.CASHIER, store_b.id),
        }
        ids: dict[str, uuid.UUID] = {"store_a": store_a.id, "store_b": store_b.id}
        for key, (email, name, role, sid) in accounts.items():
            user = User(
                store_id=sid,
                email=email,
                full_name=name,
                password_hash=hash_password("SecurePass123"),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.flush()
            ids[key] = user.id

        supplier_profile = Supplier(
            store_id=store_a.id,
            user_id=ids["supplier_a"],
            supplier_code="SUP-A-01",
            name="UMKM Bakpia A",
            normalized_name="umkm bakpia a",
            cooperation_status="active",
        )
        db.add(supplier_profile)

        # Catalog Store A (PRD example prices: 25k, 28k, 15k)
        bakpia_ori = Product(
            store_id=store_a.id,
            name="Bakpia Original",
            normalized_name="bakpia original",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("25000.00"),
            status="active",
        )
        bakpia_cok = Product(
            store_id=store_a.id,
            name="Bakpia Cokelat",
            normalized_name="bakpia cokelat",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("28000.00"),
            status="active",
        )
        geplak = Product(
            store_id=store_a.id,
            name="Geplak",
            normalized_name="geplak",
            category="Oleh-Oleh Manis",
            unit="besek",
            sale_price=Decimal("15000.00"),
            status="active",
        )
        inactive_prod = Product(
            store_id=store_a.id,
            name="Yangko Nonaktif",
            normalized_name="yangko nonaktif",
            category="Oleh-Oleh Manis",
            unit="kotak",
            sale_price=Decimal("20000.00"),
            status="inactive",
        )
        foreign_prod = Product(
            store_id=store_b.id,
            name="Bakpia Toko B",
            normalized_name="bakpia toko b",
            category="Bakpia",
            unit="kotak",
            sale_price=Decimal("30000.00"),
            status="active",
        )
        db.add_all([bakpia_ori, bakpia_cok, geplak, inactive_prod, foreign_prod])
        db.flush()

        db.add_all(
            [
                ProductAlias(
                    product_id=bakpia_ori.id,
                    alias="Bakpia ori",
                    normalized_alias="bakpia ori",
                    is_active=True,
                ),
                ProductAlias(
                    product_id=bakpia_cok.id,
                    alias="Bakpia coklat",
                    normalized_alias="bakpia coklat",
                    is_active=True,
                ),
                ProductAlias(
                    product_id=geplak.id,
                    alias="Geplak gula",
                    normalized_alias="geplak gula",
                    is_active=True,
                ),
            ]
        )

        # Inventory batches in Store A (FEFO order + expired batch excluded)
        b_exp = InventoryBatch(
            store_id=store_a.id,
            product_id=bakpia_ori.id,
            batch_code="B-EXP-01",
            source_type="store_owned",
            product_name_snapshot=bakpia_ori.name,
            unit_snapshot=bakpia_ori.unit,
            received_at=now - timedelta(days=6),
            initial_quantity=20,
            remaining_quantity=20,
            expiry_date=today - timedelta(days=1),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        b_ori_1 = InventoryBatch(
            store_id=store_a.id,
            product_id=bakpia_ori.id,
            batch_code="B-ORI-01",
            source_type="store_owned",
            product_name_snapshot=bakpia_ori.name,
            unit_snapshot=bakpia_ori.unit,
            received_at=now - timedelta(days=2),
            initial_quantity=5,
            remaining_quantity=5,
            expiry_date=today + timedelta(days=2),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        b_cok_1 = InventoryBatch(
            store_id=store_a.id,
            product_id=bakpia_cok.id,
            batch_code="B-COK-01",
            source_type="store_owned",
            product_name_snapshot=bakpia_cok.name,
            unit_snapshot=bakpia_cok.unit,
            received_at=now - timedelta(days=1),
            initial_quantity=5,
            remaining_quantity=5,
            expiry_date=today + timedelta(days=3),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        b_gep_1 = InventoryBatch(
            store_id=store_a.id,
            product_id=geplak.id,
            batch_code="B-GEP-01",
            source_type="store_owned",
            product_name_snapshot=geplak.name,
            unit_snapshot=geplak.unit,
            received_at=now - timedelta(days=1),
            initial_quantity=10,
            remaining_quantity=10,
            expiry_date=today + timedelta(days=5),
            expiration_status="known",
            requires_expiry_inspection=False,
            status="active",
        )
        db.add_all([b_exp, b_ori_1, b_cok_1, b_gep_1])
        db.commit()

        ids.update(
            {
                "bakpia_ori": bakpia_ori.id,
                "bakpia_cok": bakpia_cok.id,
                "geplak": geplak.id,
                "inactive": inactive_prod.id,
                "foreign": foreign_prod.id,
                "b_ori_1": b_ori_1.id,
            }
        )

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, (email, _, _, _) in accounts.items():
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "SecurePass123"},
            )
            assert login_resp.status_code == 200
            tokens[key] = login_resp.json()["access_token"]
        yield client, db_manager, tokens, ids, today


@pytest.mark.integration
def test_voice_to_pos_end_to_end_checkout_price_immutability_and_zero_stock_deduction(
    pos_api_ctx: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID], date],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Integrates Phase 7 Voice AI -> Phase 8 Cart/Pricing/FEFO/Checkout/Receipt end-to-end."""
    client, db_manager, tokens, ids, today = pos_api_ctx
    cashier_headers = {"Authorization": f"Bearer {tokens['cashier_a']}"}
    owner_headers = {"Authorization": f"Bearer {tokens['owner_a']}"}

    # 1. Phase 7 Voice AI processes exact PRD sentence
    client.app.dependency_overrides[get_asr_provider_dependency] = lambda: MockASRProvider(
        default_transcript=("Masukkan dua bakpia original, satu bakpia cokelat, sama tiga geplak.")
    )
    voice_resp = client.post(
        "/api/v1/voice/process",
        headers=cashier_headers,
        files={"audio": ("order.wav", make_test_wav(duration_seconds=1.2), "audio/wav")},
    )
    client.app.dependency_overrides.clear()
    assert voice_resp.status_code == 200
    voice_body = voice_resp.json()
    assert voice_body["status"] == "COMPLETED"
    assert voice_body["requires_human_confirmation"] is True

    # 2. Phase 8 creates draft POS cart from Voice AI items (re-validated & priced from catalog)
    voice_items_payload = [
        {
            "product_mention": it["product_mention"],
            "match_status": it["match_status"],
            "matched_product_id": it["matched_product_id"],
            "quantity": it["quantity"],
            "quantity_status": it["quantity_status"],
            "ready_for_cart_draft": it["ready_for_cart_draft"],
        }
        for it in voice_body["evaluation"]["items"]
    ]
    cart_resp = client.post(
        "/api/v1/pos/carts/from-voice",
        headers={**cashier_headers, "Idempotency-Key": "voice-cart-001"},
        json={
            "voice_status": voice_body["status"],
            "intent": voice_body["intent"],
            "transcript": voice_body["transcript"],
            "items": voice_items_payload,
        },
    )
    assert cart_resp.status_code == 201
    cart = cart_resp.json()
    assert cart["status"] == "draft"
    assert cart["transaction_number"] is None
    assert cart["input_source"] == "voice"
    assert cart["grand_total"] == "123000.00"
    assert cart["stock_deduction_status"] == "not_deducted"
    cart_id = cart["id"]

    # 3. Cashier edits cart (+1 then back to original qty) & validates FEFO stock (read-only)
    ori_item = next(i for i in cart["items"] if i["product_id"] == str(ids["bakpia_ori"]))
    upd_resp = client.patch(
        f"/api/v1/pos/carts/{cart_id}/items/{ori_item['id']}",
        headers=cashier_headers,
        json={"quantity": 3},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["grand_total"] == "148000.00"

    upd_back = client.patch(
        f"/api/v1/pos/carts/{cart_id}/items/{ori_item['id']}",
        headers=cashier_headers,
        json={"quantity": 2},
    )
    assert upd_back.status_code == 200
    assert upd_back.json()["grand_total"] == "123000.00"

    val_resp = client.post(
        f"/api/v1/pos/carts/{cart_id}/validate-stock",
        params={"as_of_date": today.isoformat()},
        headers=cashier_headers,
    )
    assert val_resp.status_code == 200
    assert val_resp.json()["is_valid"] is True
    assert val_resp.json()["stock_deducted"] is False

    # 4. Prepare checkout -> transitions draft -> awaiting_confirmation (still no order ID)
    prep_resp = client.post(
        f"/api/v1/pos/carts/{cart_id}/prepare-checkout",
        params={"as_of_date": today.isoformat()},
        headers=cashier_headers,
    )
    assert prep_resp.status_code == 200
    assert prep_resp.json()["is_ready_for_confirmation"] is True
    assert prep_resp.json()["status"] == "awaiting_confirmation"
    assert prep_resp.json()["sale"]["transaction_number"] is None

    # 5. Confirm checkout -> creates KUL-ORD-* in awaiting_payment (with header Idempotency-Key)
    confirm_resp = client.post(
        f"/api/v1/pos/carts/{cart_id}/confirm",
        params={"as_of_date": today.isoformat()},
        headers={**cashier_headers, "Idempotency-Key": "confirm-001"},
        json={"expected_grand_total": "123000.00"},
    )
    assert confirm_resp.status_code == 200
    order = confirm_resp.json()
    assert order["status"] == "awaiting_payment"
    assert order["transaction_number"].startswith("KUL-ORD-")
    assert order["grand_total"] == "123000.00"
    assert order["stock_deduction_status"] == "not_deducted"
    assert order["paid_at"] is None

    # Duplicate confirm request with same Idempotency-Key -> idempotent replay, no dup order
    dup_confirm = client.post(
        f"/api/v1/pos/carts/{cart_id}/confirm",
        params={"as_of_date": today.isoformat()},
        headers={**cashier_headers, "Idempotency-Key": "confirm-001"},
        json={},
    )
    assert dup_confirm.status_code == 200
    assert dup_confirm.json()["idempotent_replay"] is True
    assert dup_confirm.json()["transaction_number"] == order["transaction_number"]

    # 6. Receipt Preview succeeds; Final Receipt strictly rejected (409) until Phase 9 verifies paid
    prev_resp = client.get(
        f"/api/v1/pos/sales/{cart_id}/receipt/preview",
        headers=cashier_headers,
    )
    assert prev_resp.status_code == 200
    assert prev_resp.json()["receipt_type"] == "preview"
    assert prev_resp.json()["is_final_payment_proof"] is False
    assert prev_resp.json()["grand_total"] == "123000.00"

    final_blocked = client.get(
        f"/api/v1/pos/sales/{cart_id}/receipt/final",
        headers=cashier_headers,
    )
    assert final_blocked.status_code == 409
    assert final_blocked.json()["error"]["code"] == "RECEIPT_NOT_FINALIZED"

    # 7. Store Owner updates master Product price -> confirmed order & receipt stay immutable!
    price_patch = client.patch(
        f"/api/v1/products/{ids['bakpia_ori']}",
        headers=owner_headers,
        json={"sale_price": "32000.00"},
    )
    assert price_patch.status_code == 200

    detail_after = client.get(f"/api/v1/pos/sales/{cart_id}", headers=cashier_headers)
    assert detail_after.status_code == 200
    assert detail_after.json()["grand_total"] == "123000.00"

    # 8. Verify ZERO inventory stock deduction & zero StockMovement occurred in Phase 8
    with db_manager.session_factory() as db:
        batch = db.get(InventoryBatch, ids["b_ori_1"])
        assert batch is not None and batch.remaining_quantity == 5
        assert list(db.scalars(select(StockMovement)).all()) == []
        audits = list(
            db.scalars(select(AuditLog).where(AuditLog.entity_id == uuid.UUID(cart_id))).all()
        )
        assert len(audits) >= 3


@pytest.mark.integration
def test_pos_api_rbac_tenant_isolation_security_and_atomic_rollback(
    pos_api_ctx: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID], date],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies RBAC matrix, tenant isolation, client price-injection rejection, and DB rollback."""
    client, db_manager, tokens, ids, today = pos_api_ctx

    def h(role_key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {tokens[role_key]}"}

    # Unauthenticated -> 401
    assert client.post("/api/v1/pos/carts", json={"items": []}).status_code == 401

    # Store Admin, Supplier, System Admin strictly DENIED POS cart creation (403)
    for denied in ("admin_a", "supplier_a", "sysadmin"):
        resp = client.post("/api/v1/pos/carts", headers=h(denied), json={"items": []})
        assert resp.status_code == 403, f"{denied} should be forbidden on POS write"

    # Client-injected price or status rejected with 422 (extra="forbid")
    inj_resp = client.post(
        "/api/v1/pos/carts",
        headers=h("cashier_a"),
        json={
            "items": [
                {
                    "product_id": str(ids["bakpia_ori"]),
                    "quantity": 1,
                    "unit_price": "100.00",
                }
            ]
        },
    )
    assert inj_resp.status_code == 422

    # Cashier A creates a cart and confirms an order
    cart_resp = client.post(
        "/api/v1/pos/carts",
        headers=h("cashier_a"),
        json={"items": [{"product_id": str(ids["geplak"]), "quantity": 2}]},
    )
    assert cart_resp.status_code == 201
    cart_id = cart_resp.json()["id"]

    # Store Admin CANNOT view draft carts (403)
    assert client.get(f"/api/v1/pos/carts/{cart_id}", headers=h("admin_a")).status_code == 403
    assert client.get(f"/api/v1/pos/sales/{cart_id}", headers=h("admin_a")).status_code == 403

    # Confirm order as Cashier A
    conf_resp = client.post(
        f"/api/v1/pos/carts/{cart_id}/confirm",
        params={"as_of_date": today.isoformat()},
        headers={**h("cashier_a"), "Idempotency-Key": "rbac-confirm-1"},
        json={},
    )
    assert conf_resp.status_code == 200

    # Store Admin CAN read confirmed non-draft sales & preview receipt (read-only)
    assert client.get(f"/api/v1/pos/sales/{cart_id}", headers=h("admin_a")).status_code == 200
    assert (
        client.get(f"/api/v1/pos/sales/{cart_id}/receipt/preview", headers=h("admin_a")).status_code
        == 200
    )
    # Store Admin CANNOT cancel POS orders (403)
    assert (
        client.post(
            f"/api/v1/pos/sales/{cart_id}/cancel",
            headers=h("admin_a"),
            json={"reason": "Unauthorized cancel"},
        ).status_code
        == 403
    )

    # Cross-store isolation: Cashier B CANNOT view or cancel Store A's sale (403)
    assert client.get(f"/api/v1/pos/sales/{cart_id}", headers=h("cashier_b")).status_code == 403
    assert (
        client.post(
            f"/api/v1/pos/sales/{cart_id}/cancel",
            headers=h("cashier_b"),
            json={"reason": "Cross tenant attempt"},
        ).status_code
        == 403
    )
    # Supplier and System Admin CANNOT view sales history (403)
    assert client.get("/api/v1/pos/sales", headers=h("supplier_a")).status_code == 403
    assert client.get("/api/v1/pos/sales", headers=h("sysadmin")).status_code == 403

    # Paid receipt authorized after backend settlement; list_sales works for owner_a
    with db_manager.session_factory() as db:
        sale_obj = db.get(Sale, uuid.UUID(cart_id))
        assert sale_obj is not None
        sale_obj.status = SaleStatus.PAID.value
        sale_obj.paid_at = datetime.now(UTC)
        sale_obj.payment_method = "qris"
        sale_obj.payment_reference = "MID-888"
        db.commit()

    final_rcpt = client.get(
        f"/api/v1/pos/sales/{cart_id}/receipt/final",
        headers=h("owner_a"),
    )
    assert final_rcpt.status_code == 200
    assert final_rcpt.json()["is_final_payment_proof"] is True
    assert final_rcpt.json()["payment_reference"] == "MID-888"

    list_resp = client.get("/api/v1/pos/sales", headers=h("owner_a"))
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Transaction rollback: simulated DB failure during checkout commit leaves cart DRAFT
    rollback_cart = client.post(
        "/api/v1/pos/carts",
        headers=h("cashier_a"),
        json={"items": [{"product_id": str(ids["geplak"]), "quantity": 1}]},
    )
    assert rollback_cart.status_code == 201
    rb_cart_id = rollback_cart.json()["id"]

    from app.modules.audit.service import AuditService

    def _boom(*_args, **_kwargs):
        raise OperationalError("INSERT INTO audit_logs", {}, Exception("simulated db failure"))

    monkeypatch.setattr(AuditService, "record_event", _boom)

    fail_resp = client.post(
        f"/api/v1/pos/carts/{rb_cart_id}/confirm",
        params={"as_of_date": today.isoformat()},
        headers={**h("cashier_a"), "Idempotency-Key": "rb-confirm-1"},
        json={},
    )
    assert fail_resp.status_code == 503
    assert fail_resp.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    # Ensure raw SQL/DB internals are NEVER exposed to client
    assert "INSERT INTO audit_logs" not in fail_resp.text

    with db_manager.session_factory() as db:
        persisted = db.get(Sale, uuid.UUID(rb_cart_id))
        assert persisted is not None
        assert persisted.status == SaleStatus.DRAFT.value
        assert persisted.transaction_number is None
        assert persisted.stock_deduction_status == StockDeductionStatus.NOT_DEDUCTED.value
