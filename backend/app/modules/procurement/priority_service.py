"""Phase 13 — Prioritas Hari Ini, Expiry-Aware Belanja Besok, Daily Template & wa.me Sharing.

Strictly deterministic rules — zero LLM calls, zero arbitrary opaque scores, zero fabricated
demand forecasts or prices.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models.inventory_batch import InventoryBatch
from app.db.models.procurement import ShoppingList, ShoppingListItem
from app.db.models.product import Product
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, get_business_today
from app.modules.inventory.units import normalize_unit, resolve_exact_conversion_factor
from app.modules.procurement.price_intelligence_service import PriceIntelligenceService
from app.modules.procurement.schemas import (
    BeliDuluBatchDetail,
    BeliDuluItemResponse,
    DailyPrioritiesResponse,
    DailySummaryTemplateResponse,
    PakaiDuluItemResponse,
    PriceAlertStatus,
    ShoppingListWhatsAppShareResponse,
)
from app.shared.exceptions.base import NotFoundError, ValidationAppError

_TWO_DEC = Decimal("0.01")


def _sanitize_phone_for_wa(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub(r"\D+", "", phone.strip())
    if not digits:
        return None
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    return digits


def _is_batch_usable_on_date(
    batch: InventoryBatch,
    *,
    target_date: date,
    policy: str,
) -> tuple[bool, str | None]:
    """Deterministic expiry-usability check for a specific target_date."""
    if batch.remaining_quantity <= 0:
        return False, "Stok batch sudah habis (0)."
    if batch.status == "depleted":
        return False, "Batch berstatus habis (depleted)."
    if batch.status == "quarantined":
        return False, "Batch sedang dikarantina / rusak."
    if batch.status == "expired":
        return False, "Batch sudah berstatus kedaluwarsa."
    if batch.status == "pending_inspection" or batch.requires_expiry_inspection:
        return False, "Tanggal kedaluwarsa belum diperiksa (pending inspection)."
    if batch.expiration_status == "not_applicable":
        return True, None
    if batch.expiry_date is None:
        return False, "Tanggal kedaluwarsa tidak tersedia (unknown)."
    if policy == "strict_before_expiry":
        if batch.expiry_date <= target_date:
            return (
                False,
                f"Batch kedaluwarsa pada {batch.expiry_date.isoformat()} "
                f"(tidak layak pada {target_date.isoformat()} sesuai kebijakan "
                "strict_before_expiry).",
            )
        return True, None
    # Default: inclusive_expiry_date
    if batch.expiry_date < target_date:
        return (
            False,
            f"Batch kedaluwarsa pada {batch.expiry_date.isoformat()} "
            f"sebelum tanggal target {target_date.isoformat()}.",
        )
    return True, None


class DailyPriorityService:
    """Computes explainable Pakai Dulu, expiry-aware Beli Dulu, template summary & wa.me share."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._price_service = PriceIntelligenceService(session)

    def get_daily_priorities(
        self,
        store_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
        target_date: date | None = None,
    ) -> DailyPrioritiesResponse:
        store = self._session.get(Store, store_id)
        if store is None:
            raise NotFoundError("Store was not found.")

        tz_name = store.timezone or DEFAULT_BUSINESS_TIMEZONE
        today = as_of_date or get_business_today(tz_name)
        tomorrow = target_date or (today + timedelta(days=1))
        warning_days = int(store.expiry_warning_days or 7)
        policy = store.expiry_usable_until_policy or "inclusive_expiry_date"

        products = list(
            self._session.scalars(
                select(Product)
                .where(
                    Product.store_id == store_id,
                    Product.status == "active",
                    Product.catalog_type != "menu",
                )
                .order_by(Product.name.asc())
            ).all()
        )
        product_map = {p.id: p for p in products}
        supplier_map = {
            s.id: s.name
            for s in self._session.scalars(
                select(Supplier).where(Supplier.store_id == store_id)
            ).all()
        }

        all_batches = list(
            self._session.scalars(
                select(InventoryBatch)
                .where(
                    InventoryBatch.store_id == store_id,
                    InventoryBatch.remaining_quantity > 0,
                )
                .order_by(
                    InventoryBatch.expiry_date.asc().nullslast(), InventoryBatch.received_at.asc()
                )
            ).all()
        )
        batches_by_product: dict[uuid.UUID, list[InventoryBatch]] = {}
        for b in all_batches:
            batches_by_product.setdefault(b.product_id, []).append(b)

        # ------------------------------------------------------------------
        # 1. PAKAI DULU (Deterministic, transparent ordering)
        # ------------------------------------------------------------------
        pakai_candidates: list[
            tuple[tuple[int, int, int, Decimal, str], PakaiDuluItemResponse]
        ] = []
        for batch in all_batches:
            if batch.status in {"depleted", "quarantined"}:
                continue
            exp_source = getattr(batch, "expiry_source", None) or "none"
            exp_confirmed = bool(getattr(batch, "expiry_confirmed", False))
            is_estimated = exp_source == "default_shelf_life_estimated" and not exp_confirmed
            rem_days = (batch.expiry_date - today).days if batch.expiry_date is not None else None
            val_at_risk = (
                (batch.unit_cost * Decimal(batch.remaining_quantity)).quantize(
                    _TWO_DEC, rounding=ROUND_HALF_UP
                )
                if batch.unit_cost is not None
                else None
            )

            # Classify status bucket (never recommend expired for normal use!)
            if batch.status == "expired" or (rem_days is not None and rem_days < 0):
                bucket_rank = 0
                status_label = "expired"
                usable_normally = False
                reason = (
                    f"Batch {batch.batch_code} telah kedaluwarsa pada "
                    f"{batch.expiry_date.isoformat() if batch.expiry_date else '-'} "
                    f"({batch.remaining_quantity} {batch.unit_snapshot})."
                )
                action = (
                    "JANGAN gunakan untuk produksi normal; pisahkan & catat sebagai waste/buang."
                )
            elif (
                batch.expiry_date is not None
                and not is_estimated
                and rem_days is not None
                and rem_days <= warning_days
            ):
                bucket_rank = 1 if rem_days <= 2 else 2
                status_label = "confirmed_urgent" if rem_days <= 2 else "confirmed_near"
                usable_normally = True
                if rem_days == 0:
                    reason = (
                        f"Tanggal kedaluwarsa terverifikasi HARI INI "
                        f"({batch.expiry_date.isoformat()}); "
                        f"sisa {batch.remaining_quantity} {batch.unit_snapshot}."
                    )
                else:
                    reason = (
                        f"Kedaluwarsa terverifikasi dalam {rem_days} hari "
                        f"({batch.expiry_date.isoformat()}); "
                        f"sisa {batch.remaining_quantity} {batch.unit_snapshot}."
                    )
                action = "Prioritaskan pemakaian batch ini lebih dulu (FEFO)."
            elif (
                batch.expiry_date is not None
                and is_estimated
                and rem_days is not None
                and rem_days <= warning_days
            ):
                bucket_rank = 3
                status_label = "estimated_near"
                usable_normally = True
                reason = (
                    f"Perkiraan kedaluwarsa (belum dikonfirmasi) dalam {rem_days} hari "
                    f"({batch.expiry_date.isoformat()}); "
                    f"sisa {batch.remaining_quantity} {batch.unit_snapshot}."
                )
                action = (
                    "Periksa kondisi fisik & konfirmasi tanggal kemasan, "
                    "lalu pakai lebih dulu bila layak."
                )
            elif (
                batch.expiration_status == "unknown_needs_inspection"
                or batch.status == "pending_inspection"
                or (batch.expiration_status != "not_applicable" and batch.expiry_date is None)
            ):
                bucket_rank = 4
                status_label = "unknown_expiry"
                usable_normally = False
                reason = (
                    f"Tanggal kedaluwarsa belum tersedia untuk batch {batch.batch_code} "
                    f"({batch.remaining_quantity} {batch.unit_snapshot})."
                )
                action = "Periksa label fisik batch dan masukkan tanggal kedaluwarsa di Kulakan."
            else:
                continue

            sort_key = (
                bucket_rank,
                rem_days if rem_days is not None else 999999,
                -batch.remaining_quantity,
                -(val_at_risk or Decimal("0")),
                batch.batch_code,
            )
            pakai_candidates.append(
                (
                    sort_key,
                    PakaiDuluItemResponse(
                        batch_id=batch.id,
                        batch_code=batch.batch_code,
                        product_id=batch.product_id,
                        product_name=batch.product_name_snapshot,
                        remaining_quantity=batch.remaining_quantity,
                        unit=batch.unit_snapshot,
                        expiry_date=batch.expiry_date,
                        expiration_status=batch.expiration_status,
                        expiry_source=exp_source,
                        expiry_confirmed=exp_confirmed,
                        remaining_days=rem_days,
                        expiry_status_label=status_label,
                        is_usable_normally=usable_normally,
                        estimated_value_at_risk=val_at_risk,
                        priority_rank=0,
                        reason=reason,
                        recommended_action=action,
                        source_reference=(
                            f"Purchase {batch.purchase_id}"
                            if batch.purchase_id
                            else f"Origin: {batch.origin_classification}"
                        ),
                        trace_endpoint=f"/api/v1/traceability/batches/{batch.id}",
                    ),
                )
            )

        pakai_candidates.sort(key=lambda pair: pair[0])
        pakai_dulu = [
            item.model_copy(update={"priority_rank": idx + 1})
            for idx, (_key, item) in enumerate(pakai_candidates)
        ]

        # ------------------------------------------------------------------
        # 2. BELI DULU (Expiry-Aware for target_date = tomorrow)
        # ------------------------------------------------------------------
        incoming_map = self._load_confirmed_incoming_stock(store_id, product_map)
        latest_prices = self._price_service.get_latest_normalized_prices_by_product(
            store_id, products
        )

        beli_dulu: list[BeliDuluItemResponse] = []
        unconfigured_count = 0

        for prod in products:
            prod_batches = batches_by_product.get(prod.id, [])
            usable_for_target = 0
            has_uncertainty = False
            batch_details: list[BeliDuluBatchDetail] = []

            for b in prod_batches:
                exp_src = getattr(b, "expiry_source", None) or "none"
                exp_conf = bool(getattr(b, "expiry_confirmed", False))
                if (exp_src == "default_shelf_life_estimated" and not exp_conf) or (
                    b.expiration_status == "unknown_needs_inspection"
                ):
                    has_uncertainty = True

                included, excl_reason = _is_batch_usable_on_date(
                    b,
                    target_date=tomorrow,
                    policy=policy,
                )
                if included:
                    usable_for_target += b.remaining_quantity
                batch_details.append(
                    BeliDuluBatchDetail(
                        batch_id=b.id,
                        batch_code=b.batch_code,
                        remaining_quantity=b.remaining_quantity,
                        expiry_date=b.expiry_date,
                        expiry_source=exp_src,
                        expiry_confirmed=exp_conf,
                        included_for_target_date=included,
                        exclusion_reason=excl_reason,
                    )
                )

            incoming = incoming_map.get(prod.id, 0)
            projected = usable_for_target + incoming
            min_thr = prod.min_stock_threshold
            target_lvl = prod.target_stock_level
            effective_target = target_lvl if target_lvl is not None else min_thr

            if effective_target is None:
                unconfigured_count += 1
                if usable_for_target == 0 and len(prod_batches) > 0:
                    beli_dulu.append(
                        BeliDuluItemResponse(
                            product_id=prod.id,
                            product_name=prod.name,
                            base_unit=prod.unit,
                            purchase_unit=prod.default_purchase_unit or prod.unit,
                            usable_stock_for_target_date=usable_for_target,
                            confirmed_incoming_stock=incoming,
                            projected_available_for_target_date=projected,
                            min_stock_threshold=None,
                            target_stock_level=None,
                            recommended_base_quantity=0,
                            recommended_purchase_quantity=Decimal("0"),
                            preferred_supplier_id=prod.preferred_supplier_id,
                            preferred_supplier_name=supplier_map.get(prod.preferred_supplier_id)
                            if prod.preferred_supplier_id
                            else None,
                            has_unverified_expiry_uncertainty=has_uncertainty,
                            requires_threshold_configuration=True,
                            reason=(
                                f"Tidak ada stok {prod.name} yang layak pakai pada "
                                f"{tomorrow.isoformat()}, "
                                "tetapi batas minimum & target stok belum dikonfigurasi."
                            ),
                            recommended_action=(
                                "Atur stok minimum dan target stok pada katalog produk agar "
                                "jumlah belanja besok dapat dihitung otomatis."
                            ),
                            batches_evaluated=batch_details,
                        )
                    )
                continue

            below_min = min_thr is not None and projected <= min_thr
            below_target = projected < effective_target
            if not (below_min or (min_thr is None and below_target)):
                continue

            rec_base = max(0, effective_target - projected)
            if rec_base <= 0:
                continue

            purchase_unit = prod.default_purchase_unit or prod.unit
            rec_purchase_qty, factor = self._to_purchase_unit(
                recommended_base=rec_base,
                base_unit=prod.unit,
                purchase_unit=purchase_unit,
                pack_size=prod.default_purchase_pack_size,
            )

            est_unit_price: Decimal | None = None
            est_total: Decimal | None = None
            price_entry = latest_prices.get(prod.id)
            if price_entry is not None:
                base_price, _basis = price_entry
                est_unit_price = (base_price * factor).quantize(_TWO_DEC, rounding=ROUND_HALF_UP)
                est_total = (est_unit_price * rec_purchase_qty).quantize(
                    _TWO_DEC, rounding=ROUND_HALF_UP
                )

            excluded_count = sum(1 for bd in batch_details if not bd.included_for_target_date)
            reason = (
                f"Stok layak pakai {prod.name} untuk {tomorrow.isoformat()} hanya "
                f"{usable_for_target} {prod.unit} (+ {incoming} {prod.unit} pembelian "
                f"terkonfirmasi = {projected} {prod.unit}), di bawah batas minimum "
                f"({min_thr or effective_target} {prod.unit}; target {effective_target} "
                f"{prod.unit})."
            )
            if excluded_count > 0:
                reason += f" {excluded_count} batch dikecualikan karena kedaluwarsa/belum layak."
            if has_uncertainty:
                reason += (
                    " Perhatian: terdapat batch dengan tanggal kedaluwarsa "
                    "perkiraan/belum diketahui."
                )

            beli_dulu.append(
                BeliDuluItemResponse(
                    product_id=prod.id,
                    product_name=prod.name,
                    base_unit=prod.unit,
                    purchase_unit=purchase_unit,
                    usable_stock_for_target_date=usable_for_target,
                    confirmed_incoming_stock=incoming,
                    projected_available_for_target_date=projected,
                    min_stock_threshold=min_thr,
                    target_stock_level=target_lvl,
                    recommended_base_quantity=rec_base,
                    recommended_purchase_quantity=rec_purchase_qty,
                    estimated_unit_price=est_unit_price,
                    estimated_total_cost=est_total,
                    preferred_supplier_id=prod.preferred_supplier_id,
                    preferred_supplier_name=supplier_map.get(prod.preferred_supplier_id)
                    if prod.preferred_supplier_id
                    else None,
                    has_unverified_expiry_uncertainty=has_uncertainty,
                    requires_threshold_configuration=False,
                    reason=reason,
                    recommended_action=(
                        f"Masukkan {rec_purchase_qty} {purchase_unit} ke Daftar Belanja Besok."
                    ),
                    batches_evaluated=batch_details,
                )
            )

        beli_dulu.sort(
            key=lambda x: (
                1 if x.requires_threshold_configuration else 0,
                0 if x.usable_stock_for_target_date == 0 else 1,
                -x.recommended_base_quantity,
                x.product_name.lower(),
            )
        )

        # ------------------------------------------------------------------
        # 3. HARGA NAIK (strictly open same_supplier increase alerts)
        # ------------------------------------------------------------------
        alerts_resp = self._price_service.list_price_alerts(
            store_id, status=PriceAlertStatus.OPEN, limit=20
        )
        harga_naik = [
            a
            for a in alerts_resp.items
            if a.comparison_scope == "same_supplier" and a.direction == "increase"
        ]

        return DailyPrioritiesResponse(
            store_id=store_id,
            as_of_date=today,
            target_date=tomorrow,
            expiry_usable_until_policy=policy,
            pakai_dulu=pakai_dulu,
            beli_dulu=beli_dulu,
            harga_naik=harga_naik,
            unconfigured_threshold_products_count=unconfigured_count,
            explanation_note=(
                "Seluruh prioritas dihitung secara deterministik dari batch aktif, tanggal "
                f"kedaluwarsa terhadap target {tomorrow.isoformat()} (kebijakan: {policy}), "
                "batas stok minimum/target, pembelian terkonfirmasi, dan perbandingan harga "
                "pemasok yang sama."
            ),
        )

    def get_daily_summary_template(
        self,
        store_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
        target_date: date | None = None,
    ) -> DailySummaryTemplateResponse:
        """Build a deterministic Bahasa Indonesia daily summary using zero LLM calls."""
        priorities = self.get_daily_priorities(
            store_id, as_of_date=as_of_date, target_date=target_date
        )
        lines: list[str] = [
            f"Ringkasan Operasional Kulakan ({priorities.as_of_date.isoformat()})",
            f"Target belanja: {priorities.target_date.isoformat()}",
            "",
        ]
        if priorities.pakai_dulu:
            lines.append(f"1. PAKAI DULU ({len(priorities.pakai_dulu)} batch perhatian):")
            for item in priorities.pakai_dulu[:5]:
                tag = "[KEDALUWARSA - JANGAN PAKAI]" if not item.is_usable_normally else "[FEFO]"
                lines.append(
                    f"   - {tag} {item.product_name} ({item.batch_code}): "
                    f"{item.remaining_quantity} {item.unit} — {item.reason}"
                )
        else:
            lines.append("1. PAKAI DULU: Tidak ada batch kritis/mendekati kedaluwarsa.")

        lines.append("")
        if priorities.beli_dulu:
            lines.append(f"2. BELI DULU ({len(priorities.beli_dulu)} bahan untuk besok):")
            for item in priorities.beli_dulu[:5]:
                if item.requires_threshold_configuration:
                    lines.append(
                        f"   - {item.product_name}: Perlu konfigurasi batas minimum/target stok."
                    )
                else:
                    lines.append(
                        f"   - {item.product_name}: saran beli "
                        f"{item.recommended_purchase_quantity} {item.purchase_unit} "
                        f"(stok layak besok: {item.usable_stock_for_target_date} {item.base_unit})."
                    )
        else:
            lines.append("2. BELI DULU: Stok layak pakai besok mencukupi batas minimum.")

        lines.append("")
        if priorities.harga_naik:
            lines.append(f"3. HARGA NAIK ({len(priorities.harga_naik)} peringatan pemasok sama):")
            for alert in priorities.harga_naik[:5]:
                lines.append(
                    f"   - {alert.product_name} ({alert.supplier_name or '-'}): "
                    f"Rp{alert.previous_unit_price:,.0f} -> Rp{alert.current_unit_price:,.0f}/"
                    f"{alert.normalized_unit} (+{alert.change_percentage}%)"
                )
        else:
            lines.append("3. HARGA NAIK: Tidak ada kenaikan harga pemasok yang perlu ditinjau.")

        return DailySummaryTemplateResponse(
            store_id=store_id,
            as_of_date=priorities.as_of_date,
            target_date=priorities.target_date,
            generated_by="deterministic_template_engine",
            summary_text="\n".join(lines),
            pakai_dulu_count=len(priorities.pakai_dulu),
            beli_dulu_count=len(priorities.beli_dulu),
            harga_naik_count=len(priorities.harga_naik),
        )

    def build_whatsapp_share_link(
        self,
        store_id: uuid.UUID,
        list_id: uuid.UUID,
        *,
        phone: str | None = None,
    ) -> ShoppingListWhatsAppShareResponse:
        """Generate a manual wa.me click-to-chat URL for a shopping list (zero auto-send)."""
        stmt = (
            select(ShoppingList)
            .options(
                selectinload(ShoppingList.items).selectinload(ShoppingListItem.preferred_supplier)
            )
            .where(
                ShoppingList.store_id == store_id,
                ShoppingList.id == list_id,
            )
        )
        sl = self._session.scalars(stmt).first()
        if sl is None:
            raise NotFoundError("Daftar belanja tidak ditemukan.")

        active_items = [it for it in sl.items if it.status != "cancelled"]
        if not active_items:
            raise ValidationAppError(
                "Daftar belanja kosong; tambahkan minimal satu bahan sebelum dibagikan."
            )

        has_missing_prices = any(it.estimated_unit_price is None for it in active_items)
        lines: list[str] = [
            f"*Daftar Belanja Kulakan — {sl.title}*",
            f"Nomor: {sl.list_number}",
        ]
        if sl.planned_for_date is not None:
            lines.append(f"Rencana belanja: {sl.planned_for_date.isoformat()}")
        lines.append("")

        computed_total = Decimal("0.00")
        for idx, it in enumerate(active_items, start=1):
            qty_str = f"{it.planned_quantity.normalize()}"
            sup_str = f" [{it.preferred_supplier.name}]" if it.preferred_supplier else ""
            if it.estimated_unit_price is not None:
                sub = (it.estimated_unit_price * it.planned_quantity).quantize(
                    _TWO_DEC, rounding=ROUND_HALF_UP
                )
                computed_total += sub
                lines.append(
                    f"{idx}. {it.item_name_snapshot}: {qty_str} {it.unit}{sup_str} "
                    f"(est. Rp{sub:,.0f})"
                )
            else:
                lines.append(
                    f"{idx}. {it.item_name_snapshot}: {qty_str} {it.unit}{sup_str} "
                    "(harga belum tersedia)"
                )

        lines.append("")
        if has_missing_prices:
            lines.append(
                "Catatan: Sebagian bahan belum memiliki harga pembanding, "
                "sehingga total estimasi tidak ditampilkan."
            )
        else:
            lines.append(f"Estimasi total belanja: Rp{computed_total:,.0f}")
        lines.append("Dikirim manual oleh pemilik melalui Kulakan.")

        message_text = "\n".join(lines)
        sanitized_phone = _sanitize_phone_for_wa(phone)
        encoded = quote(message_text, safe="")
        wa_url = (
            f"https://wa.me/{sanitized_phone}?text={encoded}"
            if sanitized_phone
            else f"https://wa.me/?text={encoded}"
        )

        return ShoppingListWhatsAppShareResponse(
            shopping_list_id=sl.id,
            list_number=sl.list_number,
            title=sl.title,
            target_phone=sanitized_phone,
            message_text=message_text,
            whatsapp_url=wa_url,
            item_count=len(active_items),
            has_missing_prices=has_missing_prices,
            auto_sent=False,
            uses_whatsapp_api=False,
            manual_share_note=(
                "Tautan wa.me dibuka secara manual oleh pemilik di WhatsApp; Kulakan tidak "
                "mengirim pesan otomatis atau memanggil WhatsApp Business API untuk fitur ini."
            ),
        )

    def _load_confirmed_incoming_stock(
        self,
        store_id: uuid.UUID,
        product_map: dict[uuid.UUID, Product],
    ) -> dict[uuid.UUID, int]:
        if not product_map:
            return {}
        rows = (
            self._session.execute(
                select(PurchaseItem)
                .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
                .where(
                    Purchase.store_id == store_id,
                    Purchase.status == "confirmed",
                    Purchase.inventory_posting_status != "posted_to_inventory",
                    PurchaseItem.product_id.in_(list(product_map.keys())),
                    PurchaseItem.mapping_status == "mapped",
                    PurchaseItem.inventory_batch_id.is_(None),
                )
            )
            .scalars()
            .all()
        )

        totals: dict[uuid.UUID, int] = {}
        for pi in rows:
            if pi.product_id is None:
                continue
            prod = product_map.get(pi.product_id)
            if prod is None:
                continue
            try:
                factor = resolve_exact_conversion_factor(
                    pi.unit,
                    prod.unit,
                    pack_size=pi.pack_size or prod.default_purchase_pack_size,
                )
            except InvalidInventoryDataError:
                continue
            qty_base = int(
                (Decimal(pi.quantity) * factor).to_integral_value(rounding=ROUND_HALF_UP)
            )
            totals[prod.id] = totals.get(prod.id, 0) + qty_base
        return totals

    @staticmethod
    def _to_purchase_unit(
        *,
        recommended_base: int,
        base_unit: str,
        purchase_unit: str,
        pack_size: Decimal | None,
    ) -> tuple[Decimal, Decimal]:
        if recommended_base <= 0:
            return Decimal("0"), Decimal("1")
        if normalize_unit(base_unit) == normalize_unit(purchase_unit):
            return Decimal(recommended_base), Decimal("1")
        try:
            factor = resolve_exact_conversion_factor(
                purchase_unit,
                base_unit,
                pack_size=pack_size,
            )
        except InvalidInventoryDataError:
            return Decimal(recommended_base), Decimal("1")
        if factor <= 0:
            return Decimal(recommended_base), Decimal("1")
        qty = (Decimal(recommended_base) / factor).to_integral_value(rounding=ROUND_CEILING)
        return qty, factor
