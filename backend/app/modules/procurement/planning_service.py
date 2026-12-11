"""Phase 7 Procurement Planning (Shopping Lists) service — never auto-executes purchases."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models.procurement import ShoppingList, ShoppingListItem
from app.db.models.product import Product
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.supplier import Supplier
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.procurement.restock_service import SmartRestockService
from app.modules.procurement.schemas import (
    CreateShoppingListItemInput,
    CreateShoppingListRequest,
    LinkPurchaseToShoppingListRequest,
    ShoppingListItemResponse,
    ShoppingListItemStatus,
    ShoppingListResponse,
    ShoppingListStatus,
    ShoppingListSummaryListResponse,
    UpdateShoppingListItemRequest,
    UpdateShoppingListRequest,
)
from app.shared.exceptions.base import ConflictError, NotFoundError

_TWO_DEC = Decimal("0.01")

_ALLOWED_LIST_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"draft", "ready_for_review", "approved", "cancelled"},
    "ready_for_review": {"draft", "ready_for_review", "approved", "cancelled"},
    "approved": {"approved", "partially_purchased", "purchased", "cancelled"},
    "partially_purchased": {"partially_purchased", "purchased", "cancelled"},
    "purchased": {"purchased"},
    "cancelled": {"cancelled"},
}


class ProcurementPlanningService:
    """Manages store-scoped procurement shopping lists cleanly separated from Purchase records."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._restock_service = SmartRestockService(session)

    def create_shopping_list(
        self,
        store_id: uuid.UUID,
        payload: CreateShoppingListRequest,
        *,
        actor_user_id: uuid.UUID,
    ) -> ShoppingListResponse:
        list_number = self._generate_list_number()
        slist = ShoppingList(
            store_id=store_id,
            list_number=list_number,
            title=payload.title.strip(),
            status=ShoppingListStatus.DRAFT.value,
            planned_for_date=payload.planned_for_date,
            notes=payload.notes.strip() if payload.notes else None,
            total_estimated_cost=Decimal("0.00"),
            created_by=actor_user_id,
            updated_by=actor_user_id,
        )
        self._session.add(slist)
        self._session.flush()

        line_num = 1
        if payload.from_recommendations:
            recs = self._restock_service.get_recommendations(store_id, only_needed=True)
            for rec in recs.items:
                if rec.recommended_purchase_quantity <= 0:
                    continue
                est_sub = (
                    (rec.estimated_unit_price * rec.recommended_purchase_quantity).quantize(
                        _TWO_DEC, rounding=ROUND_HALF_UP
                    )
                    if rec.estimated_unit_price is not None
                    else None
                )
                self._session.add(
                    ShoppingListItem(
                        store_id=store_id,
                        shopping_list_id=slist.id,
                        line_number=line_num,
                        product_id=rec.product_id,
                        item_name_snapshot=rec.product_name,
                        preferred_supplier_id=rec.preferred_supplier_id,
                        recommended_quantity=rec.recommended_purchase_quantity,
                        planned_quantity=rec.recommended_purchase_quantity,
                        purchased_quantity=Decimal("0.000"),
                        unit=rec.purchase_unit,
                        estimated_unit_price=rec.estimated_unit_price,
                        estimated_subtotal=est_sub,
                        reason_code=rec.reason_code,
                        reason_detail=rec.reason_detail,
                        status=ShoppingListItemStatus.PENDING.value,
                    )
                )
                line_num += 1

        for item_in in payload.items:
            item_model = self._build_item(store_id, slist.id, line_num, item_in)
            self._session.add(item_model)
            line_num += 1

        self._session.flush()
        self._recalculate_list_totals(slist.id)
        self._session.commit()
        self._session.expire_all()
        return self.get_shopping_list(store_id, slist.id)

    def list_shopping_lists(
        self,
        store_id: uuid.UUID,
        *,
        status: ShoppingListStatus | None = None,
        limit: int = 50,
    ) -> ShoppingListSummaryListResponse:
        stmt = (
            select(ShoppingList)
            .options(
                selectinload(ShoppingList.items).selectinload(ShoppingListItem.preferred_supplier)
            )
            .where(ShoppingList.store_id == store_id)
            .order_by(ShoppingList.created_at.desc())
        )
        if status is not None:
            stmt = stmt.where(ShoppingList.status == status.value)
        rows = list(self._session.scalars(stmt.limit(limit)).all())
        return ShoppingListSummaryListResponse(
            items=[self._serialize_list(r) for r in rows],
            total=len(rows),
        )

    def get_shopping_list(
        self,
        store_id: uuid.UUID,
        list_id: uuid.UUID,
    ) -> ShoppingListResponse:
        slist = self._load_list(store_id, list_id)
        return self._serialize_list(slist)

    def update_shopping_list(
        self,
        store_id: uuid.UUID,
        list_id: uuid.UUID,
        payload: UpdateShoppingListRequest,
        *,
        actor_user_id: uuid.UUID,
    ) -> ShoppingListResponse:
        slist = self._load_list(store_id, list_id)

        if payload.status is not None:
            allowed = _ALLOWED_LIST_TRANSITIONS.get(slist.status, set())
            if payload.status.value not in allowed:
                raise ConflictError(
                    f"Perubahan status daftar belanja dari '{slist.status}' ke "
                    f"'{payload.status.value}' tidak diperbolehkan."
                )
            if payload.status == ShoppingListStatus.APPROVED and slist.approved_at is None:
                slist.approved_by = actor_user_id
                slist.approved_at = datetime.now(UTC)
            slist.status = payload.status.value

        if payload.title is not None:
            slist.title = payload.title.strip()
        if payload.planned_for_date is not None:
            slist.planned_for_date = payload.planned_for_date
        if payload.notes is not None:
            slist.notes = payload.notes.strip() or None
        slist.updated_by = actor_user_id

        self._session.commit()
        self._session.expire_all()
        return self.get_shopping_list(store_id, list_id)

    def add_item(
        self,
        store_id: uuid.UUID,
        list_id: uuid.UUID,
        payload: CreateShoppingListItemInput,
        *,
        actor_user_id: uuid.UUID,
    ) -> ShoppingListResponse:
        slist = self._load_list(store_id, list_id)
        if slist.status in ("purchased", "cancelled"):
            raise ConflictError(
                "Tidak dapat menambah item ke daftar belanja yang sudah selesai/batal."
            )

        next_line = max((it.line_number for it in slist.items), default=0) + 1
        item = self._build_item(store_id, slist.id, next_line, payload)
        self._session.add(item)
        slist.updated_by = actor_user_id
        self._session.flush()
        self._recalculate_list_totals(slist.id)
        self._session.commit()
        self._session.expire_all()
        return self.get_shopping_list(store_id, list_id)

    def update_item(
        self,
        store_id: uuid.UUID,
        list_id: uuid.UUID,
        item_id: uuid.UUID,
        payload: UpdateShoppingListItemRequest,
        *,
        actor_user_id: uuid.UUID,
    ) -> ShoppingListResponse:
        slist = self._load_list(store_id, list_id)
        if slist.status == "cancelled":
            raise ConflictError("Daftar belanja yang dibatalkan tidak dapat diubah.")

        item = next((it for it in slist.items if it.id == item_id), None)
        if item is None:
            raise NotFoundError("Item daftar belanja tidak ditemukan.")

        if payload.preferred_supplier_id is not None:
            self._ensure_supplier(store_id, payload.preferred_supplier_id)
            item.preferred_supplier_id = payload.preferred_supplier_id
        if payload.planned_quantity is not None:
            item.planned_quantity = payload.planned_quantity
        if payload.purchased_quantity is not None:
            item.purchased_quantity = payload.purchased_quantity
        if payload.estimated_unit_price is not None:
            item.estimated_unit_price = payload.estimated_unit_price
        if payload.notes is not None:
            item.notes = payload.notes.strip() or None
        if payload.linked_purchase_id is not None:
            self._ensure_purchase(store_id, payload.linked_purchase_id)
            item.linked_purchase_id = payload.linked_purchase_id
        if payload.linked_purchase_item_id is not None:
            self._ensure_purchase_item(store_id, payload.linked_purchase_item_id)
            item.linked_purchase_item_id = payload.linked_purchase_item_id

        if payload.status is not None:
            item.status = payload.status.value
            if payload.status == ShoppingListItemStatus.PURCHASED and item.purchased_quantity == 0:
                item.purchased_quantity = item.planned_quantity
        elif payload.purchased_quantity is not None:
            if item.purchased_quantity >= item.planned_quantity:
                item.status = ShoppingListItemStatus.PURCHASED.value
            elif item.purchased_quantity > 0:
                item.status = ShoppingListItemStatus.PARTIALLY_PURCHASED.value

        item.estimated_subtotal = (
            (item.estimated_unit_price * item.planned_quantity).quantize(
                _TWO_DEC, rounding=ROUND_HALF_UP
            )
            if item.estimated_unit_price is not None
            else None
        )
        slist.updated_by = actor_user_id
        self._session.flush()
        self._recalculate_list_totals(slist.id)
        self._sync_list_purchase_status(slist.id)
        self._session.commit()
        self._session.expire_all()
        return self.get_shopping_list(store_id, list_id)

    def remove_item(
        self,
        store_id: uuid.UUID,
        list_id: uuid.UUID,
        item_id: uuid.UUID,
        *,
        actor_user_id: uuid.UUID,
    ) -> ShoppingListResponse:
        slist = self._load_list(store_id, list_id)
        if slist.status in ("purchased", "cancelled"):
            raise ConflictError("Daftar belanja yang sudah selesai/batal tidak dapat diubah.")

        item = next((it for it in slist.items if it.id == item_id), None)
        if item is None:
            raise NotFoundError("Item daftar belanja tidak ditemukan.")

        self._session.delete(item)
        slist.updated_by = actor_user_id
        self._session.flush()
        self._recalculate_list_totals(slist.id)
        self._session.commit()
        self._session.expire_all()
        return self.get_shopping_list(store_id, list_id)

    def link_purchase(
        self,
        store_id: uuid.UUID,
        list_id: uuid.UUID,
        payload: LinkPurchaseToShoppingListRequest,
        *,
        actor_user_id: uuid.UUID,
    ) -> ShoppingListResponse:
        """Link an existing Purchase record to this shopping list (never auto-creates purchases)."""
        slist = self._load_list(store_id, list_id)
        if slist.status == "cancelled":
            raise ConflictError(
                "Daftar belanja yang dibatalkan tidak dapat ditautkan ke pembelian."
            )

        purchase = self._ensure_purchase(store_id, payload.purchase_id)
        slist.linked_purchase_id = purchase.id

        if payload.item_id is not None:
            target = next((it for it in slist.items if it.id == payload.item_id), None)
            if target is None:
                raise NotFoundError("Item daftar belanja tidak ditemukan.")
            target.linked_purchase_id = purchase.id
            qty = payload.purchased_quantity or target.planned_quantity
            target.purchased_quantity = qty
            target.status = (
                ShoppingListItemStatus.PURCHASED.value
                if qty >= target.planned_quantity
                else ShoppingListItemStatus.PARTIALLY_PURCHASED.value
            )
        else:
            # Auto-match purchase items by product_id where possible
            purchase_items_by_prod = {
                pi.product_id: pi for pi in purchase.items if pi.product_id is not None
            }
            for item in slist.items:
                if item.status in ("purchased", "cancelled"):
                    continue
                if item.product_id and item.product_id in purchase_items_by_prod:
                    pi = purchase_items_by_prod[item.product_id]
                    item.linked_purchase_id = purchase.id
                    item.linked_purchase_item_id = pi.id
                    item.purchased_quantity = Decimal(pi.quantity)
                    item.status = (
                        ShoppingListItemStatus.PURCHASED.value
                        if item.purchased_quantity >= item.planned_quantity
                        else ShoppingListItemStatus.PARTIALLY_PURCHASED.value
                    )

        slist.updated_by = actor_user_id
        self._session.flush()
        self._sync_list_purchase_status(slist.id)
        self._session.commit()
        self._session.expire_all()
        return self.get_shopping_list(store_id, list_id)

    def _build_item(
        self,
        store_id: uuid.UUID,
        list_id: uuid.UUID,
        line_number: int,
        payload: CreateShoppingListItemInput,
    ) -> ShoppingListItem:
        product: Product | None = None
        if payload.product_id is not None:
            product = self._session.scalar(
                select(Product).where(
                    Product.store_id == store_id,
                    Product.id == payload.product_id,
                )
            )
            if product is None:
                raise NotFoundError("Produk pada item daftar belanja tidak ditemukan.")

        item_name = (payload.item_name or (product.name if product else "")).strip()
        if not item_name:
            raise InvalidInventoryDataError("Nama item daftar belanja wajib diisi.")

        if payload.preferred_supplier_id is not None:
            self._ensure_supplier(store_id, payload.preferred_supplier_id)

        est_sub = (
            (payload.estimated_unit_price * payload.planned_quantity).quantize(
                _TWO_DEC, rounding=ROUND_HALF_UP
            )
            if payload.estimated_unit_price is not None
            else None
        )
        return ShoppingListItem(
            store_id=store_id,
            shopping_list_id=list_id,
            line_number=line_number,
            product_id=product.id if product else None,
            item_name_snapshot=item_name,
            preferred_supplier_id=payload.preferred_supplier_id
            or (product.preferred_supplier_id if product else None),
            recommended_quantity=payload.recommended_quantity,
            planned_quantity=payload.planned_quantity,
            purchased_quantity=Decimal("0.000"),
            unit=payload.unit.strip(),
            estimated_unit_price=payload.estimated_unit_price,
            estimated_subtotal=est_sub,
            reason_code=payload.reason_code.strip() or "manual",
            reason_detail=payload.reason_detail.strip() if payload.reason_detail else None,
            status=ShoppingListItemStatus.PENDING.value,
            notes=payload.notes.strip() if payload.notes else None,
        )

    def _recalculate_list_totals(self, list_id: uuid.UUID) -> None:
        slist = self._session.scalar(
            select(ShoppingList)
            .options(selectinload(ShoppingList.items))
            .where(ShoppingList.id == list_id)
        )
        if slist is None:
            return
        total = Decimal("0.00")
        for it in slist.items:
            if it.status != "cancelled" and it.estimated_subtotal is not None:
                total += it.estimated_subtotal
        slist.total_estimated_cost = total.quantize(_TWO_DEC, rounding=ROUND_HALF_UP)

    def _sync_list_purchase_status(self, list_id: uuid.UUID) -> None:
        slist = self._session.scalar(
            select(ShoppingList)
            .options(selectinload(ShoppingList.items))
            .where(ShoppingList.id == list_id)
        )
        if slist is None or slist.status == "cancelled":
            return
        active_items = [it for it in slist.items if it.status != "cancelled"]
        if not active_items:
            return
        if all(it.status == "purchased" for it in active_items):
            slist.status = ShoppingListStatus.PURCHASED.value
        elif any(it.status in ("purchased", "partially_purchased") for it in active_items):
            slist.status = ShoppingListStatus.PARTIALLY_PURCHASED.value

    def _load_list(self, store_id: uuid.UUID, list_id: uuid.UUID) -> ShoppingList:
        slist = self._session.scalar(
            select(ShoppingList)
            .options(
                selectinload(ShoppingList.items).selectinload(ShoppingListItem.preferred_supplier)
            )
            .where(ShoppingList.store_id == store_id, ShoppingList.id == list_id)
        )
        if slist is None:
            raise NotFoundError("Daftar belanja tidak ditemukan.")
        return slist

    def _ensure_supplier(self, store_id: uuid.UUID, supplier_id: uuid.UUID) -> Supplier:
        sup = self._session.scalar(
            select(Supplier).where(Supplier.store_id == store_id, Supplier.id == supplier_id)
        )
        if sup is None:
            raise NotFoundError("Pemasok tidak ditemukan pada toko ini.")
        return sup

    def _ensure_purchase(self, store_id: uuid.UUID, purchase_id: uuid.UUID) -> Purchase:
        purchase = self._session.scalar(
            select(Purchase)
            .options(selectinload(Purchase.items))
            .where(Purchase.store_id == store_id, Purchase.id == purchase_id)
        )
        if purchase is None:
            raise NotFoundError("Transaksi pembelian tidak ditemukan pada toko ini.")
        return purchase

    def _ensure_purchase_item(
        self, store_id: uuid.UUID, purchase_item_id: uuid.UUID
    ) -> PurchaseItem:
        pi = self._session.scalar(
            select(PurchaseItem).where(
                PurchaseItem.store_id == store_id,
                PurchaseItem.id == purchase_item_id,
            )
        )
        if pi is None:
            raise NotFoundError("Item pembelian tidak ditemukan pada toko ini.")
        return pi

    @staticmethod
    def _generate_list_number() -> str:
        stamp = datetime.now(UTC).strftime("%Y%m%d")
        token = secrets.token_hex(3).upper()
        return f"SL-{stamp}-{token}"

    @staticmethod
    def _serialize_list(slist: ShoppingList) -> ShoppingListResponse:
        return ShoppingListResponse(
            id=slist.id,
            store_id=slist.store_id,
            list_number=slist.list_number,
            title=slist.title,
            status=ShoppingListStatus(slist.status),
            planned_for_date=slist.planned_for_date,
            notes=slist.notes,
            total_estimated_cost=slist.total_estimated_cost,
            linked_purchase_id=slist.linked_purchase_id,
            created_by=slist.created_by,
            approved_by=slist.approved_by,
            approved_at=slist.approved_at,
            created_at=slist.created_at,
            updated_at=slist.updated_at,
            items=[
                ShoppingListItemResponse(
                    id=it.id,
                    line_number=it.line_number,
                    product_id=it.product_id,
                    item_name_snapshot=it.item_name_snapshot,
                    preferred_supplier_id=it.preferred_supplier_id,
                    preferred_supplier_name=(
                        it.preferred_supplier.name if it.preferred_supplier else None
                    ),
                    recommended_quantity=it.recommended_quantity,
                    planned_quantity=it.planned_quantity,
                    purchased_quantity=it.purchased_quantity,
                    unit=it.unit,
                    estimated_unit_price=it.estimated_unit_price,
                    estimated_subtotal=it.estimated_subtotal,
                    reason_code=it.reason_code,
                    reason_detail=it.reason_detail,
                    status=ShoppingListItemStatus(it.status),
                    linked_purchase_id=it.linked_purchase_id,
                    linked_purchase_item_id=it.linked_purchase_item_id,
                    notes=it.notes,
                )
                for it in slist.items
            ],
        )
