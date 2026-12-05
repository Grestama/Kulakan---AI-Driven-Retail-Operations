"""Serializers & effective-value helpers keeping all 6 OCR data layers cleanly separated."""

from datetime import date
from decimal import Decimal
from typing import Any

from app.db.models.ocr_document import (
    OCRDocument,
    OCRDuplicateMatch,
    OCRExtraction,
    OCRExtractionField,
    OCRExtractionLineItem,
    OCRRevisionHistory,
)
from app.modules.consignment.schemas import ExpirationStatus
from app.modules.ocr.enums import (
    DownstreamPostingStatus,
    DuplicateDocumentStatus,
    DuplicateMatchReviewStatus,
    EntityMatchStatus,
    FieldValidationStatus,
    ImageQualityStatus,
    OCRDocumentStatus,
    OCRDocumentType,
    OCRExtractionStatus,
)
from app.modules.ocr.schemas import (
    OCRDocumentResponse,
    OCRDuplicateMatchResponse,
    OCRExtractionFieldResponse,
    OCRExtractionLineItemResponse,
    OCRExtractionRawResponse,
    OCRRevisionHistoryResponse,
    OCRStructuredExtractionResponse,
)


def field_effective_value(field: OCRExtractionField) -> str | None:
    """Return user-corrected value when present, otherwise normalized or extracted OCR value."""
    if field.corrected_value is not None:
        return field.corrected_value
    if field.normalized_value is not None:
        return field.normalized_value
    return field.extracted_value


def line_effective_product_name(item: OCRExtractionLineItem) -> str | None:
    return (
        item.corrected_product_name
        if item.corrected_product_name is not None
        else item.extracted_product_name
    )


def line_effective_quantity(item: OCRExtractionLineItem) -> int | None:
    return (
        item.corrected_quantity if item.corrected_quantity is not None else item.extracted_quantity
    )


def line_effective_unit_price(item: OCRExtractionLineItem) -> Decimal | None:
    return (
        item.corrected_unit_price
        if item.corrected_unit_price is not None
        else item.extracted_unit_price
    )


def line_effective_line_total(item: OCRExtractionLineItem) -> Decimal | None:
    if item.corrected_line_total is not None:
        return item.corrected_line_total
    if item.corrected_quantity is not None or item.corrected_unit_price is not None:
        qty = line_effective_quantity(item)
        price = line_effective_unit_price(item)
        if qty is not None and price is not None:
            return (Decimal(qty) * price).quantize(Decimal("0.01"))
    return item.extracted_line_total


def effective_header_values(
    extraction: OCRExtraction,
) -> tuple[str | None, date | None, str | None, Decimal | None]:
    """Compute effective (document_number, transaction_date, supplier_name, grand_total)."""
    fields_map = {f.field_name: f for f in extraction.fields}

    doc_num_field = fields_map.get("document_number")
    eff_doc_num = (
        field_effective_value(doc_num_field)
        if doc_num_field is not None
        else extraction.extracted_document_number
    )

    date_field = fields_map.get("transaction_date")
    eff_date = extraction.extracted_transaction_date
    if date_field is not None and date_field.corrected_value is not None:
        try:
            eff_date = date.fromisoformat(date_field.corrected_value)
        except ValueError:
            eff_date = extraction.extracted_transaction_date

    supplier_field = fields_map.get("supplier_name")
    eff_supplier = (
        field_effective_value(supplier_field)
        if supplier_field is not None
        else extraction.extracted_supplier_name
    )

    total_field = fields_map.get("grand_total")
    eff_total = extraction.extracted_grand_total
    if total_field is not None and total_field.corrected_value is not None:
        try:
            eff_total = Decimal(total_field.corrected_value).quantize(Decimal("0.01"))
        except Exception:
            eff_total = extraction.extracted_grand_total

    return eff_doc_num, eff_date, eff_supplier, eff_total


def compute_active_items_sum(line_items: list[OCRExtractionLineItem]) -> Decimal | None:
    """Compute arithmetic sum of effective line totals for non-deleted lines."""
    totals: list[Decimal] = []
    for item in line_items:
        if item.is_deleted_by_user:
            continue
        lt = line_effective_line_total(item)
        if lt is not None:
            totals.append(lt)
    if not totals:
        return None
    return sum(totals, Decimal("0.00")).quantize(Decimal("0.01"))


