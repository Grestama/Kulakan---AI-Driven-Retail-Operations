"""Confidence evaluation & human-in-the-loop confirmation classifier (PRD §12.5 & §18.4)."""

from app.ai.confidence.policy import CALIBRATION_POLICY_NOTE, IS_THRESHOLD_CALIBRATED
from app.ai.confidence.schemas import (
    ASRConfidenceReport,
    ConfidenceAvailability,
    CorrectionSuggestion,
    EvaluatedVoiceItem,
    ItemConfidenceReport,
    VoiceEvaluationSummary,
    VoiceProcessingStatus,
)
from app.ai.nlu.schemas import (
    ExtractedVoiceItem,
    NLUResult,
    QuantityValidationStatus,
    VoiceIntent,
)
from app.ai.product_matching.schemas import MatchingMethod, MatchStatus, ProductMatchResult
from app.ai.speech.schemas import SpeechTranscriptionOutput

_DETERMINISTIC_METHODS = frozenset(
    {
        MatchingMethod.EXACT_NAME,
        MatchingMethod.EXACT_ALIAS,
        MatchingMethod.NORMALIZED_NAME,
        MatchingMethod.NORMALIZED_ALIAS,
    }
)


class ConfidenceEvaluator:
    """Separates ASR, NLU, and matching scores into an explicit confirmation-ready decision."""

    @staticmethod
    def _build_asr_confidence(
        transcription: SpeechTranscriptionOutput | None,
    ) -> ASRConfidenceReport:
        if transcription is None or transcription.confidence is None:
            return ASRConfidenceReport(
                score=None,
                availability=ConfidenceAvailability.UNAVAILABLE,
                note=(
                    "Provider ASR tidak menyediakan skor confidence terkalibrasi; "
                    "hasil wajib diperiksa oleh kasir."
                ),
            )
        return ASRConfidenceReport(
            score=round(transcription.confidence, 4),
            availability=ConfidenceAvailability.AVAILABLE,
            note=(
                "Skor confidence mentah dari provider ASR "
                "(belum dikalibrasi terhadap dataset toko)."
            ),
        )

    @staticmethod
    def _build_correction(
        item: ExtractedVoiceItem,
        match: ProductMatchResult,
        *,
        is_fuzzy_match: bool,
    ) -> CorrectionSuggestion:
        qty_invalid = item.quantity_status != QuantityValidationStatus.VALID
        editable: list[str] = ["product_id", "quantity"]

        if match.status == MatchStatus.AMBIGUOUS:
            msg = (
                "Pilih salah satu kandidat produk yang sesuai dan periksa kuantitas."
                if qty_invalid
                else "Terdapat beberapa produk serupa; pilih produk yang dimaksud kasir."
            )
            return CorrectionSuggestion(
                action="select_candidate",
                message=msg,
                editable_fields=editable,
            )
        if match.status == MatchStatus.NOT_FOUND:
            return CorrectionSuggestion(
                action="search_catalog_or_manual",
                message=(
                    "Produk tidak ditemukan pada katalog aktif; cari produk secara manual "
                    "atau abaikan item ini."
                ),
                editable_fields=editable,
            )
        if qty_invalid:
            return CorrectionSuggestion(
                action="enter_quantity",
                message=(
                    "Produk cocok, tetapi kuantitas belum valid; masukkan jumlah secara manual."
                ),
                editable_fields=["quantity"],
            )
        if is_fuzzy_match:
            return CorrectionSuggestion(
                action="confirm_fuzzy_match",
                message=(
                    "Produk dicocokkan melalui kemiripan kata (belum terkalibrasi); "
                    "mohon verifikasi sebelum dimasukkan ke keranjang."
                ),
                editable_fields=editable,
            )
        return CorrectionSuggestion(
            action="confirm",
            message="Siap ditinjau dan dikonfirmasi kasir sebelum pembentukan keranjang.",
            editable_fields=editable,
        )

    def evaluate(
        self,
        *,
        transcription: SpeechTranscriptionOutput | None,
        nlu_result: NLUResult,
        matches: list[ProductMatchResult],
    ) -> VoiceEvaluationSummary:
        """Evaluate combined voice pipeline results without auto-confirming transactions."""
        asr_conf = self._build_asr_confidence(transcription)

        if not nlu_result.normalized_transcript or nlu_result.intent == VoiceIntent.UNKNOWN:
            warnings = list(nlu_result.warnings)
            if not nlu_result.normalized_transcript and not warnings:
                warnings.append(
                    "Suara tidak dapat dikenali menjadi teks. Silakan ulangi rekaman atau "
                    "gunakan input manual."
                )
            return VoiceEvaluationSummary(
                status=VoiceProcessingStatus.FAILED,
                requires_human_confirmation=True,
                thresholds_calibrated=IS_THRESHOLD_CALIBRATED,
                calibration_note=CALIBRATION_POLICY_NOTE,
                asr_confidence=asr_conf,
                total_items=0,
                matched_items=0,
                ambiguous_items=0,
                not_found_items=0,
                invalid_quantity_items=0,
                items=[],
                warnings=warnings,
                next_actions=["retry_recording", "use_manual_input"],
            )

        if len(nlu_result.items) != len(matches):
            raise ValueError("NLU items and product match results must have identical lengths.")

        evaluated_items: list[EvaluatedVoiceItem] = []
        all_warnings: list[str] = list(nlu_result.warnings)
        next_actions: list[str] = []

        matched_count = 0
        ambiguous_count = 0
        not_found_count = 0
        invalid_qty_count = 0
        any_needs_attention = False

        for item, match in zip(nlu_result.items, matches, strict=True):
            attention_reasons: list[str] = list(item.validation_issues)
            is_fuzzy_match = (
                match.status == MatchStatus.MATCHED
                and match.matching_method not in _DETERMINISTIC_METHODS
            )

            if item.quantity_status != QuantityValidationStatus.VALID:
                invalid_qty_count += 1
                next_actions.append("enter_missing_or_valid_quantity")

            if match.status == MatchStatus.MATCHED:
                matched_count += 1
                if is_fuzzy_match:
                    attention_reasons.append(
                        "Pencocokan menggunakan fuzzy matching (skor belum terkalibrasi); "
                        "perlu verifikasi kasir."
                    )
                    next_actions.append("verify_fuzzy_matches")
            elif match.status == MatchStatus.AMBIGUOUS:
                ambiguous_count += 1
                attention_reasons.append(match.reason)
                next_actions.append("select_ambiguous_products")
            else:
                not_found_count += 1
                attention_reasons.append(match.reason)
                next_actions.append("resolve_unmatched_products_manually")

            needs_attention = bool(attention_reasons)
            if needs_attention:
                any_needs_attention = True
                all_warnings.extend(attention_reasons)

            extraction_avail = (
                ConfidenceAvailability.AVAILABLE
                if item.extraction_confidence is not None
                else ConfidenceAvailability.UNAVAILABLE
            )
            item_conf = ItemConfidenceReport(
                extraction_confidence=item.extraction_confidence,
                extraction_confidence_availability=extraction_avail,
                matching_score=match.matching_score,
                matching_score_calibrated=match.score_is_calibrated,
                needs_attention=needs_attention,
                attention_reasons=list(dict.fromkeys(attention_reasons)),
            )
            correction = self._build_correction(item, match, is_fuzzy_match=is_fuzzy_match)
            ready_for_draft = (
                match.status == MatchStatus.MATCHED
                and item.quantity_status == QuantityValidationStatus.VALID
                and not is_fuzzy_match
            )

            evaluated_items.append(
                EvaluatedVoiceItem(
                    product_mention=item.product_mention,
                    original_phrase=item.original_phrase,
                    quantity=item.quantity,
                    quantity_raw=item.quantity_raw,
                    quantity_status=item.quantity_status,
                    unit_mention=item.unit_mention,
                    match_status=match.status,
                    matched_product_id=match.matched_product_id,
                    matched_product_name=match.matched_product_name,
                    matched_product_unit=match.matched_product_unit,
                    matched_product_category=match.matched_product_category,
                    matching_method=match.matching_method,
                    candidates=match.candidates,
                    confidence=item_conf,
                    correction=correction,
                    ready_for_cart_draft=ready_for_draft,
                )
            )

        if not evaluated_items:
            overall_status = VoiceProcessingStatus.FAILED
            next_actions = ["retry_recording", "use_manual_input"]
        elif any_needs_attention:
            overall_status = VoiceProcessingStatus.NEEDS_CONFIRMATION
            next_actions.append("review_and_confirm_cart")
        else:
            overall_status = VoiceProcessingStatus.COMPLETED
            next_actions = ["review_and_confirm_cart"]

        return VoiceEvaluationSummary(
            status=overall_status,
            requires_human_confirmation=True,
            thresholds_calibrated=IS_THRESHOLD_CALIBRATED,
            calibration_note=CALIBRATION_POLICY_NOTE,
            asr_confidence=asr_conf,
            total_items=len(evaluated_items),
            matched_items=matched_count,
            ambiguous_items=ambiguous_count,
            not_found_items=not_found_count,
            invalid_quantity_items=invalid_qty_count,
            items=evaluated_items,
            warnings=list(dict.fromkeys(all_warnings)),
            next_actions=list(dict.fromkeys(next_actions)),
        )
