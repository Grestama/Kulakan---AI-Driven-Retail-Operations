"""Reusable AuditService persisting sanitized domain activity logs (FR-037)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging.logger import request_id_ctx
from app.core.security.audit_events import emit_security_event
from app.core.security.sanitization import sanitize_log_value
from app.db.models.audit_log import AuditLog
from app.db.models.user import User


def _to_json_safe(value: Any) -> Any:
    """Convert non-JSON primitives (Decimal, UUID, date, datetime) recursively."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_to_json_safe(item) for item in value]
    return value


def _sanitize_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Recursively redact secrets/tokens/passwords before persisting JSON audit snapshots."""
    if payload is None:
        return None
    sanitized = sanitize_log_value(payload)
    safe = _to_json_safe(sanitized)
    return safe if isinstance(safe, dict) else {"value": safe}


class AuditService:
    """Transactional append-only activity log writer shared across all domain modules (FR-037)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._pending_log_events: list[dict[str, Any]] = []

    def _resolve_actor_role(
        self,
        actor_id: uuid.UUID | None,
        actor_role: str | None,
    ) -> str | None:
        if actor_role is not None:
            return actor_role
        if actor_id is None:
            return None
        user = self._session.get(User, actor_id)
        return user.role if user is not None else None

    @staticmethod
    def _resolve_correlation_id(correlation_id: str | None) -> str | None:
        if correlation_id:
            return correlation_id[:64]
        ctx_val = request_id_ctx.get()
        if ctx_val and ctx_val != "-":
            return ctx_val[:64]
        return None

    def record_event(
        self,
        *,
        store_id: uuid.UUID | None,
        actor_id: uuid.UUID | None,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        metadata: dict[str, Any] | None = None,
        actor_role: str | None = None,
        previous_value: dict[str, Any] | None = None,
        new_value: dict[str, Any] | None = None,
        correlation_id: str | None = None,
        flush: bool = True,
    ) -> AuditLog:
        """Stage a sanitized AuditLog entry in the active transaction; emit logs after commit."""
        safe_metadata = _sanitize_payload(metadata)
        safe_previous = _sanitize_payload(previous_value)
        safe_new = _sanitize_payload(new_value)
        resolved_role = self._resolve_actor_role(actor_id, actor_role)
        resolved_corr = self._resolve_correlation_id(correlation_id)

        entry = AuditLog(
            store_id=store_id,
            actor_id=actor_id,
            actor_role=resolved_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            previous_value=safe_previous,
            new_value=safe_new,
            metadata_json=safe_metadata,
            correlation_id=resolved_corr,
        )
        self._session.add(entry)
        if flush:
            self._session.flush()

        self._pending_log_events.append(
            {
                "event_type": action,
                "actor_user_id": actor_id,
                "store_id": store_id,
                "details": {
                    "actor_role": resolved_role,
                    "entity_type": entity_type,
                    "entity_id": str(entity_id),
                    "correlation_id": resolved_corr,
                    "previous_value": safe_previous,
                    "new_value": safe_new,
                    "metadata": safe_metadata,
                },
            }
        )
        return entry

    def emit_committed_events(self) -> None:
        """Emit queued structured security/audit log events strictly after DB commit succeeds."""
        pending = list(self._pending_log_events)
        self._pending_log_events.clear()
        for item in pending:
            emit_security_event(
                item["event_type"],
                outcome="success",
                actor_user_id=item["actor_user_id"],
                store_id=item["store_id"],
                details=item["details"],
            )

    def discard_pending_events(self) -> None:
        """Clear queued log events when a transaction rolls back so failed ops never log success."""
        self._pending_log_events.clear()
