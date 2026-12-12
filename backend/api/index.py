"""Vercel Python Serverless ASGI entrypoint for the Kulakan FastAPI backend."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode

from starlette.types import ASGIApp, Receive, Scope, Send

# Ensure `backend/` root is importable when Vercel loads `api/index.py`
_BACKEND_ROOT = str(Path(__file__).resolve().parent.parent)
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.main import app  # noqa: E402

_ENTRYPOINT_PATHS = frozenset({"/api/index.py", "/api/index"})


class _VercelRewritePathMiddleware:
    """Restore original request path when Vercel rewrites `/(.*)` to `/api/index.py`."""

    def __init__(self, asgi_app: ASGIApp) -> None:
        self.asgi_app = asgi_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.asgi_app(scope, receive, send)
            return

        raw_qs = scope.get("query_string", b"")
        query_pairs = parse_qsl(raw_qs.decode("latin-1"), keep_blank_values=True)
        vercel_path: str | None = None
        filtered_pairs: list[tuple[str, str]] = []
        for key, value in query_pairs:
            if key == "__vercel_path":
                if vercel_path is None:
                    vercel_path = value
            else:
                filtered_pairs.append((key, value))

        if vercel_path is not None:
            scope["query_string"] = urlencode(filtered_pairs, doseq=True).encode("ascii")

        current_path = scope.get("path", "/")
        if current_path in _ENTRYPOINT_PATHS:
            restored = vercel_path
            if restored is None:
                headers = dict(scope.get("headers", []))
                for hdr in (b"x-vercel-original-path", b"x-forwarded-uri", b"x-invoke-path"):
                    raw_hdr = headers.get(hdr)
                    if raw_hdr:
                        candidate = raw_hdr.decode("latin-1").split("?", 1)[0].strip()
                        if candidate and candidate not in _ENTRYPOINT_PATHS:
                            restored = candidate
                            break
            if not restored:
                restored = "/"
            if not restored.startswith("/"):
                restored = f"/{restored}"
            while restored.startswith("//"):
                restored = restored[1:]

            decoded_path = unquote(restored)
            scope["path"] = decoded_path
            scope["raw_path"] = restored.encode("utf-8", errors="ignore")

        await self.asgi_app(scope, receive, send)


if not getattr(app.state, "_vercel_rewrite_middleware_attached", False):
    app.add_middleware(_VercelRewritePathMiddleware)
    app.state._vercel_rewrite_middleware_attached = True

__all__ = ["app"]
