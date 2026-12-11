"""Midtrans Core API v2 QRIS HTTP client, request builder, and response mapper."""

import base64
import hashlib
import logging
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import httpx

from app.integrations.midtrans.base import (
    GatewayCancelResult,
    GatewayQRISChargeRequest,
    GatewayQRISChargeResult,
    GatewayTransactionStatusResult,
    PaymentProvider,
    parse_midtrans_timestamp,
)
from app.integrations.midtrans.circuit_breaker import MerchantCircuitBreaker
from app.modules.payments.exceptions import (
    InvalidPaymentDataError,
    PaymentProviderError,
    PaymentProviderNotConfiguredError,
    PaymentProviderRateLimitError,
    PaymentProviderRejectedError,
    PaymentProviderTimeoutError,
)
from app.modules.pos.pricing_service import quantize_money

logger = logging.getLogger(__name__)

_MIDTRANS_MAX_IDEMPOTENCY_LEN = 46
_MIDTRANS_MIN_EXPIRY_MINUTES = 15


def normalize_midtrans_idempotency_key(raw: str) -> str:
    """Normalize any idempotency key to Midtrans Core API's max 46-char Idempotency-Key limit."""
    cleaned = raw.strip()
    if len(cleaned) <= _MIDTRANS_MAX_IDEMPOTENCY_LEN:
        return cleaned
    digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:40]
    return f"klk-{digest}"


def _parse_decimal(value: Any, *, field_name: str) -> Decimal:
    if value is None:
        raise PaymentProviderError(f"Midtrans response is missing required field '{field_name}'.")
    try:
        return quantize_money(Decimal(str(value).strip()))
    except (InvalidOperation, ValueError) as exc:
        raise PaymentProviderError(
            f"Midtrans response returned an invalid decimal for '{field_name}'."
        ) from exc


def _extract_qr_code_url(actions: Any) -> str | None:
    """Extract the official generate-qr-code GET action URL from Midtrans Core API response."""
    if not isinstance(actions, list):
        return None
    preferred_names = ("generate-qr-code", "generate-qr-code-v2")
    for preferred in preferred_names:
        for action in actions:
            if not isinstance(action, dict):
                continue
            if str(action.get("name", "")).strip().lower() == preferred:
                url = str(action.get("url", "")).strip()
                if url:
                    return url
    return None


class MidtransRequestBuilder:
    """Constructs strictly validated Midtrans Core API v2 Dynamic QRIS payloads."""

    @staticmethod
    def build_qris_charge_payload(request: GatewayQRISChargeRequest) -> dict[str, Any]:
        """Build POST /v2/charge payload strictly enforcing QRIS & whole-IDR amount rules."""
        currency = request.currency.strip().upper()
        if currency != "IDR":
            raise InvalidPaymentDataError(
                f"Midtrans Dynamic QRIS only supports IDR currency (got '{currency}')."
            )
        amount = quantize_money(request.amount)
        if amount <= Decimal("0.00"):
            raise InvalidPaymentDataError("Payment amount must be greater than zero.")
        if amount != amount.to_integral_value():
            raise InvalidPaymentDataError(
                "Midtrans IDR Dynamic QRIS requires a whole-Rupiah gross_amount without sen."
            )
        gross_int = int(amount)
        order_id = request.gateway_order_id.strip()
        if not order_id or len(order_id) > 50:
            raise InvalidPaymentDataError(
                "Midtrans gateway_order_id must be between 1 and 50 characters."
            )

        payload: dict[str, Any] = {
            "payment_type": "qris",
            "transaction_details": {
                "order_id": order_id,
                "gross_amount": gross_int,
            },
        }

        if request.items:
            item_details: list[dict[str, Any]] = []
            items_total = 0
            for item in request.items:
                unit_price = quantize_money(item.unit_price)
                if unit_price != unit_price.to_integral_value():
                    raise InvalidPaymentDataError(
                        "Midtrans item_details prices must be whole Rupiah integers."
                    )
                price_int = int(unit_price)
                items_total += price_int * item.quantity
                item_details.append(
                    {
                        "id": item.item_id[:50],
                        "price": price_int,
                        "quantity": item.quantity,
                        "name": item.name[:50],
                    }
                )
            if items_total != gross_int:
                raise InvalidPaymentDataError(
                    "Line item totals do not match order gross_amount for Midtrans charge."
                )
            payload["item_details"] = item_details

        if request.acquirer:
            acquirer = request.acquirer.strip()
            if acquirer:
                payload["qris"] = {"acquirer": acquirer}

        if request.expiry_minutes is not None:
            if request.expiry_minutes < _MIDTRANS_MIN_EXPIRY_MINUTES:
                raise InvalidPaymentDataError(
                    f"Midtrans QRIS custom_expiry must be at least {_MIDTRANS_MIN_EXPIRY_MINUTES} "
                    "minutes."
                )
            payload["custom_expiry"] = {
                "expiry_duration": int(request.expiry_minutes),
                "unit": "minute",
            }

        return payload


