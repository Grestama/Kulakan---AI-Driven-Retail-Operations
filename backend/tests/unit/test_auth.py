"""Comprehensive unit/integration-style tests for Authentication & Security Hardening."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.config.settings import Settings
from app.core.security.password import hash_password
from app.core.security.permissions import UserRole
from app.core.security.tokens import create_access_token, hash_refresh_token
from app.db.models import Base, RefreshToken, Store, User, UserSession
from app.db.session import DatabaseManager
from app.main import create_app


def _build_auth_test_app(
    *,
    app_env: str = "test",
    login_limit: int = 20,
    refresh_limit: int = 30,
    csrf_enabled: bool = True,
) -> tuple[TestClient, DatabaseManager, Settings]:
    settings_kwargs: dict[str, object] = {
        "_env_file": None,
        "app_env": app_env,
        "debug": False,
        "cors_origins": ["http://localhost:3000"],
        "database_url": "sqlite:///:memory:",
        "secret_key": "phase3-auth-test-signing-key-with-strong-entropy-value-32",
        "auth_login_rate_limit_per_minute": login_limit,
        "auth_refresh_rate_limit_per_minute": refresh_limit,
        "csrf_enabled": csrf_enabled,
    }
    settings = Settings(**settings_kwargs)
    db_manager = DatabaseManager(settings)
    Base.metadata.create_all(db_manager.engine)
    app = create_app(settings=settings, db_manager=db_manager)
    client = TestClient(app)
    return client, db_manager, settings


@pytest.fixture
def auth_env() -> Generator[tuple[TestClient, DatabaseManager, Settings], None, None]:
    client, db_manager, settings = _build_auth_test_app()
    with client:
        yield client, db_manager, settings


def _seed_store_and_user(
    db_manager: DatabaseManager,
    *,
    email: str = "owner@tokomaju.id",
    password: str = "OwnerPass123",
    role: UserRole = UserRole.STORE_OWNER,
    is_active: bool = True,
    store_status: str = "active",
) -> tuple[uuid.UUID | None, uuid.UUID]:
    with db_manager.session_factory() as db:
        store_id: uuid.UUID | None = None
        if role != UserRole.SYSTEM_ADMIN:
            store = Store(name="Toko Maju", status=store_status)
            db.add(store)
            db.flush()
            store_id = store.id

        user = User(
            store_id=store_id,
            email=email.lower(),
            full_name="Test User",
            password_hash=hash_password(password),
            role=role.value,
            is_active=is_active,
        )
        db.add(user)
        db.commit()
        return store_id, user.id


@pytest.mark.unit
def test_login_valid_credentials_sets_httponly_cookie_and_hides_hashes(
    auth_env: tuple[TestClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, settings = auth_env
    store_id, user_id = _seed_store_and_user(db_manager)

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "  OWNER@TokoMaju.ID ", "password": "OwnerPass123"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == settings.access_token_expire_minutes * 60
    assert body["user"]["id"] == str(user_id)
    assert body["user"]["store_id"] == str(store_id)
    assert body["user"]["email"] == "owner@tokomaju.id"
    assert body["user"]["role"] == "store_owner"
    assert "reports:approve" in body["user"]["permissions"]
    assert "password" not in resp.text.lower()
    assert "$argon2id$" not in resp.text

    set_cookies = resp.headers.get_list("set-cookie")
    refresh_cookie_header = next(
        h for h in set_cookies if h.startswith(f"{settings.refresh_cookie_name}=")
    )
    assert "HttpOnly" in refresh_cookie_header
    assert "SameSite=lax" in refresh_cookie_header
    assert "Path=/api/v1/auth" in refresh_cookie_header

    csrf_cookie = client.cookies.get(settings.csrf_cookie_name)
    assert csrf_cookie
    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["id"] == str(user_id)
    assert "password_hash" not in me_resp.text


@pytest.mark.unit
def test_login_invalid_password_unknown_and_inactive_return_consistent_errors(
    auth_env: tuple[TestClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = auth_env
    _seed_store_and_user(db_manager, email="active@tokomaju.id", is_active=True)
    _seed_store_and_user(db_manager, email="inactive@tokomaju.id", is_active=False)
    _seed_store_and_user(
        db_manager, email="closedstore@tokomaju.id", is_active=True, store_status="inactive"
    )

    wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "active@tokomaju.id", "password": "WrongPassword999"},
    )
    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@tokomaju.id", "password": "WrongPassword999"},
    )
    inactive_user = client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@tokomaju.id", "password": "OwnerPass123"},
    )
    inactive_store = client.post(
        "/api/v1/auth/login",
        json={"email": "closedstore@tokomaju.id", "password": "OwnerPass123"},
    )

    for resp in (wrong_pw, unknown, inactive_user, inactive_store):
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "UNAUTHORIZED"
        assert resp.json()["error"]["message"] == "Invalid email or password."


@pytest.mark.unit
def test_refresh_rotation_replay_detection_and_logout(
    auth_env: tuple[TestClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, settings = auth_env
    _seed_store_and_user(db_manager)

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@tokomaju.id", "password": "OwnerPass123"},
    )
    assert login_resp.status_code == 200
    old_refresh = client.cookies.get(
        settings.refresh_cookie_name, path=settings.refresh_cookie_path
    )
    csrf_1 = client.cookies.get(settings.csrf_cookie_name)
    assert old_refresh and csrf_1

    # Valid refresh rotates token
    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        headers={settings.csrf_header_name: csrf_1, "Origin": "http://localhost:3000"},
    )
    assert refresh_resp.status_code == 200
    new_access = refresh_resp.json()["access_token"]
    new_refresh = client.cookies.get(
        settings.refresh_cookie_name, path=settings.refresh_cookie_path
    )
    csrf_2 = client.cookies.get(settings.csrf_cookie_name)
    assert new_refresh and new_refresh != old_refresh
    assert csrf_2

    # Verify new access token works
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"}).status_code
        == 200
    )

    # Replay attack: reuse old rotated refresh token!
    client.cookies.set(
        settings.refresh_cookie_name,
        old_refresh,
        path=settings.refresh_cookie_path,
    )
    replay_resp = client.post(
        "/api/v1/auth/refresh",
        headers={settings.csrf_header_name: csrf_2, "Origin": "http://localhost:3000"},
    )
    assert replay_resp.status_code == 401

    # Session family must be revoked: new_access AND new_refresh are both rejected now!
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"}).status_code
        == 401
    )

    # New login (fresh client cookie jar) -> logout -> cookies cleared & session revoked
    client.cookies.clear()
    login_2 = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@tokomaju.id", "password": "OwnerPass123"},
    )
    access_2 = login_2.json()["access_token"]
    refresh_2 = client.cookies.get(settings.refresh_cookie_name, path=settings.refresh_cookie_path)
    csrf_3 = client.cookies.get(settings.csrf_cookie_name)
    assert refresh_2 and csrf_3

    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={settings.csrf_header_name: csrf_3, "Origin": "http://localhost:3000"},
    )
    assert logout_resp.status_code == 200
    assert (
        client.cookies.get(settings.refresh_cookie_name, path=settings.refresh_cookie_path) is None
    )
    assert client.cookies.get(settings.csrf_cookie_name) is None
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_2}"}).status_code
        == 401
    )

    # Replaying previously valid refresh/CSRF cookies after logout must also return 401
    client.cookies.set(settings.csrf_cookie_name, csrf_3, path="/")
    client.cookies.set(settings.refresh_cookie_name, refresh_2, path=settings.refresh_cookie_path)
    assert (
        client.post(
            "/api/v1/auth/refresh",
            headers={settings.csrf_header_name: csrf_3, "Origin": "http://localhost:3000"},
        ).status_code
        == 401
    )


@pytest.mark.unit
def test_refresh_expired_and_revoked_tokens_are_rejected(
    auth_env: tuple[TestClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, settings = auth_env
    _, user_id = _seed_store_and_user(db_manager)

    now = datetime.now(UTC)
    with db_manager.session_factory() as db:
        sess = UserSession(
            user_id=user_id,
            expires_at=now + timedelta(days=7),
            last_used_at=now,
        )
        db.add(sess)
        db.flush()

        expired_tok = RefreshToken(
            session_id=sess.id,
            token_hash=hash_refresh_token("expired-raw-refresh-token"),
            expires_at=now - timedelta(minutes=1),
        )
        revoked_tok = RefreshToken(
            session_id=sess.id,
            token_hash=hash_refresh_token("revoked-raw-refresh-token"),
            expires_at=now + timedelta(days=7),
            revoked_at=now - timedelta(minutes=1),
        )
        db.add_all([expired_tok, revoked_tok])
        db.commit()

    csrf_val = "test-csrf-token"
    client.cookies.set(settings.csrf_cookie_name, csrf_val, path="/")

    client.cookies.set(
        settings.refresh_cookie_name,
        "expired-raw-refresh-token",
        path=settings.refresh_cookie_path,
    )
    assert (
        client.post(
            "/api/v1/auth/refresh",
            headers={settings.csrf_header_name: csrf_val, "Origin": "http://localhost:3000"},
        ).status_code
        == 401
    )

    client.cookies.set(
        settings.refresh_cookie_name,
        "revoked-raw-refresh-token",
        path=settings.refresh_cookie_path,
    )
    assert (
        client.post(
            "/api/v1/auth/refresh",
            headers={settings.csrf_header_name: csrf_val, "Origin": "http://localhost:3000"},
        ).status_code
        == 401
    )


@pytest.mark.unit
def test_protected_endpoint_rejects_missing_invalid_expired_and_revoked_tokens(
    auth_env: tuple[TestClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, settings = auth_env
    store_id, user_id = _seed_store_and_user(db_manager)

    # No token
    assert client.get("/api/v1/auth/me").status_code == 401

    # Invalid token
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == 401
    )

    # Login to create real session
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@tokomaju.id", "password": "OwnerPass123"},
    )
    assert login_resp.status_code == 200

    # Expired access token
    expired_access, _ = create_access_token(
        user_id=user_id,
        session_id=uuid.uuid4(),
        role=UserRole.STORE_OWNER,
        store_id=store_id,
        settings=settings,
        expires_delta=timedelta(seconds=-5),
    )
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_access}"},
        ).status_code
        == 401
    )

    # Revoke active session in DB and confirm active access token is rejected
    active_access = login_resp.json()["access_token"]
    with db_manager.session_factory() as db:
        for sess in db.query(UserSession).all():
            sess.revoked_at = datetime.now(UTC)
        db.commit()

    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {active_access}"},
        ).status_code
        == 401
    )


@pytest.mark.unit
def test_csrf_protection_enforces_token_and_origin_on_cookie_endpoints(
    auth_env: tuple[TestClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, settings = auth_env
    _seed_store_and_user(db_manager)

    client.post(
        "/api/v1/auth/login",
        json={"email": "owner@tokomaju.id", "password": "OwnerPass123"},
    )
    csrf_val = client.cookies.get(settings.csrf_cookie_name)
    assert csrf_val

    # Missing CSRF header
    no_header = client.post("/api/v1/auth/refresh", headers={"Origin": "http://localhost:3000"})
    assert no_header.status_code == 403
    assert no_header.json()["error"]["code"] == "FORBIDDEN"

    # Mismatched CSRF header
    mismatch = client.post(
        "/api/v1/auth/refresh",
        headers={settings.csrf_header_name: "wrong-csrf", "Origin": "http://localhost:3000"},
    )
    assert mismatch.status_code == 403

    # Disallowed Origin on logout
    bad_origin = client.post(
        "/api/v1/auth/logout",
        headers={settings.csrf_header_name: csrf_val, "Origin": "https://evil.example.com"},
    )
    assert bad_origin.status_code == 403


@pytest.mark.unit
def test_login_and_refresh_rate_limiting_returns_429() -> None:
    client, db_manager, settings = _build_auth_test_app(login_limit=3, refresh_limit=2)
    _seed_store_and_user(db_manager)

    with client:
        for _ in range(3):
            resp = client.post(
                "/api/v1/auth/login",
                json={"email": "owner@tokomaju.id", "password": "WrongPassword1"},
            )
            assert resp.status_code == 401

        throttled = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@tokomaju.id", "password": "OwnerPass123"},
        )
        assert throttled.status_code == 429
        assert throttled.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

        csrf_val = "csrf-tok"
        client.cookies.set(settings.csrf_cookie_name, csrf_val, path="/")
        for _ in range(2):
            r = client.post(
                "/api/v1/auth/refresh",
                headers={settings.csrf_header_name: csrf_val, "Origin": "http://localhost:3000"},
            )
            assert r.status_code == 401

        refresh_throttled = client.post(
            "/api/v1/auth/refresh",
            headers={settings.csrf_header_name: csrf_val, "Origin": "http://localhost:3000"},
        )
        assert refresh_throttled.status_code == 429
        assert refresh_throttled.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


@pytest.mark.unit
def test_production_cookies_enforce_secure_flag() -> None:
    client, db_manager, settings = _build_auth_test_app(app_env="production")
    _seed_store_and_user(db_manager)

    with client:
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@tokomaju.id", "password": "OwnerPass123"},
        )
        assert resp.status_code == 200
        refresh_header = next(
            h
            for h in resp.headers.get_list("set-cookie")
            if h.startswith(f"{settings.refresh_cookie_name}=")
        )
        assert "Secure" in refresh_header
        assert "HttpOnly" in refresh_header
