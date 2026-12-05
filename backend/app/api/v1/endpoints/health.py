"""Health check endpoints for application liveness and database readiness."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.v1.schemas.health import (
    DatabaseCheckStatus,
    LivenessResponse,
    ReadinessChecks,
    ReadinessResponse,
)
from app.core.config.settings import Settings
from app.db.session import DatabaseManager
from app.shared.dependencies.database import get_db_manager, get_settings_dependency

router = APIRouter()


@router.get(
    "/live",
    response_model=LivenessResponse,
    status_code=status.HTTP_200_OK,
    summary="Application liveness check",
)
def check_liveness(
    settings: Settings = Depends(get_settings_dependency),
) -> LivenessResponse:
    """Confirm that the FastAPI application process is alive and responsive."""
    return LivenessResponse(
        status="alive",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    status_code=status.HTTP_200_OK,
    responses={503: {"model": ReadinessResponse, "description": "Database unavailable"}},
    summary="Application and database readiness check",
)
def check_readiness(
    settings: Settings = Depends(get_settings_dependency),
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> ReadinessResponse | JSONResponse:
    """Verify application readiness including Supabase PostgreSQL connectivity."""
    db_health = db_manager.check_connection()

    payload = ReadinessResponse(
        status="ready" if db_health.is_healthy else "not_ready",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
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
