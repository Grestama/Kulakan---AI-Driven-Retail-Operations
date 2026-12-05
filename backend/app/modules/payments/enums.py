"""Canonical Phase 9 Payment, Attempt, Notification, and Stock Reservation enums & transitions."""

from enum import StrEnum


class PaymentStatus(StrEnum):
    """Aggregate payment status for a Sale."""

    PENDING = "pending"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    PAID = "paid"
    FAILED = "failed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class PaymentAttemptStatus(StrEnum):
    """Lifecycle status of an individual gateway payment attempt."""

    INITIATING = "initiating"
    PENDING = "pending"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    PAID = "paid"
    FAILED = "failed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class ReconciliationStatus(StrEnum):
    """Operational reconciliation state for ambiguous or late-settled payments."""

    NONE = "none"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    RECONCILED = "reconciled"
    MANUAL_STOCK_RECONCILIATION_REQUIRED = "manual_stock_reconciliation_required"


class NotificationVerificationStatus(StrEnum):
    """Signature and identity verification outcome for an incoming payment webhook."""

    VERIFIED = "verified"
    REJECTED_INVALID_SIGNATURE = "rejected_invalid_signature"
    REJECTED_MISMATCH = "rejected_mismatch"


class NotificationProcessingStatus(StrEnum):
    """Processing outcome for a persisted PaymentNotificationEvent."""

    RECEIVED = "received"
    PROCESSED = "processed"
    IGNORED_DUPLICATE = "ignored_duplicate"
    IGNORED_OUT_OF_ORDER = "ignored_out_of_order"
    FAILED = "failed"


class StockReservationStatus(StrEnum):
    """Lifecycle status of a temporary FEFO stock reservation."""

    ACTIVE = "active"
    CONSUMED = "consumed"
    RELEASED = "released"


ACTIVE_ATTEMPT_STATUSES: frozenset[PaymentAttemptStatus] = frozenset(
    {
        PaymentAttemptStatus.INITIATING,
        PaymentAttemptStatus.PENDING,
        PaymentAttemptStatus.RECONCILIATION_REQUIRED,
    }
)

TERMINAL_ATTEMPT_STATUSES: frozenset[PaymentAttemptStatus] = frozenset(
    {
        PaymentAttemptStatus.PAID,
        PaymentAttemptStatus.FAILED,
        PaymentAttemptStatus.EXPIRED,
        PaymentAttemptStatus.CANCELLED,
    }
)

VALID_ATTEMPT_TRANSITIONS: dict[PaymentAttemptStatus, frozenset[PaymentAttemptStatus]] = {
    PaymentAttemptStatus.INITIATING: frozenset(
        {
            PaymentAttemptStatus.PENDING,
            PaymentAttemptStatus.RECONCILIATION_REQUIRED,
            PaymentAttemptStatus.FAILED,
            PaymentAttemptStatus.CANCELLED,
        }
    ),
    PaymentAttemptStatus.PENDING: frozenset(
        {
            PaymentAttemptStatus.PAID,
            PaymentAttemptStatus.FAILED,
            PaymentAttemptStatus.EXPIRED,
            PaymentAttemptStatus.CANCELLED,
            PaymentAttemptStatus.RECONCILIATION_REQUIRED,
        }
    ),
    PaymentAttemptStatus.RECONCILIATION_REQUIRED: frozenset(
        {
            PaymentAttemptStatus.PENDING,
            PaymentAttemptStatus.PAID,
            PaymentAttemptStatus.FAILED,
            PaymentAttemptStatus.EXPIRED,
            PaymentAttemptStatus.CANCELLED,
        }
    ),
    PaymentAttemptStatus.PAID: frozenset(),
    # Late verified settlement from gateway can resolve an expired/failed attempt safely
    # while never allowing downgrade back to pending.
    PaymentAttemptStatus.EXPIRED: frozenset({PaymentAttemptStatus.PAID}),
    PaymentAttemptStatus.FAILED: frozenset({PaymentAttemptStatus.PAID}),
    PaymentAttemptStatus.CANCELLED: frozenset({PaymentAttemptStatus.PAID}),
}


def is_valid_attempt_transition(
    current: PaymentAttemptStatus,
    target: PaymentAttemptStatus,
) -> bool:
    """Return True only when transitioning a PaymentAttempt from current -> target is valid."""
    return target in VALID_ATTEMPT_TRANSITIONS.get(current, frozenset())
