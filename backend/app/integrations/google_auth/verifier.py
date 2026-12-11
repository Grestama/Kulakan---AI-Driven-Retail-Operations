"""Cryptographic Google OpenID Connect (OIDC) ID Token & OAuth 2.0 PKCE verifier.

Security invariants:
- NEVER trusts Base64-decoded JWT claims or plain client-supplied Google user IDs.
- Pins signature algorithm strictly to RS256 (`alg: none` and HMAC algorithms rejected).
- Verifies RSA cryptographic signature against Google's official JWKS endpoint using
  PyJWT + `cryptography` (OpenSSL backend) with key-ID (`kid`) lookup and TTL caching.
- Enforces `iss`, `aud` (+ `azp` when present), `exp`, `iat` (no future-issued tokens),
  optional `nonce` (constant-time comparison), non-empty `sub`, valid `email`, and
  `email_verified === true`.
- Uses minimum OIDC scopes (`openid`, `email`, `profile`) only.
"""

import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from jwt import (
    ExpiredSignatureError,
    InvalidAudienceError,
    InvalidSignatureError,
    InvalidTokenError,
)
from jwt.algorithms import RSAAlgorithm

from app.core.config.settings import Settings
from app.core.security.password import normalize_email
from app.shared.exceptions.base import ExternalServiceError, UnauthorizedError

GOOGLE_OIDC_SCOPES: tuple[str, ...] = ("openid", "email", "profile")
GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_VALID_ISSUERS: frozenset[str] = frozenset(
    {"https://accounts.google.com", "accounts.google.com"}
)
ALLOWED_GOOGLE_ALGORITHMS: frozenset[str] = frozenset({"RS256"})

_MIN_JWKS_CACHE_TTL_SECONDS = 300
_MAX_JWKS_CACHE_TTL_SECONDS = 21_600
_FORCE_REFRESH_COOLDOWN_SECONDS = 30
_MAX_AGE_RE = re.compile(r"max-age=(\d+)", re.IGNORECASE)
_BASIC_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


@dataclass(frozen=True)
class VerifiedGoogleClaims:
    """Strictly validated identity attributes extracted from a Google OIDC ID Token."""

    sub: str
    email: str
    email_verified: bool
    full_name: str
    avatar_url: str | None
    replay_key: str
    issued_at: datetime
    expires_at: datetime
    nonce: str | None = None


def _parse_cache_ttl(cache_control_header: str | None) -> int:
    if not cache_control_header:
        return _MIN_JWKS_CACHE_TTL_SECONDS
    match = _MAX_AGE_RE.search(cache_control_header)
    if not match:
        return _MIN_JWKS_CACHE_TTL_SECONDS
    try:
        parsed = int(match.group(1))
    except ValueError:
        return _MIN_JWKS_CACHE_TTL_SECONDS
    return max(_MIN_JWKS_CACHE_TTL_SECONDS, min(_MAX_JWKS_CACHE_TTL_SECONDS, parsed))


def sanitize_https_avatar_url(raw_url: Any) -> str | None:
    """Accept only clean `https://` avatar URLs; drop unsafe or malformed values."""
    if not isinstance(raw_url, str):
        return None
    cleaned = raw_url.strip()
    if not cleaned or len(cleaned) > 1024 or any(ch.isspace() for ch in cleaned):
        return None
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return None
    return cleaned


def _derive_display_name(decoded: dict[str, Any], email: str) -> str:
    raw_name = decoded.get("name")
    if isinstance(raw_name, str) and raw_name.strip():
        return raw_name.strip()[:255]
    given = decoded.get("given_name")
    family = decoded.get("family_name")
    parts = [part.strip() for part in (given, family) if isinstance(part, str) and part.strip()]
    if parts:
        return " ".join(parts)[:255]
    local_part = email.split("@", 1)[0].strip() or "Pengguna Kulakan"
    return local_part[:255]


