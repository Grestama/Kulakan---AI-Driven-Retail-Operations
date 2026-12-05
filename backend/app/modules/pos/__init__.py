"""Point of Sale and transaction business module (Phase 8)."""

from app.modules.pos.cart_service import CartService
from app.modules.pos.checkout_service import CheckoutService, generate_transaction_number
from app.modules.pos.enums import (
    SaleInputSource,
    SaleItemSource,
    SaleStatus,
    StockDeductionStatus,
    is_valid_sale_transition,
)
from app.modules.pos.payment_contract import (
    NoOpStockReservationPort,
    StockReservationPort,
    VerifiedPaymentSettlement,
    build_sale_item_stock_idempotency_key,
    validate_settlement_preconditions,
)
from app.modules.pos.pricing_service import (
    PricingService,
    compute_grand_total,
    compute_line_subtotal,
    quantize_money,
)
from app.modules.pos.receipt_service import ReceiptService
from app.modules.pos.repository import POSRepository
from app.modules.pos.service import POSService
from app.modules.pos.stock_validation_service import StockValidationService

__all__ = [
    "CartService",
    "CheckoutService",
    "NoOpStockReservationPort",
    "POSRepository",
    "POSService",
    "PricingService",
    "ReceiptService",
    "SaleInputSource",
    "SaleItemSource",
    "SaleStatus",
    "StockDeductionStatus",
    "StockReservationPort",
    "StockValidationService",
    "VerifiedPaymentSettlement",
    "build_sale_item_stock_idempotency_key",
    "compute_grand_total",
    "compute_line_subtotal",
    "generate_transaction_number",
    "is_valid_sale_transition",
    "quantize_money",
    "validate_settlement_preconditions",
]
