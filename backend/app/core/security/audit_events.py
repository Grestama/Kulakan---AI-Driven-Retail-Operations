"""Lightweight structured security event emitter prepared for Phase 8 AuditLog."""

import uuid
from typing import Any

from app.core.logging.logger import get_logger
from app.core.security.sanitization import sanitize_log_value

audit_logger = get_logger("app.security.audit")


def emit_security_event(
    event_type: str,
    *,
    outcome: str,
    actor_user_id: uuid.UUID | None = None,
    target_user_id: uuid.UUID | None = None,
    store_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Emit a sanitized structured security log event without sensitive credentials."""
    context: dict[str, Any] = {
        "event_type": event_type,
        "outcome": outcome,
        "actor_user_id": str(actor_user_id) if actor_user_id is not None else None,
        "target_user_id": str(target_user_id) if target_user_id is not None else None,
        "store_id": str(store_id) if store_id is not None else None,
        "session_id": str(session_id) if session_id is not None else None,
    }
    if details:
        context["details"] = sanitize_log_value(details)

    if outcome in {"denied", "security_alert", "failed"}:
        audit_logger.warning("Security audit event", extra=context)
    else:
        audit_logger.info("Security audit event", extra=context)
