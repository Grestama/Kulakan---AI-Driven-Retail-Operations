"""Integration tests for Product Alias CRUD, normalization, ambiguity preservation & isolation."""

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.db.models import AuditLog, Base, Store, User
from app.db.session import DatabaseManager
from app.main import create_app


@pytest.fixture
def alias_api_env() -> Generator[
    tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]], None, None
]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        database_url="sqlite:///:memory:",
        secret_key="phase4-alias-api-test-signing-key-entropy-32bytes",
    )
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)

    with db_manager.session_factory() as db:
        store_a = Store(name="Toko Bakpia A", status="active")
        store_b = Store(name="Toko Bakpia B", status="active")
        db.add_all([store_a, store_b])
        db.flush()

        for key, email, role, s_id in [
            ("owner_a", "owner_a@a.id", UserRole.STORE_OWNER, store_a.id),
            ("admin_a", "admin_a@a.id", UserRole.STORE_ADMIN, store_a.id),
            ("cashier_a", "cashier_a@a.id", UserRole.CASHIER, store_a.id),
            ("owner_b", "owner_b@b.id", UserRole.STORE_OWNER, store_b.id),
        ]:
            db.add(
                User(
                    store_id=s_id,
                    email=email,
                    full_name=key,
                    password_hash=hash_password("AliasPass123"),
                    role=role.value,
                    is_active=True,
                )
            )
        db.commit()
        ids: dict[str, uuid.UUID] = {"store_a": store_a.id, "store_b": store_b.id}

    tokens: dict[str, str] = {}
    with TestClient(app) as client:
        for key, email in [
            ("owner_a", "owner_a@a.id"),
            ("admin_a", "admin_a@a.id"),
            ("cashier_a", "cashier_a@a.id"),
            ("owner_b", "owner_b@b.id"),
        ]:
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "AliasPass123"},
            )
            assert resp.status_code == 200
            tokens[key] = resp.json()["access_token"]

        yield client, db_manager, tokens, ids


def _auth(tokens: dict[str, str], key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens[key]}"}


