"""Serializers converting Phase 9 ORM entities into credential-safe API responses."""

from decimal import Decimal

from app.db.models.payment import Payment, PaymentAttempt, PaymentStatusHistory
from app.db.models.sale import Sale
from app.db.models.stock_reservation import StockReservation
from app.modules.payments.enums import (
    PaymentAttemptStatus,
    PaymentStatus,
    ReconciliationStatus,
    StockReservationStatus,
)
from app.modules.payments.schemas import (
    PaymentAttemptHistoryResponse,
    PaymentAttemptResponse,
    PaymentResponse,
    PaymentStatusHistoryResponse,
    QRISDisplayResponse,
    StockReservationResponse,
)
from app.modules.pos.enums import SaleStatus, StockDeductionStatus
from app.modules.pos.pricing_service import quantize_money


def to_reservation_response(res: StockReservation) -> StockReservationResponse:
    """Serialize a StockReservation row."""
    return StockReservationResponse(
        id=res.id,
        sale_item_id=res.sale_item_id,
        batch_id=res.batch_id,
        product_id=res.product_id,
        reserved_quantity=res.reserved_quantity,
        status=StockReservationStatus(res.status),
        expires_at=res.expires_at,
        consumed_at=res.consumed_at,
        released_at=res.released_at,
        release_reason=res.release_reason,
    )


def to_attempt_response(
    attempt: PaymentAttempt,
    *,
    reservations: list[StockReservation] | None = None,
) -> PaymentAttemptResponse:
    """Serialize a PaymentAttempt with optional reservations (zero credentials)."""
    res_list = reservations if reservations is not None else list(attempt.reservations or [])
    return PaymentAttemptResponse(
        id=attempt.id,
        payment_id=attempt.payment_id,
        sale_id=attempt.sale_id,
        attempt_number=attempt.attempt_number,
        provider=attempt.provider,
        payment_method=attempt.payment_method,
        acquirer=attempt.acquirer,
        amount=quantize_money(Decimal(attempt.amount)),
        currency=attempt.currency,
        gateway_order_id=attempt.gateway_order_id,
        gateway_transaction_id=attempt.gateway_transaction_id,
        status=PaymentAttemptStatus(attempt.status),
        gateway_transaction_status=attempt.gateway_transaction_status,
        fraud_status=attempt.fraud_status,
        qr_string=attempt.qr_string,
        qr_code_url=attempt.qr_code_url,
        qris_expires_at=attempt.qris_expires_at,
        gateway_status_code=attempt.gateway_status_code,
        gateway_status_message=attempt.gateway_status_message,
        error_code=attempt.error_code,
        paid_at=attempt.paid_at,
        created_at=attempt.created_at,
        updated_at=attempt.updated_at,
        reservations=[to_reservation_response(r) for r in res_list],
    )


def to_status_history_response(entry: PaymentStatusHistory) -> PaymentStatusHistoryResponse:
    """Serialize a PaymentStatusHistory row."""
    return PaymentStatusHistoryResponse(
        id=entry.id,
        payment_attempt_id=entry.payment_attempt_id,
        previous_status=entry.previous_status,
        new_status=entry.new_status,
        gateway_transaction_status=entry.gateway_transaction_status,
        source=entry.source,
        reason=entry.reason,
        actor_id=entry.actor_id,
        created_at=entry.created_at,
    )


def to_payment_response(
    payment: Payment,
    sale: Sale,
    *,
    attempts: list[PaymentAttempt] | None = None,
    idempotent_replay: bool = False,
) -> PaymentResponse:
    """Serialize aggregate Payment + active/latest attempt state."""
    attempt_list = attempts if attempts is not None else list(payment.attempts or [])
    selected_attempt: PaymentAttempt | None = None
    if payment.active_attempt_id is not None:
        for att in attempt_list:
            if att.id == payment.active_attempt_id:
                selected_attempt = att
                break
    if selected_attempt is None and attempt_list:
        selected_attempt = attempt_list[-1]

    return PaymentResponse(
        id=payment.id,
        store_id=payment.store_id,
        sale_id=payment.sale_id,
        transaction_number=sale.transaction_number,
        sale_status=SaleStatus(sale.status),
        stock_deduction_status=StockDeductionStatus(sale.stock_deduction_status),
        provider=payment.provider,
        payment_method=payment.payment_method,
        amount=quantize_money(Decimal(payment.amount)),
        currency=payment.currency,
        status=PaymentStatus(payment.status),
        reconciliation_status=ReconciliationStatus(payment.reconciliation_status),
        active_attempt_id=payment.active_attempt_id,
        gateway_order_id=payment.gateway_order_id,
        gateway_transaction_id=payment.gateway_transaction_id,
        paid_at=payment.paid_at,
        created_at=payment.created_at,
        updated_at=payment.updated_at,
        active_attempt=to_attempt_response(selected_attempt) if selected_attempt else None,
        attempts_count=len(attempt_list),
        idempotent_replay=idempotent_replay,
    )


def to_qris_display_response(
    payment: Payment,
    sale: Sale,
    attempt: PaymentAttempt,
) -> QRISDisplayResponse:
    """Serialize safe QRIS display metadata for the POS screen."""
    return QRISDisplayResponse(
        payment_id=payment.id,
        sale_id=payment.sale_id,
        transaction_number=sale.transaction_number,
        attempt_id=attempt.id,
        attempt_number=attempt.attempt_number,
        gateway_order_id=attempt.gateway_order_id,
        gateway_transaction_id=attempt.gateway_transaction_id,
        status=PaymentStatus(payment.status),
        attempt_status=PaymentAttemptStatus(attempt.status),
        reconciliation_status=ReconciliationStatus(payment.reconciliation_status),
        amount=quantize_money(Decimal(attempt.amount)),
        currency=attempt.currency,
        payment_method=attempt.payment_method,
        acquirer=attempt.acquirer,
        qr_string=attempt.qr_string,
        qr_code_url=attempt.qr_code_url,
        qris_expires_at=attempt.qris_expires_at,
        paid_at=attempt.paid_at or payment.paid_at,
    )


def to_attempt_history_response(
    payment: Payment,
    attempts: list[PaymentAttempt],
    histories: list[PaymentStatusHistory],
) -> PaymentAttemptHistoryResponse:
    """Serialize full retry attempts and status history for a Payment."""
    return PaymentAttemptHistoryResponse(
        payment_id=payment.id,
        sale_id=payment.sale_id,
        payment_status=PaymentStatus(payment.status),
        reconciliation_status=ReconciliationStatus(payment.reconciliation_status),
        attempts=[to_attempt_response(a) for a in attempts],
        status_history=[to_status_history_response(h) for h in histories],
    )
