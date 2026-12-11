"""Version 1 Jejak Nota (Evidence Traceability) endpoints (/api/v1/traceability/*)."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.traceability.schemas import EvidenceTraceResponse
from app.modules.traceability.service import TraceabilityService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_traceability_read = require_any_permission(
    Permission.INVENTORY_READ,
    Permission.OCR_PROCESS,
    Permission.DASHBOARD_READ,
    Permission.AUDIT_READ,
)


@router.get(
    "/batches/{batch_id}",
    response_model=EvidenceTraceResponse,
    dependencies=[Depends(require_store_scope)],
)
def trace_inventory_batch(
    batch_id: uuid.UUID,
    actor: AuthContext = Depends(_require_traceability_read),
    db: Session = Depends(get_db_session),
) -> EvidenceTraceResponse:
    """Return Jejak Nota evidence chain from an InventoryBatch back to Purchase & OCR receipt."""
    return TraceabilityService(db).trace_batch(actor, batch_id)


@router.get(
    "/notifications/{notification_id}",
    response_model=EvidenceTraceResponse,
    dependencies=[Depends(require_store_scope)],
)
def trace_notification(
    notification_id: uuid.UUID,
    actor: AuthContext = Depends(_require_traceability_read),
    db: Session = Depends(get_db_session),
) -> EvidenceTraceResponse:
    """Return Jejak Nota evidence chain behind an operational expiry or stock alert."""
    return TraceabilityService(db).trace_notification(actor, notification_id)


@router.get(
    "/price-alerts/{alert_id}",
    response_model=EvidenceTraceResponse,
    dependencies=[Depends(require_store_scope)],
)
def trace_price_alert(
    alert_id: uuid.UUID,
    actor: AuthContext = Depends(_require_traceability_read),
    db: Session = Depends(get_db_session),
) -> EvidenceTraceResponse:
    """Return Jejak Nota evidence comparing the previous and current same-supplier receipts."""
    return TraceabilityService(db).trace_price_alert(actor, alert_id)


@router.get(
    "/purchases/{purchase_id}",
    response_model=EvidenceTraceResponse,
    dependencies=[Depends(require_store_scope)],
)
def trace_purchase(
    purchase_id: uuid.UUID,
    actor: AuthContext = Depends(_require_traceability_read),
    db: Session = Depends(get_db_session),
) -> EvidenceTraceResponse:
    """Return Jejak Nota evidence chain for a confirmed or draft Purchase record."""
    return TraceabilityService(db).trace_purchase(actor, purchase_id)