class GoogleJWKSClient:
    """Thread-safe TTL-cached fetcher for Google's official OIDC JSON Web Key Set."""

    def __init__(
        self,
        *,
        http_get: Callable[[str, float], httpx.Response] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._keys_by_url: dict[str, dict[str, dict[str, Any]]] = {}
        self._expires_at_by_url: dict[str, float] = {}
        self._last_fetch_by_url: dict[str, float] = {}
        self._http_get = http_get

    def _fetch_jwks(
        self, jwks_url: str, timeout_seconds: float
    ) -> tuple[dict[str, dict[str, Any]], int]:
        try:
            if self._http_get is not None:
                response = self._http_get(jwks_url, timeout_seconds)
            else:
                response = httpx.get(
                    jwks_url,
                    timeout=timeout_seconds,
                    follow_redirects=False,
                    headers={"Accept": "application/json"},
                )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ExternalServiceError(
                "Tidak dapat mengambil kunci publik Google untuk verifikasi token saat ini.",
                status_code=503,
                error_code="GOOGLE_JWKS_UNAVAILABLE",
            ) from exc

        raw_keys = payload.get("keys") if isinstance(payload, dict) else None
        if not isinstance(raw_keys, list):
            raise ExternalServiceError(
                "Format kunci publik Google (JWKS) tidak valid.",
                status_code=502,
                error_code="GOOGLE_JWKS_INVALID",
            )

        key_map: dict[str, dict[str, Any]] = {}
        for item in raw_keys:
            if not isinstance(item, dict):
                continue
            kid = item.get("kid")
            kty = item.get("kty")
            if isinstance(kid, str) and kid.strip() and kty == "RSA":
                key_map[kid.strip()] = item

        if not key_map:
            raise ExternalServiceError(
                "Tidak ada kunci RSA valid pada respons JWKS Google.",
                status_code=502,
                error_code="GOOGLE_JWKS_INVALID",
            )

        ttl = _parse_cache_ttl(response.headers.get("cache-control"))
        return key_map, ttl

    def get_signing_jwk(
        self,
        *,
        jwks_url: str,
        kid: str,
        timeout_seconds: float,
    ) -> dict[str, Any] | None:
        """Look up RSA JWK by `kid`, refreshing once on key rotation (cooldown-protected)."""
        now = time.monotonic()
        with self._lock:
            cached_map = self._keys_by_url.get(jwks_url)
            expires_at = self._expires_at_by_url.get(jwks_url, 0.0)
            last_fetch = self._last_fetch_by_url.get(jwks_url, 0.0)

            if cached_map is not None and now < expires_at:
                if kid in cached_map:
                    return cached_map[kid]
                # Unknown kid: honor cooldown to prevent forced outbound fetch amplification
                if now - last_fetch < _FORCE_REFRESH_COOLDOWN_SECONDS:
                    return None

        fresh_map, ttl = self._fetch_jwks(jwks_url, timeout_seconds)
        fetched_at = time.monotonic()
        with self._lock:
            self._keys_by_url[jwks_url] = fresh_map
            self._expires_at_by_url[jwks_url] = fetched_at + ttl
            self._last_fetch_by_url[jwks_url] = fetched_at
            return fresh_map.get(kid)

    def clear(self) -> None:
        """Clear cached keys (used in tests or explicit key-rotation diagnostics)."""
        with self._lock:
            self._keys_by_url.clear()
            self._expires_at_by_url.clear()
            self._last_fetch_by_url.clear()


_DEFAULT_JWKS_CLIENT = GoogleJWKSClient()


def get_default_google_jwks_client() -> GoogleJWKSClient:
    """Return process-wide cached Google JWKS client."""
    return _DEFAULT_JWKS_CLIENT


def verify_google_id_token(
    id_token: str,
    *,
    settings: Settings,
    expected_nonce: str | None = None,
    jwks_client: GoogleJWKSClient | None = None,
    now_override: datetime | None = None,
) -> VerifiedGoogleClaims:
    """Cryptographically verify a Google OIDC ID token and return normalized claims."""
    if not settings.google_oauth_enabled or not settings.google_client_id:
        raise ExternalServiceError(
            "Autentikasi Google belum dikonfigurasi pada server.",
            status_code=503,
            error_code="GOOGLE_AUTH_NOT_CONFIGURED",
        )

    raw_token = id_token.strip() if isinstance(id_token, str) else ""
    if not raw_token or raw_token.count(".") != 2 or len(raw_token) > 16_384:
        raise UnauthorizedError(
            "Token Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID",
        )

    try:
        header = jwt.get_unverified_header(raw_token)
    except InvalidTokenError as exc:
        raise UnauthorizedError(
            "Header token Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID",
        ) from exc

    alg = header.get("alg")
    kid = header.get("kid")
    if (
        not isinstance(alg, str)
        or alg not in ALLOWED_GOOGLE_ALGORITHMS
        or not isinstance(kid, str)
        or not kid.strip()
    ):
        raise UnauthorizedError(
            "Algoritma atau key ID token Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID",
        )

    client = jwks_client or _DEFAULT_JWKS_CLIENT
    jwk_dict = client.get_signing_jwk(
        jwks_url=settings.google_jwks_url,
        kid=kid.strip(),
        timeout_seconds=settings.google_auth_timeout_seconds,
    )
    if jwk_dict is None:
        raise UnauthorizedError(
            "Kunci penandatangan token Google tidak dikenali.",
            error_code="GOOGLE_TOKEN_INVALID",
        )

    try:
        public_key = RSAAlgorithm.from_jwk(jwk_dict)
    except (ValueError, TypeError, InvalidTokenError) as exc:
        raise UnauthorizedError(
            "Kunci publik penandatangan token Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID",
        ) from exc

    client_id = settings.google_client_id
    leeway = settings.google_clock_skew_seconds

    try:
        decoded = jwt.decode(
            raw_token,
            key=public_key,
            algorithms=list(ALLOWED_GOOGLE_ALGORITHMS),
            audience=client_id,
            leeway=leeway,
            options={
                "require": ["iss", "sub", "aud", "exp", "iat"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_aud": True,
                "verify_nbf": True,
            },
        )
    except ExpiredSignatureError as exc:
        raise UnauthorizedError(
            "Token autentikasi Google telah kedaluwarsa. Silakan coba masuk kembali.",
            error_code="GOOGLE_TOKEN_EXPIRED",
        ) from exc
    except InvalidAudienceError as exc:
        raise UnauthorizedError(
            "Token Google tidak ditujukan untuk aplikasi Kulakan ini.",
            error_code="GOOGLE_TOKEN_INVALID_AUDIENCE",
        ) from exc
    except InvalidSignatureError as exc:
        raise UnauthorizedError(
            "Tanda tangan kriptografis token Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID_SIGNATURE",
        ) from exc
    except InvalidTokenError as exc:
        raise UnauthorizedError(
            "Token autentikasi Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID",
        ) from exc

    issuer = decoded.get("iss")
    if not isinstance(issuer, str) or issuer not in GOOGLE_VALID_ISSUERS:
        raise UnauthorizedError(
            "Penerbit (issuer) token Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID_ISSUER",
        )

    azp = decoded.get("azp")
    if azp is not None and (not isinstance(azp, str) or not hmac.compare_digest(azp, client_id)):
        raise UnauthorizedError(
            "Authorized party (azp) token Google tidak sesuai.",
            error_code="GOOGLE_TOKEN_INVALID_AUDIENCE",
        )

    now = now_override or datetime.now(UTC)
    try:
        iat_ts = int(decoded["iat"])
        exp_ts = int(decoded["exp"])
    except (ValueError, TypeError, KeyError) as exc:
        raise UnauthorizedError(
            "Timestamp token Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID",
        ) from exc

    if iat_ts > int(now.timestamp()) + leeway:
        raise UnauthorizedError(
            "Token Google memiliki waktu terbit (iat) di masa depan.",
            error_code="GOOGLE_TOKEN_INVALID",
        )
    if exp_ts <= iat_ts:
        raise UnauthorizedError(
            "Masa berlaku token Google tidak valid.",
            error_code="GOOGLE_TOKEN_INVALID",
        )

    token_nonce = decoded.get("nonce")
    if expected_nonce is not None and (
        not isinstance(token_nonce, str)
        or not token_nonce
        or not hmac.compare_digest(token_nonce, expected_nonce)
    ):
        raise UnauthorizedError(
            "Validasi nonce token Google gagal. Silakan ulangi proses masuk.",
            error_code="GOOGLE_NONCE_MISMATCH",
        )

    raw_sub = decoded.get("sub")
    if not isinstance(raw_sub, str) or not raw_sub.strip() or len(raw_sub.strip()) > 255:
        raise UnauthorizedError(
            "Identitas subjek (sub) Google tidak ditemukan.",
            error_code="GOOGLE_TOKEN_INVALID",
        )
    sub = raw_sub.strip()

    raw_email = decoded.get("email")
    if not isinstance(raw_email, str) or not raw_email.strip():
        raise UnauthorizedError(
            "Akun Google Anda tidak menyediakan alamat email yang diperlukan.",
            error_code="GOOGLE_EMAIL_MISSING",
        )
    email = normalize_email(raw_email)
    if len(email) > 320 or not _BASIC_EMAIL_RE.match(email):
        raise UnauthorizedError(
            "Format alamat email dari Google tidak valid.",
            error_code="GOOGLE_EMAIL_MISSING",
        )

    email_verified = decoded.get("email_verified")
    if email_verified is not True:
        raise UnauthorizedError(
            "Alamat email Google Anda belum terverifikasi. "
            "Verifikasi email di Google terlebih dahulu.",
            error_code="GOOGLE_EMAIL_UNVERIFIED",
        )

    raw_jti = decoded.get("jti")
    if isinstance(raw_jti, str) and raw_jti.strip():
        replay_key = f"jti:{raw_jti.strip()}"
    else:
        token_digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        replay_key = f"tok:{token_digest}"

    return VerifiedGoogleClaims(
        sub=sub,
        email=email,
        email_verified=True,
        full_name=_derive_display_name(decoded, email),
        avatar_url=sanitize_https_avatar_url(decoded.get("picture")),
        replay_key=replay_key,
        issued_at=datetime.fromtimestamp(iat_ts, tz=UTC),
        expires_at=datetime.fromtimestamp(exp_ts, tz=UTC),
        nonce=token_nonce if isinstance(token_nonce, str) else None,
    )


def build_pkce_pair() -> tuple[str, str]:
    """Generate a CSPRNG PKCE `(code_verifier, code_challenge)` pair using S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_google_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    nonce: str,
    code_challenge: str,
) -> str:
    """Build Google OAuth 2.0 Authorization Code URL with minimum OIDC scopes & PKCE."""
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(GOOGLE_OIDC_SCOPES),
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "access_type": "online",
            "prompt": "select_account",
        }
    )
    return f"{GOOGLE_AUTHORIZE_URL}?{query}"


def exchange_google_authorization_code(
    *,
    code: str,
    code_verifier: str,
    settings: Settings,
    http_post: Callable[[str, dict[str, str], float], httpx.Response] | None = None,
) -> str:
    """Exchange an OAuth 2.0 authorization code for a Google OIDC `id_token` server-side."""
    if (
        not settings.google_oauth_enabled
        or not settings.google_client_id
        or settings.google_client_secret is None
        or not settings.google_redirect_uri
    ):
        raise ExternalServiceError(
            "Google OAuth redirect flow belum dikonfigurasi pada server.",
            status_code=503,
            error_code="GOOGLE_AUTH_NOT_CONFIGURED",
        )

    form_data = {
        "grant_type": "authorization_code",
        "code": code.strip(),
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret.get_secret_value(),
        "redirect_uri": settings.google_redirect_uri,
        "code_verifier": code_verifier,
    }

    try:
        if http_post is not None:
            response = http_post(
                settings.google_token_url,
                form_data,
                settings.google_auth_timeout_seconds,
            )
        else:
            response = httpx.post(
                settings.google_token_url,
                data=form_data,
                timeout=settings.google_auth_timeout_seconds,
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise ExternalServiceError(
            "Gagal terhubung ke layanan token Google. Silakan coba kembali.",
            status_code=503,
            error_code="GOOGLE_TOKEN_EXCHANGE_UNAVAILABLE",
        ) from exc

    if response.status_code >= 400:
        raise UnauthorizedError(
            "Kode otorisasi Google tidak valid atau telah kedaluwarsa.",
            error_code="GOOGLE_CODE_EXCHANGE_FAILED",
        )

    try:
        body = response.json()
    except ValueError as exc:
        raise ExternalServiceError(
            "Respons layanan token Google tidak valid.",
            status_code=502,
            error_code="GOOGLE_TOKEN_EXCHANGE_FAILED",
        ) from exc

    id_token = body.get("id_token") if isinstance(body, dict) else None
    if not isinstance(id_token, str) or not id_token.strip():
        raise UnauthorizedError(
            "Google tidak mengembalikan ID token OpenID Connect yang diperlukan.",
            error_code="GOOGLE_TOKEN_INVALID",
        )
    return id_token.strip()
