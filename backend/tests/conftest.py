"""Shared pytest fixtures for Kulakan backend unit and integration tests."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config.settings import Settings
from app.main import create_app
from tests.fixtures.database import FakeDatabaseManager


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test Settings without relying on a local `.env` file."""
    return Settings(
        _env_file=None,
        app_name="Kulakan Test API",
        app_env="test",
        debug=True,
        api_v1_prefix="/api/v1",
        cors_origins=["http://localhost:3000"],
        database_url="postgresql+psycopg://postgres:super-secret-db-pass@db.example.supabase.co:5432/postgres?sslmode=require",
        log_level="INFO",
        secret_key="test-only-secret-key",
    )


@pytest.fixture
def healthy_client(test_settings: Settings) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by a healthy FakeDatabaseManager."""
    app = create_app(settings=test_settings, db_manager=FakeDatabaseManager(healthy=True))
    with TestClient(app) as client:
        yield client


@pytest.fixture
def unhealthy_client(test_settings: Settings) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by an unhealthy FakeDatabaseManager."""
    app = create_app(settings=test_settings, db_manager=FakeDatabaseManager(healthy=False))
    with TestClient(app) as client:
        yield client
