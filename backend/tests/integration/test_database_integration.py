"""Optional live Supabase PostgreSQL integration tests.

Skipped by default so CI and local offline development do not require
production/staging Supabase credentials. Enable explicitly with:
    RUN_DB_INTEGRATION_TESTS=true
"""

import os

import pytest
from fastapi.testclient import TestClient

from app.core.config.settings import get_settings
from app.main import create_app

_RUN_LIVE_DB = os.getenv("RUN_DB_INTEGRATION_TESTS", "").strip().lower() == "true"


@pytest.mark.integration
@pytest.mark.skipif(
    not _RUN_LIVE_DB,
    reason=(
        "Set RUN_DB_INTEGRATION_TESTS=true with a valid DATABASE_URL to run live Supabase checks."
    ),
)
def test_live_supabase_readiness_endpoint() -> None:
    get_settings.cache_clear()
    app = create_app(settings=get_settings())
    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ready"
        assert body["checks"]["database"]["status"] == "up"
