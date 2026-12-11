"""POS Receipt Generation Service strictly separating Preview vs. Final Verified Receipts."""

import uuid
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission, UserRole
from app.db.models.sale import Sale
from app.modules.pos.enums import EDITABLE_CART_STATUSES, SaleStatus, StockDeductionStatus
from app.modules.pos.exceptions import (
    EmptyCartError,
    InvalidSaleStateError,
    ReceiptNotFinalizedError,
    SaleNotFoundError,
)
from app.modules.pos.pricing_service import quantize_money
from app.modules.pos.repository import POSRepository
from app.modules.pos.schemas import (
    ReceiptCashierInfo,
    ReceiptLineItem,
    ReceiptResponse,
    ReceiptStoreInfo,
)
from app.shared.exceptions.base import ForbiddenError

_PREVIEW_ALLOWED_STATUSES: frozenset[SaleStatus] = frozenset(
    {
        SaleStatus.DRAFT,
        SaleStatus.AWAITING_CONFIRMATION,
        SaleStatus.AWAITING_PAYMENT,
    }
)


class ReceiptService:
    """Assembles traceable transaction receipts directly from persisted Sale & SaleItem records.

    Never recalculates prices from the live Product catalog and never fabricates payment status.
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = POSRepository(session)

    @staticmethod
    def _require_receipt_read(actor: AuthContext) -> bool:
        can_read_pos = actor.has_permission(Permission.SALES_READ)
        can_read_reports = actor.has_permission(Permission.REPORTS_READ)
        if not (can_read_pos or can_read_reports):
            raise ForbiddenError("Insufficient permissions to view transaction receipts.")
        return can_read_pos and actor.has_permission(Permission.POS_ACCESS)

    def _load_authorized_sale(self, actor: AuthContext, sale_id: uuid.UUID) -> Sale:
        can_view_drafts = self._require_receipt_read(actor)
        sale = self._repo.get_sale_by_id(
            sale_id,
            include_items=True,
            include_relations=True,
        )
        if sale is None:
            raise SaleNotFoundError("POS transaction was not found.")
        assert_same_store(actor, sale.store_id)
        if (
            actor.role == UserRole.CASHIER
            and not actor.has_permission(Permission.REPORTS_READ)
            and sale.cashier_id != actor.user_id
        ):
            raise ForbiddenError("Kasir hanya dapat mengakses struk transaksi miliknya sendiri.")
        if SaleStatus(sale.status) in EDITABLE_CART_STATUSES and not can_view_drafts:
            raise ForbiddenError("Your role cannot view preview receipts for draft POS carts.")
        return sale

    @staticmethod
    def _build_receipt(
        sale: Sale,
        *,
        receipt_type: str,
        is_final_payment_proof: bool,
        notice: str,
    ) -> ReceiptResponse:
        if not sale.items:
            raise EmptyCartError("Cannot generate a receipt for a transaction with no items.")

        return ReceiptResponse(
            receipt_type=receipt_type,
            is_final_payment_proof=is_final_payment_proof,
            sale_id=sale.id,
            transaction_number=sale.transaction_number,
            transaction_date=sale.transaction_date,
            transaction_status=SaleStatus(sale.status),
            store=ReceiptStoreInfo(
                store_id=sale.store_id,
                store_name=sale.store.name,
                timezone=sale.store.timezone,
            ),
            cashier=ReceiptCashierInfo(
                cashier_id=sale.cashier_id,
                cashier_name=sale.cashier.full_name,
            ),
            items=[
                ReceiptLineItem(
                    line_number=item.line_number,
                    product_id=item.product_id,
                    product_name=item.product_name_snapshot,
                    unit=item.unit_snapshot,
                    quantity=item.quantity,
                    unit_price=quantize_money(Decimal(item.unit_price_snapshot)),
                    subtotal=quantize_money(Decimal(item.subtotal)),
                )
                for item in sale.items
            ],
            subtotal=quantize_money(Decimal(sale.subtotal)),
            grand_total=quantize_money(Decimal(sale.grand_total)),
            currency=sale.currency,
            stock_deduction_status=StockDeductionStatus(sale.stock_deduction_status),
            confirmed_at=sale.confirmed_at,
            paid_at=sale.paid_at if is_final_payment_proof else None,
            payment_method=sale.payment_method if is_final_payment_proof else None,
            payment_reference=sale.payment_reference if is_final_payment_proof else None,
            notice=notice,
        )

    def get_receipt_preview(self, actor: AuthContext, sale_id: uuid.UUID) -> ReceiptResponse:
        """Generate a non-final preview receipt for draft carts or Awaiting Payment orders."""
        sale = self._load_authorized_sale(actor, sale_id)
        status = SaleStatus(sale.status)
        if status == SaleStatus.PAID:
            return self.get_final_receipt(actor, sale_id)
        if status not in _PREVIEW_ALLOWED_STATUSES:
            raise InvalidSaleStateError(
                f"Receipt preview is not available for transaction in status '{sale.status}'."
            )
        return self._build_receipt(
            sale,
            receipt_type="preview",
            is_final_payment_proof=False,
            notice=(
                "PRATINJAU TRANSAKSI — Bukan bukti pembayaran sah. "
                "Pembayaran belum diverifikasi oleh backend."
            ),
        )

    def get_final_receipt(self, actor: AuthContext, sale_id: uuid.UUID) -> ReceiptResponse:
        """Generate an official Final Receipt ONLY after backend payment verification (PAID)."""
        sale = self._load_authorized_sale(actor, sale_id)
        if SaleStatus(sale.status) != SaleStatus.PAID or sale.paid_at is None:
            raise ReceiptNotFinalizedError(
                "Bukti transaksi final hanya tersedia setelah pembayaran terverifikasi "
                f"(status saat ini: '{sale.status}')."
            )
        return self._build_receipt(
            sale,
            receipt_type="final",
            is_final_payment_proof=True,
            notice="BUKTI PEMBAYARAN SAH — Pembayaran telah terverifikasi.",
        )
