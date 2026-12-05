"""Unit tests for centralized logging and secret redaction filters."""

import json
import logging

import pytest

from app.core.logging.logger import SecretRedactionFilter, StructuredFormatter, request_id_ctx
from app.core.security.sanitization import redact_sensitive_text


@pytest.mark.unit
def test_secret_redaction_filter_masks_credentials_and_tokens() -> None:
    token = request_id_ctx.set("corr-123")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg=(
                "Connecting to postgresql+psycopg://postgres:secretPass@db.supabase.co:5432/db "
                "with Authorization: Bearer abc.def.ghi and api_key=my_secret_key_42"
            ),
            args=(),
            exc_info=None,
        )
        redaction_filter = SecretRedactionFilter()
        assert redaction_filter.filter(record) is True

        formatter = StructuredFormatter()
        parsed = json.loads(formatter.format(record))

        assert parsed["request_id"] == "corr-123"
        assert "secretPass" not in parsed["message"]
        assert "abc.def.ghi" not in parsed["message"]
        assert "my_secret_key_42" not in parsed["message"]
        assert "postgres:***@" in parsed["message"]
        assert "Bearer [REDACTED]" in parsed["message"]
        assert "api_key=[REDACTED]" in parsed["message"]
    finally:
        request_id_ctx.reset(token)


@pytest.mark.unit
def test_redact_sensitive_text_handles_prefixed_keys_quoted_spaces_and_basic_auth() -> None:
    samples = [
        ("password=raw_pw_1", "raw_pw_1"),
        ("password_hash=$argon2id$v=19$hash_val", "hash_val"),
        ("access_token=acc_tok_123", "acc_tok_123"),
        ("refresh_token=ref_tok_456", "ref_tok_456"),
        ("session_token=sess_tok_789", "sess_tok_789"),
        ("secret_key=app_sec_000", "app_sec_000"),
        ("api_key=ext_api_111", "ext_api_111"),
        ("service_role=sb_srv_role_222", "sb_srv_role_222"),
        ("MIDTRANS_SERVER_KEY=SB-Mid-server-12345", "SB-Mid-server-12345"),
        ("MIDTRANS_CLIENT_KEY=SB-Mid-client-67890", "SB-Mid-client-67890"),
        ("ACCESS_TOKEN=tok_abc_999", "tok_abc_999"),
        ("REFRESH_TOKEN=rtok_xyz_888", "rtok_xyz_888"),
        ("SUPABASE_SERVICE_ROLE_KEY=eyJhbGciOiJIUzI1NiJ9.payload.sig", "eyJhbGciOiJIUzI1NiJ9"),
        ("Authorization: Bearer bearer_jwt_123.456.789", "bearer_jwt_123"),
        ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
        ("bearer=raw_bearer_secret_111", "raw_bearer_secret_111"),
        ("database_credentials=db_user:db_pass_secret", "db_pass_secret"),
        ('password="my secret pass"', "my secret pass"),
        ("postgresql+psycopg://postgres:db_pass_secret@db.host:5432/kulakan", "db_pass_secret"),
    ]
    for raw, secret_fragment in samples:
        sanitized = redact_sensitive_text(raw)
        assert secret_fragment not in sanitized
        assert "[REDACTED]" in sanitized or "***@" in sanitized


@pytest.mark.unit
def test_structured_logger_redacts_nested_extra_dicts_and_lists() -> None:
    token = request_id_ctx.set("corr-nested")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Nested context check",
            args=(),
            exc_info=None,
        )
        record.payload = {
            "password": "leaked-nested-password",
            "password_hash": "leaked-nested-hash",
            "api_key": "leaked-nested-key",
            "service_role": "leaked-service-role",
            "secret_key": "leaked-secret-key",
            "authorization": "Bearer leaked-auth-header",
            "bearer": "leaked-bearer-value",
            "database_credentials": "leaked-db-creds",
            "database_url": "postgresql+psycopg://postgres:leaked-db-url-pw@db.host:5432/kulakan",
            "cors_allow_credentials": True,
            "session_token": "leaked-session-token",
            "items": [
                {"access_token": "leaked-access-token", "refresh_token": "leaked-refresh-token"}
            ],
            "tags": {"MIDTRANS_CLIENT_KEY=SB-Mid-client-secret"},
            "safe_note": "ok MIDTRANS_SERVER_KEY=SB-Mid-secret-1",
        }
        SecretRedactionFilter().filter(record)
        output = StructuredFormatter().format(record)
        parsed = json.loads(output)

        for leaked in (
            "leaked-nested-password",
            "leaked-nested-hash",
            "leaked-nested-key",
            "leaked-service-role",
            "leaked-secret-key",
            "leaked-auth-header",
            "leaked-bearer-value",
            "leaked-db-creds",
            "leaked-db-url-pw",
            "leaked-session-token",
            "leaked-access-token",
            "leaked-refresh-token",
            "SB-Mid-client-secret",
            "SB-Mid-secret-1",
        ):
            assert leaked not in output

        assert parsed["context"]["payload"]["password"] == "[REDACTED]"
        assert parsed["context"]["payload"]["password_hash"] == "[REDACTED]"
        assert parsed["context"]["payload"]["api_key"] == "[REDACTED]"
        assert parsed["context"]["payload"]["service_role"] == "[REDACTED]"
        assert parsed["context"]["payload"]["secret_key"] == "[REDACTED]"
        assert parsed["context"]["payload"]["authorization"] == "[REDACTED]"
        assert parsed["context"]["payload"]["bearer"] == "[REDACTED]"
        assert parsed["context"]["payload"]["database_credentials"] == "[REDACTED]"
        assert "postgres:***@" in parsed["context"]["payload"]["database_url"]
        assert parsed["context"]["payload"]["cors_allow_credentials"] is True
        assert parsed["context"]["payload"]["session_token"] == "[REDACTED]"
        assert parsed["context"]["payload"]["items"][0]["access_token"] == "[REDACTED]"
        assert parsed["context"]["payload"]["items"][0]["refresh_token"] == "[REDACTED]"
    finally:
        request_id_ctx.reset(token)


@pytest.mark.unit
def test_structured_formatter_redacts_non_json_object_fallback() -> None:
    class _SecretReprObject:
        def __str__(self) -> str:
            return "api_key=leaked-fallback-secret-999"

    token = request_id_ctx.set("corr-fallback")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Non-JSON payload test",
            args=(),
            exc_info=None,
        )
        record.custom_obj = _SecretReprObject()
        SecretRedactionFilter().filter(record)
        output = StructuredFormatter().format(record)
        assert "leaked-fallback-secret-999" not in output
        assert "[REDACTED]" in output
    finally:
        request_id_ctx.reset(token)
