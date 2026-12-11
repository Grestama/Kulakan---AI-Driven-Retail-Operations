"""PaymentProvider abstraction and normalized DTOs for Phase 9 Midtrans Core API QRIS."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

_WIB_TZ = timezone(timedelta(hours=7))


def parse_midtrans_timestamp(raw: str | None) -> datetime | None:
    """Parse a Midtrans timestamp string into timezone-aware UTC without inventing values.

    Midtrans Core API returns timestamps such as ``"2026-12-05 14:30:00"`` in Indonesia Western
    Time (WIB, UTC+07:00) or ISO-8601 strings with explicit timezone offsets.
    Returns ``None`` whenever ``raw`` is omitted or blank.
    """
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    # Handle trailing Z for UTC
    iso_candidate = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
    try:
        dt = datetime.fromisoformat(iso_candidate)
    except ValueError:
        try:
            dt = datetime.strptime(cleaned, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_WIB_TZ)
    return dt.astimezone(UTC)


@dataclass(frozen=True)
class GatewayQRISItemDetail:
    """Line item forwarded to Midtrans Core API item_details for audit transparency."""

    item_id: str
    name: str
    unit_price: Decimal
    quantity: int


@dataclass(frozen=True)
class GatewayQRISChargeRequest:
    """Normalized backend-derived Dynamic QRIS charge request sent to PaymentProvider."""

    gateway_order_id: str
    amount: Decimal
    currency: str = "IDR"
    acquirer: str | None = None
    notification_url: str | None = None
    idempotency_key: str | None = None
    expiry_minutes: int | None = None
    items: tuple[GatewayQRISItemDetail, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class GatewayQRISChargeResult:
    """Normalized result returned by Midtrans Core API POST /v2/charge (payment_type=qris)."""

    provider: str
    gateway_order_id: str
    gateway_transaction_id: str
    merchant_id: str | None
    payment_type: str
    acquirer: str | None
    gross_amount: Decimal
    currency: str
    transaction_status: str
    fraud_status: str | None
    status_code: str
    status_message: str | None
    qr_string: str | None
    qr_code_url: str | None
    expiry_time: datetime | None
    transaction_time: datetime | None


@dataclass(frozen=True)
class GatewayTransactionStatusResult:
    """Normalized result returned by Midtrans Core API GET /v2/{order_id}/status."""

    provider: str
    found: bool
    gateway_order_id: str
    gateway_transaction_id: str | None = None
    merchant_id: str | None = None
    payment_type: str | None = None
    acquirer: str | None = None
    gross_amount: Decimal | None = None
    currency: str | None = None
    transaction_status: str | None = None
    fraud_status: str | None = None
    status_code: str | None = None
    status_message: str | None = None
    expiry_time: datetime | None = None
    transaction_time: datetime | None = None
    settlement_time: datetime | None = None


@dataclass(frozen=True)
class GatewayCancelResult:
    """Normalized result returned by Midtrans Core API /cancel or /expire endpoints."""

    provider: str
    gateway_order_id: str
    gateway_transaction_id: str | None
    transaction_status: str
    status_code: str
    status_message: str | None


class PaymentProvider(ABC):
    """Clean backend gateway contract decoupling domain services from HTTP transport details."""

    provider_name: str = "midtrans"

    @abstractmethod
    def create_qris_charge(
        self,
        request: GatewayQRISChargeRequest,
    ) -> GatewayQRISChargeResult:
        """Initiate a Dynamic QRIS charge and return normalized QR & transaction metadata."""

    @abstractmethod
    def get_transaction_status(
        self,
        gateway_order_id: str,
    ) -> GatewayTransactionStatusResult:
        """Query Midtrans GET Status API as authoritative source of truth for reconciliation."""

    @abstractmethod
    def cancel_transaction(
        self,
        gateway_order_id: str,
    ) -> GatewayCancelResult:
        """Request transaction cancellation at Midtrans before releasing local resources."""

    @abstractmethod
    def expire_transaction(
        self,
        gateway_order_id: str,
    ) -> GatewayCancelResult:
        """Request transaction expiration at Midtrans."""

    def verify_credentials(self) -> tuple[bool, str]:
        """Verify that configured provider credentials and environment are accepted."""
        raise NotImplementedError("verify_credentials is not implemented for this provider.")