class MidtransResponseMapper:
    """Maps and validates raw Midtrans Core API v2 JSON responses into typed domain results."""

    @staticmethod
    def _classify_error_status(
        *,
        status_code: str,
        status_message: str | None,
        operation: str,
    ) -> None:
        safe_msg = (status_message or f"Midtrans {operation} failed.").strip()[:300]
        details = {"gateway_status_code": status_code, "gateway_status_message": safe_msg}
        if status_code in {"401", "403"}:
            raise PaymentProviderError(
                "Midtrans authentication failed. Verify Server Key and environment.",
                details={"gateway_status_code": status_code},
            )
        if status_code == "429":
            raise PaymentProviderRateLimitError(
                "Midtrans API rate limit exceeded. Please retry shortly.",
                details=details,
            )
        if status_code.startswith("4"):
            raise PaymentProviderRejectedError(
                f"Midtrans rejected {operation}: {safe_msg}",
                details=details,
            )
        if status_code.startswith("5"):
            raise PaymentProviderError(
                f"Midtrans server error during {operation}.",
                details=details,
            )

    @classmethod
    def parse_charge_response(
        cls,
        *,
        payload: dict[str, Any],
        expected_order_id: str,
    ) -> GatewayQRISChargeResult:
        """Validate and normalize a POST /v2/charge QRIS response."""
        status_code = str(payload.get("status_code") or "").strip()
        status_message = (
            str(payload.get("status_message")).strip()
            if payload.get("status_message") is not None
            else None
        )
        if not status_code:
            raise PaymentProviderError("Midtrans charge response missing status_code.")
        if not status_code.startswith("2"):
            cls._classify_error_status(
                status_code=status_code,
                status_message=status_message,
                operation="charge",
            )

        order_id = str(payload.get("order_id") or "").strip()
        transaction_id = str(payload.get("transaction_id") or "").strip()
        transaction_status = str(payload.get("transaction_status") or "").strip().lower()
        payment_type = str(payload.get("payment_type") or "qris").strip().lower()
        currency = str(payload.get("currency") or "IDR").strip().upper()
        if not order_id or not transaction_id or not transaction_status:
            raise PaymentProviderError(
                "Midtrans charge response is missing required transaction identifiers."
            )
        if order_id != expected_order_id:
            raise PaymentProviderError(
                "Midtrans charge response order_id does not match requested gateway_order_id."
            )

        gross_amount = _parse_decimal(payload.get("gross_amount"), field_name="gross_amount")
        qr_string_raw = payload.get("qr_string")
        qr_string = str(qr_string_raw).strip() if isinstance(qr_string_raw, str) else None
        if qr_string == "":
            qr_string = None
        qr_code_url = _extract_qr_code_url(payload.get("actions"))
        if transaction_status == "pending" and not qr_string and not qr_code_url:
            raise PaymentProviderError(
                "Midtrans QRIS charge response did not include qr_string or generate-qr-code URL."
            )

        acquirer_raw = payload.get("acquirer")
        acquirer = str(acquirer_raw).strip() if acquirer_raw else None
        merchant_raw = payload.get("merchant_id")
        merchant_id = str(merchant_raw).strip() if merchant_raw else None
        fraud_raw = payload.get("fraud_status")
        fraud_status = str(fraud_raw).strip().lower() if fraud_raw else None

        return GatewayQRISChargeResult(
            provider="midtrans",
            gateway_order_id=order_id,
            gateway_transaction_id=transaction_id,
            merchant_id=merchant_id,
            payment_type=payment_type,
            acquirer=acquirer,
            gross_amount=gross_amount,
            currency=currency,
            transaction_status=transaction_status,
            fraud_status=fraud_status,
            status_code=status_code,
            status_message=status_message,
            qr_string=qr_string,
            qr_code_url=qr_code_url,
            expiry_time=parse_midtrans_timestamp(payload.get("expiry_time")),
            transaction_time=parse_midtrans_timestamp(payload.get("transaction_time")),
        )

    @classmethod
    def parse_status_response(
        cls,
        *,
        payload: dict[str, Any],
        requested_order_id: str,
    ) -> GatewayTransactionStatusResult:
        """Validate and normalize a GET /v2/{order_id}/status response."""
        status_code = str(payload.get("status_code") or "").strip()
        status_message = (
            str(payload.get("status_message")).strip()
            if payload.get("status_message") is not None
            else None
        )
        if status_code == "404":
            return GatewayTransactionStatusResult(
                provider="midtrans",
                found=False,
                gateway_order_id=requested_order_id,
                status_code="404",
                status_message=status_message,
            )
        if not status_code:
            raise PaymentProviderError("Midtrans status response missing status_code.")
        if not (status_code.startswith("2") or status_code == "407"):
            # Midtrans returns status_code="407" with transaction_status="expire" on status API.
            cls._classify_error_status(
                status_code=status_code,
                status_message=status_message,
                operation="status inquiry",
            )

        order_id = str(payload.get("order_id") or requested_order_id).strip()
        tx_id_raw = payload.get("transaction_id")
        tx_id = str(tx_id_raw).strip() if tx_id_raw else None
        tx_status_raw = payload.get("transaction_status")
        tx_status = str(tx_status_raw).strip().lower() if tx_status_raw else None
        if not tx_status:
            raise PaymentProviderError("Midtrans status response missing transaction_status.")

        gross_amount = (
            _parse_decimal(payload.get("gross_amount"), field_name="gross_amount")
            if payload.get("gross_amount") is not None
            else None
        )
        currency = (
            str(payload.get("currency")).strip().upper()
            if payload.get("currency") is not None
            else None
        )
        payment_type = (
            str(payload.get("payment_type")).strip().lower()
            if payload.get("payment_type") is not None
            else None
        )
        acquirer = (
            str(payload.get("acquirer")).strip() if payload.get("acquirer") is not None else None
        )
        merchant_id = (
            str(payload.get("merchant_id")).strip()
            if payload.get("merchant_id") is not None
            else None
        )
        fraud_status = (
            str(payload.get("fraud_status")).strip().lower()
            if payload.get("fraud_status") is not None
            else None
        )

        return GatewayTransactionStatusResult(
            provider="midtrans",
            found=True,
            gateway_order_id=order_id,
            gateway_transaction_id=tx_id,
            merchant_id=merchant_id,
            payment_type=payment_type,
            acquirer=acquirer,
            gross_amount=gross_amount,
            currency=currency,
            transaction_status=tx_status,
            fraud_status=fraud_status,
            status_code=status_code,
            status_message=status_message,
            expiry_time=parse_midtrans_timestamp(payload.get("expiry_time")),
            transaction_time=parse_midtrans_timestamp(payload.get("transaction_time")),
            settlement_time=parse_midtrans_timestamp(payload.get("settlement_time")),
        )

    @classmethod
    def parse_cancel_or_expire_response(
        cls,
        *,
        payload: dict[str, Any],
        requested_order_id: str,
        operation: str,
    ) -> GatewayCancelResult:
        """Validate and normalize POST /v2/{order_id}/cancel or /expire responses."""
        status_code = str(payload.get("status_code") or "").strip()
        status_message = (
            str(payload.get("status_message")).strip()
            if payload.get("status_message") is not None
            else None
        )
        if not status_code:
            raise PaymentProviderError(f"Midtrans {operation} response missing status_code.")
        if not (status_code.startswith("2") or status_code == "407"):
            cls._classify_error_status(
                status_code=status_code,
                status_message=status_message,
                operation=operation,
            )

        order_id = str(payload.get("order_id") or requested_order_id).strip()
        tx_id_raw = payload.get("transaction_id")
        tx_id = str(tx_id_raw).strip() if tx_id_raw else None
        tx_status = str(payload.get("transaction_status") or "").strip().lower()
        if not tx_status:
            tx_status = "cancel" if operation == "cancel" else "expire"

        return GatewayCancelResult(
            provider="midtrans",
            gateway_order_id=order_id,
            gateway_transaction_id=tx_id,
            transaction_status=tx_status,
            status_code=status_code,
            status_message=status_message,
        )


