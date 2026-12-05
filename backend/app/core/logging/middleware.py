"""ASGI middleware for request correlation IDs and lifecycle logging."""

import re
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging.logger import get_logger, request_id_ctx

logger = get_logger("app.http")

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _resolve_request_id(raw_header: bytes | None) -> str:
    """Validate an incoming ASCII X-Request-ID or generate a fresh UUID4."""
    if raw_header:
        try:
            candidate = raw_header.decode("ascii").strip()
        except UnicodeDecodeError:
            return str(uuid.uuid4())
        if _REQUEST_ID_PATTERN.fullmatch(candidate):
            return candidate
    return str(uuid.uuid4())


class RequestLoggingMiddleware:
    """Assign `X-Request-ID` and log HTTP request completion safely."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        request_id = _resolve_request_id(headers.get(b"x-request-id"))
        token = request_id_ctx.set(request_id)

        method = scope.get("method", "UNKNOWN")
        path = scope.get("path", "/")
        status_code = 500
        start_time = time.perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                resp_headers = [
                    (k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"
                ]
                resp_headers.append((b"x-request-id", request_id.encode("latin-1")))
                message["headers"] = resp_headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.info(
                "HTTP request completed",
                extra={
                    "method": method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            request_id_ctx.reset(token)
