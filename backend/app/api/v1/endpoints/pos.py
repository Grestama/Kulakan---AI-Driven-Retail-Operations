"""Version 1 POS & Transaction Engine API (/api/v1/pos/*)."""

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_any_permission,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.pos.enums import SaleStatus
from app.modules.pos.exceptions import InvalidPOSDataError
from app.modules.pos.schemas import (
    AddCartItemRequest,
    CancelSaleRequest,
    CartStockValidationResponse,
    CartValidationResponse,
    ConfirmCheckoutRequest,
    CreateCartFromVoiceRequest,
    CreateCartRequest,
    ReceiptResponse,
    SaleListResponse,
    SaleResponse,
    UpdateCartItemRequest,
)
from app.modules.pos.service import POSService
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_pos_write = require_permissions(Permission.POS_ACCESS, Permission.SALES_CREATE)
_require_cart_read = require_permissions(Permission.POS_ACCESS, Permission.SALES_READ)
_require_sales_read = require_any_permission(Permission.SALES_READ, Permission.REPORTS_READ)


def _resolve_idempotency_key(
    body_key: str | None,
    header_key: str | None,
    *,
    required: bool = False,
) -> str | None:
    b_clean = body_key.strip() if body_key is not None else None
    h_clean = header_key.strip() if header_key is not None else None
    if b_clean and h_clean and b_clean != h_clean:
        raise InvalidPOSDataError("Idempotency-Key header does not match body idempotency_key.")
    resolved = b_clean or h_clean
    if required and not resolved:
        raise InvalidPOSDataError(
            "An idempotency key is required via body idempotency_key or Idempotency-Key header."
        )
    return resolved


