"""Read-only Activity Logging / Audit Trail Query Service (Phase 12 — FR-037)."""

import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.db.models.audit_log import AuditLog
from app.db.models.store import Store
from app.modules.audit.schemas import AuditLogListResponse, AuditLogResponse
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, resolve_timezone
from app.shared.exceptions.base import AppException, ForbiddenError, NotFoundError


class InvalidAuditFilterError(AppException):
    """Raised when audit log filter parameters are invalid."""

    status_code = 422
    error_code = "INVALID_AUDIT_FILTER"


def to_audit_log_response(entry: AuditLog) -> AuditLogResponse:
    """Serialize ORM AuditLog into immutable public audit trail DTO."""
    return AuditLogResponse(
        id=entry.id,
        store_id=entry.store_id,
        actor_id=entry.actor_id,
        actor_role=entry.actor_role,
        action=entry.action,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        previous_value=entry.previous_value,
        new_value=entry.new_value,
        metadata=entry.metadata_json,
        correlation_id=entry.correlation_id,
        created_at=entry.created_at,
    )


class AuditQueryService:
    """Strictly read-only query service over append-only ``audit_logs`` (no mutation endpoints)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_audit_logs(
        self,
        actor: AuthContext,
        *,
        actor_id: uuid.UUID | None = None,
        actor_role: str | None = None,
        action: str | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        correlation_id: str | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
    ) -> AuditLogListResponse:
        """Query store-scoped immutable audit logs with RBAC and date-range filtering."""
        if not actor.has_permission(Permission.AUDIT_READ):
            raise ForbiddenError("Insufficient permissions to view store activity audit logs.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)

        if period_start is not None and period_end is not None and period_end < period_start:
            raise InvalidAuditFilterError("period_end tidak boleh lebih awal dari period_start.")

        store = self._session.get(Store, scoped_store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        tz = resolve_timezone(tz_name)

        filters = [AuditLog.store_id == scoped_store_id]
        if actor_id is not None:
            filters.append(AuditLog.actor_id == actor_id)
        if actor_role is not None and actor_role.strip():
            filters.append(AuditLog.actor_role == actor_role.strip())
        if action is not None and action.strip():
            filters.append(AuditLog.action == action.strip())
        if entity_type is not None and entity_type.strip():
            filters.append(AuditLog.entity_type == entity_type.strip())
        if entity_id is not None:
            filters.append(AuditLog.entity_id == entity_id)
        if correlation_id is not None and correlation_id.strip():
            filters.append(AuditLog.correlation_id == correlation_id.strip())
        if period_start is not None:
            start_utc = datetime.combine(period_start, time.min, tzinfo=tz).astimezone(UTC)
            filters.append(AuditLog.created_at >= start_utc)
        if period_end is not None:
            end_utc = datetime.combine(
                period_end + timedelta(days=1), time.min, tzinfo=tz
            ).astimezone(UTC)
            filters.append(AuditLog.created_at < end_utc)

        total = int(self._session.scalar(select(func.count(AuditLog.id)).where(*filters)) or 0)
        stmt = (
            select(AuditLog)
            .where(*filters)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
        items = list(self._session.scalars(stmt).all())
        return AuditLogListResponse(
            items=[to_audit_log_response(row) for row in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_audit_log(
        self,
        actor: AuthContext,
        audit_log_id: uuid.UUID,
    ) -> AuditLogResponse:
        """Fetch a single store-scoped immutable audit record."""
        if not actor.has_permission(Permission.AUDIT_READ):
            raise ForbiddenError("Insufficient permissions to view store activity audit logs.")
        entry = self._session.get(AuditLog, audit_log_id)
        if entry is None:
            raise NotFoundError("Audit log record was not found.")
        if entry.store_id is None:
            raise ForbiddenError("Platform-level audit records are outside store scope.")
        assert_same_store(actor, entry.store_id)
        return to_audit_log_response(entry)
