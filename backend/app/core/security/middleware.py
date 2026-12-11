"""ASGI security response headers middleware."""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (b"x-permitted-cross-domain-policies", b"none"),
)
_NO_STORE_PATH_PREFIXES: tuple[str, ...] = (
    "/auth/",
    "/ocr",
    "/payments",
    "/financial",
    "/audit-logs",
    "/whatsapp",
    "/recipes",
    "/consumption",
    "/waste",
    "/stock-counts",
    "/procurement",
    "/purchases",
    "/traceability",
)
_HSTS_HEADER: tuple[bytes, bytes] = (
    b"strict-transport-security",
    b"max-age=31536000; includeSubDomains",
)


class SecurityHeadersMiddleware:
    """Attach baseline defensive HTTP security headers to every HTTP response."""

    def __init__(self, app: ASGIApp, *, enable_hsts: bool = False) -> None:
        self.app = app
        self.enable_hsts = enable_hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_path: str = scope.get("path", "")

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing_names = {name.lower() for name, _ in headers}
                for header_name, header_value in _SECURITY_HEADERS:
                    if header_name not in existing_names:
                        headers.append((header_name, header_value))
                        existing_names.add(header_name)
                if self.enable_hsts and _HSTS_HEADER[0] not in existing_names:
                    headers.append(_HSTS_HEADER)
                    existing_names.add(_HSTS_HEADER[0])
                if (
                    any(marker in request_path for marker in _NO_STORE_PATH_PREFIXES)
                    and b"cache-control" not in existing_names
                ):
                    headers.append((b"cache-control", b"no-store"))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_security_headers)
