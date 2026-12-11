"""Pydantic schemas for password, Google OIDC authentication, onboarding, and account profile."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security.permissions import UserRole

AccountStatus = Literal["active", "pending", "suspended", "disabled"]
StoreBusinessType = Literal["culinary", "retail_consignment", "hybrid"]
ExpiryUsablePolicy = Literal["inclusive_expiry_date", "strict_before_expiry"]
GoogleAuthOutcome = Literal[
    "authenticated",
    "onboarding_required",
    "link_required",
    "account_pending",
]
OnboardingFlowKind = Literal["umkm_owner", "supplier_activation", "supplier_qr"]


class LoginRequest(BaseModel):
    """Credentials payload for backend-managed login."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RegisterUmkmRequest(BaseModel):
    """Complete onboarding registration payload for a new UMKM Store Owner.

    Uses `extra='forbid'` so clients cannot inject `role`, `store_id`, or `account_status`.
    """

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    store_name: str = Field(min_length=2, max_length=255)
    business_type: StoreBusinessType = "culinary"
    timezone: str = Field(default="Asia/Jakarta", min_length=2, max_length=64)
    consignment_enabled: bool | None = None
    expiry_warning_days: int = Field(default=3, ge=1, le=365)
    expiry_usable_until_policy: ExpiryUsablePolicy = "inclusive_expiry_date"

    @field_validator("full_name", "store_name", "timezone")
    @classmethod
    def _clean_register_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Nilai wajib diisi minimal 2 karakter.")
        return cleaned


