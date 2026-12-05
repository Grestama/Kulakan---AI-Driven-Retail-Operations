"""Automated AI evaluation benchmark & metric unit tests for Phase 7.7 (PRD §20.2)."""

import uuid

import pytest

from app.ai.evaluation import (
    VoiceEvalCase,
    VoiceEvalExpectedItem,
    compute_word_error_rate,
    evaluate_voice_pipeline,
)
from app.ai.nlu import NLUService
from app.ai.product_matching import CatalogProductRecord, MatchStatus, ProductMatcher


def build_yogyakarta_eval_catalog() -> tuple[ProductMatcher, dict[str, uuid.UUID]]:
    """Build a representative Yogyakarta souvenir catalog for controlled AI evaluation."""
    store_id = uuid.uuid4()
    specs = [
        ("bakpia_ori", "Bakpia Original", "Bakpia", "kotak", ("Bakpia ori", "Bakpia kacang hijau")),
        ("bakpia_cok", "Bakpia Cokelat", "Bakpia", "kotak", ("Bakpia coklat",)),
        ("bakpia_25", "Bakpia Pathok 25", "Bakpia", "kotak", ("Pathok 25",)),
        ("geplak", "Geplak Bantul", "Oleh-Oleh Manis", "besek", ("Geplak", "Geplak gula")),
        ("keripik_singkong", "Keripik Singkong", "Keripik", "bungkus", ("Keripik ubi",)),
        ("keripik_tempe", "Keripik Tempe", "Keripik", "bungkus", ("Kripik tempe",)),
        ("yangko", "Yangko Kotagede", "Oleh-Oleh Manis", "kotak", ("Yangko",)),
        ("wingko", "Wingko Babat", "Kue Tradisional", "kotak", ("Wingko",)),
    ]
    records: list[CatalogProductRecord] = []
    key_map: dict[str, uuid.UUID] = {}
    for key, name, cat, unit, aliases in specs:
        pid = uuid.uuid4()
        key_map[key] = pid
        records.append(
            CatalogProductRecord(
                id=pid,
                store_id=store_id,
                name=name,
                normalized_name=name.lower(),
                category=cat,
                unit=unit,
                active_aliases=aliases,
                active_normalized_aliases=tuple(a.lower() for a in aliases),
            )
        )
    return ProductMatcher(records), key_map


