"""Database engine, connection pooling, session lifecycle, and health check utilities."""

import os
import time
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from app.core.config.settings import Settings
from app.core.logging.logger import get_logger
from app.core.security.sanitization import redact_sensitive_text
from app.shared.exceptions.base import DatabaseConnectionError

logger = get_logger("app.db")


@dataclass(frozen=True)
class DatabaseHealthStatus:
    """Structured result of a database readiness probe."""

    is_healthy: bool
    latency_ms: float | None = None


def create_db_engine(settings: Settings) -> Engine:
    """Create a configured SQLAlchemy engine for Supabase PostgreSQL or SQLite tests."""
    db_url = settings.sqlalchemy_database_url
    engine_kwargs: dict[str, Any] = {
        "echo": settings.database_echo,
    }

    if db_url.startswith("postgresql"):
        connect_args: dict[str, Any] = {
            "connect_timeout": settings.database_connect_timeout,
        }
        if settings.database_disable_prepared_statements:
            connect_args["prepare_threshold"] = None

        is_serverless = os.environ.get("VERCEL") == "1"
        if is_serverless:
            engine_kwargs.update(
                {
                    "poolclass": NullPool,
                    "connect_args": connect_args,
                }
            )
        else:
            engine_kwargs.update(
                {
                    "pool_pre_ping": True,
                    "pool_size": settings.database_pool_size,
                    "max_overflow": settings.database_max_overflow,
                    "pool_recycle": settings.database_pool_recycle,
                    "connect_args": connect_args,
                }
            )
    elif db_url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in db_url:
            engine_kwargs["poolclass"] = StaticPool

    engine = create_engine(db_url, **engine_kwargs)
    if db_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


class DatabaseManager:
    """Manages SQLAlchemy engine lifecycle, session creation, and readiness probes."""

    def __init__(self, settings: Settings, engine: Engine | None = None) -> None:
        self._settings = settings
        self._engine: Engine = engine or create_db_engine(settings)
        self._session_factory: sessionmaker[Session] = sessionmaker(
            bind=self._engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )

    @property
    def engine(self) -> Engine:
        """Return the underlying SQLAlchemy Engine."""
        return self._engine

    @property
    def session_factory(self) -> sessionmaker[Session]:
        """Return the configured SQLAlchemy sessionmaker."""
        return self._session_factory

    def get_session(self) -> Generator[Session, None, None]:
        """Provide a transactional database session with safe rollback and cleanup."""
        try:
            session = self._session_factory()
        except (OperationalError, InterfaceError) as exc:
            logger.error(
                "Failed to initialize database session",
                extra={"detail": redact_sensitive_text(str(exc))},
            )
            raise DatabaseConnectionError("Database connection failed.") from exc

        try:
            yield session
        except (OperationalError, InterfaceError) as exc:
            session.rollback()
            logger.error(
                "Database operational error during session",
                extra={"detail": redact_sensitive_text(str(exc))},
            )
            raise DatabaseConnectionError("Database connection failed.") from exc
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def check_connection(self) -> DatabaseHealthStatus:
        """Execute a lightweight connectivity probe against the configured database."""
        start = time.perf_counter()
        try:
            with self._engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return DatabaseHealthStatus(is_healthy=True, latency_ms=latency_ms)
        except Exception as exc:
            logger.error(
                "Database readiness check failed",
                extra={
                    "target": self._settings.masked_database_url,
                    "exception_type": type(exc).__name__,
                    "detail": redact_sensitive_text(str(exc)),
                },
            )
            return DatabaseHealthStatus(is_healthy=False, latency_ms=None)

    def dispose(self) -> None:
        """Dispose all pooled database connections on shutdown."""
        self._engine.dispose()