def build_verified_data_snapshot(
    document: OCRDocument,
    extraction: OCRExtraction,
) -> dict[str, Any]:
    """Construct immutable Layer 5 approved-data snapshot cleanly separated from raw OCR."""
    eff_doc_num, eff_date, eff_supplier, eff_total = effective_header_values(extraction)
    active_items = [item for item in extraction.line_items if not item.is_deleted_by_user]
    items_payload = []
    for item in active_items:
        qty = line_effective_quantity(item)
        unit_price = line_effective_unit_price(item)
        line_total = line_effective_line_total(item)
        items_payload.append(
            {
                "line_item_id": str(item.id),
                "line_number": item.line_number,
                "product_name": line_effective_product_name(item),
                "matched_product_id": str(item.matched_product_id)
                if item.matched_product_id is not None
                else None,
                "quantity": qty,
                "unit_price": str(unit_price) if unit_price is not None else None,
                "line_total": str(line_total) if line_total is not None else None,
                "expiration_status": item.expiration_status,
                "expiration_date": item.expiration_date.isoformat()
                if item.expiration_date is not None
                else None,
            }
        )
    return {
        "document_id": str(document.id),
        "extraction_id": str(extraction.id),
        "document_type": document.document_type,
        "document_number": eff_doc_num,
        "transaction_date": eff_date.isoformat() if eff_date is not None else None,
        "supplier_name": eff_supplier,
        "matched_supplier_id": str(extraction.matched_supplier_id)
        if extraction.matched_supplier_id is not None
        else None,
        "grand_total": str(eff_total) if eff_total is not None else None,
        "computed_items_sum": str(compute_active_items_sum(extraction.line_items))
        if compute_active_items_sum(extraction.line_items) is not None
        else None,
        "arithmetic_valid": extraction.arithmetic_valid,
        "items": items_payload,
    }


