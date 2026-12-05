"""JWT access token creation/validation and opaque refresh/CSRF token utilities."""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from jwt import InvalidTokenError

from app.core.config.settings import Settings
from app.core.security.permissions import UserRole
from app.shared.exceptions.base import UnauthorizedError

ALLOWED_JWT_ALGORITHMS: frozenset[str] = frozenset({"HS256", "HS384", "HS512"})


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive or timezone-aware datetimes to UTC for safe comparisons."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True)
class AccessTokenPayload:
    """Validated claims extracted from a Kulakan JWT access token."""

    sub: uuid.UUID
    sid: uuid.UUID
    role: UserRole
    store_id: uuid.UUID | None
    iat: datetime
    exp: datetime
    jti: str


def create_access_token(
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    role: UserRole,
    store_id: uuid.UUID | None,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Sign a short-lived JWT access token with pinned algorithm and strict claims."""
    if settings.jwt_algorithm not in ALLOWED_JWT_ALGORITHMS:
        raise ValueError(f"Unsupported JWT algorithm: {settings.jwt_algorithm}")

    now = datetime.now(UTC)
    ttl = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    expires_at = now + ttl
    expires_in = max(1, int(ttl.total_seconds()))

    claims: dict[str, Any] = {
        "sub": str(user_id),
        "sid": str(session_id),
        "role": role.value,
        "store_id": str(store_id) if store_id is not None else None,
        "type": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(
        claims,
        settings.secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    return token, expires_in


def decode_access_token(token: str, settings: Settings) -> AccessTokenPayload:
    """Validate JWT signature, pinned algorithm, issuer, audience, and required claims."""
    if not token or not token.strip():
        raise UnauthorizedError("Invalid or expired authentication token.")

    try:
        header = jwt.get_unverified_header(token)
        alg = header.get("alg")
        if (
            not isinstance(alg, str)
            or alg.lower() == "none"
            or alg not in ALLOWED_JWT_ALGORITHMS
            or alg != settings.jwt_algorithm
        ):
            raise UnauthorizedError("Invalid or expired authentication token.")

        decoded = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={
                "require": ["sub", "sid", "role", "exp", "iat", "iss", "aud", "type"],
            },
        )
    except UnauthorizedError:
        raise
    except InvalidTokenError as exc:
        raise UnauthorizedError("Invalid or expired authentication token.") from exc

    if decoded.get("type") != "access":
        raise UnauthorizedError("Invalid or expired authentication token.")

    try:
        user_id = uuid.UUID(str(decoded["sub"]))
        session_id = uuid.UUID(str(decoded["sid"]))
        role = UserRole(str(decoded["role"]))
        raw_store_id = decoded.get("store_id")
        store_id = uuid.UUID(str(raw_store_id)) if raw_store_id is not None else None
        iat = datetime.fromtimestamp(int(decoded["iat"]), tz=UTC)
        exp = datetime.fromtimestamp(int(decoded["exp"]), tz=UTC)
        jti = str(decoded.get("jti", ""))
    except (ValueError, TypeError, KeyError) as exc:
        raise UnauthorizedError("Invalid or expired authentication token.") from exc

    return AccessTokenPayload(
        sub=user_id,
        sid=session_id,
        role=role,
        store_id=store_id,
        iat=iat,
        exp=exp,
        jti=jti,
    )


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """Compute a deterministic SHA-256 hex digest for storing refresh tokens safely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_refresh_token_digest(raw_token: str, expected_digest: str) -> bool:
    """Compare a raw refresh token against a stored SHA-256 digest in constant time."""
    actual_digest = hash_refresh_token(raw_token)
    return hmac.compare_digest(actual_digest, expected_digest)


def generate_csrf_token() -> str:
    """Generate a random double-submit CSRF token."""
    return secrets.token_urlsafe(32)
