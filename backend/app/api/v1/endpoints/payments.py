"""Phase 9 Midtrans Dynamic QRIS Payment, Reconciliation, and Webhook REST API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext, get_current_auth_context
from app.core.security.rate_limit import rate_limit_payment_api, rate_limit_payment_webhook
from app.integrations.midtrans.base import PaymentProvider
from app.integrations.midtrans.factory import (
    create_payment_provider,
    create_signature_verifier,
)
from app.integrations.midtrans.signature import MidtransSignatureVerifier
from app.modules.payments.creation_service import PaymentCreationService
from app.modules.payments.reconciliation_service import PaymentReconciliationService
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


def get_payment_provider(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> PaymentProvider:
    """Resolve the configured PaymentProvider (or test-injected override on app.state)."""
    injected = getattr(request.app.state, "payment_provider", None)
    if isinstance(injected, PaymentProvider):
        return injected
    if settings.midtrans_provider == "mock" and not settings.is_production:
        cached_mock = getattr(request.app.state, "_mock_payment_provider", None)
        if isinstance(cached_mock, PaymentProvider):
            return cached_mock
        provider = create_payment_provider(settings)
        request.app.state._mock_payment_provider = provider
        return provider
    return create_payment_provider(settings)


def get_signature_verifier(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> MidtransSignatureVerifier:
    """Resolve the configured MidtransSignatureVerifier (or test-injected override)."""
    injected = getattr(request.app.state, "payment_signature_verifier", None)
    if isinstance(injected, MidtransSignatureVerifier):
        return injected
    return create_signature_verifier(settings)


@router.post(
    "/qris",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_payment_api)],
)
def create_qris_payment(
    payload: CreateQRISPaymentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> PaymentResponse:
    """Create or safely retry a Dynamic QRIS payment for a confirmed Sale order.

    Amount and currency are derived strictly from the persisted Sale order on the backend.
    """
    effective_key = payload.idempotency_key or (
        idempotency_key.strip() if idempotency_key else None
    )
    effective_payload = payload.model_copy(update={"idempotency_key": effective_key})
    return PaymentCreationService(db, provider=provider).create_qris_payment(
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
    """Record and validate a cash POS payment atomically with FEFO stock deduction."""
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
    payment_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> PaymentResponse:
    """Query Midtrans GET Status API and synchronize verified payment & FEFO stock state."""
    return PaymentReconciliationService(
        db,
        provider=provider,
        configured_merchant_id=settings.midtrans_merchant_id,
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
    payment_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> PaymentResponse:
    """Reconcile pending, timed-out, or delayed-webhook payments against Midtrans GET Status."""
    return PaymentReconciliationService(
        db,
        provider=provider,
        configured_merchant_id=settings.midtrans_merchant_id,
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
    payment_id: uuid.UUID,
    payload: CancelPaymentRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> PaymentResponse:
    """Cancel a pending QRIS payment safely via Midtrans first, then release FEFO reservations."""
    return PaymentReconciliationService(
        db,
        provider=provider,
        configured_merchant_id=settings.midtrans_merchant_id,
    ).cancel_payment(actor, payment_id, payload)


@router.post(
    "/webhooks/midtrans",
    response_model=WebhookAckResponse,
    dependencies=[Depends(rate_limit_payment_webhook)],
)
def midtrans_webhook_notification(
    payload: MidtransWebhookPayload,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
    verifier: MidtransSignatureVerifier = Depends(get_signature_verifier),
) -> WebhookAckResponse:
    """Public Midtrans Core API HTTP Notification Webhook (no user session; SHA-512 verified)."""
    return WebhookProcessingService(
        db,
        signature_verifier=verifier,
        configured_merchant_id=settings.midtrans_merchant_id,
    ).process_midtrans_notification(payload)
