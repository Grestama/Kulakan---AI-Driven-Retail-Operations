"""Phase 4 Three-Axis Confidence Architecture, Review Classification & Business Validation.

Strictly separates three independent quality signals without merging them into fake
composite probabilities:
1. ``ocr_confidence`` — raw probability supplied by the OCR engine (or ``None`` when unavailable).
2. ``extraction_quality`` — deterministic rule/heuristic parsing quality (explicitly tagged
   ``is_model_probability=False``).
3. ``business_validation`` — culinary/purchasing domain rules that ALWAYS run regardless of
   how high OCR confidence is.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from app.modules.consignment.schemas import ExpirationStatus
from app.modules.inventory.units import (
    get_unit_dimension,
)
from app.modules.inventory.units import (
    normalize_unit as _normalize_unit_text,
)
from app.modules.ocr.enums import (
    ConfidenceGranularity,
    ConfidenceLevel,
    FieldValidationStatus,
    HITLReviewStatus,
    OCRDocumentStatus,
    OCRDocumentType,
)

if TYPE_CHECKING:
    from app.db.models.ocr_document import OCRDocument, OCRExtraction, OCRExtractionLineItem

THRESHOLDS_CALIBRATED = False
CALIBRATION_POLICY_NOTE = (
    "Ambang batas klasifikasi confidence masih bersifat sementara (belum dikalibrasi "
    "dengan dataset beranotasi 30 nota fisik UMKM). Validasi bisnis tetap wajib dijalankan."
)

# Provisional differentiated thresholds per field importance (Section D).
# Financial & numeric fields enforce stricter bounds than descriptive text fields.
PROVISIONAL_FIELD_THRESHOLDS: dict[str, dict[str, float]] = {
    "grand_total": {"high": 0.94, "medium": 0.82},
    "quantity": {"high": 0.93, "medium": 0.80},
    "unit_price": {"high": 0.93, "medium": 0.80},
    "subtotal": {"high": 0.93, "medium": 0.80},
    "transaction_date": {"high": 0.90, "medium": 0.78},
    "item_name": {"high": 0.85, "medium": 0.70},
    "unit": {"high": 0.85, "medium": 0.70},
    "document_number": {"high": 0.85, "medium": 0.70},
    "supplier_name": {"high": 0.84, "medium": 0.68},
}


class OCRConfidenceAxis(BaseModel):
    """Axis 1: Native confidence probability directly from the OCR provider."""

    raw_provider_score: float | None = Field(default=None, ge=0.0, le=1.0)
    granularity: ConfidenceGranularity = ConfidenceGranularity.NONE
    provider_supplied: bool = False
    note: str | None = None


class ExtractionQualityAxis(BaseModel):
    """Axis 2: Deterministic structuring/parsing quality (never presented as ML probability)."""

    heuristic_score: float | None = Field(default=None, ge=0.0, le=1.0)
    status: Literal["strong", "partial", "ambiguous", "unreadable", "missing"] = "partial"
    basis: Literal["rule_based_heuristic", "user_manual_entry"] = "rule_based_heuristic"
    is_model_probability: Literal[False] = False
    note: str | None = None


class BusinessValidationAxis(BaseModel):
    """Axis 3: Culinary UMKM business validation state independent of OCR scores."""

    status: Literal["passed", "warning", "failed", "pending_mapping", "not_applicable"] = "passed"
    rule_codes: list[str] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)


class BusinessRuleFinding(BaseModel):
    """Single actionable business validation finding attached to a document, header, or item."""

    rule_code: str
    severity: Literal["info", "warning", "error"]
    scope: Literal["document", "header", "line_item"]
    field_name: str
    line_item_id: str | None = None
    message: str


class FieldReviewClassification(BaseModel):
    """Unified Human-in-the-Loop classification explaining what needs owner attention."""

    confidence_level: ConfidenceLevel
    hitl_status: HITLReviewStatus
    requires_review: bool
    priority: Literal["critical", "high", "normal", "none"]
    reason: str


class ThreeAxisFieldAssessment(BaseModel):
    """Complete 3-axis validation state for one header or line-item field."""

    field_name: str
    label: str
    effective_value: str | None = None
    raw_ocr_value: str | None = None
    is_corrected: bool = False
    ocr_confidence: OCRConfidenceAxis
    extraction_quality: ExtractionQualityAxis
    business_validation: BusinessValidationAxis
    review: FieldReviewClassification


class ConfidencePolicyMetadata(BaseModel):
    """Explicit transparency metadata for UI & audit reporting."""

    thresholds_calibrated: bool = THRESHOLDS_CALIBRATED
    calibration_note: str = CALIBRATION_POLICY_NOTE
    provider_confidence_available: bool = False
    provider_confidence_granularity: ConfidenceGranularity = ConfidenceGranularity.NONE
    field_thresholds: dict[str, dict[str, float]] = Field(
        default_factory=lambda: dict(PROVISIONAL_FIELD_THRESHOLDS)
    )


class DocumentReviewSummary(BaseModel):
    """Document-level summary counts across all evaluated fields and active line items."""

    total_fields_evaluated: int = 0
    high_confidence_count: int = 0
    medium_confidence_count: int = 0
    low_confidence_count: int = 0
    missing_count: int = 0
    user_corrected_count: int = 0
    approved_count: int = 0
    unreviewed_count: int = 0
    business_rule_warning_count: int = 0
    business_rule_failed_count: int = 0
    fields_requiring_review_count: int = 0
    items_requiring_review_count: int = 0
    blocking_rules_present: bool = False


class ExtractionEvaluationBundle(BaseModel):
    """Structured output attached cleanly to OCRStructuredExtractionResponse."""

    policy: ConfidencePolicyMetadata
    summary: DocumentReviewSummary
    header_assessments: dict[str, ThreeAxisFieldAssessment]
    line_assessments: dict[str, dict[str, ThreeAxisFieldAssessment]]
    business_rule_findings: list[BusinessRuleFinding]


def _to_float_opt(val: Any) -> float | None:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if 0.0 <= num <= 1.0:
        return round(num, 4)
    return None


def _granularity_enum(raw: Any) -> ConfidenceGranularity:
    try:
        return ConfidenceGranularity(str(raw or "none"))
    except ValueError:
        return ConfidenceGranularity.NONE


def _units_convertible(receipt_unit: str, catalog_unit: str) -> bool:
    d1 = get_unit_dimension(receipt_unit)
    d2 = get_unit_dimension(catalog_unit)
    return bool(d1 is not None and d2 is not None and d1[0] == d2[0])


def _build_field_assessment(
    *,
    field_key: str,
    threshold_key: str,
    label: str,
    effective_value: str | None,
    raw_ocr_value: str | None,
    is_corrected: bool,
    is_manual_entry: bool,
    is_approved: bool,
    provider_score: float | None,
    granularity: ConfidenceGranularity,
    heuristic_score: float | None,
    validation_status: str,
    validation_note: str | None,
    findings: list[BusinessRuleFinding],
    priority_if_review: Literal["critical", "high", "normal"],
) -> ThreeAxisFieldAssessment:
    has_value = effective_value is not None and str(effective_value).strip() != ""
    is_unreadable = validation_status == FieldValidationStatus.UNREADABLE.value
    is_ambiguous = validation_status == FieldValidationStatus.AMBIGUOUS.value

    # Axis 1: Pure OCR provider confidence
    if is_manual_entry or provider_score is None:
        ocr_axis = OCRConfidenceAxis(
            raw_provider_score=None,
            granularity=ConfidenceGranularity.NONE,
            provider_supplied=False,
            note=(
                "Diinput manual oleh pengguna."
                if is_manual_entry
                else "Provider OCR tidak menyediakan skor confidence untuk field ini."
            ),
        )
    else:
        ocr_axis = OCRConfidenceAxis(
            raw_provider_score=provider_score,
            granularity=granularity,
            provider_supplied=True,
            note=f"Skor asli provider pada granularitas '{granularity.value}'.",
        )

    # Axis 2: Deterministic extraction quality (explicitly non-probability)
    if is_manual_entry:
        ex_status: Literal["strong", "partial", "ambiguous", "unreadable", "missing"] = (
            "strong" if has_value else "missing"
        )
        ex_axis = ExtractionQualityAxis(
            heuristic_score=None,
            status=ex_status,
            basis="user_manual_entry",
            is_model_probability=False,
            note="Nilai berasal dari input atau koreksi manual.",
        )
    else:
        if not has_value and not is_unreadable:
            ex_status = "missing"
        elif is_unreadable:
            ex_status = "unreadable"
        elif is_ambiguous:
            ex_status = "ambiguous"
        elif heuristic_score is not None and heuristic_score >= 0.85:
            ex_status = "strong"
        else:
            ex_status = "partial"
        ex_axis = ExtractionQualityAxis(
            heuristic_score=heuristic_score,
            status=ex_status,
            basis="rule_based_heuristic",
            is_model_probability=False,
            note=validation_note,
        )

    # Axis 3: Business validation
    has_error = any(f.severity == "error" for f in findings)
    has_warning = any(f.severity == "warning" for f in findings)
    has_mapping_pending = any(f.rule_code == "PRODUCT_MAPPING_REQUIRED" for f in findings)
    if has_error:
        biz_status: Literal["passed", "warning", "failed", "pending_mapping", "not_applicable"] = (
            "failed"
        )
    elif has_mapping_pending:
        biz_status = "pending_mapping"
    elif has_warning:
        biz_status = "warning"
    else:
        biz_status = "passed"

    biz_axis = BusinessValidationAxis(
        status=biz_status,
        rule_codes=[f.rule_code for f in findings],
        messages=[f.message for f in findings],
    )

    # Confidence bucket (Section D)
    bounds = PROVISIONAL_FIELD_THRESHOLDS.get(threshold_key, {"high": 0.88, "medium": 0.72})
    if not has_value and not is_unreadable:
        conf_level = ConfidenceLevel.MISSING
    elif is_unreadable or (
        provider_score is not None and provider_score < bounds["medium"] and not is_corrected
    ):
        conf_level = ConfidenceLevel.LOW
    elif is_corrected and has_value and biz_status == "passed":
        conf_level = ConfidenceLevel.HIGH
    elif (
        is_ambiguous
        or (provider_score is None and not is_manual_entry)
        or (provider_score is not None and provider_score < bounds["high"])
    ):
        conf_level = ConfidenceLevel.MEDIUM
    elif provider_score is not None and provider_score >= bounds["high"]:
        conf_level = ConfidenceLevel.HIGH
    else:
        conf_level = ConfidenceLevel.HIGH if has_value else ConfidenceLevel.MISSING

    # Review necessity & HITL status (Section D.7 & Section G)
    requires_review = (
        has_error
        or has_warning
        or has_mapping_pending
        or conf_level in {ConfidenceLevel.LOW, ConfidenceLevel.MEDIUM, ConfidenceLevel.MISSING}
        or (not THRESHOLDS_CALIBRATED and not is_corrected and not is_approved)
    )

    if is_approved and not has_error and not has_warning:
        hitl_status = HITLReviewStatus.APPROVED
    elif has_error:
        hitl_status = HITLReviewStatus.LOW_CONFIDENCE
    elif conf_level == ConfidenceLevel.MISSING:
        hitl_status = HITLReviewStatus.MISSING
    elif is_corrected and not has_warning and not has_mapping_pending:
        hitl_status = HITLReviewStatus.USER_CORRECTED
    elif conf_level == ConfidenceLevel.LOW:
        hitl_status = HITLReviewStatus.LOW_CONFIDENCE
    elif requires_review:
        hitl_status = HITLReviewStatus.NEEDS_REVIEW
    else:
        hitl_status = HITLReviewStatus.UNREVIEWED

    if has_error:
        reason = findings[0].message
        priority: Literal["critical", "high", "normal", "none"] = "critical"
    elif has_warning or has_mapping_pending:
        reason = next(
            f.message
            for f in findings
            if f.severity == "warning" or f.rule_code == "PRODUCT_MAPPING_REQUIRED"
        )
        priority = priority_if_review
    elif conf_level == ConfidenceLevel.MISSING:
        reason = "Nilai tidak ditemukan pada nota (missing)."
        priority = priority_if_review
    elif conf_level == ConfidenceLevel.LOW:
        reason = validation_note or "Tingkat keyakinan bacaan rendah; wajib diperiksa."
        priority = priority_if_review
    elif is_corrected:
        reason = "Telah dikoreksi pengguna."
        priority = "none"
    elif is_approved:
        reason = "Telah disetujui."
        priority = "none"
    else:
        reason = (
            "Perlu verifikasi singkat karena threshold belum dikalibrasi."
            if not THRESHOLDS_CALIBRATED
            else "Membutuhkan pemeriksaan."
        )
        priority = priority_if_review if requires_review else "none"

    return ThreeAxisFieldAssessment(
        field_name=field_key,
        label=label,
        effective_value=effective_value,
        raw_ocr_value=raw_ocr_value,
        is_corrected=is_corrected,
        ocr_confidence=ocr_axis,
        extraction_quality=ex_axis,
        business_validation=biz_axis,
        review=FieldReviewClassification(
            confidence_level=conf_level,
            hitl_status=hitl_status,
            requires_review=requires_review,
            priority=priority,
            reason=reason,
        ),
    )


def evaluate_extraction_quality_and_validation(
    document: OCRDocument,
    extraction: OCRExtraction,
    *,
    today: date | None = None,
) -> ExtractionEvaluationBundle:
    """Evaluate 3-axis confidence, HITL statuses, and Section H business rules deterministically."""
    ref_today = today or date.today()
    doc_type = OCRDocumentType(document.document_type)
    is_purchase_doc = doc_type in {
        OCRDocumentType.PURCHASE_RECEIPT,
        OCRDocumentType.SUPPLIER_DOCUMENT,
    }
    is_approved = document.processing_status == OCRDocumentStatus.APPROVED.value
    is_manual_doc = extraction.ocr_provider == "manual_entry"
    doc_granularity = _granularity_enum(getattr(extraction, "confidence_granularity", "none"))
    provider_conf_avail = bool(getattr(extraction, "confidence_available", False)) or (
        extraction.overall_ocr_confidence is not None
    )

    fields_map = {f.field_name: f for f in extraction.fields}
    all_findings: list[BusinessRuleFinding] = []
    header_findings: dict[str, list[BusinessRuleFinding]] = {
        "document_number": [],
        "transaction_date": [],
        "supplier_name": [],
        "grand_total": [],
    }

    # Resolve effective header values safely
    doc_num_row = fields_map.get("document_number")
    eff_doc_num = (
        doc_num_row.corrected_value
        if doc_num_row and doc_num_row.corrected_value is not None
        else (
            doc_num_row.normalized_value
            if doc_num_row and doc_num_row.normalized_value is not None
            else extraction.extracted_document_number
        )
    )

    date_row = fields_map.get("transaction_date")
    eff_date = extraction.extracted_transaction_date
    if date_row and date_row.corrected_value is not None:
        try:
            eff_date = date.fromisoformat(date_row.corrected_value)
        except ValueError:
            eff_date = extraction.extracted_transaction_date

    sup_row = fields_map.get("supplier_name")
    eff_supplier = (
        sup_row.corrected_value
        if sup_row and sup_row.corrected_value is not None
        else extraction.extracted_supplier_name
    )

    gt_row = fields_map.get("grand_total")
    eff_grand_total = extraction.extracted_grand_total
    if gt_row and gt_row.corrected_value is not None:
        try:
            eff_grand_total = Decimal(gt_row.corrected_value).quantize(Decimal("0.01"))
        except Exception:
            eff_grand_total = extraction.extracted_grand_total

    # Effective charges for net grand total check
    def _charge(fname: str, fallback: Decimal | None) -> Decimal:
        row = fields_map.get(fname)
        if row and row.corrected_value is not None:
            try:
                return Decimal(row.corrected_value).quantize(Decimal("0.01"))
            except Exception:
                return fallback or Decimal("0.00")
        return fallback or Decimal("0.00")

    eff_disc = _charge("discount_amount", getattr(extraction, "extracted_discount_amount", None))
    eff_tax = _charge("tax_amount", getattr(extraction, "extracted_tax_amount", None))
    eff_fee = _charge(
        "additional_fee_amount", getattr(extraction, "extracted_additional_fee", None)
    )

    # Rule 4: Transaction date validity
    if eff_date is None:
        f = BusinessRuleFinding(
            rule_code="TRANSACTION_DATE_MISSING",
            severity="warning",
            scope="header",
            field_name="transaction_date",
            message="Tanggal transaksi tidak terdeteksi; lengkapi atau konfirmasi saat verifikasi.",
        )
        header_findings["transaction_date"].append(f)
        all_findings.append(f)
    else:
        if eff_date > ref_today + timedelta(days=1):
            f = BusinessRuleFinding(
                rule_code="TRANSACTION_DATE_FUTURE",
                severity="error",
                scope="header",
                field_name="transaction_date",
                message=(
                    f"Tanggal transaksi ({eff_date.isoformat()}) berada di masa depan; "
                    "periksa agar tidak tertukar dengan tanggal kedaluwarsa."
                ),
            )
            header_findings["transaction_date"].append(f)
            all_findings.append(f)
        elif eff_date < ref_today - timedelta(days=365 * 5):
            f = BusinessRuleFinding(
                rule_code="TRANSACTION_DATE_OUT_OF_RANGE",
                severity="warning",
                scope="header",
                field_name="transaction_date",
                message=f"Tanggal transaksi ({eff_date.isoformat()}) lebih dari 5 tahun lalu.",
            )
            header_findings["transaction_date"].append(f)
            all_findings.append(f)

    if date_row and date_row.validation_status == FieldValidationStatus.AMBIGUOUS.value:
        f = BusinessRuleFinding(
            rule_code="TRANSACTION_DATE_AMBIGUOUS",
            severity="warning",
            scope="header",
            field_name="transaction_date",
            message=date_row.validation_note
            or "Format tanggal nota ambigu (dd/mm vs mm/dd); konfirmasi ulang.",
        )
        header_findings["transaction_date"].append(f)
        all_findings.append(f)

    # Rule 2 (Header charges / grand total non-negative) & Rule 7 (Grand total check)
    if eff_grand_total is not None and eff_grand_total < Decimal("0.00"):
        f = BusinessRuleFinding(
            rule_code="NEGATIVE_PRICE",
            severity="error",
            scope="header",
            field_name="grand_total",
            message="Total nota tidak boleh bernilai negatif.",
        )
        header_findings["grand_total"].append(f)
        all_findings.append(f)

    active_items: list[OCRExtractionLineItem] = [
        item for item in extraction.line_items if not item.is_deleted_by_user
    ]
    items_sum_vals: list[Decimal] = []
    for item in active_items:
        lt = _effective_line_total(item)
        if lt is not None:
            items_sum_vals.append(lt)

    if items_sum_vals and eff_grand_total is not None:
        items_sum = sum(items_sum_vals, Decimal("0.00")).quantize(Decimal("0.01"))
        expected_net = (items_sum - eff_disc + eff_tax + eff_fee).quantize(Decimal("0.01"))
        if abs(expected_net - eff_grand_total) > Decimal("1.00"):
            f = BusinessRuleFinding(
                rule_code="GRAND_TOTAL_MISMATCH",
                severity="warning",
                scope="header",
                field_name="grand_total",
                message=(
                    f"Selisih total nota: perhitungan item bersih Rp {expected_net:,.2f} "
                    f"vs Total Nota Rp {eff_grand_total:,.2f} (tidak diubah otomatis)."
                ),
            )
            header_findings["grand_total"].append(f)
            all_findings.append(f)

    # Evaluate canonical header fields
    header_specs = [
        (
            "document_number",
            "Nomor Nota",
            eff_doc_num,
            extraction.extracted_document_number,
            "normal",
        ),
        (
            "transaction_date",
            "Tanggal Transaksi",
            eff_date.isoformat() if eff_date is not None else None,
            extraction.extracted_transaction_date.isoformat()
            if extraction.extracted_transaction_date is not None
            else None,
            "high",
        ),
        (
            "supplier_name",
            "Nama Pemasok",
            eff_supplier,
            extraction.extracted_supplier_name,
            "normal",
        ),
        (
            "grand_total",
            "Total Nota",
            f"{eff_grand_total:.2f}" if eff_grand_total is not None else None,
            f"{extraction.extracted_grand_total:.2f}"
            if extraction.extracted_grand_total is not None
            else None,
            "critical",
        ),
    ]

    header_assessments: dict[str, ThreeAxisFieldAssessment] = {}
    for key, lbl, eff_v, raw_v, prio in header_specs:
        row = fields_map.get(key)
        is_corr = bool(row and row.corrected_value is not None)
        prov_score = _to_float_opt(row.ocr_confidence) if row else None
        heur_score = _to_float_opt(row.extraction_confidence) if row else None
        gran = (
            _granularity_enum(getattr(row, "confidence_granularity", None))
            if row
            else ConfidenceGranularity.NONE
        )
        if gran == ConfidenceGranularity.NONE and prov_score is not None:
            gran = (
                doc_granularity
                if doc_granularity != ConfidenceGranularity.NONE
                else ConfidenceGranularity.LINE
            )
        v_stat = row.validation_status if row else FieldValidationStatus.MISSING.value
        v_note = row.validation_note if row else None
        header_assessments[key] = _build_field_assessment(
            field_key=key,
            threshold_key=key,
            label=lbl,
            effective_value=eff_v,
            raw_ocr_value=raw_v,
            is_corrected=is_corr,
            is_manual_entry=is_manual_doc,
            is_approved=is_approved,
            provider_score=prov_score,
            granularity=gran,
            heuristic_score=heur_score,
            validation_status=v_stat,
            validation_note=v_note,
            findings=header_findings[key],
            priority_if_review=prio,  # type: ignore[arg-type]
        )

    # Evaluate active line items across all 5 item fields
    line_assessments: dict[str, dict[str, ThreeAxisFieldAssessment]] = {}
    items_needing_review = 0

    for item in active_items:
        item_id_str = str(item.id)
        item_is_manual = is_manual_doc or getattr(item, "entry_source", "ocr") == "manual"
        eff_name = (
            item.corrected_product_name
            if item.corrected_product_name is not None
            else item.extracted_product_name
        )
        eff_qty = (
            item.corrected_quantity
            if item.corrected_quantity is not None
            else item.extracted_quantity
        )
        eff_unit = (
            getattr(item, "corrected_unit", None)
            if getattr(item, "corrected_unit", None) is not None
            else getattr(item, "extracted_unit", None)
        )
        eff_price = (
            item.corrected_unit_price
            if item.corrected_unit_price is not None
            else item.extracted_unit_price
        )
        eff_sub = _effective_line_total(item)

        per_field_findings: dict[str, list[BusinessRuleFinding]] = {
            "item_name": [],
            "quantity": [],
            "unit": [],
            "unit_price": [],
            "subtotal": [],
        }

        # Rule 1: Quantity >= 1
        if eff_qty is not None and eff_qty < 1:
            f = BusinessRuleFinding(
                rule_code="NEGATIVE_OR_ZERO_QUANTITY",
                severity="error",
                scope="line_item",
                field_name="quantity",
                line_item_id=item_id_str,
                message=f"Baris #{item.line_number}: kuantitas ({eff_qty}) harus minimal 1.",
            )
            per_field_findings["quantity"].append(f)
            all_findings.append(f)

        # Rule 2: Non-negative price & subtotal
        if eff_price is not None and eff_price < Decimal("0.00"):
            f = BusinessRuleFinding(
                rule_code="NEGATIVE_PRICE",
                severity="error",
                scope="line_item",
                field_name="unit_price",
                line_item_id=item_id_str,
                message=f"Baris #{item.line_number}: harga satuan tidak boleh negatif.",
            )
            per_field_findings["unit_price"].append(f)
            all_findings.append(f)

        if eff_sub is not None and eff_sub < Decimal("0.00"):
            f = BusinessRuleFinding(
                rule_code="NEGATIVE_PRICE",
                severity="error",
                scope="line_item",
                field_name="subtotal",
                line_item_id=item_id_str,
                message=f"Baris #{item.line_number}: subtotal item tidak boleh negatif.",
            )
            per_field_findings["subtotal"].append(f)
            all_findings.append(f)

        # Rule 3: Subtotal vs qty * unit_price
        if eff_qty is not None and eff_qty >= 1 and eff_price is not None and eff_sub is not None:
            expected_sub = (Decimal(eff_qty) * eff_price).quantize(Decimal("0.01"))
            if abs(expected_sub - eff_sub) > Decimal("1.00"):
                f = BusinessRuleFinding(
                    rule_code="SUBTOTAL_ARITHMETIC_MISMATCH",
                    severity="warning",
                    scope="line_item",
                    field_name="subtotal",
                    line_item_id=item_id_str,
                    message=(
                        f"Baris #{item.line_number}: {eff_qty} × {eff_price:,.2f} = "
                        f"{expected_sub:,.2f} berbeda dari subtotal {eff_sub:,.2f}."
                    ),
                )
                per_field_findings["subtotal"].append(f)
                all_findings.append(f)

        # Rule 5: Unmapped catalog product
        if is_purchase_doc and item.matched_product_id is None:
            f = BusinessRuleFinding(
                rule_code="PRODUCT_MAPPING_REQUIRED",
                severity="warning",
                scope="line_item",
                field_name="item_name",
                line_item_id=item_id_str,
                message=(
                    f"Baris #{item.line_number} ({eff_name or 'Item'}): belum dipetakan ke katalog "
                    "untuk pembuatan batch stok."
                ),
            )
            per_field_findings["item_name"].append(f)
            all_findings.append(f)

        # Rule 6: Unit consistency with catalog product
        matched_product = getattr(item, "matched_product", None)
        catalog_unit = (
            getattr(matched_product, "unit", None) if matched_product is not None else None
        )
        if catalog_unit and eff_unit:
            norm_r = _normalize_unit_text(eff_unit)
            norm_c = _normalize_unit_text(catalog_unit)
            if norm_r != norm_c:
                if _units_convertible(norm_r, norm_c):
                    f = BusinessRuleFinding(
                        rule_code="UNIT_CATALOG_MISMATCH",
                        severity="info",
                        scope="line_item",
                        field_name="unit",
                        line_item_id=item_id_str,
                        message=(
                            f"Baris #{item.line_number}: satuan nota '{eff_unit}' berbeda dari "
                            f"satuan katalog '{catalog_unit}' (dimensi dapat dikonversi)."
                        ),
                    )
                else:
                    f = BusinessRuleFinding(
                        rule_code="UNIT_CATALOG_MISMATCH",
                        severity="warning",
                        scope="line_item",
                        field_name="unit",
                        line_item_id=item_id_str,
                        message=(
                            f"Baris #{item.line_number}: satuan nota '{eff_unit}' tidak cocok "
                            f"dengan satuan katalog '{catalog_unit}'; periksa sebelum masuk stok."
                        ),
                    )
                per_field_findings["unit"].append(f)
                all_findings.append(f)

        # Expiry transparency reminder (never auto-guesses)
        if (
            is_purchase_doc
            and item.expiration_date is None
            and item.expiration_status != ExpirationStatus.NOT_APPLICABLE.value
        ):
            all_findings.append(
                BusinessRuleFinding(
                    rule_code="EXPIRY_UNCONFIRMED_REMINDER",
                    severity="info",
                    scope="line_item",
                    field_name="item_name",
                    line_item_id=item_id_str,
                    message=(
                        f"Baris #{item.line_number}: tanggal kedaluwarsa tidak tercantum di nota "
                        "(isi manual bila perlu pelacakan ED batch)."
                    ),
                )
            )

        item_prov_score = _to_float_opt(item.ocr_confidence)
        item_heur_score = _to_float_opt(item.extraction_confidence)
        item_gran = _granularity_enum(getattr(item, "confidence_granularity", None))
        if item_gran == ConfidenceGranularity.NONE and item_prov_score is not None:
            item_gran = (
                doc_granularity
                if doc_granularity != ConfidenceGranularity.NONE
                else ConfidenceGranularity.LINE
            )

        item_specs = [
            (
                "item_name",
                "Nama Barang",
                eff_name,
                item.extracted_product_name,
                item.corrected_product_name is not None,
                "high",
            ),
            (
                "quantity",
                "Jumlah",
                str(eff_qty) if eff_qty is not None else None,
                str(item.extracted_quantity) if item.extracted_quantity is not None else None,
                item.corrected_quantity is not None,
                "critical",
            ),
            (
                "unit",
                "Satuan",
                eff_unit,
                getattr(item, "extracted_unit", None),
                getattr(item, "corrected_unit", None) is not None,
                "normal",
            ),
            (
                "unit_price",
                "Harga Satuan",
                f"{eff_price:.2f}" if eff_price is not None else None,
                f"{item.extracted_unit_price:.2f}"
                if item.extracted_unit_price is not None
                else None,
                item.corrected_unit_price is not None,
                "critical",
            ),
            (
                "subtotal",
                "Subtotal",
                f"{eff_sub:.2f}" if eff_sub is not None else None,
                f"{item.extracted_line_total:.2f}"
                if item.extracted_line_total is not None
                else None,
                item.corrected_line_total is not None,
                "critical",
            ),
        ]

        assessed_row: dict[str, ThreeAxisFieldAssessment] = {}
        row_needs_review = False
        for fk, lbl, eff_v, raw_v, is_corr, prio in item_specs:
            # Propagate line-level unreadable/ambiguous markers conservatively
            fld_val_stat = item.validation_status
            if (
                eff_v is None
                and fk != "item_name"
                and fld_val_stat == FieldValidationStatus.VALID.value
            ):
                fld_val_stat = FieldValidationStatus.MISSING.value

            assessment = _build_field_assessment(
                field_key=fk,
                threshold_key=fk,
                label=lbl,
                effective_value=eff_v,
                raw_ocr_value=raw_v,
                is_corrected=is_corr,
                is_manual_entry=item_is_manual,
                is_approved=is_approved,
                provider_score=item_prov_score,
                granularity=item_gran,
                heuristic_score=item_heur_score,
                validation_status=fld_val_stat,
                validation_note=item.validation_note,
                findings=per_field_findings[fk],
                priority_if_review=prio,  # type: ignore[arg-type]
            )
            assessed_row[fk] = assessment
            if assessment.review.requires_review:
                row_needs_review = True

        if row_needs_review:
            items_needing_review += 1
        line_assessments[item_id_str] = assessed_row

    # Build summary
    all_field_assessments: list[ThreeAxisFieldAssessment] = list(header_assessments.values())
    for row_map in line_assessments.values():
        all_field_assessments.extend(row_map.values())

    warn_cnt = sum(1 for f in all_findings if f.severity == "warning")
    fail_cnt = sum(1 for f in all_findings if f.severity == "error")

    summary = DocumentReviewSummary(
        total_fields_evaluated=len(all_field_assessments),
        high_confidence_count=sum(
            1 for a in all_field_assessments if a.review.confidence_level == ConfidenceLevel.HIGH
        ),
        medium_confidence_count=sum(
            1 for a in all_field_assessments if a.review.confidence_level == ConfidenceLevel.MEDIUM
        ),
        low_confidence_count=sum(
            1 for a in all_field_assessments if a.review.confidence_level == ConfidenceLevel.LOW
        ),
        missing_count=sum(
            1 for a in all_field_assessments if a.review.confidence_level == ConfidenceLevel.MISSING
        ),
        user_corrected_count=sum(
            1
            for a in all_field_assessments
            if a.review.hitl_status == HITLReviewStatus.USER_CORRECTED
        ),
        approved_count=sum(
            1 for a in all_field_assessments if a.review.hitl_status == HITLReviewStatus.APPROVED
        ),
        unreviewed_count=sum(
            1
            for a in all_field_assessments
            if a.review.hitl_status in {HITLReviewStatus.UNREVIEWED, HITLReviewStatus.NEEDS_REVIEW}
        ),
        business_rule_warning_count=warn_cnt,
        business_rule_failed_count=fail_cnt,
        fields_requiring_review_count=sum(
            1 for a in all_field_assessments if a.review.requires_review
        ),
        items_requiring_review_count=items_needing_review,
        blocking_rules_present=fail_cnt > 0,
    )

    policy = ConfidencePolicyMetadata(
        thresholds_calibrated=THRESHOLDS_CALIBRATED,
        calibration_note=CALIBRATION_POLICY_NOTE,
        provider_confidence_available=provider_conf_avail,
        provider_confidence_granularity=doc_granularity,
    )

    return ExtractionEvaluationBundle(
        policy=policy,
        summary=summary,
        header_assessments=header_assessments,
        line_assessments=line_assessments,
        business_rule_findings=all_findings,
    )


def _effective_line_total(item: OCRExtractionLineItem) -> Decimal | None:
    if item.corrected_line_total is not None:
        return item.corrected_line_total
    if item.corrected_quantity is not None or item.corrected_unit_price is not None:
        qty = (
            item.corrected_quantity
            if item.corrected_quantity is not None
            else item.extracted_quantity
        )
        price = (
            item.corrected_unit_price
            if item.corrected_unit_price is not None
            else item.extracted_unit_price
        )
        if qty is not None and price is not None:
            return (Decimal(qty) * price).quantize(Decimal("0.01"))
    return item.extracted_line_total
