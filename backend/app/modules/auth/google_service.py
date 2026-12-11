"""Google OIDC Authentication, Role-Based Onboarding, Account Linking & Profile Service.

Core principle:
    One Google Identity (`sub`) -> One Verified Kulakan Account -> Role-Based Experience.

Security invariants:
- NEVER trusts plain email or client-supplied role/store/supplier IDs.
- Always resolves existing users by `(provider='google', provider_subject=sub)` first so
  Google email changes never split or duplicate an account.
- NEVER silently merges a Google login into a pre-existing unlinked Kulakan account;
  requires verified password confirmation (`link-existing`) or an active authenticated session.
- Prevents Google ID token replay via hashed `id_token_jti` entries in `oauth_auth_challenges`.
- Cashier and store_admin roles CANNOT be self-selected during public Google onboarding.
- Supplier QR linking validates opaque `KULAKAN:SUPPLIER:V1:...` tokens, rejects payment QRIS
  and revoked/inactive/already-linked QR identities, requires matching pre-registered email
  for immediate activation, or provisions a `pending` account awaiting Store Owner approval.
"""

import hmac
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.audit_events import emit_security_event
from app.core.security.dependencies import AuthContext
from app.core.security.password import (
    normalize_email,
    verify_dummy_password,
    verify_password,
)
from app.core.security.permissions import STORE_SCOPED_ROLES, UserRole
from app.core.security.tokens import ensure_utc, hash_refresh_token
from app.db.models.store import Store
from app.db.models.supplier import Supplier, SupplierQRIdentity
from app.db.models.user import User
from app.db.models.user_auth_identity import OAuthAuthChallenge, UserAuthIdentity
from app.integrations.google_auth.verifier import (
    GOOGLE_OIDC_SCOPES,
    GoogleJWKSClient,
    VerifiedGoogleClaims,
    build_google_authorize_url,
    build_pkce_pair,
    exchange_google_authorization_code,
    verify_google_id_token,
)
from app.integrations.supplier_qr.validator import (
    mask_qr_code_id,
    parse_supplier_qr_payload,
)
from app.modules.audit.service import AuditService
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import (
    AccountProfileResponse,
    GoogleActivationContextPreview,
    GoogleAuthConfigResponse,
    GoogleAuthOutcomeResponse,
    GoogleIdentityDetailResponse,
    LogoutResponse,
    UserSessionListResponse,
    UserSessionSummaryResponse,
)
from app.modules.auth.service import AuthService
from app.modules.suppliers.activation_service import SupplierActivationService
from app.modules.suppliers.exceptions import (
    RevokedSupplierQRError,
    SupplierInactiveError,
    SupplierQRNotFoundError,
)
from app.modules.suppliers.partner_token import generate_unique_store_partner_token
from app.shared.exceptions.base import (
    ConflictError,
    ExternalServiceError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationAppError,
)

_MAX_LINK_PASSWORD_ATTEMPTS = 5
_OAUTH_STATE_TTL_MINUTES = 10


def _sanitize_relative_next_path(raw_next: str | None) -> str | None:
    if not raw_next:
        return None
    cleaned = raw_next.strip()
    if not cleaned.startswith("/") or cleaned.startswith("//") or "\\" in cleaned:
        return None
    if cleaned.startswith("/login") or cleaned.startswith("/forbidden"):
        return None
    if len(cleaned) > 512:
        return None
    return cleaned


def _validate_iana_timezone(raw_tz: str) -> str:
    cleaned = raw_tz.strip()
    try:
        ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationAppError(f"Zona waktu IANA tidak valid: '{cleaned}'.") from exc
    return cleaned


