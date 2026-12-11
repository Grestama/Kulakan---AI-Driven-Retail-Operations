"""In-memory sliding-window rate limiter for authentication endpoints.

Limitations:
    This implementation stores timestamps in process memory protected by a threading
    lock. It works cleanly for single-process development servers and deterministic
    tests, but multi-worker or horizontally scaled production deployments require a
    shared distributed backend (e.g., Redis) to enforce limits across all workers.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, Request

from app.core.config.settings import Settings
from app.shared.dependencies.database import get_settings_dependency
from app.shared.exceptions.base import RateLimitExceededError


class InMemoryRateLimiter:
    """Thread-safe sliding-window in-memory rate limiter."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check_rate_limit(
        self,
        key: str,
        *,
        max_requests: int,
        window_seconds: int = 60,
        message: str = "Too many authentication requests. Please try again later.",
    ) -> None:
        """Record a hit for `key` and raise RateLimitExceededError if limit exceeded."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                raise RateLimitExceededError(message)
            bucket.append(now)

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets (primarily for test isolation)."""
        with self._lock:
            self._buckets.clear()


def extract_client_ip(request: Request) -> str:
    """Extract client IP address safely without trusting arbitrary spoofed headers."""
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


def _get_rate_limiter(request: Request) -> InMemoryRateLimiter:
    limiter = getattr(request.app.state, "rate_limiter", None)
    if isinstance(limiter, InMemoryRateLimiter):
        return limiter
    limiter = InMemoryRateLimiter()
    request.app.state.rate_limiter = limiter
    return limiter


def rate_limit_login(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply configured per-minute rate limiting to the login endpoint."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"auth:login:{client_ip}",
        max_requests=settings.auth_login_rate_limit_per_minute,
        window_seconds=60,
    )


def rate_limit_register(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply configured per-minute rate limiting to the UMKM registration endpoint."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"auth:register:{client_ip}",
        max_requests=settings.auth_login_rate_limit_per_minute,
        window_seconds=60,
        message="Terlalu banyak percobaan pendaftaran akun. Silakan tunggu sebentar.",
    )


def rate_limit_refresh(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply configured per-minute rate limiting to the token refresh endpoint."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"auth:refresh:{client_ip}",
        max_requests=settings.auth_refresh_rate_limit_per_minute,
        window_seconds=60,
    )


def rate_limit_voice(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply configured per-minute rate limiting to Voice AI audio processing endpoints."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"voice:process:{client_ip}",
        max_requests=settings.voice_rate_limit_per_minute,
        window_seconds=60,
        message="Too many voice processing requests. Please try again later.",
    )


def rate_limit_payment_webhook(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply configured per-minute rate limiting to the public Midtrans webhook endpoint."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"payment:webhook:{client_ip}",
        max_requests=settings.payment_webhook_rate_limit_per_minute,
        window_seconds=60,
        message="Too many payment webhook requests. Please try again later.",
    )


def rate_limit_ocr(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply configured per-minute rate limiting to Vision OCR upload & processing endpoints."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"ocr:process:{client_ip}",
        max_requests=settings.ocr_rate_limit_per_minute,
        window_seconds=60,
        message="Too many OCR upload or processing requests. Please try again later.",
    )


def rate_limit_payment_api(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply configured per-minute rate limiting to authenticated payment initiation/status APIs."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"payment:api:{client_ip}",
        max_requests=settings.payment_api_rate_limit_per_minute,
        window_seconds=60,
        message="Too many payment requests. Please try again later.",
    )


def enforce_merchant_payment_rate_limit(
    request: Request,
    settings: Settings,
    *,
    store_id: object,
    user_id: object,
    operation: str = "qris",
) -> None:
    """Enforce multi-layered per-store and per-user rate limits for Midtrans gateway calls."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    store_limit = max(1, settings.payment_api_rate_limit_per_minute)
    user_limit = max(1, min(store_limit, max(10, store_limit // 2)))
    limiter.check_rate_limit(
        f"payment:{operation}:store:{store_id}",
        max_requests=store_limit,
        window_seconds=60,
        message="Batas permintaan pembayaran toko sementara tercapai. Tunggu beberapa saat.",
    )
    limiter.check_rate_limit(
        f"payment:{operation}:user:{user_id}",
        max_requests=user_limit,
        window_seconds=60,
        message="Terlalu banyak permintaan QRIS dari akun ini. Coba lagi sebentar.",
    )


def rate_limit_notifications(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply configured per-minute rate limiting to operational alert evaluation endpoints."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"notifications:evaluate:{client_ip}",
        max_requests=settings.notification_rate_limit_per_minute,
        window_seconds=60,
        message="Too many notification evaluation requests. Please try again later.",
    )


def rate_limit_supplier_qr_resolve(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply per-minute IP rate limiting to public Supplier QR identity lookups."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"suppliers:qr_resolve:{client_ip}",
        max_requests=30,
        window_seconds=60,
        message="Terlalu banyak permintaan pemeriksaan QR pemasok. Coba lagi sebentar.",
    )


def rate_limit_google_auth(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply per-minute IP rate limiting to Google OAuth / onboarding endpoints."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"auth:google:{client_ip}",
        max_requests=settings.google_auth_rate_limit_per_minute,
        window_seconds=60,
        message="Terlalu banyak percobaan autentikasi Google. Coba lagi beberapa saat lagi.",
    )


def rate_limit_activation_resolve(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply per-minute IP rate limiting to Supplier Activation token lookups."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"supplier:activate:{client_ip}",
        max_requests=settings.supplier_activation_rate_limit_per_minute,
        window_seconds=60,
        message="Terlalu banyak permintaan aktivasi supplier. Coba lagi sebentar.",
    )


def rate_limit_whatsapp_webhook(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Apply per-minute IP rate limiting to Meta WhatsApp Cloud webhook endpoints."""
    if not settings.rate_limit_enabled:
        return
    limiter = _get_rate_limiter(request)
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(
        f"whatsapp:webhook:{client_ip}",
        max_requests=settings.whatsapp_webhook_rate_limit_per_minute,
        window_seconds=60,
        message="Batas permintaan webhook WhatsApp terlampaui.",
    )
