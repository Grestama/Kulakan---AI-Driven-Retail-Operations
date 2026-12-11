"""POS Cart Management Service (FR-008 & FR-009) backed by Sale(status='draft')."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.confidence.schemas import VoiceProcessingStatus
from app.ai.nlu.schemas import QuantityValidationStatus, VoiceIntent
from app.ai.product_matching.schemas import MatchStatus
from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission, UserRole
from app.db.models.sale import Sale
from app.db.models.sale_item import SaleItem
from app.modules.audit.service import AuditService
from app.modules.pos.enums import (
    EDITABLE_CART_STATUSES,
    SaleInputSource,
    SaleItemSource,
    SaleStatus,
    StockDeductionStatus,
)
from app.modules.pos.exceptions import (
    InvalidPOSDataError,
    InvalidSaleStateError,
    POSIdempotencyConflictError,
    SaleItemNotFoundError,
    SaleNotFoundError,
    UnresolvedVoiceItemsError,
)
from app.modules.pos.pricing_service import (
    PricingService,
    compute_line_subtotal,
    quantize_money,
)
from app.modules.pos.repository import POSRepository
from app.modules.pos.schemas import (
    AddCartItemRequest,
    CreateCartFromVoiceRequest,
    CreateCartRequest,
    SaleResponse,
    UnresolvedVoiceItemReport,
    UpdateCartItemRequest,
)
from app.modules.pos.serializers import to_sale_response
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError


def _derive_sale_input_source(items: list[SaleItem], fallback: SaleInputSource) -> SaleInputSource:
    if not items:
        return fallback
    sources = {item.item_source for item in items}
    if sources == {SaleItemSource.VOICE.value}:
        return SaleInputSource.VOICE
    if sources == {SaleItemSource.MANUAL.value}:
        return SaleInputSource.MANUAL
    return SaleInputSource.MIXED


class CartService:
    """Manages editable POS carts using Sale(status='draft'|'awaiting_confirmation').

    Never mutates inventory stock and never creates confirmed orders before explicit confirmation.
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = POSRepository(session)
        self._pricing = PricingService(session)
        self._audit = AuditService(session)

    @staticmethod
    def _require_pos_write(actor: AuthContext) -> None:
        if not (
            actor.has_permission(Permission.POS_ACCESS)
            and actor.has_permission(Permission.SALES_CREATE)
        ):
            raise ForbiddenError("Insufficient permissions to manage POS carts.")

    @staticmethod
    def _require_cart_read(actor: AuthContext) -> None:
        if not (
            actor.has_permission(Permission.POS_ACCESS)
            and actor.has_permission(Permission.SALES_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view POS carts.")

    def _commit_with_audit(self, *, conflict_error: Exception | None = None) -> None:
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            if conflict_error is not None:
                raise conflict_error from exc
            raise
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

    def _load_editable_cart(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Sale:
        sale = self._repo.get_sale_by_id(sale_id, include_items=True, for_update=for_update)
        if sale is None:
            raise SaleNotFoundError("POS cart was not found.")
        assert_same_store(actor, sale.store_id)
        if (
            actor.role == UserRole.CASHIER
            and not actor.has_permission(Permission.REPORTS_READ)
            and sale.cashier_id != actor.user_id
        ):
            raise ForbiddenError("Kasir hanya dapat mengakses keranjang miliknya sendiri.")
        if SaleStatus(sale.status) not in EDITABLE_CART_STATUSES:
            raise InvalidSaleStateError(
                f"Transaction in status '{sale.status}' can no longer be edited as a cart."
            )
        return sale

    def _merge_validated_items(
        self,
        *,
        store_id: uuid.UUID,
        raw_pairs: list[tuple[uuid.UUID, int, SaleItemSource]],
    ) -> list[SaleItem]:
        """Aggregate duplicate product_ids and build SaleItems priced strictly from catalog."""
        aggregated_qty: dict[uuid.UUID, int] = {}
        aggregated_src: dict[uuid.UUID, SaleItemSource] = {}
        ordered_ids: list[uuid.UUID] = []

        for product_id, qty, src in raw_pairs:
            if qty <= 0:
                raise InvalidPOSDataError("Item quantity must be greater than zero.")
            if product_id not in aggregated_qty:
                ordered_ids.append(product_id)
                aggregated_qty[product_id] = qty
                aggregated_src[product_id] = src
            else:
                aggregated_qty[product_id] += qty
                if aggregated_src[product_id] != src:
                    aggregated_src[product_id] = SaleItemSource.MANUAL

        built: list[SaleItem] = []
        for idx, product_id in enumerate(ordered_ids, start=1):
            product = self._pricing.resolve_active_catalog_product(
                store_id=store_id,
                product_id=product_id,
                require_positive_price=True,
            )
            qty = aggregated_qty[product_id]
            official_price = quantize_money(Decimal(product.sale_price))
            built.append(
                SaleItem(
                    product_id=product.id,
                    line_number=idx,
                    product_name_snapshot=product.name,
                    product_category_snapshot=product.category,
                    unit_snapshot=product.unit,
                    quantity=qty,
                    unit_price_snapshot=official_price,
                    subtotal=compute_line_subtotal(official_price, qty),
                    item_source=aggregated_src[product_id].value,
                )
            )
        return built

    def create_cart(
        self,
        actor: AuthContext,
        payload: CreateCartRequest,
    ) -> SaleResponse:
        """Create a manual POS draft cart (Sale with status='draft', transaction_number=None)."""
        self._require_pos_write(actor)
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)

        idem_key = payload.idempotency_key.strip() if payload.idempotency_key else None
        if idem_key:
            existing = self._repo.get_sale_by_cart_idempotency_key(store_id, idem_key)
            if existing is not None:
                return to_sale_response(existing, idempotent_replay=True)

        cleaned_notes = (
            clean_display_text(payload.notes, field_name="Notes", max_length=500)
            if payload.notes is not None
            else None
        )
        pairs = [(item.product_id, item.quantity, SaleItemSource.MANUAL) for item in payload.items]
        built_items = self._merge_validated_items(store_id=store_id, raw_pairs=pairs)

        from app.modules.shifts.repository import ShiftRepository

        open_shift = ShiftRepository(self._session).get_open_shift_for_cashier(
            store_id, actor.user_id
        )
        now = datetime.now(UTC)
        sale = Sale(
            store_id=store_id,
            cashier_id=actor.user_id,
            shift_id=open_shift.id if open_shift is not None else None,
            transaction_number=None,
            status=SaleStatus.DRAFT.value,
            input_source=SaleInputSource.MANUAL.value,
            transaction_date=now,
            pricing_snapshot_at=now,
            cart_idempotency_key=idem_key,
            stock_deduction_status=StockDeductionStatus.NOT_DEDUCTED.value,
            notes=cleaned_notes,
            items=built_items,
        )
        self._pricing.recalculate_from_stored_snapshots(sale)
        self._session.add(sale)
        self._session.flush()

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="pos_cart.created",
            entity_type="sale",
            entity_id=sale.id,
            new_value={
                "status": sale.status,
                "input_source": sale.input_source,
                "item_count": len(sale.items),
                "grand_total": sale.grand_total,
            },
            metadata={
                "input_source": sale.input_source,
                "item_count": len(sale.items),
                "grand_total": sale.grand_total,
            },
        )
        self._commit_with_audit(
            conflict_error=POSIdempotencyConflictError(
                "A cart with this idempotency key already exists."
            )
        )
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded)

    def create_cart_from_voice(
        self,
        actor: AuthContext,
        payload: CreateCartFromVoiceRequest,
    ) -> SaleResponse:
        """Create a draft POS cart from Phase 7 Voice AI output after strict re-validation.

        Ambiguous, not-found, inactive, cross-store, or invalid-quantity items NEVER enter the
        cart automatically. When ``allow_partial_valid=False`` (default), any unresolved item
        fails cleanly with HTTP 422 detailing items requiring cashier resolution.
        """
        self._require_pos_write(actor)
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)

        if payload.intent != VoiceIntent.ADD_TO_CART:
            raise InvalidPOSDataError(
                "Voice processing result does not contain a valid ADD_TO_CART intent."
            )
        if payload.voice_status == VoiceProcessingStatus.FAILED:
            raise InvalidPOSDataError(
                "Failed voice processing results cannot be converted into a cart."
            )

        idem_key = payload.idempotency_key.strip() if payload.idempotency_key else None
        if idem_key:
            existing = self._repo.get_sale_by_cart_idempotency_key(store_id, idem_key)
            if existing is not None:
                return to_sale_response(existing, idempotent_replay=True)

        accepted_pairs: list[tuple[uuid.UUID, int, SaleItemSource]] = []
        unresolved: list[UnresolvedVoiceItemReport] = []

        for v_item in payload.items:
            # Determine authoritative target product_id only when matched OR explicitly resolved
            target_product_id: uuid.UUID | None = None
            item_source = SaleItemSource.VOICE
            reason: str | None = None

            if v_item.resolved_product_id is not None:
                target_product_id = v_item.resolved_product_id
                item_source = SaleItemSource.MANUAL
            elif v_item.match_status == MatchStatus.AMBIGUOUS:
                reason = (
                    "Produk ambigu: kasir wajib memilih produk dari kandidat "
                    "sebelum masuk keranjang."
                )
            elif v_item.match_status == MatchStatus.NOT_FOUND:
                reason = "Produk tidak ditemukan di katalog aktif: pilih produk secara manual."
            elif v_item.matched_product_id is None:
                reason = "Product ID hasil pencocokan suara tidak tersedia."
            elif not v_item.ready_for_cart_draft:
                reason = (
                    "Item suara belum memenuhi syarat otomatis dan membutuhkan konfirmasi kasir."
                )
            else:
                target_product_id = v_item.matched_product_id

            if reason is None and (
                v_item.quantity is None
                or v_item.quantity <= 0
                or v_item.quantity_status != QuantityValidationStatus.VALID
            ):
                reason = "Kuantitas tidak valid atau belum ditentukan oleh kasir."

            if reason is not None or target_product_id is None or v_item.quantity is None:
                unresolved.append(
                    UnresolvedVoiceItemReport(
                        product_mention=v_item.product_mention,
                        match_status=v_item.match_status,
                        quantity=v_item.quantity,
                        quantity_status=v_item.quantity_status,
                        reason=reason or "Item suara belum valid.",
                    )
                )
                continue

            accepted_pairs.append((target_product_id, v_item.quantity, item_source))

        if unresolved and not payload.allow_partial_valid:
            raise UnresolvedVoiceItemsError(
                "Terdapat item suara ambigu, tidak ditemukan, atau berkuantitas tidak valid "
                "yang harus diselesaikan sebelum masuk keranjang.",
                details=[item.model_dump(mode="json") for item in unresolved],
            )
        if not accepted_pairs:
            raise UnresolvedVoiceItemsError(
                "Tidak ada item suara tervalidasi yang dapat dimasukkan ke keranjang.",
                details=[item.model_dump(mode="json") for item in unresolved],
            )

        # Re-validate every single Product ID against PostgreSQL active store catalog & pricing
        built_items = self._merge_validated_items(store_id=store_id, raw_pairs=accepted_pairs)
        cleaned_notes = (
            clean_display_text(payload.notes, field_name="Notes", max_length=500)
            if payload.notes is not None
            else None
        )
        from app.modules.shifts.repository import ShiftRepository

        open_shift = ShiftRepository(self._session).get_open_shift_for_cashier(
            store_id, actor.user_id
        )
        now = datetime.now(UTC)
        input_source = _derive_sale_input_source(built_items, SaleInputSource.VOICE)
        sale = Sale(
            store_id=store_id,
            cashier_id=actor.user_id,
            shift_id=open_shift.id if open_shift is not None else None,
            transaction_number=None,
            status=SaleStatus.DRAFT.value,
            input_source=input_source.value,
            transaction_date=now,
            pricing_snapshot_at=now,
            cart_idempotency_key=idem_key,
            stock_deduction_status=StockDeductionStatus.NOT_DEDUCTED.value,
            notes=cleaned_notes,
            items=built_items,
        )
        self._pricing.recalculate_from_stored_snapshots(sale)
        self._session.add(sale)
        self._session.flush()

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            action="pos_cart.created_from_voice",
            entity_type="sale",
            entity_id=sale.id,
            metadata={
                "input_source": sale.input_source,
                "accepted_item_count": len(sale.items),
                "unresolved_item_count": len(unresolved),
                "grand_total": sale.grand_total,
            },
        )
        self._commit_with_audit(
            conflict_error=POSIdempotencyConflictError(
                "A cart with this idempotency key already exists."
            )
        )
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded, unresolved_voice_items=unresolved)

    def get_cart(self, actor: AuthContext, sale_id: uuid.UUID) -> SaleResponse:
        """Retrieve an editable POS cart along with non-destructive catalog price drift info."""
        self._require_cart_read(actor)
        sale = self._load_editable_cart(actor, sale_id)
        pricing_summary = None
        try:
            pricing_summary = self._pricing.evaluate_cart_pricing(
                sale,
                refresh_snapshots=False,
                require_positive_price=True,
            )
        except Exception:
            # If a product was deactivated while sitting in cart, still allow viewing the cart
            # so the cashier can inspect and remove the inactive item cleanly.
            pricing_summary = None
        return to_sale_response(sale, pricing_summary=pricing_summary)

    def add_item(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        payload: AddCartItemRequest,
    ) -> SaleResponse:
        """Add an active catalog product to a draft cart (merging if already present)."""
        self._require_pos_write(actor)
        sale = self._load_editable_cart(actor, sale_id, for_update=True)
        product = self._pricing.resolve_active_catalog_product(
            store_id=sale.store_id,
            product_id=payload.product_id,
            require_positive_price=True,
        )

        official_price = quantize_money(Decimal(product.sale_price))
        existing_item = self._repo.get_sale_item_by_product(sale.id, product.id)

        if existing_item is not None:
            new_qty = existing_item.quantity + payload.quantity
            existing_item.quantity = new_qty
            existing_item.product_name_snapshot = product.name
            existing_item.product_category_snapshot = product.category
            existing_item.unit_snapshot = product.unit
            existing_item.unit_price_snapshot = official_price
            existing_item.subtotal = compute_line_subtotal(official_price, new_qty)
            if existing_item.item_source != payload.item_source.value:
                existing_item.item_source = SaleItemSource.MANUAL.value
        else:
            line_no = self._repo.next_line_number(sale.id)
            new_item = SaleItem(
                sale_id=sale.id,
                product_id=product.id,
                line_number=line_no,
                product_name_snapshot=product.name,
                product_category_snapshot=product.category,
                unit_snapshot=product.unit,
                quantity=payload.quantity,
                unit_price_snapshot=official_price,
                subtotal=compute_line_subtotal(official_price, payload.quantity),
                item_source=payload.item_source.value,
            )
            sale.items.append(new_item)
            self._session.add(new_item)

        if sale.status == SaleStatus.AWAITING_CONFIRMATION.value:
            sale.status = SaleStatus.DRAFT.value
        sale.input_source = _derive_sale_input_source(
            sale.items, SaleInputSource(sale.input_source)
        ).value
        self._pricing.recalculate_from_stored_snapshots(sale)
        sale.pricing_snapshot_at = datetime.now(UTC)
        self._session.flush()

        self._audit.record_event(
            store_id=sale.store_id,
            actor_id=actor.user_id,
            action="pos_cart.item_added",
            entity_type="sale",
            entity_id=sale.id,
            metadata={
                "product_id": str(product.id),
                "added_quantity": payload.quantity,
                "grand_total": sale.grand_total,
            },
        )
        self._commit_with_audit()
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded)

    def update_item_quantity(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        item_id: uuid.UUID,
        payload: UpdateCartItemRequest,
    ) -> SaleResponse:
        """Update an existing cart item's quantity and recalculate totals deterministically."""
        self._require_pos_write(actor)
        sale = self._load_editable_cart(actor, sale_id, for_update=True)
        item = self._repo.get_sale_item_by_id(sale.id, item_id)
        if item is None:
            raise SaleItemNotFoundError("Cart item was not found.")

        product = self._pricing.resolve_active_catalog_product(
            store_id=sale.store_id,
            product_id=item.product_id,
            require_positive_price=True,
        )
        previous_qty = item.quantity
        official_price = quantize_money(Decimal(product.sale_price))
        item.quantity = payload.quantity
        item.product_name_snapshot = product.name
        item.product_category_snapshot = product.category
        item.unit_snapshot = product.unit
        item.unit_price_snapshot = official_price
        item.subtotal = compute_line_subtotal(official_price, payload.quantity)

        if sale.status == SaleStatus.AWAITING_CONFIRMATION.value:
            sale.status = SaleStatus.DRAFT.value
        self._pricing.recalculate_from_stored_snapshots(sale)
        sale.pricing_snapshot_at = datetime.now(UTC)
        self._session.flush()

        self._audit.record_event(
            store_id=sale.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="pos_cart.item_updated",
            entity_type="sale",
            entity_id=sale.id,
            previous_value={
                "sale_item_id": str(item.id),
                "product_id": str(item.product_id),
                "quantity": previous_qty,
            },
            new_value={
                "sale_item_id": str(item.id),
                "product_id": str(item.product_id),
                "quantity": payload.quantity,
                "grand_total": sale.grand_total,
            },
            metadata={
                "sale_item_id": str(item.id),
                "product_id": str(item.product_id),
                "previous_quantity": previous_qty,
                "new_quantity": payload.quantity,
                "grand_total": sale.grand_total,
            },
        )
        self._commit_with_audit()
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded)

    def remove_item(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        item_id: uuid.UUID,
    ) -> SaleResponse:
        """Remove an item from an editable cart and automatically recalculate cart totals."""
        self._require_pos_write(actor)
        sale = self._load_editable_cart(actor, sale_id, for_update=True)
        item = self._repo.get_sale_item_by_id(sale.id, item_id)
        if item is None:
            raise SaleItemNotFoundError("Cart item was not found.")

        removed_product_id = item.product_id
        sale.items.remove(item)
        self._session.delete(item)
        self._session.flush()

        if sale.status == SaleStatus.AWAITING_CONFIRMATION.value:
            sale.status = SaleStatus.DRAFT.value
        self._pricing.recalculate_from_stored_snapshots(sale)
        sale.pricing_snapshot_at = datetime.now(UTC)

        self._audit.record_event(
            store_id=sale.store_id,
            actor_id=actor.user_id,
            action="pos_cart.item_removed",
            entity_type="sale",
            entity_id=sale.id,
            metadata={
                "removed_item_id": str(item_id),
                "product_id": str(removed_product_id),
                "remaining_item_count": len(sale.items),
                "grand_total": sale.grand_total,
            },
        )
        self._commit_with_audit()
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded)

    def clear_cart(self, actor: AuthContext, sale_id: uuid.UUID) -> SaleResponse:
        """Remove all items from an editable cart, keeping the draft shell clean at Rp0."""
        self._require_pos_write(actor)
        sale = self._load_editable_cart(actor, sale_id, for_update=True)
        removed_count = len(sale.items)
        sale.items.clear()
        sale.subtotal = Decimal("0.00")
        sale.grand_total = Decimal("0.00")
        if sale.status == SaleStatus.AWAITING_CONFIRMATION.value:
            sale.status = SaleStatus.DRAFT.value
        sale.pricing_snapshot_at = datetime.now(UTC)
        self._session.flush()

        self._audit.record_event(
            store_id=sale.store_id,
            actor_id=actor.user_id,
            action="pos_cart.cleared",
            entity_type="sale",
            entity_id=sale.id,
            metadata={"removed_item_count": removed_count},
        )
        self._commit_with_audit()
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded)

    def recalculate_cart(self, actor: AuthContext, sale_id: uuid.UUID) -> SaleResponse:
        """Refresh all editable cart lines from latest catalog prices and disclose any drift."""
        self._require_pos_write(actor)
        sale = self._load_editable_cart(actor, sale_id, for_update=True)
        pricing_summary = self._pricing.evaluate_cart_pricing(
            sale,
            refresh_snapshots=True,
            require_positive_price=True,
        )
        self._session.flush()

        self._audit.record_event(
            store_id=sale.store_id,
            actor_id=actor.user_id,
            action="pos_cart.recalculated",
            entity_type="sale",
            entity_id=sale.id,
            metadata={
                "has_price_changes": pricing_summary.has_price_changes,
                "price_change_count": len(pricing_summary.price_changes),
                "grand_total": sale.grand_total,
            },
        )
        self._commit_with_audit()
        loaded = self._repo.get_sale_by_id(sale.id, include_items=True)
        assert loaded is not None
        return to_sale_response(loaded, pricing_summary=pricing_summary)
