"""Reusable fake database managers and session helpers for isolated unit tests."""

from collections.abc import Generator
from unittest.mock import MagicMock

from sqlalchemy.orm import Session

from app.db.session import DatabaseHealthStatus
from app.shared.exceptions.base import DatabaseConnectionError


class FakeDatabaseManager:
    """In-memory mock DatabaseManager avoiding external network/DB calls in unit tests."""

    def __init__(self, *, healthy: bool = True, latency_ms: float | None = 1.25) -> None:
        self.healthy = healthy
        self.latency_ms = latency_ms if healthy else None
        self.disposed = False

    def check_connection(self) -> DatabaseHealthStatus:
        return DatabaseHealthStatus(is_healthy=self.healthy, latency_ms=self.latency_ms)

    def get_session(self) -> Generator[Session, None, None]:
        if not self.healthy:
            raise DatabaseConnectionError("Database connection failed.")
        yield MagicMock(spec=Session)

    def dispose(self) -> None:
        self.disposed = True