class GoogleAuthService:
    """Backend service coordinating Google OIDC verification, onboarding, and account profile."""

    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        jwks_client: GoogleJWKSClient | None = None,
        http_post: Callable[[str, dict[str, str], float], httpx.Response] | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._repo = AuthRepository(session)
        self._auth = AuthService(session, settings)
        self._audit = AuditService(session)
        self._jwks_client = jwks_client
        self._http_post = http_post

    def get_public_config(self) -> GoogleAuthConfigResponse:
        """Return safe non-secret OAuth availability metadata for the login UI."""
        enabled = self._settings.is_google_id_token_configured
        return GoogleAuthConfigResponse(
            enabled=enabled,
            client_id=self._settings.google_client_id if enabled else None,
            redirect_flow_enabled=self._settings.is_google_redirect_flow_configured,
            scopes=list(GOOGLE_OIDC_SCOPES),
        )

    def _assert_and_record_id_token_replay(
        self, claims: VerifiedGoogleClaims, now: datetime
    ) -> None:
        """Reject replayed Google ID tokens using SHA-256 hashed replay keys in DB."""
        token_hash = hash_refresh_token(claims.replay_key)
        existing = self._repo.get_challenge_by_hash(
            token_hash=token_hash,
            challenge_type="id_token_jti",
        )
        if existing is not None:
            emit_security_event(
                "auth.google_token_replay_blocked",
                outcome="security_alert",
                details={"provider": "google"},
            )
            raise UnauthorizedError(
                "Token autentikasi Google ini sudah pernah digunakan. Silakan masuk ulang.",
                error_code="GOOGLE_TOKEN_REPLAYED",
            )

        expires_at = max(claims.expires_at, now + timedelta(minutes=5))
        try:
            self._repo.create_challenge(
                challenge_type="id_token_jti",
                token_hash=token_hash,
                expires_at=expires_at,
                consumed_at=now,
            )
        except IntegrityError as exc:
            self._session.rollback()
            raise UnauthorizedError(
                "Token autentikasi Google ini sudah pernah digunakan. Silakan masuk ulang.",
                error_code="GOOGLE_TOKEN_REPLAYED",
            ) from exc

    def _assert_account_status_allows_login(self, user: User) -> None:
        """Raise explicit structured HTTP 403 errors for pending/suspended/disabled accounts."""
        status = user.effective_account_status
        if status == "pending":
            emit_security_event(
                "auth.google_login_pending",
                outcome="denied",
                target_user_id=user.id,
                store_id=user.store_id,
                details={"account_status": "pending"},
            )
            raise ForbiddenError(
                "Akun Anda masih menunggu persetujuan dari Pemilik Toko atau administrator.",
                error_code="ACCOUNT_PENDING_APPROVAL",
            )
        if status == "suspended":
            emit_security_event(
                "auth.google_login_suspended",
                outcome="denied",
                target_user_id=user.id,
                store_id=user.store_id,
                details={"account_status": "suspended"},
            )
            raise ForbiddenError(
                "Akun Anda sedang ditangguhkan sementara. Hubungi Pemilik Toko untuk informasi.",
                error_code="ACCOUNT_SUSPENDED",
            )
        if status == "disabled" or not user.is_active:
            emit_security_event(
                "auth.google_login_disabled",
                outcome="denied",
                target_user_id=user.id,
                store_id=user.store_id,
                details={"account_status": "disabled"},
            )
            raise ForbiddenError(
                "Akun Anda telah dinonaktifkan dan tidak dapat mengakses Kulakan.",
                error_code="ACCOUNT_DISABLED",
            )

        role = UserRole(user.role)
        if role in STORE_SCOPED_ROLES and user.store_id is None:
            raise ForbiddenError(
                "Akun belum terhubung ke toko yang valid.",
                error_code="STORE_INACTIVE",
            )
        if user.store_id is not None:
            store = self._repo.get_store_by_id(user.store_id)
            if store is None or store.status != "active":
                raise ForbiddenError(
                    "Toko terkait akun Anda sedang tidak aktif.",
                    error_code="STORE_INACTIVE",
                )

    def _resolve_active_supplier_qr(
        self,
        raw_qr_payload: str,
    ) -> tuple[SupplierQRIdentity, Supplier, Store]:
        """Parse opaque Supplier QR (rejecting QRIS), verify active & non-revoked supplier/store."""
        parsed = parse_supplier_qr_payload(raw_qr_payload)
        qr_record = self._session.scalars(
            select(SupplierQRIdentity).where(SupplierQRIdentity.qr_code_id == parsed.qr_code_id)
        ).first()
        if qr_record is None:
            raise SupplierQRNotFoundError("Kode QR identitas pemasok tidak terdaftar di Kulakan.")

        if not qr_record.is_active or qr_record.revoked_at is not None:
            raise RevokedSupplierQRError(
                "Kartu QR ini telah dicabut atau diganti. Minta kartu QR terbaru dari Pemilik Toko."
            )

        supplier = self._session.get(Supplier, qr_record.supplier_id)
        if supplier is None:
            raise SupplierQRNotFoundError("Profil mitra pemasok tidak ditemukan.")

        if not supplier.qr_is_active or supplier.qr_code_id != qr_record.qr_code_id:
            raise RevokedSupplierQRError("Kartu QR ini sudah tidak aktif digunakan.")

        if supplier.cooperation_status != "active":
            raise SupplierInactiveError(
                "Status kemitraan pemasok sedang nonaktif atau ditangguhkan."
            )

        store = self._repo.get_store_by_id(supplier.store_id)
        if store is None or store.status != "active":
            raise SupplierInactiveError("Toko mitra sedang tidak aktif.")

        return qr_record, supplier, store

    def _verify_existing_supplier_qr_match(
        self,
        user: User,
        raw_qr_payload: str,
    ) -> bool:
        """If a signed-in supplier presented a QR during Google login, confirm it matches them."""
        if UserRole(user.role) != UserRole.SUPPLIER:
            return False
        qr_record, supplier, _ = self._resolve_active_supplier_qr(raw_qr_payload)
        if supplier.user_id != user.id:
            emit_security_event(
                "auth.google_supplier_qr_mismatch",
                outcome="denied",
                actor_user_id=user.id,
                store_id=user.store_id,
                details={"qr_hint": mask_qr_code_id(qr_record.qr_code_id)},
            )
            raise ForbiddenError(
                "Kartu QR ini bukan milik akun pemasok Google Anda.",
                error_code="SUPPLIER_QR_MISMATCH",
            )
        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=user.id,
            action="supplier.qr_verified_via_google",
            entity_type="supplier",
            entity_id=supplier.id,
            metadata={"qr_hint": mask_qr_code_id(qr_record.qr_code_id)},
        )
        return True

    def _sync_google_identity_snapshot(
        self,
        identity: UserAuthIdentity,
        user: User,
        claims: VerifiedGoogleClaims,
        now: datetime,
    ) -> None:
        """Refresh provider snapshot without overwriting customized internal display name."""
        identity.provider_email = claims.email
        identity.provider_email_verified = claims.email_verified
        identity.provider_display_name = claims.full_name
        identity.provider_avatar_url = claims.avatar_url
        identity.last_authenticated_at = now
        if claims.email_verified and user.email == claims.email:
            user.email_verified = True
        if not user.avatar_url and claims.avatar_url:
            user.avatar_url = claims.avatar_url

    def _create_continuation_token(
        self,
        *,
        challenge_type: str,
        payload: dict[str, Any],
        now: datetime,
    ) -> tuple[str, int]:
        raw_token = secrets.token_urlsafe(40)
        ttl_seconds = self._settings.google_pending_token_ttl_minutes * 60
        self._repo.create_challenge(
            challenge_type=challenge_type,
            token_hash=hash_refresh_token(raw_token),
            payload_json=payload,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )
        return raw_token, ttl_seconds

    def _load_valid_continuation(
        self,
        *,
        raw_token: str,
        expected_type: str,
        now: datetime,
    ) -> OAuthAuthChallenge:
        token_hash = hash_refresh_token(raw_token.strip())
        record = self._repo.get_challenge_by_hash(
            token_hash=token_hash,
            challenge_type=expected_type,
        )
        if record is None or record.consumed_at is not None:
            raise UnauthorizedError(
                "Sesi verifikasi Google tidak valid atau sudah digunakan. "
                "Ulangi Continue with Google.",
                error_code="GOOGLE_CONTINUATION_INVALID",
            )
        if ensure_utc(record.expires_at) <= now:
            raise UnauthorizedError(
                "Sesi verifikasi Google telah kedaluwarsa. Ulangi Continue with Google.",
                error_code="GOOGLE_CONTINUATION_EXPIRED",
            )
        return record

    def _resolve_verified_claims(
        self,
        claims: VerifiedGoogleClaims,
        *,
        supplier_qr_payload: str | None = None,
        activation_token: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[GoogleAuthOutcomeResponse, str | None, str | None]:
        """Core post-verification state machine matching Google `sub` -> Kulakan account."""
        now = datetime.now(UTC)

        # 1. Lookup strictly by immutable Google `sub` FIRST (never email as primary identity key!)
        existing_identity = self._repo.get_identity_by_provider_subject(
            provider="google",
            provider_subject=claims.sub,
        )
        if existing_identity is not None:
            user = self._repo.get_user_by_id(existing_identity.user_id)
            if user is None:
                raise UnauthorizedError("Akun terkait identitas Google tidak ditemukan.")

            self._assert_account_status_allows_login(user)

            qr_verified: bool | None = None
            if activation_token and activation_token.strip():
                if UserRole(user.role) != UserRole.SUPPLIER:
                    raise ConflictError(
                        "Akun Google ini sudah terdaftar sebagai akun toko/staf dan tidak "
                        "dapat digunakan untuk aktivasi mitra pemasok.",
                        error_code="GOOGLE_IDENTITY_CONFLICT",
                    )
                inv, target_supplier, _ = SupplierActivationService(
                    self._session, self._settings
                ).load_valid_invitation_by_token(activation_token.strip())
                linked_supplier = self._session.scalars(
                    select(Supplier).where(Supplier.user_id == user.id)
                ).first()
                if linked_supplier is None or linked_supplier.id != target_supplier.id:
                    raise ConflictError(
                        "Akun Google ini sudah terdaftar pada profil pemasok lain.",
                        error_code="SUPPLIER_ALREADY_LINKED",
                    )
            elif supplier_qr_payload and supplier_qr_payload.strip():
                qr_verified = self._verify_existing_supplier_qr_match(
                    user, supplier_qr_payload.strip()
                )

            self._assert_and_record_id_token_replay(claims, now)
            self._sync_google_identity_snapshot(existing_identity, user, claims, now)

            token_resp, raw_refresh, csrf_token, _ = self._auth.issue_session_for_user(
                user,
                user_agent=user_agent,
                ip_address=ip_address,
                auth_method="google",
                commit=True,
            )
            return (
                GoogleAuthOutcomeResponse(
                    outcome="authenticated",
                    message="Berhasil masuk dengan akun Google.",
                    access_token=token_resp.access_token,
                    expires_in=token_resp.expires_in,
                    user=token_resp.user,
                    qr_verified=qr_verified,
                ),
                raw_refresh,
                csrf_token,
            )

        # 2. Check for existing internal user sharing this email -> NEVER silently merge!
        existing_user_by_email = self._repo.get_user_by_email(claims.email)
        if existing_user_by_email is not None:
            existing_google = self._repo.get_user_identity(
                user_id=existing_user_by_email.id,
                provider="google",
            )
            if existing_google is not None:
                emit_security_event(
                    "auth.google_identity_conflict",
                    outcome="denied",
                    target_user_id=existing_user_by_email.id,
                    details={"reason": "different_google_sub_already_linked"},
                )
                raise ConflictError(
                    "Akun dengan email ini sudah terhubung ke identitas Google lain.",
                    error_code="GOOGLE_IDENTITY_CONFLICT",
                )

            self._assert_account_status_allows_login(existing_user_by_email)

            if not existing_user_by_email.password_hash:
                raise ConflictError(
                    "Akun dengan email ini tidak dapat ditautkan otomatis. Hubungi Pemilik Toko.",
                    error_code="GOOGLE_LINK_MANUAL_REQUIRED",
                )

            self._assert_and_record_id_token_replay(claims, now)
            cont_token, cont_ttl = self._create_continuation_token(
                challenge_type="google_account_link",
                payload={
                    "target_user_id": str(existing_user_by_email.id),
                    "sub": claims.sub,
                    "email": claims.email,
                    "email_verified": True,
                    "full_name": claims.full_name,
                    "avatar_url": claims.avatar_url,
                    "attempts": 0,
                },
                now=now,
            )
            self._session.commit()
            emit_security_event(
                "auth.google_link_challenge_issued",
                outcome="pending",
                target_user_id=existing_user_by_email.id,
                store_id=existing_user_by_email.store_id,
            )
            return (
                GoogleAuthOutcomeResponse(
                    outcome="link_required",
                    message=(
                        "Email ini sudah terdaftar di Kulakan. Masukkan kata sandi Kulakan Anda "
                        "sekali untuk menautkan akun Google secara aman."
                    ),
                    continuation_token=cont_token,
                    continuation_expires_in=cont_ttl,
                    google_email=claims.email,
                    google_name=claims.full_name,
                    google_avatar_url=claims.avatar_url,
                    existing_role=UserRole(existing_user_by_email.role),
                ),
                None,
                None,
            )

        # 3. Brand-new Google identity -> invite-only supplier activation OR UMKM Owner onboarding
        activation_preview: GoogleActivationContextPreview | None = None
        if activation_token and activation_token.strip():
            inv, supplier, store = SupplierActivationService(
                self._session, self._settings
            ).load_valid_invitation_by_token(activation_token.strip())
            expected_email = (
                normalize_email(inv.invited_email)
                if inv.invited_email
                else (normalize_email(supplier.email) if supplier.email else None)
            )
            if expected_email is not None and expected_email != claims.email:
                emit_security_event(
                    "auth.google_supplier_email_mismatch",
                    outcome="denied",
                    store_id=supplier.store_id,
                    details={"supplier_id": str(supplier.id), "via": "activation_token"},
                )
                raise ForbiddenError(
                    "Email Google Anda tidak cocok dengan email undangan mitra yang didaftarkan "
                    "oleh Pemilik Toko. Gunakan akun Google yang sesuai atau minta undangan baru.",
                    error_code="SUPPLIER_EMAIL_VERIFICATION_REQUIRED",
                )
            email_matched = expected_email is not None and expected_email == claims.email
            activation_preview = GoogleActivationContextPreview(
                store_name=store.name,
                supplier_name=supplier.name,
                supplier_code=supplier.supplier_code,
                cooperation_status=supplier.cooperation_status,
                email_matched=email_matched,
                requires_owner_approval=not email_matched,
                expires_at=ensure_utc(inv.expires_at),
            )
        elif supplier_qr_payload and supplier_qr_payload.strip():
            # Supplier Identity QR is NOT an authentication or account-creation credential.
            emit_security_event(
                "auth.google_supplier_identity_qr_signup_blocked",
                outcome="denied",
                details={"reason": "identity_qr_cannot_create_account"},
            )
            raise ForbiddenError(
                "QR Identitas Supplier hanya berlaku untuk pemasok yang sudah aktif. "
                "Untuk pendaftaran akun supplier baru, gunakan QR atau tautan Aktivasi Supplier "
                "yang dibuat oleh Pemilik Toko UMKM.",
                error_code="SUPPLIER_IDENTITY_QR_NOT_ACTIVATION",
            )

        self._assert_and_record_id_token_replay(claims, now)
        cont_token, cont_ttl = self._create_continuation_token(
            challenge_type="google_onboarding",
            payload={
                "sub": claims.sub,
                "email": claims.email,
                "email_verified": True,
                "full_name": claims.full_name,
                "avatar_url": claims.avatar_url,
            },
            now=now,
        )
        self._session.commit()
        emit_security_event(
            "auth.google_onboarding_started",
            outcome="pending",
            details={"has_activation_context": activation_preview is not None},
        )
        return (
            GoogleAuthOutcomeResponse(
                outcome="onboarding_required",
                message=(
                    "Identitas Google terverifikasi. Lanjutkan aktivasi akun mitra Anda."
                    if activation_preview is not None
                    else "Identitas Google terverifikasi. Lengkapi pendaftaran toko UMKM Anda."
                ),
                continuation_token=cont_token,
                continuation_expires_in=cont_ttl,
                google_email=claims.email,
                google_name=claims.full_name,
                google_avatar_url=claims.avatar_url,
                allowed_onboarding_flows=["supplier_activation"]
                if activation_preview is not None
                else ["umkm_owner"],
                qr_context=None,
                activation_context=activation_preview,
            ),
            None,
            None,
        )

    def verify_google_credential(
        self,
        *,
        id_token: str,
        nonce: str | None = None,
        supplier_qr_payload: str | None = None,
        activation_token: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[GoogleAuthOutcomeResponse, str | None, str | None]:
        """Verify GIS ID token cryptographically and run login/link/onboarding state machine."""
        claims = verify_google_id_token(
            id_token,
            settings=self._settings,
            expected_nonce=nonce,
            jwks_client=self._jwks_client,
        )
        return self._resolve_verified_claims(
            claims,
            supplier_qr_payload=supplier_qr_payload,
            activation_token=activation_token,
            user_agent=user_agent,
            ip_address=ip_address,
        )

    def start_oauth_redirect(
        self,
        *,
        next_path: str | None = None,
        supplier_qr_payload: str | None = None,
        activation_token: str | None = None,
    ) -> tuple[str, str, int]:
        """Initiate OAuth 2.0 Authorization Code + PKCE flow."""
        if not self._settings.is_google_redirect_flow_configured:
            raise ExternalServiceError(
                "Google OAuth redirect flow belum dikonfigurasi pada server.",
                status_code=503,
                error_code="GOOGLE_AUTH_NOT_CONFIGURED",
            )
        assert self._settings.google_client_id is not None
        assert self._settings.google_redirect_uri is not None

        now = datetime.now(UTC)
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        code_verifier, code_challenge = build_pkce_pair()
        max_age = _OAUTH_STATE_TTL_MINUTES * 60

        safe_next = _sanitize_relative_next_path(next_path)
        self._repo.create_challenge(
            challenge_type="oauth_state",
            token_hash=hash_refresh_token(state),
            payload_json={
                "nonce": nonce,
                "code_verifier": code_verifier,
                "next_path": safe_next,
                "supplier_qr_payload": supplier_qr_payload.strip()
                if supplier_qr_payload and supplier_qr_payload.strip()
                else None,
                "activation_token": activation_token.strip()
                if activation_token and activation_token.strip()
                else None,
            },
            expires_at=now + timedelta(seconds=max_age),
        )
        self._session.commit()

        authorize_url = build_google_authorize_url(
            client_id=self._settings.google_client_id,
            redirect_uri=self._settings.google_redirect_uri,
            state=state,
            nonce=nonce,
            code_challenge=code_challenge,
        )
        return authorize_url, state, max_age

    def handle_oauth_callback(
        self,
        *,
        code: str | None,
        state: str | None,
        cookie_state: str | None,
        oauth_error: str | None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[str, str | None, str | None]:
        """Process Google OAuth callback; return `(frontend_redirect_url, refresh, csrf)`."""
        base_url = self._settings.app_base_url.rstrip("/")

        def _error_redirect(
            code_str: str,
            next_hint: str | None = None,
            activation_hint: str | None = None,
        ) -> str:
            if activation_hint:
                act_err = {
                    "token": activation_hint,
                    "google_error": code_str,
                }
                return f"{base_url}/supplier-portal/activate?{urlencode(act_err)}"
            params: dict[str, str] = {"google_error": code_str}
            if next_hint:
                params["next"] = next_hint
            return f"{base_url}/login?{urlencode(params)}"

        if oauth_error:
            mapped = "cancelled" if oauth_error == "access_denied" else "google_failed"
            return _error_redirect(mapped), None, None

        if (
            not code
            or not state
            or not cookie_state
            or not hmac.compare_digest(state.strip(), cookie_state.strip())
        ):
            emit_security_event(
                "auth.google_oauth_state_mismatch",
                outcome="security_alert",
            )
            return _error_redirect("invalid_state"), None, None

        now = datetime.now(UTC)
        state_record = self._repo.get_challenge_by_hash(
            token_hash=hash_refresh_token(state.strip()),
            challenge_type="oauth_state",
        )
        if (
            state_record is None
            or state_record.consumed_at is not None
            or ensure_utc(state_record.expires_at) <= now
            or not isinstance(state_record.payload_json, dict)
        ):
            return _error_redirect("invalid_state"), None, None

        payload = dict(state_record.payload_json)
        state_record.consumed_at = now
        self._session.commit()

        next_path = payload.get("next_path")
        safe_next = next_path if isinstance(next_path, str) else None
        raw_qr = payload.get("supplier_qr_payload")
        qr_payload = raw_qr if isinstance(raw_qr, str) else None
        raw_activation = payload.get("activation_token")
        activation_token = raw_activation if isinstance(raw_activation, str) else None
        nonce = str(payload.get("nonce", ""))
        code_verifier = str(payload.get("code_verifier", ""))

        try:
            id_token = exchange_google_authorization_code(
                code=code,
                code_verifier=code_verifier,
                settings=self._settings,
                http_post=self._http_post,
            )
            claims = verify_google_id_token(
                id_token,
                settings=self._settings,
                expected_nonce=nonce,
                jwks_client=self._jwks_client,
            )
            outcome, raw_refresh, csrf_token = self._resolve_verified_claims(
                claims,
                supplier_qr_payload=qr_payload,
                activation_token=activation_token,
                user_agent=user_agent,
                ip_address=ip_address,
            )
        except (RevokedSupplierQRError, SupplierInactiveError, SupplierQRNotFoundError):
            return _error_redirect("supplier_qr_invalid", safe_next, activation_token), None, None
        except (
            ForbiddenError,
            ConflictError,
            NotFoundError,
            UnauthorizedError,
            ExternalServiceError,
        ) as exc:
            return _error_redirect(exc.error_code.lower(), safe_next, activation_token), None, None

        if outcome.outcome == "authenticated":
            # NEVER place access tokens in URL query params; browser uses HttpOnly refresh cookie.
            params: dict[str, str] = {"status": "authenticated"}
            if safe_next:
                params["next"] = safe_next
            return f"{base_url}/auth/google/callback?{urlencode(params)}", raw_refresh, csrf_token

        if outcome.outcome == "onboarding_required" and outcome.continuation_token:
            if activation_token:
                act_params = {
                    "token": activation_token,
                    "google_flow": "activate",
                    "continuation_token": outcome.continuation_token,
                }
                if outcome.google_email:
                    act_params["email"] = outcome.google_email
                if outcome.google_name:
                    act_params["name"] = outcome.google_name
                return f"{base_url}/supplier-portal/activate?{urlencode(act_params)}", None, None

            params = {
                "google_flow": "onboarding",
                "token": outcome.continuation_token,
            }
            if outcome.google_email:
                params["email"] = outcome.google_email
            if outcome.google_name:
                params["name"] = outcome.google_name
            if qr_payload:
                params["qr_code"] = qr_payload
            if safe_next:
                params["next"] = safe_next
            return f"{base_url}/login?{urlencode(params)}", None, None

        if outcome.outcome == "link_required" and outcome.continuation_token:
            params = {
                "google_flow": "link",
                "token": outcome.continuation_token,
            }
            if outcome.google_email:
                params["email"] = outcome.google_email
            if safe_next:
                params["next"] = safe_next
            return f"{base_url}/login?{urlencode(params)}", None, None

        return _error_redirect("google_failed", safe_next), None, None

    def link_existing_account(
        self,
        *,
        continuation_token: str,
        password: str,
        supplier_qr_payload: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[GoogleAuthOutcomeResponse, str, str]:
        """Link verified Google `sub` to an existing local account after Argon2id verification."""
        now = datetime.now(UTC)
        record = self._load_valid_continuation(
            raw_token=continuation_token,
            expected_type="google_account_link",
            now=now,
        )
        payload = dict(record.payload_json or {})
        target_user_id = uuid.UUID(str(payload["target_user_id"]))
        sub = str(payload["sub"])
        google_email = str(payload["email"])
        google_name = payload.get("full_name")
        google_avatar = payload.get("avatar_url")
        attempts = int(payload.get("attempts", 0))

        user = self._repo.get_user_by_id(target_user_id)
        if user is None or not user.password_hash:
            verify_dummy_password(password)
            raise UnauthorizedError("Akun tidak ditemukan atau tidak mendukung penautan sandi.")

        self._assert_account_status_allows_login(user)

        if not verify_password(password, user.password_hash):
            attempts += 1
            payload["attempts"] = attempts
            record.payload_json = payload
            if attempts >= _MAX_LINK_PASSWORD_ATTEMPTS:
                record.consumed_at = now
            self._session.commit()
            emit_security_event(
                "auth.google_link_failed",
                outcome="failed",
                target_user_id=user.id,
                store_id=user.store_id,
                details={"attempts": attempts},
            )
            raise UnauthorizedError(
                "Kata sandi Kulakan tidak sesuai. Verifikasi gagal dan akun tidak digabungkan.",
                error_code="INVALID_LINK_PASSWORD",
            )

        if (
            self._repo.get_identity_by_provider_subject(provider="google", provider_subject=sub)
            is not None
        ):
            raise ConflictError(
                "Identitas Google ini sudah terhubung ke akun lain.",
                error_code="GOOGLE_IDENTITY_ALREADY_LINKED",
            )
        if self._repo.get_user_identity(user_id=user.id, provider="google") is not None:
            raise ConflictError(
                "Akun Kulakan ini sudah terhubung ke identitas Google.",
                error_code="GOOGLE_IDENTITY_CONFLICT",
            )

        qr_verified: bool | None = None
        if supplier_qr_payload and supplier_qr_payload.strip():
            qr_verified = self._verify_existing_supplier_qr_match(user, supplier_qr_payload.strip())

        self._repo.create_identity(
            user_id=user.id,
            provider="google",
            provider_subject=sub,
            provider_email=google_email,
            provider_email_verified=True,
            provider_display_name=str(google_name) if isinstance(google_name, str) else None,
            provider_avatar_url=str(google_avatar) if isinstance(google_avatar, str) else None,
            now=now,
        )
        user.email_verified = True
        if not user.avatar_url and isinstance(google_avatar, str):
            user.avatar_url = google_avatar
        record.consumed_at = now

        if user.store_id is not None:
            self._audit.record_event(
                store_id=user.store_id,
                actor_id=user.id,
                action="auth.google_account_linked",
                entity_type="user",
                entity_id=user.id,
                metadata={"method": "password_verification"},
            )

        token_resp, raw_refresh, csrf_token, _ = self._auth.issue_session_for_user(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
            auth_method="google_linked",
            commit=True,
        )
        return (
            GoogleAuthOutcomeResponse(
                outcome="authenticated",
                message="Akun Google berhasil ditautkan dan sesi login Anda telah aktif.",
                access_token=token_resp.access_token,
                expires_in=token_resp.expires_in,
                user=token_resp.user,
                qr_verified=qr_verified,
            ),
            raw_refresh,
            csrf_token,
        )

    def onboard_umkm_owner(
        self,
        *,
        continuation_token: str,
        full_name: str,
        store_name: str,
        timezone: str = "Asia/Jakarta",
        business_type: str = "culinary",
        consignment_enabled: bool | None = None,
        expiry_warning_days: int = 3,
        expiry_usable_until_policy: str = "inclusive_expiry_date",
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[GoogleAuthOutcomeResponse, str | None, str | None]:
        """Atomically provision a new Store + UMKM `store_owner` account from verified Google."""
        clean_tz = _validate_iana_timezone(timezone)
        now = datetime.now(UTC)
        record = self._load_valid_continuation(
            raw_token=continuation_token,
            expected_type="google_onboarding",
            now=now,
        )
        payload = dict(record.payload_json or {})
        sub = str(payload["sub"])
        email = normalize_email(str(payload["email"]))
        google_name = payload.get("full_name")
        google_avatar = payload.get("avatar_url")

        if (
            self._repo.get_identity_by_provider_subject(provider="google", provider_subject=sub)
            is not None
        ):
            raise ConflictError(
                "Akun Google ini sudah terdaftar. Silakan masuk kembali.",
                error_code="GOOGLE_IDENTITY_ALREADY_LINKED",
            )
        if self._repo.get_user_by_email(email) is not None:
            raise ConflictError(
                "Email ini sudah terdaftar di Kulakan. Ulangi login Google untuk menautkan akun.",
                error_code="EMAIL_ALREADY_REGISTERED",
            )

        initial_status = self._settings.google_umkm_self_signup_status
        is_active = initial_status == "active"
        effective_consignment = (
            consignment_enabled
            if consignment_enabled is not None
            else (business_type != "culinary")
        )

        store = Store(
            name=store_name.strip(),
            status="active",
            timezone=clean_tz,
            business_type=business_type,
            consignment_enabled=effective_consignment,
            expiry_warning_days=expiry_warning_days,
            expiry_usable_until_policy=expiry_usable_until_policy,
            partner_token=generate_unique_store_partner_token(self._session),
            partner_token_updated_at=datetime.now(UTC),
        )
        self._session.add(store)
        self._session.flush()

        # Role is ALWAYS server-assigned as `store_owner` for UMKM onboarding.
        user = User(
            store_id=store.id,
            email=email,
            email_verified=True,
            full_name=full_name.strip(),
            avatar_url=str(google_avatar) if isinstance(google_avatar, str) else None,
            password_hash=None,
            role=UserRole.STORE_OWNER.value,
            account_status=initial_status,
            is_active=is_active,
        )
        self._session.add(user)
        self._session.flush()

        self._repo.create_identity(
            user_id=user.id,
            provider="google",
            provider_subject=sub,
            provider_email=email,
            provider_email_verified=True,
            provider_display_name=str(google_name) if isinstance(google_name, str) else None,
            provider_avatar_url=str(google_avatar) if isinstance(google_avatar, str) else None,
            now=now,
        )
        record.consumed_at = now

        self._audit.record_event(
            store_id=store.id,
            actor_id=user.id,
            action="auth.google_umkm_onboarded",
            entity_type="store",
            entity_id=store.id,
            metadata={
                "account_status": initial_status,
                "timezone": clean_tz,
                "business_type": business_type,
                "consignment_enabled": effective_consignment,
                "expiry_warning_days": expiry_warning_days,
                "expiry_usable_until_policy": expiry_usable_until_policy,
            },
        )
        emit_security_event(
            "auth.google_umkm_onboarded",
            outcome="success",
            actor_user_id=user.id,
            store_id=store.id,
            details={"account_status": initial_status},
        )

        if not is_active:
            self._session.commit()
            return (
                GoogleAuthOutcomeResponse(
                    outcome="account_pending",
                    message=(
                        "Pendaftaran toko Anda diterima dan saat ini berstatus menunggu "
                        "persetujuan administrator sebelum dapat digunakan."
                    ),
                    google_email=email,
                    google_name=user.full_name,
                    google_avatar_url=user.avatar_url,
                ),
                None,
                None,
            )

        token_resp, raw_refresh, csrf_token, _ = self._auth.issue_session_for_user(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
            auth_method="google_signup_umkm",
            commit=True,
        )
        return (
            GoogleAuthOutcomeResponse(
                outcome="authenticated",
                message=f"Selamat datang! Toko '{store.name}' berhasil dibuat.",
                access_token=token_resp.access_token,
                expires_in=token_resp.expires_in,
                user=token_resp.user,
            ),
            raw_refresh,
            csrf_token,
        )

    def onboard_supplier_via_qr(
        self,
        *,
        continuation_token: str,
        supplier_qr_payload: str,
        full_name: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[GoogleAuthOutcomeResponse, str | None, str | None]:
        """Blocked legacy endpoint: supplier accounts may ONLY be activated via invite QR/link."""
        raise ForbiddenError(
            "Pendaftaran supplier melalui halaman login atau QR Identitas telah dinonaktifkan. "
            "Gunakan QR atau tautan Aktivasi Supplier resmi yang diterbitkan Pemilik Toko UMKM.",
            error_code="SUPPLIER_INVITATION_REQUIRED",
        )

    def activate_supplier_via_invitation(
        self,
        *,
        continuation_token: str,
        activation_token: str,
        full_name: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[GoogleAuthOutcomeResponse, str | None, str | None]:
        """Bind a verified Google identity strictly via single-use expiring Activation QR."""
        now = datetime.now(UTC)
        record = self._load_valid_continuation(
            raw_token=continuation_token,
            expected_type="google_onboarding",
            now=now,
        )
        payload = dict(record.payload_json or {})
        sub = str(payload["sub"])
        email = normalize_email(str(payload["email"]))
        google_name = payload.get("full_name")
        google_avatar = payload.get("avatar_url")

        if (
            self._repo.get_identity_by_provider_subject(provider="google", provider_subject=sub)
            is not None
        ):
            raise ConflictError(
                "Akun Google ini sudah terdaftar. Silakan masuk kembali.",
                error_code="GOOGLE_IDENTITY_ALREADY_LINKED",
            )
        if self._repo.get_user_by_email(email) is not None:
            raise ConflictError(
                "Email ini sudah terdaftar di Kulakan. Ulangi login Google untuk menautkan akun.",
                error_code="EMAIL_ALREADY_REGISTERED",
            )

        inv, supplier, store = SupplierActivationService(
            self._session, self._settings
        ).load_valid_invitation_by_token(activation_token.strip())

        expected_email = (
            normalize_email(inv.invited_email)
            if inv.invited_email
            else (normalize_email(supplier.email) if supplier.email else None)
        )
        if expected_email is not None and expected_email != email:
            emit_security_event(
                "auth.google_supplier_link_rejected_email_mismatch",
                outcome="denied",
                store_id=supplier.store_id,
                details={
                    "supplier_id": str(supplier.id),
                    "invitation_id": str(inv.id),
                },
            )
            raise ForbiddenError(
                "Email Google Anda tidak cocok dengan email undangan mitra yang didaftarkan oleh "
                "Pemilik Toko. Penautan ditolak demi keamanan data pemasok.",
                error_code="SUPPLIER_EMAIL_VERIFICATION_REQUIRED",
            )

        immediate_activation = expected_email is not None and expected_email == email
        resolved_name = (
            full_name.strip()
            if full_name and full_name.strip()
            else (
                str(google_name).strip()
                if isinstance(google_name, str) and google_name.strip()
                else supplier.contact_person or supplier.name
            )
        )

        # Role, store_id, and supplier linkage are strictly derived from the signed invitation.
        user = User(
            store_id=supplier.store_id,
            email=email,
            email_verified=True,
            full_name=resolved_name[:255],
            avatar_url=str(google_avatar) if isinstance(google_avatar, str) else None,
            password_hash=None,
            role=UserRole.SUPPLIER.value,
            account_status="active" if immediate_activation else "pending",
            is_active=immediate_activation,
            pending_supplier_id=None if immediate_activation else supplier.id,
        )
        self._session.add(user)
        self._session.flush()

        self._repo.create_identity(
            user_id=user.id,
            provider="google",
            provider_subject=sub,
            provider_email=email,
            provider_email_verified=True,
            provider_display_name=str(google_name) if isinstance(google_name, str) else None,
            provider_avatar_url=str(google_avatar) if isinstance(google_avatar, str) else None,
            now=now,
        )
        record.consumed_at = now
        inv.status = "used"
        inv.used_at = now
        inv.used_by_user_id = user.id

        if immediate_activation:
            supplier.user_id = user.id
            self._audit.record_event(
                store_id=supplier.store_id,
                actor_id=user.id,
                action="supplier.activation_completed",
                entity_type="supplier",
                entity_id=supplier.id,
                metadata={
                    "invitation_id": str(inv.id),
                    "token_preview": inv.token_preview,
                    "verification": "invited_email_match",
                },
            )
            emit_security_event(
                "supplier.activation_completed",
                outcome="success",
                actor_user_id=user.id,
                store_id=supplier.store_id,
                details={"supplier_id": str(supplier.id), "invitation_id": str(inv.id)},
            )
            token_resp, raw_refresh, csrf_token, _ = self._auth.issue_session_for_user(
                user,
                user_agent=user_agent,
                ip_address=ip_address,
                auth_method="google_supplier_activation",
                commit=True,
            )
            return (
                GoogleAuthOutcomeResponse(
                    outcome="authenticated",
                    message=(
                        f"Aktivasi berhasil! Akun Google Anda telah terhubung ke mitra "
                        f"{supplier.name} ({store.name})."
                    ),
                    access_token=token_resp.access_token,
                    expires_in=token_resp.expires_in,
                    user=token_resp.user,
                    qr_verified=True,
                ),
                raw_refresh,
                csrf_token,
            )

        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=user.id,
            action="supplier.activation_requested_pending",
            entity_type="supplier",
            entity_id=supplier.id,
            metadata={
                "invitation_id": str(inv.id),
                "token_preview": inv.token_preview,
                "verification": "awaiting_owner_approval",
            },
        )
        emit_security_event(
            "supplier.activation_requested_pending",
            outcome="pending",
            actor_user_id=user.id,
            store_id=supplier.store_id,
            details={"supplier_id": str(supplier.id), "invitation_id": str(inv.id)},
        )
        self._session.commit()
        return (
            GoogleAuthOutcomeResponse(
                outcome="account_pending",
                message=(
                    f"Undangan aktivasi untuk mitra {supplier.name} telah diklaim dan saat ini "
                    f"menunggu persetujuan Pemilik Toko ({store.name}) karena email undangan "
                    "tidak ditentukan sebelumnya."
                ),
                google_email=email,
                google_name=user.full_name,
                google_avatar_url=user.avatar_url,
            ),
            None,
            None,
        )

    def link_google_to_current_user(
        self,
        actor: AuthContext,
        *,
        id_token: str,
        nonce: str | None = None,
    ) -> AccountProfileResponse:
        """Link a verified Google identity to the currently authenticated Kulakan account."""
        claims = verify_google_id_token(
            id_token,
            settings=self._settings,
            expected_nonce=nonce,
            jwks_client=self._jwks_client,
        )
        now = datetime.now(UTC)

        user = self._repo.get_user_by_id(actor.user_id)
        if user is None:
            raise NotFoundError("Akun pengguna tidak ditemukan.")

        existing_sub = self._repo.get_identity_by_provider_subject(
            provider="google",
            provider_subject=claims.sub,
        )
        if existing_sub is not None and existing_sub.user_id != user.id:
            raise ConflictError(
                "Akun Google ini sudah terhubung ke akun Kulakan lain.",
                error_code="GOOGLE_IDENTITY_ALREADY_LINKED",
            )

        existing_for_user = self._repo.get_user_identity(user_id=user.id, provider="google")
        if existing_for_user is not None:
            if existing_for_user.provider_subject == claims.sub:
                return self.get_my_account_profile(actor)
            raise ConflictError(
                "Akun Kulakan Anda sudah terhubung ke identitas Google lain.",
                error_code="GOOGLE_IDENTITY_CONFLICT",
            )

        self._assert_and_record_id_token_replay(claims, now)
        self._repo.create_identity(
            user_id=user.id,
            provider="google",
            provider_subject=claims.sub,
            provider_email=claims.email,
            provider_email_verified=True,
            provider_display_name=claims.full_name,
            provider_avatar_url=claims.avatar_url,
            now=now,
        )
        if user.email == claims.email:
            user.email_verified = True
        if not user.avatar_url and claims.avatar_url:
            user.avatar_url = claims.avatar_url

        if user.store_id is not None:
            self._audit.record_event(
                store_id=user.store_id,
                actor_id=user.id,
                action="auth.google_account_linked",
                entity_type="user",
                entity_id=user.id,
                metadata={"method": "authenticated_session"},
            )
        emit_security_event(
            "auth.google_account_linked",
            outcome="success",
            actor_user_id=user.id,
            store_id=user.store_id,
            session_id=actor.session_id,
        )
        self._session.commit()
        return self.get_my_account_profile(actor)

    def get_my_account_profile(self, actor: AuthContext) -> AccountProfileResponse:
        """Return full account profile clearly distinguishing internal vs Google-sourced data."""
        user = self._repo.get_user_by_id(actor.user_id)
        if user is None:
            raise NotFoundError("Akun pengguna tidak ditemukan.")

        google_identity = self._repo.get_user_identity(user_id=user.id, provider="google")
        linked_providers = [google_identity.provider] if google_identity is not None else []
        auth_providers = AuthService.resolve_auth_providers(user, linked_providers=linked_providers)

        store_name: str | None = None
        if actor.store_id is not None:
            store = self._repo.get_store_by_id(actor.store_id)
            if store is not None:
                store_name = store.name

        supplier_code: str | None = None
        supplier_name: str | None = None
        if actor.supplier_id is not None:
            supplier = self._session.get(Supplier, actor.supplier_id)
            if supplier is not None:
                supplier_code = supplier.supplier_code
                supplier_name = supplier.name

        return AccountProfileResponse(
            id=user.id,
            full_name=user.full_name,
            email=user.email,
            email_verified=bool(user.email_verified),
            avatar_url=user.avatar_url,
            role=UserRole(user.role),
            account_status=user.effective_account_status,  # type: ignore[arg-type]
            is_active=user.is_active,
            store_id=actor.store_id,
            store_name=store_name,
            supplier_code=supplier_code,
            supplier_name=supplier_name,
            auth_providers=auth_providers,
            has_local_credentials=bool(user.password_hash),
            google_identity=(
                GoogleIdentityDetailResponse(
                    provider_email=google_identity.provider_email,
                    provider_email_verified=bool(google_identity.provider_email_verified),
                    provider_display_name=google_identity.provider_display_name,
                    provider_avatar_url=google_identity.provider_avatar_url,
                    linked_at=google_identity.linked_at,
                    last_authenticated_at=google_identity.last_authenticated_at,
                )
                if google_identity is not None
                else None
            ),
            can_edit_email=False,
            created_at=user.created_at,
            last_login_at=user.last_login_at,
        )

    def update_my_account_profile(
        self,
        actor: AuthContext,
        *,
        full_name: str,
    ) -> AccountProfileResponse:
        """Update permitted internal display name without changing Google email or role."""
        user = self._repo.get_user_by_id(actor.user_id)
        if user is None:
            raise NotFoundError("Akun pengguna tidak ditemukan.")

        cleaned = full_name.strip()
        if cleaned != user.full_name:
            user.full_name = cleaned
            if user.store_id is not None:
                self._audit.record_event(
                    store_id=user.store_id,
                    actor_id=user.id,
                    action="user.self_profile_updated",
                    entity_type="user",
                    entity_id=user.id,
                    metadata={"changed_fields": ["full_name"]},
                )
            self._session.commit()
        return self.get_my_account_profile(actor)

    def list_my_sessions(self, actor: AuthContext) -> UserSessionListResponse:
        """Return active sessions belonging exclusively to the authenticated user."""
        now = datetime.now(UTC)
        sessions = self._repo.list_active_sessions_for_user(actor.user_id, now=now)
        return UserSessionListResponse(
            items=[
                UserSessionSummaryResponse(
                    id=sess.id,
                    created_at=sess.created_at,
                    last_used_at=sess.last_used_at,
                    expires_at=sess.expires_at,
                    user_agent=sess.user_agent,
                    ip_address=sess.ip_address,
                    is_current=(sess.id == actor.session_id),
                )
                for sess in sessions
            ]
        )

    def revoke_my_session(
        self,
        actor: AuthContext,
        *,
        target_session_id: uuid.UUID,
    ) -> LogoutResponse:
        """Revoke one active session owned by `actor`."""
        target = self._repo.get_session_by_id(target_session_id)
        if target is None or target.user_id != actor.user_id:
            raise NotFoundError("Sesi tidak ditemukan.")

        if target.revoked_at is None:
            now = datetime.now(UTC)
            self._repo.revoke_session_and_tokens(
                target,
                now=now,
                reason="revoked_by_user",
            )
            self._session.commit()
            emit_security_event(
                "auth.session_revoked_by_user",
                outcome="success",
                actor_user_id=actor.user_id,
                store_id=actor.store_id,
                session_id=target.id,
            )
        return LogoutResponse(message="Sesi berhasil dicabut.")
