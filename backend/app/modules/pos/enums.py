"""Canonical POS transaction lifecycle enums and validated status transition guards."""

from enum import StrEnum


class SaleStatus(StrEnum):
    """Transaction lifecycle aligned with PRD Section 16.2 and Phase 8-9 boundaries."""

    DRAFT = "draft"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    AWAITING_PAYMENT = "awaiting_payment"
    PAID = "paid"
    FAILED = "failed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class StockDeductionStatus(StrEnum):
    """Explicit guard preventing premature or duplicate FEFO stock deduction."""

    NOT_DEDUCTED = "not_deducted"
    DEDUCTED = "deducted"


class IngredientDeductionStatus(StrEnum):
    """Separated Phase 6 status tracking recipe-based ingredient deduction lifecycle."""

    NOT_APPLICABLE = "not_applicable"
    PENDING = "pending"
    COMPLETED = "completed"
    REQUIRES_REVIEW = "requires_review"
    PARTIALLY_REVERSED = "partially_reversed"
    REVERSED = "reversed"


class SaleRefundStatus(StrEnum):
    """Explicit refund / post-settlement reversal status separated from SaleStatus."""

    NONE = "none"
    PARTIALLY_REFUNDED = "partially_refunded"
    REFUNDED = "refunded"
    CANCELLED_POST_SALE = "cancelled_post_sale"


class SaleInputSource(StrEnum):
    """Tracks whether a POS transaction originated from manual input, Voice AI, or both."""

    MANUAL = "manual"
    VOICE = "voice"
    MIXED = "mixed"


class SaleItemSource(StrEnum):
    """Tracks whether an individual line item was added manually or from Voice AI."""

    MANUAL = "manual"
    VOICE = "voice"


EDITABLE_CART_STATUSES: frozenset[SaleStatus] = frozenset(
    {
        SaleStatus.DRAFT,
        SaleStatus.AWAITING_CONFIRMATION,
    }
)

ORDER_STATUSES: frozenset[SaleStatus] = frozenset(
    {
        SaleStatus.AWAITING_PAYMENT,
        SaleStatus.PAID,
        SaleStatus.FAILED,
        SaleStatus.EXPIRED,
        SaleStatus.CANCELLED,
    }
)

CANCELLABLE_SALE_STATUSES: frozenset[SaleStatus] = frozenset(
    {
        SaleStatus.DRAFT,
        SaleStatus.AWAITING_CONFIRMATION,
        SaleStatus.AWAITING_PAYMENT,
        SaleStatus.FAILED,
        SaleStatus.EXPIRED,
    }
)

# Strictly validated state machine: no free-form status jumps allowed.
VALID_SALE_TRANSITIONS: dict[SaleStatus, frozenset[SaleStatus]] = {
    SaleStatus.DRAFT: frozenset(
        {
            SaleStatus.AWAITING_CONFIRMATION,
            SaleStatus.AWAITING_PAYMENT,
            SaleStatus.CANCELLED,
        }
    ),
    SaleStatus.AWAITING_CONFIRMATION: frozenset(
        {
            SaleStatus.DRAFT,
            SaleStatus.AWAITING_PAYMENT,
            SaleStatus.CANCELLED,
        }
    ),
    SaleStatus.AWAITING_PAYMENT: frozenset(
        {
            SaleStatus.PAID,
            SaleStatus.FAILED,
            SaleStatus.EXPIRED,
            SaleStatus.CANCELLED,
        }
    ),
    SaleStatus.PAID: frozenset(),
    # FR-012 & PRD §9.1d: expired or failed orders may retry payment (-> AWAITING_PAYMENT),
    # be cancelled explicitly (-> CANCELLED), or settle if Midtrans confirms late payment (-> PAID).
    SaleStatus.FAILED: frozenset(
        {
            SaleStatus.AWAITING_PAYMENT,
            SaleStatus.PAID,
            SaleStatus.CANCELLED,
        }
    ),
    SaleStatus.EXPIRED: frozenset(
        {
            SaleStatus.AWAITING_PAYMENT,
            SaleStatus.PAID,
            SaleStatus.CANCELLED,
        }
    ),
    SaleStatus.CANCELLED: frozenset(),
}

# Payment settlement states can ONLY be entered via verified backend payment integration (Phase 9).
PAYMENT_GATEWAY_CONTROLLED_STATUSES: frozenset[SaleStatus] = frozenset(
    {
        SaleStatus.PAID,
        SaleStatus.FAILED,
        SaleStatus.EXPIRED,
    }
)


def is_valid_sale_transition(current: SaleStatus, target: SaleStatus) -> bool:
    """Return True only when transitioning from current -> target is permitted."""
    return target in VALID_SALE_TRANSITIONS.get(current, frozenset())
