"""Local private filesystem ObjectStorageProvider for development & automated testing."""

import os
import tempfile
from pathlib import Path

from app.integrations.object_storage.base import (
    ObjectStorageProvider,
    StoredObjectMetadata,
    compute_sha256,
    infer_mime_from_key,
    validate_storage_key,
)
from app.modules.ocr.exceptions import OCRStorageError


class LocalPrivateObjectStorage(ObjectStorageProvider):
    """Private filesystem storage (blocked in production) with atomic writes & traversal guards."""

    provider_name = "local"

    def __init__(self, root_dir: Path) -> None:
        self._root = root_dir.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root_dir(self) -> Path:
        return self._root

    def _resolve_target(self, storage_key: str) -> Path:
        safe_key = validate_storage_key(storage_key)
        target = (self._root / safe_key).resolve()
        if not target.is_relative_to(self._root):
            raise OCRStorageError("Resolved storage path escaped private root boundary.")
        return target

    def put_bytes(
        self,
        *,
        storage_key: str,
        data: bytes,
        content_type: str,
    ) -> StoredObjectMetadata:
        target = self._resolve_target(storage_key)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp-ocr-")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                os.replace(tmp_path, target)
            except Exception:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
                raise
        except OSError as exc:
            raise OCRStorageError("Failed to persist document into private local storage.") from exc

        return StoredObjectMetadata(
            storage_provider=self.provider_name,
            storage_key=validate_storage_key(storage_key),
            content_type=content_type,
            size_bytes=len(data),
            sha256_checksum=compute_sha256(data),
        )

    def get_bytes(self, storage_key: str) -> tuple[bytes, str]:
        target = self._resolve_target(storage_key)
        if not target.is_file():
            raise OCRStorageError("Stored receipt image object was not found.")
        try:
            return target.read_bytes(), infer_mime_from_key(storage_key)
        except OSError as exc:
            raise OCRStorageError("Failed to read receipt image from private storage.") from exc

    def delete_object(self, storage_key: str) -> None:
        target = self._resolve_target(storage_key)
        try:
            if target.is_file():
                target.unlink()
        except OSError as exc:
            raise OCRStorageError("Failed to remove object from private local storage.") from exc

    def exists(self, storage_key: str) -> bool:
        return self._resolve_target(storage_key).is_file()
