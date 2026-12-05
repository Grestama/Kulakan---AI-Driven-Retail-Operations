"""Phase 8 -> Phase 9 integration contracts (Payment verification & stock reservation hooks).

Phase 8 intentionally does NOT implement Midtrans API calls, Dynamic QRIS generation,
payment webhooks, or temporary stock reservations. This module defines the clean typed
boundaries that Phase 9 will plug into without rewriting Phase 8 POS code.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

from app.db.models.sale import Sale
from app.modules.pos.enums import SaleStatus, StockDeductionStatus
from app.modules.pos.exceptions import InvalidPOSDataError, InvalidSaleStateError
from app.modules.pos.pricing_service import quantize_money


@runtime_checkable
class StockReservationPort(Protocol):
    """Integration hook for Phase 9 temporary stock reservations during pending payments.

    PRD §9.1d and FR-012 mention releasing temporary reservations on QRIS expiry, but do not
    yet define reservation TTL or concurrency rules. Phase 8 binds NoOpStockReservationPort.
    """

    @property
    def policy_status(self) -> str: ...

    def get_reserved_quantity(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> int: ...


class NoOpStockReservationPort:
    """Default Phase 8 read-only placeholder returning zero reserved stock."""

    @property
    def policy_status(self) -> str:
        return "not_implemented_deferred_to_phase_9"

    def get_reserved_quantity(
        self,
        *,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> int:
        _ = (store_id, product_id)
        return 0


@dataclass(frozen=True)
class VerifiedPaymentSettlement:
    """Authoritative backend-verified payment payload passed from Phase 9 into POS finalization."""

    sale_id: uuid.UUID
    transaction_number: str
    paid_at: datetime
    payment_method: str
    payment_reference: str
    verified_gross_amount: Decimal
    gateway_event_id: str


def build_sale_item_stock_idempotency_key(
    *,
    sale_id: uuid.UUID,
    sale_item_id: uuid.UUID,
) -> str:
    """Deterministic Phase 6 FEFO idempotency key preventing duplicate stock deduction per line."""
    return f"sale:{sale_id}:item:{sale_item_id}"


def validate_settlement_preconditions(
    sale: Sale,
    settlement: VerifiedPaymentSettlement,
) -> None:
    """Verify invariants before Phase 9 marks a Sale Paid and triggers atomic FEFO deduction."""
    if sale.id != settlement.sale_id:
        raise InvalidPOSDataError("Payment settlement sale_id does not match target Sale.")
    if sale.transaction_number != settlement.transaction_number:
        raise InvalidPOSDataError(
            "Payment settlement transaction_number does not match target Sale."
        )
    if SaleStatus(sale.status) != SaleStatus.AWAITING_PAYMENT:
        raise InvalidSaleStateError(f"Sale in status '{sale.status}' cannot be settled as paid.")
    if StockDeductionStatus(sale.stock_deduction_status) != StockDeductionStatus.NOT_DEDUCTED:
        raise InvalidSaleStateError(
            "Inventory stock was already deducted for this sale; duplicate deduction blocked."
        )
    expected_amount = quantize_money(Decimal(sale.grand_total))
    settled_amount = quantize_money(settlement.verified_gross_amount)
    if settled_amount != expected_amount:
        raise InvalidPOSDataError(
            f"Verified payment amount ({settled_amount}) does not match order total "
            f"({expected_amount})."
        )
