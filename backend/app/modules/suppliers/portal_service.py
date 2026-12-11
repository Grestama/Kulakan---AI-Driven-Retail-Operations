"""Isolated Supplier Tracking Portal & Safe QR Identity Gate Service (Phase 13).

Security & data integrity guarantees:
- Strictly read-only for consignment stock, sales, and financial data.
- Filters EVERY database query using ``actor.supplier_id`` and ``actor.store_id`` from the
  server-verified JWT ``AuthContext`` — NEVER trusts client-supplied supplier or store IDs.
- NEVER exposes store-wide revenue, net profit, operating expenses, store-owned COGS,
  other suppliers' data, internal draft reports, or customer payment-method analytics.
- Reuses ``FinancialCalculationEngine`` and ``parse_consignment_terms`` directly so profit-sharing
  estimates match Kulakan's deterministic financial engine without inventing rates.
- Public QR identity lookup reveals ONLY minimal non-sensitive identity metadata and explicitly
  requires authenticated supplier verification before any tracking/financial data is served.
"""

import contextlib
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.security.audit_events import emit_security_event
from app.core.security.dependencies import AuthContext
from app.core.security.permissions import Permission, UserRole
from app.core.security.tokens import ensure_utc
from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.consignment_receipt import ConsignmentReceipt
from app.db.models.financial import (
    FinancialReport,
    FinancialReportRevision,
    SupplierSettlementStatement,
)
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.notification import Notification
from app.db.models.sale import Sale
from app.db.models.stock_movement import StockMovement
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.integrations.supplier_qr.validator import (
    mask_qr_code_id,
    parse_supplier_qr_payload,
)
from app.modules.audit.service import AuditService
from app.modules.financial.calculation_engine import (
    MAX_REPORT_PERIOD_DAYS,
    FinancialCalculationEngine,
)
from app.modules.financial.consignment_rules import parse_consignment_terms, quantize_money
from app.modules.financial.enums import FinancialReportStatus, SettlementStatus
from app.modules.financial.exceptions import (
    InvalidFinancialStateError,
    SettlementStatementNotFoundError,
)
from app.modules.financial.schemas import DisputeSettlementRequest, SupplierSettlementResponse
from app.modules.financial.serializers import to_settlement_response
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    DEFAULT_EXPIRY_WARNING_DAYS,
    classify_expiry_state,
    get_business_today,
    resolve_timezone,
)
from app.modules.notifications.enums import NotificationSeverity, NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.products.validators import clean_display_text
from app.modules.suppliers.exceptions import (
    InvalidSupplierDataError,
    RevokedSupplierQRError,
    SupplierInactiveError,
    SupplierProductNotFoundError,
    SupplierQRNotFoundError,
)
from app.modules.suppliers.portal_schemas import (
    PublicSupplierQRIdentityResponse,
    SupplierPortalActivityItem,
    SupplierPortalAgreementItem,
    SupplierPortalBatchItem,
    SupplierPortalHeaderResponse,
    SupplierPortalKPIResponse,
    SupplierPortalMovementItem,
    SupplierPortalOverviewResponse,
    SupplierPortalPeriodPreset,
    SupplierPortalProductDetailResponse,
    SupplierPortalProductItem,
    SupplierPortalProductLifecycleResponse,
    SupplierPortalReceiptItem,
    SupplierPortalReceiptLineItem,
    SupplierPortalSaleLineItem,
    SupplierPortalSettlementItem,
    VerifyMySupplierQRResponse,
)
from app.modules.suppliers.repository import SupplierRepository
from app.modules.suppliers.validators import CooperationStatus, RelationshipStatus
from app.shared.exceptions.base import ForbiddenError

SUPPLIER_PORTAL_DISCLAIMER = (
    "Estimasi hak bagi hasil berjalan dihitung dari transaksi penjualan lunas terverifikasi "
    "sesuai perjanjian konsinyasi yang tercatat dan bukan merupakan bukti pembayaran telah "
    "diterima. Nilai final mengacu pada statement bagi hasil yang telah disetujui dan dibayarkan "
    "oleh Pemilik Toko."
)

_SUPPLIER_VISIBLE_AGREEMENT_STATUSES = ("active", "suspended", "expired", "terminated")
_SUPPLIER_VISIBLE_SETTLEMENT_STATUSES = (
    SettlementStatus.READY_FOR_SETTLEMENT.value,
    SettlementStatus.SETTLED.value,
    SettlementStatus.DISPUTED.value,
)


