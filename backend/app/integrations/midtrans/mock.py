"""Deterministic MockPaymentProvider for local testing (strictly blocked in production)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.integrations.midtrans.base import (
    GatewayCancelResult,
    GatewayQRISChargeRequest,
    GatewayQRISChargeResult,
    GatewayTransactionStatusResult,
    PaymentProvider,
)
from app.modules.payments.exceptions import PaymentProviderRejectedError
from app.modules.pos.pricing_service import quantize_money


class MockPaymentProvider(PaymentProvider):
    """In-memory deterministic Midtrans QRIS simulator for non-production development & tests."""

    provider_name = "mock"

    def __init__(
        self,
        *,
        merchant_id: str = "G000000000",
        simulate_expiry_minutes: int | None = 15,
    ) -> None:
        self._merchant_id = merchant_id
        self._simulate_expiry_minutes = simulate_expiry_minutes
        self._transactions: dict[str, dict[str, object]] = {}

    def seed_transaction_status(
        self,
        gateway_order_id: str,
        *,
        transaction_status: str,
        fraud_status: str = "accept",
        settlement_time: datetime | None = None,
    ) -> None:
        """Update an in-memory simulated transaction status for deterministic testing."""
        record = self._transactions.get(gateway_order_id)
        if record is None:
            return
        record["transaction_status"] = transaction_status
        record["fraud_status"] = fraud_status
        if settlement_time is not None:
            record["settlement_time"] = settlement_time
        elif transaction_status == "settlement":
            record["settlement_time"] = datetime.now(UTC)

    def create_qris_charge(
        self,
        request: GatewayQRISChargeRequest,
    ) -> GatewayQRISChargeResult:
        now = datetime.now(UTC)
        tx_id = f"mock-tx-{uuid.uuid4().hex[:12]}"
        amount = quantize_money(request.amount)
        expiry_mins = request.expiry_minutes or self._simulate_expiry_minutes
        expiry = now + timedelta(minutes=expiry_mins) if expiry_mins is not None else None
        qr_string = (
            f"00020101021226590016ID.CO.KULAKAN.MOCK0215{request.gateway_order_id}"
            f"5303360540{int(amount)}5802ID5907KULAKAN6304ABCD"
        )
        qr_url = f"https://api.sandbox.midtrans.com/v2/qris/{tx_id}/qr-code"
        self._transactions[request.gateway_order_id] = {
            "transaction_id": tx_id,
            "merchant_id": self._merchant_id,
            "gross_amount": amount,
            "currency": request.currency.upper(),
            "acquirer": request.acquirer or "gopay",
            "transaction_status": "pending",
            "fraud_status": "accept",
            "expiry_time": expiry,
            "transaction_time": now,
            "settlement_time": None,
        }
        return GatewayQRISChargeResult(
            provider=self.provider_name,
            gateway_order_id=request.gateway_order_id,
            gateway_transaction_id=tx_id,
            merchant_id=self._merchant_id,
            payment_type="qris",
            acquirer=request.acquirer or "gopay",
            gross_amount=amount,
            currency=request.currency.upper(),
            transaction_status="pending",
            fraud_status="accept",
            status_code="201",
            status_message="QRIS transaction is created (mock)",
            qr_string=qr_string,
            qr_code_url=qr_url,
            expiry_time=expiry,
            transaction_time=now,
        )

    def get_transaction_status(
        self,
        gateway_order_id: str,
    ) -> GatewayTransactionStatusResult:
        record = self._transactions.get(gateway_order_id)
        if record is None:
            return GatewayTransactionStatusResult(
                provider=self.provider_name,
                found=False,
                gateway_order_id=gateway_order_id,
                status_code="404",
                status_message="Transaction doesn't exist.",
            )
        tx_status = str(record["transaction_status"])
        status_code = "200" if tx_status == "settlement" else "201"
        if tx_status == "expire":
            status_code = "407"
        return GatewayTransactionStatusResult(
            provider=self.provider_name,
            found=True,
            gateway_order_id=gateway_order_id,
            gateway_transaction_id=str(record["transaction_id"]),
            merchant_id=str(record["merchant_id"]),
            payment_type="qris",
            acquirer=str(record["acquirer"]),
            gross_amount=Decimal(str(record["gross_amount"])),
            currency=str(record["currency"]),
            transaction_status=tx_status,
            fraud_status=str(record["fraud_status"]),
            status_code=status_code,
            status_message=f"Mock status: {tx_status}",
            expiry_time=record["expiry_time"]
            if isinstance(record["expiry_time"], datetime)
            else None,
            transaction_time=record["transaction_time"]
            if isinstance(record["transaction_time"], datetime)
            else None,
            settlement_time=record["settlement_time"]
            if isinstance(record["settlement_time"], datetime)
            else None,
        )

    def cancel_transaction(
        self,
        gateway_order_id: str,
    ) -> GatewayCancelResult:
        record = self._transactions.get(gateway_order_id)
        if record is None:
            raise PaymentProviderRejectedError(
                "Transaction not found in mock gateway.",
                details={"gateway_status_code": "404"},
            )
        if record["transaction_status"] == "settlement":
            raise PaymentProviderRejectedError(
                "Merchant cannot modify status of the settled transaction.",
                details={"gateway_status_code": "412"},
            )
        record["transaction_status"] = "cancel"
        return GatewayCancelResult(
            provider=self.provider_name,
            gateway_order_id=gateway_order_id,
            gateway_transaction_id=str(record["transaction_id"]),
            transaction_status="cancel",
            status_code="200",
            status_message="Transaction is cancelled (mock)",
        )

    def expire_transaction(
        self,
        gateway_order_id: str,
    ) -> GatewayCancelResult:
        record = self._transactions.get(gateway_order_id)
        if record is None:
            raise PaymentProviderRejectedError(
                "Transaction not found in mock gateway.",
                details={"gateway_status_code": "404"},
            )
        if record["transaction_status"] == "settlement":
            raise PaymentProviderRejectedError(
                "Merchant cannot modify status of the settled transaction.",
                details={"gateway_status_code": "412"},
            )
        record["transaction_status"] = "expire"
        return GatewayCancelResult(
            provider=self.provider_name,
            gateway_order_id=gateway_order_id,
            gateway_transaction_id=str(record["transaction_id"]),
            transaction_status="expire",
            status_code="407",
            status_message="Transaction is expired (mock)",
        )

    def verify_credentials(self) -> tuple[bool, str]:
        """Verify mock provider connection for non-production development & testing."""
        return True, "Kredensial simulator pembayaran terverifikasi."
