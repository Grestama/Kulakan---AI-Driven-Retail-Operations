"""Version 1 Read-Only Activity Logging / Audit Trail endpoints (/api/v1/audit-logs — FR-037).

Audit records are strictly append-only; no PUT, PATCH, or DELETE endpoints are exposed.
"""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.audit.query_service import AuditQueryService
from app.modules.audit.schemas import (
    AuditLogListResponse,
    AuditLogResponse,
    DecisionLogListResponse,
)
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_audit_read = require_permissions(Permission.AUDIT_READ)


@router.get(
    "",
    response_model=AuditLogListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_audit_logs(
    actor_id: uuid.UUID | None = Query(default=None),
    actor_role: str | None = Query(default=None),
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    entity_id: uuid.UUID | None = Query(default=None),
    correlation_id: str | None = Query(default=None),
    period_start: date | None = Query(default=None),
    period_end: date | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_audit_read),
    db: Session = Depends(get_db_session),
) -> AuditLogListResponse:
    """List immutable store activity audit logs with actor, action, entity, and period filters."""
    service = AuditQueryService(db)
    return service.list_audit_logs(
        actor,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        correlation_id=correlation_id,
        period_start=period_start,
        period_end=period_end,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/decision-log",
    response_model=DecisionLogListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_decision_log(
    category: str | None = Query(default=None),
    entity_id: uuid.UUID | None = Query(default=None),
    period_start: date | None = Query(default=None),
    period_end: date | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_audit_read),
    db: Session = Depends(get_db_session),
) -> DecisionLogListResponse:
    """List structured append-only Decision Log events across receipt, batch & stock lifecycles."""
    service = AuditQueryService(db)
    return service.list_decision_log(
        actor,
        category=category,
        entity_id=entity_id,
        period_start=period_start,
        period_end=period_end,
        offset=offset,
        limit=limit,
        store_id=store_id,
    )


@router.get(
    "/{audit_log_id}",
    response_model=AuditLogResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_audit_log(
    audit_log_id: uuid.UUID,
    actor: AuthContext = Depends(_require_audit_read),
    db: Session = Depends(get_db_session),
) -> AuditLogResponse:
    """Retrieve a single immutable store activity audit log entry."""
    service = AuditQueryService(db)
    return service.get_audit_log(actor, audit_log_id)
