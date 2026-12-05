"""Unit tests for Phase 7.5 ConfidenceEvaluator and Human-in-the-Loop confirmation states."""

import uuid

import pytest

from app.ai.confidence import (
    ConfidenceAvailability,
    ConfidenceEvaluator,
    VoiceProcessingStatus,
)
from app.ai.nlu import (
    ExtractedVoiceItem,
    NLUResult,
    QuantityValidationStatus,
    VoiceIntent,
)
from app.ai.product_matching import (
    MatchingMethod,
    MatchStatus,
    ProductMatchCandidate,
    ProductMatchResult,
)


@pytest.mark.unit
def test_confidence_evaluator_separates_components_and_handles_all_outcomes() -> None:
    evaluator = ConfidenceEvaluator()
    prod_1 = uuid.uuid4()
    prod_2 = uuid.uuid4()

    # 1. Exact matched + valid qty -> COMPLETED, still requires_human_confirmation=True,
    #    ASR confidence stays UNAVAILABLE (never fabricated!)
    nlu_ok = NLUResult(
        raw_transcript="Masukkan dua bakpia original",
        normalized_transcript="Masukkan dua bakpia original",
        intent=VoiceIntent.ADD_TO_CART,
        provider_name="rule_based",
        items=[
            ExtractedVoiceItem(
                product_mention="bakpia original",
                original_phrase="dua bakpia original",
                quantity=2,
                quantity_raw="dua",
                quantity_status=QuantityValidationStatus.VALID,
            )
        ],
    )
    match_ok = [
        ProductMatchResult(
            original_mention="bakpia original",
            normalized_mention="bakpia original",
            status=MatchStatus.MATCHED,
            matched_product_id=prod_1,
            matched_product_name="Bakpia Original",
            matched_product_unit="kotak",
            matched_product_category="Bakpia",
            matching_method=MatchingMethod.EXACT_NAME,
            matching_score=1.0,
            score_is_calibrated=False,
            reason="Exact match",
        )
    ]
    res_ok = evaluator.evaluate(transcription=None, nlu_result=nlu_ok, matches=match_ok)
    assert res_ok.status == VoiceProcessingStatus.COMPLETED
    assert res_ok.requires_human_confirmation is True
    assert res_ok.thresholds_calibrated is False
    assert res_ok.asr_confidence.availability == ConfidenceAvailability.UNAVAILABLE
    assert res_ok.asr_confidence.score is None
    assert res_ok.items[0].confidence.matching_score_calibrated is False
    assert res_ok.items[0].ready_for_cart_draft is True

    # 2. Ambiguous + fuzzy + missing qty -> NEEDS_CONFIRMATION with explicit correction actions
    nlu_mixed = NLUResult(
        raw_transcript="Masukkan bakpia, satu bakpia cokelad, dan dua produk aneh",
        normalized_transcript="Masukkan bakpia, satu bakpia cokelad, dan dua produk aneh",
        intent=VoiceIntent.ADD_TO_CART,
        provider_name="rule_based",
        items=[
            ExtractedVoiceItem(
                product_mention="bakpia",
                original_phrase="bakpia",
                quantity=None,
                quantity_status=QuantityValidationStatus.MISSING,
                validation_issues=["Kuantitas tidak disebutkan"],
            ),
            ExtractedVoiceItem(
                product_mention="bakpia cokelad",
                original_phrase="satu bakpia cokelad",
                quantity=1,
                quantity_raw="satu",
                quantity_status=QuantityValidationStatus.VALID,
            ),
            ExtractedVoiceItem(
                product_mention="produk aneh",
                original_phrase="dua produk aneh",
                quantity=2,
                quantity_raw="dua",
                quantity_status=QuantityValidationStatus.VALID,
            ),
        ],
    )
    matches_mixed = [
        ProductMatchResult(
            original_mention="bakpia",
            normalized_mention="bakpia",
            status=MatchStatus.AMBIGUOUS,
            matching_method=MatchingMethod.FUZZY_NAME,
            matching_score=0.75,
            candidates=[
                ProductMatchCandidate(
                    product_id=prod_1,
                    product_name="Bakpia Original",
                    category="Bakpia",
                    unit="kotak",
                    matched_term="Bakpia Original",
                    matching_method=MatchingMethod.FUZZY_NAME,
                    similarity_score=0.75,
                    distinguishing_info="Kategori: Bakpia | Satuan: kotak",
                ),
                ProductMatchCandidate(
                    product_id=prod_2,
                    product_name="Bakpia Cokelat",
                    category="Bakpia",
                    unit="kotak",
                    matched_term="Bakpia Cokelat",
                    matching_method=MatchingMethod.FUZZY_NAME,
                    similarity_score=0.75,
                    distinguishing_info="Kategori: Bakpia | Satuan: kotak",
                ),
            ],
            reason="Ambiguous",
        ),
        ProductMatchResult(
            original_mention="bakpia cokelad",
            normalized_mention="bakpia cokelad",
            status=MatchStatus.MATCHED,
            matched_product_id=prod_2,
            matched_product_name="Bakpia Cokelat",
            matched_product_unit="kotak",
            matched_product_category="Bakpia",
            matching_method=MatchingMethod.FUZZY_NAME,
            matching_score=0.91,
            reason="Fuzzy",
        ),
        ProductMatchResult(
            original_mention="produk aneh",
            normalized_mention="produk aneh",
            status=MatchStatus.NOT_FOUND,
            matching_method=MatchingMethod.NONE,
            matching_score=None,
            reason="Not found",
        ),
    ]
    res_mixed = evaluator.evaluate(transcription=None, nlu_result=nlu_mixed, matches=matches_mixed)
    assert res_mixed.status == VoiceProcessingStatus.NEEDS_CONFIRMATION
    assert res_mixed.ambiguous_items == 1
    assert res_mixed.not_found_items == 1
    assert res_mixed.invalid_quantity_items == 1
    assert res_mixed.items[0].correction.action == "select_candidate"
    assert res_mixed.items[1].correction.action == "confirm_fuzzy_match"
    assert res_mixed.items[1].ready_for_cart_draft is False  # uncalibrated fuzzy needs review
    assert res_mixed.items[2].correction.action == "search_catalog_or_manual"

    # 3. Unknown intent / empty transcript -> FAILED with retry & manual fallback guidance
    nlu_fail = NLUResult(
        raw_transcript="",
        normalized_transcript="",
        intent=VoiceIntent.UNKNOWN,
        provider_name="rule_based",
        items=[],
    )
    res_fail = evaluator.evaluate(transcription=None, nlu_result=nlu_fail, matches=[])
    assert res_fail.status == VoiceProcessingStatus.FAILED
    assert "retry_recording" in res_fail.next_actions
    assert "use_manual_input" in res_fail.next_actions
