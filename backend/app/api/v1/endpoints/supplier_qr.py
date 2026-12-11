"""Version 1 Supplier QR Identity and Scan endpoints (/api/v1/suppliers/*qr*)."""

import uuid

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.core.security.rate_limit import rate_limit_supplier_qr_resolve
from app.modules.suppliers.portal_schemas import (
    PublicSupplierQRIdentityResponse,
    VerifyMySupplierQRResponse,
)
from app.modules.suppliers.portal_service import SupplierPortalService
from app.modules.suppliers.schemas import (
    GenerateSupplierQRRequest,
    RevokeSupplierQRRequest,
    ScanSupplierQRRequest,
    ScanSupplierQRResponse,
    SupplierQRResponse,
    SupplierResponse,
)
from app.modules.suppliers.service import SupplierService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_qr_generate = require_permissions(Permission.SUPPLIERS_QR_GENERATE)
_require_qr_revoke = require_permissions(Permission.SUPPLIERS_QR_REVOKE)
_require_qr_scan = require_permissions(Permission.SUPPLIERS_QR_SCAN)
_require_supplier_own = require_permissions(Permission.CONSIGNMENT_READ_OWN)
_require_qr_read_or_own = require_any_permission(
    Permission.SUPPLIERS_QR_GENERATE,
    Permission.SUPPLIERS_READ,
    Permission.CONSIGNMENT_READ_OWN,
)


@router.post(
    "/qr/resolve-identity",
    response_model=PublicSupplierQRIdentityResponse,
    dependencies=[Depends(rate_limit_supplier_qr_resolve)],
)
def resolve_public_supplier_qr_identity(
    payload: ScanSupplierQRRequest,
    db: Session = Depends(get_db_session),
) -> PublicSupplierQRIdentityResponse:
    """Resolve non-sensitive display metadata from a scanned Supplier QR without granting access.

    Rejects payment QRIS payloads and never exposes database UUIDs, contact PII, or financials.
    """
    return SupplierPortalService(db).public_resolve_qr_identity(raw_payload=payload.payload)


@router.post(
    "/me/verify-qr",
    response_model=VerifyMySupplierQRResponse,
)
def verify_my_supplier_qr(
    payload: ScanSupplierQRRequest,
    actor: AuthContext = Depends(_require_supplier_own),
    db: Session = Depends(get_db_session),
) -> VerifyMySupplierQRResponse:
    """Verify that a scanned active Supplier QR matches the authenticated supplier session."""
    return SupplierPortalService(db).verify_my_qr(actor, raw_payload=payload.payload)


@router.post(
    "/qr/scan",
    response_model=ScanSupplierQRResponse,
    dependencies=[Depends(require_store_scope)],
)
def scan_supplier_qr(
    payload: ScanSupplierQRRequest,
    actor: AuthContext = Depends(_require_qr_scan),
    db: Session = Depends(get_db_session),
) -> ScanSupplierQRResponse:
    """Validate and resolve a scanned opaque Supplier QR payload within the user's store."""
    service = SupplierService(db)
    return service.scan_qr(actor, raw_payload=payload.payload)


@router.post(
    "/{supplier_id}/qr/generate",
    response_model=SupplierQRResponse,
    dependencies=[Depends(require_store_scope)],
)
def generate_supplier_qr(
    supplier_id: uuid.UUID,
    payload: GenerateSupplierQRRequest = Body(default_factory=GenerateSupplierQRRequest),
    actor: AuthContext = Depends(_require_qr_generate),
    db: Session = Depends(get_db_session),
) -> SupplierQRResponse:
    """Generate or explicitly regenerate a unique opaque QR identity for a supplier."""
    service = SupplierService(db)
    return service.generate_qr(
        actor,
        supplier_id,
        force_regenerate=payload.force_regenerate,
    )


@router.get(
    "/{supplier_id}/qr",
    response_model=SupplierQRResponse,
)
def get_supplier_qr(
    supplier_id: uuid.UUID,
    actor: AuthContext = Depends(_require_qr_read_or_own),
    db: Session = Depends(get_db_session),
) -> SupplierQRResponse:
    """Retrieve the active Supplier QR identity and on-demand SVG/PNG renderings."""
    service = SupplierService(db)
    return service.get_qr(actor, supplier_id)


@router.post(
    "/{supplier_id}/qr/revoke",
    response_model=SupplierResponse,
    dependencies=[Depends(require_store_scope)],
)
def revoke_supplier_qr(
    supplier_id: uuid.UUID,
    payload: RevokeSupplierQRRequest = Body(default_factory=RevokeSupplierQRRequest),
    actor: AuthContext = Depends(_require_qr_revoke),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Revoke the currently active Supplier QR identity (Store Owner only)."""
    service = SupplierService(db)
    return service.revoke_qr(actor, supplier_id, reason=payload.reason)
