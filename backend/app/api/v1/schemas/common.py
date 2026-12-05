"""Common API response and error schemas."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Structured error payload exposed by centralized exception handlers."""

    code: str
    message: str
    details: Any = None


class ErrorResponse(BaseModel):
    """Standardized API error envelope."""

    status: Literal["error"] = "error"
    error: ErrorDetail
    request_id: str = Field(default="-")


class RootServiceResponse(BaseModel):
    """Service metadata returned by the root endpoint."""

    service: str
    version: str
    environment: str
    api_prefix: str
    docs_enabled: bool
