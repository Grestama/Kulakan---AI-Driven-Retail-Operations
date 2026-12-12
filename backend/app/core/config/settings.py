"""Centralized application configuration loaded via Pydantic Settings."""

import json
from functools import lru_cache
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.core.security.sanitization import redact_database_url

AppEnvironment = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_SUPPORTED_DB_SCHEMES = {"postgresql", "postgres", "postgresql+psycopg", "sqlite"}
_APPROVED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
_ALLOWED_AUDIO_FORMATS = frozenset({"wav", "mp3", "ogg", "webm", "m4a", "flac"})
_ALLOWED_IMAGE_FORMATS = frozenset({"jpeg", "jpg", "png", "webp"})
_ALLOWED_HTTP_SCHEMES = frozenset({"http", "https"})
_INSECURE_SECRET_SUBSTRINGS = (
    "replace-with",
    "changeme",
    "example",
    "default",
    "dev-only",
    "your-secret",
    "insecure",
    "test-only",
    "placeholder",
    "dummy",
)
_DEFAULT_DEV_SECRET = "dev-only-change-before-production"
_MIN_SECRET_KEY_LENGTH = 32
_MIN_SECRET_UNIQUE_CHARS = 12


def _normalize_cors_origin(raw_origin: str) -> str:
    """Validate and normalize a single CORS origin entry."""
    origin = raw_origin.strip()
    if origin == "*":
        return "*"
    if "*" in origin:
        raise ValueError("Partial wildcard origins are not supported in CORS_ORIGINS.")
    normalized = origin.rstrip("/")
    parsed = urlsplit(normalized)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Invalid CORS origin '{origin}'. Expected '*' or an http(s):// origin.")
    return f"{parsed.scheme.lower()}://{parsed.netloc}"


