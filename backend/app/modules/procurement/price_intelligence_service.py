"""Phase 7 Supplier Price Intelligence & Deduplicated Price Change Alerts."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security.tokens import ensure_utc
from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.consignment_shipment import ConsignmentShipment
from app.db.models.procurement import PriceChangeAlert
from app.db.models.product import Product
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.supplier import Supplier
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.units import normalize_unit, resolve_exact_conversion_factor
from app.modules.procurement.schemas import (
    PriceAlertListResponse,
    PriceAlertStatus,
    PriceAlertUpdateRequest,
    PriceChangeAlertResponse,
    PriceHistoryPointResponse,
    ProductPriceHistoryResponse,
    SupplierComparisonResponse,
    SupplierPriceComparisonRow,
)
from app.shared.exceptions.base import NotFoundError

_TWO_DEC = Decimal("0.01")
_DEFAULT_ALERT_THRESHOLD_PCT = Decimal("5.00")
_HIGH_SEVERITY_THRESHOLD_PCT = Decimal("15.00")


@dataclass(frozen=True)
class NormalizedPricePoint:
    purchase: Purchase
    item: PurchaseItem
    supplier_name: str | None
    normalized_unit: str
    normalized_unit_price: Decimal | None
    comparable: bool
    incomparable_reason: str | None


class PriceIntelligenceService:
    """Computes comparable unit-normalized supplier price history, comparisons, and alerts."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_product_price_history(
        self,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
        *,
        supplier_id: uuid.UUID | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> ProductPriceHistoryResponse:
        product = self._get_product(store_id, product_id)
        points = self._load_normalized_points(store_id, product)
        if supplier_id is not None:
            points = [p for p in points if p.purchase.supplier_id == supplier_id]
        if date_from is not None:
            points = [
                p
                for p in points
                if (p.purchase.transaction_date or ensure_utc(p.purchase.created_at).date())
                >= date_from
            ]
        if date_to is not None:
            points = [
                p
                for p in points
                if (p.purchase.transaction_date or ensure_utc(p.purchase.created_at).date())
                <= date_to
            ]

        comparable_points = [
            p for p in points if p.comparable and p.normalized_unit_price is not None
        ]
        latest = comparable_points[-1] if comparable_points else None
        latest_price = latest.normalized_unit_price if latest else None

        prev_same: NormalizedPricePoint | None = None
        prev_cross: NormalizedPricePoint | None = None

        if latest is not None:
            for candidate in reversed(comparable_points[:-1]):
                if (
                    prev_same is None
                    and latest.purchase.supplier_id is not None
                    and candidate.purchase.supplier_id == latest.purchase.supplier_id
                ):
                    prev_same = candidate
                if (
                    prev_cross is None
                    and latest.purchase.supplier_id is not None
                    and candidate.purchase.supplier_id is not None
                    and candidate.purchase.supplier_id != latest.purchase.supplier_id
                ):
                    prev_cross = candidate
                if prev_same is not None and prev_cross is not None:
                    break

        same_delta, same_pct = self._calc_delta(
            latest_price,
            prev_same.normalized_unit_price if prev_same else None,
        )
        cross_delta, cross_pct = self._calc_delta(
            latest_price,
            prev_cross.normalized_unit_price if prev_cross else None,
        )
        insufficient = prev_same is None
        comparison_note = (
            "Data pembanding belum cukup: dibutuhkan minimal 2 nota pembelian terkonfirmasi "
            "dari pemasok yang sama dengan satuan sebanding untuk mendeteksi kenaikan harga."
            if insufficient
            else "Perbandingan harga dihitung secara deterministik pada pemasok yang sama "
            "dengan satuan terkonversi."
        )

        return ProductPriceHistoryResponse(
            product_id=product.id,
            product_name=product.name,
            base_unit=product.unit,
            latest_normalized_price=latest_price,
            previous_same_supplier_price=(prev_same.normalized_unit_price if prev_same else None),
            same_supplier_delta=same_delta,
            same_supplier_change_pct=same_pct,
            previous_cross_supplier_price=(
                prev_cross.normalized_unit_price if prev_cross else None
            ),
            cross_supplier_delta=cross_delta,
            cross_supplier_change_pct=cross_pct,
            insufficient_comparison_data=insufficient,
            comparison_note=comparison_note,
            points=[
                PriceHistoryPointResponse(
                    purchase_id=p.purchase.id,
                    purchase_item_id=p.item.id,
                    purchase_number=p.purchase.purchase_number,
                    transaction_date=p.purchase.transaction_date,
                    confirmed_at=p.purchase.confirmed_at,
                    supplier_id=p.purchase.supplier_id,
                    supplier_name=p.supplier_name,
                    raw_unit=p.item.unit,
                    raw_quantity=p.item.quantity,
                    pack_size=p.item.pack_size,
                    raw_unit_price=p.item.unit_price or Decimal("0.00"),
                    normalized_unit=p.normalized_unit,
                    normalized_unit_price=p.normalized_unit_price,
                    comparable=p.comparable,
                    incomparable_reason=p.incomparable_reason,
                )
                for p in reversed(points)
            ],
        )

    def get_supplier_comparison(
        self,
        store_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> SupplierComparisonResponse:
        product = self._get_product(store_id, product_id)
        points = self._load_normalized_points(store_id, product)

        grouped: dict[tuple[uuid.UUID | None, str], list[NormalizedPricePoint]] = {}
        for pt in points:
            if not pt.comparable or pt.normalized_unit_price is None:
                continue
            sup_name = pt.supplier_name or "Pemasok Tidak Tercatat"
            key = (pt.purchase.supplier_id, sup_name)
            grouped.setdefault(key, []).append(pt)

        matched_supplier_ids = {sid for sid, _name in grouped if sid is not None}
        shipments_by_sup: dict[uuid.UUID, list[ConsignmentShipment]] = {}
        agreements_by_sup: dict[uuid.UUID, ConsignmentAgreement] = {}
        if matched_supplier_ids:
            processed_shipments = list(
                self._session.scalars(
                    select(ConsignmentShipment)
                    .where(
                        ConsignmentShipment.store_id == store_id,
                        ConsignmentShipment.supplier_id.in_(matched_supplier_ids),
                        ConsignmentShipment.is_demo.is_(False),
                        ConsignmentShipment.status.in_(
                            ("received_full", "received_partial", "rejected")
                        ),
                    )
                    .options(selectinload(ConsignmentShipment.items))
                ).all()
            )
            for shp in processed_shipments:
                shipments_by_sup.setdefault(shp.supplier_id, []).append(shp)

            active_agreements = list(
                self._session.scalars(
                    select(ConsignmentAgreement)
                    .where(
                        ConsignmentAgreement.store_id == store_id,
                        ConsignmentAgreement.supplier_id.in_(matched_supplier_ids),
                        ConsignmentAgreement.status == "active",
                    )
                    .order_by(ConsignmentAgreement.effective_from.desc())
                ).all()
            )
            for agr in active_agreements:
                agreements_by_sup.setdefault(agr.supplier_id, agr)

        rows: list[SupplierPriceComparisonRow] = []
        for (sup_id, sup_name), pts in grouped.items():
            prices = [p.normalized_unit_price for p in pts if p.normalized_unit_price is not None]
            if not prices:
                continue
            avg_price = (sum(prices, Decimal("0")) / Decimal(len(prices))).quantize(
                _TWO_DEC, rounding=ROUND_HALF_UP
            )
            latest_pt = pts[-1]

            delivery_reliability = "unknown"
            quality_rating = "unknown"
            payment_terms = "unknown"
            if sup_id is not None:
                sup_shps = shipments_by_sup.get(sup_id, [])
                if sup_shps:
                    full_cnt = sum(1 for s in sup_shps if s.status == "received_full")
                    part_cnt = sum(1 for s in sup_shps if s.status == "received_partial")
                    rej_cnt = sum(1 for s in sup_shps if s.status == "rejected")
                    tot_shp = len(sup_shps)
                    acc_rate = round(((full_cnt + part_cnt) / tot_shp) * 100.0, 1)
                    delivery_reliability = (
                        f"{acc_rate}% ({full_cnt} penuh, {part_cnt} sebagian, "
                        f"{rej_cnt} ditolak dari {tot_shp} pengiriman)"
                    )

                    tot_acc = sum(it.accepted_quantity for s in sup_shps for it in s.items)
                    tot_dmg = sum(it.damaged_quantity for s in sup_shps for it in s.items)
                    tot_rej = sum(it.rejected_quantity for s in sup_shps for it in s.items)
                    tot_insp = tot_acc + tot_dmg + tot_rej
                    if tot_insp > 0:
                        good_rate = round((tot_acc / tot_insp) * 100.0, 1)
                        quality_rating = (
                            f"{good_rate}% layak ({tot_acc}/{tot_insp} unit; "
                            f"{tot_dmg} rusak, {tot_rej} ditolak)"
                        )

                agr = agreements_by_sup.get(sup_id)
                if agr is not None:
                    tdata = agr.terms_data if isinstance(agr.terms_data, dict) else {}
                    raw_terms = (
                        tdata.get("payment_terms")
                        or tdata.get("settlement_cycle")
                        or agr.terms_summary
                    )
                    if isinstance(raw_terms, str) and raw_terms.strip():
                        payment_terms = raw_terms.strip()[:160]

            rows.append(
                SupplierPriceComparisonRow(
                    supplier_id=sup_id,
                    supplier_name=sup_name,
                    sample_count=len(prices),
                    latest_normalized_price=latest_pt.normalized_unit_price or Decimal("0.00"),
                    min_normalized_price=min(prices),
                    max_normalized_price=max(prices),
                    avg_normalized_price=avg_price,
                    last_purchase_date=latest_pt.purchase.transaction_date,
                    delivery_reliability=delivery_reliability,
                    quality_rating=quality_rating,
                    payment_terms=payment_terms,
                )
            )

        rows.sort(key=lambda r: (r.latest_normalized_price, r.avg_normalized_price))
        return SupplierComparisonResponse(
            product_id=product.id,
            product_name=product.name,
            base_unit=product.unit,
            note=(
                "Perbandingan mencakup nota pembelian terkonfirmasi bersatuan sebanding. "
                "Indikator ketepatan kirim, kualitas, dan termin dihitung otomatis dari riwayat "
                "penerimaan fisik & perjanjian aktif bila tersedia "
                "(berstatus 'unknown' bila belum ada)."
            ),
            suppliers=rows,
        )

    def evaluate_price_alerts(
        self,
        store_id: uuid.UUID,
        *,
        threshold_pct: Decimal = _DEFAULT_ALERT_THRESHOLD_PCT,
    ) -> PriceAlertListResponse:
        """Scan confirmed purchases for comparable price shifts and upsert deduplicated alerts."""
        products = list(
            self._session.scalars(
                select(Product).where(
                    Product.store_id == store_id,
                    Product.status == "active",
                )
            ).all()
        )

        existing_keys = set(
            self._session.scalars(
                select(PriceChangeAlert.dedup_key).where(PriceChangeAlert.store_id == store_id)
            ).all()
        )

        created_any = False
        for prod in products:
            points = [
                p
                for p in self._load_normalized_points(store_id, prod)
                if p.comparable and p.normalized_unit_price is not None
            ]
            if len(points) < 2:
                continue

            # Phase 13 Section E: Price-change alerts are generated STRICTLY for same_supplier
            # (with explicit non-null supplier_id) so cross-supplier differences never trigger
            # false price-increase alarms. Cross-supplier comparison remains read-only in
            # GET /supplier-comparison/{product_id}.
            by_supplier: dict[uuid.UUID, list[NormalizedPricePoint]] = {}
            for pt in points:
                if pt.purchase.supplier_id is None:
                    continue
                by_supplier.setdefault(pt.purchase.supplier_id, []).append(pt)

            for sup_id, sup_pts in by_supplier.items():
                if len(sup_pts) < 2:
                    continue
                prev_pt = sup_pts[-2]
                curr_pt = sup_pts[-1]
                created_any |= self._maybe_create_alert(
                    store_id=store_id,
                    product=prod,
                    supplier_id=sup_id,
                    scope="same_supplier",
                    prev_pt=prev_pt,
                    curr_pt=curr_pt,
                    threshold_pct=threshold_pct,
                    existing_keys=existing_keys,
                )

        if created_any:
            self._session.commit()
            self._session.expire_all()

        return self.list_price_alerts(store_id)

    def list_price_alerts(
        self,
        store_id: uuid.UUID,
        *,
        status: PriceAlertStatus | None = None,
        limit: int = 50,
    ) -> PriceAlertListResponse:
        stmt = (
            select(PriceChangeAlert)
            .options(
                selectinload(PriceChangeAlert.product),
                selectinload(PriceChangeAlert.supplier),
            )
            .where(PriceChangeAlert.store_id == store_id)
            .order_by(PriceChangeAlert.created_at.desc())
        )
        if status is not None:
            stmt = stmt.where(PriceChangeAlert.status == status.value)

        rows = list(self._session.scalars(stmt.limit(limit)).all())
        open_count = sum(
            1
            for r in self._session.scalars(
                select(PriceChangeAlert.id).where(
                    PriceChangeAlert.store_id == store_id,
                    PriceChangeAlert.status == "open",
                )
            ).all()
        )
        return PriceAlertListResponse(
            items=[self._serialize_alert(r) for r in rows],
            total=len(rows),
            open_count=open_count,
        )

    def update_price_alert(
        self,
        store_id: uuid.UUID,
        alert_id: uuid.UUID,
        payload: PriceAlertUpdateRequest,
        *,
        actor_user_id: uuid.UUID,
    ) -> PriceChangeAlertResponse:
        alert = self._session.scalar(
            select(PriceChangeAlert)
            .options(
                selectinload(PriceChangeAlert.product),
                selectinload(PriceChangeAlert.supplier),
            )
            .where(
                PriceChangeAlert.store_id == store_id,
                PriceChangeAlert.id == alert_id,
            )
        )
        if alert is None:
            raise NotFoundError("Peringatan perubahan harga tidak ditemukan.")

        alert.status = payload.status.value
        if payload.note is not None:
            alert.note = payload.note.strip() or None
        if payload.status in (PriceAlertStatus.ACKNOWLEDGED, PriceAlertStatus.DISMISSED):
            alert.acknowledged_by = actor_user_id
            alert.acknowledged_at = datetime.now(UTC)
        else:
            alert.acknowledged_by = None
            alert.acknowledged_at = None

        self._session.commit()
        self._session.expire_all()
        refreshed = self._session.scalar(
            select(PriceChangeAlert)
            .options(
                selectinload(PriceChangeAlert.product),
                selectinload(PriceChangeAlert.supplier),
            )
            .where(PriceChangeAlert.id == alert_id)
        )
        assert refreshed is not None
        return self._serialize_alert(refreshed)

    def get_latest_normalized_prices_by_product(
        self,
        store_id: uuid.UUID,
        products: list[Product],
    ) -> dict[uuid.UUID, tuple[Decimal, str]]:
        """Return latest comparable normalized price per base unit in one batched SQL query."""
        if not products:
            return {}
        product_map = {p.id: p for p in products}
        rows = self._session.execute(
            select(PurchaseItem, Purchase, Supplier.name)
            .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
            .outerjoin(Supplier, Supplier.id == Purchase.supplier_id)
            .where(
                Purchase.store_id == store_id,
                Purchase.status == "confirmed",
                PurchaseItem.product_id.in_(list(product_map.keys())),
                PurchaseItem.mapping_status == "mapped",
                PurchaseItem.unit_price.is_not(None),
            )
            .order_by(
                Purchase.transaction_date.asc(),
                Purchase.confirmed_at.asc(),
                Purchase.created_at.asc(),
                PurchaseItem.line_number.asc(),
            )
        ).all()

        grouped: dict[uuid.UUID, list[NormalizedPricePoint]] = {}
        for item, purchase, supplier_name in rows:
            if item.product_id is None or item.unit_price is None:
                continue
            prod = product_map.get(item.product_id)
            if prod is None:
                continue
            normalized_price, comparable, reason = self._normalize_unit_price(
                raw_unit_price=item.unit_price,
                source_unit=item.unit,
                base_unit=prod.unit,
                pack_size=item.pack_size,
            )
            if not comparable or normalized_price is None:
                continue
            grouped.setdefault(prod.id, []).append(
                NormalizedPricePoint(
                    purchase=purchase,
                    item=item,
                    supplier_name=supplier_name or purchase.supplier_name_snapshot,
                    normalized_unit=prod.unit,
                    normalized_unit_price=normalized_price,
                    comparable=True,
                    incomparable_reason=reason,
                )
            )

        result: dict[uuid.UUID, tuple[Decimal, str]] = {}
        for pid, pts in grouped.items():
            pts.sort(
                key=lambda p: (
                    p.purchase.transaction_date or ensure_utc(p.purchase.created_at).date(),
                    ensure_utc(p.purchase.confirmed_at or p.purchase.created_at),
                    p.item.line_number,
                )
            )
            latest = pts[-1]
            assert latest.normalized_unit_price is not None
            sup = latest.supplier_name or "Pembelian terakhir"
            result[pid] = (
                latest.normalized_unit_price,
                f"Nota {latest.purchase.purchase_number} ({sup})",
            )
        return result

    def _maybe_create_alert(
        self,
        *,
        store_id: uuid.UUID,
        product: Product,
        supplier_id: uuid.UUID | None,
        scope: str,
        prev_pt: NormalizedPricePoint,
        curr_pt: NormalizedPricePoint,
        threshold_pct: Decimal,
        existing_keys: set[str],
    ) -> bool:
        prev_price = prev_pt.normalized_unit_price
        curr_price = curr_pt.normalized_unit_price
        if prev_price is None or curr_price is None or prev_price <= 0:
            return False

        delta, pct = self._calc_delta(curr_price, prev_price)
        if delta is None or pct is None or abs(pct) < threshold_pct:
            return False

        dedup_key = f"{scope}:{product.id}:{prev_pt.item.id}:{curr_pt.item.id}"
        if dedup_key in existing_keys:
            return False

        direction = "increase" if delta > 0 else "decrease"
        if direction == "increase" and abs(pct) >= _HIGH_SEVERITY_THRESHOLD_PCT:
            severity = "high"
        elif direction == "increase":
            severity = "warning"
        else:
            severity = "info"

        alert = PriceChangeAlert(
            store_id=store_id,
            product_id=product.id,
            supplier_id=supplier_id,
            comparison_scope=scope,
            baseline_purchase_item_id=prev_pt.item.id,
            latest_purchase_item_id=curr_pt.item.id,
            normalized_unit=product.unit,
            previous_unit_price=prev_price,
            current_unit_price=curr_price,
            price_delta=delta,
            change_percentage=pct,
            direction=direction,
            severity=severity,
            status="open",
            dedup_key=dedup_key,
        )
        self._session.add(alert)
        existing_keys.add(dedup_key)
        return True

    def _load_normalized_points(
        self,
        store_id: uuid.UUID,
        product: Product,
    ) -> list[NormalizedPricePoint]:
        rows = self._session.execute(
            select(PurchaseItem, Purchase, Supplier.name)
            .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
            .outerjoin(Supplier, Supplier.id == Purchase.supplier_id)
            .where(
                Purchase.store_id == store_id,
                Purchase.status == "confirmed",
                PurchaseItem.product_id == product.id,
                PurchaseItem.mapping_status == "mapped",
                PurchaseItem.unit_price.is_not(None),
            )
            .order_by(
                Purchase.transaction_date.asc(),
                Purchase.confirmed_at.asc(),
                Purchase.created_at.asc(),
                PurchaseItem.line_number.asc(),
            )
        ).all()

        points: list[NormalizedPricePoint] = []
        base_unit = product.unit
        for item, purchase, supplier_name in rows:
            raw_price = item.unit_price
            if raw_price is None:
                continue
            normalized_price, comparable, reason = self._normalize_unit_price(
                raw_unit_price=raw_price,
                source_unit=item.unit,
                base_unit=base_unit,
                pack_size=item.pack_size,
            )
            points.append(
                NormalizedPricePoint(
                    purchase=purchase,
                    item=item,
                    supplier_name=supplier_name or purchase.supplier_name_snapshot,
                    normalized_unit=base_unit,
                    normalized_unit_price=normalized_price,
                    comparable=comparable,
                    incomparable_reason=reason,
                )
            )
        # Ensure deterministic chronological sort even when SQLite returns NULL dates first
        points.sort(
            key=lambda p: (
                p.purchase.transaction_date or ensure_utc(p.purchase.created_at).date(),
                ensure_utc(p.purchase.confirmed_at or p.purchase.created_at),
                p.item.line_number,
            )
        )
        return points

    @staticmethod
    def _normalize_unit_price(
        *,
        raw_unit_price: Decimal,
        source_unit: str,
        base_unit: str,
        pack_size: Decimal | None,
    ) -> tuple[Decimal | None, bool, str | None]:
        src_norm = normalize_unit(source_unit)
        base_norm = normalize_unit(base_unit)
        if src_norm == base_norm:
            return raw_unit_price.quantize(_TWO_DEC, rounding=ROUND_HALF_UP), True, None
        try:
            factor = resolve_exact_conversion_factor(
                source_unit,
                base_unit,
                pack_size=pack_size,
            )
        except InvalidInventoryDataError as exc:
            return None, False, str(exc)

        if factor <= 0:
            return None, False, "Faktor konversi satuan tidak valid."
        normalized = (raw_unit_price / factor).quantize(_TWO_DEC, rounding=ROUND_HALF_UP)
        return normalized, True, None

    @staticmethod
    def _calc_delta(
        current: Decimal | None,
        previous: Decimal | None,
    ) -> tuple[Decimal | None, Decimal | None]:
        if current is None or previous is None or previous <= 0:
            return None, None
        delta = (current - previous).quantize(_TWO_DEC, rounding=ROUND_HALF_UP)
        pct = ((delta / previous) * Decimal("100")).quantize(_TWO_DEC, rounding=ROUND_HALF_UP)
        return delta, pct

    def _get_product(self, store_id: uuid.UUID, product_id: uuid.UUID) -> Product:
        prod = self._session.scalar(
            select(Product).where(Product.store_id == store_id, Product.id == product_id)
        )
        if prod is None:
            raise NotFoundError("Produk/bahan baku tidak ditemukan.")
        return prod

    @staticmethod
    def _serialize_alert(alert: PriceChangeAlert) -> PriceChangeAlertResponse:
        return PriceChangeAlertResponse(
            id=alert.id,
            product_id=alert.product_id,
            product_name=alert.product.name if alert.product else "-",
            supplier_id=alert.supplier_id,
            supplier_name=alert.supplier.name if alert.supplier else None,
            comparison_scope=alert.comparison_scope,
            baseline_purchase_item_id=alert.baseline_purchase_item_id,
            latest_purchase_item_id=alert.latest_purchase_item_id,
            normalized_unit=alert.normalized_unit,
            previous_unit_price=alert.previous_unit_price,
            current_unit_price=alert.current_unit_price,
            price_delta=alert.price_delta,
            change_percentage=alert.change_percentage,
            direction=alert.direction,
            severity=alert.severity,
            status=PriceAlertStatus(alert.status),
            acknowledged_at=alert.acknowledged_at,
            note=alert.note,
            created_at=alert.created_at,
        )
