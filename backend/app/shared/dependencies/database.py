"""FastAPI dependency providers for settings and database sessions."""

from collections.abc import Generator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.db.session import DatabaseManager


def get_settings_dependency(request: Request) -> Settings:
    """Retrieve the active application Settings from FastAPI state."""
    return request.app.state.settings


def get_db_manager(request: Request) -> DatabaseManager:
    """Retrieve the active DatabaseManager from FastAPI state."""
    return request.app.state.db


def get_db_session(
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy Session per HTTP request."""
    yield from db_manager.get_session()
