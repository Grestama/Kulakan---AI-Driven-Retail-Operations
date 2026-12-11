"""Consistent ORM-to-Pydantic serializers for Phase 8 POS sales and cart responses."""

from decimal import Decimal

from app.db.models.sale import Sale
from app.db.models.sale_item import SaleItem
from app.modules.pos.enums import (
    IngredientDeductionStatus,
    SaleInputSource,
    SaleItemSource,
    SaleRefundStatus,
    SaleStatus,
    StockDeductionStatus,
)
from app.modules.pos.pricing_service import quantize_money
from app.modules.pos.schemas import (
    CartPricingSummary,
    SaleItemResponse,
    SaleResponse,
    UnresolvedVoiceItemReport,
)


def to_sale_item_response(item: SaleItem) -> SaleItemResponse:
    """Serialize a SaleItem ORM instance with exact 2-decimal Decimal fields."""
    return SaleItemResponse(
        id=item.id,
        sale_id=item.sale_id,
        product_id=item.product_id,
        line_number=item.line_number,
        product_name_snapshot=item.product_name_snapshot,
        product_category_snapshot=item.product_category_snapshot,
        unit_snapshot=item.unit_snapshot,
        quantity=item.quantity,
        unit_price_snapshot=quantize_money(Decimal(item.unit_price_snapshot)),
        subtotal=quantize_money(Decimal(item.subtotal)),
        item_source=SaleItemSource(item.item_source),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def to_sale_response(
    sale: Sale,
    *,
    pricing_summary: CartPricingSummary | None = None,
    unresolved_voice_items: list[UnresolvedVoiceItemReport] | None = None,
    idempotent_replay: bool = False,
) -> SaleResponse:
    """Serialize a Sale ORM instance (draft cart or confirmed order)."""
    return SaleResponse(
        id=sale.id,
        store_id=sale.store_id,
        cashier_id=sale.cashier_id,
        shift_id=getattr(sale, "shift_id", None),
        transaction_number=sale.transaction_number,
        status=SaleStatus(sale.status),
        input_source=SaleInputSource(sale.input_source),
        transaction_date=sale.transaction_date,
        subtotal=quantize_money(Decimal(sale.subtotal)),
        grand_total=quantize_money(Decimal(sale.grand_total)),
        currency=sale.currency,
        pricing_snapshot_at=sale.pricing_snapshot_at,
        confirmed_by=sale.confirmed_by,
        confirmed_at=sale.confirmed_at,
        cancelled_by=sale.cancelled_by,
        cancelled_at=sale.cancelled_at,
        cancellation_reason=sale.cancellation_reason,
        stock_deduction_status=StockDeductionStatus(sale.stock_deduction_status),
        stock_deducted_at=sale.stock_deducted_at,
        ingredient_deduction_status=IngredientDeductionStatus(
            getattr(sale, "ingredient_deduction_status", None)
            or IngredientDeductionStatus.NOT_APPLICABLE.value
        ),
        refund_status=SaleRefundStatus(
            getattr(sale, "refund_status", None) or SaleRefundStatus.NONE.value
        ),
        paid_at=sale.paid_at,
        payment_reference=sale.payment_reference,
        payment_method=sale.payment_method,
        notes=sale.notes,
        items=[to_sale_item_response(item) for item in sale.items],
        pricing_summary=pricing_summary,
        unresolved_voice_items=unresolved_voice_items or [],
        idempotent_replay=idempotent_replay,
        created_at=sale.created_at,
        updated_at=sale.updated_at,
    )