@pytest.mark.unit
def test_alias_crud_duplicate_prevention_and_ambiguity_preservation(
    alias_api_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, db_manager, tokens, _ = alias_api_env

    # Create two distinct products in Store A
    p_orig = client.post(
        "/api/v1/products",
        headers=_auth(tokens, "owner_a"),
        json={
            "name": "Bakpia Original",
            "category": "Oleh-Oleh",
            "unit": "kotak",
            "sale_price": "35000",
        },
    ).json()
    p_choc = client.post(
        "/api/v1/products",
        headers=_auth(tokens, "admin_a"),
        json={
            "name": "Bakpia Cokelat",
            "category": "Oleh-Oleh",
            "unit": "kotak",
            "sale_price": "38000",
        },
    ).json()

    # Create multiple aliases on Bakpia Original
    a1_resp = client.post(
        f"/api/v1/products/{p_orig['id']}/aliases",
        headers=_auth(tokens, "owner_a"),
        json={"alias": "Bakpia ori"},
    )
    assert a1_resp.status_code == 201
    assert a1_resp.json()["has_ambiguous_matches"] is False
    a1_id = a1_resp.json()["alias"]["id"]

    a2_resp = client.post(
        f"/api/v1/products/{p_orig['id']}/aliases",
        headers=_auth(tokens, "admin_a"),
        json={"alias": "Bakpia kacang hijau"},
    )
    assert a2_resp.status_code == 201

    # Duplicate normalized alias on the SAME product is rejected with 409
    dup_resp = client.post(
        f"/api/v1/products/{p_orig['id']}/aliases",
        headers=_auth(tokens, "owner_a"),
        json={"alias": "  BAKPIA   ORI  "},
    )
    assert dup_resp.status_code == 409

    # Two DIFFERENT products sharing a similar/ambiguous alias ("Bakpia") are NOT merged!
    ambig_1 = client.post(
        f"/api/v1/products/{p_orig['id']}/aliases",
        headers=_auth(tokens, "owner_a"),
        json={"alias": "Bakpia"},
    )
    assert ambig_1.status_code == 201
    assert ambig_1.json()["has_ambiguous_matches"] is False

    ambig_2 = client.post(
        f"/api/v1/products/{p_choc['id']}/aliases",
        headers=_auth(tokens, "owner_a"),
        json={"alias": "  bakpia "},
    )
    assert ambig_2.status_code == 201
    assert ambig_2.json()["has_ambiguous_matches"] is True
    assert ambig_2.json()["ambiguous_product_ids"] == [p_orig["id"]]

    # Lookup for "Bakpia" must preserve BOTH candidates and signal ambiguity
    ambig_lookup = client.get(
        "/api/v1/products/lookup?q=BAKPIA", headers=_auth(tokens, "cashier_a")
    )
    assert ambig_lookup.status_code == 200
    lookup_body = ambig_lookup.json()
    assert lookup_body["match_status"] == "ambiguous"
    assert lookup_body["is_ambiguous"] is True
    assert lookup_body["candidate_count"] == 2
    assert {c["id"] for c in lookup_body["candidates"]} == {p_orig["id"], p_choc["id"]}

    # Unique alias returns exact single candidate
    exact_lookup = client.get(
        "/api/v1/products/lookup?q=bakpia+kacang+hijau", headers=_auth(tokens, "cashier_a")
    )
    assert exact_lookup.status_code == 200
    assert exact_lookup.json()["match_status"] == "exact"
    assert exact_lookup.json()["candidates"][0]["id"] == p_orig["id"]

    # Unknown lookup returns no_match
    no_match = client.get(
        "/api/v1/products/lookup?q=Wingko+Babat", headers=_auth(tokens, "cashier_a")
    )
    assert no_match.status_code == 200
    assert no_match.json()["match_status"] == "no_match"
    assert no_match.json()["candidates"] == []

    # Update alias & verify ownership mismatch (cannot mutate p_orig's alias under p_choc URL)
    assert (
        client.patch(
            f"/api/v1/products/{p_choc['id']}/aliases/{a1_id}",
            headers=_auth(tokens, "owner_a"),
            json={"alias": "Hijacked"},
        ).status_code
        == 404
    )
    upd = client.patch(
        f"/api/v1/products/{p_orig['id']}/aliases/{a1_id}",
        headers=_auth(tokens, "owner_a"),
        json={"alias": "Bakpia Ori Jogja"},
    )
    assert upd.status_code == 200
    assert upd.json()["alias"]["normalized_alias"] == "bakpia ori jogja"

    # Deactivate alias softly preserves record & hides from cashier list
    deact = client.post(
        f"/api/v1/products/{p_orig['id']}/aliases/{a1_id}/deactivate",
        headers=_auth(tokens, "admin_a"),
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    cashier_aliases = client.get(
        f"/api/v1/products/{p_orig['id']}/aliases",
        headers=_auth(tokens, "cashier_a"),
    )
    assert cashier_aliases.status_code == 200
    assert cashier_aliases.json()["total"] == 2  # only active aliases shown

    owner_all_aliases = client.get(
        f"/api/v1/products/{p_orig['id']}/aliases?include_inactive=true",
        headers=_auth(tokens, "owner_a"),
    )
    assert owner_all_aliases.status_code == 200
    assert owner_all_aliases.json()["total"] == 3

    # Verify AuditLog recorded alias create/update/deactivate
    with db_manager.session_factory() as db:
        alias_audits = db.scalars(
            select(AuditLog)
            .where(AuditLog.entity_id == uuid.UUID(a1_id))
            .order_by(AuditLog.created_at.asc())
        ).all()
        assert [a.action for a in alias_audits] == [
            "product_alias.created",
            "product_alias.updated",
            "product_alias.deactivated",
        ]


@pytest.mark.unit
def test_alias_cross_store_isolation_and_cashier_restrictions(
    alias_api_env: tuple[TestClient, DatabaseManager, dict[str, str], dict[str, uuid.UUID]],
) -> None:
    client, _, tokens, _ = alias_api_env

    # Store B creates product + alias
    b_prod = client.post(
        "/api/v1/products",
        headers=_auth(tokens, "owner_b"),
        json={
            "name": "Yangko B",
            "category": "Oleh-Oleh",
            "unit": "pack",
            "sale_price": "25000",
        },
    ).json()
    b_alias = client.post(
        f"/api/v1/products/{b_prod['id']}/aliases",
        headers=_auth(tokens, "owner_b"),
        json={"alias": "Yangko Spesial"},
    ).json()["alias"]

    # Store A cannot read, create, update, or deactivate Store B's aliases
    assert (
        client.get(
            f"/api/v1/products/{b_prod['id']}/aliases", headers=_auth(tokens, "owner_a")
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/products/{b_prod['id']}/aliases",
            headers=_auth(tokens, "admin_a"),
            json={"alias": "Cross Store Alias"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/products/{b_prod['id']}/aliases/{b_alias['id']}",
            headers=_auth(tokens, "owner_a"),
            json={"alias": "Tampered"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/products/{b_prod['id']}/aliases/{b_alias['id']}/deactivate",
            headers=_auth(tokens, "owner_a"),
        ).status_code
        == 403
    )

    # Store A cashier cannot manage Store A aliases
    a_prod = client.post(
        "/api/v1/products",
        headers=_auth(tokens, "owner_a"),
        json={"name": "Geplak A", "category": "Kue", "unit": "pack", "sale_price": "15000"},
    ).json()
    assert (
        client.post(
            f"/api/v1/products/{a_prod['id']}/aliases",
            headers=_auth(tokens, "cashier_a"),
            json={"alias": "Blocked"},
        ).status_code
        == 403
    )
    # Store A lookup for Store B's alias returns no_match (never leaks Store B items)
    isolated_lookup = client.get(
        "/api/v1/products/lookup?q=Yangko+Spesial",
        headers=_auth(tokens, "owner_a"),
    )
    assert isolated_lookup.status_code == 200
    assert isolated_lookup.json()["match_status"] == "no_match"