class RegisterSupplierRequest(BaseModel):
    """Invite-only password registration for a Supplier using a single-use UMKM activation QR/token.

    Uses `extra='forbid'` so clients cannot inject `role`, `store_id`, or `supplier_id`.
    """

    model_config = ConfigDict(extra="forbid")

    activation_token: str = Field(min_length=10, max_length=256)
    full_name: str = Field(min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    whatsapp_phone: str | None = Field(default=None, max_length=32)

    @field_validator("full_name", "activation_token")
    @classmethod
    def _clean_supplier_reg_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Nilai wajib diisi.")
        return cleaned

    @field_validator("whatsapp_phone")
    @classmethod
    def _clean_optional_wa(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AuthenticatedUserResponse(BaseModel):
    """Minimal safe user profile returned by login, refresh, and /auth/me.

    Note: Deliberately avoids any credential-hash field names in serialized output.
    """

    id: uuid.UUID
    full_name: str
    email: str
    role: UserRole
    store_id: uuid.UUID | None
    is_active: bool
    account_status: AccountStatus = "active"
    email_verified: bool = False
    avatar_url: str | None = None
    auth_providers: list[str] = Field(default_factory=list)
    permissions: list[str]


class AuthTokenResponse(BaseModel):
    """Access token response paired with HttpOnly refresh cookie."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: AuthenticatedUserResponse


class SupplierRegisterResponse(BaseModel):
    """Result of invite-only supplier password registration (authenticated or pending approval)."""

    outcome: Literal["authenticated", "account_pending"]
    message: str
    access_token: str | None = None
    token_type: Literal["bearer"] = "bearer"
    expires_in: int | None = None
    user: AuthenticatedUserResponse | None = None
    store_name: str
    supplier_name: str
    supplier_code: str


class LogoutResponse(BaseModel):
    """Confirmation payload returned upon successful session logout."""

    status: Literal["ok"] = "ok"
    message: str = "Logged out successfully."


class GoogleAuthConfigResponse(BaseModel):
    """Public non-secret Google Identity Services / OAuth availability metadata."""

    enabled: bool
    client_id: str | None = None
    redirect_flow_enabled: bool = False
    scopes: list[str] = Field(default_factory=lambda: ["openid", "email", "profile"])


class GoogleVerifyRequest(BaseModel):
    """Google Identity Services ID token verification request."""

    model_config = ConfigDict(extra="forbid")

    id_token: str = Field(min_length=20, max_length=16_384)
    nonce: str | None = Field(default=None, min_length=8, max_length=256)
    supplier_qr_payload: str | None = Field(default=None, min_length=1, max_length=256)
    activation_token: str | None = Field(default=None, min_length=10, max_length=256)


class GoogleQrContextPreview(BaseModel):
    """Safe non-sensitive supplier context displayed during Google QR onboarding."""

    store_name: str
    supplier_name: str
    supplier_code: str
    cooperation_status: str
    email_matched: bool
    requires_owner_approval: bool


class GoogleActivationContextPreview(BaseModel):
    """Safe preview of an invite-only Supplier Activation token during Google onboarding."""

    store_name: str
    supplier_name: str
    supplier_code: str
    cooperation_status: str
    email_matched: bool
    requires_owner_approval: bool
    expires_at: datetime


class GoogleAuthOutcomeResponse(BaseModel):
    """Unified discriminated outcome for Google Sign-In, onboarding, and account linking."""

    outcome: GoogleAuthOutcome
    message: str
    access_token: str | None = None
    token_type: Literal["bearer"] = "bearer"
    expires_in: int | None = None
    user: AuthenticatedUserResponse | None = None
    qr_verified: bool | None = None
    continuation_token: str | None = None
    continuation_expires_in: int | None = None
    google_email: str | None = None
    google_name: str | None = None
    google_avatar_url: str | None = None
    existing_role: UserRole | None = None
    allowed_onboarding_flows: list[OnboardingFlowKind] = Field(default_factory=list)
    qr_context: GoogleQrContextPreview | None = None
    activation_context: GoogleActivationContextPreview | None = None


class GoogleLinkExistingRequest(BaseModel):
    """Verify ownership of an existing local Kulakan account before linking Google `sub`."""

    model_config = ConfigDict(extra="forbid")

    continuation_token: str = Field(min_length=20, max_length=256)
    password: str = Field(min_length=1, max_length=128)
    supplier_qr_payload: str | None = Field(default=None, min_length=1, max_length=256)


class GoogleOnboardUmkmRequest(BaseModel):
    """Minimal onboarding payload for a new UMKM Store Owner signing up with Google.

    Uses `extra='forbid'` so clients cannot inject `role`, `store_id`, or `account_status`.
    """

    model_config = ConfigDict(extra="forbid")

    continuation_token: str = Field(min_length=20, max_length=256)
    full_name: str = Field(min_length=2, max_length=255)
    store_name: str = Field(min_length=2, max_length=255)
    timezone: str = Field(default="Asia/Jakarta", min_length=2, max_length=64)
    business_type: StoreBusinessType = "culinary"
    consignment_enabled: bool | None = None
    expiry_warning_days: int = Field(default=3, ge=1, le=365)
    expiry_usable_until_policy: ExpiryUsablePolicy = "inclusive_expiry_date"

    @field_validator("full_name", "store_name", "timezone")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Nilai wajib diisi minimal 2 karakter.")
        return cleaned


class GoogleOnboardSupplierRequest(BaseModel):
    """Deprecated supplier self-onboarding schema (rejected in favor of invite-only activation)."""

    model_config = ConfigDict(extra="forbid")

    continuation_token: str = Field(min_length=20, max_length=256)
    supplier_qr_payload: str = Field(min_length=10, max_length=256)
    full_name: str | None = Field(default=None, min_length=2, max_length=255)

    @field_validator("full_name")
    @classmethod
    def _clean_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Nama lengkap minimal 2 karakter.")
        return cleaned


class GoogleActivateSupplierRequest(BaseModel):
    """Invite-only supplier activation binding verified Google `sub` to an invitation QR/link."""

    model_config = ConfigDict(extra="forbid")

    continuation_token: str = Field(min_length=20, max_length=256)
    activation_token: str = Field(min_length=10, max_length=256)
    full_name: str | None = Field(default=None, min_length=2, max_length=255)

    @field_validator("full_name")
    @classmethod
    def _clean_optional_activation_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Nama lengkap minimal 2 karakter.")
        return cleaned


class LinkCurrentUserGoogleRequest(BaseModel):
    """Payload to attach a verified Google identity to the currently signed-in account."""

    model_config = ConfigDict(extra="forbid")

    id_token: str = Field(min_length=20, max_length=16_384)
    nonce: str | None = Field(default=None, min_length=8, max_length=256)


class GoogleIdentityDetailResponse(BaseModel):
    """Provider-sourced Google attributes kept strictly distinct from internal Kulakan data."""

    provider: Literal["google"] = "google"
    provider_email: str | None
    provider_email_verified: bool
    provider_display_name: str | None
    provider_avatar_url: str | None
    linked_at: datetime
    last_authenticated_at: datetime | None


class AccountProfileResponse(BaseModel):
    """Full self-service profile separating internal Kulakan data vs Google identity data."""

    id: uuid.UUID
    full_name: str
    email: str
    email_verified: bool
    avatar_url: str | None
    role: UserRole
    account_status: AccountStatus
    is_active: bool
    store_id: uuid.UUID | None
    store_name: str | None = None
    supplier_code: str | None = None
    supplier_name: str | None = None
    auth_providers: list[str]
    has_local_credentials: bool
    google_identity: GoogleIdentityDetailResponse | None = None
    can_edit_email: bool = False
    created_at: datetime
    last_login_at: datetime | None


class UpdateMyProfileRequest(BaseModel):
    """Permitted self-service profile updates (blocks email, role, status & supplier edits)."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=255)

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Nama lengkap minimal 2 karakter.")
        return cleaned


class UserSessionSummaryResponse(BaseModel):
    """Safe metadata for an active authentication session owned by the current user."""

    id: uuid.UUID
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime
    user_agent: str | None
    ip_address: str | None
    is_current: bool


class UserSessionListResponse(BaseModel):
    """Active sessions belonging to the authenticated user."""

    items: list[UserSessionSummaryResponse]
