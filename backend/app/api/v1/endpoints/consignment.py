"""Version 1 Consignment Agreement and Digital Receipt endpoints (/api/v1/consignment/*)."""

import uuid

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.consignment.agreement_service import ConsignmentAgreementService
from app.modules.consignment.receipt_service import ConsignmentReceiptService
from app.modules.consignment.schemas import (
    AgreementListResponse,
    AgreementResponse,
    AgreementStatus,
    CancelReceiptRequest,
    CreateAgreementRequest,
    CreateReceiptRequest,
    ReceiptListResponse,
    ReceiptResponse,
    ReceiptStatus,
    TerminateAgreementRequest,
    UpdateAgreementRequest,
    UpdateReceiptRequest,
)
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_agreements_manage = require_permissions(Permission.AGREEMENTS_MANAGE)
_require_agreements_approve = require_permissions(Permission.AGREEMENTS_APPROVE)
_require_agreements_read_or_own = require_any_permission(
    Permission.AGREEMENTS_READ,
    Permission.CONSIGNMENT_READ_OWN,
)

_require_receipts_create = require_permissions(Permission.CONSIGNMENT_CREATE)
_require_receipts_manage = require_permissions(Permission.CONSIGNMENT_MANAGE)
_require_receipts_confirm = require_permissions(Permission.CONSIGNMENT_CONFIRM)
_require_receipts_read_or_own = require_any_permission(
    Permission.CONSIGNMENT_READ,
    Permission.CONSIGNMENT_READ_OWN,
)


@router.post(
    "/agreements",
    response_model=AgreementResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_agreement(
    payload: CreateAgreementRequest,
    actor: AuthContext = Depends(_require_agreements_manage),
    db: Session = Depends(get_db_session),
) -> AgreementResponse:
    """Create a draft or pending consignment agreement for an active store supplier."""
    service = ConsignmentAgreementService(db)
    return service.create_agreement(actor, payload)


@router.get(
    "/agreements",
    response_model=AgreementListResponse,
)
def list_agreements(
    store_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    agreement_status: AgreementStatus | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_agreements_read_or_own),
    db: Session = Depends(get_db_session),
) -> AgreementListResponse:
    """List consignment agreements for the authorized store or linked supplier portal."""
    service = ConsignmentAgreementService(db)
    return service.list_agreements(
        actor,
        store_id_filter=store_id,
        supplier_id_filter=supplier_id,
        status=agreement_status,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/agreements/{agreement_id}",
    response_model=AgreementResponse,
)
def get_agreement(
    agreement_id: uuid.UUID,
    actor: AuthContext = Depends(_require_agreements_read_or_own),
    db: Session = Depends(get_db_session),
) -> AgreementResponse:
    """Retrieve a single consignment agreement enforcing store or supplier ownership."""
    service = ConsignmentAgreementService(db)
    return service.get_agreement(actor, agreement_id)


@router.patch(
    "/agreements/{agreement_id}",
    response_model=AgreementResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_agreement(
    agreement_id: uuid.UUID,
    payload: UpdateAgreementRequest,
    actor: AuthContext = Depends(_require_agreements_manage),
    db: Session = Depends(get_db_session),
) -> AgreementResponse:
    """Update negotiated consignment agreement terms with version increment and audit log."""
    service = ConsignmentAgreementService(db)
    return service.update_agreement(actor, agreement_id, payload)


@router.post(
    "/agreements/{agreement_id}/approve",
    response_model=AgreementResponse,
    dependencies=[Depends(require_store_scope)],
)
def approve_agreement(
    agreement_id: uuid.UUID,
    actor: AuthContext = Depends(_require_agreements_approve),
    db: Session = Depends(get_db_session),
) -> AgreementResponse:
    """Approve and activate a draft or pending consignment agreement (Store Owner only)."""
    service = ConsignmentAgreementService(db)
    return service.approve_agreement(actor, agreement_id)


@router.post(
    "/agreements/{agreement_id}/terminate",
    response_model=AgreementResponse,
    dependencies=[Depends(require_store_scope)],
)
def terminate_agreement(
    agreement_id: uuid.UUID,
    payload: TerminateAgreementRequest = Body(default_factory=TerminateAgreementRequest),
    actor: AuthContext = Depends(_require_agreements_manage),
    db: Session = Depends(get_db_session),
) -> AgreementResponse:
    """Terminate an agreement while preserving historical receipts."""
    service = ConsignmentAgreementService(db)
    return service.terminate_agreement(actor, agreement_id, payload)


@router.post(
    "/receipts",
    response_model=ReceiptResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_receipt(
    payload: CreateReceiptRequest,
    actor: AuthContext = Depends(_require_receipts_create),
    db: Session = Depends(get_db_session),
) -> ReceiptResponse:
    """Create a digital consignment receipt draft linked to an active supplier and agreement."""
    service = ConsignmentReceiptService(db)
    return service.create_receipt(actor, payload)


@router.get(
    "/receipts",
    response_model=ReceiptListResponse,
)
def list_receipts(
    store_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    agreement_id: uuid.UUID | None = Query(default=None),
    receipt_status: ReceiptStatus | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_receipts_read_or_own),
    db: Session = Depends(get_db_session),
) -> ReceiptListResponse:
    """List digital consignment receipts scoped to the authorized store or linked supplier."""
    service = ConsignmentReceiptService(db)
    return service.list_receipts(
        actor,
        store_id_filter=store_id,
        supplier_id_filter=supplier_id,
        agreement_id_filter=agreement_id,
        status=receipt_status,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/receipts/{receipt_id}",
    response_model=ReceiptResponse,
)
def get_receipt(
    receipt_id: uuid.UUID,
    actor: AuthContext = Depends(_require_receipts_read_or_own),
    db: Session = Depends(get_db_session),
) -> ReceiptResponse:
    """Retrieve a digital consignment receipt (supplier users can access confirmed only)."""
    service = ConsignmentReceiptService(db)
    return service.get_receipt(actor, receipt_id)


@router.patch(
    "/receipts/{receipt_id}",
    response_model=ReceiptResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_receipt(
    receipt_id: uuid.UUID,
    payload: UpdateReceiptRequest,
    actor: AuthContext = Depends(_require_receipts_create),
    db: Session = Depends(get_db_session),
) -> ReceiptResponse:
    """Update a draft consignment receipt prior to confirmation."""
    service = ConsignmentReceiptService(db)
    return service.update_receipt(actor, receipt_id, payload)


@router.post(
    "/receipts/{receipt_id}/confirm",
    response_model=ReceiptResponse,
    dependencies=[Depends(require_store_scope)],
)
def confirm_receipt(
    receipt_id: uuid.UUID,
    actor: AuthContext = Depends(_require_receipts_confirm),
    db: Session = Depends(get_db_session),
) -> ReceiptResponse:
    """Atomically confirm a draft receipt, making it immutable and ready for Phase 6 inventory."""
    service = ConsignmentReceiptService(db)
    return service.confirm_receipt(actor, receipt_id)


@router.post(
    "/receipts/{receipt_id}/cancel",
    response_model=ReceiptResponse,
    dependencies=[Depends(require_store_scope)],
)
def cancel_receipt(
    receipt_id: uuid.UUID,
    payload: CancelReceiptRequest,
    actor: AuthContext = Depends(_require_receipts_manage),
    db: Session = Depends(get_db_session),
) -> ReceiptResponse:
    """Cancel a draft receipt (or unposted confirmed receipt) with an explicit reason."""
    service = ConsignmentReceiptService(db)
    return service.cancel_receipt(actor, receipt_id, payload)
