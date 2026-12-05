"""Unit tests for FastAPI core, health endpoints, CORS, and error handling."""

import uuid

import pytest
from fastapi import Query
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.config.settings import Settings
from app.core.logging.middleware import _resolve_request_id
from app.db.session import DatabaseManager
from app.main import create_app
from app.shared.exceptions.base import NotFoundError
from tests.fixtures.database import FakeDatabaseManager


@pytest.mark.unit
def test_root_and_liveness_endpoints(healthy_client: TestClient) -> None:
    root_resp = healthy_client.get("/")
    assert root_resp.status_code == 200
    assert root_resp.json() == {
        "service": "Kulakan Test API",
        "version": "0.1.0",
        "environment": "test",
        "api_prefix": "/api/v1",
        "docs_enabled": True,
    }

    live_resp = healthy_client.get("/api/v1/health/live")
    assert live_resp.status_code == 200
    assert live_resp.json()["status"] == "alive"
    assert "x-request-id" in live_resp.headers
    assert live_resp.headers["x-content-type-options"] == "nosniff"
    assert live_resp.headers["x-frame-options"] == "DENY"


@pytest.mark.unit
def test_readiness_endpoint_healthy_and_unhealthy(
    healthy_client: TestClient,
    unhealthy_client: TestClient,
) -> None:
    ok_resp = healthy_client.get("/api/v1/health/ready")
    assert ok_resp.status_code == 200
    ok_body = ok_resp.json()
    assert ok_body["status"] == "ready"
    assert ok_body["checks"]["database"]["status"] == "up"
    assert ok_body["checks"]["database"]["latency_ms"] == 1.25

    fail_resp = unhealthy_client.get("/api/v1/health/ready")
    assert fail_resp.status_code == 503
    fail_body = fail_resp.json()
    assert fail_body["status"] == "not_ready"
    assert fail_body["checks"]["database"]["status"] == "down"
    assert "super-secret-db-pass" not in fail_resp.text
    assert "SELECT" not in fail_resp.text


@pytest.mark.unit
def test_docs_disabled_in_production() -> None:
    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        debug=False,
        cors_origins=["https://kulakan.id"],
        secret_key="production-safe-random-secret-value",
        database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
    )
    app = create_app(settings=prod_settings, db_manager=FakeDatabaseManager(healthy=True))
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/api/v1/openapi.json").status_code == 404


