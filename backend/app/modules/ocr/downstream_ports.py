"""Explicit post-approval handoff bridges into Phase 5, Phase 6, and future Phase 11 services.

Strictly enforces PRD §16.6:
- Downstream business records can ONLY be created from a human-approved OCRDocument.
- Delegates exclusively to existing Phase 5 ConsignmentReceiptService and Phase 6
  InventoryReceivingService (zero duplicated business logic, zero bypassed validations).
- Never fabricates expiry dates: defaults to ``unknown_needs_inspection`` unless explicitly
  supplied by the human reviewer during verification.
- Never implements Phase 11 Expense tables/services inside Phase 10; provides a clean handoff port.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext
from app.db.models.ocr_document import OCRDocument, OCRExtraction
from app.modules.audit.service import AuditService
from app.modules.consignment.receipt_service import ConsignmentReceiptService
from app.modules.consignment.schemas import (
    CreateReceiptRequest,
    ExpirationStatus,
    ReceiptItemInput,
)
from app.modules.inventory.receiving_service import InventoryReceivingService
from app.modules.inventory.schemas import (
    BatchOriginClassification,
    CreateStoreOwnedBatchRequest,
)
from app.modules.ocr.enums import (
    DownstreamPostingStatus,
    OCRDocumentStatus,
    OCRDocumentType,
)
from app.modules.ocr.exceptions import InvalidOCRDataError, InvalidOCRStateError
from app.modules.ocr.serializers import (
    effective_header_values,
    line_effective_quantity,
    line_effective_unit,
    line_effective_unit_price,
)


@dataclass(frozen=True)
class DownstreamPostOutcome:
    """Result returned by post-approval downstream posting."""

    posting_status: DownstreamPostingStatus
    reference_type: str
    reference_id: str
    details: dict[str, Any] = field(default_factory=dict)


class ExpenseDocumentHandoffPort(Protocol):
    """Future Phase 11 integration seam for approved EXPENSE_RECEIPT OCR documents."""

    def accept_approved_expense_document(
        self,
        *,
        actor: AuthContext,
        document: OCRDocument,
        verified_data: dict[str, Any],
    ) -> DownstreamPostOutcome: ...


class DownstreamDocumentPoster:
    """Routes human-approved OCR documents into Phase 5/6 services or Phase 11 handoff."""

    def __init__(
        self,
        session: Session,
        *,
        expense_handoff_port: ExpenseDocumentHandoffPort | None = None,
    ) -> None:
        self._session = session
        self._expense_port = expense_handoff_port

    def post_approved_document_in_tx(
        self,
        *,
        actor: AuthContext,
        document: OCRDocument,
        extraction: OCRExtraction,
        consignment_agreement_id: uuid.UUID | None,
        audit: AuditService,
    ) -> DownstreamPostOutcome:
        """Execute downstream posting inside the caller's active ACID transaction."""
        if (
            document.processing_status != OCRDocumentStatus.APPROVED.value
            or document.approved_at is None
        ):
            raise InvalidOCRStateError(
                "Downstream records cannot be created before explicit human approval."
            )

        # Strict idempotency guard: never double-post an already-posted OCR document.
        if (
            document.downstream_posting_status
            in {
                DownstreamPostingStatus.POSTED_TO_INVENTORY.value,
                DownstreamPostingStatus.POSTED_TO_CONSIGNMENT.value,
            }
            and document.downstream_reference_id is not None
        ):
            return DownstreamPostOutcome(
                posting_status=DownstreamPostingStatus(document.downstream_posting_status),
                reference_type=document.downstream_reference_type or "unknown",
                reference_id=document.downstream_reference_id,
                details={"idempotent_replay": True},
            )

        doc_type = OCRDocumentType(document.document_type)
        eff_doc_num, eff_date, _eff_supplier, _eff_total = effective_header_values(extraction)
        received_at = (
            datetime.combine(eff_date, time(12, 0), tzinfo=UTC)
            if eff_date is not None
            else datetime.now(UTC)
        )
        # Never pass a future timestamp to Phase 5/6 receiving services.
        now = datetime.now(UTC)
        if received_at > now:
            received_at = now

        if doc_type == OCRDocumentType.EXPENSE_RECEIPT:
            if self._expense_port is not None and extraction.verified_data_json is not None:
                return self._expense_port.accept_approved_expense_document(
                    actor=actor,
                    document=document,
                    verified_data=extraction.verified_data_json,
                )
            return DownstreamPostOutcome(
                posting_status=DownstreamPostingStatus.READY_FOR_EXPENSE_PHASE11,
                reference_type="expense_handoff_pending_phase11",
                reference_id=str(document.id),
                details={
                    "message": (
                        "Verified expense receipt stored and ready for Phase 11 Expense Recording."
                    )
                },
            )

        active_items = [item for item in extraction.line_items if not item.is_deleted_by_user]
        if not active_items:
            raise InvalidOCRDataError(
                "At least one active line item is required to post this document downstream."
            )

        for item in active_items:
            qty = line_effective_quantity(item)
            if item.matched_product_id is None:
                raise InvalidOCRDataError(
                    f"Line item #{item.line_number} must be matched to an existing catalog product "
                    "before posting downstream."
                )
            if qty is None or qty <= 0:
                raise InvalidOCRDataError(
                    f"Line item #{item.line_number} requires a positive integer quantity."
                )

        if doc_type == OCRDocumentType.CONSIGNMENT_HANDOVER:
            if extraction.matched_supplier_id is None:
                raise InvalidOCRDataError(
                    "A matched active supplier is required to create a consignment receipt draft."
                )
            if consignment_agreement_id is None:
                raise InvalidOCRDataError(
                    "consignment_agreement_id is required when posting a consignment handover "
                    "document to Phase 5 ConsignmentReceipt."
                )

            receipt_items = []
            for item in active_items:
                assert item.matched_product_id is not None
                qty = line_effective_quantity(item)
                assert qty is not None
                exp_status = (
                    ExpirationStatus(item.expiration_status)
                    if item.expiration_status is not None
                    else ExpirationStatus.UNKNOWN_NEEDS_INSPECTION
                )
                exp_date = item.expiration_date if exp_status == ExpirationStatus.KNOWN else None
                receipt_items.append(
                    ReceiptItemInput(
                        product_id=item.matched_product_id,
                        quantity=qty,
                        batch_reference=(
                            f"OCR-{eff_doc_num}-L{item.line_number}"[:100]
                            if eff_doc_num
                            else f"OCR-{str(document.id)[:8]}-L{item.line_number}"
                        ),
                        expiration_status=exp_status,
                        expiration_date=exp_date,
                        notes=f"Created from approved OCR document {document.id}",
                    )
                )

            receipt_service = ConsignmentReceiptService(self._session)
            draft_receipt = receipt_service.create_receipt(
                actor,
                CreateReceiptRequest(
                    supplier_id=extraction.matched_supplier_id,
                    agreement_id=consignment_agreement_id,
                    received_at=received_at,
                    notes=f"Draft from approved OCR document {document.id}"
                    + (f" ({eff_doc_num})" if eff_doc_num else ""),
                    items=receipt_items,
                    store_id=document.store_id,
                ),
                commit=False,
                audit=audit,
            )
            return DownstreamPostOutcome(
                posting_status=DownstreamPostingStatus.POSTED_TO_CONSIGNMENT,
                reference_type="consignment_receipt",
                reference_id=str(draft_receipt.id),
                details={
                    "consignment_receipt_id": str(draft_receipt.id),
                    "receipt_number": draft_receipt.receipt_number,
                    "receipt_status": draft_receipt.status.value,
                },
            )

        if doc_type in {OCRDocumentType.PURCHASE_RECEIPT, OCRDocumentType.SUPPLIER_DOCUMENT}:
            from app.modules.purchases.schemas import PurchaseInventoryPostingStatus
            from app.modules.purchases.service import PurchaseService

            purchase_service = PurchaseService(self._session)
            purchase = purchase_service.create_purchase_from_ocr_in_tx(
                actor,
                document,
                extraction,
                audit=audit,
            )
            purchase_items_by_ocr_id = {
                pi.ocr_line_item_id: pi for pi in purchase.items if pi.ocr_line_item_id is not None
            }

            receiving_service = InventoryReceivingService(self._session)
            created_batch_ids: list[str] = []
            created_batch_codes: list[str] = []
            for item in active_items:
                assert item.matched_product_id is not None
                qty = line_effective_quantity(item)
                assert qty is not None
                exp_status = (
                    ExpirationStatus(item.expiration_status)
                    if item.expiration_status is not None
                    else ExpirationStatus.UNKNOWN_NEEDS_INSPECTION
                )
                exp_date = item.expiration_date if exp_status == ExpirationStatus.KNOWN else None
                matched_pi = purchase_items_by_ocr_id.get(item.id)
                batch = receiving_service.create_store_owned_batch(
                    actor,
                    CreateStoreOwnedBatchRequest(
                        product_id=item.matched_product_id,
                        supplier_id=extraction.matched_supplier_id,
                        quantity=qty,
                        unit=line_effective_unit(item),
                        unit_cost=line_effective_unit_price(item),
                        batch_reference=(
                            f"OCR-{eff_doc_num}-L{item.line_number}"[:100]
                            if eff_doc_num
                            else f"OCR-{str(document.id)[:8]}-L{item.line_number}"
                        ),
                        received_at=received_at,
                        expiration_status=exp_status,
                        expiry_date=exp_date,
                        expiry_source=item.expiry_source,
                        expiry_confirmed=bool(getattr(item, "expiry_confirmed", False)),
                        notes=f"Posted from approved OCR document {document.id}",
                        idempotency_key=f"ocr:{document.id}:line:{item.id}",
                        store_id=document.store_id,
                        purchase_id=purchase.id,
                        purchase_item_id=matched_pi.id if matched_pi is not None else None,
                        lot_sequence=1,
                        origin_classification=BatchOriginClassification.VERIFIED_PURCHASE,
                        reference_type="purchase_receipt",
                        reference_id=str(purchase.id),
                    ),
                    commit=False,
                    audit=audit,
                )
                if matched_pi is not None:
                    matched_pi.inventory_batch_id = batch.id
                created_batch_ids.append(str(batch.id))
                created_batch_codes.append(batch.batch_code)

            purchase.inventory_posting_status = (
                PurchaseInventoryPostingStatus.POSTED_TO_INVENTORY.value
            )
            ref_id = (
                created_batch_ids[0]
                if len(created_batch_ids) == 1
                else f"ocr_batches:{document.id}"
            )
            return DownstreamPostOutcome(
                posting_status=DownstreamPostingStatus.POSTED_TO_INVENTORY,
                reference_type="inventory_batch"
                if len(created_batch_ids) == 1
                else "inventory_batch_group",
                reference_id=ref_id,
                details={
                    "purchase_id": str(purchase.id),
                    "purchase_number": purchase.purchase_number,
                    "batch_ids": created_batch_ids,
                    "batch_codes": created_batch_codes,
                    "batch_count": len(created_batch_ids),
                },
            )

        raise InvalidOCRDataError(
            "Document type must be confirmed before posting to downstream business records."
        )
