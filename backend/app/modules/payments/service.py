"""Unified PaymentService facade aggregating Creation, Webhook, Reconciliation & Reservations."""

from sqlalchemy.orm import Session

from app.integrations.midtrans.base import PaymentProvider
from app.integrations.midtrans.signature import MidtransSignatureVerifier
from app.modules.payments.creation_service import PaymentCreationService
from app.modules.payments.reconciliation_service import PaymentReconciliationService
from app.modules.payments.reservation_service import StockReservationService
from app.modules.payments.webhook_service import WebhookProcessingService


class PaymentService:
    """Cohesive orchestrator facade for Phase 9 Midtrans Dynamic QRIS Payment services."""

    def __init__(
        self,
        session: Session,
        *,
        provider: PaymentProvider | None = None,
        signature_verifier: MidtransSignatureVerifier | None = None,
        configured_merchant_id: str | None = None,
    ) -> None:
        self.reservations = StockReservationService(session)
        self.reconciliation = PaymentReconciliationService(
            session,
            provider=provider,
            configured_merchant_id=configured_merchant_id,
        )
        self.creation = (
            PaymentCreationService(session, provider=provider) if provider is not None else None
        )
        self.webhook = (
            WebhookProcessingService(
                session,
                signature_verifier=signature_verifier,
                configured_merchant_id=configured_merchant_id,
            )
            if signature_verifier is not None
            else None
        )