class Settings(BaseSettings):
    """Application settings validated from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application metadata & server settings
    app_name: str = "Kulakan API"
    app_version: str = "0.1.0"
    app_description: str = (
        "AI-Driven Retail Operations and Consignment Management Platform for MSMEs"
    )
    app_env: AppEnvironment = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    app_host: str = "0.0.0.0"
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"

    # CORS settings
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    cors_allow_credentials: bool = True

    # Security foundation settings (Phase 3+ Auth/RBAC/Rate Limiting)
    secret_key: SecretStr = Field(default=SecretStr(_DEFAULT_DEV_SECRET))
    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = Field(default=60, ge=1)

    # Phase 3 Authentication, JWT, Cookie, CSRF & Rate Limit settings
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "kulakan-api"
    jwt_audience: str = "kulakan-clients"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    refresh_cookie_name: str = "kulakan_refresh_token"
    refresh_cookie_path: str = "/api/v1/auth"
    refresh_cookie_domain: str | None = None
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    refresh_cookie_secure: bool | None = None
    csrf_cookie_name: str = "kulakan_csrf_token"
    csrf_header_name: str = "X-CSRF-Token"
    csrf_enabled: bool = True
    auth_login_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)
    auth_refresh_rate_limit_per_minute: int = Field(default=30, ge=1, le=2000)

    # Phase 14 Google OAuth 2.0 / OpenID Connect Authentication settings
    # Leave GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET empty until configured in Google Cloud Console.
    app_base_url: str = "http://localhost:3000"
    google_oauth_enabled: bool = True
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str | None = None
    google_jwks_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    google_token_url: str = "https://oauth2.googleapis.com/token"
    google_auth_timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)
    google_clock_skew_seconds: int = Field(default=30, ge=0, le=300)
    google_pending_token_ttl_minutes: int = Field(default=15, ge=2, le=60)
    google_umkm_self_signup_status: Literal["active", "pending"] = "active"
    google_auth_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)
    oauth_state_cookie_name: str = "kulakan_oauth_state"

    # Phase 15 Invite-Only Supplier Activation & Dual-Mode WhatsApp Delivery Chatbot
    supplier_activation_default_ttl_hours: int = Field(default=72, ge=1, le=720)
    supplier_activation_rate_limit_per_minute: int = Field(default=30, ge=1, le=1000)
    whatsapp_mode: Literal["demo", "production"] = "demo"
    whatsapp_demo_mode_enabled: bool = True
    whatsapp_cloud_api_base_url: str = "https://graph.facebook.com/v21.0"
    whatsapp_phone_number_id: str | None = None
    whatsapp_business_account_id: str | None = None
    whatsapp_access_token: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_webhook_rate_limit_per_minute: int = Field(default=120, ge=1, le=5000)
    whatsapp_request_timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)

    # Database connection settings (Supabase PostgreSQL via psycopg)
    database_url: SecretStr
    database_direct_url: SecretStr | None = None
    database_pool_size: int = Field(default=5, ge=1, le=100)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    database_pool_recycle: int = Field(default=1800, ge=60)
    database_connect_timeout: int = Field(default=5, ge=1, le=60)
    database_echo: bool = False
    database_disable_prepared_statements: bool = False

    # Phase 7 Voice AI (ASR, NLU & Audio Processing) & Phase 16 Manual AI Execution Guard
    # AI_INFERENCE_ENABLED MUST default to False so startup, health checks, CI/CD, and
    # non-AI workflows never trigger model loading, downloading, or paid AI API calls.
    ai_inference_enabled: bool = False
    speech_provider: Literal["whisper", "mock"] = "whisper"
    speech_api_base_url: str | None = None
    speech_api_key: SecretStr | None = None
    speech_model_name: str = "whisper-large-v3"
    speech_language: str = "id"
    speech_timeout_seconds: float = Field(default=15.0, ge=1.0, le=120.0)
    nlu_provider: Literal["rule_based", "llm"] = "rule_based"
    nlu_api_base_url: str | None = None
    nlu_api_key: SecretStr | None = None
    nlu_model_name: str | None = None
    nlu_timeout_seconds: float = Field(default=10.0, ge=1.0, le=120.0)
    voice_max_audio_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=25 * 1024 * 1024)
    voice_min_audio_duration_seconds: float = Field(default=0.2, ge=0.05, le=10.0)
    voice_max_audio_duration_seconds: float = Field(default=60.0, ge=1.0, le=300.0)
    voice_supported_formats: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["wav", "mp3", "ogg", "webm", "m4a", "flac"]
    )
    voice_rate_limit_per_minute: int = Field(default=30, ge=1, le=1000)
    voice_retain_raw_audio: bool = False

    # Phase 9 Midtrans Dynamic QRIS Payment Gateway settings
    midtrans_provider: Literal["midtrans", "mock"] = "midtrans"
    midtrans_environment: Literal["sandbox", "production"] = "sandbox"
    midtrans_merchant_id: str | None = None
    midtrans_server_key: SecretStr | None = None
    midtrans_signature_secret_key: SecretStr | None = None
    midtrans_signature_secret_key_previous: SecretStr | None = None
    midtrans_client_key: SecretStr | None = None
    midtrans_api_base_url: str | None = None
    midtrans_notification_url: str | None = None
    midtrans_qris_acquirer: str | None = None
    midtrans_timeout_seconds: float = Field(default=15.0, ge=1.0, le=120.0)
    payment_api_rate_limit_per_minute: int = Field(default=60, ge=1, le=2000)
    payment_webhook_rate_limit_per_minute: int = Field(default=120, ge=1, le=5000)
    payment_credentials_encryption_key: SecretStr | None = None
    payment_credentials_encryption_key_previous: SecretStr | None = None
    payment_credentials_encryption_key_version: str = "v1"
    midtrans_default_qris_expiry_minutes: int = Field(default=15, ge=15, le=1440)
    payment_circuit_breaker_failure_threshold: int = Field(default=5, ge=2, le=50)
    payment_circuit_breaker_recovery_seconds: int = Field(default=30, ge=5, le=600)
    notification_rate_limit_per_minute: int = Field(default=30, ge=1, le=1000)

    # Phase 10 Private Object Storage & Vision OCR settings
    storage_provider: Literal["s3", "local"] = "s3"
    storage_local_root: str | None = None
    storage_endpoint_url: str | None = None
    storage_region: str = "ap-southeast-1"
    storage_bucket_name: str | None = None
    storage_access_key_id: SecretStr | None = None
    storage_secret_access_key: SecretStr | None = None
    storage_use_path_style: bool = True
    storage_presigned_url_expire_seconds: int = Field(default=300, ge=30, le=3600)

    ocr_provider: Literal[
        "paddleocr_http", "gemini_vision", "openai_vision", "tesseract", "mock"
    ] = "paddleocr_http"
    ocr_api_base_url: str | None = None
    ocr_api_key: SecretStr | None = None
    ocr_model_name: str = "PP-OCRv4"
    ocr_language: str = "id"
    ocr_timeout_seconds: float = Field(default=20.0, ge=1.0, le=120.0)
    ocr_tesseract_cmd: str | None = None
    ocr_max_image_bytes: int = Field(default=10 * 1024 * 1024, ge=10240, le=25 * 1024 * 1024)
    ocr_min_image_width: int = Field(default=200, ge=50, le=4000)
    ocr_min_image_height: int = Field(default=200, ge=50, le=4000)
    ocr_max_image_width: int = Field(default=8000, ge=500, le=20000)
    ocr_max_image_height: int = Field(default=8000, ge=500, le=20000)
    ocr_max_image_pixels: int = Field(default=25_000_000, ge=100_000, le=100_000_000)
    ocr_supported_formats: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["jpeg", "png", "webp"]
    )
    ocr_rate_limit_per_minute: int = Field(default=30, ge=1, le=1000)
    ocr_retention_policy_code: str | None = None

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'.")
        if len(cleaned) > 1 and cleaned.endswith("/"):
            cleaned = cleaned.rstrip("/")
        return cleaned

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            raw_items = [str(item).strip() for item in value if str(item).strip()]
        elif isinstance(value, str):
            raw = value.strip()
            if not raw:
                raise ValueError("CORS_ORIGINS cannot be empty.")
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ValueError("CORS_ORIGINS JSON must be a valid array of strings.") from exc
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON must be an array.")
                raw_items = [str(item).strip() for item in parsed if str(item).strip()]
            else:
                raw_items = [item.strip() for item in raw.split(",") if item.strip()]
        else:
            raise ValueError("CORS_ORIGINS must be a list or comma-separated string.")

        if not raw_items:
            raise ValueError("CORS_ORIGINS cannot be empty.")

        return [_normalize_cors_origin(item) for item in raw_items]

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw:
            raise ValueError("DATABASE_URL cannot be empty.")
        scheme = urlsplit(raw).scheme.lower()
        if scheme not in _SUPPORTED_DB_SCHEMES:
            raise ValueError(
                f"Unsupported DATABASE_URL scheme '{scheme}'. "
                f"Expected one of: {', '.join(sorted(_SUPPORTED_DB_SCHEMES))}."
            )
        return SecretStr(raw)

    @field_validator("database_direct_url", mode="before")
    @classmethod
    def _normalize_optional_direct_url(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("database_direct_url")
    @classmethod
    def _validate_database_direct_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if not raw:
            return None
        scheme = urlsplit(raw).scheme.lower()
        if scheme not in _SUPPORTED_DB_SCHEMES:
            raise ValueError(
                f"Unsupported DATABASE_DIRECT_URL scheme '{scheme}'. "
                f"Expected one of: {', '.join(sorted(_SUPPORTED_DB_SCHEMES))}."
            )
        return SecretStr(raw)

    @field_validator("jwt_algorithm", mode="before")
    @classmethod
    def _validate_jwt_algorithm(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("JWT_ALGORITHM must be a string.")
        cleaned = value.strip().upper()
        if cleaned not in _APPROVED_JWT_ALGORITHMS:
            raise ValueError(
                f"Unsupported JWT_ALGORITHM '{cleaned}'. "
                f"Expected one of: {', '.join(sorted(_APPROVED_JWT_ALGORITHMS))}."
            )
        return cleaned

    @field_validator(
        "jwt_issuer", "jwt_audience", "refresh_cookie_name", "csrf_cookie_name", "csrf_header_name"
    )
    @classmethod
    def _validate_non_empty_auth_strings(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Authentication configuration strings cannot be empty.")
        return cleaned

    @field_validator("refresh_cookie_path")
    @classmethod
    def _validate_refresh_cookie_path(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("REFRESH_COOKIE_PATH must start with '/'.")
        return cleaned

    @field_validator("refresh_cookie_domain", mode="before")
    @classmethod
    def _normalize_cookie_domain(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("refresh_cookie_samesite", mode="before")
    @classmethod
    def _normalize_cookie_samesite(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator(
        "speech_provider",
        "nlu_provider",
        "midtrans_provider",
        "midtrans_environment",
        "storage_provider",
        "ocr_provider",
        mode="before",
    )
    @classmethod
    def _normalize_ai_provider_names(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator(
        "app_base_url",
        "google_jwks_url",
        "google_token_url",
        "whatsapp_cloud_api_base_url",
        mode="before",
    )
    @classmethod
    def _validate_required_http_url(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip().rstrip("/")
            parsed = urlsplit(cleaned)
            if parsed.scheme.lower() not in _ALLOWED_HTTP_SCHEMES or not parsed.netloc:
                raise ValueError("URL setting must be a valid http(s):// URL.")
            return cleaned
        return value

    @field_validator(
        "speech_api_base_url",
        "nlu_api_base_url",
        "midtrans_api_base_url",
        "midtrans_notification_url",
        "storage_endpoint_url",
        "ocr_api_base_url",
        "google_redirect_uri",
        mode="before",
    )
    @classmethod
    def _normalize_optional_http_url(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip().rstrip("/")
            if not cleaned:
                return None
            parsed = urlsplit(cleaned)
            if parsed.scheme.lower() not in _ALLOWED_HTTP_SCHEMES or not parsed.netloc:
                raise ValueError("Provider base URL must be a valid http(s):// URL.")
            return cleaned
        return value

    @field_validator(
        "speech_api_key",
        "nlu_api_key",
        "midtrans_server_key",
        "midtrans_signature_secret_key",
        "midtrans_signature_secret_key_previous",
        "midtrans_client_key",
        "payment_credentials_encryption_key",
        "payment_credentials_encryption_key_previous",
        "storage_access_key_id",
        "storage_secret_access_key",
        "ocr_api_key",
        "google_client_secret",
        "whatsapp_access_token",
        "whatsapp_verify_token",
        "whatsapp_app_secret",
        mode="before",
    )
    @classmethod
    def _normalize_optional_secret(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "midtrans_merchant_id",
        "midtrans_qris_acquirer",
        "storage_local_root",
        "storage_bucket_name",
        "ocr_tesseract_cmd",
        "ocr_retention_policy_code",
        "google_client_id",
        "whatsapp_phone_number_id",
        "whatsapp_business_account_id",
        mode="before",
    )
    @classmethod
    def _normalize_optional_midtrans_string(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("ocr_supported_formats", mode="before")
    @classmethod
    def _parse_ocr_supported_formats(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            raw_items = [
                str(item).strip().lower().lstrip(".") for item in value if str(item).strip()
            ]
        elif isinstance(value, str):
            raw = value.strip()
            if not raw:
                raise ValueError("OCR_SUPPORTED_FORMATS cannot be empty.")
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        "OCR_SUPPORTED_FORMATS JSON must be a valid array of strings."
                    ) from exc
                if not isinstance(parsed, list):
                    raise ValueError("OCR_SUPPORTED_FORMATS JSON must be an array.")
                raw_items = [
                    str(item).strip().lower().lstrip(".") for item in parsed if str(item).strip()
                ]
            else:
                raw_items = [
                    item.strip().lower().lstrip(".") for item in raw.split(",") if item.strip()
                ]
        else:
            raise ValueError("OCR_SUPPORTED_FORMATS must be a list or comma-separated string.")

        normalized = ["jpeg" if item == "jpg" else item for item in raw_items]
        deduped = list(dict.fromkeys(normalized))
        if not deduped:
            raise ValueError("OCR_SUPPORTED_FORMATS cannot be empty.")
        unsupported = sorted(set(deduped) - _ALLOWED_IMAGE_FORMATS)
        if unsupported:
            raise ValueError(
                f"Unsupported image format(s) in OCR_SUPPORTED_FORMATS: {', '.join(unsupported)}."
            )
        return deduped

    @field_validator("speech_model_name", "speech_language")
    @classmethod
    def _validate_non_empty_speech_strings(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Speech model and language configuration strings cannot be empty.")
        return cleaned

    @field_validator("voice_supported_formats", mode="before")
    @classmethod
    def _parse_voice_supported_formats(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            raw_items = [
                str(item).strip().lower().lstrip(".") for item in value if str(item).strip()
            ]
        elif isinstance(value, str):
            raw = value.strip()
            if not raw:
                raise ValueError("VOICE_SUPPORTED_FORMATS cannot be empty.")
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        "VOICE_SUPPORTED_FORMATS JSON must be a valid array of strings."
                    ) from exc
                if not isinstance(parsed, list):
                    raise ValueError("VOICE_SUPPORTED_FORMATS JSON must be an array.")
                raw_items = [
                    str(item).strip().lower().lstrip(".") for item in parsed if str(item).strip()
                ]
            else:
                raw_items = [
                    item.strip().lower().lstrip(".") for item in raw.split(",") if item.strip()
                ]
        else:
            raise ValueError("VOICE_SUPPORTED_FORMATS must be a list or comma-separated string.")

        deduped = list(dict.fromkeys(raw_items))
        if not deduped:
            raise ValueError("VOICE_SUPPORTED_FORMATS cannot be empty.")
        unsupported = sorted(set(deduped) - _ALLOWED_AUDIO_FORMATS)
        if unsupported:
            raise ValueError(
                f"Unsupported audio format(s) in VOICE_SUPPORTED_FORMATS: {', '.join(unsupported)}."
            )
        return deduped

    @model_validator(mode="after")
    def _validate_environment_guardrails(self) -> "Settings":
        if self.voice_min_audio_duration_seconds >= self.voice_max_audio_duration_seconds:
            raise ValueError(
                "VOICE_MIN_AUDIO_DURATION_SECONDS must be smaller than "
                "VOICE_MAX_AUDIO_DURATION_SECONDS."
            )
        if self.app_env == "production" and self.speech_provider == "mock":
            raise ValueError("SPEECH_PROVIDER='mock' is not permitted in production.")
        if self.app_env == "production" and self.midtrans_provider == "mock":
            raise ValueError("MIDTRANS_PROVIDER='mock' is not permitted in production.")
        if self.app_env == "production" and self.ocr_provider == "mock":
            raise ValueError("OCR_PROVIDER='mock' is not permitted in production.")
        if self.app_env == "production" and self.storage_provider == "local":
            raise ValueError("STORAGE_PROVIDER='local' is not permitted in production.")
        if self.ocr_min_image_width >= self.ocr_max_image_width:
            raise ValueError("OCR_MIN_IMAGE_WIDTH must be smaller than OCR_MAX_IMAGE_WIDTH.")
        if self.ocr_min_image_height >= self.ocr_max_image_height:
            raise ValueError("OCR_MIN_IMAGE_HEIGHT must be smaller than OCR_MAX_IMAGE_HEIGHT.")
        if self.app_env == "test" and self.midtrans_environment == "production":
            raise ValueError("MIDTRANS_ENVIRONMENT='production' is forbidden when APP_ENV='test'.")
        if self.app_env == "production":
            if (
                self.midtrans_notification_url is not None
                and not self.midtrans_notification_url.startswith("https://")
            ):
                raise ValueError("MIDTRANS_NOTIFICATION_URL must use https:// in production.")
            if self.midtrans_api_base_url is not None and not self.midtrans_api_base_url.startswith(
                "https://"
            ):
                raise ValueError("MIDTRANS_API_BASE_URL must use https:// in production.")
            if self.google_client_id is not None and not self.app_base_url.startswith("https://"):
                raise ValueError(
                    "APP_BASE_URL must use https:// in production when Google Auth is configured."
                )
            if self.google_redirect_uri is not None and not self.google_redirect_uri.startswith(
                "https://"
            ):
                raise ValueError("GOOGLE_REDIRECT_URI must use https:// in production.")
            if (
                self.whatsapp_mode == "production"
                and not self.whatsapp_cloud_api_base_url.startswith("https://")
            ):
                raise ValueError("WHATSAPP_CLOUD_API_BASE_URL must use https:// in production.")
        if "*" in self.cors_origins and self.cors_allow_credentials:
            raise ValueError(
                "Wildcard '*' in CORS_ORIGINS is not permitted when CORS_ALLOW_CREDENTIALS is true."
            )

        if self.refresh_cookie_samesite == "none" and not self.effective_cookie_secure:
            raise ValueError("REFRESH_COOKIE_SAMESITE='none' requires REFRESH_COOKIE_SECURE=true.")

        if self.app_env in {"production", "staging"}:
            if self.refresh_cookie_secure is False:
                raise ValueError(f"REFRESH_COOKIE_SECURE cannot be false in {self.app_env}.")
            if "*" in self.cors_origins:
                raise ValueError(f"Wildcard '*' is not allowed in CORS_ORIGINS in {self.app_env}.")
            if self.debug:
                raise ValueError(f"DEBUG must be false in {self.app_env}.")
            secret_val = self.secret_key.get_secret_value().strip()
            secret_lower = secret_val.lower()
            has_insecure_pattern = secret_lower == _DEFAULT_DEV_SECRET or any(
                marker in secret_lower for marker in _INSECURE_SECRET_SUBSTRINGS
            )
            if (
                not secret_val
                or has_insecure_pattern
                or len(secret_val) < _MIN_SECRET_KEY_LENGTH
                or len(set(secret_val)) < _MIN_SECRET_UNIQUE_CHARS
            ):
                raise ValueError(
                    f"A cryptographically strong non-placeholder SECRET_KEY (at least "
                    f"{_MIN_SECRET_KEY_LENGTH} characters and {_MIN_SECRET_UNIQUE_CHARS} unique "
                    f"characters) is required in {self.app_env}."
                )
        return self

    @property
    def effective_cookie_secure(self) -> bool:
        """Return whether auth cookies must enforce the Secure flag."""
        if self.refresh_cookie_secure is not None:
            return self.refresh_cookie_secure
        return self.app_env in {"production", "staging"}

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def is_google_id_token_configured(self) -> bool:
        """Return True when Google ID token verification is enabled and configured."""
        return bool(self.google_oauth_enabled and self.google_client_id)

    @property
    def is_google_redirect_flow_configured(self) -> bool:
        """Return True when OAuth 2.0 Authorization Code + PKCE redirect flow is configured."""
        return bool(
            self.google_oauth_enabled
            and self.google_client_id
            and self.google_client_secret is not None
            and self.google_client_secret.get_secret_value().strip()
            and self.google_redirect_uri
        )

    @property
    def is_whatsapp_cloud_configured(self) -> bool:
        """Return True when Meta WhatsApp Cloud API credentials are configured."""
        return bool(
            self.whatsapp_phone_number_id
            and self.whatsapp_access_token is not None
            and self.whatsapp_access_token.get_secret_value().strip()
            and self.whatsapp_verify_token is not None
            and self.whatsapp_verify_token.get_secret_value().strip()
            and self.whatsapp_app_secret is not None
            and self.whatsapp_app_secret.get_secret_value().strip()
        )

    @property
    def docs_enabled(self) -> bool:
        return not self.is_production

    @staticmethod
    def normalize_sqlalchemy_url(raw_url: str) -> str:
        """Normalize Postgres URLs to use the psycopg v3 SQLAlchemy dialect."""
        cleaned = raw_url.strip()
        if cleaned.startswith("postgres://"):
            return "postgresql+psycopg://" + cleaned[len("postgres://") :]
        if cleaned.startswith("postgresql://"):
            return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
        return cleaned

    @property
    def sqlalchemy_database_url(self) -> str:
        """Return the normalized SQLAlchemy database URL for runtime pooling."""
        return self.normalize_sqlalchemy_url(self.database_url.get_secret_value())

    @property
    def alembic_database_url(self) -> str:
        """Return the normalized database URL for Alembic migrations."""
        if self.database_direct_url is not None:
            return self.normalize_sqlalchemy_url(self.database_direct_url.get_secret_value())
        return self.sqlalchemy_database_url

    @property
    def effective_midtrans_api_base_url(self) -> str:
        """Return the effective Midtrans Core API base URL for sandbox or production."""
        if self.midtrans_api_base_url:
            return self.midtrans_api_base_url
        if self.midtrans_environment == "production":
            return "https://api.midtrans.com"
        return "https://api.sandbox.midtrans.com"

    @property
    def midtrans_signature_secret_keys(self) -> tuple[str, ...]:
        """Return configured dedicated webhook signature verification keys (primary + rotation).

        Per Midtrans Access Keys update (Oct 28, 2026), webhook signature verification uses
        dedicated ``MIDTRANS_SIGNATURE_SECRET_KEY`` and never silently falls back to Server Key.
        """
        keys: list[str] = []
        for candidate in (
            self.midtrans_signature_secret_key,
            self.midtrans_signature_secret_key_previous,
        ):
            if candidate is not None:
                val = candidate.get_secret_value().strip()
                if val and val not in keys:
                    keys.append(val)
        return tuple(keys)

    @property
    def masked_database_url(self) -> str:
        """Return a credential-safe database URL suitable for logging."""
        return redact_database_url(self.sqlalchemy_database_url)

    def is_ai_inference_allowed(self, *, provider_name: str) -> bool:
        """Enforce manual AI activation (`AI_INFERENCE_ENABLED=false` by default).

        - When `AI_INFERENCE_ENABLED=true`, operator explicitly opted into AI execution.
        - When `AI_INFERENCE_ENABLED=false` (default):
          * Blocked for all providers in `development`, `staging`, and `production`.
          * Blocked for real external/model providers (`whisper`, `paddleocr_http`,
            `tesseract`, `llm`) in all environments including `test`.
          * Permitted only for synthetic `mock` providers under `app_env="test"` so
            non-AI automated test suites can run deterministically at zero AI cost.
        """
        if self.ai_inference_enabled:
            return True
        return self.app_env == "test" and provider_name.strip().lower() == "mock"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from environment variables."""
    return Settings()
