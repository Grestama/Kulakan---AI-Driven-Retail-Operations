"""Per-merchant in-memory circuit breaker protecting gateway availability."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from app.modules.payments.exceptions import PaymentProviderError


@dataclass
class _CircuitState:
    consecutive_failures: int = 0
    opened_until: float | None = None


class MerchantCircuitBreaker:
    """Thread-safe per-merchant circuit breaker preventing cascade timeouts across tenants."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        recovery_seconds: float = 30.0,
    ) -> None:
        self._failure_threshold = max(2, failure_threshold)
        self._recovery_seconds = max(5.0, recovery_seconds)
        self._states: dict[str, _CircuitState] = {}
        self._lock = threading.Lock()

    def allow_request(self, key: str) -> None:
        """Raise PaymentProviderError (503) if circuit is currently open for `key`."""
        now = time.monotonic()
        with self._lock:
            state = self._states.get(key)
            if state is None or state.opened_until is None:
                return
            if now < state.opened_until:
                retry_after = max(1, int(state.opened_until - now))
                raise PaymentProviderError(
                    "Layanan Midtrans untuk merchant ini sedang mengalami gangguan sementara. "
                    "Pembayaran Tunai tetap dapat digunakan; coba QRIS lagi beberapa saat.",
                    details={"circuit_open": True, "retry_after_seconds": retry_after},
                )
            # Half-open: allow one probe through by resetting opened_until while keeping count
            state.opened_until = None

    def record_success(self, key: str) -> None:
        """Reset failure count and close circuit after a healthy provider response."""
        with self._lock:
            self._states.pop(key, None)

    def record_failure(self, key: str) -> None:
        """Increment failure count and trip circuit when threshold is reached."""
        now = time.monotonic()
        with self._lock:
            state = self._states.setdefault(key, _CircuitState())
            state.consecutive_failures += 1
            if state.consecutive_failures >= self._failure_threshold:
                state.opened_until = now + self._recovery_seconds

    def is_open(self, key: str) -> bool:
        """Return True if circuit for `key` is currently open."""
        now = time.monotonic()
        with self._lock:
            state = self._states.get(key)
            return bool(state and state.opened_until is not None and now < state.opened_until)

    def reset(self) -> None:
        """Clear all tracked circuit states (for unit/integration tests)."""
        with self._lock:
            self._states.clear()


_DEFAULT_BREAKER = MerchantCircuitBreaker()


def get_merchant_circuit_breaker() -> MerchantCircuitBreaker:
    """Return shared process-level MerchantCircuitBreaker instance."""
    return _DEFAULT_BREAKER