def resolve_supplier_portal_period(
    *,
    preset: SupplierPortalPeriodPreset,
    timezone_name: str,
    start_date: date | None = None,
    end_date: date | None = None,
    as_of_date: date | None = None,
) -> tuple[date, date, datetime, datetime]:
    """Resolve store-local supplier period preset into inclusive dates & UTC half-open bounds."""
    biz_today = as_of_date or get_business_today(timezone_name)

    if preset == SupplierPortalPeriodPreset.TODAY:
        p_start, p_end = biz_today, biz_today
    elif preset == SupplierPortalPeriodPreset.LAST_7_DAYS:
        p_start, p_end = biz_today - timedelta(days=6), biz_today
    elif preset == SupplierPortalPeriodPreset.CURRENT_MONTH:
        p_start, p_end = biz_today.replace(day=1), biz_today
    elif preset == SupplierPortalPeriodPreset.CURRENT_YEAR:
        p_start, p_end = biz_today.replace(month=1, day=1), biz_today
    else:
        if start_date is None or end_date is None:
            raise InvalidSupplierDataError(
                "Periode 'custom' wajib menyertakan parameter start_date dan end_date."
            )
        if end_date < start_date:
            raise InvalidSupplierDataError("end_date tidak boleh lebih awal dari start_date.")
        if (end_date - start_date).days + 1 > MAX_REPORT_PERIOD_DAYS:
            raise InvalidSupplierDataError(
                f"Rentang periode maksimal {MAX_REPORT_PERIOD_DAYS} hari."
            )
        p_start, p_end = start_date, end_date

    tz = resolve_timezone(timezone_name)
    start_utc = datetime.combine(p_start, time.min, tzinfo=tz).astimezone(UTC)
    end_utc = datetime.combine(p_end + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
    return p_start, p_end, start_utc, end_utc


class SupplierPortalService:
    """Service serving isolated read-only Supplier Tracking Portal & QR verification flows."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = SupplierRepository(session)
        self._audit = AuditService(session)
        self._fin_engine = FinancialCalculationEngine(session)

    def _require_linked_supplier(self, actor: AuthContext) -> tuple[Supplier, Store]:
        """Ensure caller is an authenticated `supplier` user bound to an active store."""
        if (
            actor.role != UserRole.SUPPLIER
            or not actor.has_permission(Permission.CONSIGNMENT_READ_OWN)
            or actor.supplier_id is None
            or actor.store_id is None
        ):
            emit_security_event(
                "supplier_portal.access_denied",
                outcome="denied",
                actor_user_id=actor.user_id,
                store_id=actor.store_id,
                session_id=actor.session_id,
                details={"role": actor.role.value},
            )
            raise ForbiddenError(
                "Hanya akun mitra pemasok yang terhubung yang dapat mengakses Portal Pemasok."
            )

        supplier = self._repo.get_by_id(actor.supplier_id)
        if supplier is None or supplier.user_id != actor.user_id:
            emit_security_event(
                "supplier_portal.ownership_mismatch",
                outcome="denied",
                actor_user_id=actor.user_id,
                session_id=actor.session_id,
                details={"reason": "supplier_binding_invalid"},
            )
            raise ForbiddenError(
                "Profil pemasok untuk akun Anda tidak ditemukan atau tidak sesuai."
            )

        store = self._repo.get_store_by_id(supplier.store_id)
        if store is None or store.status != "active":
            raise ForbiddenError("Toko mitra terkait sedang tidak aktif.")

        return supplier, store

    # ---- Subphase 13.3: Safe QR Identity Resolution & Session Verification ----

    def public_resolve_qr_identity(self, *, raw_payload: str) -> PublicSupplierQRIdentityResponse:
        """Resolve non-sensitive display metadata from a scanned opaque Supplier QR token.

        Never returns database UUIDs, contact PII, sales metrics, or settlement numbers.
        Rejects EMVCo / QRIS payment payloads via ``parse_supplier_qr_payload``.
        """
        parsed = parse_supplier_qr_payload(raw_payload)
        qr_identity = self._repo.get_qr_identity_by_code(parsed.qr_code_id)
        if qr_identity is None:
            return PublicSupplierQRIdentityResponse(
                valid=False,
                status="not_found",
                payload_version=parsed.version,
                message="Identitas QR pemasok tidak ditemukan atau tidak dikenali oleh sistem.",
            )

        if not qr_identity.is_active or qr_identity.revoked_at is not None:
            return PublicSupplierQRIdentityResponse(
                valid=False,
                status="revoked",
                payload_version=parsed.version,
                message=(
                    "Kode QR pemasok ini telah dicabut atau diganti oleh toko. "
                    "Minta kartu QR terbaru dari Pemilik Toko."
                ),
            )

        supplier = self._repo.get_by_id(qr_identity.supplier_id)
        store = self._repo.get_store_by_id(qr_identity.store_id) if supplier is not None else None
        if supplier is None or store is None or store.status != "active":
            return PublicSupplierQRIdentityResponse(
                valid=False,
                status="not_found",
                payload_version=parsed.version,
                message="Identitas QR pemasok tidak tersedia atau toko mitra tidak aktif.",
            )

        if not supplier.qr_is_active or supplier.qr_code_id != qr_identity.qr_code_id:
            return PublicSupplierQRIdentityResponse(
                valid=False,
                status="revoked",
                payload_version=parsed.version,
                message=(
                    "Kode QR pemasok ini sudah tidak aktif karena telah diterbitkan ulang "
                    "atau dicabut oleh toko."
                ),
            )

        if supplier.cooperation_status != CooperationStatus.ACTIVE.value:
            return PublicSupplierQRIdentityResponse(
                valid=False,
                status="inactive",
                payload_version=parsed.version,
                cooperation_status=CooperationStatus(supplier.cooperation_status),
                message=(
                    "Status kemitraan pemasok sedang nonaktif atau ditangguhkan. "
                    "Hubungi Pemilik Toko untuk informasi lebih lanjut."
                ),
            )

        has_account = supplier.user_id is not None
        message = (
            "Identitas QR valid. Silakan masuk dengan akun mitra pemasok Anda untuk "
            "memverifikasi akses sebelum melihat data konsinyasi."
            if has_account
            else (
                "Identitas QR valid, namun akun portal pemasok belum diaktifkan. "
                "Hubungi Pemilik Toko untuk menautkan akun login Anda."
            )
        )
        return PublicSupplierQRIdentityResponse(
            valid=True,
            status="active",
            payload_version=parsed.version,
            store_name=store.name,
            supplier_name=supplier.name,
            supplier_code=supplier.supplier_code,
            cooperation_status=CooperationStatus(supplier.cooperation_status),
            has_portal_account=has_account,
            message=message,
        )

    def verify_my_qr(
        self,
        actor: AuthContext,
        *,
        raw_payload: str,
    ) -> VerifyMySupplierQRResponse:
        """Verify a scanned active Supplier QR belongs specifically to the logged-in supplier."""
        supplier, store = self._require_linked_supplier(actor)
        parsed = parse_supplier_qr_payload(raw_payload)
        qr_identity = self._repo.get_qr_identity_by_code(parsed.qr_code_id)

        if qr_identity is None:
            raise SupplierQRNotFoundError("Kode QR pemasok tidak ditemukan.")

        if qr_identity.supplier_id != supplier.id or qr_identity.store_id != supplier.store_id:
            emit_security_event(
                "supplier_portal.qr_cross_supplier_blocked",
                outcome="denied",
                actor_user_id=actor.user_id,
                store_id=supplier.store_id,
                session_id=actor.session_id,
                details={
                    "actor_supplier_id": str(supplier.id),
                    "qr_id_masked": mask_qr_code_id(parsed.qr_code_id),
                },
            )
            raise ForbiddenError(
                "Kode QR ini bukan milik akun mitra pemasok yang sedang masuk. "
                "Demi keamanan, Anda hanya dapat mengakses data konsinyasi milik sendiri."
            )

        if (
            not qr_identity.is_active
            or qr_identity.revoked_at is not None
            or not supplier.qr_is_active
            or supplier.qr_code_id != qr_identity.qr_code_id
        ):
            raise RevokedSupplierQRError(
                "Kode QR identitas Anda telah dicabut atau diganti. Gunakan QR terbaru dari toko."
            )

        if supplier.cooperation_status != CooperationStatus.ACTIVE.value:
            raise SupplierInactiveError("Status kemitraan Anda sedang nonaktif atau ditangguhkan.")

        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=actor.user_id,
            action="supplier.qr_portal_verified",
            entity_type="supplier_qr",
            entity_id=qr_identity.id,
            metadata={
                "supplier_id": str(supplier.id),
                "qr_id_masked": mask_qr_code_id(qr_identity.qr_code_id),
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()

        return VerifyMySupplierQRResponse(
            supplier_code=supplier.supplier_code,
            supplier_name=supplier.name,
            store_name=store.name,
            qr_is_active=True,
            message=(
                f"Identitas QR terverifikasi untuk {supplier.name}. "
                "Selamat datang di Portal Pemasok."
            ),
        )

    # ---- Subphases 13.4, 13.5, 13.6: Read-Only Isolated Portal Aggregation ----

    def _load_supplier_dataset(
        self,
        *,
        supplier: Supplier,
        store: Store,
        user_id: uuid.UUID,
        period_start: date,
        period_end: date,
        start_utc: datetime,
        end_utc: datetime,
        biz_today: date,
    ) -> dict:
        store_id = supplier.store_id
        supplier_id = supplier.id
        warning_days = store.expiry_warning_days or DEFAULT_EXPIRY_WARNING_DAYS

        # 1. Supplier-product links
        product_links = self._repo.list_supplier_products(supplier_id, active_only=False)

        # 2. All own consignment InventoryBatches (single source of truth for remaining stock)
        batches_stmt = (
            select(InventoryBatch)
            .options(
                selectinload(InventoryBatch.product),
                selectinload(InventoryBatch.consignment_receipt),
            )
            .where(
                InventoryBatch.store_id == store_id,
                InventoryBatch.supplier_id == supplier_id,
                InventoryBatch.source_type == "consignment",
            )
            .order_by(InventoryBatch.received_at.desc(), InventoryBatch.batch_code.asc())
        )
        batches = list(self._session.scalars(batches_stmt).all())
        batch_by_id = {b.id: b for b in batches}
        batch_by_receipt_item_id = {
            b.consignment_receipt_item_id: b
            for b in batches
            if b.consignment_receipt_item_id is not None
        }

        # 3. Immutable StockMovement ledger strictly for this supplier's batches
        movements_stmt = (
            select(StockMovement)
            .where(
                StockMovement.store_id == store_id,
                StockMovement.supplier_id == supplier_id,
            )
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        )
        movements = list(self._session.scalars(movements_stmt).all())

        # Aggregate movement totals per batch (all-time & in-period)
        batch_totals: dict[uuid.UUID, dict[str, int]] = defaultdict(
            lambda: {"sold": 0, "returned": 0, "damaged": 0, "expired": 0, "other_net": 0}
        )
        prod_period_moves: dict[uuid.UUID, dict[str, int]] = defaultdict(
            lambda: {"sold": 0, "returned": 0, "damaged": 0, "expired": 0}
        )
        prod_all_moves: dict[uuid.UUID, dict[str, int]] = defaultdict(
            lambda: {"sold": 0, "returned": 0, "damaged": 0, "expired": 0, "other_net": 0}
        )

        sale_ids_needed: set[uuid.UUID] = set()
        for mv in movements:
            mv_dt = ensure_utc(mv.created_at)
            in_period = start_utc <= mv_dt < end_utc
            mtype = mv.movement_type
            qty_abs = abs(int(mv.quantity_change))

            if mtype == "sale_deduction":
                batch_totals[mv.batch_id]["sold"] += qty_abs
                prod_all_moves[mv.product_id]["sold"] += qty_abs
                if in_period:
                    prod_period_moves[mv.product_id]["sold"] += qty_abs
                if mv.reference_id:
                    with contextlib.suppress(ValueError):
                        sale_ids_needed.add(uuid.UUID(str(mv.reference_id)))
            elif mtype == "customer_return" and mv.quantity_change > 0:
                batch_totals[mv.batch_id]["sold"] = max(
                    0, batch_totals[mv.batch_id]["sold"] - qty_abs
                )
                prod_all_moves[mv.product_id]["sold"] = max(
                    0, prod_all_moves[mv.product_id]["sold"] - qty_abs
                )
                if in_period:
                    prod_period_moves[mv.product_id]["sold"] = max(
                        0, prod_period_moves[mv.product_id]["sold"] - qty_abs
                    )
            elif mtype == "supplier_return":
                batch_totals[mv.batch_id]["returned"] += qty_abs
                prod_all_moves[mv.product_id]["returned"] += qty_abs
                if in_period:
                    prod_period_moves[mv.product_id]["returned"] += qty_abs
            elif mtype == "damaged":
                batch_totals[mv.batch_id]["damaged"] += qty_abs
                prod_all_moves[mv.product_id]["damaged"] += qty_abs
                if in_period:
                    prod_period_moves[mv.product_id]["damaged"] += qty_abs
            elif mtype == "expired":
                batch_totals[mv.batch_id]["expired"] += qty_abs
                prod_all_moves[mv.product_id]["expired"] += qty_abs
                if in_period:
                    prod_period_moves[mv.product_id]["expired"] += qty_abs
            elif mtype in ("physical_correction", "stock_out"):
                batch_totals[mv.batch_id]["other_net"] += int(mv.quantity_change)
                prod_all_moves[mv.product_id]["other_net"] += int(mv.quantity_change)

        # 4. Confirmed digital consignment receipts (strictly status == 'confirmed')
        receipts_stmt = (
            select(ConsignmentReceipt)
            .options(
                selectinload(ConsignmentReceipt.items),
                selectinload(ConsignmentReceipt.agreement),
            )
            .where(
                ConsignmentReceipt.store_id == store_id,
                ConsignmentReceipt.supplier_id == supplier_id,
                ConsignmentReceipt.status == "confirmed",
            )
            .order_by(
                ConsignmentReceipt.received_at.desc(), ConsignmentReceipt.receipt_number.desc()
            )
        )
        receipts = list(self._session.scalars(receipts_stmt).all())

        # 5. Non-draft consignment agreements for this supplier
        agreements_stmt = (
            select(ConsignmentAgreement)
            .where(
                ConsignmentAgreement.store_id == store_id,
                ConsignmentAgreement.supplier_id == supplier_id,
                ConsignmentAgreement.status.in_(_SUPPLIER_VISIBLE_AGREEMENT_STATUSES),
            )
            .order_by(
                ConsignmentAgreement.effective_from.desc(), ConsignmentAgreement.version.desc()
            )
        )
        agreements = list(self._session.scalars(agreements_stmt).all())

        # 6. Approved profit-sharing settlement statements strictly from APPROVED reports
        settlements_stmt = (
            select(SupplierSettlementStatement)
            .join(
                FinancialReport,
                FinancialReport.id == SupplierSettlementStatement.financial_report_id,
            )
            .where(
                SupplierSettlementStatement.store_id == store_id,
                SupplierSettlementStatement.supplier_id == supplier_id,
                FinancialReport.status == FinancialReportStatus.APPROVED.value,
                SupplierSettlementStatement.status.in_(_SUPPLIER_VISIBLE_SETTLEMENT_STATUSES),
            )
            .order_by(
                SupplierSettlementStatement.period_end.desc(),
                SupplierSettlementStatement.created_at.desc(),
            )
        )
        settlements = list(self._session.scalars(settlements_stmt).all())

        # 7. Deterministic profit-sharing calculation for this supplier ONLY via Phase 11 engine
        fin = self._fin_engine.compute(
            store_id=store_id,
            period_start=period_start,
            period_end=period_end,
            include_inventory_snapshot=False,
        )
        own_settlement = next(
            (st for st in fin.supplier_settlements if st.supplier_id == supplier_id),
            None,
        )
        if own_settlement is not None:
            for line in own_settlement.lines:
                if line.sale_id is not None:
                    sale_ids_needed.add(line.sale_id)

        # Fetch minimal sale metadata ONLY for sales involving this supplier
        sale_meta: dict[uuid.UUID, tuple[str | None, datetime | None]] = {}
        if sale_ids_needed:
            s_rows = self._session.execute(
                select(Sale.id, Sale.transaction_number, Sale.paid_at, Sale.transaction_date).where(
                    Sale.store_id == store_id,
                    Sale.id.in_(list(sale_ids_needed)),
                )
            ).all()
            for sid, trx_num, paid_at, trx_date in s_rows:
                sale_meta[sid] = (trx_num, paid_at or trx_date)

        # 8. Unread notifications strictly for this supplier user
        unread_count = int(
            self._session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.store_id == store_id,
                    Notification.recipient_user_id == user_id,
                    Notification.is_read.is_(False),
                )
            )
            or 0
        )

        # Build serialized batch items
        batch_items: list[SupplierPortalBatchItem] = []
        batches_by_product: dict[uuid.UUID, list[SupplierPortalBatchItem]] = defaultdict(list)
        units_received_total = 0
        units_received_in_period = 0
        units_remaining_active = 0

        for b in batches:
            bt = batch_totals[b.id]
            exp_state, days_until = classify_expiry_state(
                expiry_date=b.expiry_date,
                expiration_status=b.expiration_status,
                reference_date=biz_today,
                threshold_days=warning_days,
            )
            units_received_total += int(b.initial_quantity)
            if start_utc <= ensure_utc(b.received_at) < end_utc:
                units_received_in_period += int(b.initial_quantity)
            if b.status == "active" and exp_state != "expired":
                units_remaining_active += int(b.remaining_quantity)

            item = SupplierPortalBatchItem(
                id=b.id,
                product_id=b.product_id,
                product_name=b.product_name_snapshot,
                unit=b.unit_snapshot,
                batch_code=b.batch_code,
                batch_reference=b.batch_reference,
                receipt_number=(
                    b.consignment_receipt.receipt_number if b.consignment_receipt else None
                ),
                received_at=ensure_utc(b.received_at),
                initial_quantity=int(b.initial_quantity),
                remaining_quantity=int(b.remaining_quantity),
                sold_quantity=bt["sold"],
                returned_quantity=bt["returned"],
                damaged_quantity=bt["damaged"],
                expired_quantity=bt["expired"],
                expiry_date=b.expiry_date,
                expiration_status=b.expiration_status,
                expiry_state=exp_state,
                days_until_expiry=days_until,
                status=b.status,
            )
            batch_items.append(item)
            batches_by_product[b.product_id].append(item)

        # Build sales history slices & per-product financial sums strictly from own_settlement
        sales_items: list[SupplierPortalSaleLineItem] = []
        prod_net_sales: dict[uuid.UUID, Decimal] = defaultdict(lambda: Decimal("0.00"))
        prod_entitlement: dict[uuid.UUID, Decimal] = defaultdict(lambda: Decimal("0.00"))
        if own_settlement is not None:
            for idx, ln in enumerate(own_settlement.lines):
                trx_num, sold_at = (
                    sale_meta.get(ln.sale_id, (None, None))
                    if ln.sale_id is not None
                    else (None, None)
                )
                b_obj = batch_by_id.get(ln.batch_id) if ln.batch_id is not None else None
                prod_net_sales[ln.product_id] += ln.net_amount
                prod_entitlement[ln.product_id] += ln.supplier_share_amount
                sales_items.append(
                    SupplierPortalSaleLineItem(
                        id=str(ln.stock_movement_id or ln.sale_item_id or f"line-{idx}"),
                        sold_at=ensure_utc(sold_at) if sold_at is not None else None,
                        transaction_number=trx_num,
                        product_id=ln.product_id,
                        product_name=ln.product_name_snapshot,
                        batch_code=b_obj.batch_code if b_obj is not None else None,
                        quantity=int(ln.quantity),
                        unit_sale_price=quantize_money(ln.unit_sale_price),
                        gross_amount=quantize_money(ln.gross_amount),
                        net_amount=quantize_money(ln.net_amount),
                        sharing_scheme=ln.sharing_scheme,
                        supplier_rate_pct=ln.supplier_rate_pct,
                        supplier_share_amount=quantize_money(ln.supplier_share_amount),
                        line_type=ln.line_type.value,
                        note=ln.note,
                    )
                )
            sales_items.sort(
                key=lambda x: x.sold_at or datetime.min.replace(tzinfo=UTC),
                reverse=True,
            )

        # Build per-product tracking summaries (union of linked products + historical batches)
        link_by_pid = {lk.product_id: lk for lk in product_links}
        all_pids = sorted(
            set(link_by_pid.keys()) | set(batches_by_product.keys()),
            key=lambda pid: (
                link_by_pid[pid].product.name
                if pid in link_by_pid
                else batches_by_product[pid][0].product_name
            ).lower(),
        )
        product_items: list[SupplierPortalProductItem] = []
        for pid in all_pids:
            lk = link_by_pid.get(pid)
            p_batches = batches_by_product.get(pid, [])
            p_all = prod_all_moves[pid]
            p_per = prod_period_moves[pid]
            first_recv = min((b.received_at for b in p_batches), default=None)
            last_recv = max((b.received_at for b in p_batches), default=None)
            recv_total = sum(b.initial_quantity for b in p_batches)
            recv_period = sum(
                b.initial_quantity for b in p_batches if start_utc <= b.received_at < end_utc
            )
            active_batches = [
                b for b in p_batches if b.status == "active" and b.remaining_quantity > 0
            ]
            sellable_rem = sum(
                b.remaining_quantity for b in active_batches if b.expiry_state != "expired"
            )
            dated_active = sorted(
                [b for b in active_batches if b.expiry_date is not None],
                key=lambda b: b.expiry_date or date.max,
            )
            nearest = (
                dated_active[0] if dated_active else (active_batches[0] if active_batches else None)
            )

            product_items.append(
                SupplierPortalProductItem(
                    product_id=pid,
                    product_name=lk.product.name if lk else p_batches[0].product_name,
                    category=lk.product.category if lk else "Konsinyasi",
                    unit=lk.product.unit if lk else p_batches[0].unit,
                    product_status=lk.product.status if lk else "active",
                    relationship_status=(
                        RelationshipStatus(lk.relationship_status)
                        if lk
                        else RelationshipStatus.ACTIVE
                    ),
                    first_received_at=first_recv,
                    last_received_at=last_recv,
                    units_received_total=recv_total,
                    units_received_in_period=recv_period,
                    units_sold_total=p_all["sold"],
                    units_sold_in_period=p_per["sold"],
                    units_remaining_active=sellable_rem,
                    units_returned_total=p_all["returned"],
                    units_returned_in_period=p_per["returned"],
                    units_damaged_total=p_all["damaged"],
                    units_damaged_in_period=p_per["damaged"],
                    units_expired_total=p_all["expired"],
                    units_expired_in_period=p_per["expired"],
                    active_batch_count=len(active_batches),
                    nearest_expiry_date=nearest.expiry_date if nearest else None,
                    nearest_expiry_state=nearest.expiry_state if nearest else None,
                    days_until_nearest_expiry=nearest.days_until_expiry if nearest else None,
                    estimated_net_sales_in_period=quantize_money(prod_net_sales[pid]),
                    estimated_entitlement_in_period=quantize_money(prod_entitlement[pid]),
                )
            )

        # Build confirmed receipt list enriched with movement-backed batch stats
        receipt_items: list[SupplierPortalReceiptItem] = []
        for rec in receipts:
            lines: list[SupplierPortalReceiptLineItem] = []
            for ri in rec.items:
                b_obj = batch_by_receipt_item_id.get(ri.id)
                bt = batch_totals[b_obj.id] if b_obj is not None else None
                lines.append(
                    SupplierPortalReceiptLineItem(
                        id=ri.id,
                        product_id=ri.product_id,
                        product_name=ri.product_name_snapshot,
                        unit=ri.unit_snapshot,
                        batch_reference=ri.batch_reference,
                        quantity_received=int(ri.quantity),
                        quantity_sold=bt["sold"] if bt else 0,
                        quantity_returned=bt["returned"] if bt else 0,
                        quantity_damaged=bt["damaged"] if bt else 0,
                        quantity_expired=bt["expired"] if bt else 0,
                        quantity_remaining=(
                            int(b_obj.remaining_quantity) if b_obj is not None else int(ri.quantity)
                        ),
                        expiration_date=ri.expiration_date,
                        expiration_status=ri.expiration_status,
                    )
                )
            receipt_items.append(
                SupplierPortalReceiptItem(
                    id=rec.id,
                    receipt_number=rec.receipt_number,
                    agreement_number=rec.agreement.agreement_number if rec.agreement else None,
                    received_at=ensure_utc(rec.received_at),
                    confirmed_at=ensure_utc(rec.confirmed_at) if rec.confirmed_at else None,
                    inventory_posting_status=rec.inventory_posting_status,
                    notes=rec.notes,
                    total_units_received=sum(line.quantity_received for line in lines),
                    items=lines,
                )
            )

        # Build parsed agreements (non-draft only)
        agreement_items: list[SupplierPortalAgreementItem] = []
        for ag in agreements:
            parsed_terms = parse_consignment_terms(ag.terms_data)
            agreement_items.append(
                SupplierPortalAgreementItem(
                    id=ag.id,
                    agreement_number=ag.agreement_number,
                    version=ag.version,
                    status=ag.status,
                    effective_from=ag.effective_from,
                    effective_until=ag.effective_until,
                    terms_summary=ag.terms_summary,
                    sharing_scheme=parsed_terms.scheme,
                    supplier_rate_pct=parsed_terms.supplier_rate_pct,
                    store_rate_pct=parsed_terms.store_rate_pct,
                    default_supplier_unit_price=parsed_terms.default_supplier_unit_price,
                    damage_policy=parsed_terms.damage_policy,
                    return_policy=parsed_terms.return_policy,
                    discount_policy=parsed_terms.discount_policy,
                    is_terms_valid=parsed_terms.is_valid,
                    terms_validation_error=parsed_terms.validation_error,
                )
            )

        # Build approved settlements
        settlement_items: list[SupplierPortalSettlementItem] = []
        for st in settlements:
            settlement_items.append(
                SupplierPortalSettlementItem(
                    id=st.id,
                    statement_number=st.statement_number,
                    period_start=st.period_start,
                    period_end=st.period_end,
                    currency=st.currency,
                    status=st.status,
                    consignment_units_sold=int(st.consignment_units_sold),
                    consignment_units_returned=int(st.consignment_units_returned),
                    consignment_units_damaged=int(st.consignment_units_damaged),
                    gross_consignment_sales=quantize_money(Decimal(st.gross_consignment_sales)),
                    discount_adjustment=quantize_money(Decimal(st.discount_adjustment)),
                    return_damage_adjustment=quantize_money(Decimal(st.return_damage_adjustment)),
                    net_consignment_sales=quantize_money(Decimal(st.net_consignment_sales)),
                    supplier_entitlement_amount=quantize_money(
                        Decimal(st.supplier_entitlement_amount)
                    ),
                    has_unresolved_terms=bool(st.has_unresolved_terms),
                    settled_at=ensure_utc(st.settled_at) if st.settled_at else None,
                    settlement_method=st.settlement_method,
                    settlement_reference=st.settlement_reference,
                    settlement_note=st.settlement_note,
                    created_at=ensure_utc(st.created_at),
                )
            )

        # Build period KPIs
        sold_in_period = (
            int(own_settlement.consignment_units_sold)
            if own_settlement is not None
            else sum(v["sold"] for v in prod_period_moves.values())
        )
        returned_in_period = sum(v["returned"] for v in prod_period_moves.values())
        damaged_in_period = sum(v["damaged"] for v in prod_period_moves.values())
        expired_in_period = sum(v["expired"] for v in prod_period_moves.values())

        period_settlements = [
            st
            for st in settlement_items
            if st.period_end >= period_start and st.period_start <= period_end
        ]
        approved_ent = sum(
            (st.supplier_entitlement_amount for st in period_settlements),
            Decimal("0.00"),
        )
        paid_ent = sum(
            (
                st.supplier_entitlement_amount
                for st in period_settlements
                if st.status == SettlementStatus.SETTLED.value
            ),
            Decimal("0.00"),
        )
        unresolved_notes: list[str] = []
        if own_settlement is not None:
            for issue in own_settlement.unresolved_issues:
                msg = str(issue.get("message") or issue.get("reason") or "").strip()
                if msg and msg not in unresolved_notes:
                    unresolved_notes.append(msg)

        kpis = SupplierPortalKPIResponse(
            units_received_in_period=units_received_in_period,
            units_received_total=units_received_total,
            units_sold_in_period=sold_in_period,
            units_remaining_active=units_remaining_active,
            units_returned_in_period=returned_in_period,
            units_damaged_in_period=damaged_in_period,
            units_expired_in_period=expired_in_period,
            units_returned_or_damaged_in_period=returned_in_period + damaged_in_period,
            live_gross_consignment_sales=(
                quantize_money(own_settlement.gross_consignment_sales)
                if own_settlement is not None
                else Decimal("0.00")
            ),
            live_discount_adjustment=(
                quantize_money(own_settlement.discount_adjustment)
                if own_settlement is not None
                else Decimal("0.00")
            ),
            live_return_damage_adjustment=(
                quantize_money(own_settlement.return_damage_adjustment)
                if own_settlement is not None
                else Decimal("0.00")
            ),
            live_net_consignment_sales=(
                quantize_money(own_settlement.net_consignment_sales)
                if own_settlement is not None
                else Decimal("0.00")
            ),
            live_estimated_entitlement=(
                quantize_money(own_settlement.supplier_entitlement_amount)
                if own_settlement is not None
                else Decimal("0.00")
            ),
            approved_settlement_entitlement=quantize_money(approved_ent),
            paid_settlement_entitlement=quantize_money(paid_ent),
            pending_settlement_count=sum(
                1
                for st in settlement_items
                if st.status == SettlementStatus.READY_FOR_SETTLEMENT.value
            ),
            paid_settlement_count=sum(
                1 for st in settlement_items if st.status == SettlementStatus.SETTLED.value
            ),
            disputed_settlement_count=sum(
                1 for st in settlement_items if st.status == SettlementStatus.DISPUTED.value
            ),
            has_unresolved_terms=bool(
                own_settlement.has_unresolved_terms if own_settlement is not None else False
            ),
            unresolved_terms_notes=unresolved_notes,
        )

        # Build unified chronological activity feed (within period, capped to recent 40)
        activities: list[SupplierPortalActivityItem] = []
        for rec in receipt_items:
            if start_utc <= rec.received_at < end_utc:
                activities.append(
                    SupplierPortalActivityItem(
                        id=f"rec-{rec.id}",
                        event_type="receipt_confirmed",
                        occurred_at=rec.confirmed_at or rec.received_at,
                        title=f"Penerimaan {rec.receipt_number} terkonfirmasi",
                        description=(
                            f"{rec.total_units_received} unit dari {len(rec.items)} baris produk "
                            "resmi diterima toko."
                        ),
                        reference_code=rec.receipt_number,
                        quantity_delta=rec.total_units_received,
                    )
                )

        for mv in movements:
            mv_dt = ensure_utc(mv.created_at)
            if not (start_utc <= mv_dt < end_utc):
                continue
            b_obj = batch_by_id.get(mv.batch_id)
            pname = b_obj.product_name_snapshot if b_obj else "Produk Konsinyasi"
            bcode = b_obj.batch_code if b_obj else None
            if mv.movement_type == "stock_in":
                continue  # Already represented by receipt_confirmed
            if mv.movement_type == "sale_deduction":
                ref_trx = None
                if mv.reference_id:
                    try:
                        ref_trx = sale_meta.get(uuid.UUID(str(mv.reference_id)), (None, None))[0]
                    except ValueError:
                        ref_trx = None
                activities.append(
                    SupplierPortalActivityItem(
                        id=f"mv-{mv.id}",
                        event_type="sale_verified",
                        occurred_at=mv_dt,
                        title=f"Penjualan {abs(mv.quantity_change)} unit {pname}",
                        description=f"Sisa batch menjadi {mv.quantity_after} unit.",
                        product_name=pname,
                        batch_code=bcode,
                        reference_code=ref_trx,
                        quantity_delta=int(mv.quantity_change),
                    )
                )
            elif mv.movement_type == "supplier_return":
                activities.append(
                    SupplierPortalActivityItem(
                        id=f"mv-{mv.id}",
                        event_type="supplier_return",
                        occurred_at=mv_dt,
                        title=f"Pengembalian {abs(mv.quantity_change)} unit {pname}",
                        description=mv.reason or "Dikembalikan ke pemasok.",
                        product_name=pname,
                        batch_code=bcode,
                        quantity_delta=int(mv.quantity_change),
                    )
                )
            elif mv.movement_type == "damaged":
                activities.append(
                    SupplierPortalActivityItem(
                        id=f"mv-{mv.id}",
                        event_type="damaged",
                        occurred_at=mv_dt,
                        title=f"Barang rusak: {abs(mv.quantity_change)} unit {pname}",
                        description=mv.reason or "Tercatat rusak saat pemeriksaan stok.",
                        product_name=pname,
                        batch_code=bcode,
                        quantity_delta=int(mv.quantity_change),
                    )
                )
            elif mv.movement_type == "expired":
                activities.append(
                    SupplierPortalActivityItem(
                        id=f"mv-{mv.id}",
                        event_type="expired",
                        occurred_at=mv_dt,
                        title=f"Kedaluwarsa: {abs(mv.quantity_change)} unit {pname}",
                        description=mv.reason or "Batch melewati tanggal kedaluwarsa.",
                        product_name=pname,
                        batch_code=bcode,
                        quantity_delta=int(mv.quantity_change),
                    )
                )
            elif mv.movement_type in ("physical_correction", "stock_out", "customer_return"):
                activities.append(
                    SupplierPortalActivityItem(
                        id=f"mv-{mv.id}",
                        event_type="stock_adjustment",
                        occurred_at=mv_dt,
                        title=f"Penyesuaian stok {pname} ({mv.quantity_change:+d})",
                        description=mv.reason or f"Saldo batch diperbarui ke {mv.quantity_after}.",
                        product_name=pname,
                        batch_code=bcode,
                        quantity_delta=int(mv.quantity_change),
                    )
                )

        for st in period_settlements:
            ev_type: str = (
                "settlement_paid"
                if st.status == SettlementStatus.SETTLED.value
                else (
                    "settlement_disputed"
                    if st.status == SettlementStatus.DISPUTED.value
                    else "settlement_approved"
                )
            )
            label = (
                "Bagi hasil dibayarkan"
                if st.status == SettlementStatus.SETTLED.value
                else (
                    "Statement dalam peninjauan"
                    if st.status == SettlementStatus.DISPUTED.value
                    else "Statement bagi hasil disetujui"
                )
            )
            activities.append(
                SupplierPortalActivityItem(
                    id=f"stl-{st.id}",
                    event_type=ev_type,  # type: ignore[arg-type]
                    occurred_at=st.settled_at or st.created_at,
                    title=f"{label} ({st.statement_number})",
                    description=(
                        f"Periode {st.period_start} s.d. {st.period_end} · "
                        f"{st.consignment_units_sold} unit terjual."
                    ),
                    reference_code=st.statement_number,
                    amount=st.supplier_entitlement_amount,
                )
            )

        activities.sort(key=lambda a: a.occurred_at, reverse=True)

        return {
            "currency": fin.currency,
            "warning_days": warning_days,
            "unread_count": unread_count,
            "kpis": kpis,
            "products": product_items,
            "batches": batch_items,
            "receipts": receipt_items,
            "sales_history": sales_items,
            "agreements": agreement_items,
            "settlements": settlement_items,
            "activities": activities[:40],
            "movements": movements,
            "batch_by_id": batch_by_id,
            "sale_meta": sale_meta,
            "prod_all_moves": prod_all_moves,
        }

    def get_my_portal_overview(
        self,
        actor: AuthContext,
        *,
        preset: SupplierPortalPeriodPreset = SupplierPortalPeriodPreset.CURRENT_MONTH,
        start_date: date | None = None,
        end_date: date | None = None,
        as_of_date: date | None = None,
    ) -> SupplierPortalOverviewResponse:
        """Assemble the full isolated Supplier Tracking Portal overview from actual DB records."""
        supplier, store = self._require_linked_supplier(actor)
        tz_name = store.timezone or DEFAULT_BUSINESS_TIMEZONE
        biz_today = as_of_date or get_business_today(tz_name)
        p_start, p_end, start_utc, end_utc = resolve_supplier_portal_period(
            preset=preset,
            timezone_name=tz_name,
            start_date=start_date,
            end_date=end_date,
            as_of_date=biz_today,
        )

        data = self._load_supplier_dataset(
            supplier=supplier,
            store=store,
            user_id=actor.user_id,
            period_start=p_start,
            period_end=p_end,
            start_utc=start_utc,
            end_utc=end_utc,
            biz_today=biz_today,
        )

        header = SupplierPortalHeaderResponse(
            supplier_id=supplier.id,
            supplier_code=supplier.supplier_code,
            name=supplier.name,
            contact_person=supplier.contact_person,
            phone=supplier.phone,
            email=supplier.email,
            address=supplier.address,
            business_location=supplier.business_location,
            cooperation_status=CooperationStatus(supplier.cooperation_status),
            qr_is_active=bool(supplier.qr_is_active and supplier.qr_code_id is not None),
            has_qr_identity=supplier.qr_code_id is not None,
            store_name=store.name,
            store_timezone=tz_name,
        )

        return SupplierPortalOverviewResponse(
            currency=data["currency"],
            period_preset=preset,
            period_start=p_start,
            period_end=p_end,
            generated_at=datetime.now(UTC),
            expiry_warning_days=data["warning_days"],
            unread_notifications_count=data["unread_count"],
            profile=header,
            kpis=data["kpis"],
            products=data["products"],
            batches=data["batches"],
            receipts=data["receipts"],
            sales_history=data["sales_history"],
            agreements=data["agreements"],
            settlements=data["settlements"],
            activities=data["activities"],
            operational_disclaimer=SUPPLIER_PORTAL_DISCLAIMER,
        )

    def get_my_product_detail(
        self,
        actor: AuthContext,
        product_id: uuid.UUID,
        *,
        preset: SupplierPortalPeriodPreset = SupplierPortalPeriodPreset.CURRENT_MONTH,
        start_date: date | None = None,
        end_date: date | None = None,
        as_of_date: date | None = None,
    ) -> SupplierPortalProductDetailResponse:
        """Return full consignment lifecycle & movement ledger for ONE product owned by supplier."""
        supplier, store = self._require_linked_supplier(actor)
        tz_name = store.timezone or DEFAULT_BUSINESS_TIMEZONE
        biz_today = as_of_date or get_business_today(tz_name)
        p_start, p_end, start_utc, end_utc = resolve_supplier_portal_period(
            preset=preset,
            timezone_name=tz_name,
            start_date=start_date,
            end_date=end_date,
            as_of_date=biz_today,
        )

        data = self._load_supplier_dataset(
            supplier=supplier,
            store=store,
            user_id=actor.user_id,
            period_start=p_start,
            period_end=p_end,
            start_utc=start_utc,
            end_utc=end_utc,
            biz_today=biz_today,
        )

        product = next((p for p in data["products"] if p.product_id == product_id), None)
        if product is None:
            raise SupplierProductNotFoundError(
                "Produk konsinyasi tidak ditemukan pada daftar titipan Anda."
            )

        prod_batches = [b for b in data["batches"] if b.product_id == product_id]
        prod_receipts = [
            rec.model_copy(
                update={
                    "items": [ln for ln in rec.items if ln.product_id == product_id],
                    "total_units_received": sum(
                        ln.quantity_received for ln in rec.items if ln.product_id == product_id
                    ),
                }
            )
            for rec in data["receipts"]
            if any(ln.product_id == product_id for ln in rec.items)
        ]
        prod_sales = [s for s in data["sales_history"] if s.product_id == product_id]

        batch_by_id = data["batch_by_id"]
        sale_meta = data["sale_meta"]
        prod_movements: list[SupplierPortalMovementItem] = []
        for mv in data["movements"]:
            if mv.product_id != product_id:
                continue
            b_obj = batch_by_id.get(mv.batch_id)
            ref_code: str | None = None
            if mv.movement_type == "sale_deduction" and mv.reference_id:
                try:
                    ref_code = sale_meta.get(uuid.UUID(str(mv.reference_id)), (None, None))[0]
                except ValueError:
                    ref_code = None
            elif mv.movement_type == "stock_in" and b_obj and b_obj.consignment_receipt:
                ref_code = b_obj.consignment_receipt.receipt_number
            prod_movements.append(
                SupplierPortalMovementItem(
                    id=mv.id,
                    occurred_at=ensure_utc(mv.created_at),
                    batch_id=mv.batch_id,
                    batch_code=b_obj.batch_code if b_obj else "-",
                    movement_type=mv.movement_type,
                    quantity_change=int(mv.quantity_change),
                    quantity_before=int(mv.quantity_before),
                    quantity_after=int(mv.quantity_after),
                    reference_type=mv.reference_type,
                    reference_code=ref_code,
                    reason=mv.reason,
                    description=mv.description,
                )
            )

        all_mv = data["prod_all_moves"][product_id]
        lifecycle = SupplierPortalProductLifecycleResponse(
            received_total=product.units_received_total,
            available_active=product.units_remaining_active,
            sold_total=all_mv["sold"],
            returned_total=all_mv["returned"],
            damaged_total=all_mv["damaged"],
            expired_total=all_mv["expired"],
            other_adjustment_net=all_mv["other_net"],
        )

        return SupplierPortalProductDetailResponse(
            currency=data["currency"],
            period_preset=preset,
            period_start=p_start,
            period_end=p_end,
            generated_at=datetime.now(UTC),
            product=product,
            lifecycle=lifecycle,
            batches=prod_batches,
            receipts=prod_receipts,
            sales_history=prod_sales,
            movements=prod_movements[:100],
            operational_disclaimer=SUPPLIER_PORTAL_DISCLAIMER,
        )

    def dispute_my_settlement(
        self,
        actor: AuthContext,
        statement_id: uuid.UUID,
        payload: DisputeSettlementRequest,
    ) -> SupplierSettlementResponse:
        """Allow an authenticated supplier to dispute own ready_for_settlement statement."""
        supplier, store = self._require_linked_supplier(actor)

        stmt = (
            select(SupplierSettlementStatement)
            .where(
                SupplierSettlementStatement.id == statement_id,
                SupplierSettlementStatement.supplier_id == supplier.id,
                SupplierSettlementStatement.store_id == store.id,
            )
            .options(
                selectinload(SupplierSettlementStatement.financial_report),
                selectinload(SupplierSettlementStatement.supplier),
                selectinload(SupplierSettlementStatement.lines),
            )
            .with_for_update()
        )
        statement = self._session.scalars(stmt).first()
        if statement is None:
            raise SettlementStatementNotFoundError(
                "Statement bagi hasil tidak ditemukan untuk akun mitra Anda."
            )

        report_status = (
            statement.financial_report.status if statement.financial_report is not None else "draft"
        )
        if report_status != FinancialReportStatus.APPROVED.value:
            raise InvalidFinancialStateError(
                "Hanya statement dari laporan yang telah disetujui toko yang dapat disanggah."
            )
        if statement.status != SettlementStatus.READY_FOR_SETTLEMENT.value:
            raise InvalidFinancialStateError(
                f"Statement berstatus '{statement.status}' tidak dapat diajukan sanggahan."
            )

        cleaned_reason = clean_display_text(
            payload.reason,
            field_name="Alasan sanggahan",
            max_length=500,
        )
        prev_status = statement.status
        statement.status = SettlementStatus.DISPUTED.value
        statement.settlement_note = cleaned_reason

        self._session.add(
            FinancialReportRevision(
                store_id=statement.store_id,
                financial_report_id=statement.financial_report_id,
                action="supplier_settlement_disputed",
                previous_status=prev_status,
                new_status=statement.status,
                changed_data_json={
                    "statement_id": str(statement.id),
                    "initiated_by": "supplier",
                },
                reason=cleaned_reason,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=statement.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="supplier_settlement.disputed_by_supplier",
            entity_type="supplier_settlement_statement",
            entity_id=statement.id,
            previous_value={"status": prev_status},
            new_value={"status": statement.status, "reason": cleaned_reason},
            metadata={
                "statement_number": statement.statement_number,
                "supplier_id": str(supplier.id),
                "reason": cleaned_reason,
            },
        )

        recipients = list(
            self._session.scalars(
                select(User).where(
                    User.store_id == store.id,
                    User.role.in_((UserRole.STORE_OWNER.value, UserRole.STORE_ADMIN.value)),
                    User.is_active.is_(True),
                    User.account_status == "active",
                )
            ).all()
        )
        notif_svc = NotificationService(self._session)
        for rec_user in recipients:
            notif_svc.create_or_keep_alert(
                store_id=store.id,
                recipient_user_id=rec_user.id,
                recipient_role=rec_user.role,
                notification_type=NotificationType.RECONCILIATION_REVIEW,
                severity=NotificationSeverity.WARNING,
                title=f"Sanggahan Bagi Hasil ({statement.statement_number})",
                message=(
                    f"Pemasok {supplier.name} mengajukan sanggahan pada statement "
                    f"{statement.statement_number}: {cleaned_reason}"
                ),
                deduplication_key=f"settlement_disputed:{statement.id}",
                related_entity_type="supplier_settlement_statement",
                related_entity_id=statement.id,
                metadata={
                    "statement_id": str(statement.id),
                    "statement_number": statement.statement_number,
                    "supplier_id": str(supplier.id),
                    "initiated_by": "supplier",
                },
            )

        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._session.refresh(statement)
        return to_settlement_response(statement, include_lines=True)
