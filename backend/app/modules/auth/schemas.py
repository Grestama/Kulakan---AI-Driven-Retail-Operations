"""Pydantic schemas for authentication requests and responses."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.security.permissions import UserRole


class LoginRequest(BaseModel):
    """Credentials payload for backend-managed login."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AuthenticatedUserResponse(BaseModel):
    """Minimal safe user profile returned by login, refresh, and /auth/me."""

    id: uuid.UUID
    full_name: str
    email: str
    role: UserRole
    store_id: uuid.UUID | None
    is_active: bool
    permissions: list[str]


class AuthTokenResponse(BaseModel):
    """Access token response paired with HttpOnly refresh cookie."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: AuthenticatedUserResponse


class LogoutResponse(BaseModel):
    """Confirmation payload returned upon successful session logout."""

    status: Literal["ok"] = "ok"
    message: str = "Logged out successfully."
