"""Utilities for redacting secrets and credentials from URLs and log data."""

import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

_URL_CREDS_PATTERN = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:/\s@]+):([^@/\s]+)@")
_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_BASIC_AUTH_PATTERN = re.compile(r"(Basic\s+)[A-Za-z0-9+/]+=*", re.IGNORECASE)
_SECRET_KV_PATTERN = re.compile(
    r"(?i)(?<![A-Za-z0-9_-])("
    r"[A-Za-z0-9_.-]*(?:"
    r"password|passwd|pwd|secret|api_?key|"
    r"service_role|server_key|client_key|access_key|private_key|"
    r"token|authorization|cookie|bearer|database_credentials|db_credentials"
    r")[A-Za-z0-9_.-]*"
    r")(\s*[:=]\s*)(?!Bearer\s|Basic\s)(?:\"[^\"]*\"|'[^']*'|[^'\",\s;]+)"
)
_SENSITIVE_KEY_NAME_PATTERN = re.compile(
    r"(?i)(?:"
    r"password|passwd|pwd|secret|api_?key|"
    r"service_role|server_key|client_key|access_key|private_key|"
    r"token|authorization|cookie|bearer|jwt|database_url|database_credentials|db_credentials|dsn"
    r")"
)


def is_sensitive_key(key: str) -> bool:
    """Return True when a structured log field name may hold secret material."""
    return bool(_SENSITIVE_KEY_NAME_PATTERN.search(key))


def redact_database_url(url: str) -> str:
    """Mask any password present in a database connection URI."""
    if not url:
        return url

    try:
        parsed = urlsplit(url)
        if parsed.password is not None:
            username = parsed.username or ""
            hostname = parsed.hostname or ""
            if ":" in hostname and not hostname.startswith("["):
                hostname = f"[{hostname}]"
            port_part = f":{parsed.port}" if parsed.port is not None else ""
            netloc = f"{username}:***@{hostname}{port_part}"
            return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
    except ValueError:
        pass

    return _URL_CREDS_PATTERN.sub(r"\1:***@", url)


def redact_sensitive_text(text: str) -> str:
    """Redact credential URIs, auth headers, and secret key-value pairs from text."""
    if not text:
        return text

    sanitized = _URL_CREDS_PATTERN.sub(r"\1:***@", text)
    sanitized = _BEARER_PATTERN.sub(r"\1[REDACTED]", sanitized)
    sanitized = _BASIC_AUTH_PATTERN.sub(r"\1[REDACTED]", sanitized)
    sanitized = _SECRET_KV_PATTERN.sub(r"\1\2[REDACTED]", sanitized)
    return sanitized


def sanitize_log_value(value: Any, *, key: str | None = None) -> Any:
    """Recursively sanitize structured log values, redacting sensitive keys and strings."""
    if key is not None and is_sensitive_key(key):
        if isinstance(value, str) and key.lower().endswith(("database_url", "dsn")):
            return redact_database_url(value)
        return "[REDACTED]"

    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        return {k: sanitize_log_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize_log_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(sanitize_log_value(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return [sanitize_log_value(item) for item in value]
    return value
