"""Phase 12 Section I — Jejak Nota (Evidence Traceability) Service.

Follows existing foreign-key chains cleanly without introducing duplicate tables:
  ALERT / NOTIFICATION / PRICE ALERT
    -> INVENTORY BATCH
    -> PURCHASE ITEM / PURCHASE
    -> RECEIPT LINE / OCR DOCUMENT
    -> RAW OCR DATA + USER CORRECTIONS
    -> APPROVAL / DECISION AUDIT LOG

Strictly enforces tenant isolation (assert_same_store) and NEVER fabricates missing evidence.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.db.models.audit_log import AuditLog
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.notification import Notification
from app.db.models.ocr_document import (
    OCRDocument,
    OCRExtraction,
    OCRExtractionLineItem,
    OCRFieldCorrection,
)
from app.db.models.procurement import PriceChangeAlert
from app.db.models.product import Product
from app.db.models.purchase import Purchase, PurchaseItem
from app.db.models.supplier import Supplier
from app.modules.traceability.schemas import (
    EvidenceTraceResponse,
    TraceAuditEntry,
    TraceBatchSummary,
    TraceCorrectionItem,
    TracePriceComparisonEvidence,
    TracePurchaseItemSummary,
    TracePurchaseSummary,
    TraceReceiptLineSummary,
    TraceReceiptSummary,
)
from app.shared.exceptions.base import ForbiddenError, NotFoundError

_REDACTED_KEYS = {
    "token",
    "secret",
    "password",
    "api_key",
    "access_token",
    "refresh_token",
    "authorization",
    "cookie",
    "webhook_secret",
}


def _sanitize_metadata(data: dict | None) -> dict | None:
    if data is None:
        return None
    sanitized: dict = {}
    for k, v in data.items():
        if any(bad in str(k).lower() for bad in _REDACTED_KEYS):
            sanitized[k] = "[REDACTED]"
        elif isinstance(v, dict):
            sanitized[k] = _sanitize_metadata(v)
        else:
            sanitized[k] = v
    return sanitized


class TraceabilityService:
    """Builds verifiable Jejak Nota evidence chains across existing Kulakan records."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _assert_read_permission(self, actor: AuthContext) -> None:
        allowed = (
            actor.has_permission(Permission.INVENTORY_READ)
            or actor.has_permission(Permission.OCR_PROCESS)
            or actor.has_permission(Permission.DASHBOARD_READ)
            or actor.has_permission(Permission.AUDIT_READ)
        )
        if not allowed:
            raise ForbiddenError("Insufficient permissions to inspect Jejak Nota traceability.")

    def _to_batch_summary(self, batch: InventoryBatch) -> TraceBatchSummary:
        supplier_name = None
        if batch.supplier_id is not None:
            sup = self._session.get(Supplier, batch.supplier_id)
            supplier_name = sup.name if sup is not None else None
        return TraceBatchSummary(
            batch_id=batch.id,
            batch_code=batch.batch_code,
            product_id=batch.product_id,
            product_name=batch.product_name_snapshot,
            supplier_id=batch.supplier_id,
            supplier_name=supplier_name,
            initial_quantity=batch.initial_quantity,
            remaining_quantity=batch.remaining_quantity,
            unit_snapshot=batch.unit_snapshot,
            unit_cost=batch.unit_cost,
            expiry_date=batch.expiry_date,
            expiration_status=batch.expiration_status,
            expiry_source=getattr(batch, "expiry_source", None) or "none",
            expiry_confirmed=bool(getattr(batch, "expiry_confirmed", False)),
            status=batch.status,
            origin_classification=batch.origin_classification,
            received_at=batch.received_at,
        )

    def _to_purchase_summary(self, purchase: Purchase) -> TracePurchaseSummary:
        return TracePurchaseSummary(
            purchase_id=purchase.id,
            purchase_number=purchase.purchase_number,
            invoice_number=purchase.invoice_number,
            transaction_date=purchase.transaction_date,
            supplier_id=purchase.supplier_id,
            supplier_name=purchase.supplier_name_snapshot,
            total_amount=purchase.total_amount,
            status=purchase.status,
            source_type=purchase.source_type,
            confirmed_by=purchase.confirmed_by,
            confirmed_at=purchase.confirmed_at,
        )

    def _to_purchase_item_summary(self, pi: PurchaseItem) -> TracePurchaseItemSummary:
        return TracePurchaseItemSummary(
            purchase_item_id=pi.id,
            line_number=pi.line_number,
            raw_item_name=pi.raw_item_name,
            normalized_item_name=pi.normalized_item_name,
            quantity=Decimal(pi.quantity),
            unit=pi.unit,
            unit_price=pi.unit_price,
            subtotal=pi.subtotal,
            expiry_date=pi.expiration_date,
            expiry_source=pi.expiry_source,
        )

    def _load_receipt_bundle(
        self,
        document_id: uuid.UUID,
        *,
        line_item_id: uuid.UUID | None = None,
    ) -> tuple[
        TraceReceiptSummary | None,
        TraceReceiptLineSummary | None,
        list[TraceCorrectionItem],
    ]:
        doc = self._session.get(OCRDocument, document_id)
        if doc is None:
            return None, None, []

        extraction: OCRExtraction | None = None
        if doc.active_extraction_id is not None:
            extraction = self._session.get(OCRExtraction, doc.active_extraction_id)
        if extraction is None:
            extraction = self._session.scalars(
                select(OCRExtraction)
                .where(OCRExtraction.document_id == doc.id)
                .order_by(OCRExtraction.attempt_number.desc())
            ).first()

        receipt_summary = TraceReceiptSummary(
            document_id=doc.id,
            original_filename=doc.original_filename,
            mime_type=doc.mime_type,
            raw_file_endpoint=f"/api/v1/ocr/documents/{doc.id}/file",
            processing_status=doc.processing_status,
            ocr_provider=extraction.ocr_provider if extraction is not None else None,
            raw_extracted_text=extraction.raw_extracted_text if extraction is not None else None,
            uploaded_by=doc.uploaded_by,
            approved_by=doc.approved_by,
            approved_at=doc.approved_at,
            created_at=doc.created_at,
        )

        line_summary: TraceReceiptLineSummary | None = None
        if line_item_id is not None:
            line = self._session.get(OCRExtractionLineItem, line_item_id)
            if line is not None and line.document_id == doc.id:
                line_summary = TraceReceiptLineSummary(
                    line_item_id=line.id,
                    line_number=line.line_number,
                    raw_line_text=line.raw_line_text,
                    extracted_product_name=line.extracted_product_name,
                    corrected_product_name=line.corrected_product_name,
                    extracted_quantity=line.extracted_quantity,
                    corrected_quantity=line.corrected_quantity,
                    extracted_unit=line.extracted_unit,
                    corrected_unit=line.corrected_unit,
                    extracted_unit_price=line.extracted_unit_price,
                    corrected_unit_price=line.corrected_unit_price,
                    extracted_expiry_date=line.extracted_expiry_date,
                    expiration_date=line.expiration_date,
                    expiry_source=line.expiry_source,
                    expiry_confirmed=bool(getattr(line, "expiry_confirmed", False)),
                    entry_source=line.entry_source,
                )

        corr_stmt = (
            select(OCRFieldCorrection)
            .where(OCRFieldCorrection.document_id == doc.id)
            .order_by(OCRFieldCorrection.created_at.asc())
        )
        corrections = [
            TraceCorrectionItem(
                id=c.id,
                field_name=c.field_name,
                original_ocr_value=c.original_ocr_value,
                previous_value=c.previous_value,
                corrected_value=c.corrected_value,
                reason=c.reason,
                corrected_by=c.corrected_by,
                created_at=c.created_at,
            )
            for c in self._session.scalars(corr_stmt).all()
            if line_item_id is None or c.line_item_id in {None, line_item_id}
        ]
        return receipt_summary, line_summary, corrections

    def _load_audit_entries(
        self,
        store_id: uuid.UUID,
        entity_ids: list[uuid.UUID],
    ) -> list[TraceAuditEntry]:
        if not entity_ids:
            return []
        stmt = (
            select(AuditLog)
            .where(
                AuditLog.store_id == store_id,
                AuditLog.entity_id.in_(entity_ids),
            )
            .order_by(AuditLog.created_at.asc())
            .limit(50)
        )
        rows = list(self._session.scalars(stmt).all())
        return [
            TraceAuditEntry(
                id=r.id,
                action=r.action,
                entity_type=r.entity_type,
                entity_id=r.entity_id,
                actor_id=r.actor_id,
                actor_role=r.actor_role,
                metadata=_sanitize_metadata(r.metadata_json),
                created_at=r.created_at,
            )
            for r in rows
        ]

    def trace_batch(self, actor: AuthContext, batch_id: uuid.UUID) -> EvidenceTraceResponse:
        """Trace an InventoryBatch back to Purchase, Receipt image, OCR corrections & approvals."""
        self._assert_read_permission(actor)
        batch = self._session.get(InventoryBatch, batch_id)
        if batch is None:
            raise NotFoundError("Inventory batch was not found.")
        assert_same_store(actor, batch.store_id)

        missing_notes: list[str] = []
        purchase: Purchase | None = (
            self._session.get(Purchase, batch.purchase_id)
            if batch.purchase_id is not None
            else None
        )
        purchase_item: PurchaseItem | None = (
            self._session.get(PurchaseItem, batch.purchase_item_id)
            if batch.purchase_item_id is not None
            else None
        )

        receipt_summary: TraceReceiptSummary | None = None
        line_summary: TraceReceiptLineSummary | None = None
        corrections: list[TraceCorrectionItem] = []

        if purchase is None:
            missing_notes.append(
                f"Batch ini berasal dari '{batch.origin_classification}' "
                "dan tidak tertaut ke catatan pembelian (Purchase)."
            )
        elif purchase.ocr_document_id is None:
            missing_notes.append("Pembelian ini dicatat secara manual tanpa foto nota OCR.")
        else:
            receipt_summary, line_summary, corrections = self._load_receipt_bundle(
                purchase.ocr_document_id,
                line_item_id=purchase_item.ocr_line_item_id if purchase_item is not None else None,
            )
            if receipt_summary is None:
                missing_notes.append("Dokumen nota OCR asal tidak ditemukan di penyimpanan.")

        entity_ids = [batch.id]
        if purchase is not None:
            entity_ids.append(purchase.id)
            if purchase.ocr_document_id is not None:
                entity_ids.append(purchase.ocr_document_id)
        approval_logs = self._load_audit_entries(batch.store_id, entity_ids)

        expiry_desc = (
            f"Kedaluwarsa {batch.expiry_date.isoformat()} "
            f"(sumber: {batch.expiry_source}, "
            f"{'terkonfirmasi' if batch.expiry_confirmed else 'belum terkonfirmasi'})"
            if batch.expiry_date is not None
            else "Tanggal kedaluwarsa belum tersedia / menunggu pemeriksaan."
        )
        return EvidenceTraceResponse(
            source_type="batch",
            source_id=batch.id,
            store_id=batch.store_id,
            title=f"Jejak Nota Batch {batch.batch_code}",
            summary=(
                f"{batch.product_name_snapshot} — sisa "
                f"{batch.remaining_quantity}/{batch.initial_quantity} "
                f"{batch.unit_snapshot}. {expiry_desc}"
            ),
            rule_explanation=(
                "Saldo batch dihitung dari buku besar StockMovement dan ditautkan langsung "
                "ke PurchaseItem serta foto nota OCR asal (jika berasal dari Nota Pintar)."
            ),
            evidence_complete=len(missing_notes) == 0,
            missing_evidence_notes=missing_notes,
            batch=self._to_batch_summary(batch),
            purchase=self._to_purchase_summary(purchase) if purchase is not None else None,
            purchase_item=(
                self._to_purchase_item_summary(purchase_item) if purchase_item is not None else None
            ),
            receipt=receipt_summary,
            receipt_line=line_summary,
            corrections=corrections,
            approval_logs=approval_logs,
        )

    def trace_notification(
        self,
        actor: AuthContext,
        notification_id: uuid.UUID,
    ) -> EvidenceTraceResponse:
        """Trace an operational Notification (expiry / low stock) back to its batch & receipt."""
        self._assert_read_permission(actor)
        notif = self._session.get(Notification, notification_id)
        if notif is None:
            raise NotFoundError("Notification was not found.")
        assert_same_store(actor, notif.store_id)

        if notif.related_entity_type == "inventory_batch" and notif.related_entity_id is not None:
            batch_trace = self.trace_batch(actor, notif.related_entity_id)
            return batch_trace.model_copy(
                update={
                    "source_type": "notification",
                    "source_id": notif.id,
                    "title": f"Dasar Peringatan: {notif.title}",
                    "summary": notif.message,
                    "rule_explanation": (
                        f"Peringatan '{notif.notification_type}' (tingkat {notif.severity}) "
                        "dibuat oleh aturan deterministik OperationalAlertEngine berdasarkan "
                        "tanggal kedaluwarsa & sisa stok batch aktual."
                    ),
                }
            )

        missing_notes: list[str] = []
        related_batches: list[TraceBatchSummary] = []
        if notif.related_entity_type == "product" and notif.related_entity_id is not None:
            batches = list(
                self._session.scalars(
                    select(InventoryBatch)
                    .where(
                        InventoryBatch.store_id == notif.store_id,
                        InventoryBatch.product_id == notif.related_entity_id,
                        InventoryBatch.remaining_quantity > 0,
                    )
                    .order_by(InventoryBatch.expiry_date.asc().nullslast())
                ).all()
            )
            related_batches = [self._to_batch_summary(b) for b in batches]
            if not related_batches:
                missing_notes.append("Tidak ada batch aktif tersisa untuk produk ini (stok 0).")
        else:
            missing_notes.append(
                "Notifikasi ini tidak tertaut langsung ke batch inventaris tunggal."
            )

        entity_ids = [notif.id] + (
            [notif.related_entity_id] if notif.related_entity_id is not None else []
        )
        return EvidenceTraceResponse(
            source_type="notification",
            source_id=notif.id,
            store_id=notif.store_id,
            title=f"Dasar Peringatan: {notif.title}",
            summary=notif.message,
            rule_explanation=(
                f"Peringatan '{notif.notification_type}' dipicu oleh aturan operasional "
                "deterministik berdasarkan saldo batch layak pakai dan ambang batas toko."
            ),
            evidence_complete=len(missing_notes) == 0,
            missing_evidence_notes=missing_notes,
            related_batches=related_batches,
            approval_logs=self._load_audit_entries(notif.store_id, entity_ids),
        )

    def trace_price_alert(
        self,
        actor: AuthContext,
        alert_id: uuid.UUID,
    ) -> EvidenceTraceResponse:
        """Trace a PriceChangeAlert to BOTH the previous and current confirmed receipts."""
        self._assert_read_permission(actor)
        alert = self._session.get(PriceChangeAlert, alert_id)
        if alert is None:
            raise NotFoundError("Price change alert was not found.")
        assert_same_store(actor, alert.store_id)

        product = self._session.get(Product, alert.product_id)
        supplier = self._session.get(Supplier, alert.supplier_id) if alert.supplier_id else None
        curr_pi = self._session.get(PurchaseItem, alert.latest_purchase_item_id)
        prev_pi = self._session.get(PurchaseItem, alert.baseline_purchase_item_id)
        curr_purchase = (
            self._session.get(Purchase, curr_pi.purchase_id) if curr_pi is not None else None
        )
        prev_purchase = (
            self._session.get(Purchase, prev_pi.purchase_id) if prev_pi is not None else None
        )

        missing_notes: list[str] = []
        curr_receipt: TraceReceiptSummary | None = None
        curr_line: TraceReceiptLineSummary | None = None
        curr_corrections: list[TraceCorrectionItem] = []
        if curr_purchase is not None and curr_purchase.ocr_document_id is not None:
            curr_receipt, curr_line, curr_corrections = self._load_receipt_bundle(
                curr_purchase.ocr_document_id,
                line_item_id=curr_pi.ocr_line_item_id if curr_pi is not None else None,
            )
        else:
            missing_notes.append("Pembelian terbaru tidak tertaut ke foto nota OCR.")

        prev_receipt: TraceReceiptSummary | None = None
        if prev_purchase is not None and prev_purchase.ocr_document_id is not None:
            prev_receipt, _, _ = self._load_receipt_bundle(
                prev_purchase.ocr_document_id,
                line_item_id=prev_pi.ocr_line_item_id if prev_pi is not None else None,
            )
        elif prev_purchase is not None:
            missing_notes.append("Pembelian pembanding sebelumnya tidak memiliki foto nota OCR.")

        entity_ids = [alert.id]
        for p in (curr_purchase, prev_purchase):
            if p is not None:
                entity_ids.append(p.id)
                if p.ocr_document_id is not None:
                    entity_ids.append(p.ocr_document_id)

        return EvidenceTraceResponse(
            source_type="price_alert",
            source_id=alert.id,
            store_id=alert.store_id,
            title=f"Dasar Peringatan Harga: {product.name if product else alert.product_id}",
            summary=(
                f"Harga berubah Rp{alert.price_delta:,.2f} ({alert.change_percentage:+.2f}%) "
                f"dari Rp{alert.previous_unit_price:,.2f} menjadi "
                f"Rp{alert.current_unit_price:,.2f}/{alert.normalized_unit} "
                f"pada pemasok {supplier.name if supplier else 'tidak diketahui'}."
            ),
            rule_explanation=(
                "Peringatan kenaikan harga hanya dihitung secara deterministik pada pemasok "
                "yang sama, dari transaksi pembelian berstatus 'confirmed' dengan satuan "
                "terkonversi yang sebanding: ((harga_baru - harga_lama) / harga_lama) * 100%."
            ),
            evidence_complete=len(missing_notes) == 0,
            missing_evidence_notes=missing_notes,
            purchase=self._to_purchase_summary(curr_purchase) if curr_purchase else None,
            purchase_item=(
                self._to_purchase_item_summary(curr_pi) if curr_pi is not None else None
            ),
            receipt=curr_receipt,
            receipt_line=curr_line,
            price_comparison=TracePriceComparisonEvidence(
                alert_id=alert.id,
                product_id=alert.product_id,
                product_name=product.name if product else str(alert.product_id),
                supplier_id=alert.supplier_id,
                supplier_name=supplier.name if supplier else None,
                comparison_basis=alert.comparison_scope,
                previous_unit_price=alert.previous_unit_price,
                current_unit_price=alert.current_unit_price,
                delta_amount=alert.price_delta,
                delta_pct=alert.change_percentage,
                unit=alert.normalized_unit,
                previous_purchase=(
                    self._to_purchase_summary(prev_purchase) if prev_purchase else None
                ),
                previous_receipt=prev_receipt,
            ),
            corrections=curr_corrections,
            approval_logs=self._load_audit_entries(alert.store_id, entity_ids),
        )

    def trace_purchase(
        self,
        actor: AuthContext,
        purchase_id: uuid.UUID,
    ) -> EvidenceTraceResponse:
        """Trace a Purchase to its OCR receipt, corrections, approval log & created batches."""
        self._assert_read_permission(actor)
        stmt = (
            select(Purchase).options(selectinload(Purchase.items)).where(Purchase.id == purchase_id)
        )
        purchase = self._session.scalars(stmt).first()
        if purchase is None:
            raise NotFoundError("Purchase was not found.")
        assert_same_store(actor, purchase.store_id)

        missing_notes: list[str] = []
        receipt_summary: TraceReceiptSummary | None = None
        corrections: list[TraceCorrectionItem] = []
        if purchase.ocr_document_id is not None:
            receipt_summary, _, corrections = self._load_receipt_bundle(purchase.ocr_document_id)
        else:
            missing_notes.append("Transaksi pembelian ini dibuat manual tanpa foto nota OCR.")

        batches = list(
            self._session.scalars(
                select(InventoryBatch)
                .where(
                    InventoryBatch.store_id == purchase.store_id,
                    InventoryBatch.purchase_id == purchase.id,
                )
                .order_by(InventoryBatch.created_at.asc())
            ).all()
        )
        entity_ids = [purchase.id] + [b.id for b in batches]
        if purchase.ocr_document_id is not None:
            entity_ids.append(purchase.ocr_document_id)

        return EvidenceTraceResponse(
            source_type="purchase",
            source_id=purchase.id,
            store_id=purchase.store_id,
            title=f"Jejak Nota Pembelian {purchase.purchase_number}",
            summary=(
                f"Pemasok: {purchase.supplier_name_snapshot or 'Belum diisi'} | "
                f"Status: {purchase.status} | {len(batches)} batch inventaris tertaut."
            ),
            rule_explanation=(
                "Catatan pembelian disetujui oleh pemilik/pengguna berwenang dan "
                "terhubung langsung ke foto nota asli, riwayat koreksi, serta batch stok."
            ),
            evidence_complete=len(missing_notes) == 0,
            missing_evidence_notes=missing_notes,
            purchase=self._to_purchase_summary(purchase),
            purchase_item=(
                self._to_purchase_item_summary(purchase.items[0]) if purchase.items else None
            ),
            receipt=receipt_summary,
            related_batches=[self._to_batch_summary(b) for b in batches],
            corrections=corrections,
            approval_logs=self._load_audit_entries(purchase.store_id, entity_ids),
        )
