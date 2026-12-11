"""FR-022 (P0) Human Verification, Correction Versioning, Approval & Rejection Service.

Enforces strict 6-layer data separation:
- Raw OCR text/regions and initial structured machine snapshot are NEVER mutated by human edits.
- Every edit records a before/after diff into append-only ``OCRRevisionHistory`` + ``AuditLog``.
- Unapproved or rejected documents NEVER touch Inventory, Consignment, or Expense records.
- Approval atomically snapshots ``verified_data_json`` and (only when explicitly requested via
  ``post_to_downstream=True``) delegates inside the same ACID transaction to Phase 5/6 services.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.db.models.ocr_document import (
    OCRDocument,
    OCRExtraction,
    OCRExtractionField,
    OCRExtractionLineItem,
    OCRFailureRecord,
    OCRFieldCorrection,
    OCRRevisionHistory,
)
from app.db.models.product import Product
from app.db.models.product_alias import ProductAlias
from app.db.models.supplier import Supplier
from app.modules.audit.service import AuditService
from app.modules.consignment.schemas import ExpirationStatus
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.units import resolve_exact_conversion_factor
from app.modules.ocr.downstream_ports import DownstreamDocumentPoster, ExpenseDocumentHandoffPort
from app.modules.ocr.duplicate_service import DuplicateDocumentDetector
from app.modules.ocr.enums import (
    EDITABLE_REVIEW_DOCUMENT_STATUSES,
    DownstreamPostingStatus,
    DuplicateDocumentStatus,
    EntityMatchStatus,
    FieldValidationStatus,
    OCRDocumentStatus,
    OCRDocumentType,
    OCRExtractionStatus,
    OCRFailureCategory,
)
from app.modules.ocr.exceptions import (
    InvalidOCRDataError,
    InvalidOCRStateError,
    OCRDocumentNotFoundError,
)
from app.modules.ocr.repository import OCRRepository
from app.modules.ocr.schemas import (
    ApproveOCRDocumentRequest,
    OCRDocumentResponse,
    OCRStructuredExtractionResponse,
    QuickCreateSupplierContactRequest,
    RejectOCRDocumentRequest,
    SubmitVerificationRequest,
    UpdateOCRFieldsRequest,
)
from app.modules.ocr.serializers import (
    build_verified_data_snapshot,
    compute_active_items_sum,
    compute_expected_net_total,
    effective_header_charges,
    effective_header_values,
    field_effective_value,
    line_effective_line_total,
    line_effective_product_name,
    line_effective_quantity,
    line_effective_unit,
    line_effective_unit_price,
    to_document_response,
    to_structured_extraction_response,
)
from app.modules.products.validators import clean_display_text, normalize_catalog_text
from app.shared.exceptions.base import ForbiddenError


def _recompute_extraction_arithmetic(extraction: OCRExtraction) -> None:
    """Recompute line-level & document-level arithmetic checks strictly on effective values."""
    warnings: list[str] = []
    any_mismatch = False
    for item in extraction.line_items:
        if item.is_deleted_by_user:
            continue
        qty = line_effective_quantity(item)
        price = line_effective_unit_price(item)
        line_total = line_effective_line_total(item)
        if qty is not None and price is not None and line_total is not None:
            expected = (Decimal(qty) * price).quantize(Decimal("0.01"))
            if abs(expected - line_total) > Decimal("1.00"):
                item.arithmetic_consistent = False
                any_mismatch = True
                warnings.append(
                    f"Baris #{item.line_number}: {qty} x Rp{price:,.2f} = Rp{expected:,.2f}, "
                    f"tetapi subtotal tercatat Rp{line_total:,.2f}."
                )
            else:
                item.arithmetic_consistent = True
        else:
            item.arithmetic_consistent = None

    _doc_num, _tx_date, _sup, eff_grand_total = effective_header_values(extraction)
    eff_disc, eff_tax, eff_fee, _store_info, _notes = effective_header_charges(extraction)
    items_sum = compute_active_items_sum(extraction.line_items)
    expected_net = compute_expected_net_total(items_sum, eff_disc, eff_tax, eff_fee)
    if eff_grand_total is not None and expected_net is not None:
        if abs(eff_grand_total - expected_net) > Decimal("1.00"):
            any_mismatch = True
            if eff_disc or eff_tax or eff_fee:
                warnings.append(
                    f"Perhitungan bersih item (Rp{expected_net:,.2f}) tidak sama dengan "
                    f"grand total (Rp{eff_grand_total:,.2f})."
                )
            else:
                warnings.append(
                    f"Jumlah seluruh item (Rp{items_sum:,.2f}) tidak sama dengan grand total "
                    f"(Rp{eff_grand_total:,.2f})."
                )
        extraction.arithmetic_valid = not any_mismatch
    elif any_mismatch:
        extraction.arithmetic_valid = False
    else:
        extraction.arithmetic_valid = None
    extraction.arithmetic_warnings_json = warnings


class OCRVerificationService:
    """Handles human corrections, verification submission, explicit approval, and rejection."""

    def __init__(
        self,
        session: Session,
        *,
        expense_handoff_port: ExpenseDocumentHandoffPort | None = None,
    ) -> None:
        self._session = session
        self._repo = OCRRepository(session)
        self._audit = AuditService(session)
        self._duplicates = DuplicateDocumentDetector(session)
        self._poster = DownstreamDocumentPoster(
            session,
            expense_handoff_port=expense_handoff_port,
        )

    def _get_or_create_field_in_tx(
        self,
        document: OCRDocument,
        extraction: OCRExtraction,
        field_name: str,
    ) -> OCRExtractionField:
        existing = self._repo.get_field_by_name(extraction.id, field_name)
        if existing is not None:
            return existing
        created = OCRExtractionField(
            store_id=document.store_id,
            document_id=document.id,
            extraction_id=extraction.id,
            field_name=field_name,
            extracted_value=None,
            normalized_value=None,
            validation_status=FieldValidationStatus.USER_CORRECTED.value,
        )
        self._session.add(created)
        self._session.flush()
        return created

    def update_extracted_data(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: UpdateOCRFieldsRequest,
    ) -> OCRStructuredExtractionResponse:
        """Apply human corrections on Layer 4 columns without touching raw OCR or snapshot."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to edit OCR extracted data.")

        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        current_status = OCRDocumentStatus(document.processing_status)
        if current_status not in EDITABLE_REVIEW_DOCUMENT_STATUSES:
            raise InvalidOCRStateError(
                f"OCR document in status '{current_status.value}' cannot be edited."
            )
        if document.active_extraction_id is None:
            raise InvalidOCRStateError(
                "OCR document has no active extraction yet; run processing first."
            )

        extraction = self._repo.get_extraction_by_id(
            document.active_extraction_id,
            for_update=True,
        )
        if extraction is None:
            raise OCRDocumentNotFoundError("Active OCR extraction was not found.")

        now = datetime.now(UTC)
        changed_fields: dict[str, Any] = {}

        # 1. Document type confirmation / correction
        if payload.document_type is not None:
            if document.document_type != payload.document_type.value:
                changed_fields["document_type"] = {
                    "before": document.document_type,
                    "after": payload.document_type.value,
                }
                document.document_type = payload.document_type.value
            document.document_type_confirmed = payload.document_type != OCRDocumentType.UNKNOWN

        # 2. Header field corrections (strictly writing to corrected_value!)
        header_updates: list[tuple[str, str | None]] = []
        if payload.document_number is not None:
            cleaned = clean_display_text(
                payload.document_number,
                field_name="Document number",
                max_length=100,
            )
            header_updates.append(("document_number", cleaned))
        if payload.transaction_date is not None:
            header_updates.append(("transaction_date", payload.transaction_date.isoformat()))
        if payload.supplier_name is not None:
            cleaned = clean_display_text(
                payload.supplier_name,
                field_name="Supplier name",
                max_length=200,
            )
            header_updates.append(("supplier_name", cleaned))
        if payload.grand_total is not None:
            header_updates.append(
                ("grand_total", str(payload.grand_total.quantize(Decimal("0.01"))))
            )
        if payload.discount_amount is not None:
            header_updates.append(
                ("discount_amount", str(payload.discount_amount.quantize(Decimal("0.01"))))
            )
        if payload.tax_amount is not None:
            header_updates.append(("tax_amount", str(payload.tax_amount.quantize(Decimal("0.01")))))
        if payload.additional_fee_amount is not None:
            header_updates.append(
                (
                    "additional_fee_amount",
                    str(payload.additional_fee_amount.quantize(Decimal("0.01"))),
                )
            )
        if payload.store_info is not None:
            cleaned = clean_display_text(
                payload.store_info,
                field_name="Store info",
                max_length=300,
            )
            header_updates.append(("store_info", cleaned))
        if payload.receipt_notes is not None:
            cleaned = clean_display_text(
                payload.receipt_notes,
                field_name="Receipt notes",
                max_length=500,
            )
            header_updates.append(("receipt_notes", cleaned))

        cleaned_reason = (
            clean_display_text(payload.reason, field_name="Reason", max_length=500)
            if payload.reason is not None
            else None
        )

        for fname, new_val in header_updates:
            field_row = self._get_or_create_field_in_tx(document, extraction, fname)
            prev_effective = field_effective_value(field_row)
            field_row.corrected_value = new_val
            field_row.validation_status = FieldValidationStatus.USER_CORRECTED.value
            field_row.validation_note = "Dikoreksi secara manual oleh pengguna."
            field_row.corrected_by = actor.user_id
            field_row.corrected_at = now
            changed_fields[fname] = {"before": prev_effective, "after": new_val}
            if prev_effective != new_val:
                self._session.add(
                    OCRFieldCorrection(
                        store_id=document.store_id,
                        document_id=document.id,
                        extraction_id=extraction.id,
                        line_item_id=None,
                        field_name=fname,
                        original_ocr_value=field_row.extracted_value,
                        previous_value=prev_effective,
                        corrected_value=new_val,
                        validation_status=FieldValidationStatus.USER_CORRECTED.value,
                        failure_category=(
                            payload.failure_category.value if payload.failure_category else None
                        ),
                        ocr_confidence_at_edit=field_row.ocr_confidence,
                        reason=cleaned_reason,
                        corrected_by=actor.user_id,
                    )
                )

        if payload.failure_category is not None and header_updates:
            self._session.add(
                OCRFailureRecord(
                    store_id=document.store_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    failure_category=payload.failure_category.value,
                    source_stage="human_correction",
                    field_name=header_updates[0][0],
                    detail=cleaned_reason or "Dilaporkan pengguna saat koreksi header nota.",
                    actor_id=actor.user_id,
                )
            )

        # 3. Matched supplier selection / clearing (store-scoped, never auto-creating suppliers!)
        if payload.clear_matched_supplier:
            if extraction.matched_supplier_id is not None:
                changed_fields["matched_supplier_id"] = {
                    "before": str(extraction.matched_supplier_id),
                    "after": None,
                }
            extraction.matched_supplier_id = None
            extraction.supplier_match_status = EntityMatchStatus.NOT_FOUND.value
        elif payload.matched_supplier_id is not None:
            supplier = self._session.get(Supplier, payload.matched_supplier_id)
            if supplier is None:
                raise InvalidOCRDataError("Selected supplier was not found.")
            assert_same_store(actor, supplier.store_id)
            prev_sup = (
                str(extraction.matched_supplier_id)
                if extraction.matched_supplier_id is not None
                else None
            )
            extraction.matched_supplier_id = supplier.id
            extraction.supplier_match_status = EntityMatchStatus.MATCHED.value
            changed_fields["matched_supplier_id"] = {
                "before": prev_sup,
                "after": str(supplier.id),
            }

        # 4. Line item edits, additions, or soft-deletions
        line_diffs: list[dict[str, Any]] = []
        for item_edit in payload.line_items:
            if item_edit.expiration_status is not None or item_edit.expiration_date is not None:
                exp_status = item_edit.expiration_status
                if exp_status == ExpirationStatus.KNOWN and item_edit.expiration_date is None:
                    raise InvalidOCRDataError(
                        "expiration_date wajib diisi jika expiration_status bernilai 'known'."
                    )
                if (
                    exp_status
                    in {
                        ExpirationStatus.UNKNOWN_NEEDS_INSPECTION,
                        ExpirationStatus.NOT_APPLICABLE,
                    }
                    and item_edit.expiration_date is not None
                ):
                    raise InvalidOCRDataError(
                        "expiration_date harus kosong bila expiration_status bukan 'known'."
                    )
                if exp_status is None and item_edit.expiration_date is not None:
                    raise InvalidOCRDataError(
                        "Sertakan expiration_status='known' saat mengisi expiration_date."
                    )

            matched_product: Product | None = None
            if item_edit.matched_product_id is not None and not item_edit.clear_matched_product:
                matched_product = self._session.get(Product, item_edit.matched_product_id)
                if matched_product is None:
                    raise InvalidOCRDataError(
                        f"Catalog product '{item_edit.matched_product_id}' was not found."
                    )
                assert_same_store(actor, matched_product.store_id)

            if item_edit.line_item_id is not None:
                line = self._repo.get_line_item_by_id(extraction.id, item_edit.line_item_id)
                if line is None:
                    raise OCRDocumentNotFoundError(
                        f"Line item '{item_edit.line_item_id}' was not found on active extraction."
                    )
                before_state = {
                    "product_name": line_effective_product_name(line),
                    "quantity": line_effective_quantity(line),
                    "unit": line_effective_unit(line),
                    "unit_price": str(line_effective_unit_price(line))
                    if line_effective_unit_price(line) is not None
                    else None,
                    "line_total": str(line_effective_line_total(line))
                    if line_effective_line_total(line) is not None
                    else None,
                    "matched_product_id": str(line.matched_product_id)
                    if line.matched_product_id is not None
                    else None,
                    "expiration_date": (
                        line.expiration_date.isoformat()
                        if line.expiration_date is not None
                        else None
                    ),
                    "is_deleted_by_user": line.is_deleted_by_user,
                }
                orig_line_values = {
                    "item_name": line.extracted_product_name,
                    "quantity": (
                        str(line.extracted_quantity)
                        if line.extracted_quantity is not None
                        else None
                    ),
                    "unit": getattr(line, "extracted_unit", None),
                    "unit_price": (
                        f"{line.extracted_unit_price:.2f}"
                        if line.extracted_unit_price is not None
                        else None
                    ),
                    "subtotal": (
                        f"{line.extracted_line_total:.2f}"
                        if line.extracted_line_total is not None
                        else None
                    ),
                    "matched_product_id": None,
                    "expiration_date": (
                        line.extracted_expiry_date.isoformat()
                        if getattr(line, "extracted_expiry_date", None) is not None
                        else None
                    ),
                }
                if item_edit.delete:
                    line.is_deleted_by_user = True
                if item_edit.product_name is not None:
                    line.corrected_product_name = clean_display_text(
                        item_edit.product_name,
                        field_name="Product name",
                        max_length=255,
                    )
                if item_edit.quantity is not None:
                    line.corrected_quantity = item_edit.quantity
                if item_edit.unit is not None:
                    line.corrected_unit = clean_display_text(
                        item_edit.unit,
                        field_name="Unit",
                        max_length=50,
                    ).lower()
                if item_edit.unit_price is not None:
                    line.corrected_unit_price = item_edit.unit_price.quantize(Decimal("0.01"))
                if item_edit.line_total is not None:
                    line.corrected_line_total = item_edit.line_total.quantize(Decimal("0.01"))
                elif item_edit.quantity is not None or item_edit.unit_price is not None:
                    qty_eff = line_effective_quantity(line)
                    price_eff = line_effective_unit_price(line)
                    if qty_eff is not None and price_eff is not None:
                        line.corrected_line_total = (Decimal(qty_eff) * price_eff).quantize(
                            Decimal("0.01")
                        )
                if item_edit.clear_matched_product:
                    line.matched_product_id = None
                    line.product_match_status = EntityMatchStatus.NOT_FOUND.value
                elif matched_product is not None:
                    line.matched_product_id = matched_product.id
                    line.product_match_status = EntityMatchStatus.MATCHED.value
                if item_edit.expiration_status is not None:
                    line.expiration_status = item_edit.expiration_status.value
                    line.expiration_date = (
                        item_edit.expiration_date
                        if item_edit.expiration_status == ExpirationStatus.KNOWN
                        else None
                    )
                    if item_edit.expiry_source in {
                        "none",
                        "ocr_explicit",
                        "manual",
                        "default_shelf_life_estimated",
                    }:
                        line.expiry_source = item_edit.expiry_source
                    else:
                        line.expiry_source = (
                            "manual"
                            if item_edit.expiration_status == ExpirationStatus.KNOWN
                            else "none"
                        )
                    if item_edit.expiry_confirmed is not None:
                        line.expiry_confirmed = bool(item_edit.expiry_confirmed)
                    else:
                        line.expiry_confirmed = (
                            item_edit.expiration_status == ExpirationStatus.KNOWN
                            and line.expiry_source != "default_shelf_life_estimated"
                        )
                    self._audit.record_event(
                        store_id=document.store_id,
                        actor_id=actor.user_id,
                        action=(
                            "ocr_document.expiry_confirmed"
                            if line.expiry_confirmed
                            else "ocr_document.expiry_entered"
                        ),
                        entity_type="ocr_document",
                        entity_id=document.id,
                        metadata={
                            "line_item_id": str(line.id),
                            "expiration_status": line.expiration_status,
                            "expiration_date": (
                                line.expiration_date.isoformat() if line.expiration_date else None
                            ),
                            "expiry_source": line.expiry_source,
                            "expiry_confirmed": line.expiry_confirmed,
                        },
                    )
                elif item_edit.expiry_confirmed is not None:
                    line.expiry_confirmed = bool(item_edit.expiry_confirmed)
                    if line.expiry_confirmed:
                        self._audit.record_event(
                            store_id=document.store_id,
                            actor_id=actor.user_id,
                            action="ocr_document.expiry_confirmed",
                            entity_type="ocr_document",
                            entity_id=document.id,
                            metadata={
                                "line_item_id": str(line.id),
                                "expiration_date": (
                                    line.expiration_date.isoformat()
                                    if line.expiration_date
                                    else None
                                ),
                                "expiry_source": line.expiry_source,
                            },
                        )
                if line.entry_source != "manual":
                    line.entry_source = "ocr_corrected"
                line.validation_status = FieldValidationStatus.USER_CORRECTED.value
                line.validation_note = (
                    clean_display_text(item_edit.note, field_name="Line note", max_length=500)
                    if item_edit.note is not None
                    else "Dikoreksi secara manual oleh pengguna."
                )
                line.corrected_by = actor.user_id
                line.corrected_at = now
                after_state = {
                    "product_name": line_effective_product_name(line),
                    "quantity": line_effective_quantity(line),
                    "unit": line_effective_unit(line),
                    "unit_price": str(line_effective_unit_price(line))
                    if line_effective_unit_price(line) is not None
                    else None,
                    "line_total": str(line_effective_line_total(line))
                    if line_effective_line_total(line) is not None
                    else None,
                    "matched_product_id": str(line.matched_product_id)
                    if line.matched_product_id is not None
                    else None,
                    "expiration_date": (
                        line.expiration_date.isoformat()
                        if line.expiration_date is not None
                        else None
                    ),
                    "is_deleted_by_user": line.is_deleted_by_user,
                }
                line_fail_cat = item_edit.failure_category or payload.failure_category
                item_reason = (
                    clean_display_text(item_edit.note, field_name="Line note", max_length=500)
                    if item_edit.note is not None
                    else cleaned_reason
                )
                sub_pairs = [
                    ("item_name", before_state["product_name"], after_state["product_name"]),
                    (
                        "quantity",
                        str(before_state["quantity"])
                        if before_state["quantity"] is not None
                        else None,
                        str(after_state["quantity"])
                        if after_state["quantity"] is not None
                        else None,
                    ),
                    ("unit", before_state["unit"], after_state["unit"]),
                    ("unit_price", before_state["unit_price"], after_state["unit_price"]),
                    ("subtotal", before_state["line_total"], after_state["line_total"]),
                    (
                        "matched_product_id",
                        before_state["matched_product_id"],
                        after_state["matched_product_id"],
                    ),
                    (
                        "expiration_date",
                        before_state["expiration_date"],
                        after_state["expiration_date"],
                    ),
                ]
                for sub_key, prev_sub, next_sub in sub_pairs:
                    if prev_sub != next_sub:
                        self._session.add(
                            OCRFieldCorrection(
                                store_id=document.store_id,
                                document_id=document.id,
                                extraction_id=extraction.id,
                                line_item_id=line.id,
                                field_name=sub_key,
                                original_ocr_value=orig_line_values.get(sub_key),
                                previous_value=prev_sub,
                                corrected_value=next_sub,
                                validation_status=line.validation_status,
                                failure_category=line_fail_cat.value if line_fail_cat else None,
                                ocr_confidence_at_edit=line.ocr_confidence,
                                reason=item_reason,
                                corrected_by=actor.user_id,
                            )
                        )
                if item_edit.delete and not before_state["is_deleted_by_user"]:
                    self._session.add(
                        OCRFieldCorrection(
                            store_id=document.store_id,
                            document_id=document.id,
                            extraction_id=extraction.id,
                            line_item_id=line.id,
                            field_name="line_deleted",
                            original_ocr_value=orig_line_values["item_name"],
                            previous_value="active",
                            corrected_value="deleted",
                            validation_status=line.validation_status,
                            failure_category=line_fail_cat.value if line_fail_cat else None,
                            ocr_confidence_at_edit=line.ocr_confidence,
                            reason=item_reason,
                            corrected_by=actor.user_id,
                        )
                    )
                if line_fail_cat is not None:
                    self._session.add(
                        OCRFailureRecord(
                            store_id=document.store_id,
                            document_id=document.id,
                            extraction_id=extraction.id,
                            failure_category=line_fail_cat.value,
                            source_stage="human_correction",
                            field_name=f"line:{line.line_number}",
                            detail=item_reason or "Dilaporkan pengguna saat koreksi baris item.",
                            actor_id=actor.user_id,
                        )
                    )
                line_diffs.append(
                    {
                        "action": "deleted" if item_edit.delete else "updated",
                        "line_item_id": str(line.id),
                        "before": before_state,
                        "after": after_state,
                    }
                )
            else:
                if item_edit.delete:
                    raise InvalidOCRDataError(
                        "line_item_id is required when marking a line item as deleted."
                    )
                if item_edit.product_name is None and matched_product is None:
                    raise InvalidOCRDataError(
                        "New manual line item requires product_name or matched_product_id."
                    )
                cleaned_name = (
                    clean_display_text(
                        item_edit.product_name,
                        field_name="Product name",
                        max_length=255,
                    )
                    if item_edit.product_name is not None
                    else (matched_product.name if matched_product is not None else None)
                )
                unit_price = (
                    item_edit.unit_price.quantize(Decimal("0.01"))
                    if item_edit.unit_price is not None
                    else None
                )
                line_total = (
                    item_edit.line_total.quantize(Decimal("0.01"))
                    if item_edit.line_total is not None
                    else (
                        (Decimal(item_edit.quantity) * unit_price).quantize(Decimal("0.01"))
                        if item_edit.quantity is not None and unit_price is not None
                        else None
                    )
                )
                new_line = OCRExtractionLineItem(
                    store_id=document.store_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    line_number=self._repo.next_line_number(extraction.id),
                    raw_line_text=None,
                    extracted_product_name=None,
                    extracted_quantity=None,
                    extracted_unit_price=None,
                    extracted_line_total=None,
                    corrected_product_name=cleaned_name,
                    corrected_quantity=item_edit.quantity,
                    corrected_unit=(
                        clean_display_text(item_edit.unit, field_name="Unit", max_length=50).lower()
                        if item_edit.unit is not None
                        else "pcs"
                    ),
                    corrected_unit_price=unit_price,
                    corrected_line_total=line_total,
                    extracted_expiry_date=None,
                    expiry_source=(
                        "manual"
                        if item_edit.expiration_status == ExpirationStatus.KNOWN
                        else "none"
                    ),
                    entry_source="manual",
                    expiration_status=(
                        item_edit.expiration_status.value
                        if item_edit.expiration_status is not None
                        else None
                    ),
                    expiration_date=(
                        item_edit.expiration_date
                        if item_edit.expiration_status == ExpirationStatus.KNOWN
                        else None
                    ),
                    matched_product_id=matched_product.id if matched_product else None,
                    product_match_status=(
                        EntityMatchStatus.MATCHED.value
                        if matched_product is not None
                        else EntityMatchStatus.NOT_FOUND.value
                    ),
                    validation_status=FieldValidationStatus.USER_CORRECTED.value,
                    validation_note="Ditambahkan secara manual oleh pengguna.",
                    corrected_by=actor.user_id,
                    corrected_at=now,
                )
                self._session.add(new_line)
                self._session.flush()
                line_fail_cat = item_edit.failure_category or payload.failure_category
                self._session.add(
                    OCRFieldCorrection(
                        store_id=document.store_id,
                        document_id=document.id,
                        extraction_id=extraction.id,
                        line_item_id=new_line.id,
                        field_name="line_added",
                        original_ocr_value=None,
                        previous_value=None,
                        corrected_value=cleaned_name,
                        validation_status=new_line.validation_status,
                        failure_category=line_fail_cat.value if line_fail_cat else None,
                        ocr_confidence_at_edit=None,
                        reason=cleaned_reason or "Item ditambahkan manual oleh pengguna.",
                        corrected_by=actor.user_id,
                    )
                )
                line_diffs.append(
                    {
                        "action": "added",
                        "line_item_id": str(new_line.id),
                        "after": {
                            "product_name": cleaned_name,
                            "quantity": item_edit.quantity,
                            "unit_price": str(unit_price) if unit_price is not None else None,
                            "line_total": str(line_total) if line_total is not None else None,
                            "matched_product_id": str(matched_product.id)
                            if matched_product
                            else None,
                        },
                    }
                )

        if line_diffs:
            changed_fields["line_items"] = line_diffs

        if not changed_fields:
            raise InvalidOCRDataError("No field or line item updates were provided.")

        # Any edit invalidates prior verification stamp until user re-verifies or approves
        document.verified_by = None
        document.verified_at = None
        document.processing_status = OCRDocumentStatus.NEEDS_REVIEW.value
        self._session.flush()

        reloaded_ext = self._repo.get_extraction_by_id(extraction.id)
        assert reloaded_ext is not None
        _recompute_extraction_arithmetic(reloaded_ext)
        self._duplicates.scan_after_extraction_in_tx(document, reloaded_ext)

        self._session.add(
            OCRRevisionHistory(
                store_id=document.store_id,
                document_id=document.id,
                extraction_id=extraction.id,
                action="fields_corrected",
                previous_status=current_status.value,
                new_status=document.processing_status,
                changed_fields_json=changed_fields,
                reason=cleaned_reason,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="ocr_document.fields_corrected",
            entity_type="ocr_document",
            entity_id=document.id,
            metadata={
                "extraction_id": str(extraction.id),
                "changed_keys": sorted(changed_fields.keys()),
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        final_doc = self._repo.get_document_by_id(document.id)
        final_ext = self._repo.get_extraction_by_id(extraction.id)
        assert final_doc is not None and final_ext is not None
        duplicates = self._repo.list_duplicate_matches_for_document(final_doc.id)
        return to_structured_extraction_response(final_doc, final_ext, duplicates)

    def submit_verification(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: SubmitVerificationRequest,
    ) -> OCRStructuredExtractionResponse:
        """Record human verification checkpoint without mutating official business tables."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to verify OCR documents.")

        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        current_status = OCRDocumentStatus(document.processing_status)
        if current_status not in EDITABLE_REVIEW_DOCUMENT_STATUSES:
            raise InvalidOCRStateError(
                f"OCR document in status '{current_status.value}' cannot be verified."
            )
        if document.active_extraction_id is None:
            raise InvalidOCRStateError("OCR document must be processed before verification.")

        extraction = self._repo.get_extraction_by_id(
            document.active_extraction_id,
            for_update=True,
        )
        if extraction is None:
            raise OCRDocumentNotFoundError("Active OCR extraction was not found.")

        if payload.document_type is not None:
            document.document_type = payload.document_type.value
            document.document_type_confirmed = payload.document_type != OCRDocumentType.UNKNOWN

        now = datetime.now(UTC)
        document.verified_by = actor.user_id
        document.verified_at = now
        cleaned_notes = (
            clean_display_text(payload.notes, field_name="Notes", max_length=500)
            if payload.notes is not None
            else None
        )
        if cleaned_notes is not None:
            document.notes = cleaned_notes

        for field_row in extraction.fields:
            if field_row.validation_status != FieldValidationStatus.USER_CORRECTED.value:
                field_row.validation_status = FieldValidationStatus.USER_VERIFIED.value
        for item in extraction.line_items:
            if (
                not item.is_deleted_by_user
                and item.validation_status != FieldValidationStatus.USER_CORRECTED.value
            ):
                item.validation_status = FieldValidationStatus.USER_VERIFIED.value

        self._session.add(
            OCRRevisionHistory(
                store_id=document.store_id,
                document_id=document.id,
                extraction_id=extraction.id,
                action="verification_submitted",
                previous_status=current_status.value,
                new_status=document.processing_status,
                changed_fields_json={
                    "document_type": document.document_type,
                    "verified_at": now.isoformat(),
                },
                reason=cleaned_notes,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="ocr_document.verified",
            entity_type="ocr_document",
            entity_id=document.id,
            metadata={"extraction_id": str(extraction.id)},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        final_doc = self._repo.get_document_by_id(document.id)
        final_ext = self._repo.get_extraction_by_id(extraction.id)
        assert final_doc is not None and final_ext is not None
        duplicates = self._repo.list_duplicate_matches_for_document(final_doc.id)
        return to_structured_extraction_response(final_doc, final_ext, duplicates)

    def approve_document(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: ApproveOCRDocumentRequest,
    ) -> OCRStructuredExtractionResponse:
        """Explicitly approve verified OCR data and optionally post downstream atomically."""
        if not (
            actor.has_permission(Permission.OCR_PROCESS)
            and actor.has_permission(Permission.PURCHASES_APPROVE)
        ):
            raise ForbiddenError(
                "Persetujuan akhir nota pembelian memerlukan izin Pemilik Toko."
            )

        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        current_status = OCRDocumentStatus(document.processing_status)
        cleaned_idem = (
            payload.idempotency_key.strip() if payload.idempotency_key is not None else None
        )
        if current_status == OCRDocumentStatus.APPROVED:
            if payload.idempotent_replay_if_approved or (
                cleaned_idem is not None and document.approval_idempotency_key == cleaned_idem
            ):
                existing_ext = (
                    self._repo.get_extraction_by_id(document.active_extraction_id)
                    if document.active_extraction_id is not None
                    else None
                )
                if existing_ext is not None:
                    duplicates = self._repo.list_duplicate_matches_for_document(document.id)
                    return to_structured_extraction_response(
                        document,
                        existing_ext,
                        duplicates,
                        idempotent_replay=True,
                    )
            raise InvalidOCRStateError("OCR document has already been approved.")
        if current_status == OCRDocumentStatus.REJECTED:
            raise InvalidOCRStateError("Rejected OCR document cannot be approved.")
        if current_status not in EDITABLE_REVIEW_DOCUMENT_STATUSES:
            raise InvalidOCRStateError(
                f"OCR document in status '{current_status.value}' cannot be approved yet."
            )
        if document.active_extraction_id is None:
            raise InvalidOCRStateError("OCR document must be processed before approval.")

        extraction = self._repo.get_extraction_by_id(
            document.active_extraction_id,
            for_update=True,
        )
        if extraction is None:
            raise OCRDocumentNotFoundError("Active OCR extraction was not found.")

        # FR-023 duplicate approval guard
        dup_status = DuplicateDocumentStatus(document.duplicate_status)
        if dup_status == DuplicateDocumentStatus.CONFIRMED_DUPLICATE:
            raise InvalidOCRStateError(
                "Dokumen telah dikonfirmasi sebagai duplikat dan tidak dapat disetujui "
                "menjadi catatan resmi."
            )
        if (
            dup_status == DuplicateDocumentStatus.SUSPECTED
            and not payload.confirm_duplicate_override
        ):
            raise InvalidOCRStateError(
                "Terdapat indikasi dokumen duplikat yang belum ditinjau. Tinjau peringatan "
                "duplikat terlebih dahulu atau aktifkan confirm_duplicate_override."
            )

        if payload.document_type is not None:
            document.document_type = payload.document_type.value
        effective_type = OCRDocumentType(document.document_type)
        if effective_type == OCRDocumentType.UNKNOWN:
            raise InvalidOCRDataError(
                "Jenis dokumen (document_type) wajib dikonfirmasi sebelum persetujuan."
            )

        # Validate minimum verified business fields
        active_items = [item for item in extraction.line_items if not item.is_deleted_by_user]
        if effective_type in {
            OCRDocumentType.PURCHASE_RECEIPT,
            OCRDocumentType.SUPPLIER_DOCUMENT,
            OCRDocumentType.CONSIGNMENT_HANDOVER,
        }:
            if not active_items:
                raise InvalidOCRDataError(
                    "Minimal satu baris item aktif diperlukan sebelum menyetujui nota barang."
                )
            for item in active_items:
                if not line_effective_product_name(item):
                    raise InvalidOCRDataError(
                        f"Baris #{item.line_number} tidak memiliki nama produk yang valid."
                    )
                qty = line_effective_quantity(item)
                if qty is None or qty <= 0:
                    raise InvalidOCRDataError(
                        f"Baris #{item.line_number} harus memiliki kuantitas positif."
                    )
        elif effective_type == OCRDocumentType.EXPENSE_RECEIPT:
            _doc_num, _tx_date, _sup, eff_total = effective_header_values(extraction)
            if eff_total is None and not active_items:
                raise InvalidOCRDataError(
                    "Bukti pengeluaran memerlukan total nominal atau rincian item "
                    "sebelum disetujui."
                )

        now = datetime.now(UTC)
        previous_doc_status = document.processing_status
        document.document_type_confirmed = True
        document.processing_status = OCRDocumentStatus.APPROVED.value
        document.approved_by = actor.user_id
        document.approved_at = now
        if cleaned_idem:
            document.approval_idempotency_key = cleaned_idem
        if document.verified_by is None:
            document.verified_by = actor.user_id
            document.verified_at = now

        # Freeze Layer 5 Verified Data snapshot separate from immutable Layer 2/3 OCR data
        snapshot = build_verified_data_snapshot(document, extraction)
        extraction.verified_data_json = snapshot

        downstream_details: dict[str, Any] = {}
        try:
            if payload.post_to_downstream:
                outcome = self._poster.post_approved_document_in_tx(
                    actor=actor,
                    document=document,
                    extraction=extraction,
                    consignment_agreement_id=payload.consignment_agreement_id,
                    audit=self._audit,
                )
                document.downstream_posting_status = outcome.posting_status.value
                document.downstream_reference_type = outcome.reference_type
                document.downstream_reference_id = outcome.reference_id
                document.downstream_posted_at = now
                downstream_details = dict(outcome.details)
                extraction.verified_data_json = {
                    **snapshot,
                    "downstream_posting_status": outcome.posting_status.value,
                    "downstream_reference_type": outcome.reference_type,
                    "downstream_reference_id": outcome.reference_id,
                    "downstream_details": downstream_details,
                }
            elif effective_type == OCRDocumentType.EXPENSE_RECEIPT:
                document.downstream_posting_status = (
                    DownstreamPostingStatus.READY_FOR_EXPENSE_PHASE11.value
                )
                document.downstream_reference_type = "expense_handoff_pending_phase11"
                document.downstream_reference_id = str(document.id)
                document.downstream_posted_at = now
            elif payload.create_purchase_record and effective_type in {
                OCRDocumentType.PURCHASE_RECEIPT,
                OCRDocumentType.SUPPLIER_DOCUMENT,
            }:
                from app.modules.purchases.service import PurchaseService

                purchase = PurchaseService(self._session).create_purchase_from_ocr_in_tx(
                    actor,
                    document,
                    extraction,
                    audit=self._audit,
                )
                document.downstream_posting_status = (
                    DownstreamPostingStatus.PENDING_DOWNSTREAM_ACTION.value
                )
                document.downstream_reference_type = "purchase"
                document.downstream_reference_id = str(purchase.id)
                document.downstream_posted_at = now
                downstream_details = {
                    "purchase_id": str(purchase.id),
                    "purchase_number": purchase.purchase_number,
                    "inventory_posting_status": purchase.inventory_posting_status,
                }
                extraction.verified_data_json = {
                    **snapshot,
                    "purchase_id": str(purchase.id),
                    "purchase_number": purchase.purchase_number,
                }
            else:
                document.downstream_posting_status = (
                    DownstreamPostingStatus.PENDING_DOWNSTREAM_ACTION.value
                )

            cleaned_note = (
                clean_display_text(
                    payload.approval_note,
                    field_name="Approval note",
                    max_length=500,
                )
                if payload.approval_note is not None
                else None
            )
            self._session.add(
                OCRRevisionHistory(
                    store_id=document.store_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    action="document_approved",
                    previous_status=current_status.value,
                    new_status=document.processing_status,
                    changed_fields_json={
                        "document_type": document.document_type,
                        "post_to_downstream": payload.post_to_downstream,
                        "downstream_posting_status": document.downstream_posting_status,
                        "downstream_reference_type": document.downstream_reference_type,
                        "downstream_reference_id": document.downstream_reference_id,
                        "downstream_details": downstream_details,
                        "confirm_duplicate_override": payload.confirm_duplicate_override,
                    },
                    reason=cleaned_note,
                    actor_id=actor.user_id,
                )
            )
            if payload.save_confirmed_aliases:
                self._persist_confirmed_aliases_in_tx(
                    actor=actor,
                    document=document,
                    extraction=extraction,
                    active_items=active_items,
                )

            self._audit.record_event(
                store_id=document.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="ocr_document.approved",
                entity_type="ocr_document",
                entity_id=document.id,
                previous_value={"processing_status": previous_doc_status},
                new_value={
                    "processing_status": document.processing_status,
                    "document_type": document.document_type,
                    "downstream_posting_status": document.downstream_posting_status,
                    "downstream_reference_id": document.downstream_reference_id,
                },
                metadata={
                    "extraction_id": str(extraction.id),
                    "document_type": document.document_type,
                    "downstream_posting_status": document.downstream_posting_status,
                    "downstream_reference_id": document.downstream_reference_id,
                },
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        final_doc = self._repo.get_document_by_id(document.id)
        final_ext = self._repo.get_extraction_by_id(extraction.id)
        assert final_doc is not None and final_ext is not None
        duplicates = self._repo.list_duplicate_matches_for_document(final_doc.id)
        return to_structured_extraction_response(final_doc, final_ext, duplicates)

    def reject_document(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: RejectOCRDocumentRequest,
    ) -> OCRDocumentResponse:
        """Reject an OCR document cleanly without creating any downstream business records."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to reject OCR documents.")

        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        current_status = OCRDocumentStatus(document.processing_status)
        if current_status in {
            OCRDocumentStatus.APPROVED,
            OCRDocumentStatus.REJECTED,
            OCRDocumentStatus.PROCESSING,
        }:
            raise InvalidOCRStateError(
                f"OCR document in status '{current_status.value}' cannot be rejected."
            )

        cleaned_reason = clean_display_text(
            payload.reason,
            field_name="Rejection reason",
            max_length=500,
        )
        now = datetime.now(UTC)
        document.processing_status = OCRDocumentStatus.REJECTED.value
        document.rejected_by = actor.user_id
        document.rejected_at = now
        document.rejection_reason = cleaned_reason

        rej_cat = payload.failure_category or OCRFailureCategory.INVALID_EXTRACTION
        self._session.add(
            OCRFailureRecord(
                store_id=document.store_id,
                document_id=document.id,
                extraction_id=document.active_extraction_id,
                failure_category=rej_cat.value,
                source_stage="human_rejection",
                error_code="DOCUMENT_REJECTED",
                detail=cleaned_reason,
                actor_id=actor.user_id,
            )
        )
        self._session.add(
            OCRRevisionHistory(
                store_id=document.store_id,
                document_id=document.id,
                extraction_id=document.active_extraction_id,
                action="document_rejected",
                previous_status=current_status.value,
                new_status=document.processing_status,
                changed_fields_json={"rejection_reason": cleaned_reason},
                reason=cleaned_reason,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="ocr_document.rejected",
            entity_type="ocr_document",
            entity_id=document.id,
            metadata={"rejection_reason": cleaned_reason},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        return to_document_response(document)

    def create_manual_draft(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> OCRStructuredExtractionResponse:
        """Open a manual-entry verification workspace on an uploaded or failed receipt image."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to open manual receipt draft.")

        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        current_status = OCRDocumentStatus(document.processing_status)
        if current_status in {OCRDocumentStatus.APPROVED, OCRDocumentStatus.REJECTED}:
            raise InvalidOCRStateError(
                f"Dokumen '{current_status.value}' tidak dapat diubah menjadi draf manual."
            )
        if current_status in EDITABLE_REVIEW_DOCUMENT_STATUSES and document.active_extraction_id:
            existing = self._repo.get_extraction_by_id(document.active_extraction_id)
            if existing is not None:
                duplicates = self._repo.list_duplicate_matches_for_document(document.id)
                return to_structured_extraction_response(document, existing, duplicates)

        attempt_number = self._repo.next_extraction_attempt_number(document.id)
        extraction = OCRExtraction(
            store_id=document.store_id,
            document_id=document.id,
            attempt_number=attempt_number,
            ocr_provider="manual_entry",
            ocr_model_version="manual",
            processing_status=OCRExtractionStatus.PARTIAL.value,
            raw_extracted_text="",
            raw_regions_json=[],
            arithmetic_warnings_json=[],
            created_by=actor.user_id,
        )
        self._session.add(extraction)
        self._session.flush()

        for field_name in ("document_number", "transaction_date", "supplier_name", "grand_total"):
            self._session.add(
                OCRExtractionField(
                    store_id=document.store_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    field_name=field_name,
                    extracted_value=None,
                    normalized_value=None,
                    validation_status=FieldValidationStatus.MISSING.value,
                    validation_note="Draf input manual — silakan lengkapi berdasarkan foto nota.",
                )
            )

        document.active_extraction_id = extraction.id
        document.processing_status = OCRDocumentStatus.NEEDS_REVIEW.value
        document.verified_by = None
        document.verified_at = None

        self._session.add(
            OCRRevisionHistory(
                store_id=document.store_id,
                document_id=document.id,
                extraction_id=extraction.id,
                action="manual_draft_opened",
                previous_status=current_status.value,
                new_status=document.processing_status,
                changed_fields_json={"attempt_number": attempt_number},
                reason="Pengguna membuka pengisian manual berdampingan foto asli.",
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="ocr_document.manual_draft_opened",
            entity_type="ocr_document",
            entity_id=document.id,
            metadata={"extraction_id": str(extraction.id), "attempt_number": attempt_number},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        reloaded_doc = self._repo.get_document_by_id(document.id)
        reloaded_ext = self._repo.get_extraction_by_id(extraction.id)
        assert reloaded_doc is not None and reloaded_ext is not None
        duplicates = self._repo.list_duplicate_matches_for_document(reloaded_doc.id)
        return to_structured_extraction_response(reloaded_doc, reloaded_ext, duplicates)

    def _persist_confirmed_aliases_in_tx(
        self,
        *,
        actor: AuthContext,
        document: OCRDocument,
        extraction: OCRExtraction,
        active_items: list[OCRExtractionLineItem],
    ) -> list[str]:
        """Controlled Phase 12G alias learning on owner approval (tenant-scoped, conflict-safe)."""
        created_aliases: list[str] = []
        for item in active_items:
            raw_name = (item.extracted_product_name or "").strip()
            if not raw_name or item.matched_product_id is None:
                continue
            product = self._session.get(Product, item.matched_product_id)
            if product is None or product.store_id != document.store_id:
                continue

            norm_raw = normalize_catalog_text(raw_name)
            norm_canonical = normalize_catalog_text(product.name)
            if not norm_raw or len(norm_raw) < 2 or norm_raw == norm_canonical:
                continue

            # Ensure line unit is compatible with catalog product unit before learning alias
            eff_unit = line_effective_unit(item)
            if eff_unit:
                try:
                    resolve_exact_conversion_factor(
                        eff_unit,
                        product.unit,
                        pack_size=product.default_purchase_pack_size,
                    )
                except InvalidInventoryDataError:
                    continue

            # Never auto-merge if this normalized alias already belongs to another product in store
            conflict_stmt = (
                select(ProductAlias)
                .join(Product, Product.id == ProductAlias.product_id)
                .where(
                    Product.store_id == document.store_id,
                    ProductAlias.normalized_alias == norm_raw,
                    ProductAlias.is_active.is_(True),
                )
            )
            existing_aliases = list(self._session.scalars(conflict_stmt).all())
            if existing_aliases:
                continue

            canonical_conflict = self._session.scalars(
                select(Product.id).where(
                    Product.store_id == document.store_id,
                    Product.normalized_name == norm_raw,
                    Product.id != product.id,
                )
            ).first()
            if canonical_conflict is not None:
                continue

            self._session.add(
                ProductAlias(
                    product_id=product.id,
                    alias=raw_name[:200],
                    normalized_alias=norm_raw[:200],
                    is_active=True,
                    created_by=actor.user_id,
                )
            )
            self._session.flush()
            created_aliases.append(raw_name)
            self._audit.record_event(
                store_id=document.store_id,
                actor_id=actor.user_id,
                action="product_alias.confirmed",
                entity_type="product",
                entity_id=product.id,
                metadata={
                    "document_id": str(document.id),
                    "extraction_id": str(extraction.id),
                    "alias": raw_name[:200],
                    "normalized_alias": norm_raw[:200],
                },
            )
        return created_aliases

    def quick_create_supplier_contact(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        payload: QuickCreateSupplierContactRequest,
    ) -> OCRStructuredExtractionResponse:
        """Create a store-owned supplier contact from receipt review (no portal account)."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError(
                "Insufficient permissions to create supplier contact from receipt."
            )

        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)
        if document.active_extraction_id is None:
            raise InvalidOCRStateError("OCR document must be processed before linking a supplier.")
        extraction = self._repo.get_extraction_by_id(
            document.active_extraction_id,
            for_update=True,
        )
        if extraction is None:
            raise OCRDocumentNotFoundError("Active OCR extraction was not found.")

        cleaned_name = clean_display_text(payload.name, field_name="Supplier name", max_length=150)
        norm_name = normalize_catalog_text(cleaned_name)
        existing = self._session.scalars(
            select(Supplier).where(
                Supplier.store_id == document.store_id,
                Supplier.normalized_name == norm_name,
            )
        ).first()
        if existing is not None:
            supplier = existing
        else:
            cleaned_phone = (
                clean_display_text(payload.phone, field_name="Phone", max_length=32)
                if payload.phone
                else None
            )
            cleaned_address = (
                clean_display_text(payload.address, field_name="Address", max_length=400)
                if payload.address
                else None
            )
            supplier = Supplier(
                store_id=document.store_id,
                supplier_code=f"SUP-OCR-{uuid.uuid4().hex[:8].upper()}",
                name=cleaned_name,
                normalized_name=norm_name,
                phone=cleaned_phone,
                address=cleaned_address,
                cooperation_status="active",
                created_by=actor.user_id,
                updated_by=actor.user_id,
            )
            self._session.add(supplier)
            self._session.flush()

        extraction.matched_supplier_id = supplier.id
        extraction.supplier_match_status = EntityMatchStatus.MATCHED.value
        extraction.supplier_match_score = Decimal("1.0000")
        self._audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="supplier.mapped",
            entity_type="ocr_document",
            entity_id=document.id,
            metadata={
                "supplier_id": str(supplier.id),
                "supplier_name": supplier.name,
                "created_new_contact": existing is None,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        final_doc = self._repo.get_document_by_id(document.id)
        final_ext = self._repo.get_extraction_by_id(extraction.id)
        assert final_doc is not None and final_ext is not None
        duplicates = self._repo.list_duplicate_matches_for_document(final_doc.id)
        return to_structured_extraction_response(final_doc, final_ext, duplicates)

    def apply_default_shelf_life_estimate(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        line_item_id: uuid.UUID,
    ) -> OCRStructuredExtractionResponse:
        """Apply product default shelf life as an UNVERIFIED estimate (expiry_confirmed=False)."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to update receipt expiry estimate.")

        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)
        if document.active_extraction_id is None:
            raise InvalidOCRStateError("OCR document must be processed first.")
        extraction = self._repo.get_extraction_by_id(
            document.active_extraction_id,
            for_update=True,
        )
        if extraction is None:
            raise OCRDocumentNotFoundError("Active OCR extraction was not found.")

        line = next((it for it in extraction.line_items if it.id == line_item_id), None)
        if line is None:
            raise InvalidOCRDataError("Line item was not found on this extraction.")
        if line.matched_product_id is None:
            raise InvalidOCRDataError(
                "Petakan baris item ke produk katalog terlebih dahulu untuk memakai "
                "perkiraan masa simpan."
            )
        product = self._session.get(Product, line.matched_product_id)
        if product is None or product.shelf_life_days is None or product.shelf_life_days <= 0:
            raise InvalidOCRDataError(
                "Produk ini belum memiliki konfigurasi masa simpan bawaan (shelf_life_days)."
            )

        _doc_num, eff_tx_date, _sup, _total = effective_header_values(extraction)
        base_date = eff_tx_date or datetime.now(UTC).date()
        estimated_expiry = base_date + timedelta(days=int(product.shelf_life_days))

        line.expiration_status = ExpirationStatus.KNOWN.value
        line.expiration_date = estimated_expiry
        line.expiry_source = "default_shelf_life_estimated"
        line.expiry_confirmed = False
        line.validation_note = (
            f"Perkiraan kedaluwarsa (+{product.shelf_life_days} hari dari {base_date.isoformat()}) "
            "— belum dikonfirmasi sebagai tanggal faktual kemasan."
        )
        line.corrected_by = actor.user_id
        line.corrected_at = datetime.now(UTC)

        self._audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="ocr_document.expiry_entered",
            entity_type="ocr_document",
            entity_id=document.id,
            metadata={
                "line_item_id": str(line.id),
                "estimated_expiry_date": estimated_expiry.isoformat(),
                "shelf_life_days": product.shelf_life_days,
                "expiry_source": "default_shelf_life_estimated",
                "expiry_confirmed": False,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        final_doc = self._repo.get_document_by_id(document.id)
        final_ext = self._repo.get_extraction_by_id(extraction.id)
        assert final_doc is not None and final_ext is not None
        duplicates = self._repo.list_duplicate_matches_for_document(final_doc.id)
        return to_structured_extraction_response(final_doc, final_ext, duplicates)
