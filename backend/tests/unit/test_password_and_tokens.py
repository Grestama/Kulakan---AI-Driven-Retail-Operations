"""Unit tests for Argon2id password hashing, JWT tokens, refresh digests, and CLI provisioning."""

import uuid
from datetime import timedelta

import jwt
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config.settings import Settings
from app.core.security.password import (
    hash_password,
    normalize_email,
    validate_password_policy,
    verify_password,
)
from app.core.security.permissions import UserRole
from app.core.security.tokens import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_refresh_token_digest,
)
from app.db.models import Base
from app.shared.exceptions.base import ConflictError, UnauthorizedError, ValidationAppError
from scripts.provision_initial_accounts import (
    provision_store_and_owner,
    provision_system_admin,
)


def _make_settings(**overrides: object) -> Settings:
    params: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "database_url": "sqlite:///:memory:",
        "secret_key": "test-signing-key-with-sufficient-entropy-for-jwt-32bytes",
        "jwt_algorithm": "HS256",
        "jwt_issuer": "kulakan-api",
        "jwt_audience": "kulakan-clients",
    }
    params.update(overrides)
    return Settings(**params)


@pytest.mark.unit
def test_argon2id_hashing_verification_and_salting() -> None:
    plaintext = "KulakanPass123"
    hash_1 = hash_password(plaintext)
    hash_2 = hash_password(plaintext)

    assert hash_1.startswith("$argon2id$")
    assert plaintext not in hash_1
    assert hash_1 != hash_2
    assert verify_password(plaintext, hash_1) is True
    assert verify_password("WrongPassword123", hash_1) is False
    assert verify_password(plaintext, "corrupted-hash-value") is False


@pytest.mark.unit
def test_password_policy_and_email_normalization() -> None:
    assert normalize_email("  Owner@TokoMaju.ID ") == "owner@tokomaju.id"
    assert validate_password_policy("ValidPass1") == "ValidPass1"

    weak_samples = [
        "",
        "        ",
        "short1",
        "onlyletters",
        "12345678",
        "A1" * 70,
    ]
    for weak in weak_samples:
        with pytest.raises(ValidationAppError):
            validate_password_policy(weak)


@pytest.mark.unit
def test_jwt_create_decode_and_reject_tampered_or_none_alg() -> None:
    settings = _make_settings()
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    store_id = uuid.uuid4()

    token, expires_in = create_access_token(
        user_id=user_id,
        session_id=session_id,
        role=UserRole.STORE_OWNER,
        store_id=store_id,
        settings=settings,
    )
    assert expires_in == 900

    decoded = decode_access_token(token, settings)
    assert decoded.sub == user_id
    assert decoded.sid == session_id
    assert decoded.role == UserRole.STORE_OWNER
    assert decoded.store_id == store_id

    # Wrong secret
    other_settings = _make_settings(secret_key="completely-different-signing-key-with-entropy-32")
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, other_settings)

    # Expired token
    expired_token, _ = create_access_token(
        user_id=user_id,
        session_id=session_id,
        role=UserRole.CASHIER,
        store_id=store_id,
        settings=settings,
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(expired_token, settings)

    # Wrong issuer / audience
    wrong_iss_settings = _make_settings(jwt_issuer="other-issuer")
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, wrong_iss_settings)

    wrong_aud_settings = _make_settings(jwt_audience="other-audience")
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, wrong_aud_settings)

    # Reject alg=none tokens
    none_alg_token = jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "role": "store_owner",
            "type": "access",
            "iss": "kulakan-api",
            "aud": "kulakan-clients",
            "iat": 1700000000,
            "exp": 9999999999,
        },
        key="",
        algorithm="none",
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(none_alg_token, settings)


@pytest.mark.unit
def test_opaque_refresh_token_and_sha256_digest() -> None:
    raw_1 = generate_refresh_token()
    raw_2 = generate_refresh_token()
    assert raw_1 != raw_2
    assert len(raw_1) >= 40

    digest = hash_refresh_token(raw_1)
    assert digest != raw_1
    assert len(digest) == 64
    assert verify_refresh_token_digest(raw_1, digest) is True
    assert verify_refresh_token_digest(raw_2, digest) is False


@pytest.mark.unit
def test_cli_provisioning_functions_create_accounts_safely() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_local = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    try:
        with session_local() as db:
            admin = provision_system_admin(
                db,
                email="  SysAdmin@Kulakan.ID ",
                full_name="Platform Admin",
                password="AdminPassword123",
            )
            assert admin.email == "sysadmin@kulakan.id"
            assert admin.role == UserRole.SYSTEM_ADMIN.value
            assert admin.store_id is None
            assert admin.password_hash.startswith("$argon2id$")

            store, owner = provision_store_and_owner(
                db,
                store_name="Toko Berkah",
                email="Owner@Berkah.ID",
                full_name="Siti Aminah",
                password="OwnerPassword123",
            )
            assert store.name == "Toko Berkah"
            assert store.status == "active"
            assert owner.store_id == store.id
            assert owner.role == UserRole.STORE_OWNER.value

            with pytest.raises(ConflictError):
                provision_system_admin(
                    db,
                    email="sysadmin@kulakan.id",
                    full_name="Duplicate",
                    password="AdminPassword123",
                )
    finally:
        engine.dispose()
