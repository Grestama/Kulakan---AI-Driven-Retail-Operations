"""Version 1 Consignment Shipment & Batch QR acceptance endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext, require_permissions, require_store_scope
from app.core.security.permissions import Permission
from app.modules.shipments.schemas import (
    AcceptShipmentRequest,
    CreateShipmentRequest,
    RejectShipmentRequest,
    ShipmentListResponse,
    ShipmentResponse,
    ShipmentScanRequest,
    ShipmentStatus,
)
from app.modules.shipments.service import ShipmentService
from app.shared.dependencies.database import get_db_session, get_settings_dependency

router = APIRouter()

_require_consignment_read = require_permissions(Permission.CONSIGNMENT_READ)
_require_consignment_create = require_permissions(Permission.CONSIGNMENT_CREATE)
_require_consignment_confirm = require_permissions(Permission.CONSIGNMENT_CONFIRM)


@router.get(
    "",
    response_model=ShipmentListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_shipments(
    store_id: uuid.UUID | None = Query(default=None),
    shipment_status: ShipmentStatus | None = Query(default=None, alias="status"),
    include_demo: bool = Query(default=True),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_consignment_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentListResponse:
    """List incoming & processed batch shipments belonging to the authorized store."""
    return ShipmentService(db, settings).list_shipments(
        actor,
        store_id_filter=store_id,
        status=shipment_status,
        include_demo=include_demo,
        offset=offset,
        limit=limit,
    )


@router.post(
    "",
    response_model=ShipmentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_manual_shipment(
    payload: CreateShipmentRequest,
    actor: AuthContext = Depends(_require_consignment_create),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentResponse:
    """Create a manual awaiting-receipt batch shipment and Batch Delivery QR."""
    return ShipmentService(db, settings).create_manual_shipment(actor, payload)


@router.post(
    "/scan",
    response_model=ShipmentResponse,
    dependencies=[Depends(require_store_scope)],
)
def scan_batch_delivery_qr(
    payload: ShipmentScanRequest,
    actor: AuthContext = Depends(_require_consignment_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentResponse:
    """Resolve a scanned Batch Delivery QR strictly (rejecting Identity/Activation/QRIS)."""
    return ShipmentService(db, settings).scan_batch_qr(actor, payload.payload)


@router.get(
    "/{shipment_id}",
    response_model=ShipmentResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_shipment(
    shipment_id: uuid.UUID,
    actor: AuthContext = Depends(_require_consignment_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentResponse:
    """Retrieve full shipment details and Batch Delivery QR images."""
    return ShipmentService(db, settings).get_shipment(actor, shipment_id)


@router.post(
    "/{shipment_id}/accept",
    response_model=ShipmentResponse,
    dependencies=[Depends(require_store_scope)],
)
def accept_shipment(
    shipment_id: uuid.UUID,
    payload: AcceptShipmentRequest,
    actor: AuthContext = Depends(_require_consignment_confirm),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentResponse:
    """Confirm physical intake of an awaiting shipment and post real inventory batches."""
    return ShipmentService(db, settings).accept_shipment(actor, shipment_id, payload)


@router.post(
    "/{shipment_id}/reject",
    response_model=ShipmentResponse,
    dependencies=[Depends(require_store_scope)],
)
def reject_shipment(
    shipment_id: uuid.UUID,
    payload: RejectShipmentRequest,
    actor: AuthContext = Depends(_require_consignment_confirm),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentResponse:
    """Reject an awaiting shipment without creating inventory batches."""
    return ShipmentService(db, settings).reject_shipment(actor, shipment_id, payload)
