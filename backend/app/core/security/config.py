"""Reusable security configuration primitives for Auth, RBAC, and Rate Limiting."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.core.security.permissions import UserRole

if TYPE_CHECKING:
    from app.core.config.settings import Settings


@dataclass(frozen=True)
class RateLimitPolicy:
    """Rate limiting configuration for endpoint enforcement."""

    enabled: bool
    requests_per_minute: int


@dataclass(frozen=True)
class SecurityFoundationConfig:
    """Centralized security policy metadata aligned with Phase 3 RBAC."""

    environment: str
    rate_limit: RateLimitPolicy
    allowed_roles: tuple[UserRole, ...] = (
        UserRole.STORE_OWNER,
        UserRole.CASHIER,
        UserRole.STORE_ADMIN,
        UserRole.SUPPLIER,
        UserRole.SYSTEM_ADMIN,
    )

    @classmethod
    def from_settings(cls, settings: "Settings") -> "SecurityFoundationConfig":
        """Build a security foundation config from validated application settings."""
        return cls(
            environment=settings.app_env,
            rate_limit=RateLimitPolicy(
                enabled=settings.rate_limit_enabled,
                requests_per_minute=settings.rate_limit_requests_per_minute,
            ),
        )
