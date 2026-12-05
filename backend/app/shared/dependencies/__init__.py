"""Shared FastAPI dependency providers package."""

from app.shared.dependencies.database import (
    get_db_manager,
    get_db_session,
    get_settings_dependency,
)

__all__ = [
    "get_db_manager",
    "get_db_session",
    "get_settings_dependency",
]
