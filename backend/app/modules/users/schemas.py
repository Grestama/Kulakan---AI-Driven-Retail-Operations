"""Pydantic schemas for controlled user management endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security.permissions import UserRole


class UserResponse(BaseModel):
    """Public user representation excluding password hashes and token secrets."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID | None
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class UserListResponse(BaseModel):
    """Paginated list of authorized user profiles."""

    items: list[UserResponse]
    total: int
    offset: int
    limit: int


class CreateUserRequest(BaseModel):
    """Request schema for creating a new controlled account."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: UserRole
    store_id: uuid.UUID | None = None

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
