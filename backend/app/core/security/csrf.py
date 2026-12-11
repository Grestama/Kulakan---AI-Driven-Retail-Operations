"""Cookie management and CSRF double-submit + Origin/Referer protection."""

import hmac
from urllib.parse import urlsplit

from fastapi import Depends, Request, Response

from app.core.config.settings import Settings
from app.shared.dependencies.database import get_settings_dependency
from app.shared.exceptions.base import ForbiddenError


def set_auth_cookies(
    response: Response,
    *,
    refresh_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    """Attach HttpOnly refresh token cookie and readable CSRF double-submit cookie."""
    max_age_seconds = settings.refresh_token_expire_days * 86400
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=max_age_seconds,
        path=settings.refresh_cookie_path,
        domain=settings.refresh_cookie_domain,
        secure=settings.effective_cookie_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age_seconds,
        path="/",
        domain=settings.refresh_cookie_domain,
        secure=settings.effective_cookie_secure,
        httponly=False,
        samesite=settings.refresh_cookie_samesite,
    )


def clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    """Clear both refresh and CSRF authentication cookies from the client."""
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=settings.refresh_cookie_path,
        domain=settings.refresh_cookie_domain,
        secure=settings.effective_cookie_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        domain=settings.refresh_cookie_domain,
        secure=settings.effective_cookie_secure,
        httponly=False,
        samesite=settings.refresh_cookie_samesite,
    )


def set_oauth_state_cookie(
    response: Response,
    *,
    state_token: str,
    max_age_seconds: int,
    settings: Settings,
) -> None:
    """Bind OAuth 2.0 authorization-code `state` to the browser with an HttpOnly cookie."""
    response.set_cookie(
        key=settings.oauth_state_cookie_name,
        value=state_token,
        max_age=max_age_seconds,
        path=settings.refresh_cookie_path,
        domain=settings.refresh_cookie_domain,
        secure=settings.effective_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def clear_oauth_state_cookie(response: Response, *, settings: Settings) -> None:
    """Clear the temporary OAuth 2.0 authorization-code `state` cookie."""
    response.delete_cookie(
        key=settings.oauth_state_cookie_name,
        path=settings.refresh_cookie_path,
        domain=settings.refresh_cookie_domain,
        secure=settings.effective_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _extract_request_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        parsed = urlsplit(origin.strip())
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
        return origin.strip()

    referer = request.headers.get("referer")
    if referer:
        parsed = urlsplit(referer.strip())
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    return None


def verify_csrf_protection(
    request: Request,
    settings: Settings = Depends(get_settings_dependency),
) -> None:
    """Enforce origin validation and double-submit CSRF verification on cookie endpoints."""
    if not settings.csrf_enabled:
        return

    request_origin = _extract_request_origin(request)
    if request_origin is not None and "*" not in settings.cors_origins:
        allowed_origins = {origin.rstrip("/").lower() for origin in settings.cors_origins}
        if request_origin.rstrip("/").lower() not in allowed_origins:
            raise ForbiddenError("CSRF origin validation failed.")

    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    header_token = request.headers.get(settings.csrf_header_name)
    if (
        not cookie_token
        or not header_token
        or not hmac.compare_digest(cookie_token.strip(), header_token.strip())
    ):
        raise ForbiddenError("CSRF token missing or invalid.")
