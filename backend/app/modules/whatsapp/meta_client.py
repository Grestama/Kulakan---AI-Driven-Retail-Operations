"""Meta WhatsApp Cloud API signature verifier, payload extractor, and outbound sender."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config.settings import Settings


@dataclass(frozen=True, slots=True)
class MetaInboundTextMessage:
    """Normalized text message extracted from a verified Meta Cloud API webhook."""

    provider_message_id: str
    sender_raw: str
    text_body: str
    phone_number_id: str | None = None


@dataclass(frozen=True, slots=True)
class MetaInboundImageMessage:
    """Normalized image message (receipt photo) extracted from a verified Meta Cloud webhook."""

    provider_message_id: str
    sender_raw: str
    media_id: str
    mime_type: str | None = None
    sha256: str | None = None
    caption: str | None = None
    phone_number_id: str | None = None


@dataclass(frozen=True, slots=True)
class MetaInboundUnsupportedMedia:
    """Normalized non-image media attachment rejected politely by the receipt intake channel."""

    provider_message_id: str
    sender_raw: str
    message_type: str
    mime_type: str | None = None
    filename: str | None = None
    phone_number_id: str | None = None


@dataclass(frozen=True, slots=True)
class MetaDeliveryStatusUpdate:
    """Normalized outbound delivery status extracted from Meta webhook statuses[]."""

    wamid: str
    status: str
    recipient_raw: str | None = None
    failure_reason: str | None = None


def verify_meta_webhook_signature(
    raw_body: bytes,
    signature_header: str | None,
    app_secret: str | None,
) -> bool:
    """Verify `X-Hub-Signature-256: sha256=<hex>` strictly over raw HTTP request bytes."""
    if not app_secret or not app_secret.strip() or not signature_header:
        return False
    prefix = "sha256="
    cleaned = signature_header.strip()
    if not cleaned.startswith(prefix):
        return False
    provided_sig = cleaned[len(prefix) :].lower()
    expected_sig = hmac.new(
        app_secret.strip().encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected_sig, provided_sig)


def extract_inbound_meta_messages(payload: dict[str, Any]) -> list[MetaInboundTextMessage]:
    """Extract inbound text messages from a Meta Cloud API webhook JSON envelope."""
    extracted: list[MetaInboundTextMessage] = []
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return extracted
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        changes = entry.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata")
            phone_number_id = (
                metadata.get("phone_number_id") if isinstance(metadata, dict) else None
            )
            messages = value.get("messages")
            if not isinstance(messages, list):
                continue
            for msg in messages:
                if not isinstance(msg, dict):
                    continue
                if msg.get("type") != "text":
                    continue
                text_obj = msg.get("text")
                body = text_obj.get("body") if isinstance(text_obj, dict) else None
                sender = msg.get("from")
                msg_id = msg.get("id")
                if (
                    isinstance(msg_id, str)
                    and msg_id.strip()
                    and isinstance(sender, str)
                    and sender.strip()
                    and isinstance(body, str)
                    and body.strip()
                ):
                    extracted.append(
                        MetaInboundTextMessage(
                            provider_message_id=msg_id.strip(),
                            sender_raw=sender.strip(),
                            text_body=body.strip(),
                            phone_number_id=phone_number_id,
                        )
                    )
    return extracted


def extract_inbound_meta_images(payload: dict[str, Any]) -> list[MetaInboundImageMessage]:
    """Extract inbound image messages (or image documents) from a Meta Cloud webhook envelope."""
    extracted: list[MetaInboundImageMessage] = []
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return extracted
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata")
            phone_number_id = (
                metadata.get("phone_number_id") if isinstance(metadata, dict) else None
            )
            for msg in value.get("messages") or []:
                if not isinstance(msg, dict):
                    continue
                msg_type = msg.get("type")
                sender = msg.get("from")
                msg_id = msg.get("id")
                if not (
                    isinstance(msg_id, str)
                    and msg_id.strip()
                    and isinstance(sender, str)
                    and sender.strip()
                ):
                    continue
                if msg_type == "image":
                    img_obj = msg.get("image")
                    if not isinstance(img_obj, dict):
                        continue
                    media_id = img_obj.get("id")
                    if isinstance(media_id, str) and media_id.strip():
                        extracted.append(
                            MetaInboundImageMessage(
                                provider_message_id=msg_id.strip(),
                                sender_raw=sender.strip(),
                                media_id=media_id.strip(),
                                mime_type=(
                                    str(img_obj.get("mime_type")).strip().lower()
                                    if img_obj.get("mime_type")
                                    else None
                                ),
                                sha256=(
                                    str(img_obj.get("sha256")).strip()
                                    if img_obj.get("sha256")
                                    else None
                                ),
                                caption=(
                                    str(img_obj.get("caption")).strip()
                                    if img_obj.get("caption")
                                    else None
                                ),
                                phone_number_id=phone_number_id,
                            )
                        )
    return extracted


def extract_inbound_meta_unsupported_media(
    payload: dict[str, Any],
) -> list[MetaInboundUnsupportedMedia]:
    """Extract non-image media attachments (video/audio/document/sticker) for polite rejection."""
    extracted: list[MetaInboundUnsupportedMedia] = []
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return extracted
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata")
            phone_number_id = (
                metadata.get("phone_number_id") if isinstance(metadata, dict) else None
            )
            for msg in value.get("messages") or []:
                if not isinstance(msg, dict):
                    continue
                msg_type = msg.get("type")
                if msg_type not in {"document", "video", "audio", "sticker"}:
                    continue
                sender = msg.get("from")
                msg_id = msg.get("id")
                if not (
                    isinstance(msg_id, str)
                    and msg_id.strip()
                    and isinstance(sender, str)
                    and sender.strip()
                ):
                    continue
                media_obj = msg.get(msg_type)
                mime = (
                    str(media_obj.get("mime_type")).strip().lower()
                    if isinstance(media_obj, dict) and media_obj.get("mime_type")
                    else None
                )
                filename = (
                    str(media_obj.get("filename")).strip()
                    if isinstance(media_obj, dict) and media_obj.get("filename")
                    else None
                )
                extracted.append(
                    MetaInboundUnsupportedMedia(
                        provider_message_id=msg_id.strip(),
                        sender_raw=sender.strip(),
                        message_type=msg_type,
                        mime_type=mime,
                        filename=filename,
                        phone_number_id=phone_number_id,
                    )
                )
    return extracted


def download_whatsapp_cloud_media(
    settings: Settings,
    *,
    media_id: str,
    http_get: Callable[[str, dict[str, str], float], httpx.Response] | None = None,
) -> tuple[bytes | None, str | None, str]:
    """Official Meta Cloud API 2-step media download (GET /{media_id} -> GET media url)."""
    if settings.whatsapp_mode != "production" or not settings.is_whatsapp_cloud_configured:
        return None, None, "whatsapp_cloud_not_configured"

    assert settings.whatsapp_access_token is not None
    token = settings.whatsapp_access_token.get_secret_value()
    headers = {"Authorization": f"Bearer {token}"}
    meta_url = f"{settings.whatsapp_cloud_api_base_url.rstrip('/')}/{media_id}"

    try:
        meta_resp = (
            http_get(meta_url, headers, settings.whatsapp_request_timeout_seconds)
            if http_get is not None
            else httpx.get(
                meta_url,
                headers=headers,
                timeout=settings.whatsapp_request_timeout_seconds,
            )
        )
        if not (200 <= meta_resp.status_code < 300):
            return None, None, f"meta_media_lookup_http_{meta_resp.status_code}"
        meta_json = meta_resp.json()
        download_url = meta_json.get("url") if isinstance(meta_json, dict) else None
        detected_mime = (
            str(meta_json.get("mime_type")).strip().lower()
            if isinstance(meta_json, dict) and meta_json.get("mime_type")
            else None
        )
        if not isinstance(download_url, str) or not download_url.startswith("https://"):
            return None, detected_mime, "meta_media_url_missing_or_insecure"

        bin_resp = (
            http_get(download_url, headers, settings.whatsapp_request_timeout_seconds)
            if http_get is not None
            else httpx.get(
                download_url,
                headers=headers,
                timeout=settings.whatsapp_request_timeout_seconds,
            )
        )
        if not (200 <= bin_resp.status_code < 300):
            return None, detected_mime, f"meta_media_download_http_{bin_resp.status_code}"
        if not bin_resp.content:
            return None, detected_mime, "meta_media_empty_payload"
        return bin_resp.content, detected_mime, "ok"
    except (httpx.HTTPError, ValueError):
        return None, None, "meta_media_network_error"


def send_whatsapp_cloud_text_with_id(
    settings: Settings,
    *,
    to_phone_e164: str,
    body_text: str,
    http_post: Callable[[str, dict[str, Any], dict[str, str], float], httpx.Response] | None = None,
) -> tuple[bool, str, str | None]:
    """Send a Meta Cloud API text reply and return `(ok, status_reason, reply_wamid)`."""
    if settings.whatsapp_mode != "production" or not settings.is_whatsapp_cloud_configured:
        return False, "skipped_non_production_or_unconfigured", None

    assert settings.whatsapp_phone_number_id is not None
    assert settings.whatsapp_access_token is not None

    url = (
        f"{settings.whatsapp_cloud_api_base_url.rstrip('/')}/"
        f"{settings.whatsapp_phone_number_id}/messages"
    )
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_phone_e164.lstrip("+"),
        "type": "text",
        "text": {"preview_url": False, "body": body_text},
    }
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_access_token.get_secret_value()}",
        "Content-Type": "application/json",
    }
    try:
        resp = (
            http_post(url, payload, headers, settings.whatsapp_request_timeout_seconds)
            if http_post is not None
            else httpx.post(
                url,
                json=payload,
                headers=headers,
                timeout=settings.whatsapp_request_timeout_seconds,
            )
        )
        if 200 <= resp.status_code < 300:
            wamid: str | None = None
            try:
                body = resp.json()
                msgs = body.get("messages") if isinstance(body, dict) else None
                if isinstance(msgs, list) and msgs and isinstance(msgs[0], dict):
                    raw_id = msgs[0].get("id")
                    if isinstance(raw_id, str):
                        wamid = raw_id
            except ValueError:
                pass
            return True, "sent_meta_cloud", wamid
        return False, f"meta_http_{resp.status_code}", None
    except httpx.HTTPError:
        return False, "meta_network_error", None


def extract_meta_status_updates(payload: dict[str, Any]) -> list[MetaDeliveryStatusUpdate]:
    """Extract delivery status updates (`sent`/`delivered`/`read`/`failed`) from Meta webhooks."""
    updates: list[MetaDeliveryStatusUpdate] = []
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return updates
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        changes = entry.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            statuses = value.get("statuses")
            if not isinstance(statuses, list):
                continue
            for st in statuses:
                if not isinstance(st, dict):
                    continue
                wamid = st.get("id")
                status_val = st.get("status")
                if not (
                    isinstance(wamid, str)
                    and wamid.strip()
                    and isinstance(status_val, str)
                    and status_val.strip()
                ):
                    continue
                failure_reason: str | None = None
                errors = st.get("errors")
                if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                    err = errors[0]
                    title = err.get("title") or err.get("message") or "Meta delivery error"
                    code = err.get("code")
                    failure_reason = f"[{code}] {title}" if code is not None else str(title)
                updates.append(
                    MetaDeliveryStatusUpdate(
                        wamid=wamid.strip(),
                        status=status_val.strip().lower(),
                        recipient_raw=str(st.get("recipient_id")).strip()
                        if st.get("recipient_id") is not None
                        else None,
                        failure_reason=failure_reason,
                    )
                )
    return updates


def send_whatsapp_cloud_text(
    settings: Settings,
    *,
    to_phone_e164: str,
    body_text: str,
    http_post: Callable[[str, dict[str, Any], dict[str, str], float], httpx.Response] | None = None,
) -> tuple[bool, str]:
    """Send a reply via Meta WhatsApp Cloud API when in configured production mode."""
    if settings.whatsapp_mode != "production" or not settings.is_whatsapp_cloud_configured:
        return False, "skipped_non_production_or_unconfigured"

    assert settings.whatsapp_phone_number_id is not None
    assert settings.whatsapp_access_token is not None

    url = (
        f"{settings.whatsapp_cloud_api_base_url.rstrip('/')}/"
        f"{settings.whatsapp_phone_number_id}/messages"
    )
    recipient_digits = to_phone_e164.lstrip("+")
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": recipient_digits,
        "type": "text",
        "text": {"preview_url": False, "body": body_text},
    }
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_access_token.get_secret_value()}",
        "Content-Type": "application/json",
    }

    try:
        if http_post is not None:
            resp = http_post(url, payload, headers, settings.whatsapp_request_timeout_seconds)
        else:
            resp = httpx.post(
                url,
                json=payload,
                headers=headers,
                timeout=settings.whatsapp_request_timeout_seconds,
            )
        if 200 <= resp.status_code < 300:
            return True, "sent_meta_cloud"
        return False, f"meta_http_{resp.status_code}"
    except httpx.HTTPError:
        return False, "meta_network_error"


def send_whatsapp_cloud_template(
    settings: Settings,
    *,
    to_phone_e164: str,
    template_name: str,
    language_code: str = "id",
    body_parameters: list[str] | None = None,
    http_post: Callable[[str, dict[str, Any], dict[str, str], float], httpx.Response] | None = None,
) -> tuple[bool, str, str | None]:
    """Send an approved Meta WhatsApp Cloud API utility/auth template message."""
    if settings.whatsapp_mode != "production" or not settings.is_whatsapp_cloud_configured:
        return False, "skipped_non_production_or_unconfigured", None

    assert settings.whatsapp_phone_number_id is not None
    assert settings.whatsapp_access_token is not None

    url = (
        f"{settings.whatsapp_cloud_api_base_url.rstrip('/')}/"
        f"{settings.whatsapp_phone_number_id}/messages"
    )
    template_obj: dict[str, Any] = {
        "name": template_name,
        "language": {"code": language_code},
    }
    if body_parameters:
        template_obj["components"] = [
            {
                "type": "body",
                "parameters": [{"type": "text", "text": p} for p in body_parameters],
            }
        ]
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_phone_e164.lstrip("+"),
        "type": "template",
        "template": template_obj,
    }
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_access_token.get_secret_value()}",
        "Content-Type": "application/json",
    }
    try:
        resp = (
            http_post(url, payload, headers, settings.whatsapp_request_timeout_seconds)
            if http_post is not None
            else httpx.post(
                url,
                json=payload,
                headers=headers,
                timeout=settings.whatsapp_request_timeout_seconds,
            )
        )
        if 200 <= resp.status_code < 300:
            wamid: str | None = None
            try:
                body = resp.json()
                msgs = body.get("messages") if isinstance(body, dict) else None
                if isinstance(msgs, list) and msgs and isinstance(msgs[0], dict):
                    raw_id = msgs[0].get("id")
                    if isinstance(raw_id, str):
                        wamid = raw_id
            except ValueError:
                pass
            return True, "sent_meta_cloud_template", wamid
        return False, f"meta_http_{resp.status_code}", None
    except httpx.HTTPError:
        return False, "meta_network_error", None
