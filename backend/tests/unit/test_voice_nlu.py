"""Unit tests for Phase 7.3 Indonesian NLU extraction, quantity validation & LLM schema checks."""

import httpx
import pytest

from app.ai.exceptions import NLUInvalidOutputError
from app.ai.nlu import (
    NLUService,
    OpenAICompatibleLLMProvider,
    QuantityValidationStatus,
    VoiceIntent,
    validate_llm_structured_payload,
)


@pytest.mark.unit
def test_nlu_prd_examples_formal_and_informal_indonesian() -> None:
    nlu = NLUService()

    # PRD Section 8.2 exact example
    res1 = nlu.extract_order("Masukkan dua bakpia original, satu bakpia cokelat, sama tiga geplak.")
    assert res1.intent == VoiceIntent.ADD_TO_CART
    assert [(i.product_mention, i.quantity, i.quantity_status) for i in res1.items] == [
        ("bakpia original", 2, QuantityValidationStatus.VALID),
        ("bakpia cokelat", 1, QuantityValidationStatus.VALID),
        ("geplak", 3, QuantityValidationStatus.VALID),
    ]

    # PRD Section 12.2b exact example
    res2 = nlu.extract_order("Masukkan dua bakpia original dan tiga keripik singkong.")
    assert res2.intent == VoiceIntent.ADD_TO_CART
    assert [(i.product_mention, i.quantity) for i in res2.items] == [
        ("bakpia original", 2),
        ("keripik singkong", 3),
    ]

    # Informal Indonesian with suffix quantities, units, se- prefixes, and collectives
    res3 = nlu.extract_order(
        "Mbak tolong pesen bakpia ori 2 kotak terus sebungkus yangko sama selusin geplak ya"
    )
    assert res3.intent == VoiceIntent.ADD_TO_CART
    assert [(i.product_mention, i.quantity, i.unit_mention) for i in res3.items] == [
        ("bakpia ori", 2, "kotak"),
        ("yangko", 1, "bungkus"),
        ("geplak", 12, "lusin"),
    ]

    # Multi-word Indonesian numbers and Yogyakarta product name with trailing number ("25")
    res4 = nlu.extract_order("Tambah dua puluh lima keripik tempe sama dua bakpia pathok 25")
    assert res4.intent == VoiceIntent.ADD_TO_CART
    assert [(i.product_mention, i.quantity) for i in res4.items] == [
        ("keripik tempe", 25),
        ("bakpia pathok 25", 2),
    ]

    # Compound teens & setengah lusin
    res5 = nlu.extract_order("Beli dua belas wajik plus setengah lusin wingko babat")
    assert res5.intent == VoiceIntent.ADD_TO_CART
    assert [(i.product_mention, i.quantity) for i in res5.items] == [
        ("wajik", 12),
        ("wingko babat", 6),
    ]

    # Common ASR single-'k' spelling "masukan" instead of "masukkan"
    res6 = nlu.extract_order("masukan dua bakpia cokelat dan tiga geplak")
    assert res6.intent == VoiceIntent.ADD_TO_CART
    assert [(i.product_mention, i.quantity) for i in res6.items] == [
        ("bakpia cokelat", 2),
        ("geplak", 3),
    ]


