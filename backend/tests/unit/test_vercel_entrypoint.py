"""Unit tests for the Vercel Python Serverless ASGI entrypoint."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.index import app


@pytest.mark.unit
def test_vercel_entrypoint_restores_rewritten_paths() -> None:
    assert isinstance(app, FastAPI)

    client = TestClient(app)

    for direct_path in ("/", "/health", "/api/v1/health/live"):
        res = client.get(direct_path)
        assert res.status_code == 200, (
            f"Expected 200 on direct {direct_path}, got {res.status_code}"
        )

    for rewritten_url in (
        "/api/index.py?__vercel_path=/",
        "/api/index.py?__vercel_path=/health",
        "/api/index.py?__vercel_path=/api/v1/health/live",
        "/api/index.py?__vercel_path=/api/v1/health/live&probe=1",
    ):
        res = client.get(rewritten_url)
        assert res.status_code == 200, (
            f"Expected 200 on rewritten {rewritten_url}, got {res.status_code}: {res.text}"
        )

    header_fallback = client.get(
        "/api/index.py",
        headers={"x-vercel-original-path": "/api/v1/health/live"},
    )
    assert header_fallback.status_code == 200