def build_labeled_eval_dataset() -> list[VoiceEvalCase]:
    """25 labeled Indonesian utterances across all 5 PRD §20.2 evaluation conditions."""
    return [
        # 1. Bahasa Indonesia formal (5 cases)
        VoiceEvalCase(
            case_id="F-01",
            condition="formal_id",
            reference_transcript="Masukkan dua bakpia original dan tiga keripik singkong.",
            asr_hypothesis_transcript="Masukkan dua bakpia original dan tiga keripik singkong.",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_ori", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="keripik_singkong", expected_quantity=3),
            ],
        ),
        VoiceEvalCase(
            case_id="F-02",
            condition="formal_id",
            reference_transcript=(
                "Masukkan dua bakpia original, satu bakpia cokelat, sama tiga geplak."
            ),
            asr_hypothesis_transcript=(
                "Masukkan dua bakpia original, satu bakpia cokelat, sama tiga geplak."
            ),
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_ori", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="bakpia_cok", expected_quantity=1),
                VoiceEvalExpectedItem(expected_product_key="geplak", expected_quantity=3),
            ],
        ),
        VoiceEvalCase(
            case_id="F-03",
            condition="formal_id",
            reference_transcript="Tambahkan lima kotak yangko kotagede dan empat wingko babat.",
            asr_hypothesis_transcript=(
                "Tambahkan lima kotak yangko kotagede dan empat wingko babat."
            ),
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="yangko", expected_quantity=5),
                VoiceEvalExpectedItem(expected_product_key="wingko", expected_quantity=4),
            ],
        ),
        VoiceEvalCase(
            case_id="F-04",
            condition="formal_id",
            reference_transcript="Catat satu lusin keripik tempe.",
            asr_hypothesis_transcript="Catat satu lusin keripik tempe.",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="keripik_tempe", expected_quantity=12),
            ],
        ),
        VoiceEvalCase(
            case_id="F-05",
            condition="formal_id",
            reference_transcript="Masukkan dua bakpia pathok 25 dan satu geplak bantul.",
            asr_hypothesis_transcript="Masukkan dua bakpia pathok 25 dan satu geplak bantul.",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_25", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="geplak", expected_quantity=1),
            ],
        ),
        # 2. Bahasa Indonesia informal (5 cases)
        VoiceEvalCase(
            case_id="I-01",
            condition="informal_id",
            reference_transcript="Mbak pesen bakpia ori 2 terus geplak 3 ya",
            asr_hypothesis_transcript="Mbak pesen bakpia ori 2 terus geplak 3 ya",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_ori", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="geplak", expected_quantity=3),
            ],
        ),
        VoiceEvalCase(
            case_id="I-02",
            condition="informal_id",
            reference_transcript="Mas tambahin sebungkus keripik singkong sama sekotak yangko dong",
            asr_hypothesis_transcript=(
                "Mas tambahin sebungkus keripik singkong sama sekotak yangko dong"
            ),
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="keripik_singkong", expected_quantity=1),
                VoiceEvalExpectedItem(expected_product_key="yangko", expected_quantity=1),
            ],
        ),
        VoiceEvalCase(
            case_id="I-03",
            condition="informal_id",
            reference_transcript="Ambilin selusin geplak gula sama setengah lusin wingko",
            asr_hypothesis_transcript="Ambilin selusin geplak gula sama setengah lusin wingko",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="geplak", expected_quantity=12),
                VoiceEvalExpectedItem(expected_product_key="wingko", expected_quantity=6),
            ],
        ),
        VoiceEvalCase(
            case_id="I-04",
            condition="informal_id",
            reference_transcript="Bakpia coklat dua kotak terus keripik tempe tiga bungkus aja",
            asr_hypothesis_transcript=(
                "Bakpia coklat dua kotak terus keripik tempe tiga bungkus aja"
            ),
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_cok", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="keripik_tempe", expected_quantity=3),
            ],
        ),
        VoiceEvalCase(
            case_id="I-05",
            condition="informal_id",
            reference_transcript="Masukin dua puluh lima bakpia kacang hijau",
            asr_hypothesis_transcript="Masukin dua puluh lima bakpia kacang hijau",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_ori", expected_quantity=25),
            ],
        ),
        # 3. Variasi pengucapan nama produk (5 cases)
        VoiceEvalCase(
            case_id="P-01",
            condition="pronunciation_variants",
            reference_transcript="Masukkan dua bakpia kacang hijau",
            asr_hypothesis_transcript="Masukkan dua bapia kacang ijo",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_ori", expected_quantity=2),
            ],
        ),
        VoiceEvalCase(
            case_id="P-02",
            condition="pronunciation_variants",
            reference_transcript="Beli tiga keripik singkong dan dua bakpia cokelat",
            asr_hypothesis_transcript="Beli tiga kripik singkon dan dua bakpia coklat",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="keripik_singkong", expected_quantity=3),
                VoiceEvalExpectedItem(expected_product_key="bakpia_cok", expected_quantity=2),
            ],
        ),
        VoiceEvalCase(
            case_id="P-03",
            condition="pronunciation_variants",
            reference_transcript="Tambah dua yangko sama satu geplak",
            asr_hypothesis_transcript="Tambah dua yanko sama satu geplag",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="yangko", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="geplak", expected_quantity=1),
            ],
        ),
        VoiceEvalCase(
            case_id="P-04",
            condition="pronunciation_variants",
            reference_transcript="Pesan empat bakpia pathok 25",
            asr_hypothesis_transcript="Pesan empat bakpia patok 25",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_25", expected_quantity=4),
            ],
        ),
        VoiceEvalCase(
            case_id="P-05",
            condition="pronunciation_variants",
            reference_transcript="Masukkan satu bakpia original",
            asr_hypothesis_transcript="Masukkan satu bakpia orijinal",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_ori", expected_quantity=1),
            ],
        ),
        # 4. Kondisi toko relatif tenang (simulated clean ASR, 5 cases)
        VoiceEvalCase(
            case_id="Q-01",
            condition="quiet_store_simulated",
            reference_transcript="Masukkan tiga bakpia original dan dua geplak",
            asr_hypothesis_transcript="Masukkan tiga bakpia original dan dua geplak",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_ori", expected_quantity=3),
                VoiceEvalExpectedItem(expected_product_key="geplak", expected_quantity=2),
            ],
        ),
        VoiceEvalCase(
            case_id="Q-02",
            condition="quiet_store_simulated",
            reference_transcript="Tambah dua bakpia cokelat dan satu wingko babat",
            asr_hypothesis_transcript="Tambah dua bakpia cokelat dan satu wingko babat",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_cok", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="wingko", expected_quantity=1),
            ],
        ),
        VoiceEvalCase(
            case_id="Q-03",
            condition="quiet_store_simulated",
            reference_transcript="Beli empat keripik tempe",
            asr_hypothesis_transcript="Beli empat keripik tempe",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="keripik_tempe", expected_quantity=4),
            ],
        ),
        VoiceEvalCase(
            case_id="Q-04",
            condition="quiet_store_simulated",
            reference_transcript="Catat enam yangko kotagede sama dua keripik singkong",
            asr_hypothesis_transcript="Catat enam yangko kotagede sama dua keripik singkong",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="yangko", expected_quantity=6),
                VoiceEvalExpectedItem(expected_product_key="keripik_singkong", expected_quantity=2),
            ],
        ),
        VoiceEvalCase(
            case_id="Q-05",
            condition="quiet_store_simulated",
            reference_transcript="Masukkan dua bakpia",
            asr_hypothesis_transcript="Masukkan dua bakpia",
            expected_items=[
                VoiceEvalExpectedItem(
                    expected_product_key=None,
                    expected_quantity=2,
                    expected_match_status=MatchStatus.AMBIGUOUS,
                ),
            ],
        ),
        # 5. Kondisi toko dengan kebisingan (simulated noisy ASR errors, 5 cases)
        VoiceEvalCase(
            case_id="N-01",
            condition="noisy_store_simulated",
            reference_transcript="Masukkan dua bakpia cokelat dan tiga geplak",
            asr_hypothesis_transcript="masukan dua bakpia cokelad dan tiga geplak",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_cok", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="geplak", expected_quantity=3),
            ],
        ),
        VoiceEvalCase(
            case_id="N-02",
            condition="noisy_store_simulated",
            reference_transcript="Tolong tambah dua keripik singkong",
            asr_hypothesis_transcript="tolong tambah dua keripik singkon",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="keripik_singkong", expected_quantity=2),
            ],
        ),
        VoiceEvalCase(
            case_id="N-03",
            condition="noisy_store_simulated",
            reference_transcript="Beli satu wingko babat sama dua yangko",
            asr_hypothesis_transcript="beli satu wingko babad sama dua yangko",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="wingko", expected_quantity=1),
                VoiceEvalExpectedItem(expected_product_key="yangko", expected_quantity=2),
            ],
        ),
        VoiceEvalCase(
            case_id="N-04",
            condition="noisy_store_simulated",
            reference_transcript="Masukkan tiga bakpia original",
            asr_hypothesis_transcript="eh masukkan tiga bakpia originl ya",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="bakpia_ori", expected_quantity=3),
            ],
        ),
        VoiceEvalCase(
            case_id="N-05",
            condition="noisy_store_simulated",
            reference_transcript="Masukkan dua geplak bantul dan satu keripik tempe",
            asr_hypothesis_transcript="masukkan dua geplak ban dan satu kripik tempeh",
            expected_items=[
                VoiceEvalExpectedItem(expected_product_key="geplak", expected_quantity=2),
                VoiceEvalExpectedItem(expected_product_key="keripik_tempe", expected_quantity=1),
            ],
        ),
    ]