def to_document_response(document: OCRDocument) -> OCRDocumentResponse:
    return OCRDocumentResponse(
        id=document.id,
        store_id=document.store_id,
        uploaded_by=document.uploaded_by,
        document_type=OCRDocumentType(document.document_type),
        document_type_confirmed=document.document_type_confirmed,
        original_filename=document.original_filename,
        storage_provider=document.storage_provider,
        mime_type=document.mime_type,
        file_size_bytes=document.file_size_bytes,
        sha256_checksum=document.sha256_checksum,
        image_width=document.image_width,
        image_height=document.image_height,
        image_quality_status=ImageQualityStatus(document.image_quality_status),
        image_quality_report=document.image_quality_report_json,
        processing_status=OCRDocumentStatus(document.processing_status),
        duplicate_status=DuplicateDocumentStatus(document.duplicate_status),
        active_extraction_id=document.active_extraction_id,
        verified_by=document.verified_by,
        verified_at=document.verified_at,
        approved_by=document.approved_by,
        approved_at=document.approved_at,
        rejected_by=document.rejected_by,
        rejected_at=document.rejected_at,
        rejection_reason=document.rejection_reason,
        downstream_posting_status=DownstreamPostingStatus(document.downstream_posting_status),
        downstream_reference_type=document.downstream_reference_type,
        downstream_reference_id=document.downstream_reference_id,
        downstream_posted_at=document.downstream_posted_at,
        retention_policy_code=document.retention_policy_code,
        notes=document.notes,
        raw_file_endpoint=f"/api/v1/ocr/documents/{document.id}/file",
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def to_raw_extraction_response(extraction: OCRExtraction) -> OCRExtractionRawResponse:
    return OCRExtractionRawResponse(
        extraction_id=extraction.id,
        document_id=extraction.document_id,
        attempt_number=extraction.attempt_number,
        ocr_provider=extraction.ocr_provider,
        ocr_model_version=extraction.ocr_model_version,
        processing_status=OCRExtractionStatus(extraction.processing_status),
        raw_extracted_text=extraction.raw_extracted_text,
        raw_regions=list(extraction.raw_regions_json or []),
        preprocessing_metadata=extraction.preprocessing_metadata_json,
        overall_ocr_confidence=extraction.overall_ocr_confidence,
        processing_duration_ms=extraction.processing_duration_ms,
        error_code=extraction.error_code,
        error_message=extraction.error_message,
        created_at=extraction.created_at,
    )


def to_field_response(field: OCRExtractionField) -> OCRExtractionFieldResponse:
    return OCRExtractionFieldResponse(
        id=field.id,
        field_name=field.field_name,
        extracted_value=field.extracted_value,
        normalized_value=field.normalized_value,
        corrected_value=field.corrected_value,
        effective_value=field_effective_value(field),
        ocr_confidence=field.ocr_confidence,
        extraction_confidence=field.extraction_confidence,
        source_text=field.source_text,
        bounding_box=field.bounding_box_json,
        validation_status=FieldValidationStatus(field.validation_status),
        validation_note=field.validation_note,
        corrected_by=field.corrected_by,
        corrected_at=field.corrected_at,
    )


def to_line_item_response(item: OCRExtractionLineItem) -> OCRExtractionLineItemResponse:
    return OCRExtractionLineItemResponse(
        id=item.id,
        line_number=item.line_number,
        raw_line_text=item.raw_line_text,
        extracted_product_name=item.extracted_product_name,
        extracted_quantity=item.extracted_quantity,
        extracted_unit_price=item.extracted_unit_price,
        extracted_line_total=item.extracted_line_total,
        corrected_product_name=item.corrected_product_name,
        corrected_quantity=item.corrected_quantity,
        corrected_unit_price=item.corrected_unit_price,
        corrected_line_total=item.corrected_line_total,
        effective_product_name=line_effective_product_name(item),
        effective_quantity=line_effective_quantity(item),
        effective_unit_price=line_effective_unit_price(item),
        effective_line_total=line_effective_line_total(item),
        expiration_status=(
            ExpirationStatus(item.expiration_status) if item.expiration_status is not None else None
        ),
        expiration_date=item.expiration_date,
        matched_product_id=item.matched_product_id,
        product_match_status=EntityMatchStatus(item.product_match_status),
        product_match_score=item.product_match_score,
        product_match_candidates=list(item.product_match_candidates_json or []),
        ocr_confidence=item.ocr_confidence,
        extraction_confidence=item.extraction_confidence,
        bounding_box=item.bounding_box_json,
        arithmetic_consistent=item.arithmetic_consistent,
        validation_status=FieldValidationStatus(item.validation_status),
        validation_note=item.validation_note,
        is_deleted_by_user=item.is_deleted_by_user,
        corrected_by=item.corrected_by,
        corrected_at=item.corrected_at,
    )


def to_duplicate_match_response(match: OCRDuplicateMatch) -> OCRDuplicateMatchResponse:
    matched_doc = match.matched_document
    return OCRDuplicateMatchResponse(
        id=match.id,
        document_id=match.document_id,
        matched_document_id=match.matched_document_id,
        matched_original_filename=matched_doc.original_filename if matched_doc else None,
        matched_document_status=(
            OCRDocumentStatus(matched_doc.processing_status) if matched_doc else None
        ),
        similarity_score=match.similarity_score,
        match_reasons=list(match.match_reasons_json or []),
        evidence=match.evidence_json,
        review_status=DuplicateMatchReviewStatus(match.review_status),
        reviewed_by=match.reviewed_by,
        reviewed_at=match.reviewed_at,
        review_note=match.review_note,
        created_at=match.created_at,
    )


def to_revision_response(revision: OCRRevisionHistory) -> OCRRevisionHistoryResponse:
    return OCRRevisionHistoryResponse(
        id=revision.id,
        document_id=revision.document_id,
        extraction_id=revision.extraction_id,
        action=revision.action,
        previous_status=revision.previous_status,
        new_status=revision.new_status,
        changed_fields=revision.changed_fields_json,
        reason=revision.reason,
        actor_id=revision.actor_id,
        created_at=revision.created_at,
    )


def to_structured_extraction_response(
    document: OCRDocument,
    extraction: OCRExtraction,
    duplicate_matches: list[OCRDuplicateMatch],
) -> OCRStructuredExtractionResponse:
    eff_doc_num, eff_date, eff_supplier, eff_total = effective_header_values(extraction)
    return OCRStructuredExtractionResponse(
        document=to_document_response(document),
        extraction_id=extraction.id,
        attempt_number=extraction.attempt_number,
        ocr_provider=extraction.ocr_provider,
        processing_status=OCRExtractionStatus(extraction.processing_status),
        overall_ocr_confidence=extraction.overall_ocr_confidence,
        extracted_document_number=extraction.extracted_document_number,
        extracted_transaction_date=extraction.extracted_transaction_date,
        extracted_supplier_name=extraction.extracted_supplier_name,
        matched_supplier_id=extraction.matched_supplier_id,
        supplier_match_status=EntityMatchStatus(extraction.supplier_match_status),
        supplier_match_score=extraction.supplier_match_score,
        supplier_match_candidates=list(extraction.supplier_match_candidates_json or []),
        extracted_grand_total=extraction.extracted_grand_total,
        effective_document_number=eff_doc_num,
        effective_transaction_date=eff_date,
        effective_supplier_name=eff_supplier,
        effective_grand_total=eff_total,
        computed_active_items_sum=compute_active_items_sum(extraction.line_items),
        arithmetic_valid=extraction.arithmetic_valid,
        arithmetic_warnings=list(extraction.arithmetic_warnings_json or []),
        thresholds_calibrated=False,
        structured_extraction_snapshot=extraction.structured_extraction_json,
        verified_data_snapshot=extraction.verified_data_json,
        fields=[to_field_response(f) for f in extraction.fields],
        line_items=[to_line_item_response(item) for item in extraction.line_items],
        duplicate_matches=[to_duplicate_match_response(m) for m in duplicate_matches],
    )
