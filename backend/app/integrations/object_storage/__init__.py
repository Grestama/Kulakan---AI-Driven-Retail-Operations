"""Private S3-compatible and local object storage adapters for Phase 10 OCR documents."""

from app.integrations.object_storage.base import (
    ObjectStorageProvider,
    StoredObjectMetadata,
    build_private_storage_key,
    compute_sha256,
    validate_storage_key,
)
from app.integrations.object_storage.factory import create_object_storage_provider
from app.integrations.object_storage.local import LocalPrivateObjectStorage
from app.integrations.object_storage.s3 import S3CompatibleObjectStorage

__all__ = [
    "LocalPrivateObjectStorage",
    "ObjectStorageProvider",
    "S3CompatibleObjectStorage",
    "StoredObjectMetadata",
    "build_private_storage_key",
    "compute_sha256",
    "create_object_storage_provider",
    "validate_storage_key",
]