@pytest.mark.unit
def test_wer_calculation_is_exact_and_distinct_from_accuracy() -> None:
    assert compute_word_error_rate("dua bakpia original", "dua bakpia original") == 0.0
    # 1 substitution out of 3 words = 0.3333
    assert compute_word_error_rate("dua bakpia original", "dua bapia original") == pytest.approx(
        1 / 3, abs=0.001
    )
    # 1 insertion out of 2 words = 0.5
    assert compute_word_error_rate("dua geplak", "eh dua geplak") == pytest.approx(0.5, abs=0.001)


@pytest.mark.unit
def test_voice_ai_controlled_evaluation_across_all_five_prd_conditions() -> None:
    matcher, key_map = build_yogyakarta_eval_catalog()
    dataset = build_labeled_eval_dataset()
    report = evaluate_voice_pipeline(
        cases=dataset,
        nlu_service=NLUService(),
        matcher=matcher,
        key_to_product_id=key_map,
    )

    assert report.live_audio_verified is False
    assert set(report.by_condition.keys()) == {
        "formal_id",
        "informal_id",
        "pronunciation_variants",
        "quiet_store_simulated",
        "noisy_store_simulated",
    }
    # Clean conditions achieve >= 95% Voice Item Extraction Accuracy on synthetic controlled set
    for clean_cond in (
        "formal_id",
        "informal_id",
        "pronunciation_variants",
        "quiet_store_simulated",
    ):
        metrics = report.by_condition[clean_cond]
        assert metrics.voice_item_extraction_accuracy >= 0.95, metrics
    # Noisy simulated condition genuinely exhibits non-zero WER
    assert report.by_condition["noisy_store_simulated"].mean_wer > 0.0
    assert report.overall.utterance_count == 25
    assert report.overall.voice_item_extraction_accuracy >= 0.90
