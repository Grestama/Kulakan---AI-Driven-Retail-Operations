"""Unified POSService facade aggregating Cart, Pricing, Stock Validation, Checkout & Receipt."""

from sqlalchemy.orm import Session

from app.modules.pos.cart_service import CartService
from app.modules.pos.checkout_service import CheckoutService
from app.modules.pos.payment_contract import StockReservationPort
from app.modules.pos.pricing_service import PricingService
from app.modules.pos.receipt_service import ReceiptService
from app.modules.pos.stock_validation_service import StockValidationService


class POSService:
    """Cohesive orchestrator facade for Phase 8 POS & Transaction Engine services."""

    def __init__(
        self,
        session: Session,
        *,
        reservation_port: StockReservationPort | None = None,
    ) -> None:
        self.cart = CartService(session)
        self.pricing = PricingService(session)
        self.stock = StockValidationService(session, reservation_port=reservation_port)
        self.checkout = CheckoutService(session, reservation_port=reservation_port)
        self.receipt = ReceiptService(session)
