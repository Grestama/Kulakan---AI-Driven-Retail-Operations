"""Unit tests for centralized Pydantic Settings configuration."""

import pytest
from pydantic import ValidationError

from app.core.config.settings import Settings


@pytest.mark.unit
def test_settings_load_and_normalize_postgres_urls() -> None:
    settings = Settings(
        _env_file=None,
        app_env="development",
        cors_origins="http://localhost:3000, https://kulakan.example.com ",
        database_url="postgresql://postgres:my-secret-pw@db.proj.supabase.co:5432/postgres",
        database_direct_url="postgres://postgres:direct-pw@db.proj.supabase.co:5432/postgres",
        log_level="debug",
    )

    assert settings.cors_origins == ["http://localhost:3000", "https://kulakan.example.com"]
    assert settings.log_level == "DEBUG"
    assert settings.sqlalchemy_database_url.startswith("postgresql+psycopg://")
    assert settings.alembic_database_url.startswith("postgresql+psycopg://postgres:direct-pw@")
    assert settings.docs_enabled is True


@pytest.mark.unit
def test_settings_parse_json_cors_origins() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins='["http://localhost:3000", "http://127.0.0.1:3000"]',
        database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
    )
    assert settings.cors_origins == ["http://localhost:3000", "http://127.0.0.1:3000"]


@pytest.mark.unit
def test_settings_missing_database_url_raises_validation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.unit
@pytest.mark.parametrize(
    "kwargs",
    [
        {"log_level": "VERBOSE"},
        {"app_env": "unknown"},
        {"database_pool_size": 0},
        {"api_v1_prefix": "api/v1"},
        {"database_url": "mysql://user:pass@localhost:3306/db"},
        {"cors_origins": "   "},
    ],
)
def test_settings_reject_invalid_values(kwargs: dict[str, object]) -> None:
    base: dict[str, object] = {
        "_env_file": None,
        "database_url": "postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
    }
    base.update(kwargs)
    with pytest.raises(ValidationError):
        Settings(**base)


@pytest.mark.unit
def test_production_guardrails_reject_insecure_defaults() -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            cors_origins=["*"],
            secret_key="a-very-secure-production-secret-key",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
        )

    with pytest.raises(ValidationError, match="DEBUG"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=True,
            cors_origins=["https://app.kulakan.id"],
            secret_key="a-very-secure-production-secret-key",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
        )

    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            cors_origins=["https://app.kulakan.id"],
            secret_key="replace-with-secure-random-secret-key",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
        )


@pytest.mark.unit
def test_secret_values_not_exposed_in_settings_repr_or_masked_url() -> None:
    secret_pw = "ultra-secret-db-password-999"
    settings = Settings(
        _env_file=None,
        database_url=f"postgresql+psycopg://postgres:{secret_pw}@db.example.supabase.co:5432/postgres",
        secret_key="ultra-secret-app-key-999",
    )

    assert secret_pw not in str(settings)
    assert secret_pw not in repr(settings)
    assert "ultra-secret-app-key-999" not in repr(settings)
    assert secret_pw not in settings.masked_database_url
    assert "***@" in settings.masked_database_url


@pytest.mark.unit
@pytest.mark.parametrize("env_name", ["production", "staging"])
def test_staging_and_production_reject_weak_or_uppercase_placeholder_secrets(
    env_name: str,
) -> None:
    weak_secrets = [
        "123",
        "too-short-secret",
        "REPLACE-WITH-UPPERCASE-PLACEHOLDER-KEY-12345",
        "my-example-secret-key-with-32-chars",
        "a" * 40,
        "01234567" * 5,
    ]
    for candidate in weak_secrets:
        with pytest.raises(ValidationError) as exc_info:
            Settings(
                _env_file=None,
                app_env=env_name,
                debug=False,
                cors_origins=["https://app.kulakan.id"],
                secret_key=candidate,
                database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
            )
        assert "SECRET_KEY" in str(exc_info.value)
        assert candidate not in str(exc_info.value)

    with pytest.raises(ValidationError, match="DEBUG"):
        Settings(
            _env_file=None,
            app_env=env_name,
            debug=True,
            cors_origins=["https://app.kulakan.id"],
            secret_key="a-very-secure-random-secret-key-with-32-chars",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
        )

    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            _env_file=None,
            app_env=env_name,
            debug=False,
            cors_origins=["*"],
            cors_allow_credentials=False,
            secret_key="a-very-secure-random-secret-key-with-32-chars",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
        )


