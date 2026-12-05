"""Unit tests for Subphases 10.5–10.6 Indonesian Receipt Structuring, Arithmetic & Matching."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.document_structuring import (
    IndonesianReceiptParser,
    ReceiptMasterDataMatcher,
    parse_indonesian_date,
    parse_indonesian_decimal,
)
from app.db.models import Base, Product, ProductAlias, Store, Supplier
from app.integrations.ocr_provider import OCRProviderResult, OCRTextRegion
from app.modules.ocr.enums import EntityMatchStatus, FieldValidationStatus, OCRDocumentType


def _create_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.mark.unit
def test_indonesian_currency_and_date_normalizers_including_ambiguity() -> None:
    assert parse_indonesian_decimal("Rp 25.000") == Decimal("25000.00")
    assert parse_indonesian_decimal("Rp390.000,-") == Decimal("390000.00")
    assert parse_indonesian_decimal("1.250.000,50") == Decimal("1250000.50")
    assert parse_indonesian_decimal("250,000") == Decimal("250000.00")
    assert parse_indonesian_decimal("25000.00") == Decimal("25000.00")
    assert parse_indonesian_decimal("invalid") is None

    # Unambiguous Indonesian named month & DD > 12
    d1 = parse_indonesian_date("Tanggal: 29 November 2026")
    assert d1.parsed_date == date(2026, 11, 29) and d1.is_ambiguous is False

    d2 = parse_indonesian_date("29-11-2025")
    assert d2.parsed_date == date(2025, 11, 29) and d2.is_ambiguous is False

    # Ambiguous DD/MM vs MM/DD (both <= 12 and unequal)
    d_amb = parse_indonesian_date("05/06/2026")
    assert d_amb.parsed_date == date(2026, 6, 5)
    assert d_amb.is_ambiguous is True
    assert set(d_amb.candidate_dates) == {date(2026, 6, 5), date(2026, 5, 6)}


@pytest.mark.unit
def test_receipt_parser_multi_item_arithmetic_mismatch_low_confidence_and_matching() -> None:
    engine, session_factory = _create_db()
    try:
        with session_factory() as db:
            store = Store(name="Toko Oleh-Oleh Malioboro", status="active")
            db.add(store)
            db.flush()

            p_kacang = Product(
                store_id=store.id,
                name="Bakpia Kacang Hijau",
                normalized_name="bakpia kacang hijau",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("25000.00"),
                status="active",
            )
            p_cok = Product(
                store_id=store.id,
                name="Bakpia Cokelat",
                normalized_name="bakpia cokelat",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("28000.00"),
                status="active",
            )
            p_keju = Product(
                store_id=store.id,
                name="Bakpia Keju",
                normalized_name="bakpia keju",
                category="Bakpia",
                unit="kotak",
                sale_price=Decimal("30000.00"),
                status="active",
            )
            db.add_all([p_kacang, p_cok, p_keju])
            db.flush()
            db.add(
                ProductAlias(
                    product_id=p_kacang.id,
                    alias="Bakpia Kijo",
                    normalized_alias="bakpia kijo",
                    is_active=True,
                )
            )
            sup = Supplier(
                store_id=store.id,
                supplier_code="SUP-BP-01",
                name="Bakpia Pathok Sentosa",
                normalized_name="bakpia pathok sentosa",
                cooperation_status="active",
            )
            db.add(sup)
            db.commit()

            # Case 1: Clean multi-item receipt with alias + matched supplier
            raw_clean = OCRProviderResult(
                provider_name="mock",
                raw_text=(
                    "NOTA PEMBELIAN\n"
                    "Supplier: CV Bakpia Pathok Sentosa\n"
                    "No Nota: INV-2026-099\n"
                    "Tanggal: 29 November 2026\n"
                    "Bakpia Kijo  10  25.000  250.000\n"
                    "Bakpia Cokelat  5 x 28.000 = 140.000\n"
                    "Grand Total: Rp390.000"
                ),
                regions=[
                    OCRTextRegion(text="NOTA PEMBELIAN", confidence=0.98, line_index=0),
                    OCRTextRegion(
                        text="Supplier: CV Bakpia Pathok Sentosa", confidence=0.95, line_index=1
                    ),
                    OCRTextRegion(text="No Nota: INV-2026-099", confidence=0.96, line_index=2),
                    OCRTextRegion(text="Tanggal: 29 November 2026", confidence=0.97, line_index=3),
                    OCRTextRegion(
                        text="Bakpia Kijo  10  25.000  250.000", confidence=0.94, line_index=4
                    ),
                    OCRTextRegion(
                        text="Bakpia Cokelat  5 x 28.000 = 140.000", confidence=0.93, line_index=5
                    ),
                    OCRTextRegion(text="Grand Total: Rp390.000", confidence=0.98, line_index=6),
                ],
                overall_confidence=0.96,
            )

            parser = IndonesianReceiptParser()
            matcher = ReceiptMasterDataMatcher.from_session(db, store_id=store.id)
            parsed = matcher.enrich(parser.parse(raw_clean))

            assert parsed.inferred_document_type == OCRDocumentType.PURCHASE_RECEIPT
            assert parsed.document_number == "INV-2026-099"
            assert parsed.transaction_date == date(2026, 11, 29)
            assert parsed.grand_total == Decimal("390000.00")
            assert parsed.arithmetic_valid is True
            assert parsed.supplier_match.status == EntityMatchStatus.MATCHED
            assert parsed.supplier_match.matched_supplier_id == sup.id
            assert len(parsed.items) == 2
            assert parsed.items[0].matched_product_id == p_kacang.id
            assert parsed.items[1].matched_product_id == p_cok.id

            # Case 2: Arithmetic mismatch + low confidence + unreadable + unknown master data
            raw_messy = OCRProviderResult(
                provider_name="mock",
                raw_text=(
                    "Supplier: Pemasok Tidak Terdaftar\n"
                    "Tgl: 05/06/2026\n"
                    "Bakpia  10  25.000  200.000\n"
                    "Keripik Jamur ??? [buram]\n"
                    "Dodol Garut  2  10.000  20.000\n"
                    "Grand Total: Rp 500.000"
                ),
                regions=[
                    OCRTextRegion(
                        text="Supplier: Pemasok Tidak Terdaftar", confidence=0.52, line_index=0
                    ),
                    OCRTextRegion(text="Tgl: 05/06/2026", confidence=0.90, line_index=1),
                    OCRTextRegion(
                        text="Bakpia  10  25.000  200.000", confidence=0.61, line_index=2
                    ),
                    OCRTextRegion(text="Keripik Jamur ??? [buram]", confidence=0.35, line_index=3),
                    OCRTextRegion(
                        text="Dodol Garut  2  10.000  20.000", confidence=0.91, line_index=4
                    ),
                    OCRTextRegion(text="Grand Total: Rp 500.000", confidence=0.89, line_index=5),
                ],
                overall_confidence=0.70,
            )
            messy = matcher.enrich(parser.parse(raw_messy))
            assert messy.date_ambiguous is True
            assert messy.arithmetic_valid is False
            assert len(messy.arithmetic_warnings) >= 2  # line mismatch + grand total mismatch!
            assert messy.grand_total == Decimal("500000.00")  # NEVER auto-modified!
            assert messy.supplier_match.status == EntityMatchStatus.NOT_FOUND
            # Item 1 ("Bakpia"): ambiguous product + arithmetic mismatch
            assert messy.items[0].product_match_status == EntityMatchStatus.AMBIGUOUS
            assert messy.items[0].arithmetic_consistent is False
            # Item 2: unreadable line preserved with None numbers (never invented!)
            assert messy.items[1].validation_status == FieldValidationStatus.UNREADABLE
            assert messy.items[1].quantity is None
            assert messy.items[1].unit_price is None
            # Item 3 ("Dodol Garut"): not found in catalog (never auto-created!)
            assert messy.items[2].product_match_status == EntityMatchStatus.NOT_FOUND
    finally:
        engine.dispose()
