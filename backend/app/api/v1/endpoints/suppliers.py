"""Version 1 Supplier Management and Supplier-Product endpoints (/api/v1/suppliers/*)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.core.security.rate_limit import rate_limit_activation_resolve
from app.modules.financial.schemas import (
    DisputeSettlementRequest,
    SupplierSettlementResponse,
)
from app.modules.shipments.schemas import (
    CreateSupplierPortalShipmentRequest,
    ShipmentListResponse,
    ShipmentResponse,
)
from app.modules.shipments.service import ShipmentService
from app.modules.suppliers.activation_schemas import (
    ActivationInvitationListResponse,
    ActivationInvitationResponse,
    CreateActivationInvitationRequest,
    PublicActivationResolveRequest,
    PublicActivationResolveResponse,
    RevokeActivationInvitationRequest,
    VerifySupplierWhatsAppRequest,
    VerifySupplierWhatsAppResponse,
)
from app.modules.suppliers.activation_service import SupplierActivationService
from app.modules.suppliers.partner_token import (
    JoinUmkmPartnerRequest,
    JoinUmkmPartnerResponse,
    StorePartnerTokenService,
    SupplierPartnerListResponse,
    SwitchUmkmPartnerRequest,
    SwitchUmkmPartnerResponse,
)
from app.modules.suppliers.portal_schemas import (
    SupplierPortalOverviewResponse,
    SupplierPortalPeriodPreset,
    SupplierPortalProductDetailResponse,
)
from app.modules.suppliers.portal_service import SupplierPortalService
from app.modules.suppliers.schemas import (
    AddSupplierProductRequest,
    CreateSupplierRequest,
    LinkSupplierAccountRequest,
    SupplierAccountLinkResponse,
    SupplierListResponse,
    SupplierProductListResponse,
    SupplierProductResponse,
    SupplierResponse,
    UpdateSupplierRequest,
)
from app.modules.suppliers.service import SupplierService
from app.modules.suppliers.validators import CooperationStatus
from app.shared.dependencies.database import get_db_session, get_settings_dependency

router = APIRouter()

_require_suppliers_read = require_permissions(Permission.SUPPLIERS_READ)
_require_suppliers_manage = require_permissions(Permission.SUPPLIERS_MANAGE)
_require_supplier_owner_action = require_permissions(
    Permission.SUPPLIERS_MANAGE,
    Permission.USERS_MANAGE,
)
_require_supplier_account_link = require_permissions(
    Permission.SUPPLIERS_MANAGE,
    Permission.USERS_MANAGE,
)
_require_supplier_own_profile = require_permissions(Permission.CONSIGNMENT_READ_OWN)
_require_suppliers_read_or_own = require_any_permission(
    Permission.SUPPLIERS_READ,
    Permission.CONSIGNMENT_READ_OWN,
)


@router.get(
    "/me",
    response_model=SupplierResponse,
)
def get_my_supplier_profile(
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Retrieve the authenticated supplier user's own linked supplier profile."""
    service = SupplierService(db)
    return service.get_my_supplier_profile(actor)


@router.get(
    "/me/partners",
    response_model=SupplierPartnerListResponse,
)
def list_my_umkm_partners(
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
) -> SupplierPartnerListResponse:
    """List all Mitra UMKM stores connected to the authenticated supplier account."""
    return StorePartnerTokenService(db).list_my_partners(actor)