@pytest.mark.unit
def test_cors_origin_normalization_and_wildcard_credentials_rejection() -> None:
    settings = Settings(
        _env_file=None,
        app_env="development",
        cors_origins="https://kulakan.id/, http://localhost:3000/",
        database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
    )
    assert settings.cors_origins == ["https://kulakan.id", "http://localhost:3000"]
    assert settings.cors_allow_credentials is True

    path_stripped = Settings(
        _env_file=None,
        app_env="development",
        cors_origins="https://kulakan-app.vercel.app/login",
        database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
    )
    assert path_stripped.cors_origins == ["https://kulakan-app.vercel.app"]

    with pytest.raises(ValidationError, match="CORS_ALLOW_CREDENTIALS"):
        Settings(
            _env_file=None,
            app_env="development",
            cors_origins="*",
            cors_allow_credentials=True,
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
        )

    wildcard_non_cred = Settings(
        _env_file=None,
        app_env="development",
        cors_origins="*",
        cors_allow_credentials=False,
        database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
    )
    assert wildcard_non_cred.cors_allow_credentials is False

    with pytest.raises(ValidationError, match="Partial wildcard"):
        Settings(
            _env_file=None,
            cors_origins="https://*.kulakan.id",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
        )


@pytest.mark.unit
def test_phase3_auth_settings_jwt_algorithm_and_cookie_guardrails() -> None:
    dev_settings = Settings(
        _env_file=None,
        app_env="development",
        database_url="sqlite:///:memory:",
    )
    assert dev_settings.jwt_algorithm == "HS256"
    assert dev_settings.effective_cookie_secure is False

    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        debug=False,
        cors_origins=["https://app.kulakan.id"],
        secret_key="a-very-secure-production-secret-key-with-entropy",
        database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
    )
    assert prod_settings.effective_cookie_secure is True

    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        Settings(
            _env_file=None,
            jwt_algorithm="none",
            database_url="sqlite:///:memory:",
        )

    with pytest.raises(ValidationError, match="REFRESH_COOKIE_SECURE"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            cors_origins=["https://app.kulakan.id"],
            secret_key="a-very-secure-production-secret-key-with-entropy",
            refresh_cookie_secure=False,
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
        )

    with pytest.raises(ValidationError, match="REFRESH_COOKIE_SAMESITE"):
        Settings(
            _env_file=None,
            app_env="development",
            refresh_cookie_samesite="none",
            refresh_cookie_secure=False,
            database_url="sqlite:///:memory:",
        )


@pytest.mark.unit
def test_phase9_midtrans_settings_guardrails_and_secret_redaction() -> None:
    sandbox = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        midtrans_provider="midtrans",
        midtrans_environment="sandbox",
        midtrans_server_key="SB-Mid-server-super-secret-value",
        midtrans_signature_secret_key="SB-Mid-sig-primary-key",
        midtrans_signature_secret_key_previous="SB-Mid-sig-previous-key",
    )
    assert sandbox.effective_midtrans_api_base_url == "https://api.sandbox.midtrans.com"
    assert sandbox.midtrans_signature_secret_keys == (
        "SB-Mid-sig-primary-key",
        "SB-Mid-sig-previous-key",
    )
    # Secrets must never appear in repr/str
    assert "SB-Mid-server-super-secret-value" not in repr(sandbox)
    assert "SB-Mid-sig-primary-key" not in str(sandbox)

    # Server key must NOT silently leak into signature_secret_keys
    only_server_key = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
        midtrans_server_key="SB-Mid-server-only",
    )
    assert only_server_key.midtrans_signature_secret_keys == ()

    # Production blocks mock provider and non-HTTPS webhook URL
    with pytest.raises(ValidationError, match="MIDTRANS_PROVIDER"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            cors_origins=["https://app.kulakan.id"],
            secret_key="a-very-secure-production-secret-key-with-entropy",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
            midtrans_provider="mock",
        )

    with pytest.raises(ValidationError, match="MIDTRANS_NOTIFICATION_URL"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            cors_origins=["https://app.kulakan.id"],
            secret_key="a-very-secure-production-secret-key-with-entropy",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
            midtrans_notification_url="http://insecure.kulakan.id/webhook",
        )

    # Test environment blocks Midtrans production target
    with pytest.raises(ValidationError, match="MIDTRANS_ENVIRONMENT"):
        Settings(
            _env_file=None,
            app_env="test",
            database_url="sqlite:///:memory:",
            midtrans_environment="production",
        )


@pytest.mark.unit
def test_phase10_ocr_and_storage_settings_guardrails() -> None:
    with pytest.raises(ValidationError, match="OCR_PROVIDER"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            cors_origins=["https://app.kulakan.id"],
            secret_key="a-very-secure-production-secret-key-with-entropy",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
            ocr_provider="mock",
        )

    with pytest.raises(ValidationError, match="STORAGE_PROVIDER"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            cors_origins=["https://app.kulakan.id"],
            secret_key="a-very-secure-production-secret-key-with-entropy",
            database_url="postgresql+psycopg://postgres:pw@localhost:5432/kulakan",
            storage_provider="local",
        )

    with pytest.raises(ValidationError, match="OCR_SUPPORTED_FORMATS"):
        Settings(
            _env_file=None,
            app_env="test",
            database_url="sqlite:///:memory:",
            ocr_supported_formats="pdf,exe",
        )
