"""Domain and gateway integration exceptions for Phase 9 Midtrans QRIS Payments."""

from app.shared.exceptions.base import (
    ConflictError,
    ExternalServiceError,
    NotFoundError,
    UnauthorizedError,
    ValidationAppError,
)


class PaymentNotFoundError(NotFoundError):
    """Raised when a Payment or PaymentAttempt does not exist."""

    error_code = "PAYMENT_NOT_FOUND"


class InvalidPaymentDataError(ValidationAppError):
    """Raised when payment input, currency, amount, or webhook payload is invalid."""

    error_code = "INVALID_PAYMENT_DATA"


class InvalidPaymentStateError(ConflictError):
    """Raised when an operation violates Sale, Payment, or PaymentAttempt lifecycle rules."""

    error_code = "INVALID_PAYMENT_STATE"


class ActivePaymentAttemptExistsError(ConflictError):
    """Raised when creating a second active payment attempt for an order that already has one."""

    error_code = "ACTIVE_PAYMENT_ATTEMPT_EXISTS"


class PaymentIdempotencyConflictError(ConflictError):
    """Raised when a payment idempotency key is reused with mismatched parameters."""

    error_code = "PAYMENT_IDEMPOTENCY_CONFLICT"


class PaymentSignatureInvalidError(UnauthorizedError):
    """Raised when a Midtrans webhook signature fails constant-time SHA-512 verification."""

    error_code = "INVALID_PAYMENT_SIGNATURE"


class PaymentVerificationMismatchError(ValidationAppError):
    """Raised when verified webhook/status metadata mismatches local order amount/currency/ID."""

    error_code = "PAYMENT_VERIFICATION_MISMATCH"


class PaymentProviderNotConfiguredError(ExternalServiceError):
    """Raised when required Midtrans credentials or URLs are missing in configuration."""

    status_code = 503
    error_code = "PAYMENT_PROVIDER_UNAVAILABLE"


class PaymentProviderTimeoutError(ExternalServiceError):
    """Raised when Midtrans API times out (outcome unknown — requires status reconciliation)."""

    status_code = 504
    error_code = "PAYMENT_PROVIDER_TIMEOUT"


class PaymentProviderRejectedError(ExternalServiceError):
    """Raised when Midtrans definitively rejects a payment charge or cancel request."""

    status_code = 502
    error_code = "PAYMENT_PROVIDER_REJECTED"


class PaymentProviderRateLimitError(ExternalServiceError):
    """Raised when Midtrans rate-limits outgoing API calls."""

    status_code = 503
    error_code = "PAYMENT_PROVIDER_RATE_LIMITED"


class PaymentProviderError(ExternalServiceError):
    """Raised when Midtrans returns an unexpected network, HTTP, or malformed JSON error."""

    status_code = 502
    error_code = "PAYMENT_PROVIDER_ERROR"
