"""Centralized FastAPI exception handlers returning standardized JSON responses."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging.logger import get_logger, request_id_ctx
from app.core.security.sanitization import redact_sensitive_text
from app.shared.exceptions.base import AppException

logger = get_logger("app.exceptions")

_HTTP_STATUS_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMIT_EXCEEDED",
    500: "INTERNAL_SERVER_ERROR",
    502: "BAD_GATEWAY",
    503: "SERVICE_UNAVAILABLE",
    504: "GATEWAY_TIMEOUT",
}


def _build_error_payload(
    *,
    code: str,
    message: str,
    details: Any = None,
) -> dict[str, Any]:
    return {
        "status": "error",
        "error": {
            "code": code,
            "message": redact_sensitive_text(message),
            "details": details,
        },
        "request_id": request_id_ctx.get(),
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized exception handlers on the FastAPI application."""

    @app.exception_handler(AppException)
    async def handle_app_exception(request: Request, exc: AppException) -> JSONResponse:
        logger.warning(
            "Handled application exception",
            extra={
                "error_code": exc.error_code,
                "status_code": exc.status_code,
                "path": request.url.path,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=_build_error_payload(
                code=exc.error_code,
                message=exc.message,
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_exception(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        normalized_errors = [
            {
                "loc": list(err.get("loc", ())),
                "msg": redact_sensitive_text(str(err.get("msg", "Invalid input"))),
                "type": str(err.get("type", "value_error")),
            }
            for err in exc.errors()
        ]
        logger.info(
            "Request validation failed",
            extra={"path": request.url.path, "error_count": len(normalized_errors)},
        )
        return JSONResponse(
            status_code=422,
            content=_build_error_payload(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                details=normalized_errors,
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_STATUS_CODES.get(exc.status_code, f"HTTP_{exc.status_code}")
        detail = exc.detail if isinstance(exc.detail, str) else "HTTP error occurred."
        return JSONResponse(
            status_code=exc.status_code,
            content=_build_error_payload(code=code, message=detail),
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_sqlalchemy_exception(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        is_connection_issue = isinstance(exc, (OperationalError, InterfaceError))
        status_code = 503 if is_connection_issue else 500
        error_code = "DATABASE_UNAVAILABLE" if is_connection_issue else "DATABASE_ERROR"
        public_message = (
            "Database service is currently unavailable."
            if is_connection_issue
            else "A database error occurred while processing the request."
        )
        logger.error(
            "Database exception intercepted",
            extra={
                "error_code": error_code,
                "exception_type": type(exc).__name__,
                "path": request.url.path,
            },
        )
        return JSONResponse(
            status_code=status_code,
            content=_build_error_payload(code=error_code, message=public_message),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server exception",
            extra={"exception_type": type(exc).__name__, "path": request.url.path},
        )
        return JSONResponse(
            status_code=500,
            content=_build_error_payload(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred.",
            ),
        )
