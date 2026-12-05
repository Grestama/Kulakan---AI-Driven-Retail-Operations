"""Unit tests for Subphase 10.9 D Vision OCR AI Evaluation Harness across all 5 PRD conditions."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.ai.ocr_evaluation import (
    OCREvalCase,
    OCREvalExpectedItem,
    SupplierEvalEntry,
    compute_character_error_rate,
    evaluate_ocr_cases,
)
from app.ai.product_matching import CatalogProductRecord, ProductMatcher
from app.modules.ocr.enums import EntityMatchStatus, OCRDocumentType


@pytest.mark.unit
def test_character_error_rate_computation() -> None:
    assert compute_character_error_rate("Bakpia Kacang Hijau", "Bakpia Kacang Hijau") == 0.0
    cer = compute_character_error_rate("250.000", "240.000")
    assert 0.10 < cer < 0.20


@pytest.mark.unit
def test_ocr_evaluation_harness_across_five_prd_conditions() -> None:
    pid_kacang = uuid.uuid4()
    pid_cokelat = uuid.uuid4()
    pid_wingko = uuid.uuid4()
    sup_bakpia = uuid.uuid4()
    sup_wingko = uuid.uuid4()

    store_id = uuid.uuid4()
    catalog = [
        CatalogProductRecord(
            id=pid_kacang,
            store_id=store_id,
            name="Bakpia Kacang Hijau",
            normalized_name="bakpia kacang hijau",
            category="Bakpia",
            unit="kotak",
            active_aliases=("Bakpia Kijo",),
            active_normalized_aliases=("bakpia kijo",),
        ),
        CatalogProductRecord(
            id=pid_cokelat,
            store_id=store_id,
            name="Bakpia Cokelat",
            normalized_name="bakpia cokelat",
            category="Bakpia",
            unit="kotak",
            active_aliases=(),
            active_normalized_aliases=(),
        ),
        CatalogProductRecord(
            id=pid_wingko,
            store_id=store_id,
            name="Wingko Babat",
            normalized_name="wingko babat",
            category="Jajanan",
            unit="kotak",
            active_aliases=(),
            active_normalized_aliases=(),
        ),
    ]
    suppliers = [
        SupplierEvalEntry(
            id=sup_bakpia,
            supplier_code="SUP-BP-01",
            name="Bakpia Pathok Sentosa",
            normalized_name="bakpia pathok sentosa",
        ),
        SupplierEvalEntry(
            id=sup_wingko,
            supplier_code="SUP-WB-02",
            name="Depot Wingko Jogja",
            normalized_name="depot wingko jogja",
        ),
    ]

    cases = [
        # Condition 1: Clean printed receipt
        OCREvalCase(
            case_id="printed-01",
            condition="printed_receipt",
            reference_text=(
                "NOTA PEMBELIAN\n"
                "Supplier: Bakpia Pathok Sentosa\n"
                "No Nota: INV-2026-001\n"
                "Tanggal: 29 November 2026\n"
                "Bakpia Kacang Hijau  10 x 25.000 = 250.000\n"
                "Bakpia Cokelat  5 x 28.000 = 140.000\n"
                "Grand Total: Rp 390.000"
            ),
            ocr_hypothesis_text=(
                "NOTA PEMBELIAN\n"
                "Supplier: Bakpia Pathok Sentosa\n"
                "No Nota: INV-2026-001\n"
                "Tanggal: 29 November 2026\n"
                "Bakpia Kacang Hijau  10 x 25.000 = 250.000\n"
                "Bakpia Cokelat  5 x 28.000 = 140.000\n"
                "Grand Total: Rp 390.000"
            ),
            declared_document_type=OCRDocumentType.PURCHASE_RECEIPT,
            expected_document_number="INV-2026-001",
            expected_transaction_date=date(2026, 11, 29),
            expected_supplier_key="bakpia_sentosa",
            expected_grand_total=Decimal("390000.00"),
            expected_items=[
                OCREvalExpectedItem(
                    expected_product_key="bakpia_kacang",
                    expected_quantity=10,
                    expected_unit_price=Decimal("25000.00"),
                    expected_line_total=Decimal("250000.00"),
                ),
                OCREvalExpectedItem(
                    expected_product_key="bakpia_cokelat",
                    expected_quantity=5,
                    expected_unit_price=Decimal("28000.00"),
                    expected_line_total=Decimal("140000.00"),
                ),
            ],
        ),
        # Condition 2: Blurry receipt with minor character substitution
        OCREvalCase(
            case_id="blurry-01",
            condition="blurry_receipt",
            reference_text=(
                "Supplier: Bakpia Pathok Sentosa\n"
                "No Nota: INV-2026-002\n"
                "Tanggal: 29-11-2026\n"
                "Bakpia Kijo  10  25.000  250.000\n"
                "Grand Total: Rp 250.000"
            ),
            ocr_hypothesis_text=(
                "Supplier: Bakpia Pathok Sentosa\n"
                "No Nota: INV-2026-002\n"
                "Tanggal: 29-11-2026\n"
                "Bakpia Kijo  10  25.000  240.000\n"
                "Grand Total: Rp 240.000"
            ),
            declared_document_type=OCRDocumentType.PURCHASE_RECEIPT,
            expected_document_number="INV-2026-002",
            expected_transaction_date=date(2026, 11, 29),
            expected_supplier_key="bakpia_sentosa",
            expected_grand_total=Decimal("250000.00"),
            expected_items=[
                OCREvalExpectedItem(
                    expected_product_key="bakpia_kacang",
                    expected_quantity=10,
                    expected_unit_price=Decimal("25000.00"),
                    expected_line_total=Decimal("250000.00"),
                )
            ],
        ),
        # Condition 3: Varied lighting / shadow receipt
        OCREvalCase(
            case_id="lighting-01",
            condition="varied_lighting_receipt",
            reference_text=(
                "Supplier: Depot Wingko Jogja\n"
                "No Nota: WB-118\n"
                "Tgl: 28 Nov 2026\n"
                "Wingko Babat  8  15.000  120.000\n"
                "Total: Rp120.000"
            ),
            ocr_hypothesis_text=(
                "Supplier: Depot Wingko Jogja\n"
                "No Nota: WB-118\n"
                "Tgl: 28 Nov 2026\n"
                "Wingko Babat  8  15.000  120.000\n"
                "Total: Rp120.000"
            ),
            expected_document_number="WB-118",
            expected_transaction_date=date(2026, 11, 28),
            expected_supplier_key="wingko_jogja",
            expected_grand_total=Decimal("120000.00"),
            expected_items=[
                OCREvalExpectedItem(
                    expected_product_key="wingko_babat",
                    expected_quantity=8,
                    expected_unit_price=Decimal("15000.00"),
                    expected_line_total=Decimal("120000.00"),
                )
            ],
        ),
        # Condition 4: Handwritten degraded receipt (honestly shows degraded accuracy)
        OCREvalCase(
            case_id="handwritten-01",
            condition="handwritten_degraded_receipt",
            reference_text=(
                "Supplier: Bakpia Pathok Sentosa\n"
                "Tanggal: 29 November 2026\n"
                "Bakpia Cokelat  4 x 28.000 = 112.000\n"
                "Grand Total: Rp 112.000"
            ),
            ocr_hypothesis_text=(
                "Supplier: Bakpia Pathok ???\n"
                "Tanggal: 29 Nov 2026\n"
                "Bakpia Cokelat ??? [buram]\n"
                "Grand Total: Rp 112.000"
            ),
            expected_transaction_date=date(2026, 11, 29),
            expected_supplier_key="bakpia_sentosa",
            expected_grand_total=Decimal("112000.00"),
            expected_items=[
                OCREvalExpectedItem(
                    expected_product_key="bakpia_cokelat",
                    expected_quantity=4,
                    expected_unit_price=Decimal("28000.00"),
                    expected_line_total=Decimal("112000.00"),
                )
            ],
        ),
        # Condition 5: Varied supplier layout (leading-quantity consignment handover)
        OCREvalCase(
            case_id="layout-01",
            condition="varied_supplier_layout",
            reference_text=(
                "SERAH TERIMA KONSINYASI\n"
                "Pemasok: CV Bakpia Pathok Sentosa\n"
                "No Faktur: KNS-090\n"
                "Tgl: 27/11/2026\n"
                "12 kotak Bakpia Kacang Hijau @ 25.000 = 300.000\n"
                "Total Bayar: Rp300.000,-"
            ),
            ocr_hypothesis_text=(
                "SERAH TERIMA KONSINYASI\n"
                "Pemasok: CV Bakpia Pathok Sentosa\n"
                "No Faktur: KNS-090\n"
                "Tgl: 27/11/2026\n"
                "12 kotak Bakpia Kacang Hijau @ 25.000 = 300.000\n"
                "Total Bayar: Rp300.000,-"
            ),
            declared_document_type=OCRDocumentType.CONSIGNMENT_HANDOVER,
            expected_document_number="KNS-090",
            expected_transaction_date=date(2026, 11, 27),
            expected_supplier_key="bakpia_sentosa",
            expected_grand_total=Decimal("300000.00"),
            expected_items=[
                OCREvalExpectedItem(
                    expected_product_key="bakpia_kacang",
                    expected_quantity=12,
                    expected_unit_price=Decimal("25000.00"),
                    expected_line_total=Decimal("300000.00"),
                    expected_match_status=EntityMatchStatus.MATCHED,
                )
            ],
        ),
    ]

    report = evaluate_ocr_cases(
        cases,
        product_matcher=ProductMatcher(catalog),
        product_key_to_id={
            "bakpia_kacang": pid_kacang,
            "bakpia_cokelat": pid_cokelat,
            "wingko_babat": pid_wingko,
        },
        supplier_entries=suppliers,
        supplier_key_to_id={
            "bakpia_sentosa": sup_bakpia,
            "wingko_jogja": sup_wingko,
        },
    )

    assert report.dataset_provenance == "controlled_synthetic_benchmark"
    assert report.live_field_dataset_verified is False
    assert report.prd_kpi_verified_on_real_receipts is False
    assert set(report.by_condition.keys()) == {
        "printed_receipt",
        "blurry_receipt",
        "varied_lighting_receipt",
        "handwritten_degraded_receipt",
        "varied_supplier_layout",
    }
    # Clean printed & varied layout achieve perfect extraction on controlled samples
    assert report.by_condition["printed_receipt"].mean_cer == 0.0
    assert report.by_condition["printed_receipt"].critical_field_accuracy == 1.0
    assert report.by_condition["varied_supplier_layout"].critical_field_accuracy == 1.0
    # Blurry & handwritten degraded cases honestly reflect lower critical accuracy!
    assert report.by_condition["blurry_receipt"].critical_field_accuracy < 1.0
    assert report.by_condition["handwritten_degraded_receipt"].critical_field_accuracy < 1.0
