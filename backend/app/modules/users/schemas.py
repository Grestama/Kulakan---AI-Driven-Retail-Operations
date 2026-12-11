"""Pydantic schemas for controlled user management endpoints."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security.permissions import Permission, UserRole

UserAccountStatus = Literal["active", "pending", "suspended", "disabled"]


class RoleQuotaItem(BaseModel):
    """Active/total account count vs store maximum quota for an internal role."""

    active: int
    total: int
    limit: int
    remaining: int


class StoreAccountQuotaSummary(BaseModel):
    """Store-level internal account quota summary for Administrator & Kasir roles."""

    store_admin: RoleQuotaItem
    cashier: RoleQuotaItem


class UserResponse(BaseModel):
    """Public user representation excluding credential hashes and token secrets."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID | None
    email: str
    email_verified: bool = False
    full_name: str
    avatar_url: str | None = None
    role: UserRole
    account_status: UserAccountStatus = "active"
    is_active: bool
    pending_supplier_id: uuid.UUID | None = None
    auth_providers: list[str] = Field(default_factory=list)
    permission_overrides: dict[str, list[str]] | None = None
    effective_permissions: list[str] = Field(default_factory=list)
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class UserListResponse(BaseModel):
    """Paginated list of authorized user profiles."""

    items: list[UserResponse]
    total: int
    offset: int
    limit: int
    quota: StoreAccountQuotaSummary | None = None


class UpdateUserPermissionsRequest(BaseModel):
    """Owner-only request schema to grant or revoke delegatable role permissions."""

    model_config = ConfigDict(extra="forbid")

    grant: list[Permission] = Field(default_factory=list)
    revoke: list[Permission] = Field(default_factory=list)


class ResetUserPasswordRequest(BaseModel):
    """Controlled password reset request (auto-generates secure password when omitted)."""

    model_config = ConfigDict(extra="forbid")

    new_password: str | None = Field(default=None, min_length=8, max_length=128)


class ResetUserPasswordResponse(BaseModel):
    """Result of controlled password reset returning optional one-time generated password."""

    user: UserResponse
    generated_password: str | None = None
    revoked_sessions: int = 0


class CreateUserRequest(BaseModel):
    """Request schema for creating a new controlled account."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: UserRole
    store_id: uuid.UUID | None = None
    permission_overrides: UpdateUserPermissionsRequest | None = None

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name cannot be blank.")
        return cleaned


class UpdateUserRequest(BaseModel):
    """Request schema for updating permitted profile fields (no role/status mass assignment)."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    email: EmailStr | None = None

    @field_validator("full_name")
    @classmethod
    def _validate_optional_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name cannot be blank.")
        return cleaned


class UpdateUserRoleRequest(BaseModel):
    """Request schema for controlled role assignment updates."""

    model_config = ConfigDict(extra="forbid")

    role: UserRole


class UpdateUserStatusRequest(BaseModel):
    """Request schema for controlled account status transitions & pending supplier approval."""

    model_config = ConfigDict(extra="forbid")

    account_status: UserAccountStatus
    link_supplier_id: uuid.UUID | None = None
