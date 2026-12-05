"""Argon2id password hashing, policy validation, and identifier normalization."""

import argon2
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.shared.exceptions.base import ValidationAppError

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

_PASSWORD_HASHER = argon2.PasswordHasher(type=argon2.Type.ID)
_DUMMY_PASSWORD_HASH: str | None = None


def normalize_email(email: str) -> str:
    """Normalize account email identifiers consistently (trim + lowercase)."""
    return email.strip().lower()


def validate_password_policy(password: str) -> str:
    """Validate plaintext password strength without exposing raw password values."""
    if not isinstance(password, str) or not password.strip():
        raise ValidationAppError("Password cannot be empty or whitespace only.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationAppError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValidationAppError(f"Password must not exceed {MAX_PASSWORD_LENGTH} characters.")
    has_letter = any(ch.isalpha() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    if not (has_letter and has_digit):
        raise ValidationAppError("Password must include at least one letter and one digit.")
    return password


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return _PASSWORD_HASHER.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Perform a dummy Argon2id check when an account is unknown to limit timing leaks."""
    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        _DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash("kulakan-dummy-timing-guard-2026")
    verify_password(plain_password, _DUMMY_PASSWORD_HASH)


def needs_rehash(password_hash: str) -> bool:
    """Return True if the stored Argon2id hash parameters should be upgraded."""
    try:
        return _PASSWORD_HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False