class MidtransCoreAPIClient(PaymentProvider):
    """HTTP client talking directly to Midtrans Core API v2 using Server Key Basic Auth."""

    provider_name = "midtrans"

    def __init__(
        self,
        *,
        server_key: str,
        api_base_url: str,
        timeout_seconds: float = 15.0,
        default_notification_url: str | None = None,
        default_acquirer: str | None = None,
        transport: httpx.BaseTransport | None = None,
        circuit_breaker: MerchantCircuitBreaker | None = None,
        circuit_key: str | None = None,
    ) -> None:
        cleaned_key = server_key.strip()
        if not cleaned_key:
            raise PaymentProviderNotConfiguredError("Midtrans Server Key is not configured.")
        self._api_base_url = api_base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._default_notification_url = default_notification_url
        self._default_acquirer = default_acquirer
        self._transport = transport
        self._circuit_breaker = circuit_breaker
        self._circuit_key = circuit_key
        encoded = base64.b64encode(f"{cleaned_key}:".encode()).decode("ascii")
        self._auth_header = f"Basic {encoded}"

    def _build_headers(
        self,
        *,
        notification_url: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": self._auth_header,
        }
        effective_notif = notification_url or self._default_notification_url
        if effective_notif:
            headers["X-Override-Notification"] = effective_notif
        if idempotency_key and idempotency_key.strip():
            headers["Idempotency-Key"] = normalize_midtrans_idempotency_key(idempotency_key)
        return headers

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        notification_url: str | None = None,
        idempotency_key: str | None = None,
        operation: str,
    ) -> tuple[int, dict[str, Any]]:
        if self._circuit_breaker is not None and self._circuit_key:
            self._circuit_breaker.allow_request(self._circuit_key)
        headers = self._build_headers(
            notification_url=notification_url,
            idempotency_key=idempotency_key,
        )
        try:
            with httpx.Client(
                base_url=self._api_base_url,
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = client.request(method, path, headers=headers, json=json_body)
        except httpx.TimeoutException as exc:
            if self._circuit_breaker is not None and self._circuit_key:
                self._circuit_breaker.record_failure(self._circuit_key)
            logger.warning(
                "Midtrans Core API timeout during %s (path=%s)",
                operation,
                path,
            )
            raise PaymentProviderTimeoutError(
                f"Midtrans timed out during {operation}. Status reconciliation is required."
            ) from exc
        except httpx.HTTPError as exc:
            if self._circuit_breaker is not None and self._circuit_key:
                self._circuit_breaker.record_failure(self._circuit_key)
            logger.error(
                "Midtrans Core API transport error during %s (path=%s, error=%s)",
                operation,
                path,
                type(exc).__name__,
            )
            raise PaymentProviderError(
                f"Failed to communicate with Midtrans during {operation}."
            ) from exc

        if response.status_code >= 500:
            if self._circuit_breaker is not None and self._circuit_key:
                self._circuit_breaker.record_failure(self._circuit_key)
        elif self._circuit_breaker is not None and self._circuit_key:
            self._circuit_breaker.record_success(self._circuit_key)

        if response.status_code == 429:
            raise PaymentProviderRateLimitError(
                "Midtrans API rate limit exceeded. Please retry shortly."
            )
        if response.status_code in {401, 403}:
            raise PaymentProviderError(
                "Midtrans authentication failed. Verify Server Key and environment.",
                details={"http_status": response.status_code},
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise PaymentProviderError(
                f"Midtrans returned non-JSON payload during {operation} "
                f"(HTTP {response.status_code})."
            ) from exc

        if not isinstance(data, dict):
            raise PaymentProviderError(
                f"Midtrans returned malformed JSON object during {operation}."
            )

        # Normalize HTTP-level 404/4xx/5xx if body omitted status_code
        if "status_code" not in data:
            data = dict(data)
            data["status_code"] = str(response.status_code)

        return response.status_code, data

    def create_qris_charge(
        self,
        request: GatewayQRISChargeRequest,
    ) -> GatewayQRISChargeResult:
        effective_request = GatewayQRISChargeRequest(
            gateway_order_id=request.gateway_order_id,
            amount=request.amount,
            currency=request.currency,
            acquirer=request.acquirer or self._default_acquirer,
            notification_url=request.notification_url or self._default_notification_url,
            idempotency_key=request.idempotency_key,
            expiry_minutes=request.expiry_minutes,
            items=request.items,
        )
        payload = MidtransRequestBuilder.build_qris_charge_payload(effective_request)
        _, data = self._request_json(
            "POST",
            "/v2/charge",
            json_body=payload,
            notification_url=effective_request.notification_url,
            idempotency_key=effective_request.idempotency_key,
            operation="charge",
        )
        return MidtransResponseMapper.parse_charge_response(
            payload=data,
            expected_order_id=effective_request.gateway_order_id,
        )

    def get_transaction_status(
        self,
        gateway_order_id: str,
    ) -> GatewayTransactionStatusResult:
        safe_id = quote(gateway_order_id.strip(), safe="")
        _, data = self._request_json(
            "GET",
            f"/v2/{safe_id}/status",
            operation="status inquiry",
        )
        return MidtransResponseMapper.parse_status_response(
            payload=data,
            requested_order_id=gateway_order_id.strip(),
        )

    def cancel_transaction(
        self,
        gateway_order_id: str,
    ) -> GatewayCancelResult:
        safe_id = quote(gateway_order_id.strip(), safe="")
        _, data = self._request_json(
            "POST",
            f"/v2/{safe_id}/cancel",
            operation="cancel",
        )
        return MidtransResponseMapper.parse_cancel_or_expire_response(
            payload=data,
            requested_order_id=gateway_order_id.strip(),
            operation="cancel",
        )

    def expire_transaction(
        self,
        gateway_order_id: str,
    ) -> GatewayCancelResult:
        safe_id = quote(gateway_order_id.strip(), safe="")
        _, data = self._request_json(
            "POST",
            f"/v2/{safe_id}/expire",
            operation="expire",
        )
        return MidtransResponseMapper.parse_cancel_or_expire_response(
            payload=data,
            requested_order_id=gateway_order_id.strip(),
            operation="expire",
        )

    def verify_credentials(self) -> tuple[bool, str]:
        """Verify Server Key & environment via lightweight GET /v2/{probe}/status."""
        probe_id = f"KLK-VERIFY-{uuid.uuid4().hex[:16].upper()}"
        try:
            _, data = self._request_json(
                "GET",
                f"/v2/{probe_id}/status",
                operation="credential verification",
            )
        except PaymentProviderError as exc:
            http_status = exc.details.get("http_status")
            if http_status in {401, 403}:
                return False, "Server Key atau environment Midtrans tidak valid (401/403)."
            return False, "Gagal menghubungi server Midtrans saat verifikasi. Coba lagi sesaat."

        status_code = str(data.get("status_code") or "").strip()
        if status_code in {"401", "403"}:
            return False, "Server Key atau environment Midtrans tidak valid."
        if status_code == "404" or status_code.startswith("2"):
            return True, "Kredensial Midtrans terverifikasi (Server Key & environment cocok)."
        return False, (
            f"Respons verifikasi Midtrans tidak terduga (status {status_code or 'unknown'})."
        )
