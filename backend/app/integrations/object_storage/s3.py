"""Private S3-compatible ObjectStorageProvider using AWS SigV4 over HTTPX."""

import hashlib
import hmac
import logging
from datetime import UTC, datetime
from urllib.parse import quote, urlencode, urlsplit

import httpx

from app.integrations.object_storage.base import (
    ObjectStorageProvider,
    StoredObjectMetadata,
    compute_sha256,
    infer_mime_from_key,
    validate_storage_key,
)
from app.modules.ocr.exceptions import OCRStorageError

logger = logging.getLogger(__name__)


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _derive_signing_key(
    secret_key: str, date_stamp: str, region: str, service: str = "s3"
) -> bytes:
    k_date = _hmac_sha256(f"AWS4{secret_key}".encode(), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    return _hmac_sha256(k_service, "aws4_request")


class S3CompatibleObjectStorage(ObjectStorageProvider):
    """Private S3-compatible client (AWS S3, Supabase Storage S3, MinIO, R2) via SigV4."""

    provider_name = "s3"

    def __init__(
        self,
        *,
        endpoint_url: str,
        region: str,
        bucket_name: str,
        access_key_id: str,
        secret_access_key: str,
        use_path_style: bool = True,
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._endpoint_url = endpoint_url.rstrip("/")
        self._region = region.strip()
        self._bucket_name = bucket_name.strip()
        self._access_key_id = access_key_id.strip()
        self._secret_access_key = secret_access_key.strip()
        self._use_path_style = use_path_style
        self._timeout = timeout_seconds
        self._transport = transport

    def _build_url_and_canonical_uri(self, storage_key: str) -> tuple[str, str, str]:
        safe_key = validate_storage_key(storage_key)
        encoded_key = "/".join(quote(segment, safe="") for segment in safe_key.split("/"))
        parsed = urlsplit(self._endpoint_url)
        base_path = parsed.path.rstrip("/")
        if self._use_path_style:
            host = parsed.netloc
            canonical_uri = f"{base_path}/{quote(self._bucket_name, safe='')}/{encoded_key}"
            url = f"{parsed.scheme}://{host}{canonical_uri}"
        else:
            host = f"{self._bucket_name}.{parsed.netloc}"
            canonical_uri = f"{base_path}/{encoded_key}"
            url = f"{parsed.scheme}://{host}{canonical_uri}"
        return url, host, canonical_uri

    def _sign_headers(
        self,
        *,
        method: str,
        host: str,
        canonical_uri: str,
        payload_hash: str,
        content_type: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, str]:
        moment = now or datetime.now(UTC)
        amz_date = moment.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = moment.strftime("%Y%m%d")

        headers: dict[str, str] = {
            "host": host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if content_type:
            headers["content-type"] = content_type

        sorted_keys = sorted(headers.keys())
        canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted_keys)
        signed_headers = ";".join(sorted_keys)
        canonical_request = "\n".join(
            [method, canonical_uri, "", canonical_headers, signed_headers, payload_hash]
        )
        credential_scope = f"{date_stamp}/{self._region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signing_key = _derive_signing_key(self._secret_access_key, date_stamp, self._region)
        signature = hmac.new(
            signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()

        out_headers = {
            "X-Amz-Content-Sha256": payload_hash,
            "X-Amz-Date": amz_date,
            "Authorization": (
                f"AWS4-HMAC-SHA256 Credential={self._access_key_id}/{credential_scope}, "
                f"SignedHeaders={signed_headers}, Signature={signature}"
            ),
        }
        if content_type:
            out_headers["Content-Type"] = content_type
        return out_headers

    def put_bytes(
        self,
        *,
        storage_key: str,
        data: bytes,
        content_type: str,
    ) -> StoredObjectMetadata:
        url, host, canonical_uri = self._build_url_and_canonical_uri(storage_key)
        payload_hash = compute_sha256(data)
        headers = self._sign_headers(
            method="PUT",
            host=host,
            canonical_uri=canonical_uri,
            payload_hash=payload_hash,
            content_type=content_type,
        )
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.put(url, content=data, headers=headers)
        except httpx.HTTPError as exc:
            logger.error("S3 private PUT failed (error=%s)", type(exc).__name__)
            raise OCRStorageError(
                "Failed to upload receipt image to private object storage."
            ) from exc

        if resp.status_code not in {200, 201, 204}:
            raise OCRStorageError(
                f"Private object storage rejected upload (HTTP {resp.status_code})."
            )
        return StoredObjectMetadata(
            storage_provider=self.provider_name,
            storage_key=validate_storage_key(storage_key),
            content_type=content_type,
            size_bytes=len(data),
            sha256_checksum=payload_hash,
        )

    def get_bytes(self, storage_key: str) -> tuple[bytes, str]:
        url, host, canonical_uri = self._build_url_and_canonical_uri(storage_key)
        empty_hash = hashlib.sha256(b"").hexdigest()
        headers = self._sign_headers(
            method="GET",
            host=host,
            canonical_uri=canonical_uri,
            payload_hash=empty_hash,
        )
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            logger.error("S3 private GET failed (error=%s)", type(exc).__name__)
            raise OCRStorageError(
                "Failed to retrieve receipt from private object storage."
            ) from exc

        if resp.status_code != 200:
            raise OCRStorageError(
                f"Stored receipt object unavailable in private storage (HTTP {resp.status_code})."
            )
        ct = resp.headers.get("content-type") or infer_mime_from_key(storage_key)
        return resp.content, ct

    def delete_object(self, storage_key: str) -> None:
        url, host, canonical_uri = self._build_url_and_canonical_uri(storage_key)
        empty_hash = hashlib.sha256(b"").hexdigest()
        headers = self._sign_headers(
            method="DELETE",
            host=host,
            canonical_uri=canonical_uri,
            payload_hash=empty_hash,
        )
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.delete(url, headers=headers)
        except httpx.HTTPError as exc:
            raise OCRStorageError("Failed to delete object from private storage.") from exc
        if resp.status_code not in {200, 202, 204, 404}:
            raise OCRStorageError(
                f"Private storage failed to delete object (HTTP {resp.status_code})."
            )

    def exists(self, storage_key: str) -> bool:
        url, host, canonical_uri = self._build_url_and_canonical_uri(storage_key)
        empty_hash = hashlib.sha256(b"").hexdigest()
        headers = self._sign_headers(
            method="HEAD",
            host=host,
            canonical_uri=canonical_uri,
            payload_hash=empty_hash,
        )
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.head(url, headers=headers)
        except httpx.HTTPError:
            return False
        return resp.status_code == 200

    def generate_presigned_get_url(
        self,
        storage_key: str,
        *,
        expires_in_seconds: int = 300,
        now: datetime | None = None,
    ) -> str:
        """Generate a short-lived private AWS SigV4 presigned GET URL."""
        url, host, canonical_uri = self._build_url_and_canonical_uri(storage_key)
        moment = now or datetime.now(UTC)
        amz_date = moment.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = moment.strftime("%Y%m%d")
        credential_scope = f"{date_stamp}/{self._region}/s3/aws4_request"
        query_params = [
            ("X-Amz-Algorithm", "AWS4-HMAC-SHA256"),
            ("X-Amz-Credential", f"{self._access_key_id}/{credential_scope}"),
            ("X-Amz-Date", amz_date),
            ("X-Amz-Expires", str(expires_in_seconds)),
            ("X-Amz-SignedHeaders", "host"),
        ]
        canonical_query = urlencode(sorted(query_params), quote_via=quote)
        canonical_headers = f"host:{host}\n"
        canonical_request = "\n".join(
            ["GET", canonical_uri, canonical_query, canonical_headers, "host", "UNSIGNED-PAYLOAD"]
        )
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signing_key = _derive_signing_key(self._secret_access_key, date_stamp, self._region)
        signature = hmac.new(
            signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return f"{url}?{canonical_query}&X-Amz-Signature={signature}"
