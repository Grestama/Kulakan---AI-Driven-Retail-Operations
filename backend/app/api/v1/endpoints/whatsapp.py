"""Version 1 Dual-Mode WhatsApp endpoints (/api/v1/whatsapp/*)."""

from __future__ import annotations

import json
import uuid

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.api.v1.endpoints.ocr import (
    get_object_storage_dependency,
    get_ocr_provider_dependency,
)
from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    assert_store_parameter_matches_scope,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.core.security.rate_limit import rate_limit_whatsapp_webhook
from app.integrations.object_storage import ObjectStorageProvider
from app.integrations.ocr_provider import OCRProvider
from app.modules.whatsapp.ops_schemas import (
    BuildSupplierWhatsAppLinkRequest,
    BuildSupplierWhatsAppLinkResponse,
    CreateWhatsAppTemplateRequest,
    InitiateWhatsAppLinkRequest,
    InitiateWhatsAppLinkResponse,
    OperationalCommandResponse,
    ResetSupplierWhatsAppTemplatesRequest,
    SimulateOperationalCommandRequest,
    SupplierWhatsAppTemplatesResponse,
    UpdateSupplierWhatsAppTemplatesRequest,
    UpdateWhatsAppQuotaRequest,
    UpdateWhatsAppTemplateRequest,
    VerifyWhatsAppLinkRequest,
    WhatsAppCompliancePolicyResponse,
    WhatsAppQuotaResponse,
    WhatsAppTemplateListResponse,
    WhatsAppTemplateResponse,
    WhatsAppUsageSummaryResponse,
    WhatsAppUserLinkListResponse,
    WhatsAppUserLinkResponse,
)
from app.modules.whatsapp.ops_service import WhatsAppOperationalService
from app.modules.whatsapp.receipt_intake_service import (
    WhatsAppReceiptDemoResponse,
    WhatsAppReceiptIntakeListResponse,
    WhatsAppReceiptIntakeService,
)
from app.modules.whatsapp.schemas import (
    DemoResetSessionRequest,
    DemoSimulateInboundRequest,
    DemoSimulationResponse,
    ProductionWebhookAckResponse,
    WhatsAppConfigResponse,
)
from app.modules.whatsapp.service import WhatsAppBotService
from app.modules.whatsapp.usage_service import WhatsAppUsageAndTemplateService
from app.shared.dependencies.database import get_db_session, get_settings_dependency
from app.shared.exceptions.base import ValidationAppError

router = APIRouter()

_require_consignment_read = require_permissions(Permission.CONSIGNMENT_READ)
_require_ops_read = require_any_permission(
    Permission.INVENTORY_READ,
    Permission.DASHBOARD_READ,
    Permission.SUPPLIERS_READ,
)
_require_ops_manage = require_permissions(Permission.NOTIFICATIONS_MANAGE)
_require_supplier_wa_templates_manage = require_any_permission(
    Permission.SUPPLIERS_MANAGE,
    Permission.SETTINGS_MANAGE,
    Permission.NOTIFICATIONS_MANAGE,
)
_require_suppliers_read = require_permissions(Permission.SUPPLIERS_READ)