@router.post(
    "/me/partners/join",
    response_model=JoinUmkmPartnerResponse,
    status_code=status.HTTP_201_CREATED,
)
def join_umkm_partner_by_token(
    payload: JoinUmkmPartnerRequest,
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> JoinUmkmPartnerResponse:
    """Connect the authenticated supplier account to a Mitra UMKM via its 6-char partner token."""
    return StorePartnerTokenService(db).join_partner_by_token(actor, payload, settings=settings)


@router.post(
    "/me/partners/switch",
    response_model=SwitchUmkmPartnerResponse,
)
def switch_active_umkm_partner(
    payload: SwitchUmkmPartnerRequest,
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> SwitchUmkmPartnerResponse:
    """Switch active UMKM store workspace for a supplier linked to multiple UMKM partners."""
    return StorePartnerTokenService(db).switch_active_partner(
        actor, payload.store_id, settings=settings
    )


@router.get(
    "/me/portal",
    response_model=SupplierPortalOverviewResponse,
)
def get_my_supplier_portal_overview(
    period: SupplierPortalPeriodPreset = Query(default=SupplierPortalPeriodPreset.CURRENT_MONTH),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
) -> SupplierPortalOverviewResponse:
    """Return the complete isolated read-only Supplier Tracking Portal overview (Phase 13)."""
    return SupplierPortalService(db).get_my_portal_overview(
        actor,
        preset=period,
        start_date=start_date,
        end_date=end_date,
    )


@router.get(
    "/me/products/{product_id}",
    response_model=SupplierPortalProductDetailResponse,
)
def get_my_supplier_product_detail(
    product_id: uuid.UUID,
    period: SupplierPortalPeriodPreset = Query(default=SupplierPortalPeriodPreset.CURRENT_MONTH),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
) -> SupplierPortalProductDetailResponse:
    """Return full consignment lifecycle and StockMovement ledger for one own product."""
    return SupplierPortalService(db).get_my_product_detail(
        actor,
        product_id,
        preset=period,
        start_date=start_date,
        end_date=end_date,
    )


@router.get(
    "/me/shipments",
    response_model=ShipmentListResponse,
)
def get_my_supplier_shipments(
    include_demo: bool = Query(default=True),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentListResponse:
    """List own supplier-submitted delivery shipments and Batch QR tracking status."""
    return ShipmentService(db, settings).list_my_shipments(
        actor,
        include_demo=include_demo,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/me/shipments",
    response_model=ShipmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_my_supplier_shipment(
    payload: CreateSupplierPortalShipmentRequest,
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentResponse:
    """Submit a consignment shipment directly from the authenticated Supplier Web Portal."""
    return ShipmentService(db, settings).create_supplier_portal_shipment(actor, payload)


@router.post(
    "/me/settlements/{statement_id}/dispute",
    response_model=SupplierSettlementResponse,
)
def dispute_my_supplier_settlement(
    statement_id: uuid.UUID,
    payload: DisputeSettlementRequest,
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
) -> SupplierSettlementResponse:
    """Allow authenticated supplier to dispute an own ready_for_settlement statement."""
    return SupplierPortalService(db).dispute_my_settlement(actor, statement_id, payload)


@router.get(
    "/me/shipments/{batch_qr_code}",
    response_model=ShipmentResponse,
)
def get_my_supplier_shipment_by_batch_code(
    batch_qr_code: str,
    actor: AuthContext = Depends(_require_supplier_own_profile),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ShipmentResponse:
    """Fetch own batch shipment tracking view (enforces supplier login + ownership)."""
    return ShipmentService(db, settings).get_my_shipment_by_batch_code(actor, batch_qr_code)


@router.post(
    "/activation/resolve",
    response_model=PublicActivationResolveResponse,
    dependencies=[Depends(rate_limit_activation_resolve)],
)
def resolve_public_activation_invitation(
    payload: PublicActivationResolveRequest,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> PublicActivationResolveResponse:
    """Resolve non-sensitive invitation metadata for a Supplier Activation QR/link."""
    return SupplierActivationService(db, settings).public_resolve_invitation(payload.payload)


@router.post(
    "",
    response_model=SupplierResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_supplier(
    payload: CreateSupplierRequest,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Register a new supplier within the authenticated user's store."""
    service = SupplierService(db)
    return service.create_supplier(actor, payload)


@router.get(
    "",
    response_model=SupplierListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_suppliers(
    store_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    cooperation_status: CooperationStatus | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_suppliers_read),
    db: Session = Depends(get_db_session),
) -> SupplierListResponse:
    """List suppliers belonging to the authenticated user's authorized store."""
    service = SupplierService(db)
    return service.list_suppliers(
        actor,
        store_id_filter=store_id,
        search=search,
        cooperation_status=cooperation_status,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/{supplier_id}",
    response_model=SupplierResponse,
)
def get_supplier(
    supplier_id: uuid.UUID,
    actor: AuthContext = Depends(_require_suppliers_read_or_own),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Retrieve a supplier profile for authorized store staff or the linked supplier user."""
    service = SupplierService(db)
    return service.get_supplier(actor, supplier_id)


@router.patch(
    "/{supplier_id}",
    response_model=SupplierResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_supplier(
    supplier_id: uuid.UUID,
    payload: UpdateSupplierRequest,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Update supplier profile details or cooperation status within the authorized store."""
    service = SupplierService(db)
    return service.update_supplier(actor, supplier_id, payload)


@router.post(
    "/{supplier_id}/deactivate",
    response_model=SupplierResponse,
    dependencies=[Depends(require_store_scope)],
)
def deactivate_supplier(
    supplier_id: uuid.UUID,
    actor: AuthContext = Depends(_require_supplier_owner_action),
    db: Session = Depends(get_db_session),
) -> SupplierResponse:
    """Softly deactivate a supplier and revoke its active QR while preserving history."""
    service = SupplierService(db)
    return service.deactivate_supplier(actor, supplier_id)


@router.post(
    "/{supplier_id}/account",
    response_model=SupplierAccountLinkResponse,
    dependencies=[Depends(require_store_scope)],
)
def link_supplier_account(
    supplier_id: uuid.UUID,
    payload: LinkSupplierAccountRequest,
    actor: AuthContext = Depends(_require_supplier_account_link),
    db: Session = Depends(get_db_session),
) -> SupplierAccountLinkResponse:
    """Provision or link a 1-to-1 supplier login account (Store Owner only)."""
    service = SupplierService(db)
    return service.link_supplier_account(actor, supplier_id, payload)


@router.post(
    "/{supplier_id}/products",
    response_model=SupplierProductResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def add_supplier_product(
    supplier_id: uuid.UUID,
    payload: AddSupplierProductRequest,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierProductResponse:
    """Link an existing active store catalog product to the specified supplier."""
    service = SupplierService(db)
    return service.add_supplier_product(actor, supplier_id, payload)


@router.get(
    "/{supplier_id}/products",
    response_model=SupplierProductListResponse,
)
def list_supplier_products(
    supplier_id: uuid.UUID,
    include_inactive: bool = Query(default=False),
    actor: AuthContext = Depends(_require_suppliers_read_or_own),
    db: Session = Depends(get_db_session),
) -> SupplierProductListResponse:
    """List catalog products supplied by the specified supplier."""
    service = SupplierService(db)
    return service.list_supplier_products(actor, supplier_id, include_inactive=include_inactive)


@router.delete(
    "/{supplier_id}/products/{product_id}",
    response_model=SupplierProductResponse,
    dependencies=[Depends(require_store_scope)],
)
def remove_supplier_product(
    supplier_id: uuid.UUID,
    product_id: uuid.UUID,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierProductResponse:
    """Softly deactivate a supplier-product link while preserving consignment history."""
    service = SupplierService(db)
    return service.deactivate_supplier_product(actor, supplier_id, product_id)


@router.post(
    "/{supplier_id}/products/{product_id}/deactivate",
    response_model=SupplierProductResponse,
    dependencies=[Depends(require_store_scope)],
)
def deactivate_supplier_product(
    supplier_id: uuid.UUID,
    product_id: uuid.UUID,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
) -> SupplierProductResponse:
    """Softly deactivate a supplier-product link while preserving consignment history."""
    service = SupplierService(db)
    return service.deactivate_supplier_product(actor, supplier_id, product_id)


@router.post(
    "/{supplier_id}/activation-invitations",
    response_model=ActivationInvitationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_supplier_activation_invitation(
    supplier_id: uuid.UUID,
    payload: CreateActivationInvitationRequest,
    actor: AuthContext = Depends(_require_supplier_owner_action),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ActivationInvitationResponse:
    """Generate a single-use, expiring, revocable Supplier Activation QR & link."""
    return SupplierActivationService(db, settings).create_invitation(actor, supplier_id, payload)


@router.get(
    "/{supplier_id}/activation-invitations",
    response_model=ActivationInvitationListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_supplier_activation_invitations(
    supplier_id: uuid.UUID,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ActivationInvitationListResponse:
    """List activation invitation history for a supplier (without exposing raw tokens)."""
    return SupplierActivationService(db, settings).list_invitations(actor, supplier_id)


@router.post(
    "/{supplier_id}/activation-invitations/{invitation_id}/revoke",
    response_model=ActivationInvitationResponse,
    dependencies=[Depends(require_store_scope)],
)
def revoke_supplier_activation_invitation(
    supplier_id: uuid.UUID,
    invitation_id: uuid.UUID,
    payload: RevokeActivationInvitationRequest,
    actor: AuthContext = Depends(_require_supplier_owner_action),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ActivationInvitationResponse:
    """Revoke an unused Supplier Activation invitation immediately."""
    return SupplierActivationService(db, settings).revoke_invitation(
        actor, supplier_id, invitation_id, payload
    )


@router.post(
    "/{supplier_id}/whatsapp-verify",
    response_model=VerifySupplierWhatsAppResponse,
    dependencies=[Depends(require_store_scope)],
)
def verify_supplier_whatsapp_number(
    supplier_id: uuid.UUID,
    payload: VerifySupplierWhatsAppRequest,
    actor: AuthContext = Depends(_require_suppliers_manage),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> VerifySupplierWhatsAppResponse:
    """Register and verify an official WhatsApp sender phone for consignment delivery alerts."""
    return SupplierActivationService(db, settings).verify_supplier_whatsapp(
        actor, supplier_id, payload
    )
