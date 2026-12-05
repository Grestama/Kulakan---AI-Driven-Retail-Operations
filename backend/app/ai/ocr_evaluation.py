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

import uuid
from collections import defaultdict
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
from app.ai.evaluation import compute_word_error_rate
from app.ai.product_matching import ProductMatcher
from app.integrations.ocr_provider.base import OCRProviderResult
from app.modules.ocr.enums import EntityMatchStatus, OCRDocumentType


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