@pytest.mark.unit
def test_cors_allows_configured_origin_and_blocks_others(healthy_client: TestClient) -> None:
    allowed = healthy_client.get(
        "/api/v1/health/live",
        headers={"Origin": "http://localhost:3000"},
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"

    blocked = healthy_client.get(
        "/api/v1/health/live",
        headers={"Origin": "https://unauthorized.example.com"},
    )
    assert blocked.status_code == 200
    assert "access-control-allow-origin" not in blocked.headers


@pytest.mark.unit
def test_centralized_exception_handlers_format_errors_consistently(
    test_settings: Settings,
) -> None:
    non_debug_settings = test_settings.model_copy(update={"debug": False})
    app = create_app(settings=non_debug_settings, db_manager=FakeDatabaseManager(healthy=True))

    @app.get("/_test/app-error")
    def trigger_app_error() -> None:
        raise NotFoundError("Sample resource was not found.")

    @app.get("/_test/validation")
    def trigger_validation(limit: int = Query(..., ge=1)) -> dict[str, int]:
        return {"limit": limit}

    @app.get("/_test/db-error")
    def trigger_db_error() -> None:
        raise OperationalError(
            "SELECT 1",
            {},
            Exception(
                "FATAL: password authentication failed for postgresql://postgres:secret@host/db"
            ),
        )

    @app.get("/_test/unhandled")
    def trigger_unhandled() -> None:
        raise RuntimeError("Internal traceback detail with secret=my-secret-value")

    with TestClient(app, raise_server_exceptions=False) as client:
        not_found = client.get("/non-existent-route", headers={"X-Request-ID": "req-404"})
        assert not_found.status_code == 404
        assert not_found.json()["error"]["code"] == "NOT_FOUND"
        assert not_found.json()["request_id"] == "req-404"

        app_err = client.get("/_test/app-error")
        assert app_err.status_code == 404
        assert app_err.json()["error"]["code"] == "NOT_FOUND"

        val_err = client.get("/_test/validation?limit=0")
        assert val_err.status_code == 422
        assert val_err.json()["error"]["code"] == "VALIDATION_ERROR"
        assert isinstance(val_err.json()["error"]["details"], list)

        db_err = client.get("/_test/db-error")
        assert db_err.status_code == 503
        assert db_err.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert "secret" not in db_err.text
        assert "SELECT 1" not in db_err.text

        unhandled = client.get(
            "/_test/unhandled",
            headers={"X-Request-ID": "req-500", "Origin": "http://localhost:3000"},
        )
        assert unhandled.status_code == 500
        assert unhandled.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert unhandled.json()["request_id"] == "req-500"
        assert unhandled.headers.get("x-request-id") == "req-500"
        assert unhandled.headers.get("x-content-type-options") == "nosniff"
        assert unhandled.headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert "RuntimeError" not in unhandled.text
        assert "Traceback" not in unhandled.text
        assert "my-secret-value" not in unhandled.text


@pytest.mark.unit
def test_unhandled_exception_keeps_json_envelope_and_headers_even_when_debug_true(
    test_settings: Settings,
) -> None:
    debug_settings = test_settings.model_copy(update={"debug": True})
    app = create_app(settings=debug_settings, db_manager=FakeDatabaseManager(healthy=True))

    @app.get("/_test/debug-boom")
    def trigger_debug_boom() -> None:
        raise RuntimeError("Debug boom secret=my-secret-value")

    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get(
            "/_test/debug-boom",
            headers={"X-Request-ID": "req-debug-500", "Origin": "http://localhost:3000"},
        )
        assert resp.status_code == 500
        assert resp.json() == {
            "status": "error",
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected internal error occurred.",
                "details": None,
            },
            "request_id": "req-debug-500",
        }
        assert resp.headers.get("x-request-id") == "req-debug-500"
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert "Traceback" not in resp.text
        assert "my-secret-value" not in resp.text

        disallowed_origin_resp = client.get(
            "/_test/debug-boom",
            headers={"X-Request-ID": "req-evil-500", "Origin": "https://evil.example.com"},
        )
        assert disallowed_origin_resp.status_code == 500
        assert disallowed_origin_resp.headers.get("x-request-id") == "req-evil-500"
        assert disallowed_origin_resp.headers.get("x-content-type-options") == "nosniff"
        assert "access-control-allow-origin" not in disallowed_origin_resp.headers


@pytest.mark.unit
def test_lifespan_reuses_single_database_manager_and_disposes_on_shutdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispose_calls: list[int] = []
    original_dispose = DatabaseManager.dispose

    def tracked_dispose(self: DatabaseManager) -> None:
        dispose_calls.append(id(self.engine))
        original_dispose(self)

    monkeypatch.setattr(DatabaseManager, "dispose", tracked_dispose)

    settings = Settings(
        _env_file=None,
        database_url="sqlite:///:memory:",
    )
    app = create_app(settings=settings)
    db_before = app.state.db
    engine_before = db_before.engine

    with TestClient(app) as client:
        assert app.state.db is db_before
        assert app.state.db.engine is engine_before
        assert client.get("/api/v1/health/ready").status_code == 200

    assert dispose_calls == [id(engine_before)]

    # Verify application can be cleanly recreated and started again after shutdown.
    restarted_app = create_app(settings=settings)
    with TestClient(restarted_app) as client:
        assert client.get("/api/v1/health/ready").status_code == 200


@pytest.mark.unit
def test_request_id_header_is_validated_and_bounded(healthy_client: TestClient) -> None:
    valid_resp = healthy_client.get(
        "/api/v1/health/live",
        headers={"X-Request-ID": "trace.req_01-ok"},
    )
    assert valid_resp.headers.get("x-request-id") == "trace.req_01-ok"

    for invalid_header in ("", "   ", "A" * 500, "bad id with spaces"):
        resp = healthy_client.get(
            "/api/v1/health/live",
            headers={"X-Request-ID": invalid_header},
        )
        generated = resp.headers.get("x-request-id", "")
        assert str(uuid.UUID(generated)) == generated


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw_header",
    [
        None,
        b"",
        b"   ",
        b"A" * 65,
        b"req-1\r\nX-Injected: evil",
        b"req\x00\x07id",
        "req-\U0001f680-id".encode(),
    ],
)
def test_resolve_request_id_rejects_crlf_control_chars_unicode_and_oversized_values(
    raw_header: bytes | None,
) -> None:
    resolved = _resolve_request_id(raw_header)
    assert str(uuid.UUID(resolved)) == resolved
