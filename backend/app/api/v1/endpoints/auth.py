"""Version 1 authentication endpoints (/api/v1/auth/*), including Phase 14 Google OIDC."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.logging.logger import get_logger
from app.core.security.csrf import (
    clear_auth_cookies,
    clear_oauth_state_cookie,
    set_auth_cookies,
    set_oauth_state_cookie,
    verify_csrf_protection,
)
from app.core.security.dependencies import (
    AuthContext,
    extract_bearer_token,
    get_current_auth_context,
)
from app.core.security.rate_limit import (
    extract_client_ip,
    rate_limit_google_auth,
    rate_limit_login,
    rate_limit_refresh,
    rate_limit_register,
)
from app.modules.auth.google_service import GoogleAuthService
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import (
    AccountProfileResponse,
    AuthenticatedUserResponse,
    AuthTokenResponse,
    GoogleActivateSupplierRequest,
    GoogleAuthConfigResponse,
    GoogleAuthOutcomeResponse,
    GoogleLinkExistingRequest,
    GoogleOnboardSupplierRequest,
    GoogleOnboardUmkmRequest,
    GoogleVerifyRequest,
    LinkCurrentUserGoogleRequest,
    LoginRequest,
    LogoutResponse,
    RegisterSupplierRequest,
    RegisterUmkmRequest,
    SupplierRegisterResponse,
    UpdateMyProfileRequest,
    UserSessionListResponse,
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
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_register)],
)
def register_umkm_owner(
    payload: RegisterUmkmRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> AuthTokenResponse:
    """Register a new UMKM Store Owner workspace and issue active session cookies."""
    service = AuthService(db, settings)
    token_response, raw_refresh_token, csrf_token = service.register_umkm_owner(
        full_name=payload.full_name,
        email=payload.email,
        password=payload.password,
        store_name=payload.store_name,
        business_type=payload.business_type,
        timezone=payload.timezone,
        consignment_enabled=payload.consignment_enabled,
        expiry_warning_days=payload.expiry_warning_days,
        expiry_usable_until_policy=payload.expiry_usable_until_policy,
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
    "/register/supplier",
    response_model=SupplierRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_register)],
)
def register_supplier_via_invitation(
    payload: RegisterSupplierRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> SupplierRegisterResponse:
    """Register a password-based Supplier account strictly via a single-use UMKM invitation."""
    service = AuthService(db, settings)
    reg_response, raw_refresh_token, csrf_token = service.register_supplier_via_invitation(
        activation_token=payload.activation_token,
        full_name=payload.full_name,
        email=payload.email,
        password=payload.password,
        whatsapp_phone=payload.whatsapp_phone,
        user_agent=request.headers.get("user-agent"),
        ip_address=extract_client_ip(request),
    )
    if reg_response.outcome == "authenticated" and raw_refresh_token and csrf_token:
        set_auth_cookies(
            response,
            refresh_token=raw_refresh_token,
            csrf_token=csrf_token,
            settings=settings,
        )
    return reg_response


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
    db: Session = Depends(get_db_session),
) -> AuthenticatedUserResponse:
    """Return the verified profile and permissions of the currently authenticated user."""
    repo = AuthRepository(db)
    user = repo.get_user_by_id(context.user_id)
    linked = [item.provider for item in repo.get_identities_for_user(context.user_id)]
    return AuthService.build_user_profile_from_context(
        context,
        user=user,
        linked_providers=linked,
    )


@router.get("/me/profile", response_model=AccountProfileResponse)
def read_my_account_profile(
    context: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> AccountProfileResponse:
    """Return full account profile distinguishing internal Kulakan vs Google-sourced fields."""
    return GoogleAuthService(db, settings).get_my_account_profile(context)


@router.patch("/me/profile", response_model=AccountProfileResponse)
def update_my_account_profile(
    payload: UpdateMyProfileRequest,
    context: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> AccountProfileResponse:
    """Update permitted self-service display name (Google email, role, & supplier stay locked)."""
    return GoogleAuthService(db, settings).update_my_account_profile(
        context,
        full_name=payload.full_name,
    )


@router.post(
    "/me/identities/google",
    response_model=AccountProfileResponse,
    dependencies=[Depends(rate_limit_google_auth)],
)
def link_google_to_current_user(
    payload: LinkCurrentUserGoogleRequest,
    context: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> AccountProfileResponse:
    """Link a verified Google OIDC identity to the currently signed-in account."""
    return GoogleAuthService(db, settings).link_google_to_current_user(
        context,
        id_token=payload.id_token,
        nonce=payload.nonce,
    )


@router.get("/me/sessions", response_model=UserSessionListResponse)
def list_my_sessions(
    context: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> UserSessionListResponse:
    """List active unrevoked login sessions belonging to the current user."""
    return GoogleAuthService(db, settings).list_my_sessions(context)


@router.post("/me/sessions/{session_id}/revoke", response_model=LogoutResponse)
def revoke_my_session(
    session_id: uuid.UUID,
    response: Response,
    context: AuthContext = Depends(get_current_auth_context),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> LogoutResponse:
    """Revoke a specific active login session belonging to the current user."""
    result = GoogleAuthService(db, settings).revoke_my_session(
        context,
        target_session_id=session_id,
    )
    if session_id == context.session_id:
        clear_auth_cookies(response, settings=settings)
    return result


# ===== Phase 14 — Google OpenID Connect (OIDC) & Onboarding Endpoints =====


@router.get("/google/config", response_model=GoogleAuthConfigResponse)
def get_google_auth_config(
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> GoogleAuthConfigResponse:
    """Expose public non-secret Google Sign-In client ID and minimum OIDC scopes."""
    return GoogleAuthService(db, settings).get_public_config()


@router.post(
    "/google/verify",
    response_model=GoogleAuthOutcomeResponse,
    dependencies=[Depends(rate_limit_google_auth)],
)
def verify_google_id_token_endpoint(
    payload: GoogleVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> GoogleAuthOutcomeResponse:
    """Cryptographically verify a Google ID token and sign in, link, or start onboarding."""
    outcome, raw_refresh, csrf_token = GoogleAuthService(db, settings).verify_google_credential(
        id_token=payload.id_token,
        nonce=payload.nonce,
        supplier_qr_payload=payload.supplier_qr_payload,
        activation_token=payload.activation_token,
        user_agent=request.headers.get("user-agent"),
        ip_address=extract_client_ip(request),
    )
    if outcome.outcome == "authenticated" and raw_refresh and csrf_token:
        set_auth_cookies(
            response,
            refresh_token=raw_refresh,
            csrf_token=csrf_token,
            settings=settings,
        )
    return outcome


@router.get(
    "/google/start",
    dependencies=[Depends(rate_limit_google_auth)],
)
def start_google_oauth_redirect(
    next_path: str | None = Query(default=None, alias="next"),
    supplier_qr_payload: str | None = Query(default=None, alias="qr_code"),
    activation_token: str | None = Query(default=None, alias="activation_token"),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> RedirectResponse:
    """Redirect browser to Google OAuth 2.0 consent screen with PKCE (S256), state & nonce."""
    authorize_url, state, max_age = GoogleAuthService(db, settings).start_oauth_redirect(
        next_path=next_path,
        supplier_qr_payload=supplier_qr_payload,
        activation_token=activation_token,
    )
    redirect = RedirectResponse(url=authorize_url, status_code=302)
    set_oauth_state_cookie(
        redirect,
        state_token=state,
        max_age_seconds=max_age,
        settings=settings,
    )
    return redirect


@router.get("/google/callback")
def google_oauth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> RedirectResponse:
    """Handle Google OAuth 2.0 authorization code callback with state & nonce validation."""
    cookie_state = request.cookies.get(settings.oauth_state_cookie_name)
    redirect_url, raw_refresh, csrf_token = GoogleAuthService(db, settings).handle_oauth_callback(
        code=code,
        state=state,
        cookie_state=cookie_state,
        oauth_error=error,
        user_agent=request.headers.get("user-agent"),
        ip_address=extract_client_ip(request),
    )
    redirect = RedirectResponse(url=redirect_url, status_code=302)
    clear_oauth_state_cookie(redirect, settings=settings)
    if raw_refresh and csrf_token:
        set_auth_cookies(
            redirect,
            refresh_token=raw_refresh,
            csrf_token=csrf_token,
            settings=settings,
        )
    return redirect


@router.post(
    "/google/link-existing",
    response_model=GoogleAuthOutcomeResponse,
    dependencies=[Depends(rate_limit_google_auth)],
)
def link_existing_google_account(
    payload: GoogleLinkExistingRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> GoogleAuthOutcomeResponse:
    """Verify existing Kulakan password before linking a verified Google identity."""
    outcome, raw_refresh, csrf_token = GoogleAuthService(db, settings).link_existing_account(
        continuation_token=payload.continuation_token,
        password=payload.password,
        supplier_qr_payload=payload.supplier_qr_payload,
        user_agent=request.headers.get("user-agent"),
        ip_address=extract_client_ip(request),
    )
    set_auth_cookies(
        response,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
        settings=settings,
    )
    return outcome


@router.post(
    "/google/onboarding/umkm",
    response_model=GoogleAuthOutcomeResponse,
    dependencies=[Depends(rate_limit_google_auth)],
)
def onboard_google_umkm_owner(
    payload: GoogleOnboardUmkmRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> GoogleAuthOutcomeResponse:
    """Create a new Store and `store_owner` account from a single-use Google onboarding token."""
    outcome, raw_refresh, csrf_token = GoogleAuthService(db, settings).onboard_umkm_owner(
        continuation_token=payload.continuation_token,
        full_name=payload.full_name,
        store_name=payload.store_name,
        timezone=payload.timezone,
        business_type=payload.business_type,
        consignment_enabled=payload.consignment_enabled,
        expiry_warning_days=payload.expiry_warning_days,
        expiry_usable_until_policy=payload.expiry_usable_until_policy,
        user_agent=request.headers.get("user-agent"),
        ip_address=extract_client_ip(request),
    )
    if outcome.outcome == "authenticated" and raw_refresh and csrf_token:
        set_auth_cookies(
            response,
            refresh_token=raw_refresh,
            csrf_token=csrf_token,
            settings=settings,
        )
    return outcome


@router.post(
    "/google/onboarding/supplier",
    response_model=GoogleAuthOutcomeResponse,
    dependencies=[Depends(rate_limit_google_auth)],
)
def onboard_google_supplier_via_qr(
    payload: GoogleOnboardSupplierRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> GoogleAuthOutcomeResponse:
    """Link a verified Google account to a valid active Supplier QR identity."""
    outcome, raw_refresh, csrf_token = GoogleAuthService(db, settings).onboard_supplier_via_qr(
        continuation_token=payload.continuation_token,
        supplier_qr_payload=payload.supplier_qr_payload,
        full_name=payload.full_name,
        user_agent=request.headers.get("user-agent"),
        ip_address=extract_client_ip(request),
    )
    if outcome.outcome == "authenticated" and raw_refresh and csrf_token:
        set_auth_cookies(
            response,
            refresh_token=raw_refresh,
            csrf_token=csrf_token,
            settings=settings,
        )
    return outcome


@router.post(
    "/google/activate-supplier",
    response_model=GoogleAuthOutcomeResponse,
    dependencies=[Depends(rate_limit_google_auth)],
)
def activate_google_supplier_via_invitation(
    payload: GoogleActivateSupplierRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> GoogleAuthOutcomeResponse:
    """Activate a new supplier Google account strictly via UMKM Activation QR / invitation."""
    outcome, raw_refresh, csrf_token = GoogleAuthService(
        db, settings
    ).activate_supplier_via_invitation(
        continuation_token=payload.continuation_token,
        activation_token=payload.activation_token,
        full_name=payload.full_name,
        user_agent=request.headers.get("user-agent"),
        ip_address=extract_client_ip(request),
    )
    if outcome.outcome == "authenticated" and raw_refresh and csrf_token:
        set_auth_cookies(
            response,
            refresh_token=raw_refresh,
            csrf_token=csrf_token,
            settings=settings,
        )
    return outcome
