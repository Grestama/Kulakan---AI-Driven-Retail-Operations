"""Private ObjectStorageProvider abstraction with path-traversal and tenant-prefix guards."""

import hashlib
import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime

from app.modules.ocr.exceptions import InvalidOCRDataError

_SAFE_KEY_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_MIME_BY_EXT = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


def validate_storage_key(storage_key: str) -> str:
    """Strictly validate an internal object storage key preventing path traversal."""
    cleaned = storage_key.strip()
    if not cleaned or cleaned.startswith("/") or "\\" in cleaned or ".." in cleaned:
        raise InvalidOCRDataError("Invalid object storage key.")
    parts = cleaned.split("/")
    if len(parts) < 2 or len(parts) > 8:
        raise InvalidOCRDataError("Object storage key path depth is invalid.")
    for part in parts:
        if not _SAFE_KEY_SEGMENT_RE.fullmatch(part):
            raise InvalidOCRDataError("Object storage key contains disallowed characters.")
    return cleaned


def build_private_storage_key(
    *,
    store_id: uuid.UUID,
    extension: str,
    now: datetime | None = None,
) -> str:
    """Generate a tenant-prefixed opaque internal object key for an uploaded receipt."""
    moment = now or datetime.now(UTC)
    ext = extension.strip().lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if ext not in _MIME_BY_EXT:
        raise InvalidOCRDataError(f"Unsupported image extension '{extension}'.")
    key = f"stores/{store_id}/{moment:%Y}/{moment:%m}/{uuid.uuid4().hex}.{ext}"
    return validate_storage_key(key)


def infer_mime_from_key(storage_key: str) -> str:
    ext = storage_key.rsplit(".", 1)[-1].lower() if "." in storage_key else ""
    return _MIME_BY_EXT.get(ext, "application/octet-stream")


@dataclass(frozen=True)
class StoredObjectMetadata:
    """Metadata confirmed after durably writing a private document object."""

    storage_provider: str
    storage_key: str
    content_type: str
    size_bytes: int
    sha256_checksum: str


class ObjectStorageProvider(ABC):
    """Abstract interface for private store-scoped document storage (S3-compatible or local)."""

    provider_name: str = "s3"

    @abstractmethod
    def put_bytes(
        self,
        *,
        storage_key: str,
        data: bytes,
        content_type: str,
    ) -> StoredObjectMetadata:
        """Persist raw document bytes privately under ``storage_key``."""

    @abstractmethod
    def get_bytes(self, storage_key: str) -> tuple[bytes, str]:
        """Retrieve ``(bytes, content_type)`` for an authorized ``storage_key``."""

    @abstractmethod
    def delete_object(self, storage_key: str) -> None:
        """Delete an object (used only for rollback cleanup on failed upload DB commits)."""

    @abstractmethod
    def exists(self, storage_key: str) -> bool:
        """Return True if ``storage_key`` exists in private storage."""

    def generate_presigned_get_url(
        self,
        storage_key: str,
        *,
        expires_in_seconds: int = 300,
    ) -> str | None:
        """Optional short-lived signed GET URL (None when proxied through authenticated API)."""
        _ = (storage_key, expires_in_seconds)
        return None


def compute_sha256(data: bytes) -> str:
    """Compute lowercase 64-char SHA-256 hex digest of raw document bytes."""
    return hashlib.sha256(data).hexdigest()
