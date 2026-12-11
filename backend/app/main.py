"""Kulakan FastAPI application factory and core infrastructure wiring."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_v1_router
from app.api.v1.schemas.common import RootServiceResponse
from app.api.v1.schemas.health import (
    DatabaseCheckStatus,
    LivenessResponse,
    ReadinessChecks,
    ReadinessResponse,
)
from app.core.config.settings import Settings, get_settings
from app.core.logging.logger import configure_logging, get_logger
from app.core.logging.middleware import RequestLoggingMiddleware
from app.core.security.middleware import SecurityHeadersMiddleware
from app.core.security.rate_limit import InMemoryRateLimiter
from app.db.session import DatabaseManager
from app.modules.notifications.daily_expiry_scheduler import DailyExpiryMonitoringScheduler
from app.shared.exceptions.handlers import register_exception_handlers
from app.shared.exceptions.middleware import UnhandledExceptionMiddleware

logger = get_logger("app.main")


def create_app(
    settings: Settings | None = None,
    db_manager: DatabaseManager | None = None,
) -> FastAPI:
    """Create and configure the Kulakan FastAPI application instance."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)
    resolved_db_manager = db_manager or DatabaseManager(app_settings)
    rate_limiter = InMemoryRateLimiter()
    is_vercel_serverless = os.environ.get("VERCEL") == "1"
    daily_expiry_scheduler = DailyExpiryMonitoringScheduler(
        resolved_db_manager,
        enabled=(app_settings.app_env != "test" and not is_vercel_serverless),
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.settings = app_settings
        application.state.db = resolved_db_manager
        application.state.rate_limiter = rate_limiter
        application.state.daily_expiry_scheduler = daily_expiry_scheduler
        logger.info(
            "Starting Kulakan backend",
            extra={
                "service": app_settings.app_name,
                "version": app_settings.app_version,
                "environment": app_settings.app_env,
                "database_target": app_settings.masked_database_url,
                "ai_inference_enabled": app_settings.ai_inference_enabled,
            },
        )
        daily_expiry_scheduler.start()
        try:
            yield
        finally:
            logger.info("Shutting down Kulakan backend")
            await daily_expiry_scheduler.stop()
            resolved_db_manager.dispose()

    docs_url = "/docs" if app_settings.docs_enabled else None
    redoc_url = "/redoc" if app_settings.docs_enabled else None
    openapi_url = (
        f"{app_settings.api_v1_prefix}/openapi.json" if app_settings.docs_enabled else None
    )

    # Keep Starlette's ServerErrorMiddleware in non-debug mode so unhandled errors
    # never leak plain-text stack traces and always use the standardized JSON envelope.
    application = FastAPI(
        title=app_settings.app_name,
        description=app_settings.app_description,
        version=app_settings.app_version,
        debug=False,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    application.state.settings = app_settings
    application.state.db = resolved_db_manager
    application.state.rate_limiter = rate_limiter
    application.state.daily_expiry_scheduler = daily_expiry_scheduler

    cors_allow_headers = list(
        dict.fromkeys(
            [
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "X-Request-ID",
                app_settings.csrf_header_name,
            ]
        )
    )

    # Starlette executes add_middleware in LIFO order:
    # RequestLoggingMiddleware -> SecurityHeadersMiddleware -> CORSMiddleware
    # -> GZipMiddleware -> UnhandledExceptionMiddleware -> ExceptionMiddleware/Router.
    application.add_middleware(UnhandledExceptionMiddleware)
    application.add_middleware(GZipMiddleware, minimum_size=1024)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=app_settings.cors_allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=cors_allow_headers,
    )
    application.add_middleware(
        SecurityHeadersMiddleware,
        enable_hsts=app_settings.app_env in {"staging", "production"},
    )
    application.add_middleware(RequestLoggingMiddleware)

    register_exception_handlers(application)

    @application.get("/", response_model=RootServiceResponse, tags=["Meta"])
    def read_root() -> RootServiceResponse:
        """Return basic non-sensitive service metadata."""
        return RootServiceResponse(
            service=app_settings.app_name,
            version=app_settings.app_version,
            environment=app_settings.app_env,
            api_prefix=app_settings.api_v1_prefix,
            docs_enabled=app_settings.docs_enabled,
        )

    @application.get("/health", response_model=LivenessResponse, tags=["Health"])
    def root_health_liveness() -> LivenessResponse:
        """Root liveness probe alias for hosting platforms and container health checks (no AI)."""
        return LivenessResponse(
            status="alive",
            service=app_settings.app_name,
            version=app_settings.app_version,
            environment=app_settings.app_env,
        )

    @application.get(
        "/ready",
        response_model=ReadinessResponse,
        responses={503: {"model": ReadinessResponse, "description": "Database unavailable"}},
        tags=["Health"],
    )
    def root_health_readiness() -> ReadinessResponse | JSONResponse:
        """Root readiness probe alias verifying database connectivity without AI execution."""
        db_health = resolved_db_manager.check_connection()
        payload = ReadinessResponse(
            status="ready" if db_health.is_healthy else "not_ready",
            service=app_settings.app_name,
            version=app_settings.app_version,
            environment=app_settings.app_env,
            checks=ReadinessChecks(
                database=DatabaseCheckStatus(
                    status="up" if db_health.is_healthy else "down",
                    latency_ms=db_health.latency_ms,
                )
            ),
        )
        if not db_health.is_healthy:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content=payload.model_dump(),
            )
        return payload

    application.include_router(api_v1_router, prefix=app_settings.api_v1_prefix)
    return application


def __getattr__(name: str) -> FastAPI:
    """Lazily instantiate the default ASGI `app` when accessed by Uvicorn."""
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
