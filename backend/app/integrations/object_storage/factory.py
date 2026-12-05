"""Factory constructing the configured private ObjectStorageProvider cleanly."""

import tempfile
from pathlib import Path

import httpx

from app.core.config.settings import Settings
from app.integrations.object_storage.base import ObjectStorageProvider
from app.integrations.object_storage.local import LocalPrivateObjectStorage
from app.integrations.object_storage.s3 import S3CompatibleObjectStorage
from app.modules.ocr.exceptions import OCRStorageError

_PLACEHOLDER_MARKERS = ("replace-with", "your-", "changeme", "placeholder", "dummy")


def _is_placeholder(val: str | None) -> bool:
    if not val:
        return True
    lower = val.strip().lower()
    return not lower or any(m in lower for m in _PLACEHOLDER_MARKERS)


def create_object_storage_provider(
    settings: Settings,
    *,
    transport: httpx.BaseTransport | None = None,
) -> ObjectStorageProvider:
    """Create the configured private ObjectStorageProvider, failing closed when misconfigured."""
    if settings.storage_provider == "local":
        if settings.is_production:
            raise OCRStorageError("Local filesystem object storage is forbidden in production.")
        root = (
            Path(settings.storage_local_root)
            if settings.storage_local_root
            else Path(tempfile.gettempdir()) / "kulakan_ocr_private_storage"
        )
        return LocalPrivateObjectStorage(root)

    access_key = (
        settings.storage_access_key_id.get_secret_value().strip()
        if settings.storage_access_key_id
        else None
    )
    secret_key = (
        settings.storage_secret_access_key.get_secret_value().strip()
        if settings.storage_secret_access_key
        else None
    )
    if (
        _is_placeholder(settings.storage_endpoint_url)
        or _is_placeholder(settings.storage_bucket_name)
        or _is_placeholder(access_key)
        or _is_placeholder(secret_key)
    ):
        raise OCRStorageError(
            "Private S3-compatible object storage is not configured "
            "(STORAGE_ENDPOINT_URL, STORAGE_BUCKET_NAME, and credentials are required)."
        )

    assert settings.storage_endpoint_url is not None
    assert settings.storage_bucket_name is not None
    assert access_key is not None and secret_key is not None
    return S3CompatibleObjectStorage(
        endpoint_url=settings.storage_endpoint_url,
        region=settings.storage_region,
        bucket_name=settings.storage_bucket_name,
        access_key_id=access_key,
        secret_access_key=secret_key,
        use_path_style=settings.storage_use_path_style,
        transport=transport,
    )
