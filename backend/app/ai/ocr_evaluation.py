"""Verifiable Vision OCR evaluation metrics harness aligned with PRD §20.2.

Measures all 5 PRD OCR quality dimensions independently and transparently:
1. Character Error Rate (CER) — Levenshtein character edit distance / reference length.
2. Word Error Rate (WER) — reused from ``app.ai.evaluation.compute_word_error_rate``.
3. Field Extraction Accuracy — header fields (document_number, date, supplier, grand_total).
4. Product Matching Accuracy — line-item catalog resolution against master products & aliases.
5. Critical Field Accuracy — transaction_date, quantities, prices, and grand_total strictly.

Honesty guarantee:
- Explicitly tags ``dataset_provenance`` and ``live_field_dataset_verified=False`` when run on
  controlled/synthetic OCR benchmark samples so PRD's 95% real-world field KPI is NEVER falsely
  claimed without a real labeled Yogyakarta store receipt corpus and live OCR engine run.
"""

import difflib
import re
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.document_structuring import (
    IndonesianReceiptParser,
    ReceiptMasterDataMatcher,
    SupplierEntityMatcher,
)
from app.ai.document_structuring.schemas import ExtractedLineItemDTO
from app.ai.evaluation import compute_word_error_rate
from app.ai.product_matching import ProductMatcher
from app.integrations.ocr_provider.base import OCRProviderResult, OCRTextRegion
from app.modules.ocr.enums import EntityMatchStatus, OCRDocumentType, OCRFailureCategory


@dataclass(frozen=True)
class SupplierEvalEntry:
    """In-memory supplier catalog entry compatible with SupplierEntityMatcher."""

    id: uuid.UUID
    supplier_code: str
    name: str
    normalized_name: str


def compute_character_error_rate(reference: str, hypothesis: str) -> float:
    """Compute exact Character Error Rate (Levenshtein char distance / reference char count)."""
    ref = " ".join(reference.strip().lower().split())
    hyp = " ".join(hypothesis.strip().lower().split())
    if not ref:
        return 0.0 if not hyp else 1.0

    rows = len(ref) + 1
    cols = len(hyp) + 1
    prev = list(range(cols))
    for i in range(1, rows):
        curr = [i] + [0] * (cols - 1)
        rc = ref[i - 1]
        for j in range(1, cols):
            cost = 0 if rc == hyp[j - 1] else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return round(prev[-1] / len(ref), 4)


class OCREvalExpectedItem(BaseModel):
    """Ground-truth label for one receipt line item."""

    model_config = ConfigDict(extra="forbid")

    expected_product_key: str | None = None
    expected_quantity: int | None = None
    expected_unit_price: Decimal | None = None
    expected_line_total: Decimal | None = None
    expected_match_status: EntityMatchStatus = EntityMatchStatus.MATCHED


