"""Phase 9 & BYO-Merchant Midtrans Dynamic QRIS Payment, Reconciliation & Webhook REST APIs."""

import uuid

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import (
    AuthContext,
    assert_store_parameter_matches_scope,
    get_current_auth_context,
    require_store_scope,
)
from app.core.security.rate_limit import (
    enforce_merchant_payment_rate_limit,
    rate_limit_payment_api,
    rate_limit_payment_webhook,
)
from app.integrations.midtrans.base import PaymentProvider
from app.integrations.midtrans.circuit_breaker import get_merchant_circuit_breaker
from app.integrations.midtrans.signature import MidtransSignatureVerifier
from app.modules.payments.config_service import (
    MerchantCredentialResolver,
    POSPaymentCapabilitiesResponse,
    ResolvedMerchantPaymentContext,
    StorePaymentConfigService,
)
from app.modules.payments.creation_service import PaymentCreationService
from app.modules.payments.reconciliation_service import PaymentReconciliationService
from app.modules.payments.repository import PaymentRepository
from app.modules.payments.schemas import (
    CancelPaymentRequest,
    CashPaymentResponse,
    CreateCashPaymentRequest,
    CreateQRISPaymentRequest,
    MidtransWebhookPayload,
    PaymentAttemptHistoryResponse,
    PaymentResponse,
    QRISDisplayResponse,
    WebhookAckResponse,
)
from app.modules.payments.webhook_service import WebhookProcessingService
from app.shared.dependencies.database import get_db_session, get_settings_dependency

router = APIRouter()


def _get_injected_provider(
    request: Request,
    settings: Settings | None = None,
) -> PaymentProvider | None:
    injected = getattr(request.app.state, "payment_provider", None)
    if isinstance(injected, PaymentProvider):
        return injected
    if settings is not None and settings.midtrans_provider == "mock" and not settings.is_production:
        cached_mock = getattr(request.app.state, "_mock_payment_provider", None)
        if isinstance(cached_mock, PaymentProvider):
            return cached_mock
        from app.integrations.midtrans.factory import create_payment_provider

        provider = create_payment_provider(settings)
        request.app.state._mock_payment_provider = provider
        return provider
    return None


def _get_injected_verifier(request: Request) -> MidtransSignatureVerifier | None:
    injected = getattr(request.app.state, "payment_signature_verifier", None)
    return injected if isinstance(injected, MidtransSignatureVerifier) else None


def _get_injected_transport(request: Request):
    return getattr(request.app.state, "payment_transport", None)


def _get_circuit_breaker(request: Request, settings: Settings):
    breaker = getattr(request.app.state, "payment_circuit_breaker", None)
    if breaker is not None:
        return breaker
    return get_merchant_circuit_breaker()


def _resolve_store_context(
    request: Request,
    store_id: uuid.UUID,
    db: Session,
    settings: Settings,
) -> ResolvedMerchantPaymentContext:
    resolver = MerchantCredentialResolver(
        db,
        settings,
        transport=_get_injected_transport(request),
        circuit_breaker=_get_circuit_breaker(request, settings),
    )
    return resolver.resolve_for_store(
        store_id,
        injected_provider=_get_injected_provider(request, settings),
    )


def _resolve_attempt_context(
    request: Request,
    actor: AuthContext,
    payment_id: uuid.UUID,
    db: Session,
    settings: Settings,
) -> ResolvedMerchantPaymentContext:
    resolver = MerchantCredentialResolver(
        db,
        settings,
        transport=_get_injected_transport(request),
        circuit_breaker=_get_circuit_breaker(request, settings),
    )
    repo = PaymentRepository(db)
    payment = repo.get_payment_by_id(payment_id)
    if payment is not None and (actor.store_id is None or payment.store_id == actor.store_id):
        attempts = repo.list_attempts_for_payment(payment.id)
        target_attempt = None
        if payment.active_attempt_id is not None:
            target_attempt = next(
                (att for att in attempts if att.id == payment.active_attempt_id),
                None,
            )
        if target_attempt is None and attempts:
            target_attempt = attempts[-1]
        if target_attempt is not None:
            return resolver.resolve_for_attempt(
                target_attempt,
                injected_provider=_get_injected_provider(request, settings),
            )
    scoped_store_id = assert_store_parameter_matches_scope(actor, None)
    return resolver.resolve_for_store(
        scoped_store_id,
        injected_provider=_get_injected_provider(request, settings),
    )


@router.get(
    "/capabilities",
    response_model=POSPaymentCapabilitiesResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_pos_payment_capabilities(
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> POSPaymentCapabilitiesResponse:
    """Return Cash & BYO-Merchant Midtrans QRIS readiness for POS without exposing secrets."""
    return StorePaymentConfigService(db, settings).get_pos_capabilities(actor)


@router.post(
    "/qris",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_payment_api)],
)
def create_qris_payment(
    request: Request,
    payload: CreateQRISPaymentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> PaymentResponse:
    """Create or safely retry a Dynamic QRIS payment for a confirmed Sale order."""
    scoped_store_id = assert_store_parameter_matches_scope(actor, None)
    enforce_merchant_payment_rate_limit(
        request,
        settings,
        store_id=scoped_store_id,
        user_id=actor.user_id,
        operation="qris_charge",
    )
    ctx = _resolve_store_context(request, scoped_store_id, db, settings)
    effective_key = payload.idempotency_key or (
        idempotency_key.strip() if idempotency_key else None
    )
    effective_payload = payload.model_copy(update={"idempotency_key": effective_key})
    return PaymentCreationService(
        db,
        provider=ctx.provider,
        payment_config_id=ctx.payment_config_id,
        gateway_environment=ctx.environment,
        qris_expiry_minutes=ctx.qris_expiry_minutes,
    ).create_qris_payment(
        actor,
        effective_payload,
    )


@router.post(
    "/cash",
    response_model=CashPaymentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_payment_api)],
)
def record_cash_payment(
    payload: CreateCashPaymentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
) -> CashPaymentResponse:
    """Record and validate a cash POS payment atomically (fully independent of Midtrans)."""
    effective_key = payload.idempotency_key or (
        idempotency_key.strip() if idempotency_key else None
    )
    effective_payload = payload.model_copy(update={"idempotency_key": effective_key})
    return PaymentCreationService(db).record_cash_payment(actor, effective_payload)