@router.get("/config", response_model=WhatsAppConfigResponse)
def get_whatsapp_config(
    actor: AuthContext = Depends(_require_consignment_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> WhatsAppConfigResponse:
    """Expose non-secret WhatsApp mode metadata to authenticated UMKM staff."""
    _ = actor
    return WhatsAppBotService(db, settings).get_config()


@router.get(
    "/webhook",
    response_class=PlainTextResponse,
    dependencies=[Depends(rate_limit_whatsapp_webhook)],
)
def verify_meta_whatsapp_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> Response:
    """Handle Meta Cloud API webhook verification handshake (`hub.challenge`)."""
    challenge = WhatsAppBotService(db, settings).verify_webhook_challenge(
        mode=hub_mode,
        verify_token=hub_verify_token,
        challenge=hub_challenge,
    )
    return PlainTextResponse(content=challenge, status_code=status.HTTP_200_OK)


@router.post(
    "/webhook",
    response_model=ProductionWebhookAckResponse,
    dependencies=[Depends(rate_limit_whatsapp_webhook)],
)
async def receive_meta_whatsapp_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> ProductionWebhookAckResponse:
    """Verify HMAC-SHA256 over raw body bytes and process inbound Meta WhatsApp messages."""
    raw_body = await request.body()
    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationAppError("Payload webhook WhatsApp bukan JSON yang valid.") from exc
    if not isinstance(payload, dict):
        raise ValidationAppError("Payload webhook WhatsApp harus berupa objek JSON.")

    return WhatsAppBotService(db, settings).handle_production_webhook(
        raw_body=raw_body,
        signature_header=x_hub_signature_256,
        payload=payload,
    )


@router.post(
    "/demo/simulate",
    response_model=DemoSimulationResponse,
    dependencies=[Depends(require_store_scope)],
)
def simulate_demo_whatsapp_message(
    payload: DemoSimulateInboundRequest,
    actor: AuthContext = Depends(_require_consignment_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> DemoSimulationResponse:
    """Interactive Demo WhatsApp Simulator turn (isolated `is_demo=True`, no real stock write)."""
    return WhatsAppBotService(db, settings).simulate_demo_inbound(actor, payload)


@router.get(
    "/demo/history",
    response_model=DemoSimulationResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_demo_whatsapp_history(
    supplier_id: uuid.UUID = Query(...),
    actor: AuthContext = Depends(_require_consignment_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> DemoSimulationResponse:
    """Fetch isolated demo WhatsApp conversation history for the selected supplier."""
    return WhatsAppBotService(db, settings).get_demo_history(actor, supplier_id)


@router.post(
    "/demo/reset",
    response_model=DemoSimulationResponse,
    dependencies=[Depends(require_store_scope)],
)
def reset_demo_whatsapp_session(
    payload: DemoResetSessionRequest,
    actor: AuthContext = Depends(_require_consignment_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> DemoSimulationResponse:
    """Reset the demo chatbot session state back to `idle`."""
    return WhatsAppBotService(db, settings).reset_demo_session(actor, payload)


# ---------------------------------------------------------------------------
# Phase 8 — Compliant WhatsApp Business Operational Channel (/api/v1/whatsapp/ops/*)
# ---------------------------------------------------------------------------


@router.get(
    "/ops/policy",
    response_model=WhatsAppCompliancePolicyResponse,
)
def get_whatsapp_ops_policy(
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> WhatsAppCompliancePolicyResponse:
    """Return Meta WhatsApp Business policy compliance, allowed commands & web fallback metadata."""
    _ = actor
    return WhatsAppOperationalService(db, settings).get_compliance_policy()


@router.get(
    "/ops/links",
    response_model=WhatsAppUserLinkListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_whatsapp_user_links(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> WhatsAppUserLinkListResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppOperationalService(db, settings).list_links(target_store_id)


@router.post(
    "/ops/links",
    response_model=InitiateWhatsAppLinkResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def initiate_whatsapp_user_link(
    payload: InitiateWhatsAppLinkRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> InitiateWhatsAppLinkResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppOperationalService(db, settings).initiate_link(actor, target_store_id, payload)


@router.post(
    "/ops/links/verify",
    response_model=WhatsAppUserLinkResponse,
    dependencies=[Depends(require_store_scope)],
)
def verify_whatsapp_user_link(
    payload: VerifyWhatsAppLinkRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> WhatsAppUserLinkResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppOperationalService(db, settings).verify_link(actor, target_store_id, payload)


@router.delete(
    "/ops/links/{link_id}",
    response_model=WhatsAppUserLinkResponse,
    dependencies=[Depends(require_store_scope)],
)
def unlink_whatsapp_user(
    link_id: uuid.UUID,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> WhatsAppUserLinkResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppOperationalService(db, settings).unlink(actor, target_store_id, link_id)


@router.post(
    "/ops/simulate-command",
    response_model=OperationalCommandResponse,
    dependencies=[Depends(require_store_scope)],
)
def simulate_whatsapp_operational_command(
    payload: SimulateOperationalCommandRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> OperationalCommandResponse:
    """Test an allowlisted operational command in Web Demo mode using the same backend router."""
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppOperationalService(db, settings).simulate_operational_command(
        actor, target_store_id, payload
    )


@router.get(
    "/ops/usage",
    response_model=WhatsAppUsageSummaryResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_whatsapp_usage_summary(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
) -> WhatsAppUsageSummaryResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).get_monthly_usage_summary(target_store_id)


@router.patch(
    "/ops/quota",
    response_model=WhatsAppQuotaResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_whatsapp_store_quota(
    payload: UpdateWhatsAppQuotaRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_manage),
    db: Session = Depends(get_db_session),
) -> WhatsAppQuotaResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).update_quota(
        target_store_id, payload, actor_user_id=actor.user_id
    )


@router.get(
    "/ops/templates",
    response_model=WhatsAppTemplateListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_whatsapp_templates(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
) -> WhatsAppTemplateListResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).list_templates(target_store_id)


@router.post(
    "/ops/templates",
    response_model=WhatsAppTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_whatsapp_template(
    payload: CreateWhatsAppTemplateRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_manage),
    db: Session = Depends(get_db_session),
) -> WhatsAppTemplateResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).create_template(
        target_store_id, payload, actor_user_id=actor.user_id
    )


@router.patch(
    "/ops/templates/{template_id}",
    response_model=WhatsAppTemplateResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_whatsapp_template(
    template_id: uuid.UUID,
    payload: UpdateWhatsAppTemplateRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_manage),
    db: Session = Depends(get_db_session),
) -> WhatsAppTemplateResponse:
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).update_template(
        target_store_id, template_id, payload
    )


@router.get(
    "/ops/supplier-templates",
    response_model=SupplierWhatsAppTemplatesResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_supplier_whatsapp_templates(
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
) -> SupplierWhatsAppTemplatesResponse:
    """Return customizable WhatsApp Web supplier chat formats for the active store."""
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).get_supplier_web_templates(target_store_id)


@router.put(
    "/ops/supplier-templates",
    response_model=SupplierWhatsAppTemplatesResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_supplier_whatsapp_templates(
    payload: UpdateSupplierWhatsAppTemplatesRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_supplier_wa_templates_manage),
    db: Session = Depends(get_db_session),
) -> SupplierWhatsAppTemplatesResponse:
    """Save store-customized WhatsApp Web supplier chat formats."""
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).upsert_supplier_web_templates(
        target_store_id, payload, actor_user_id=actor.user_id
    )


@router.post(
    "/ops/supplier-templates/reset",
    response_model=SupplierWhatsAppTemplatesResponse,
    dependencies=[Depends(require_store_scope)],
)
def reset_supplier_whatsapp_templates(
    payload: ResetSupplierWhatsAppTemplatesRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_supplier_wa_templates_manage),
    db: Session = Depends(get_db_session),
) -> SupplierWhatsAppTemplatesResponse:
    """Reset one or all supplier WhatsApp Web templates back to defaults."""
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).reset_supplier_web_templates(
        target_store_id, key=payload.key, actor_user_id=actor.user_id
    )


@router.post(
    "/ops/supplier-link",
    response_model=BuildSupplierWhatsAppLinkResponse,
    dependencies=[Depends(require_store_scope)],
)
def build_supplier_whatsapp_link(
    payload: BuildSupplierWhatsAppLinkRequest,
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_suppliers_read),
    db: Session = Depends(get_db_session),
) -> BuildSupplierWhatsAppLinkResponse:
    """Build a direct WhatsApp Web confirmation URL using the supplier phone & store template."""
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppUsageAndTemplateService(db).build_supplier_whatsapp_link(
        target_store_id, payload
    )


@router.get(
    "/ops/receipt-intakes",
    response_model=WhatsAppReceiptIntakeListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_whatsapp_receipt_intakes(
    limit: int = Query(default=50, ge=1, le=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_ops_read),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> WhatsAppReceiptIntakeListResponse:
    """List store-scoped WhatsApp receipt photo intakes and their OCR/delivery status."""
    target_store_id = assert_store_parameter_matches_scope(actor, store_id)
    return WhatsAppReceiptIntakeService(db, settings).list_intakes(target_store_id, limit=limit)


@router.post(
    "/ops/intake-receipt-demo",
    response_model=WhatsAppReceiptDemoResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
async def intake_whatsapp_receipt_demo(
    file: UploadFile = File(...),
    caption: str | None = Form(default=None, max_length=300),
    actor: AuthContext = Depends(require_permissions(Permission.OCR_PROCESS)),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    storage_provider: ObjectStorageProvider = Depends(get_object_storage_dependency),
    ocr_provider: OCRProvider = Depends(get_ocr_provider_dependency),
) -> WhatsAppReceiptDemoResponse:
    """Sandbox/web test endpoint exercising the exact WhatsApp -> Nota Pintar OCR pipeline."""
    file_bytes = await file.read()
    service = WhatsAppReceiptIntakeService(
        db,
        settings,
        storage_provider=storage_provider,
        ocr_provider=ocr_provider,
    )
    return service.intake_receipt_demo(
        actor,
        file_bytes=file_bytes,
        filename=file.filename or "wa_receipt.jpg",
        mime_type=file.content_type or "image/jpeg",
        caption=caption,
    )