@pytest.mark.unit
def test_nlu_quantity_validation_never_guesses_missing_or_invalid_values() -> None:
    nlu = NLUService()

    # Missing quantity -> NEVER guesses 1
    res_missing = nlu.extract_order("Masukkan bakpia original")
    assert res_missing.intent == VoiceIntent.ADD_TO_CART
    assert len(res_missing.items) == 1
    assert res_missing.items[0].product_mention == "bakpia original"
    assert res_missing.items[0].quantity is None
    assert res_missing.items[0].quantity_status == QuantityValidationStatus.MISSING

    # Zero quantity -> INVALID_ZERO
    res_zero = nlu.extract_order("Masukkan nol bakpia original dan 0 geplak")
    assert [i.quantity_status for i in res_zero.items] == [
        QuantityValidationStatus.INVALID_ZERO,
        QuantityValidationStatus.INVALID_ZERO,
    ]
    assert all(i.quantity is None for i in res_zero.items)

    # Negative quantity -> INVALID_NEGATIVE
    res_neg = nlu.extract_order("Tambah minus dua bakpia cokelat sama -3 geplak")
    assert [i.quantity_status for i in res_neg.items] == [
        QuantityValidationStatus.INVALID_NEGATIVE,
        QuantityValidationStatus.INVALID_NEGATIVE,
    ]
    assert all(i.quantity is None for i in res_neg.items)

    # Fractional quantity -> FRACTIONAL_UNSUPPORTED (not rounded!)
    res_frac = nlu.extract_order("Beli setengah kilo keripik singkong sama 1,5 geplak")
    assert [i.quantity_status for i in res_frac.items] == [
        QuantityValidationStatus.FRACTIONAL_UNSUPPORTED,
        QuantityValidationStatus.FRACTIONAL_UNSUPPORTED,
    ]
    assert all(i.quantity is None for i in res_frac.items)

    # Ambiguous quantity -> AMBIGUOUS
    res_amb = nlu.extract_order("Masukkan dua atau tiga bakpia ori sama beberapa geplak")
    assert [i.quantity_status for i in res_amb.items] == [
        QuantityValidationStatus.AMBIGUOUS,
        QuantityValidationStatus.AMBIGUOUS,
    ]
    assert all(i.quantity is None for i in res_amb.items)


@pytest.mark.unit
def test_nlu_unknown_intent_for_empty_greetings_and_non_orders() -> None:
    nlu = NLUService()
    for utterance in [
        "",
        "   ",
        "Halo selamat pagi",
        "Terima kasih banyak",
        "Berapa harga bakpia original",
        "Batal semua",
        "cuaca hari ini cerah sekali",
    ]:
        res = nlu.extract_order(utterance)
        assert res.intent == VoiceIntent.UNKNOWN, utterance
        assert res.items == [], utterance


@pytest.mark.unit
def test_llm_structured_output_validation_rejects_malformed_json_and_invented_ids() -> None:
    # Valid strict structured output succeeds
    ok = validate_llm_structured_payload(
        '{"intent": "ADD_TO_CART", "items": [{"product_mention": "bakpia ori", "quantity": 2}]}',
        raw_transcript="dua bakpia ori",
    )
    assert ok.intent == VoiceIntent.ADD_TO_CART
    assert ok.items[0].product_mention == "bakpia ori"
    assert ok.items[0].quantity == 2

    # Malformed JSON -> NLUInvalidOutputError
    with pytest.raises(NLUInvalidOutputError):
        validate_llm_structured_payload("{not valid json", raw_transcript="test")

    # LLM trying to inject product_id or price -> STRICTLY REJECTED (extra="forbid")
    with pytest.raises(NLUInvalidOutputError):
        validate_llm_structured_payload(
            '{"intent": "ADD_TO_CART", "items": [{"product_mention": "bakpia", '
            '"quantity": 2, "product_id": "11111111-1111-1111-1111-111111111111"}]}',
            raw_transcript="dua bakpia",
        )
    with pytest.raises(NLUInvalidOutputError):
        validate_llm_structured_payload(
            '{"intent": "ADD_TO_CART", "items": [{"product_mention": "bakpia", '
            '"quantity": 2, "price": 35000}]}',
            raw_transcript="dua bakpia",
        )

    # HTTP provider integration with MockTransport
    llm = OpenAICompatibleLLMProvider(
        api_base_url="https://llm.example.com/v1",
        api_key="sk-test-llm-key",
        model_name="gpt-4o-mini",
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    '{"intent":"ADD_TO_CART","items":'
                                    '[{"product_mention":"geplak","quantity":3}]}'
                                )
                            }
                        }
                    ]
                },
            )
        ),
    )
    parsed = llm.parse_transcript("tiga geplak")
    assert parsed.intent == VoiceIntent.ADD_TO_CART
    assert parsed.items[0].quantity == 3
