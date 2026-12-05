"""Verifiable Voice AI evaluation metrics harness aligned with PRD §5.3 & §20.2.

Computes WER, Entity Extraction Accuracy, Product Matching Accuracy,
Quantity Extraction Accuracy, and Voice Item Extraction Accuracy separately
across labeled test conditions without conflating WER with overall accuracy.
"""

import re
import uuid
from collections import defaultdict

from pydantic import BaseModel, ConfigDict, Field

from app.ai.nlu import NLUService, VoiceIntent
from app.ai.product_matching import MatchStatus, ProductMatcher

_WORD_CLEAN_RE = re.compile(r"[^\w\s]", re.UNICODE)


def _normalize_words(text: str) -> list[str]:
    cleaned = _WORD_CLEAN_RE.sub(" ", text.lower()).strip()
    return cleaned.split() if cleaned else []


def compute_word_error_rate(reference: str, hypothesis: str) -> float:
    """Compute exact Word Error Rate (Levenshtein word edit distance / reference words)."""
    ref_words = _normalize_words(reference)
    hyp_words = _normalize_words(hypothesis)
    if not ref_words:
        return 0.0 if not hyp_words else 1.0

    rows = len(ref_words) + 1
    cols = len(hyp_words) + 1
    dp = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        dp[i][0] = i
    for j in range(cols):
        dp[0][j] = j

    for i in range(1, rows):
        for j in range(1, cols):
            cost = 0 if ref_words[i - 1] == hyp_words[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,  # deletion
                dp[i][j - 1] + 1,  # insertion
                dp[i - 1][j - 1] + cost,  # substitution
            )
    return round(dp[-1][-1] / len(ref_words), 4)


class VoiceEvalExpectedItem(BaseModel):
    """Ground-truth label for one expected item inside a Voice AI evaluation case."""

    model_config = ConfigDict(extra="forbid")

    expected_product_key: str | None = None
    expected_quantity: int | None = None
    expected_match_status: MatchStatus = MatchStatus.MATCHED


class VoiceEvalCase(BaseModel):
    """Single labeled evaluation sample grouped by PRD §20.2 test condition."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    condition: str
    reference_transcript: str
    asr_hypothesis_transcript: str
    expected_intent: VoiceIntent = VoiceIntent.ADD_TO_CART
    expected_items: list[VoiceEvalExpectedItem] = Field(default_factory=list)


class ConditionEvaluationMetrics(BaseModel):
    """Measured Voice AI metrics for a single condition or overall slice."""

    model_config = ConfigDict(extra="forbid")

    condition: str
    utterance_count: int
    expected_item_count: int
    mean_wer: float
    entity_extraction_accuracy: float
    product_matching_accuracy: float
    quantity_extraction_accuracy: float
    voice_item_extraction_accuracy: float


class VoiceEvaluationReport(BaseModel):
    """Complete evaluation report explicitly identifying dataset provenance."""

    model_config = ConfigDict(extra="forbid")

    dataset_provenance: str
    live_audio_verified: bool = False
    overall: ConditionEvaluationMetrics
    by_condition: dict[str, ConditionEvaluationMetrics]


def _aggregate_metrics(
    condition: str,
    wers: list[float],
    expected_items: int,
    entity_hits: int,
    product_hits: int,
    quantity_hits: int,
    end_to_end_item_hits: int,
) -> ConditionEvaluationMetrics:
    mean_wer = round(sum(wers) / len(wers), 4) if wers else 0.0
    denom = max(1, expected_items)
    return ConditionEvaluationMetrics(
        condition=condition,
        utterance_count=len(wers),
        expected_item_count=expected_items,
        mean_wer=mean_wer,
        entity_extraction_accuracy=round(entity_hits / denom, 4),
        product_matching_accuracy=round(product_hits / denom, 4),
        quantity_extraction_accuracy=round(quantity_hits / denom, 4),
        voice_item_extraction_accuracy=round(end_to_end_item_hits / denom, 4),
    )


def evaluate_voice_pipeline(
    *,
    cases: list[VoiceEvalCase],
    nlu_service: NLUService,
    matcher: ProductMatcher,
    key_to_product_id: dict[str, uuid.UUID],
    dataset_provenance: str = "synthetic_controlled_text_and_simulated_asr",
) -> VoiceEvaluationReport:
    """Run NLU + ProductMatcher on labeled cases and compute exact PRD §20.2 metrics."""
    grouped_wers: dict[str, list[float]] = defaultdict(list)
    grouped_counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0])

    total_wers: list[float] = []
    total_counts = [0, 0, 0, 0, 0]  # expected, entity, product, qty, end_to_end

    for case in cases:
        wer = compute_word_error_rate(case.reference_transcript, case.asr_hypothesis_transcript)
        grouped_wers[case.condition].append(wer)
        total_wers.append(wer)

        nlu_out = nlu_service.extract_order(case.asr_hypothesis_transcript)
        matches = [matcher.match_mention(item.product_mention) for item in nlu_out.items]

        for idx, expected in enumerate(case.expected_items):
            grouped_counts[case.condition][0] += 1
            total_counts[0] += 1

            if idx >= len(nlu_out.items):
                continue

            extracted = nlu_out.items[idx]
            match = matches[idx]

            # Entity extraction: non-empty mention extracted at the expected slot
            entity_ok = bool(extracted.product_mention.strip()) and (
                nlu_out.intent == case.expected_intent
            )
            expected_pid = (
                key_to_product_id[expected.expected_product_key]
                if expected.expected_product_key is not None
                else None
            )
            product_ok = (
                match.status == expected.expected_match_status
                and match.matched_product_id == expected_pid
            )
            qty_ok = extracted.quantity == expected.expected_quantity
            e2e_ok = entity_ok and product_ok and qty_ok

            if entity_ok:
                grouped_counts[case.condition][1] += 1
                total_counts[1] += 1
            if product_ok:
                grouped_counts[case.condition][2] += 1
                total_counts[2] += 1
            if qty_ok:
                grouped_counts[case.condition][3] += 1
                total_counts[3] += 1
            if e2e_ok:
                grouped_counts[case.condition][4] += 1
                total_counts[4] += 1

    by_condition: dict[str, ConditionEvaluationMetrics] = {}
    for cond, wers in grouped_wers.items():
        c = grouped_counts[cond]
        by_condition[cond] = _aggregate_metrics(cond, wers, c[0], c[1], c[2], c[3], c[4])

    overall = _aggregate_metrics(
        "overall",
        total_wers,
        total_counts[0],
        total_counts[1],
        total_counts[2],
        total_counts[3],
        total_counts[4],
    )
    return VoiceEvaluationReport(
        dataset_provenance=dataset_provenance,
        live_audio_verified=False,
        overall=overall,
        by_condition=by_condition,
    )
