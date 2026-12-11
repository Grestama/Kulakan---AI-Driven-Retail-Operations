"""Pydantic v2 request and response schemas for Phase 9 Midtrans QRIS Payments."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.payments.enums import (
    NotificationProcessingStatus,
    PaymentAttemptStatus,
    PaymentStatus,
    ReconciliationStatus,
    StockReservationStatus,
)
from app.modules.pos.enums import SaleStatus, StockDeductionStatus


class CreateQRISPaymentRequest(BaseModel):
    """Create or retry a Dynamic QRIS payment for a confirmed Sale order.

    ``extra="forbid"`` guarantees the frontend can NEVER inject ``amount``, ``gross_amount``,
    ``currency``, or ``status`` — all financial amounts are derived strictly from the persisted
    Sale record on the backend.
    """

    model_config = ConfigDict(extra="forbid")

    sale_id: uuid.UUID
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    acquirer: str | None = Field(default=None, max_length=64)

    @field_validator("idempotency_key", "acquirer", mode="before")
    @classmethod
    def _strip_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class CreateCashPaymentRequest(BaseModel):
    """Record a backend-validated cash payment for a confirmed Sale order."""

    model_config = ConfigDict(extra="forbid")

    sale_id: uuid.UUID
    cash_received: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    notes: str | None = Field(default=None, max_length=300)

    @field_validator("idempotency_key", "notes", mode="before")
    @classmethod
    def _strip_cash_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class CancelPaymentRequest(BaseModel):
    """Explicit cashier/owner request to cancel a pending QRIS payment attempt."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)


class MidtransWebhookPayload(BaseModel):
    """Midtrans Core API HTTP notification payload parser.

    ``extra="ignore"`` ensures new Midtrans webhook attributes never break ingestion, while
    keeping exact raw string values for ``order_id``, ``status_code``, and ``gross_amount``
    required by SHA-512 signature verification.
    """

    model_config = ConfigDict(extra="ignore")

    order_id: str = Field(min_length=1, max_length=128)
    status_code: str = Field(min_length=1, max_length=16)
    gross_amount: str = Field(min_length=1, max_length=32)
    signature_key: str = Field(min_length=1, max_length=256)
    transaction_status: str = Field(min_length=1, max_length=64)

    transaction_id: str | None = Field(default=None, max_length=128)
    merchant_id: str | None = Field(default=None, max_length=64)
    payment_type: str | None = Field(default=None, max_length=64)
    currency: str | None = Field(default=None, max_length=16)
    fraud_status: str | None = Field(default=None, max_length=64)
    acquirer: str | None = Field(default=None, max_length=64)
    issuer: str | None = Field(default=None, max_length=64)
    status_message: str | None = Field(default=None, max_length=500)
    transaction_time: str | None = Field(default=None, max_length=64)
    settlement_time: str | None = Field(default=None, max_length=64)
    expiry_time: str | None = Field(default=None, max_length=64)

    @field_validator("status_code", "gross_amount", mode="before")
    @classmethod
    def _coerce_numeric_to_str(cls, value: object) -> object:
        if isinstance(value, (int, float, Decimal)):
            return str(value)
        return value


class StockReservationResponse(BaseModel):
    """Read-only representation of a temporary FEFO stock reservation."""

    id: uuid.UUID
    sale_item_id: uuid.UUID
    batch_id: uuid.UUID
    product_id: uuid.UUID
    reserved_quantity: int
    status: StockReservationStatus
    expires_at: datetime | None = None
    consumed_at: datetime | None = None
    released_at: datetime | None = None
    release_reason: str | None = None


class PaymentAttemptResponse(BaseModel):
    """Public-safe gateway payment attempt representation (zero credentials)."""

    id: uuid.UUID
    payment_id: uuid.UUID
    sale_id: uuid.UUID
    attempt_number: int
    provider: str
    payment_method: str
    acquirer: str | None = None
    amount: Decimal
    currency: str
    gateway_order_id: str
    gateway_transaction_id: str | None = None
    status: PaymentAttemptStatus
    gateway_transaction_status: str | None = None
    fraud_status: str | None = None
    qr_string: str | None = None
    qr_code_url: str | None = None
    qris_expires_at: datetime | None = None
    gateway_status_code: str | None = None
    gateway_status_message: str | None = None
    error_code: str | None = None
    paid_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    reservations: list[StockReservationResponse] = Field(default_factory=list)


class PaymentStatusHistoryResponse(BaseModel):
    """Append-only payment lifecycle status transition audit entry."""

    id: uuid.UUID
    payment_attempt_id: uuid.UUID
    previous_status: str | None = None
    new_status: str
    gateway_transaction_status: str | None = None
    source: str
    reason: str | None = None
    actor_id: uuid.UUID | None = None
    created_at: datetime


class PaymentResponse(BaseModel):
    """Primary Payment response linked 1-to-1 with a confirmed Sale order."""

    id: uuid.UUID
    store_id: uuid.UUID
    sale_id: uuid.UUID
    transaction_number: str | None = None
    sale_status: SaleStatus
    stock_deduction_status: StockDeductionStatus
    provider: str
    payment_method: str
    amount: Decimal
    currency: str
    status: PaymentStatus
    reconciliation_status: ReconciliationStatus
    active_attempt_id: uuid.UUID | None = None
    gateway_order_id: str | None = None
    gateway_transaction_id: str | None = None
    paid_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    active_attempt: PaymentAttemptResponse | None = None
    attempts_count: int = 0
    idempotent_replay: bool = False


class CashPaymentResponse(BaseModel):
    """Response for a verified cash payment including calculated customer change."""

    payment: PaymentResponse
    cash_received: Decimal
    change_amount: Decimal


class QRISDisplayResponse(BaseModel):
    """Minimal safe QRIS payload returned to cashier POS screen for customer scanning."""

    payment_id: uuid.UUID
    sale_id: uuid.UUID
    transaction_number: str | None = None
    attempt_id: uuid.UUID
    attempt_number: int
    gateway_order_id: str
    gateway_transaction_id: str | None = None
    status: PaymentStatus
    attempt_status: PaymentAttemptStatus
    reconciliation_status: ReconciliationStatus
    amount: Decimal
    currency: str
    payment_method: str
    acquirer: str | None = None
    qr_string: str | None = None
    qr_code_url: str | None = None
    qris_expires_at: datetime | None = None
    paid_at: datetime | None = None


class PaymentAttemptHistoryResponse(BaseModel):
    """Full audit timeline of attempts and status transitions for a Payment."""

    payment_id: uuid.UUID
    sale_id: uuid.UUID
    payment_status: PaymentStatus
    reconciliation_status: ReconciliationStatus
    attempts: list[PaymentAttemptResponse]
    status_history: list[PaymentStatusHistoryResponse]


class WebhookAckResponse(BaseModel):
    """Safe acknowledgement payload returned to Midtrans HTTP notification webhook."""

    received: bool = True
    event_id: uuid.UUID
    processing_status: NotificationProcessingStatus
    payment_id: uuid.UUID | None = None
    payment_status: PaymentStatus | None = None
    duplicate: bool = False
    note: str | None = None
