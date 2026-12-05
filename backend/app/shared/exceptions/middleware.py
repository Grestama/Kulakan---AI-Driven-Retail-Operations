"""ASGI middleware for catching unhandled exceptions inside CORS and logging layers."""

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging.logger import get_logger
from app.shared.exceptions.handlers import _build_error_payload

logger = get_logger("app.exceptions")


class UnhandledExceptionMiddleware:
    """Catch unhandled server errors inside outer middleware so headers and request IDs survive."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def wrapped_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, wrapped_send)
        except Exception as exc:
            logger.exception(
                "Unhandled server exception",
                extra={
                    "exception_type": type(exc).__name__,
                    "path": scope.get("path", "/"),
                },
            )
            if response_started:
                raise

            response = JSONResponse(
                status_code=500,
                content=_build_error_payload(
                    code="INTERNAL_SERVER_ERROR",
                    message="An unexpected internal error occurred.",
                ),
            )
            await response(scope, receive, send)
