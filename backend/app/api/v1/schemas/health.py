"""Health check response schemas."""

from typing import Literal

from pydantic import BaseModel


class DatabaseCheckStatus(BaseModel):
    """Database connectivity status for readiness checks."""

    status: Literal["up", "down"]
    latency_ms: float | None = None


class ReadinessChecks(BaseModel):
    """Dependency checks evaluated during readiness probes."""

    database: DatabaseCheckStatus


class LivenessResponse(BaseModel):
    """Response payload for liveness probe."""

    status: Literal["alive"]
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    """Response payload for readiness probe."""

    status: Literal["ready", "not_ready"]
    service: str
    version: str
    environment: str
    checks: ReadinessChecks