@router.get("/by-sale/{sale_id}", response_model=PaymentResponse)
def get_payment_by_sale(
    sale_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
) -> PaymentResponse:
    """Fetch the store-scoped Payment record associated with a Sale ID."""
    return PaymentReconciliationService(db).get_payment_by_sale(actor, sale_id)


@router.get("/{payment_id}", response_model=PaymentResponse)
def get_payment(
    payment_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
) -> PaymentResponse:
    """Fetch a store-scoped Payment and its active/latest QRIS attempt."""
    return PaymentReconciliationService(db).get_payment(actor, payment_id)


@router.get("/{payment_id}/qris", response_model=QRISDisplayResponse)
def get_payment_qris(
    payment_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
) -> QRISDisplayResponse:
    """Return safe QRIS display details (qr_string, qr_code_url, expiry) for customer scanning."""
    return PaymentReconciliationService(db).get_qris_details(actor, payment_id)


@router.get("/{payment_id}/attempts", response_model=PaymentAttemptHistoryResponse)
def get_payment_attempts(
    payment_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
) -> PaymentAttemptHistoryResponse:
    """Return full payment retry attempts and append-only status transition history."""
    return PaymentReconciliationService(db).get_attempt_history(actor, payment_id)


@router.post(
    "/{payment_id}/status/check",
    response_model=PaymentResponse,
    dependencies=[Depends(rate_limit_payment_api)],
)
def check_payment_status(
    request: Request,
    payment_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> PaymentResponse:
    """Query Midtrans GET Status API and synchronize verified payment & FEFO stock state."""
    scoped_store_id = assert_store_parameter_matches_scope(actor, None)
    enforce_merchant_payment_rate_limit(
        request,
        settings,
        store_id=scoped_store_id,
        user_id=actor.user_id,
        operation="qris_status",
    )
    ctx = _resolve_attempt_context(request, actor, payment_id, db, settings)
    return PaymentReconciliationService(
        db,
        provider=ctx.provider,
        configured_merchant_id=ctx.merchant_id,
    ).reconcile_payment_status(
        actor,
        payment_id,
        source="status_check_api",
        allow_finance_reconcile=False,
    )


@router.post(
    "/{payment_id}/reconcile",
    response_model=PaymentResponse,
    dependencies=[Depends(rate_limit_payment_api)],
)
def reconcile_payment(
    request: Request,
    payment_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> PaymentResponse:
    """Reconcile pending, timed-out, or delayed-webhook payments against Midtrans GET Status."""
    scoped_store_id = assert_store_parameter_matches_scope(actor, None)
    enforce_merchant_payment_rate_limit(
        request,
        settings,
        store_id=scoped_store_id,
        user_id=actor.user_id,
        operation="qris_reconcile",
    )
    ctx = _resolve_attempt_context(request, actor, payment_id, db, settings)
    return PaymentReconciliationService(
        db,
        provider=ctx.provider,
        configured_merchant_id=ctx.merchant_id,
    ).reconcile_payment_status(
        actor,
        payment_id,
        source="reconcile_api",
        allow_finance_reconcile=True,
    )


@router.post(
    "/{payment_id}/cancel",
    response_model=PaymentResponse,
    dependencies=[Depends(rate_limit_payment_api)],
)
def cancel_payment(
    request: Request,
    payment_id: uuid.UUID,
    payload: CancelPaymentRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> PaymentResponse:
    """Cancel a pending QRIS payment safely via Midtrans first, then release FEFO reservations."""
    scoped_store_id = assert_store_parameter_matches_scope(actor, None)
    enforce_merchant_payment_rate_limit(
        request,
        settings,
        store_id=scoped_store_id,
        user_id=actor.user_id,
        operation="qris_cancel",
    )
    ctx = _resolve_attempt_context(request, actor, payment_id, db, settings)
    return PaymentReconciliationService(
        db,
        provider=ctx.provider,
        configured_merchant_id=ctx.merchant_id,
    ).cancel_payment(actor, payment_id, payload)


@router.post(
    "/webhooks/midtrans",
    response_model=WebhookAckResponse,
    dependencies=[Depends(rate_limit_payment_webhook)],
)
def midtrans_webhook_notification(
    request: Request,
    payload: MidtransWebhookPayload,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> WebhookAckResponse:
    """Central Midtrans Core API HTTP Notification Webhook (SHA-512 verified per merchant)."""
    resolver = MerchantCredentialResolver(
        db,
        settings,
        transport=_get_injected_transport(request),
        circuit_breaker=_get_circuit_breaker(request, settings),
    )
    injected_verifier = _get_injected_verifier(request)
    return WebhookProcessingService(
        db,
        verifier_resolver=lambda order_id: resolver.resolve_webhook_verifier_for_order(
            order_id,
            injected_verifier=injected_verifier,
        ),
    ).process_midtrans_notification(payload)