@router.post(
    "/carts",
    response_model=SaleResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_cart(
    payload: CreateCartRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Create a manual editable POS cart (Sale in draft status; not yet an order)."""
    resolved_key = _resolve_idempotency_key(payload.idempotency_key, idempotency_key_header)
    effective = payload.model_copy(update={"idempotency_key": resolved_key})
    return POSService(db).cart.create_cart(actor, effective)


@router.post(
    "/carts/from-voice",
    response_model=SaleResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_cart_from_voice(
    payload: CreateCartFromVoiceRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Create a draft POS cart from Phase 7 Voice AI output after strict catalog re-validation."""
    resolved_key = _resolve_idempotency_key(payload.idempotency_key, idempotency_key_header)
    effective = payload.model_copy(update={"idempotency_key": resolved_key})
    return POSService(db).cart.create_cart_from_voice(actor, effective)


@router.get(
    "/carts/{cart_id}",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_cart(
    cart_id: uuid.UUID,
    actor: AuthContext = Depends(_require_cart_read),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Retrieve an editable POS cart along with non-destructive catalog price drift info."""
    return POSService(db).cart.get_cart(actor, cart_id)


@router.post(
    "/carts/{cart_id}/items",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def add_cart_item(
    cart_id: uuid.UUID,
    payload: AddCartItemRequest,
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Add an active catalog product to an editable cart and recalculate totals."""
    return POSService(db).cart.add_item(actor, cart_id, payload)


@router.patch(
    "/carts/{cart_id}/items/{item_id}",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_cart_item_quantity(
    cart_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: UpdateCartItemRequest,
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Update quantity for an existing cart item and automatically recalculate totals."""
    return POSService(db).cart.update_item_quantity(actor, cart_id, item_id, payload)


@router.delete(
    "/carts/{cart_id}/items/{item_id}",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def remove_cart_item(
    cart_id: uuid.UUID,
    item_id: uuid.UUID,
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Remove an item from an editable cart and recalculate totals."""
    return POSService(db).cart.remove_item(actor, cart_id, item_id)


@router.post(
    "/carts/{cart_id}/clear",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def clear_cart(
    cart_id: uuid.UUID,
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Clear all items from an editable draft cart."""
    return POSService(db).cart.clear_cart(actor, cart_id)


@router.post(
    "/carts/{cart_id}/recalculate",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def recalculate_cart(
    cart_id: uuid.UUID,
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Refresh all editable cart items from live catalog prices and disclose price changes."""
    return POSService(db).cart.recalculate_cart(actor, cart_id)


@router.post(
    "/carts/{cart_id}/validate-stock",
    response_model=CartStockValidationResponse,
    dependencies=[Depends(require_store_scope)],
)
def validate_cart_stock(
    cart_id: uuid.UUID,
    as_of_date: date | None = Query(default=None),
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> CartStockValidationResponse:
    """Validate cart stock via Phase 6 FEFO planning without deducting inventory."""
    return POSService(db).stock.validate_cart_by_id(actor, cart_id, as_of_date=as_of_date)


@router.post(
    "/carts/{cart_id}/prepare-checkout",
    response_model=CartValidationResponse,
    dependencies=[Depends(require_store_scope)],
)
def prepare_checkout(
    cart_id: uuid.UUID,
    as_of_date: date | None = Query(default=None),
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> CartValidationResponse:
    """Re-validate products, live catalog pricing, and FEFO stock before cashier confirmation."""
    return POSService(db).checkout.prepare_checkout(actor, cart_id, as_of_date=as_of_date)


@router.post(
    "/carts/{cart_id}/confirm",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def confirm_checkout(
    cart_id: uuid.UUID,
    payload: ConfirmCheckoutRequest,
    as_of_date: date | None = Query(default=None),
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Confirm cart and atomically create an Awaiting Payment order (zero stock deduction)."""
    resolved_key = _resolve_idempotency_key(
        payload.idempotency_key,
        idempotency_key_header,
        required=True,
    )
    effective = payload.model_copy(update={"idempotency_key": resolved_key})
    return POSService(db).checkout.confirm_checkout(
        actor,
        cart_id,
        effective,
        as_of_date=as_of_date,
    )


@router.get(
    "/sales",
    response_model=SaleListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_sales(
    store_id: uuid.UUID | None = Query(default=None),
    sale_status: SaleStatus | None = Query(default=None, alias="status"),
    include_drafts: bool = Query(default=False),
    cashier_id: uuid.UUID | None = Query(default=None),
    transaction_number: str | None = Query(default=None, min_length=1, max_length=64),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_sales_read),
    db: Session = Depends(get_db_session),
) -> SaleListResponse:
    """List store-scoped POS transaction history strictly within authorized store scope."""
    return POSService(db).checkout.list_sales(
        actor,
        store_id_filter=store_id,
        status=sale_status,
        include_drafts=include_drafts,
        cashier_id=cashier_id,
        transaction_number=transaction_number,
        date_from=date_from,
        date_to=date_to,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/sales/{sale_id}",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_sale_detail(
    sale_id: uuid.UUID,
    actor: AuthContext = Depends(_require_sales_read),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Retrieve a single store-scoped POS order or authorized draft transaction."""
    return POSService(db).checkout.get_sale(actor, sale_id)


@router.get(
    "/sales/{sale_id}/receipt/preview",
    response_model=ReceiptResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_receipt_preview(
    sale_id: uuid.UUID,
    actor: AuthContext = Depends(_require_sales_read),
    db: Session = Depends(get_db_session),
) -> ReceiptResponse:
    """Generate a non-final preview receipt for draft carts or Awaiting Payment orders."""
    return POSService(db).receipt.get_receipt_preview(actor, sale_id)


@router.get(
    "/sales/{sale_id}/receipt/final",
    response_model=ReceiptResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_final_receipt(
    sale_id: uuid.UUID,
    actor: AuthContext = Depends(_require_sales_read),
    db: Session = Depends(get_db_session),
) -> ReceiptResponse:
    """Generate an official Final Receipt ONLY for payment-verified Paid transactions."""
    return POSService(db).receipt.get_final_receipt(actor, sale_id)


@router.post(
    "/sales/{sale_id}/cancel",
    response_model=SaleResponse,
    dependencies=[Depends(require_store_scope)],
)
def cancel_sale(
    sale_id: uuid.UUID,
    payload: CancelSaleRequest,
    actor: AuthContext = Depends(_require_pos_write),
    db: Session = Depends(get_db_session),
) -> SaleResponse:
    """Cancel an eligible draft cart or unpaid Awaiting Payment order with audited reason."""
    return POSService(db).checkout.cancel_sale(actor, sale_id, payload)
