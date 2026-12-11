"""Phase 5.5 adversarial regression tests: supplier, QR, agreement, receipt, isolation, audit."""

import base64
import struct
import uuid
import zlib
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
import segno
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import (
    DELEGATABLE_ROLE_PERMISSIONS,
    Permission,
    UserRole,
)
from app.db.models import (
    AuditLog,
    Base,
    Product,
    Store,
    Supplier,
    SupplierProduct,
    SupplierQRIdentity,
    User,
)
from app.db.session import DatabaseManager
from app.main import create_app
from app.modules.inventory.policy import get_business_today
from app.modules.products.validators import ProductStatus

PASSWORD = "Phase55Pass123!"
Env = tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]]


@pytest.fixture
def env() -> Generator[Env, None, None]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase55-regression-test-signing-key-entropy-32b",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    ids: dict[str, uuid.UUID] = {}
    emails: dict[str, str] = {}
    with db_manager.session_factory() as db:
        store_a = Store(name="Toko 55 A", status="active")
        store_b = Store(name="Toko 55 B", status="active")
        db.add_all([store_a, store_b])
        db.flush()
        ids["store_a"], ids["store_b"] = store_a.id, store_b.id
        spec = {
            "owner_a": (UserRole.STORE_OWNER, store_a.id),
            "admin_a": (UserRole.STORE_ADMIN, store_a.id),
            "cashier_a": (UserRole.CASHIER, store_a.id),
            "owner_b": (UserRole.STORE_OWNER, store_b.id),
            "admin_b": (UserRole.STORE_ADMIN, store_b.id),
            "sup_a_user": (UserRole.SUPPLIER, None),
            "sup_b_user": (UserRole.SUPPLIER, None),
            "sysadmin": (UserRole.SYSTEM_ADMIN, None),
        }
        for key, (role, store_id) in spec.items():
            emails[key] = f"{key}@p55.id"
            user = User(
                store_id=store_id,
                email=emails[key],
                full_name=key,
                password_hash=hash_password(PASSWORD),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.flush()
            ids[key] = user.id

        def _supplier(store: Store, code: str, user_key: str) -> Supplier:
            sup = Supplier(
                store_id=store.id,
                user_id=ids[user_key],
                supplier_code=code,
                name=f"Pemasok {code}",
                normalized_name=f"pemasok {code.lower()}",
                phone="+62 811-2222-3333",
                address="Alamat Privat",
                cooperation_status="active",
            )
            db.add(sup)
            db.flush()
            return sup

        def _product(store: Store, name: str) -> Product:
            prod = Product(
                store_id=store.id,
                name=name,
                normalized_name=name.lower(),
                category="Umum",
                unit="pcs",
                sale_price=10000,
                status=ProductStatus.ACTIVE.value,
            )
            db.add(prod)
            db.flush()
            return prod

        sup_a = _supplier(store_a, "SUP-A", "sup_a_user")
        sup_b = _supplier(store_b, "SUP-B", "sup_b_user")
        p_a1, p_a2 = _product(store_a, "Produk A1"), _product(store_a, "Produk A2")
        p_unlinked = _product(store_a, "Produk Tanpa Relasi")
        p_b = _product(store_b, "Produk B1")
        for sup, prod in ((sup_a, p_a1), (sup_a, p_a2), (sup_b, p_b)):
            db.add(
                SupplierProduct(
                    store_id=sup.store_id,
                    supplier_id=sup.id,
                    product_id=prod.id,
                    relationship_status="active",
                )
            )
        ids.update(
            sup_a=sup_a.id,
            sup_b=sup_b.id,
            p_a1=p_a1.id,
            p_a2=p_a2.id,
            p_unlinked=p_unlinked.id,
            p_b=p_b.id,
        )
        db.commit()

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in emails.items():
            resp = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
            assert resp.status_code == 200, key
            tokens[key] = resp.json()["access_token"]
        yield client, db_manager, tokens, ids


def _h(tokens: dict[str, str], key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens[key]}"}


def _active_agreement(client: TestClient, tokens: dict[str, str], ids, number: str, who="owner_a"):
    today = get_business_today()
    resp = client.post(
        "/api/v1/consignment/agreements",
        headers=_h(tokens, who),
        json={
            "supplier_id": str(ids["sup_a"]),
            "agreement_number": number,
            "terms_summary": "Ketentuan disepakati manual",
            "terms_data": {"payout_note": "ditentukan pemilik", "unit_price": 7000},
            "effective_from": (today - timedelta(days=3)).isoformat(),
            "effective_until": (today + timedelta(days=90)).isoformat(),
        },
    )
    assert resp.status_code == 201, resp.text
    agr = resp.json()
    approve = client.post(
        f"/api/v1/consignment/agreements/{agr['id']}/approve", headers=_h(tokens, "owner_a")
    )
    assert approve.status_code == 200
    return approve.json()


def _receipt_body(ids, agreement_id: str, items: list[dict], **extra) -> dict:
    return {
        "supplier_id": str(ids["sup_a"]),
        "agreement_id": agreement_id,
        "items": items,
        **extra,
    }


def _item(product_id, **kw) -> dict:
    base = {"product_id": str(product_id), "quantity": 5, "expiration_status": "not_applicable"}
    base.update(kw)
    return base


# ---------------------------------------------------------------- receipts


@pytest.mark.integration
def test_receipt_integrity_rules_expiry_duplicates_links_and_future_dates(env: Env) -> None:
    client, _db, tokens, ids = env
    agr = _active_agreement(client, tokens, ids, "AGR-INT-1")
    post = lambda body: client.post(  # noqa: E731
        "/api/v1/consignment/receipts", headers=_h(tokens, "owner_a"), json=body
    )
    today = get_business_today()

    # Expiration earlier than receiving date -> rejected (never accept already-expired goods)
    expired = post(
        _receipt_body(
            ids,
            agr["id"],
            [
                _item(
                    ids["p_a1"],
                    expiration_status="known",
                    expiration_date=(today - timedelta(days=1)).isoformat(),
                )
            ],
        )
    )
    assert expired.status_code == 422

    # Product without active supplier-product relationship -> rejected
    assert post(_receipt_body(ids, agr["id"], [_item(ids["p_unlinked"])])).status_code == 409

    # Duplicate (product, batch) lines are rejected deterministically
    dup = post(
        _receipt_body(
            ids,
            agr["id"],
            [_item(ids["p_a1"], batch_reference="B-1"), _item(ids["p_a1"], batch_reference="b-1")],
        )
    )
    assert dup.status_code == 422
    # Same product with distinct batches is a valid, distinct line
    ok = post(
        _receipt_body(
            ids,
            agr["id"],
            [_item(ids["p_a1"], batch_reference="B-1"), _item(ids["p_a1"], batch_reference="B-2")],
        )
    )
    assert ok.status_code == 201
    assert [i["batch_reference"] for i in ok.json()["items"]] == ["B-1", "B-2"]

    # Receiving date in the far future is rejected
    future = post(
        _receipt_body(
            ids,
            agr["id"],
            [_item(ids["p_a1"])],
            received_at=(datetime.now(UTC) + timedelta(days=3)).isoformat(),
        )
    )
    assert future.status_code in {409, 422}

    # Unknown expiration stays unknown (no fabricated date), non-perishable has no date
    unknown = post(
        _receipt_body(
            ids,
            agr["id"],
            [
                _item(
                    ids["p_a1"], batch_reference="U-1", expiration_status="unknown_needs_inspection"
                ),
                _item(ids["p_a2"], expiration_status="not_applicable"),
            ],
        )
    )
    assert unknown.status_code == 201
    items = unknown.json()["items"]
    assert items[0]["expiration_date"] is None and items[0]["requires_expiry_inspection"] is True
    assert items[1]["expiration_date"] is None and items[1]["requires_expiry_inspection"] is False

    # Malformed expiration date and boolean/zero quantities rejected by validation
    bad_date = post(
        _receipt_body(
            ids,
            agr["id"],
            [_item(ids["p_a1"], expiration_status="known", expiration_date="2026-13-45")],
        )
    )
    assert bad_date.status_code == 422
    assert (
        post(_receipt_body(ids, agr["id"], [_item(ids["p_a1"], quantity=True)])).status_code == 422
    )
    assert post(_receipt_body(ids, agr["id"], [_item(ids["p_a1"], quantity=-3)])).status_code == 422


@pytest.mark.integration
def test_receipt_update_is_audited_and_confirm_cancel_authorization(env: Env) -> None:
    client, db_manager, tokens, ids = env
    agr = _active_agreement(client, tokens, ids, "AGR-INT-2")
    rcp = client.post(
        "/api/v1/consignment/receipts",
        headers=_h(tokens, "owner_a"),
        json=_receipt_body(ids, agr["id"], [_item(ids["p_a1"])]),
    ).json()
    patched = client.patch(
        f"/api/v1/consignment/receipts/{rcp['id']}",
        headers=_h(tokens, "owner_a"),
        json={"notes": "koreksi catatan"},
    )
    assert patched.status_code == 200

    for who in ("admin_a", "cashier_a", "sup_a_user", "sysadmin", "owner_b", "admin_b"):
        assert (
            client.post(
                f"/api/v1/consignment/receipts/{rcp['id']}/confirm", headers=_h(tokens, who)
            ).status_code
            == 403
        ), who

    confirm = client.post(
        f"/api/v1/consignment/receipts/{rcp['id']}/confirm", headers=_h(tokens, "owner_a")
    )
    assert confirm.status_code == 200
    # repeated confirmation: 409, and exactly one confirmed audit event
    assert (
        client.post(
            f"/api/v1/consignment/receipts/{rcp['id']}/confirm", headers=_h(tokens, "owner_a")
        ).status_code
        == 409
    )
    with db_manager.session_factory() as db:
        events = db.scalars(
            select(AuditLog).where(AuditLog.entity_id == uuid.UUID(rcp["id"]))
        ).all()
        by_action: dict[str, list[AuditLog]] = {}
        for ev in events:
            by_action.setdefault(ev.action, []).append(ev)
        assert len(by_action["consignment_receipt.confirmed"]) == 1
        assert len(by_action["consignment_receipt.created"]) == 1
        assert len(by_action["consignment_receipt.updated"]) == 1
        assert by_action["consignment_receipt.confirmed"][0].actor_id == ids["owner_a"]
        assert by_action["consignment_receipt.updated"][0].actor_id == ids["owner_a"]
        assert all(ev.store_id == ids["store_a"] for ev in events)


# --------------------------------------------------------------- agreements


@pytest.mark.integration
def test_admin_cannot_bypass_owner_approval_by_editing_active_agreement(
    env: Env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, db_manager, tokens, ids = env
    agr = _active_agreement(client, tokens, ids, "AGR-INT-3")

    # Default admin cannot edit agreements without Owner delegation
    assert (
        client.patch(
            f"/api/v1/consignment/agreements/{agr['id']}",
            headers=_h(tokens, "admin_a"),
            json={"terms_data": {"unit_price": 1}, "change_reason": "uji"},
        ).status_code
        == 403
    )

    # Even with delegated agreement management (no approve), editing resets to pending_approval
    monkeypatch.setitem(
        DELEGATABLE_ROLE_PERMISSIONS,
        UserRole.STORE_ADMIN,
        DELEGATABLE_ROLE_PERMISSIONS[UserRole.STORE_ADMIN]
        | {
            Permission.AGREEMENTS_READ,
            Permission.AGREEMENTS_MANAGE,
            Permission.CONSIGNMENT_CREATE,
        },
    )
    with db_manager.session_factory() as db:
        admin_user = db.get(User, ids["admin_a"])
        assert admin_user is not None
        admin_user.permission_overrides_json = {
            "grant": ["agreements:read", "agreements:manage", "consignment:create"],
            "revoke": [],
        }
        db.commit()

    admin_edit = client.patch(
        f"/api/v1/consignment/agreements/{agr['id']}",
        headers=_h(tokens, "admin_a"),
        json={"terms_data": {"unit_price": 1}, "change_reason": "uji"},
    )
    assert admin_edit.status_code == 200
    body = admin_edit.json()
    assert body["status"] == "pending_approval"
    assert body["approved_by"] is None and body["version"] == 2

    # receipts are blocked until the owner re-approves
    blocked = client.post(
        "/api/v1/consignment/receipts",
        headers=_h(tokens, "admin_a"),
        json=_receipt_body(ids, agr["id"], [_item(ids["p_a1"])]),
    )
    assert blocked.status_code == 409

    # owner editing keeps the agreement active (owner is the approver)
    reapproved = client.post(
        f"/api/v1/consignment/agreements/{agr['id']}/approve", headers=_h(tokens, "owner_a")
    )
    assert reapproved.json()["status"] == "active"
    owner_edit = client.patch(
        f"/api/v1/consignment/agreements/{agr['id']}",
        headers=_h(tokens, "owner_a"),
        json={"terms_data": {"unit_price": 2}},
    )
    assert owner_edit.json()["status"] == "active" and owner_edit.json()["version"] == 3

    with db_manager.session_factory() as db:
        upd = db.scalars(
            select(AuditLog).where(AuditLog.action == "consignment_agreement.updated")
        ).all()
        assert len(upd) == 2
        first = sorted(upd, key=lambda e: e.metadata_json["new_version"])[0]
        assert first.metadata_json["changes"]["terms_data"]["new"] == {"unit_price": 1}
        assert first.metadata_json["previous_status"] == "active"
        assert first.actor_id == ids["admin_a"]


# ---------------------------------------------------------------- isolation


@pytest.mark.integration
def test_cross_store_cashier_sysadmin_and_cross_supplier_http_matrix(env: Env) -> None:
    client, _db, tokens, ids = env
    agr = _active_agreement(client, tokens, ids, "AGR-INT-4")
    rcp = client.post(
        "/api/v1/consignment/receipts",
        headers=_h(tokens, "owner_a"),
        json=_receipt_body(ids, agr["id"], [_item(ids["p_a1"])]),
    ).json()
    client.post(f"/api/v1/consignment/receipts/{rcp['id']}/confirm", headers=_h(tokens, "owner_a"))
    qr = client.post(
        f"/api/v1/suppliers/{ids['sup_a']}/qr/generate", headers=_h(tokens, "owner_a")
    ).json()
    sid, aid, rid = ids["sup_a"], agr["id"], rcp["id"]

    attacks = [
        ("get", f"/api/v1/suppliers/{sid}", None),
        ("patch", f"/api/v1/suppliers/{sid}", {"name": "Hijack"}),
        ("post", f"/api/v1/suppliers/{sid}/deactivate", None),
        ("post", f"/api/v1/suppliers/{sid}/account", {"existing_user_id": str(ids["sup_b_user"])}),
        ("get", f"/api/v1/suppliers/{sid}/products", None),
        ("post", f"/api/v1/suppliers/{sid}/products", {"product_id": str(ids["p_b"])}),
        ("delete", f"/api/v1/suppliers/{sid}/products/{ids['p_a1']}", None),
        ("post", f"/api/v1/suppliers/{sid}/qr/generate", None),
        ("get", f"/api/v1/suppliers/{sid}/qr", None),
        ("post", f"/api/v1/suppliers/{sid}/qr/revoke", None),
        ("get", f"/api/v1/consignment/agreements/{aid}", None),
        ("patch", f"/api/v1/consignment/agreements/{aid}", {"terms_summary": "x"}),
        ("post", f"/api/v1/consignment/agreements/{aid}/approve", None),
        ("post", f"/api/v1/consignment/agreements/{aid}/terminate", {"reason": "x"}),
        ("get", f"/api/v1/consignment/receipts/{rid}", None),
        ("patch", f"/api/v1/consignment/receipts/{rid}", {"notes": "x"}),
        ("post", f"/api/v1/consignment/receipts/{rid}/confirm", None),
        ("post", f"/api/v1/consignment/receipts/{rid}/cancel", {"reason": "x"}),
    ]
    # Foreign store owner/admin, supplier B, cashier and system admin are all denied everywhere.
    for actor in ("owner_b", "admin_b", "sup_b_user", "cashier_a", "sysadmin"):
        for method, url, body in attacks:
            kwargs = {"headers": _h(tokens, actor)}
            if body is not None:
                kwargs["json"] = body
            resp = getattr(client, method)(url, **kwargs)
            assert resp.status_code == 403, (actor, method, url, resp.status_code)

    # Client-supplied identifiers cannot widen scope
    assert (
        client.get(
            f"/api/v1/suppliers?store_id={ids['store_a']}", headers=_h(tokens, "owner_b")
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/consignment/receipts?supplier_id={sid}", headers=_h(tokens, "sup_b_user")
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/consignment/agreements?store_id={ids['store_a']}",
            headers=_h(tokens, "sup_b_user"),
        ).status_code
        == 403
    )
    spoof = client.post(
        "/api/v1/consignment/receipts",
        headers=_h(tokens, "owner_b"),
        json=_receipt_body(ids, aid, [_item(ids["p_a1"])]),
    )
    assert spoof.status_code == 403

    # Cross-store QR scan is indistinguishable from an unknown identifier (no oracle)
    cross = client.post(
        "/api/v1/suppliers/qr/scan",
        headers=_h(tokens, "owner_b"),
        json={"payload": qr["payload"]},
    )
    unknown = client.post(
        "/api/v1/suppliers/qr/scan",
        headers=_h(tokens, "owner_b"),
        json={"payload": "KULAKAN:SUPPLIER:V1:" + "A" * 32},
    )
    assert cross.status_code == unknown.status_code == 404
    assert cross.json()["error"]["code"] == unknown.json()["error"]["code"]
    # Unauthenticated scan yields no supplier data
    assert (
        client.post("/api/v1/suppliers/qr/scan", json={"payload": qr["payload"]}).status_code == 401
    )

    # Supplier A still sees its own confirmed data and nothing internal beyond scope
    assert client.get("/api/v1/suppliers/me", headers=_h(tokens, "sup_a_user")).status_code == 200
    assert (
        client.get(
            f"/api/v1/consignment/receipts/{rid}", headers=_h(tokens, "sup_a_user")
        ).status_code
        == 200
    )
    # store_admin cannot do owner-only actions on its own store
    assert (
        client.post(f"/api/v1/suppliers/{sid}/qr/revoke", headers=_h(tokens, "admin_a")).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/consignment/agreements/{aid}/approve", headers=_h(tokens, "admin_a")
        ).status_code
        == 403
    )


@pytest.mark.integration
def test_deactivated_supplier_blocks_new_receipts_but_preserves_history(env: Env) -> None:
    client, _db, tokens, ids = env
    agr = _active_agreement(client, tokens, ids, "AGR-INT-5")
    rcp = client.post(
        "/api/v1/consignment/receipts",
        headers=_h(tokens, "owner_a"),
        json=_receipt_body(ids, agr["id"], [_item(ids["p_a1"])]),
    ).json()
    client.post(f"/api/v1/consignment/receipts/{rcp['id']}/confirm", headers=_h(tokens, "owner_a"))

    assert (
        client.post(
            f"/api/v1/suppliers/{ids['sup_a']}/deactivate", headers=_h(tokens, "owner_a")
        ).status_code
        == 200
    )
    new_receipt = client.post(
        "/api/v1/consignment/receipts",
        headers=_h(tokens, "owner_a"),
        json=_receipt_body(ids, agr["id"], [_item(ids["p_a1"])]),
    )
    assert new_receipt.status_code == 409
    # history remains readable by store staff and by the (still active) supplier account
    for who in ("owner_a", "sup_a_user"):
        got = client.get(f"/api/v1/consignment/receipts/{rcp['id']}", headers=_h(tokens, who))
        assert got.status_code == 200 and got.json()["status"] == "confirmed"
    assert (
        client.get(f"/api/v1/suppliers/{ids['sup_a']}", headers=_h(tokens, "owner_a")).status_code
        == 200
    )


# --------------------------------------------------------------------- QR


@pytest.mark.integration
def test_patch_to_inactive_revokes_qr_and_single_active_identity_is_enforced(env: Env) -> None:
    client, db_manager, tokens, ids = env
    sid = ids["sup_a"]
    first = client.post(
        f"/api/v1/suppliers/{sid}/qr/generate", headers=_h(tokens, "owner_a")
    ).json()
    second = client.post(
        f"/api/v1/suppliers/{sid}/qr/generate",
        headers=_h(tokens, "owner_a"),
        json={"force_regenerate": True},
    ).json()
    third = client.post(
        f"/api/v1/suppliers/{sid}/qr/generate",
        headers=_h(tokens, "owner_a"),
        json={"force_regenerate": True},
    ).json()
    assert len({first["qr_code_id"], second["qr_code_id"], third["qr_code_id"]}) == 3

    with db_manager.session_factory() as db:
        rows = db.scalars(
            select(SupplierQRIdentity).where(SupplierQRIdentity.supplier_id == sid)
        ).all()
        assert len(rows) == 3  # history preserved
        assert [r.is_active for r in sorted(rows, key=lambda r: r.issued_at)].count(True) == 1
        # DB-level guard: a second concurrent active identity is impossible
        db.add(
            SupplierQRIdentity(
                store_id=ids["store_a"],
                supplier_id=sid,
                qr_code_id="dup-active-" + uuid.uuid4().hex,
                payload_version="V1",
                is_active=True,
            )
        )
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()

    # old identifiers can never be scanned again
    for old in (first, second):
        resp = client.post(
            "/api/v1/suppliers/qr/scan",
            headers=_h(tokens, "owner_a"),
            json={"payload": old["payload"]},
        )
        assert resp.status_code == 409

    patched = client.patch(
        f"/api/v1/suppliers/{sid}",
        headers=_h(tokens, "owner_a"),
        json={"cooperation_status": "inactive"},
    )
    assert patched.status_code == 200 and patched.json()["qr_is_active"] is False
    assert (
        client.post(
            "/api/v1/suppliers/qr/scan",
            headers=_h(tokens, "owner_a"),
            json={"payload": third["payload"]},
        ).status_code
        == 409
    )


def _decode_png_modules(data: bytes) -> list[list[int]]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, width, height, depth = 8, b"", 0, 0, 0
    while pos < len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        chunk = data[pos + 8 : pos + 8 + length]
        if ctype == b"IHDR":
            width, height, depth = struct.unpack(">IIB", chunk[:9])
        elif ctype == b"IDAT":
            idat += chunk
        pos += 12 + length
    raw = zlib.decompress(idat)
    row_bytes = (width * depth + 7) // 8
    rows, offset = [], 0
    prev = bytearray(row_bytes)
    for _ in range(height):
        ftype = raw[offset]
        cur = bytearray(raw[offset + 1 : offset + 1 + row_bytes])
        offset += 1 + row_bytes
        for i in range(row_bytes):
            left = cur[i - 1] if i > 0 else 0
            up = prev[i]
            up_left = prev[i - 1] if i > 0 else 0
            if ftype == 1:
                cur[i] = (cur[i] + left) & 0xFF
            elif ftype == 2:
                cur[i] = (cur[i] + up) & 0xFF
            elif ftype == 3:
                cur[i] = (cur[i] + (left + up) // 2) & 0xFF
            elif ftype == 4:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                pred = left if pa <= pb and pa <= pc else (up if pb <= pc else up_left)
                cur[i] = (cur[i] + pred) & 0xFF
            else:
                assert ftype == 0, f"unknown PNG filter {ftype}"
        prev = cur
        bits = "".join(f"{byte:08b}" for byte in cur)[: width * depth]
        rows.append([int(bits[i : i + depth], 2) for i in range(0, len(bits), depth)])
    return rows


@pytest.mark.integration
def test_qr_png_decodes_to_exact_supplier_payload_without_private_data(env: Env) -> None:
    client, _db, tokens, ids = env
    qr = client.post(
        f"/api/v1/suppliers/{ids['sup_a']}/qr/generate", headers=_h(tokens, "owner_a")
    ).json()
    payload = qr["payload"]
    assert payload == f"KULAKAN:SUPPLIER:V1:{qr['qr_code_id']}"
    for secret in ("+62 811", "Alamat Privat", str(ids["sup_a"]), "SUP-A", PASSWORD, "Bearer"):
        assert secret not in payload

    # Independent decode: read the PNG pixels and compare them with the matrix of the payload.
    png = base64.b64decode(qr["png_data_uri"].split(",", 1)[1])
    pixels = _decode_png_modules(png)
    expected = segno.make(payload, error="m")
    matrix = [list(r) for r in expected.matrix]
    scale, border = 6, 4
    dark = pixels[border * scale][border * scale]
    assert pixels[0][0] != dark
    for r, row in enumerate(matrix):
        for c, module in enumerate(row):
            px = pixels[(border + r) * scale + scale // 2][(border + c) * scale + scale // 2]
            assert (px == dark) == bool(module), (r, c)
    assert len(pixels) == (len(matrix) + 2 * border) * scale
    # Payload is not a payment payload and carries no amount
    assert not payload.startswith("000201") and "amount" not in payload.lower()


# ------------------------------------------------------------------- audit


@pytest.mark.integration
def test_audit_events_are_traceable_single_and_free_of_secrets(env: Env) -> None:
    client, db_manager, tokens, ids = env
    created = client.post(
        "/api/v1/suppliers",
        headers=_h(tokens, "owner_a"),
        json={"supplier_code": "SUP-AUD", "name": "Audit Supplier", "phone": "+62 812-9999-0000"},
    ).json()
    qr = client.post(
        f"/api/v1/suppliers/{created['id']}/qr/generate", headers=_h(tokens, "owner_a")
    ).json()
    client.post(f"/api/v1/suppliers/{created['id']}/qr/revoke", headers=_h(tokens, "owner_a"))
    link = client.post(
        f"/api/v1/suppliers/{created['id']}/account",
        headers=_h(tokens, "owner_a"),
        json={"email": "aud@vendor.id", "full_name": "Aud", "password": "AuditSecret123!"},
    )
    assert link.status_code == 200
    # failed action must not produce a success event
    before = _count(db_manager, "supplier.deactivated")
    assert (
        client.post(
            f"/api/v1/suppliers/{created['id']}/deactivate", headers=_h(tokens, "owner_b")
        ).status_code
        == 403
    )
    assert _count(db_manager, "supplier.deactivated") == before

    with db_manager.session_factory() as db:
        rows = db.scalars(
            select(AuditLog).where(AuditLog.entity_id.in_([uuid.UUID(created["id"])]))
        ).all()
        actions = [r.action for r in rows]
        assert actions.count("supplier.created") == 1
        all_rows = db.scalars(select(AuditLog)).all()
        blob = " ".join(f"{r.action} {r.metadata_json}" for r in all_rows)
        assert "AuditSecret123!" not in blob
        assert qr["qr_code_id"] not in blob  # only masked identifiers are persisted
        assert "+62 812-9999-0000" not in blob
        for r in all_rows:
            if r.action.startswith(("supplier", "consignment")):
                assert r.actor_id is not None and r.store_id is not None
        assert {"supplier.qr_generated", "supplier.qr_revoked", "supplier.account_linked"} <= {
            r.action for r in all_rows
        }


def _count(db_manager: DatabaseManager, action: str) -> int:
    with db_manager.session_factory() as db:
        return len(db.scalars(select(AuditLog).where(AuditLog.action == action)).all())
