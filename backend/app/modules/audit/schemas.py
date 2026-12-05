"""Pydantic v2 response schemas for immutable Activity Logging / Audit Trail API (FR-037)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditLogResponse(BaseModel):
    """Immutable audit log record exposed to authorized store stakeholders."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID | None
    actor_id: uuid.UUID | None
    actor_role: str | None
    action: str
    entity_type: str
    entity_id: uuid.UUID
    previous_value: dict[str, Any] | None
    new_value: dict[str, Any] | None
    metadata: dict[str, Any] | None
    correlation_id: str | None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    """Paginated immutable audit trail response."""

    items: list[AuditLogResponse]
    total: int
    offset: int
    limit: int
