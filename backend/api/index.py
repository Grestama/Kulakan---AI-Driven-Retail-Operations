"""Vercel Python Serverless ASGI entrypoint for the Kulakan FastAPI backend."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure `backend/` root is importable when Vercel loads `api/index.py`
_BACKEND_ROOT = str(Path(__file__).resolve().parent.parent)
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.main import app  # noqa: E402

__all__ = ["app"]