class OCREvalCase(BaseModel):
    """Single labeled OCR benchmark sample grouped by PRD §20.2 test condition."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    condition: str
    reference_text: str
    ocr_hypothesis_text: str
    declared_document_type: OCRDocumentType = OCRDocumentType.UNKNOWN
    expected_document_number: str | None = None
    expected_transaction_date: date | None = None
    expected_supplier_key: str | None = None
    expected_grand_total: Decimal | None = None
    expected_items: list[OCREvalExpectedItem] = Field(default_factory=list)


class OCRConditionMetrics(BaseModel):
    """Measured OCR metrics for a single condition slice or overall aggregate."""

    model_config = ConfigDict(extra="forbid")

    condition: str
    document_count: int
    mean_cer: float
    mean_wer: float
    field_extraction_accuracy: float
    product_matching_accuracy: float
    critical_field_accuracy: float


class OCREvaluationReport(BaseModel):
    """Complete Vision OCR evaluation report explicitly identifying dataset provenance."""

    model_config = ConfigDict(extra="forbid")

    dataset_provenance: str
    live_field_dataset_verified: bool = False
    prd_kpi_target_field_accuracy: float = 0.95
    prd_kpi_verified_on_real_receipts: bool = False
    overall: OCRConditionMetrics
    by_condition: dict[str, OCRConditionMetrics]


def _aggregate_condition(
    condition: str,
    cers: list[float],
    wers: list[float],
    field_hits: int,
    field_total: int,
    product_hits: int,
    product_total: int,
    critical_hits: int,
    critical_total: int,
) -> OCRConditionMetrics:
    return OCRConditionMetrics(
        condition=condition,
        document_count=len(cers),
        mean_cer=round(sum(cers) / len(cers), 4) if cers else 0.0,
        mean_wer=round(sum(wers) / len(wers), 4) if wers else 0.0,
        field_extraction_accuracy=round(field_hits / max(1, field_total), 4),
        product_matching_accuracy=round(product_hits / max(1, product_total), 4),
        critical_field_accuracy=round(critical_hits / max(1, critical_total), 4),
    )


def evaluate_ocr_cases(
    cases: list[OCREvalCase],
    *,
    product_matcher: ProductMatcher,
    product_key_to_id: dict[str, uuid.UUID],
    supplier_entries: list[Any],
    supplier_key_to_id: dict[str, uuid.UUID],
    dataset_provenance: str = "controlled_synthetic_benchmark",
    live_field_dataset_verified: bool = False,
) -> OCREvaluationReport:
    """Run deterministic structuring & matching across labeled OCR cases and compute all 5 KPIs."""
    parser = IndonesianReceiptParser()
    matcher = ReceiptMasterDataMatcher(
        product_matcher=product_matcher,
        supplier_matcher=SupplierEntityMatcher(supplier_entries),
    )

    by_cond_buckets: dict[str, dict[str, list[float] | int]] = defaultdict(
        lambda: {
            "cers": [],
            "wers": [],
            "field_hits": 0,
            "field_total": 0,
            "product_hits": 0,
            "product_total": 0,
            "critical_hits": 0,
            "critical_total": 0,
        }
    )

    all_cers: list[float] = []
    all_wers: list[float] = []
    all_field_hits = 0
    all_field_total = 0
    all_product_hits = 0
    all_product_total = 0
    all_critical_hits = 0
    all_critical_total = 0

    for case in cases:
        cer = compute_character_error_rate(case.reference_text, case.ocr_hypothesis_text)
        wer = compute_word_error_rate(case.reference_text, case.ocr_hypothesis_text)
        ocr_res = OCRProviderResult(
            provider_name="evaluation_fixture",
            raw_text=case.ocr_hypothesis_text,
            regions=[],
            overall_confidence=None,
        )
        structured = matcher.enrich(
            parser.parse(ocr_res, declared_document_type=case.declared_document_type)
        )

        f_hits = 0
        f_total = 0
        c_hits = 0
        c_total = 0

        if case.expected_document_number is not None:
            f_total += 1
            if (structured.document_number or "").strip().lower() == (
                case.expected_document_number.strip().lower()
            ):
                f_hits += 1

        if case.expected_transaction_date is not None:
            f_total += 1
            c_total += 1
            if structured.transaction_date == case.expected_transaction_date:
                f_hits += 1
                c_hits += 1

        if case.expected_supplier_key is not None:
            f_total += 1
            expected_sup_id = supplier_key_to_id.get(case.expected_supplier_key)
            if structured.supplier_match.matched_supplier_id == expected_sup_id:
                f_hits += 1

        if case.expected_grand_total is not None:
            f_total += 1
            c_total += 1
            if structured.grand_total == case.expected_grand_total:
                f_hits += 1
                c_hits += 1

        p_hits = 0
        p_total = len(case.expected_items)
        for idx, exp_item in enumerate(case.expected_items):
            actual = structured.items[idx] if idx < len(structured.items) else None

            # Critical item fields: quantity + unit_price + line_total
            if exp_item.expected_quantity is not None:
                c_total += 1
                if actual is not None and actual.quantity == exp_item.expected_quantity:
                    c_hits += 1
            if exp_item.expected_unit_price is not None:
                c_total += 1
                if actual is not None and actual.unit_price == exp_item.expected_unit_price:
                    c_hits += 1
            if exp_item.expected_line_total is not None:
                c_total += 1
                if actual is not None and actual.line_total == exp_item.expected_line_total:
                    c_hits += 1

            # Product matching accuracy
            if actual is not None:
                if exp_item.expected_product_key is not None:
                    expected_pid = product_key_to_id.get(exp_item.expected_product_key)
                    if (
                        actual.matched_product_id == expected_pid
                        and actual.product_match_status == exp_item.expected_match_status
                    ):
                        p_hits += 1
                elif actual.product_match_status == exp_item.expected_match_status:
                    p_hits += 1

        bucket = by_cond_buckets[case.condition]
        bucket["cers"].append(cer)  # type: ignore[union-attr]
        bucket["wers"].append(wer)  # type: ignore[union-attr]
        bucket["field_hits"] = int(bucket["field_hits"]) + f_hits  # type: ignore[arg-type]
        bucket["field_total"] = int(bucket["field_total"]) + f_total  # type: ignore[arg-type]
        bucket["product_hits"] = int(bucket["product_hits"]) + p_hits  # type: ignore[arg-type]
        bucket["product_total"] = int(bucket["product_total"]) + p_total  # type: ignore[arg-type]
        bucket["critical_hits"] = int(bucket["critical_hits"]) + c_hits  # type: ignore[arg-type]
        bucket["critical_total"] = int(bucket["critical_total"]) + c_total  # type: ignore[arg-type]

        all_cers.append(cer)
        all_wers.append(wer)
        all_field_hits += f_hits
        all_field_total += f_total
        all_product_hits += p_hits
        all_product_total += p_total
        all_critical_hits += c_hits
        all_critical_total += c_total

    by_condition = {
        cond: _aggregate_condition(
            cond,
            list(b["cers"]),  # type: ignore[arg-type]
            list(b["wers"]),  # type: ignore[arg-type]
            int(b["field_hits"]),  # type: ignore[arg-type]
            int(b["field_total"]),  # type: ignore[arg-type]
            int(b["product_hits"]),  # type: ignore[arg-type]
            int(b["product_total"]),  # type: ignore[arg-type]
            int(b["critical_hits"]),  # type: ignore[arg-type]
            int(b["critical_total"]),  # type: ignore[arg-type]
        )
        for cond, b in sorted(by_cond_buckets.items())
    }
    overall = _aggregate_condition(
        "overall",
        all_cers,
        all_wers,
        all_field_hits,
        all_field_total,
        all_product_hits,
        all_product_total,
        all_critical_hits,
        all_critical_total,
    )
    return OCREvaluationReport(
        dataset_provenance=dataset_provenance,
        live_field_dataset_verified=live_field_dataset_verified,
        prd_kpi_verified_on_real_receipts=live_field_dataset_verified,
        overall=overall,
        by_condition=by_condition,
    )


# ==============================================================================
# Phase 4 — Order-Independent Item Matching, Numeric MAE/MRE & Operational Metrics
# ==============================================================================


class Phase4ExpectedItem(BaseModel):
    """Ground-truth annotation for a single receipt line item (Section E & F)."""

    model_config = ConfigDict(extra="forbid")

    item_name: str
    quantity: int | None = None
    unit: str | None = None
    unit_price: Decimal | None = None
    subtotal: Decimal | None = None


class Phase4GroundTruthReceipt(BaseModel):
    """Human-verified ground-truth receipt sample paired with actual OCR output."""

    model_config = ConfigDict(extra="forbid")

    receipt_id: str
    reference_text: str
    ocr_hypothesis_text: str
    declared_document_type: OCRDocumentType = OCRDocumentType.PURCHASE_RECEIPT
    transaction_date: date | None = None
    supplier_name: str | None = None
    grand_total: Decimal | None = None
    expected_items: list[Phase4ExpectedItem] = Field(default_factory=list)
    failure_categories: list[OCRFailureCategory] = Field(default_factory=list)
    quality_issues: list[str] = Field(default_factory=list)
    raw_ocr_regions: list[OCRTextRegion] = Field(default_factory=list)
    review_seconds: float | None = None


class TextFieldMetrics(BaseModel):
    """Exact and normalized match summary for text/date fields."""

    model_config = ConfigDict(extra="forbid")

    sample_count: int
    extracted_present_count: int
    exact_match_count: int
    normalized_match_count: int
    exact_match_rate: float
    normalized_match_rate: float
    missing_in_pred_count: int


class NumericFieldMetrics(BaseModel):
    """Exact match, MAE, max absolute error, and zero-safe mean relative error."""

    model_config = ConfigDict(extra="forbid")

    sample_count: int
    extracted_present_count: int
    exact_match_count: int
    exact_match_rate: float
    mean_absolute_error: Decimal
    max_absolute_error: Decimal
    non_zero_sample_count: int
    mean_relative_error: float | None = None


class OperationalEvalMetrics(BaseModel):
    """Phase 4 Section F.4 operational metrics across receipts and fields."""

    model_config = ConfigDict(extra="forbid")

    receipt_count: int
    total_expected_items: int
    total_extracted_items: int
    fields_evaluated: int
    fields_requiring_correction: int
    pct_fields_needing_correction: float
    receipts_needing_manual_input: int
    pct_receipts_needing_manual_input: float
    mean_review_seconds: float | None = None


class Phase4ReceiptEvalDetail(BaseModel):
    """Per-receipt diagnostic row linking OCR text, parser output, errors & HITL need."""

    model_config = ConfigDict(extra="forbid")

    receipt_id: str
    cer: float
    wer: float
    expected_item_count: int
    extracted_item_count: int
    matched_item_tp: int
    unmatched_pred_fp: int
    missed_gt_fn: int
    needs_manual_input: bool
    fields_evaluated: int
    fields_requiring_correction: int
    predicted_grand_total: Decimal | None = None
    expected_grand_total: Decimal | None = None
    failure_categories: list[OCRFailureCategory] = Field(default_factory=list)


class Phase4EvaluationReport(BaseModel):
    """Separated Phase 4 evaluation report adhering to Section F honesty rules."""

    model_config = ConfigDict(extra="forbid")

    track_name: str
    dataset_provenance: str
    dataset_license: str
    ocr_engine_used: str
    live_field_dataset_verified: bool = False
    is_preliminary: bool = True
    thresholds_calibrated: bool = False
    sample_count: int
    metric_definitions: dict[str, str]
    evaluation_conditions: str
    limitations: list[str]
    mean_cer: float
    mean_wer: float
    item_list_tp: int
    item_list_fp: int
    item_list_fn: int
    item_precision: float
    item_recall: float
    item_f1: float
    text_fields: dict[str, TextFieldMetrics]
    numeric_fields: dict[str, NumericFieldMetrics]
    operational: OperationalEvalMetrics
    failure_counts: dict[str, int]
    per_receipt: list[Phase4ReceiptEvalDetail]


def _normalize_eval_text(value: str | None) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", value.lower())
    return " ".join(cleaned.split())


def match_items_order_independent(
    expected_items: list[Phase4ExpectedItem],
    extracted_items: list[ExtractedLineItemDTO],
    *,
    threshold: float = 0.55,
) -> tuple[list[tuple[int, int, float]], int, int, int, float, float, float]:
    """Greedy bipartite matching of ground-truth items vs extracted lines by normalized name."""
    candidates: list[tuple[float, int, int]] = []
    for i, gt in enumerate(expected_items):
        gt_norm = _normalize_eval_text(gt.item_name)
        for j, pred in enumerate(extracted_items):
            pred_norm = _normalize_eval_text(pred.product_name)
            if not gt_norm or not pred_norm:
                continue
            if gt_norm == pred_norm:
                score = 1.0
            else:
                seq = difflib.SequenceMatcher(None, gt_norm, pred_norm).ratio()
                gt_toks = set(gt_norm.split())
                pred_toks = set(pred_norm.split())
                jaccard = (
                    len(gt_toks & pred_toks) / len(gt_toks | pred_toks)
                    if gt_toks and pred_toks
                    else 0.0
                )
                score = max(seq, jaccard)
            if score >= threshold:
                candidates.append((score, i, j))

    candidates.sort(key=lambda t: t[0], reverse=True)
    used_gt: set[int] = set()
    used_pred: set[int] = set()
    matches: list[tuple[int, int, float]] = []
    for score, i, j in candidates:
        if i in used_gt or j in used_pred:
            continue
        used_gt.add(i)
        used_pred.add(j)
        matches.append((i, j, round(score, 4)))

    tp = len(matches)
    fp = max(0, len(extracted_items) - tp)
    fn = max(0, len(expected_items) - tp)
    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 0.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 0.0
    f1 = (
        round((2 * precision * recall) / (precision + recall), 4)
        if (precision + recall) > 0
        else 0.0
    )
    return matches, tp, fp, fn, precision, recall, f1


def _compute_numeric_stats(pairs: list[tuple[Decimal, Decimal | None]]) -> NumericFieldMetrics:
    sample_count = len(pairs)
    if sample_count == 0:
        return NumericFieldMetrics(
            sample_count=0,
            extracted_present_count=0,
            exact_match_count=0,
            exact_match_rate=0.0,
            mean_absolute_error=Decimal("0.00"),
            max_absolute_error=Decimal("0.00"),
            non_zero_sample_count=0,
            mean_relative_error=None,
        )

    present = 0
    exact = 0
    abs_errors: list[Decimal] = []
    rel_errors: list[float] = []
    for gt_val, pred_val in pairs:
        if pred_val is not None:
            present += 1
            err = abs(gt_val - pred_val)
            abs_errors.append(err)
            if err == Decimal("0"):
                exact += 1
            if gt_val != Decimal("0"):
                rel_errors.append(float(err / abs(gt_val)))
        else:
            # Missing extraction incurs full |gt_val| penalty for transparent MAE tracking
            abs_errors.append(abs(gt_val))
            if gt_val != Decimal("0"):
                rel_errors.append(1.0)

    mae = (sum(abs_errors, Decimal("0.00")) / Decimal(sample_count)).quantize(Decimal("0.01"))
    max_err = max(abs_errors, default=Decimal("0.00")).quantize(Decimal("0.01"))
    mre = round(sum(rel_errors) / len(rel_errors), 4) if rel_errors else None
    return NumericFieldMetrics(
        sample_count=sample_count,
        extracted_present_count=present,
        exact_match_count=exact,
        exact_match_rate=round(exact / sample_count, 4),
        mean_absolute_error=mae,
        max_absolute_error=max_err,
        non_zero_sample_count=len(rel_errors),
        mean_relative_error=mre,
    )


def _compute_text_stats(pairs: list[tuple[str, str | None]]) -> TextFieldMetrics:
    sample_count = len(pairs)
    if sample_count == 0:
        return TextFieldMetrics(
            sample_count=0,
            extracted_present_count=0,
            exact_match_count=0,
            normalized_match_count=0,
            exact_match_rate=0.0,
            normalized_match_rate=0.0,
            missing_in_pred_count=0,
        )

    present = 0
    exact = 0
    norm = 0
    missing = 0
    for gt_txt, pred_txt in pairs:
        if pred_txt is None or not pred_txt.strip():
            missing += 1
            continue
        present += 1
        if gt_txt.strip() == pred_txt.strip():
            exact += 1
        if _normalize_eval_text(gt_txt) == _normalize_eval_text(pred_txt):
            norm += 1

    return TextFieldMetrics(
        sample_count=sample_count,
        extracted_present_count=present,
        exact_match_count=exact,
        normalized_match_count=norm,
        exact_match_rate=round(exact / sample_count, 4),
        normalized_match_rate=round(norm / sample_count, 4),
        missing_in_pred_count=missing,
    )


def evaluate_phase4_dataset(
    receipts: list[Phase4GroundTruthReceipt],
    *,
    track_name: str,
    dataset_provenance: str,
    dataset_license: str,
    ocr_engine_used: str,
    evaluation_conditions: str,
    limitations: list[str],
    live_field_dataset_verified: bool = False,
) -> Phase4EvaluationReport:
    """Evaluate Phase 4 receipts across text, structure, numeric & operational dimensions."""
    parser = IndonesianReceiptParser()

    cers: list[float] = []
    wers: list[float] = []
    total_tp = 0
    total_fp = 0
    total_fn = 0

    name_pairs: list[tuple[str, str | None]] = []
    unit_pairs: list[tuple[str, str | None]] = []
    date_pairs: list[tuple[str, str | None]] = []
    qty_pairs: list[tuple[Decimal, Decimal | None]] = []
    unit_price_pairs: list[tuple[Decimal, Decimal | None]] = []
    subtotal_pairs: list[tuple[Decimal, Decimal | None]] = []
    grand_total_pairs: list[tuple[Decimal, Decimal | None]] = []

    total_expected_items = 0
    total_extracted_items = 0
    total_fields_evaluated = 0
    total_fields_needing_correction = 0
    manual_input_receipts = 0
    review_times: list[float] = []
    failure_counter: Counter[str] = Counter()
    per_receipt_details: list[Phase4ReceiptEvalDetail] = []

    for rec in receipts:
        cer = compute_character_error_rate(rec.reference_text, rec.ocr_hypothesis_text)
        wer = compute_word_error_rate(rec.reference_text, rec.ocr_hypothesis_text)
        cers.append(cer)
        wers.append(wer)

        ocr_res = OCRProviderResult(
            provider_name=ocr_engine_used,
            raw_text=rec.ocr_hypothesis_text,
            regions=rec.raw_ocr_regions,
            overall_confidence=None,
            confidence_granularity="none",
            confidence_available=False,
        )
        structured = parser.parse(ocr_res, declared_document_type=rec.declared_document_type)

        matches, tp, fp, fn, _, _, _ = match_items_order_independent(
            rec.expected_items,
            structured.items,
        )
        total_tp += tp
        total_fp += fp
        total_fn += fn
        total_expected_items += len(rec.expected_items)
        total_extracted_items += len(structured.items)

        rec_fields_eval = 0
        rec_fields_corr = 0
        rec_failures: list[OCRFailureCategory] = list(rec.failure_categories)

        if not (rec.ocr_hypothesis_text or "").strip():
            rec_failures.append(OCRFailureCategory.INVALID_EXTRACTION)
        elif not structured.items and rec.expected_items:
            rec_failures.append(OCRFailureCategory.TABLE_STRUCTURE_PARSING_ERROR)

        # Header checks (transaction_date & grand_total when present in ground truth)
        if rec.transaction_date is not None:
            rec_fields_eval += 1
            pred_date = (
                structured.transaction_date.isoformat() if structured.transaction_date else None
            )
            date_pairs.append((rec.transaction_date.isoformat(), pred_date))
            if pred_date != rec.transaction_date.isoformat():
                rec_fields_corr += 1
                if pred_date is None:
                    rec_failures.append(OCRFailureCategory.MISSING_INFORMATION)

        if rec.grand_total is not None:
            rec_fields_eval += 1
            grand_total_pairs.append((rec.grand_total, structured.grand_total))
            if structured.grand_total != rec.grand_total:
                rec_fields_corr += 1
                if structured.grand_total is None:
                    rec_failures.append(OCRFailureCategory.MISSING_INFORMATION)
                else:
                    rec_failures.append(OCRFailureCategory.NUMERIC_RECOGNITION_ERROR)

        matched_gt_indices = {m[0] for m in matches}
        for gt_idx, pred_idx, _score in matches:
            gt_item = rec.expected_items[gt_idx]
            pred_item = structured.items[pred_idx]

            rec_fields_eval += 1
            name_pairs.append((gt_item.item_name, pred_item.product_name))
            if _normalize_eval_text(gt_item.item_name) != _normalize_eval_text(
                pred_item.product_name
            ):
                rec_fields_corr += 1
                rec_failures.append(OCRFailureCategory.INCORRECT_CHARACTER_RECOGNITION)

            if gt_item.unit is not None:
                rec_fields_eval += 1
                unit_pairs.append((gt_item.unit, pred_item.unit))
                if (pred_item.unit or "").lower() != gt_item.unit.lower():
                    rec_fields_corr += 1

            if gt_item.quantity is not None:
                rec_fields_eval += 1
                qty_dec = Decimal(gt_item.quantity)
                pred_qty = Decimal(pred_item.quantity) if pred_item.quantity is not None else None
                qty_pairs.append((qty_dec, pred_qty))
                if pred_qty != qty_dec:
                    rec_fields_corr += 1
                    rec_failures.append(OCRFailureCategory.NUMERIC_RECOGNITION_ERROR)

            if gt_item.unit_price is not None:
                rec_fields_eval += 1
                unit_price_pairs.append((gt_item.unit_price, pred_item.unit_price))
                if pred_item.unit_price != gt_item.unit_price:
                    rec_fields_corr += 1
                    rec_failures.append(OCRFailureCategory.NUMERIC_RECOGNITION_ERROR)

            if gt_item.subtotal is not None:
                rec_fields_eval += 1
                subtotal_pairs.append((gt_item.subtotal, pred_item.line_total))
                if pred_item.line_total != gt_item.subtotal:
                    rec_fields_corr += 1
                    rec_failures.append(OCRFailureCategory.NUMERIC_RECOGNITION_ERROR)

        # Unmatched ground-truth items count as missing item extraction needing manual entry
        for gt_idx, gt_item in enumerate(rec.expected_items):
            if gt_idx in matched_gt_indices:
                continue
            rec_failures.append(OCRFailureCategory.TABLE_STRUCTURE_PARSING_ERROR)
            rec_fields_eval += 1
            rec_fields_corr += 1
            name_pairs.append((gt_item.item_name, None))
            if gt_item.unit is not None:
                rec_fields_eval += 1
                rec_fields_corr += 1
                unit_pairs.append((gt_item.unit, None))
            if gt_item.quantity is not None:
                rec_fields_eval += 1
                rec_fields_corr += 1
                qty_pairs.append((Decimal(gt_item.quantity), None))
            if gt_item.unit_price is not None:
                rec_fields_eval += 1
                rec_fields_corr += 1
                unit_price_pairs.append((gt_item.unit_price, None))
            if gt_item.subtotal is not None:
                rec_fields_eval += 1
                rec_fields_corr += 1
                subtotal_pairs.append((gt_item.subtotal, None))

        needs_manual = len(structured.items) == 0 or fn > 0 or rec_fields_corr > 0
        if needs_manual:
            manual_input_receipts += 1
        if rec.review_seconds is not None:
            review_times.append(rec.review_seconds)

        total_fields_evaluated += rec_fields_eval
        total_fields_needing_correction += rec_fields_corr

        dedup_failures = list(dict.fromkeys(rec_failures))
        for cat in dedup_failures:
            failure_counter[cat.value] += 1

        per_receipt_details.append(
            Phase4ReceiptEvalDetail(
                receipt_id=rec.receipt_id,
                cer=cer,
                wer=wer,
                expected_item_count=len(rec.expected_items),
                extracted_item_count=len(structured.items),
                matched_item_tp=tp,
                unmatched_pred_fp=fp,
                missed_gt_fn=fn,
                needs_manual_input=needs_manual,
                fields_evaluated=rec_fields_eval,
                fields_requiring_correction=rec_fields_corr,
                predicted_grand_total=structured.grand_total,
                expected_grand_total=rec.grand_total,
                failure_categories=dedup_failures,
            )
        )

    n_rec = len(receipts)
    item_prec = round(total_tp / (total_tp + total_fp), 4) if (total_tp + total_fp) > 0 else 0.0
    item_rec = round(total_tp / (total_tp + total_fn), 4) if (total_tp + total_fn) > 0 else 0.0
    item_f1 = (
        round((2 * item_prec * item_rec) / (item_prec + item_rec), 4)
        if (item_prec + item_rec) > 0
        else 0.0
    )

    failure_counts = {
        cat.value: int(failure_counter.get(cat.value, 0)) for cat in OCRFailureCategory
    }

    return Phase4EvaluationReport(
        track_name=track_name,
        dataset_provenance=dataset_provenance,
        dataset_license=dataset_license,
        ocr_engine_used=ocr_engine_used,
        live_field_dataset_verified=live_field_dataset_verified,
        is_preliminary=True,
        thresholds_calibrated=False,
        sample_count=n_rec,
        metric_definitions={
            "CER": (
                "Levenshtein character distance(reference, hypothesis) / len(reference) "
                "after lowercasing and whitespace collapse."
            ),
            "WER": "Levenshtein word distance(reference, hypothesis) / word_count(reference).",
            "Item_List_Precision_Recall_F1": (
                "Order-independent greedy max-similarity item matching "
                "(threshold >= 0.55 on normalized item name)."
            ),
            "Text_Exact_vs_Normalized": (
                "Exact string match vs alphanumerically normalized case-insensitive match."
            ),
            "Numeric_MAE_MRE": (
                "Mean Absolute Error across GT samples (missing prediction penalized by |GT|); "
                "Mean Relative Error computed strictly over GT != 0."
            ),
            "Pct_Fields_Needing_Correction": (
                "fields_requiring_correction / fields_evaluated across all ground-truth fields."
            ),
        },
        evaluation_conditions=evaluation_conditions,
        limitations=limitations,
        mean_cer=round(sum(cers) / n_rec, 4) if n_rec else 0.0,
        mean_wer=round(sum(wers) / n_rec, 4) if n_rec else 0.0,
        item_list_tp=total_tp,
        item_list_fp=total_fp,
        item_list_fn=total_fn,
        item_precision=item_prec,
        item_recall=item_rec,
        item_f1=item_f1,
        text_fields={
            "item_name": _compute_text_stats(name_pairs),
            "unit": _compute_text_stats(unit_pairs),
            "transaction_date": _compute_text_stats(date_pairs),
        },
        numeric_fields={
            "quantity": _compute_numeric_stats(qty_pairs),
            "unit_price": _compute_numeric_stats(unit_price_pairs),
            "subtotal": _compute_numeric_stats(subtotal_pairs),
            "grand_total": _compute_numeric_stats(grand_total_pairs),
        },
        operational=OperationalEvalMetrics(
            receipt_count=n_rec,
            total_expected_items=total_expected_items,
            total_extracted_items=total_extracted_items,
            fields_evaluated=total_fields_evaluated,
            fields_requiring_correction=total_fields_needing_correction,
            pct_fields_needing_correction=(
                round(total_fields_needing_correction / total_fields_evaluated, 4)
                if total_fields_evaluated
                else 0.0
            ),
            receipts_needing_manual_input=manual_input_receipts,
            pct_receipts_needing_manual_input=(
                round(manual_input_receipts / n_rec, 4) if n_rec else 0.0
            ),
            mean_review_seconds=(
                round(sum(review_times) / len(review_times), 2) if review_times else None
            ),
        ),
        failure_counts=failure_counts,
        per_receipt=per_receipt_details,
    )
