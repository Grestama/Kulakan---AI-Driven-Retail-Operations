"""Automatic Recipe Consumption, Shortage Retry, Manual Adjustments & Reversals (Phase 6)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.kitchen_tracking import (
    SaleConsumption,
    SaleConsumptionAllocation,
    SaleConsumptionLine,
    SaleConsumptionReversal,
)
from app.db.models.product import Product
from app.db.models.recipe import Recipe
from app.db.models.sale import Sale
from app.db.models.stock_movement import StockMovement
from app.modules.audit.service import AuditService
from app.modules.inventory.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidInventoryDataError,
    InvalidInventoryStateError,
    InventoryBatchNotFoundError,
)
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    get_business_today,
    is_expiry_past,
)
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import BatchStatus, StockMovementType
from app.modules.inventory.units import convert_quantity_exact_decimal, convert_to_base_unit
from app.modules.kitchen.recipe_service import RecipeService
from app.modules.kitchen.schemas import (
    AllocationSource,
    ConsumptionPreviewBatchSlice,
    ConsumptionPreviewLine,
    ManualConsumptionAdjustmentRequest,
    ManualConsumptionAdjustmentResponse,
    PreviewConsumptionResponse,
    ReversalType,
    ReverseSaleConsumptionRequest,
    SaleConsumptionAllocationResponse,
    SaleConsumptionLineResponse,
    SaleConsumptionLineStatus,
    SaleConsumptionListResponse,
    SaleConsumptionResponse,
    SaleConsumptionReversalItemResponse,
    SaleConsumptionReversalResponse,
    SaleConsumptionStatus,
)
from app.modules.payments.repository import PaymentRepository
from app.modules.pos.enums import IngredientDeductionStatus, SaleRefundStatus, SaleStatus
from app.modules.pos.repository import POSRepository
from app.modules.products.validators import ProductCatalogType, clean_display_text
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)


def _compute_header_status(lines: list[SaleConsumptionLine]) -> tuple[str, int, int, int]:
    """Return ``(header_status, completed_cnt, pending_cnt, review_cnt)``."""
    completed_cnt = sum(
        1
        for ln in lines
        if ln.status
        in {
            SaleConsumptionLineStatus.COMPLETED.value,
            SaleConsumptionLineStatus.MANUALLY_RESOLVED.value,
        }
    )
    pending_cnt = sum(
        1 for ln in lines if ln.status == SaleConsumptionLineStatus.PENDING_INSUFFICIENT_STOCK.value
    )
    review_cnt = sum(
        1
        for ln in lines
        if ln.status
        in {
            SaleConsumptionLineStatus.REQUIRES_REVIEW.value,
            SaleConsumptionLineStatus.RECIPE_NOT_CONFIGURED.value,
        }
    )
    reversed_cnt = sum(1 for ln in lines if ln.status == SaleConsumptionLineStatus.REVERSED.value)
    part_rev_cnt = sum(
        1 for ln in lines if ln.status == SaleConsumptionLineStatus.PARTIALLY_REVERSED.value
    )

    if lines and reversed_cnt == len(lines):
        status = SaleConsumptionStatus.REVERSED.value
    elif reversed_cnt > 0 or part_rev_cnt > 0:
        status = SaleConsumptionStatus.PARTIALLY_REVERSED.value
    elif pending_cnt > 0:
        status = SaleConsumptionStatus.PENDING.value
    elif review_cnt > 0:
        status = SaleConsumptionStatus.REQUIRES_REVIEW.value
    elif lines:
        status = SaleConsumptionStatus.COMPLETED.value
    else:
        status = SaleConsumptionStatus.NOT_APPLICABLE.value

    return status, completed_cnt, pending_cnt, review_cnt


class RecipeConsumptionService:
    """Connects final POS sales to versioned recipes and FEFO batch ledger deductions."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._inv_repo = InventoryRepository(session)
        self._pos_repo = POSRepository(session)
        self._pay_repo = PaymentRepository(session)
        self._recipe_svc = RecipeService(session)
        self._audit = AuditService(session)

    def _resolve_store_tz(self, store_id: uuid.UUID) -> str:
        store = self._inv_repo.get_store_by_id(store_id)
        return store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE

    def _get_consumption_model_by_sale_id(self, sale_id: uuid.UUID) -> SaleConsumption | None:
        stmt = (
            select(SaleConsumption)
            .options(
                selectinload(SaleConsumption.sale),
                selectinload(SaleConsumption.lines).selectinload(SaleConsumptionLine.allocations),
            )
            .where(SaleConsumption.sale_id == sale_id)
        )
        return self._session.scalars(stmt).first()

    def _get_consumption_line(self, line_id: uuid.UUID) -> SaleConsumptionLine | None:
        stmt = (
            select(SaleConsumptionLine)
            .options(selectinload(SaleConsumptionLine.allocations))
            .where(SaleConsumptionLine.id == line_id)
        )
        return self._session.scalars(stmt).first()

    def _serialize(
        self,
        sc: SaleConsumption,
        *,
        idempotent_replay: bool = False,
    ) -> SaleConsumptionResponse:
        sale = sc.sale
        return SaleConsumptionResponse(
            id=sc.id,
            store_id=sc.store_id,
            sale_id=sc.sale_id,
            transaction_number=sale.transaction_number if sale else None,
            sale_status=sale.status if sale else None,
            ingredient_deduction_status=getattr(sale, "ingredient_deduction_status", None)
            if sale
            else None,
            refund_status=getattr(sale, "refund_status", None) if sale else None,
            status=SaleConsumptionStatus(sc.status),
            idempotency_key=sc.idempotency_key,
            idempotent_replay=idempotent_replay,
            sale_transaction_date=ensure_utc(sc.sale_transaction_date),
            total_items_evaluated=sc.total_items_evaluated,
            total_ingredient_lines=sc.total_ingredient_lines,
            completed_lines_count=sc.completed_lines_count,
            pending_lines_count=sc.pending_lines_count,
            review_lines_count=sc.review_lines_count,
            notes=sc.notes,
            processed_by=sc.processed_by,
            processed_at=ensure_utc(sc.processed_at) if sc.processed_at else None,
            lines=[
                SaleConsumptionLineResponse(
                    id=ln.id,
                    sale_item_id=ln.sale_item_id,
                    menu_product_id=ln.menu_product_id,
                    menu_name_snapshot=ln.menu_name_snapshot,
                    menu_quantity_sold=ln.menu_quantity_sold,
                    recipe_id=ln.recipe_id,
                    recipe_version_snapshot=ln.recipe_version_snapshot,
                    recipe_output_quantity_snapshot=(
                        Decimal(ln.recipe_output_quantity_snapshot)
                        if ln.recipe_output_quantity_snapshot is not None
                        else None
                    ),
                    ingredient_product_id=ln.ingredient_product_id,
                    ingredient_name_snapshot=ln.ingredient_name_snapshot,
                    recipe_quantity_per_output=(
                        Decimal(ln.recipe_quantity_per_output)
                        if ln.recipe_quantity_per_output is not None
                        else None
                    ),
                    recipe_unit=ln.recipe_unit,
                    conversion_factor=(
                        Decimal(ln.conversion_factor) if ln.conversion_factor is not None else None
                    ),
                    base_unit=ln.base_unit,
                    required_quantity_recipe_unit=(
                        Decimal(ln.required_quantity_recipe_unit)
                        if ln.required_quantity_recipe_unit is not None
                        else None
                    ),
                    required_quantity_base_decimal=(
                        Decimal(ln.required_quantity_base_decimal)
                        if ln.required_quantity_base_decimal is not None
                        else None
                    ),
                    required_quantity_base_int=ln.required_quantity_base_int,
                    deducted_quantity_base=ln.deducted_quantity_base,
                    reversed_quantity_base=ln.reversed_quantity_base,
                    available_quantity_snapshot=ln.available_quantity_snapshot,
                    shortage_quantity_base=ln.shortage_quantity_base,
                    status=SaleConsumptionLineStatus(ln.status),
                    issue_code=ln.issue_code,
                    issue_message=ln.issue_message,
                    resolution_note=ln.resolution_note,
                    resolved_by=ln.resolved_by,
                    resolved_at=ensure_utc(ln.resolved_at) if ln.resolved_at else None,
                    allocations=[
                        SaleConsumptionAllocationResponse(
                            id=al.id,
                            batch_id=al.batch_id,
                            batch_code_snapshot=al.batch_code_snapshot,
                            expiry_date_snapshot=al.expiry_date_snapshot,
                            unit_cost_snapshot=(
                                Decimal(al.unit_cost_snapshot)
                                if al.unit_cost_snapshot is not None
                                else None
                            ),
                            movement_id=al.movement_id,
                            allocated_quantity_base=al.allocated_quantity_base,
                            reversed_quantity_base=al.reversed_quantity_base,
                            remaining_reversible_base=(
                                al.allocated_quantity_base - al.reversed_quantity_base
                            ),
                            allocation_source=AllocationSource(al.allocation_source),
                            created_at=ensure_utc(al.created_at),
                        )
                        for al in ln.allocations
                    ],
                )
                for ln in sc.lines
            ],
            created_at=ensure_utc(sc.created_at),
            updated_at=ensure_utc(sc.updated_at),
        )

    def _compute_ingredient_requirement(
        self,
        *,
        qty_sold: int,
        recipe: Recipe,
        ingredient_qty: Decimal,
        ingredient_unit: str,
        pack_size: Decimal | None,
        base_unit: str,
    ) -> tuple[Decimal, Decimal, Decimal, int | None, str | None, str | None]:
        """Compute exact Decimal consumption: ``QtySold * RecipeIngredientQty / OutputQty``."""
        req_recipe = (Decimal(qty_sold) * Decimal(ingredient_qty)) / Decimal(recipe.output_quantity)
        try:
            req_base_dec, factor = convert_quantity_exact_decimal(
                req_recipe,
                ingredient_unit,
                base_unit,
                pack_size=pack_size,
            )
        except InvalidInventoryDataError as exc:
            return (
                req_recipe.quantize(Decimal("0.001")),
                Decimal("0.000000"),
                Decimal("0.000000"),
                None,
                "INCOMPATIBLE_RECIPE_UNIT",
                exc.message,
            )

        req_base_quantized = req_base_dec.quantize(Decimal("0.000001"))
        if req_base_dec != req_base_dec.to_integral_value() or req_base_dec <= 0:
            return (
                req_recipe.quantize(Decimal("0.001")),
                factor.quantize(Decimal("0.000001")),
                req_base_quantized,
                None,
                "FRACTIONAL_BASE_UNIT",
                (
                    f"Kebutuhan {req_base_dec.normalize()} {base_unit} masih berbentuk pecahan "
                    "sehingga tidak dipotong otomatis tanpa persetujuan pemilik."
                ),
            )

        return (
            req_recipe.quantize(Decimal("0.001")),
            factor.quantize(Decimal("0.000001")),
            req_base_quantized,
            int(req_base_dec),
            None,
            None,
        )

    def _plan_eligible_fefo_batches(
        self,
        *,
        store_id: uuid.UUID,
        ingredient_product_id: uuid.UUID,
        needed_qty: int,
        reference_date: date,
        for_update: bool,
        local_holds: dict[uuid.UUID, int] | None = None,
    ) -> tuple[list[tuple[InventoryBatch, int]], int]:
        """Return ``(chosen_slices, total_net_available)`` excluding expired/uninspected/held."""
        candidates = self._inv_repo.list_fefo_candidates(
            store_id=store_id,
            product_id=ingredient_product_id,
            reference_date=reference_date,
            for_update=for_update,
        )
        eligible = [b for b in candidates if b.expiration_status != "unknown_needs_inspection"]
        reserved_map = (
            self._pay_repo.get_active_reserved_by_batch_ids([b.id for b in eligible])
            if eligible
            else {}
        )
        chosen: list[tuple[InventoryBatch, int]] = []
        total_avail = 0
        remaining_needed = needed_qty
        holds = local_holds if local_holds is not None else {}

        for b in eligible:
            net_avail = max(
                0,
                b.remaining_quantity - reserved_map.get(b.id, 0) - holds.get(b.id, 0),
            )
            if net_avail <= 0:
                continue
            total_avail += net_avail
            if remaining_needed > 0:
                take = min(net_avail, remaining_needed)
                chosen.append((b, take))
                holds[b.id] = holds.get(b.id, 0) + take
                remaining_needed -= take

        return chosen, total_avail

    def _deduct_line_slices_in_tx(
        self,
        *,
        sale: Sale,
        line: SaleConsumptionLine,
        slices: list[tuple[InventoryBatch, int]],
        actor_id: uuid.UUID | None,
        alloc_source: str,
        idem_tag: str,
    ) -> int:
        deducted_total = 0
        with self._session.begin_nested() as savepoint:
            for batch, take in slices:
                fresh = self._inv_repo.get_batch_by_id(batch.id, for_update=True)
                if (
                    fresh is None
                    or fresh.status != BatchStatus.ACTIVE.value
                    or fresh.remaining_quantity < take
                ):
                    savepoint.rollback()
                    return 0

                qty_before = fresh.remaining_quantity
                qty_after = qty_before - take
                new_status = BatchStatus.DEPLETED.value if qty_after == 0 else fresh.status
                res = self._session.execute(
                    update(InventoryBatch)
                    .where(
                        InventoryBatch.id == fresh.id,
                        InventoryBatch.status == BatchStatus.ACTIVE.value,
                        InventoryBatch.remaining_quantity == qty_before,
                        InventoryBatch.remaining_quantity >= take,
                    )
                    .values(
                        remaining_quantity=InventoryBatch.remaining_quantity - take,
                        status=new_status,
                        updated_by=actor_id,
                    )
                )
                if res.rowcount != 1:
                    savepoint.rollback()
                    return 0

                fresh.remaining_quantity = qty_after
                fresh.status = new_status
                if actor_id is not None:
                    fresh.updated_by = actor_id

                mv = StockMovement(
                    store_id=sale.store_id,
                    batch_id=fresh.id,
                    product_id=fresh.product_id,
                    supplier_id=fresh.supplier_id,
                    movement_type=StockMovementType.RECIPE_CONSUMPTION.value,
                    quantity_change=-take,
                    quantity_before=qty_before,
                    quantity_after=qty_after,
                    unit_snapshot=fresh.unit_snapshot,
                    reference_type="sale_consumption",
                    reference_id=str(sale.id),
                    reason="recipe_fefo_consumption",
                    description=(
                        f"Konsumsi resep {line.menu_name_snapshot} "
                        f"(v{line.recipe_version_snapshot}) transaksi {sale.transaction_number}"
                    )[:500],
                    actor_id=actor_id,
                    operation_key=f"recipe-sale:{sale.id}:line:{line.id}",
                    idempotency_key=f"rc:{sale.id}:line:{line.id}:batch:{fresh.id}:{idem_tag}",
                )
                self._session.add(mv)
                self._session.flush()

                alloc = SaleConsumptionAllocation(
                    store_id=sale.store_id,
                    consumption_id=line.consumption_id,
                    consumption_line_id=line.id,
                    sale_id=sale.id,
                    batch_id=fresh.id,
                    batch_code_snapshot=fresh.batch_code,
                    expiry_date_snapshot=fresh.expiry_date,
                    unit_cost_snapshot=fresh.unit_cost,
                    movement_id=mv.id,
                    allocated_quantity_base=take,
                    reversed_quantity_base=0,
                    allocation_source=alloc_source,
                )
                self._session.add(alloc)
                self._session.flush()
                deducted_total += take

        return deducted_total

    def preview_sale_consumption(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
    ) -> PreviewConsumptionResponse:
        """Preview exact recipe ingredient calculations & FEFO batches without mutating stock."""
        if not (
            actor.has_permission(Permission.INVENTORY_READ)
            or actor.has_permission(Permission.SALES_READ)
        ):
            raise ForbiddenError("Insufficient permissions to preview ingredient consumption.")
        sale = self._pos_repo.get_sale_by_id(sale_id, include_items=True)
        if sale is None:
            raise NotFoundError("Transaksi penjualan tidak ditemukan.")
        assert_same_store(actor, sale.store_id)

        eff_date = as_of_date or get_business_today(self._resolve_store_tz(sale.store_id))
        local_holds: dict[uuid.UUID, int] = {}
        preview_lines: list[ConsumptionPreviewLine] = []
        has_recipe_items = False
        can_fully_deduct = True

        for item in sale.items:
            recipe = self._recipe_svc.resolve_effective_recipe_model(
                store_id=sale.store_id,
                menu_product_id=item.product_id,
                at_timestamp=sale.transaction_date,
            )
            prod = self._session.get(Product, item.product_id)
            c_type = (
                getattr(prod, "catalog_type", None) or ProductCatalogType.STANDARD.value
                if prod is not None
                else ProductCatalogType.STANDARD.value
            )
            if recipe is None:
                if c_type == ProductCatalogType.MENU.value:
                    has_recipe_items = True
                    can_fully_deduct = False
                    preview_lines.append(
                        ConsumptionPreviewLine(
                            sale_item_id=item.id,
                            menu_product_id=item.product_id,
                            menu_name=item.product_name_snapshot,
                            menu_quantity_sold=item.quantity,
                            projected_status=SaleConsumptionLineStatus.RECIPE_NOT_CONFIGURED,
                            issue_code="RECIPE_NOT_CONFIGURED",
                            issue_message=(
                                f"Menu '{item.product_name_snapshot}' belum memiliki resep aktif "
                                "pada tanggal transaksi."
                            ),
                        )
                    )
                continue

            has_recipe_items = True
            for ri in recipe.ingredients:
                ing = ri.ingredient_product
                if ing is None:
                    continue
                (
                    req_rec,
                    _factor,
                    req_base_dec,
                    req_base_int,
                    err_code,
                    err_msg,
                ) = self._compute_ingredient_requirement(
                    qty_sold=item.quantity,
                    recipe=recipe,
                    ingredient_qty=Decimal(ri.quantity),
                    ingredient_unit=ri.unit,
                    pack_size=Decimal(ri.pack_size) if ri.pack_size is not None else None,
                    base_unit=ing.unit,
                )
                if req_base_int is None:
                    can_fully_deduct = False
                    preview_lines.append(
                        ConsumptionPreviewLine(
                            sale_item_id=item.id,
                            menu_product_id=item.product_id,
                            menu_name=item.product_name_snapshot,
                            menu_quantity_sold=item.quantity,
                            recipe_id=recipe.id,
                            recipe_version=recipe.recipe_version,
                            ingredient_product_id=ing.id,
                            ingredient_name=ing.name,
                            required_quantity_recipe_unit=req_rec,
                            recipe_unit=ri.unit,
                            required_quantity_base_decimal=req_base_dec,
                            required_quantity_base_int=None,
                            base_unit=ing.unit,
                            projected_status=SaleConsumptionLineStatus.REQUIRES_REVIEW,
                            issue_code=err_code,
                            issue_message=err_msg,
                        )
                    )
                    continue

                slices, total_avail = self._plan_eligible_fefo_batches(
                    store_id=sale.store_id,
                    ingredient_product_id=ing.id,
                    needed_qty=req_base_int,
                    reference_date=eff_date,
                    for_update=False,
                    local_holds=local_holds,
                )
                shortage = max(0, req_base_int - total_avail)
                if shortage > 0:
                    can_fully_deduct = False
                    proj_st = SaleConsumptionLineStatus.PENDING_INSUFFICIENT_STOCK
                    i_code = "NO_ALLOCATABLE_STOCK" if total_avail == 0 else "INSUFFICIENT_STOCK"
                    i_msg = (
                        f"Stok layak pakai '{ing.name}' tidak mencukupi: "
                        f"butuh {req_base_int} {ing.unit}, tersedia {total_avail} {ing.unit}."
                    )
                else:
                    proj_st = SaleConsumptionLineStatus.COMPLETED
                    i_code = None
                    i_msg = None

                preview_lines.append(
                    ConsumptionPreviewLine(
                        sale_item_id=item.id,
                        menu_product_id=item.product_id,
                        menu_name=item.product_name_snapshot,
                        menu_quantity_sold=item.quantity,
                        recipe_id=recipe.id,
                        recipe_version=recipe.recipe_version,
                        ingredient_product_id=ing.id,
                        ingredient_name=ing.name,
                        required_quantity_recipe_unit=req_rec,
                        recipe_unit=ri.unit,
                        required_quantity_base_decimal=req_base_dec,
                        required_quantity_base_int=req_base_int,
                        base_unit=ing.unit,
                        available_quantity_base=total_avail,
                        shortage_quantity_base=shortage,
                        projected_status=proj_st,
                        issue_code=i_code,
                        issue_message=i_msg,
                        planned_batches=[
                            ConsumptionPreviewBatchSlice(
                                batch_id=b.id,
                                batch_code=b.batch_code,
                                expiry_date=b.expiry_date,
                                allocated_quantity_base=take,
                            )
                            for b, take in slices
                        ]
                        if shortage == 0
                        else [],
                    )
                )

        return PreviewConsumptionResponse(
            sale_id=sale.id,
            store_id=sale.store_id,
            sale_status=sale.status,
            has_recipe_backed_items=has_recipe_items,
            can_fully_deduct=can_fully_deduct,
            lines=preview_lines,
        )

    def consume_for_final_sale_in_tx(
        self,
        *,
        sale: Sale,
        actor_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
        idempotency_key: str | None = None,
        audit: AuditService | None = None,
    ) -> tuple[SaleConsumption | None, bool]:
        """Execute idempotent FEFO ingredient deduction for a final PAID sale inside active TX."""
        if sale.status != SaleStatus.PAID.value:
            raise ConflictError(
                f"Konsumsi bahan hanya dapat dijalankan untuk transaksi final 'paid' "
                f"(status saat ini '{sale.status}')."
            )

        existing = self._get_consumption_model_by_sale_id(sale.id)
        if existing is not None:
            return existing, True

        eff_date = as_of_date or get_business_today(self._resolve_store_tz(sale.store_id))
        eff_idem = (idempotency_key or f"sale-consumption:{sale.id}").strip()
        now = datetime.now(UTC)

        # Evaluate which items are recipe-backed or unconfigured menus
        planned_items: list[tuple[Any, Recipe | None, Product | None]] = []
        for item in sorted(sale.items, key=lambda it: (it.line_number, str(it.id))):
            prod = self._session.get(Product, item.product_id)
            rec = self._recipe_svc.resolve_effective_recipe_model(
                store_id=sale.store_id,
                menu_product_id=item.product_id,
                at_timestamp=sale.transaction_date,
            )
            c_type = (
                getattr(prod, "catalog_type", None) or ProductCatalogType.STANDARD.value
                if prod is not None
                else ProductCatalogType.STANDARD.value
            )
            if rec is not None or c_type == ProductCatalogType.MENU.value:
                planned_items.append((item, rec, prod))

        if not planned_items:
            sale.ingredient_deduction_status = IngredientDeductionStatus.NOT_APPLICABLE.value
            return None, False

        consumption = SaleConsumption(
            store_id=sale.store_id,
            sale_id=sale.id,
            status=SaleConsumptionStatus.PENDING.value,
            idempotency_key=eff_idem,
            sale_transaction_date=sale.transaction_date,
            total_items_evaluated=len(planned_items),
            total_ingredient_lines=0,
            completed_lines_count=0,
            pending_lines_count=0,
            review_lines_count=0,
            processed_by=actor_id,
            processed_at=now,
        )
        self._session.add(consumption)
        self._session.flush()

        created_lines: list[SaleConsumptionLine] = []
        for item, recipe, _prod in planned_items:
            if recipe is None:
                unconf_line = SaleConsumptionLine(
                    store_id=sale.store_id,
                    consumption_id=consumption.id,
                    sale_id=sale.id,
                    sale_item_id=item.id,
                    menu_product_id=item.product_id,
                    menu_name_snapshot=item.product_name_snapshot,
                    menu_quantity_sold=item.quantity,
                    status=SaleConsumptionLineStatus.RECIPE_NOT_CONFIGURED.value,
                    issue_code="RECIPE_NOT_CONFIGURED",
                    issue_message=(
                        f"Menu '{item.product_name_snapshot}' belum memiliki resep aktif pada "
                        "waktu transaksi; tidak ada stok yang dipotong otomatis."
                    ),
                )
                self._session.add(unconf_line)
                created_lines.append(unconf_line)
                continue

            for ri in recipe.ingredients:
                ing = ri.ingredient_product
                if ing is None:
                    continue
                (
                    req_rec,
                    factor,
                    req_base_dec,
                    req_base_int,
                    err_code,
                    err_msg,
                ) = self._compute_ingredient_requirement(
                    qty_sold=item.quantity,
                    recipe=recipe,
                    ingredient_qty=Decimal(ri.quantity),
                    ingredient_unit=ri.unit,
                    pack_size=Decimal(ri.pack_size) if ri.pack_size is not None else None,
                    base_unit=ing.unit,
                )
                line = SaleConsumptionLine(
                    store_id=sale.store_id,
                    consumption_id=consumption.id,
                    sale_id=sale.id,
                    sale_item_id=item.id,
                    menu_product_id=item.product_id,
                    menu_name_snapshot=item.product_name_snapshot,
                    menu_quantity_sold=item.quantity,
                    recipe_id=recipe.id,
                    recipe_version_snapshot=recipe.recipe_version,
                    recipe_output_quantity_snapshot=Decimal(recipe.output_quantity),
                    ingredient_product_id=ing.id,
                    ingredient_name_snapshot=ing.name,
                    recipe_quantity_per_output=Decimal(ri.quantity),
                    recipe_unit=ri.unit,
                    conversion_factor=factor if req_base_int is not None else None,
                    base_unit=ing.unit,
                    required_quantity_recipe_unit=req_rec,
                    required_quantity_base_decimal=req_base_dec,
                    required_quantity_base_int=req_base_int,
                    status=SaleConsumptionLineStatus.REQUIRES_REVIEW.value,
                    issue_code=err_code,
                    issue_message=err_msg,
                )
                self._session.add(line)
                self._session.flush()

                if req_base_int is None:
                    created_lines.append(line)
                    continue

                slices, total_avail = self._plan_eligible_fefo_batches(
                    store_id=sale.store_id,
                    ingredient_product_id=ing.id,
                    needed_qty=req_base_int,
                    reference_date=eff_date,
                    for_update=True,
                )
                line.available_quantity_snapshot = total_avail
                if total_avail < req_base_int:
                    line.status = SaleConsumptionLineStatus.PENDING_INSUFFICIENT_STOCK.value
                    line.shortage_quantity_base = req_base_int - total_avail
                    line.issue_code = (
                        "NO_ALLOCATABLE_STOCK" if total_avail == 0 else "INSUFFICIENT_STOCK"
                    )
                    line.issue_message = (
                        f"Stok layak pakai '{ing.name}' kurang: butuh {req_base_int} {ing.unit}, "
                        f"tersedia {total_avail} {ing.unit}."
                    )
                    created_lines.append(line)
                    continue

                deducted = self._deduct_line_slices_in_tx(
                    sale=sale,
                    line=line,
                    slices=slices,
                    actor_id=actor_id,
                    alloc_source=AllocationSource.FEFO_AUTO.value,
                    idem_tag="init",
                )
                if deducted == req_base_int:
                    line.deducted_quantity_base = deducted
                    line.shortage_quantity_base = 0
                    line.status = SaleConsumptionLineStatus.COMPLETED.value
                    line.issue_code = None
                    line.issue_message = None
                else:
                    line.status = SaleConsumptionLineStatus.PENDING_INSUFFICIENT_STOCK.value
                    line.shortage_quantity_base = req_base_int
                    line.issue_code = "CONCURRENT_STOCK_CONFLICT"
                    line.issue_message = "Terjadi perubahan stok bersamaan saat pemotongan FEFO."
                created_lines.append(line)

        hdr_status, comp_cnt, pend_cnt, rev_cnt = _compute_header_status(created_lines)
        consumption.status = hdr_status
        consumption.total_ingredient_lines = len(created_lines)
        consumption.completed_lines_count = comp_cnt
        consumption.pending_lines_count = pend_cnt
        consumption.review_lines_count = rev_cnt
        sale.ingredient_deduction_status = hdr_status
        self._session.flush()

        audit_svc = audit or self._audit
        audit_svc.record_event(
            store_id=sale.store_id,
            actor_id=actor_id,
            action="recipe_consumption.evaluated",
            entity_type="sale_consumption",
            entity_id=consumption.id,
            metadata={
                "sale_id": str(sale.id),
                "status": hdr_status,
                "lines_total": len(created_lines),
                "completed": comp_cnt,
                "pending": pend_cnt,
                "review": rev_cnt,
            },
        )
        return consumption, False

    def deduct_for_paid_sale(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
        idempotency_key: str | None = None,
    ) -> SaleConsumptionResponse:
        """Idempotently trigger recipe consumption on a final PAID sale."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to execute ingredient deduction.")
        sale = self._pos_repo.get_sale_by_id(sale_id, include_items=True, for_update=True)
        if sale is None:
            raise NotFoundError("Transaksi penjualan tidak ditemukan.")
        assert_same_store(actor, sale.store_id)

        sc, replayed = self.consume_for_final_sale_in_tx(
            sale=sale,
            actor_id=actor.user_id,
            as_of_date=as_of_date,
            idempotency_key=idempotency_key,
            audit=self._audit,
        )
        if sc is None:
            raise ValidationAppError("Transaksi ini tidak memiliki item menu berbasis resep.")
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise IdempotencyConflictError("Konflik idempotensi konsumsi penjualan.") from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.expire_all()
        refreshed = self._get_consumption_model_by_sale_id(sale.id)
        assert refreshed is not None
        return self._serialize(refreshed, idempotent_replay=replayed)

    def retry_pending_deduction(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
    ) -> SaleConsumptionResponse:
        """Re-try ONLY pending/unresolved lines after restocking without double-deducting."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to retry pending deduction.")
        sc = self._get_consumption_model_by_sale_id(sale_id)
        if sc is None:
            raise NotFoundError("Catatan konsumsi bahan untuk transaksi ini belum ada.")
        assert_same_store(actor, sc.store_id)
        sale = sc.sale
        assert sale is not None
        if sale.status != SaleStatus.PAID.value:
            raise ConflictError("Hanya transaksi berstatus paid yang dapat diulang pemotongannya.")

        eff_date = as_of_date or get_business_today(self._resolve_store_tz(sc.store_id))
        now = datetime.now(UTC)

        # If a recipe was configured after initial evaluation, check unconfigured lines
        expanded_lines: list[SaleConsumptionLine] = []
        for line in list(sc.lines):
            if line.status == SaleConsumptionLineStatus.RECIPE_NOT_CONFIGURED.value:
                recipe = self._recipe_svc.resolve_effective_recipe_model(
                    store_id=sc.store_id,
                    menu_product_id=line.menu_product_id,
                    at_timestamp=sc.sale_transaction_date,
                )
                if recipe is not None and recipe.ingredients:
                    # Convert unconfigured placeholder into real ingredient lines
                    self._session.delete(line)
                    self._session.flush()
                    for ri in recipe.ingredients:
                        ing = ri.ingredient_product
                        if ing is None:
                            continue
                        (
                            req_rec,
                            factor,
                            req_base_dec,
                            req_base_int,
                            err_code,
                            err_msg,
                        ) = self._compute_ingredient_requirement(
                            qty_sold=line.menu_quantity_sold,
                            recipe=recipe,
                            ingredient_qty=Decimal(ri.quantity),
                            ingredient_unit=ri.unit,
                            pack_size=Decimal(ri.pack_size) if ri.pack_size is not None else None,
                            base_unit=ing.unit,
                        )
                        new_ln = SaleConsumptionLine(
                            store_id=sc.store_id,
                            consumption_id=sc.id,
                            sale_id=sc.sale_id,
                            sale_item_id=line.sale_item_id,
                            menu_product_id=line.menu_product_id,
                            menu_name_snapshot=line.menu_name_snapshot,
                            menu_quantity_sold=line.menu_quantity_sold,
                            recipe_id=recipe.id,
                            recipe_version_snapshot=recipe.recipe_version,
                            recipe_output_quantity_snapshot=Decimal(recipe.output_quantity),
                            ingredient_product_id=ing.id,
                            ingredient_name_snapshot=ing.name,
                            recipe_quantity_per_output=Decimal(ri.quantity),
                            recipe_unit=ri.unit,
                            conversion_factor=factor if req_base_int is not None else None,
                            base_unit=ing.unit,
                            required_quantity_recipe_unit=req_rec,
                            required_quantity_base_decimal=req_base_dec,
                            required_quantity_base_int=req_base_int,
                            status=SaleConsumptionLineStatus.PENDING_INSUFFICIENT_STOCK.value
                            if req_base_int is not None
                            else SaleConsumptionLineStatus.REQUIRES_REVIEW.value,
                            issue_code=err_code,
                            issue_message=err_msg,
                        )
                        self._session.add(new_ln)
                        self._session.flush()
                        expanded_lines.append(new_ln)
                    continue
            expanded_lines.append(line)

        retry_token = uuid.uuid4().hex[:8]
        for line in expanded_lines:
            if line.status != SaleConsumptionLineStatus.PENDING_INSUFFICIENT_STOCK.value:
                continue
            if (
                line.ingredient_product_id is None
                or line.required_quantity_base_int is None
                or line.deducted_quantity_base > 0
            ):
                continue
            slices, total_avail = self._plan_eligible_fefo_batches(
                store_id=sc.store_id,
                ingredient_product_id=line.ingredient_product_id,
                needed_qty=line.required_quantity_base_int,
                reference_date=eff_date,
                for_update=True,
            )
            line.available_quantity_snapshot = total_avail
            if total_avail < line.required_quantity_base_int:
                line.shortage_quantity_base = line.required_quantity_base_int - total_avail
                continue

            deducted = self._deduct_line_slices_in_tx(
                sale=sale,
                line=line,
                slices=slices,
                actor_id=actor.user_id,
                alloc_source=AllocationSource.MANUAL_RETRY.value,
                idem_tag=f"retry-{retry_token}",
            )
            if deducted == line.required_quantity_base_int:
                line.deducted_quantity_base = deducted
                line.shortage_quantity_base = 0
                line.status = SaleConsumptionLineStatus.COMPLETED.value
                line.issue_code = None
                line.issue_message = None
                line.resolved_by = actor.user_id
                line.resolved_at = now
                line.resolution_note = "Pemotongan ulang FEFO berhasil setelah stok tersedia."

        self._session.flush()
        self._session.refresh(sc, ["lines"])
        hdr_status, comp_cnt, pend_cnt, rev_cnt = _compute_header_status(sc.lines)
        sc.status = hdr_status
        sc.total_ingredient_lines = len(sc.lines)
        sc.completed_lines_count = comp_cnt
        sc.pending_lines_count = pend_cnt
        sc.review_lines_count = rev_cnt
        sale.ingredient_deduction_status = hdr_status

        if (
            hdr_status == SaleConsumptionStatus.COMPLETED.value
            and sale.stock_deduction_status == "not_deducted"
        ):
            sale.stock_deduction_status = "deducted"
            sale.stock_deducted_at = sale.stock_deducted_at or now

        self._audit.record_event(
            store_id=sc.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="recipe_consumption.retried",
            entity_type="sale_consumption",
            entity_id=sc.id,
            metadata={"status": hdr_status, "pending_remaining": pend_cnt},
        )
        self._session.commit()
        self._audit.emit_committed_events()
        self._session.expire_all()
        refreshed = self._get_consumption_model_by_sale_id(sale_id)
        assert refreshed is not None
        return self._serialize(refreshed)

    def record_manual_consumption_adjustment(
        self,
        actor: AuthContext,
        payload: ManualConsumptionAdjustmentRequest,
    ) -> ManualConsumptionAdjustmentResponse:
        """Record an audited manual consumption delta without editing historical movements."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError(
                "Insufficient permissions to record manual consumption adjustments."
            )
        if payload.quantity_change == 0:
            raise InvalidInventoryDataError("quantity_change tidak boleh 0.")

        cleaned_reason = clean_display_text(
            payload.reason, field_name="Alasan koreksi konsumsi", max_length=500
        )
        batch = self._inv_repo.get_batch_by_id(payload.batch_id, for_update=True)
        if batch is None:
            raise InventoryBatchNotFoundError("Batch bahan baku tidak ditemukan.")
        assert_same_store(actor, batch.store_id)

        cleaned_idem: str | None = None
        if payload.idempotency_key is not None:
            cleaned_idem = f"cons-adj:{payload.idempotency_key.strip()}"
            existing_mv = self._inv_repo.get_movement_by_idempotency_key(
                batch.store_id, cleaned_idem
            )
            if existing_mv is not None:
                return ManualConsumptionAdjustmentResponse(
                    movement_id=existing_mv.id,
                    batch_id=existing_mv.batch_id,
                    batch_code=batch.batch_code,
                    product_id=existing_mv.product_id,
                    quantity_change_base=existing_mv.quantity_change,
                    quantity_before=existing_mv.quantity_before,
                    quantity_after=existing_mv.quantity_after,
                    unit_snapshot=existing_mv.unit_snapshot or batch.unit_snapshot,
                    sale_id=payload.sale_id,
                    consumption_line_id=payload.consumption_line_id,
                    idempotent_replay=True,
                    created_at=ensure_utc(existing_mv.created_at),
                )

        # Convert unit if provided
        sign = 1 if payload.quantity_change > 0 else -1
        abs_qty = abs(payload.quantity_change)
        if payload.unit is not None:
            conv = convert_to_base_unit(
                abs_qty,
                payload.unit,
                batch.unit_snapshot,
                pack_size=payload.pack_size,
            )
            delta_base = sign * conv.base_quantity
        else:
            delta_base = payload.quantity_change

        tz_name = self._resolve_store_tz(batch.store_id)
        today = get_business_today(tz_name)
        if delta_base > 0 and (
            batch.status in {BatchStatus.EXPIRED.value, BatchStatus.QUARANTINED.value}
            or is_expiry_past(batch.expiry_date, today)
        ):
            raise InvalidInventoryStateError(
                "Tidak dapat mengembalikan stok ke batch yang sudah kedaluwarsa atau dikarantina."
            )

        qty_before = batch.remaining_quantity
        qty_after = qty_before + delta_base
        if qty_after < 0:
            raise InsufficientStockError(
                f"Koreksi {delta_base} melebihi sisa stok batch ({qty_before} "
                f"{batch.unit_snapshot})."
            )

        target_line: SaleConsumptionLine | None = None
        if payload.consumption_line_id is not None:
            target_line = self._get_consumption_line(payload.consumption_line_id)
            if target_line is None:
                raise NotFoundError("Baris konsumsi penjualan tidak ditemukan.")
            assert_same_store(actor, target_line.store_id)
            if (
                target_line.ingredient_product_id is not None
                and target_line.ingredient_product_id != batch.product_id
            ):
                raise InvalidInventoryDataError(
                    "Batch bahan tidak cocok dengan bahan baku pada baris konsumsi."
                )

        new_status = batch.status
        if qty_after == 0:
            if batch.status not in {BatchStatus.EXPIRED.value, BatchStatus.QUARANTINED.value}:
                new_status = BatchStatus.DEPLETED.value
        elif batch.status == BatchStatus.DEPLETED.value and not is_expiry_past(
            batch.expiry_date, today
        ):
            new_status = (
                BatchStatus.PENDING_INSPECTION.value
                if batch.requires_expiry_inspection
                else BatchStatus.ACTIVE.value
            )

        res = self._session.execute(
            update(InventoryBatch)
            .where(
                InventoryBatch.id == batch.id,
                InventoryBatch.remaining_quantity == qty_before,
            )
            .values(
                remaining_quantity=qty_after,
                status=new_status,
                updated_by=actor.user_id,
            )
        )
        if res.rowcount != 1:
            self._session.rollback()
            raise InsufficientStockError("Stok batch berubah bersamaan; silakan coba ulang.")

        mv = StockMovement(
            store_id=batch.store_id,
            batch_id=batch.id,
            product_id=batch.product_id,
            supplier_id=batch.supplier_id,
            movement_type=StockMovementType.CONSUMPTION_ADJUSTMENT.value,
            quantity_change=delta_base,
            quantity_before=qty_before,
            quantity_after=qty_after,
            unit_snapshot=batch.unit_snapshot,
            reference_type="sale_consumption_adjustment",
            reference_id=str(payload.consumption_line_id or payload.sale_id or batch.id),
            reason="manual_consumption_adjustment",
            description=cleaned_reason,
            actor_id=actor.user_id,
            operation_key=cleaned_idem,
            idempotency_key=cleaned_idem,
        )
        self._session.add(mv)
        self._session.flush()

        line_status_out: SaleConsumptionLineStatus | None = None
        if target_line is not None:
            now = datetime.now(UTC)
            if delta_base < 0:
                taken = abs(delta_base)
                self._session.add(
                    SaleConsumptionAllocation(
                        store_id=target_line.store_id,
                        consumption_id=target_line.consumption_id,
                        consumption_line_id=target_line.id,
                        sale_id=target_line.sale_id,
                        batch_id=batch.id,
                        batch_code_snapshot=batch.batch_code,
                        expiry_date_snapshot=batch.expiry_date,
                        unit_cost_snapshot=batch.unit_cost,
                        movement_id=mv.id,
                        allocated_quantity_base=taken,
                        reversed_quantity_base=0,
                        allocation_source=AllocationSource.MANUAL_ADJUSTMENT.value,
                    )
                )
                target_line.deducted_quantity_base += taken
                if target_line.shortage_quantity_base > 0:
                    target_line.shortage_quantity_base = max(
                        0, target_line.shortage_quantity_base - taken
                    )
            if payload.mark_line_resolved:
                target_line.status = SaleConsumptionLineStatus.MANUALLY_RESOLVED.value
                target_line.resolution_note = cleaned_reason
                target_line.resolved_by = actor.user_id
                target_line.resolved_at = now
                target_line.shortage_quantity_base = 0
                target_line.issue_code = None
                target_line.issue_message = None

            self._session.flush()
            sc = self._get_consumption_model_by_sale_id(target_line.sale_id)
            if sc is not None and sc.sale is not None:
                hdr_st, c_cnt, p_cnt, r_cnt = _compute_header_status(sc.lines)
                sc.status = hdr_st
                sc.completed_lines_count = c_cnt
                sc.pending_lines_count = p_cnt
                sc.review_lines_count = r_cnt
                sc.sale.ingredient_deduction_status = hdr_st
            line_status_out = SaleConsumptionLineStatus(target_line.status)

        self._audit.record_event(
            store_id=batch.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="recipe_consumption.manual_adjusted",
            entity_type="stock_movement",
            entity_id=mv.id,
            metadata={
                "batch_id": str(batch.id),
                "delta_base": delta_base,
                "reason": cleaned_reason,
                "consumption_line_id": str(payload.consumption_line_id)
                if payload.consumption_line_id
                else None,
            },
        )
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise IdempotencyConflictError("Duplikat idempotency key penyesuaian.") from exc
        self._audit.emit_committed_events()

        return ManualConsumptionAdjustmentResponse(
            movement_id=mv.id,
            batch_id=batch.id,
            batch_code=batch.batch_code,
            product_id=batch.product_id,
            quantity_change_base=delta_base,
            quantity_before=qty_before,
            quantity_after=qty_after,
            unit_snapshot=batch.unit_snapshot,
            sale_id=payload.sale_id,
            consumption_line_id=payload.consumption_line_id,
            line_status=line_status_out,
            idempotent_replay=False,
            created_at=ensure_utc(mv.created_at),
        )

    def reverse_sale_consumption(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
        payload: ReverseSaleConsumptionRequest,
        *,
        header_idempotency_key: str | None = None,
    ) -> SaleConsumptionReversalResponse:
        """Execute append-only compensating reversal for paid sale cancellation or refund."""
        if not actor.has_permission(Permission.INVENTORY_MANAGE):
            raise ForbiddenError("Insufficient permissions to reverse sale consumption.")

        raw_idem = (payload.idempotency_key or header_idempotency_key or "").strip()
        if not raw_idem:
            raise ValidationAppError(
                "idempotency_key wajib disertakan untuk pembalikan konsumsi penjualan."
            )

        sale = self._pos_repo.get_sale_by_id(sale_id, include_items=True, for_update=True)
        if sale is None:
            raise NotFoundError("Transaksi penjualan tidak ditemukan.")
        assert_same_store(actor, sale.store_id)

        if sale.status != SaleStatus.PAID.value:
            raise ConflictError(
                "Pembalikan kompensasi berlaku untuk transaksi final berstatus 'paid'; "
                "transaksi belum dibayar dapat dibatalkan via endpoint POS cancel."
            )

        op_key = f"rev:{sale.id}:{raw_idem}"
        existing_reversals = list(
            self._session.scalars(
                select(SaleConsumptionReversal)
                .options(selectinload(SaleConsumptionReversal.product))
                .where(
                    SaleConsumptionReversal.store_id == sale.store_id,
                    SaleConsumptionReversal.operation_key == op_key,
                )
                .order_by(SaleConsumptionReversal.created_at.asc())
            ).all()
        )
        if existing_reversals:
            return SaleConsumptionReversalResponse(
                sale_id=sale.id,
                reversal_type=ReversalType(existing_reversals[0].reversal_type),
                refund_status=sale.refund_status,
                ingredient_deduction_status=sale.ingredient_deduction_status,
                idempotency_key=raw_idem,
                idempotent_replay=True,
                total_units_reversed=sum(r.quantity_base for r in existing_reversals),
                total_units_restocked=sum(
                    r.quantity_base for r in existing_reversals if r.restocked
                ),
                reversals=[
                    SaleConsumptionReversalItemResponse(
                        id=r.id,
                        sale_id=r.sale_id,
                        allocation_id=r.allocation_id,
                        original_movement_id=r.original_movement_id,
                        compensating_movement_id=r.compensating_movement_id,
                        batch_id=r.batch_id,
                        product_id=r.product_id,
                        product_name=r.product.name if r.product else None,
                        reversal_type=ReversalType(r.reversal_type),
                        quantity_base=r.quantity_base,
                        restocked=r.restocked,
                        skip_restock_reason=r.skip_restock_reason,
                        reason=r.reason,
                        actor_id=r.actor_id,
                        created_at=ensure_utc(r.created_at),
                    )
                    for r in existing_reversals
                ],
            )

        cleaned_reason = clean_display_text(
            payload.reason, field_name="Alasan pembalikan/refund", max_length=500
        )
        sc = self._get_consumption_model_by_sale_id(sale.id)
        tz_name = self._resolve_store_tz(sale.store_id)
        today = get_business_today(tz_name)

        # Collect target slices:
        # (alloc_or_None, orig_mv_id, batch_id, product_id, qty_to_rev, line_or_None)
        targets: list[
            tuple[
                SaleConsumptionAllocation | None,
                uuid.UUID | None,
                uuid.UUID,
                uuid.UUID,
                int,
                SaleConsumptionLine | None,
            ]
        ] = []

        if payload.allocations:
            if sc is None:
                raise NotFoundError("Catatan alokasi konsumsi resep tidak ditemukan.")
            alloc_map = {al.id: (ln, al) for ln in sc.lines for al in ln.allocations}
            for req_al in payload.allocations:
                pair = alloc_map.get(req_al.allocation_id)
                if pair is None:
                    raise NotFoundError(
                        f"Alokasi '{req_al.allocation_id}' tidak ditemukan pada transaksi ini."
                    )
                ln, al = pair
                rem_rev = al.allocated_quantity_base - al.reversed_quantity_base
                if req_al.quantity_base > rem_rev:
                    raise ConflictError(
                        f"Kuantitas pembalikan ({req_al.quantity_base}) melebihi sisa yang dapat "
                        f"dibalik ({rem_rev})."
                    )
                targets.append(
                    (
                        al,
                        al.movement_id,
                        al.batch_id,
                        ln.ingredient_product_id or al.batch.product_id,
                        req_al.quantity_base,
                        ln,
                    )
                )
        elif payload.items:
            sale_items_by_id = {si.id: si for si in sale.items}
            lines_by_sale_item: dict[uuid.UUID, list[SaleConsumptionLine]] = {}
            if sc is not None:
                for ln in sc.lines:
                    lines_by_sale_item.setdefault(ln.sale_item_id, []).append(ln)
            for req_item in payload.items:
                si = sale_items_by_id.get(req_item.sale_item_id)
                if si is None:
                    raise NotFoundError(
                        f"Item penjualan '{req_item.sale_item_id}' tidak ditemukan."
                    )
                if req_item.quantity > si.quantity:
                    raise ValidationAppError(
                        f"Jumlah retur item '{si.product_name_snapshot}' ({req_item.quantity}) "
                        f"melebihi kuantitas terjual ({si.quantity})."
                    )
                item_lines = lines_by_sale_item.get(si.id, [])
                if item_lines:
                    for ln in item_lines:
                        if ln.deducted_quantity_base == 0:
                            continue
                        per_unit_base = ln.deducted_quantity_base // si.quantity
                        target_qty = per_unit_base * req_item.quantity
                        if target_qty == 0 and req_item.quantity > 0:
                            target_qty = (
                                Decimal(ln.deducted_quantity_base) * Decimal(req_item.quantity)
                            ) / Decimal(si.quantity)
                            target_qty = int(target_qty)
                        avail_rev = sum(
                            a.allocated_quantity_base - a.reversed_quantity_base
                            for a in ln.allocations
                        )
                        if target_qty > avail_rev:
                            raise ConflictError(
                                f"Sisa yang dapat dibalik untuk '{ln.ingredient_name_snapshot}' "
                                f"hanya {avail_rev} {ln.base_unit or ''}."
                            )
                        rem_to_take = target_qty
                        for al in ln.allocations:
                            can_rev = al.allocated_quantity_base - al.reversed_quantity_base
                            if can_rev <= 0 or rem_to_take <= 0:
                                continue
                            take_rev = min(can_rev, rem_to_take)
                            targets.append(
                                (
                                    al,
                                    al.movement_id,
                                    al.batch_id,
                                    ln.ingredient_product_id or al.batch.product_id,
                                    take_rev,
                                    ln,
                                )
                            )
                            rem_to_take -= take_rev
        else:
            # Full remaining reversal across recipe consumption AND direct sale_deduction movements
            if sc is not None:
                for ln in sc.lines:
                    for al in ln.allocations:
                        rem_rev = al.allocated_quantity_base - al.reversed_quantity_base
                        if rem_rev > 0:
                            targets.append(
                                (
                                    al,
                                    al.movement_id,
                                    al.batch_id,
                                    ln.ingredient_product_id or al.batch.product_id,
                                    rem_rev,
                                    ln,
                                )
                            )
            # Also check direct POS sale_deduction movements on this sale
            direct_mvs = list(
                self._session.scalars(
                    select(StockMovement).where(
                        StockMovement.store_id == sale.store_id,
                        StockMovement.movement_type == StockMovementType.SALE_DEDUCTION.value,
                        StockMovement.reference_type == "sale",
                        StockMovement.reference_id == str(sale.id),
                    )
                ).all()
            )
            already_rev_by_mv = {
                mv_id: int(qty)
                for mv_id, qty in self._session.execute(
                    select(
                        SaleConsumptionReversal.original_movement_id,
                        func.coalesce(func.sum(SaleConsumptionReversal.quantity_base), 0),
                    )
                    .where(
                        SaleConsumptionReversal.sale_id == sale.id,
                        SaleConsumptionReversal.original_movement_id.is_not(None),
                    )
                    .group_by(SaleConsumptionReversal.original_movement_id)
                ).all()
                if mv_id is not None
            }
            for dmv in direct_mvs:
                rem = abs(dmv.quantity_change) - already_rev_by_mv.get(dmv.id, 0)
                if rem > 0:
                    targets.append((None, dmv.id, dmv.batch_id, dmv.product_id, rem, None))

        if not targets:
            raise ConflictError(
                "Tidak ada pemotongan stok tersisa yang dapat dibalik pada transaksi ini."
            )

        created_reversals: list[SaleConsumptionReversal] = []
        for idx, (al, orig_mv_id, batch_id, prod_id, qty_rev, line) in enumerate(targets, start=1):
            batch = self._inv_repo.get_batch_by_id(batch_id, for_update=True)
            if batch is None:
                raise InventoryBatchNotFoundError("Batch asal pemotongan tidak ditemukan.")

            comp_mv_id: uuid.UUID | None = None
            restocked = False
            skip_reason: str | None = None

            if not payload.restock_ingredients:
                skip_reason = "restock_disabled_by_operator"
            elif batch.status in {
                BatchStatus.EXPIRED.value,
                BatchStatus.QUARANTINED.value,
            } or is_expiry_past(batch.expiry_date, today):
                if not payload.skip_expired_restock:
                    raise ConflictError(
                        f"Batch {batch.batch_code} sudah kedaluwarsa/dikarantina sehingga tidak "
                        "dapat dikembalikan ke stok jual. Aktifkan skip_expired_restock=true "
                        "untuk mencatat pembalikan tanpa menambah stok."
                    )
                skip_reason = "batch_expired_or_quarantined"
            else:
                qty_before = batch.remaining_quantity
                qty_after = qty_before + qty_rev
                new_status = batch.status
                if batch.status == BatchStatus.DEPLETED.value:
                    new_status = (
                        BatchStatus.PENDING_INSPECTION.value
                        if batch.requires_expiry_inspection
                        else BatchStatus.ACTIVE.value
                    )
                res = self._session.execute(
                    update(InventoryBatch)
                    .where(
                        InventoryBatch.id == batch.id,
                        InventoryBatch.remaining_quantity == qty_before,
                    )
                    .values(
                        remaining_quantity=InventoryBatch.remaining_quantity + qty_rev,
                        status=new_status,
                        updated_by=actor.user_id,
                    )
                )
                if res.rowcount != 1:
                    self._session.rollback()
                    raise ConflictError(
                        "Stok batch berubah bersamaan saat pembalikan; silakan ulangi."
                    )
                batch.remaining_quantity = qty_after
                batch.status = new_status
                batch.updated_by = actor.user_id

                comp_mv = StockMovement(
                    store_id=sale.store_id,
                    batch_id=batch.id,
                    product_id=batch.product_id,
                    supplier_id=batch.supplier_id,
                    movement_type=StockMovementType.CONSUMPTION_REVERSAL.value,
                    quantity_change=qty_rev,
                    quantity_before=qty_before,
                    quantity_after=qty_after,
                    unit_snapshot=batch.unit_snapshot,
                    reference_type=f"sale_{payload.reversal_type.value}",
                    reference_id=str(sale.id),
                    reason=payload.reversal_type.value,
                    description=(
                        f"Pembalikan kompensasi {payload.reversal_type.value} transaksi "
                        f"{sale.transaction_number}: {cleaned_reason}"
                    )[:500],
                    actor_id=actor.user_id,
                    operation_key=op_key,
                    idempotency_key=f"{op_key}:mv:{idx}",
                )
                self._session.add(comp_mv)
                self._session.flush()
                comp_mv_id = comp_mv.id
                restocked = True

            rev_row = SaleConsumptionReversal(
                store_id=sale.store_id,
                sale_id=sale.id,
                consumption_id=sc.id if sc else None,
                allocation_id=al.id if al else None,
                original_movement_id=orig_mv_id,
                compensating_movement_id=comp_mv_id,
                batch_id=batch.id,
                product_id=prod_id,
                reversal_type=payload.reversal_type.value,
                quantity_base=qty_rev,
                restocked=restocked,
                skip_restock_reason=skip_reason,
                reason=cleaned_reason,
                idempotency_key=f"{op_key}:idx:{idx}",
                operation_key=op_key,
                actor_id=actor.user_id,
            )
            self._session.add(rev_row)
            created_reversals.append(rev_row)

            if al is not None and line is not None:
                al.reversed_quantity_base += qty_rev
                line.reversed_quantity_base += qty_rev
                if line.reversed_quantity_base >= line.deducted_quantity_base:
                    line.status = SaleConsumptionLineStatus.REVERSED.value
                else:
                    line.status = SaleConsumptionLineStatus.PARTIALLY_REVERSED.value

        self._session.flush()

        # Recompute consumption & sale statuses
        if sc is not None:
            hdr_st, c_cnt, p_cnt, r_cnt = _compute_header_status(sc.lines)
            sc.status = hdr_st
            sc.completed_lines_count = c_cnt
            sc.pending_lines_count = p_cnt
            sc.review_lines_count = r_cnt
            sale.ingredient_deduction_status = hdr_st

        if payload.reversal_type == ReversalType.CANCELLATION:
            sale.refund_status = SaleRefundStatus.CANCELLED_POST_SALE.value
        elif payload.reversal_type == ReversalType.REFUND:
            sale.refund_status = SaleRefundStatus.REFUNDED.value
        else:
            # Check if everything is fully reversed across allocations
            all_rev = sc is not None and all(
                al.reversed_quantity_base >= al.allocated_quantity_base
                for ln in sc.lines
                for al in ln.allocations
            )
            sale.refund_status = (
                SaleRefundStatus.REFUNDED.value
                if all_rev
                else SaleRefundStatus.PARTIALLY_REFUNDED.value
            )

        self._audit.record_event(
            store_id=sale.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="sale_consumption.reversed",
            entity_type="sale",
            entity_id=sale.id,
            metadata={
                "reversal_type": payload.reversal_type.value,
                "reason": cleaned_reason,
                "reversal_count": len(created_reversals),
                "total_units_reversed": sum(r.quantity_base for r in created_reversals),
                "refund_status": sale.refund_status,
            },
        )
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise IdempotencyConflictError("Duplikat idempotency key pembalikan.") from exc
        self._audit.emit_committed_events()
        self._session.expire_all()

        reloaded_revs = list(
            self._session.scalars(
                select(SaleConsumptionReversal)
                .options(selectinload(SaleConsumptionReversal.product))
                .where(SaleConsumptionReversal.operation_key == op_key)
                .order_by(SaleConsumptionReversal.created_at.asc())
            ).all()
        )
        fresh_sale = self._pos_repo.get_sale_by_id(sale.id, include_items=False)
        assert fresh_sale is not None
        return SaleConsumptionReversalResponse(
            sale_id=sale.id,
            reversal_type=payload.reversal_type,
            refund_status=fresh_sale.refund_status,
            ingredient_deduction_status=fresh_sale.ingredient_deduction_status,
            idempotency_key=raw_idem,
            idempotent_replay=False,
            total_units_reversed=sum(r.quantity_base for r in reloaded_revs),
            total_units_restocked=sum(r.quantity_base for r in reloaded_revs if r.restocked),
            reversals=[
                SaleConsumptionReversalItemResponse(
                    id=r.id,
                    sale_id=r.sale_id,
                    allocation_id=r.allocation_id,
                    original_movement_id=r.original_movement_id,
                    compensating_movement_id=r.compensating_movement_id,
                    batch_id=r.batch_id,
                    product_id=r.product_id,
                    product_name=r.product.name if r.product else None,
                    reversal_type=ReversalType(r.reversal_type),
                    quantity_base=r.quantity_base,
                    restocked=r.restocked,
                    skip_restock_reason=r.skip_restock_reason,
                    reason=r.reason,
                    actor_id=r.actor_id,
                    created_at=ensure_utc(r.created_at),
                )
                for r in reloaded_revs
            ],
        )

    def get_sale_consumption(
        self,
        actor: AuthContext,
        sale_id: uuid.UUID,
    ) -> SaleConsumptionResponse:
        if not (
            actor.has_permission(Permission.INVENTORY_READ)
            or actor.has_permission(Permission.SALES_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view sale consumption details.")
        sc = self._get_consumption_model_by_sale_id(sale_id)
        if sc is None:
            raise NotFoundError("Catatan konsumsi bahan untuk transaksi ini belum ada.")
        assert_same_store(actor, sc.store_id)
        return self._serialize(sc)

    def list_consumptions(
        self,
        actor: AuthContext,
        *,
        status: SaleConsumptionStatus | None = None,
        store_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> SaleConsumptionListResponse:
        if not (
            actor.has_permission(Permission.INVENTORY_READ)
            or actor.has_permission(Permission.SALES_READ)
        ):
            raise ForbiddenError("Insufficient permissions to list sale consumption records.")
        scoped_store = assert_store_parameter_matches_scope(actor, store_id)
        filters = [SaleConsumption.store_id == scoped_store]
        if status is not None:
            filters.append(SaleConsumption.status == status.value)

        total = int(
            self._session.scalar(select(func.count()).select_from(SaleConsumption).where(*filters))
            or 0
        )
        rows = list(
            self._session.scalars(
                select(SaleConsumption)
                .options(
                    selectinload(SaleConsumption.sale),
                    selectinload(SaleConsumption.lines).selectinload(
                        SaleConsumptionLine.allocations
                    ),
                )
                .where(*filters)
                .order_by(
                    SaleConsumption.sale_transaction_date.desc(),
                    SaleConsumption.created_at.desc(),
                )
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return SaleConsumptionListResponse(
            items=[self._serialize(r) for r in rows],
            total=total,
            offset=offset,
            limit=limit,
        )
