"""Version 1 authentication endpoints (/api/v1/auth/*)."""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.logging.logger import get_logger
from app.core.security.csrf import (
    clear_auth_cookies,
    set_auth_cookies,
    verify_csrf_protection,
)
from app.core.security.dependencies import (
    AuthContext,
    extract_bearer_token,
    get_current_auth_context,
)
from app.core.security.rate_limit import (
    extract_client_ip,
    rate_limit_login,
    rate_limit_refresh,
)
from app.modules.auth.schemas import (
    AuthenticatedUserResponse,
    AuthTokenResponse,
    LoginRequest,
    LogoutResponse,
)
from app.modules.auth.service import AuthService
from app.shared.dependencies.database import get_db_session, get_settings_dependency
from app.shared.exceptions.base import UnauthorizedError
from app.shared.exceptions.handlers import _build_error_payload

router = APIRouter()
logger = get_logger("app.api.auth")


def _unauthorized_with_cleared_cookies(
    request: Request,
    exc: UnauthorizedError,
    settings: Settings,
) -> JSONResponse:
    logger.warning(
        "Handled application exception",
        extra={
            "error_code": exc.error_code,
            "status_code": exc.status_code,
            "path": request.url.path,
        },
    )
    response = JSONResponse(
        status_code=exc.status_code,
        content=_build_error_payload(
            code=exc.error_code,
            message=exc.message,
            details=exc.details,
        ),
    )
    clear_auth_cookies(response, settings=settings)
    return response


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    dependencies=[Depends(rate_limit_login)],
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> AuthTokenResponse:
    """Authenticate user credentials and set HttpOnly refresh + CSRF cookies."""
    service = AuthService(db, settings)
    token_response, raw_refresh_token, csrf_token = service.login(
        email=payload.email,
        password=payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=extract_client_ip(request),
    )
    set_auth_cookies(
        response,
        refresh_token=raw_refresh_token,
        csrf_token=csrf_token,
        settings=settings,
    )
    return token_response


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    dependencies=[Depends(rate_limit_refresh), Depends(verify_csrf_protection)],
)
def refresh_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> AuthTokenResponse | JSONResponse:
    """Rotate HttpOnly refresh cookie and issue a fresh JWT access token."""
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    service = AuthService(db, settings)
    try:
        token_response, new_refresh_token, new_csrf_token = service.refresh(
            raw_refresh_token=raw_refresh
        )
    except UnauthorizedError as exc:
        return _unauthorized_with_cleared_cookies(request, exc, settings)

    set_auth_cookies(
        response,
        refresh_token=new_refresh_token,
        csrf_token=new_csrf_token,
        settings=settings,
    )
    return token_response


@router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(verify_csrf_protection)],
)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> LogoutResponse | JSONResponse:
    """Revoke the current authentication session and clear cookies."""
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    bearer_token = extract_bearer_token(request)
    service = AuthService(db, settings)
    try:
        result = service.logout(
            raw_refresh_token=raw_refresh,
            bearer_token=bearer_token,
        )
    except UnauthorizedError as exc:
        return _unauthorized_with_cleared_cookies(request, exc, settings)

    clear_auth_cookies(response, settings=settings)
    return result


@router.get("/me", response_model=AuthenticatedUserResponse)
def read_current_user(
    context: AuthContext = Depends(get_current_auth_context),
) -> AuthenticatedUserResponse:
    """Return the verified profile and permissions of the currently authenticated user."""
    return AuthService.build_user_profile_from_context(context)
