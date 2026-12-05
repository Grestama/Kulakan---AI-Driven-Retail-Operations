"""Unit & catalog-backed tests for Phase 7.4 Product Entity Matching."""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.product_matching import MatchingMethod, MatchStatus, ProductMatcher
from app.db.models import Base, Product, ProductAlias, Store
from app.modules.products.validators import ProductStatus, normalize_catalog_text


def _seed_catalog():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autocommit=False, autoflush=False)()

    store_a = Store(name="Toko Oleh-Oleh Jogja", status="active")
    store_b = Store(name="Toko Solo Lain", status="active")
    db.add_all([store_a, store_b])
    db.flush()

    bakpia_ori = Product(
        store_id=store_a.id,
        name="Bakpia Original",
        normalized_name=normalize_catalog_text("Bakpia Original"),
        category="Bakpia",
        unit="kotak",
        sale_price=35000,
        status=ProductStatus.ACTIVE.value,
    )
    bakpia_cokelat = Product(
        store_id=store_a.id,
        name="Bakpia Cokelat",
        normalized_name=normalize_catalog_text("Bakpia Cokelat"),
        category="Bakpia",
        unit="kotak",
        sale_price=38000,
        status=ProductStatus.ACTIVE.value,
    )
    keripik = Product(
        store_id=store_a.id,
        name="Keripik Singkong",
        normalized_name=normalize_catalog_text("Keripik Singkong"),
        category="Keripik",
        unit="bungkus",
        sale_price=15000,
        status=ProductStatus.ACTIVE.value,
    )
    geplak = Product(
        store_id=store_a.id,
        name="Geplak Bantul",
        normalized_name=normalize_catalog_text("Geplak Bantul"),
        category="Oleh-Oleh Manis",
        unit="besek",
        sale_price=25000,
        status=ProductStatus.ACTIVE.value,
    )
    inactive_prod = Product(
        store_id=store_a.id,
        name="Yangko Pandan Lama",
        normalized_name=normalize_catalog_text("Yangko Pandan Lama"),
        category="Oleh-Oleh",
        unit="kotak",
        sale_price=20000,
        status=ProductStatus.INACTIVE.value,
    )
    store_b_prod = Product(
        store_id=store_b.id,
        name="Serabi Notosuman",
        normalized_name=normalize_catalog_text("Serabi Notosuman"),
        category="Oleh-Oleh",
        unit="kotak",
        sale_price=30000,
        status=ProductStatus.ACTIVE.value,
    )
    db.add_all([bakpia_ori, bakpia_cokelat, keripik, geplak, inactive_prod, store_b_prod])
    db.flush()

    aliases = [
        ProductAlias(
            product_id=bakpia_ori.id,
            alias="Bakpia ori",
            normalized_alias="bakpia ori",
            is_active=True,
        ),
        ProductAlias(
            product_id=bakpia_ori.id,
            alias="Bakpia kacang hijau",
            normalized_alias="bakpia kacang hijau",
            is_active=True,
        ),
        ProductAlias(
            product_id=bakpia_ori.id,
            alias="Bakpia lama nonaktif",
            normalized_alias="bakpia lama nonaktif",
            is_active=False,
        ),
        ProductAlias(
            product_id=bakpia_cokelat.id,
            alias="Bakpia coklat",
            normalized_alias="bakpia coklat",
            is_active=True,
        ),
        # Shared ambiguous alias across two distinct Bakpia products (FR-004)
        ProductAlias(
            product_id=bakpia_ori.id,
            alias="Bakpia manis",
            normalized_alias="bakpia manis",
            is_active=True,
        ),
        ProductAlias(
            product_id=bakpia_cokelat.id,
            alias="Bakpia manis",
            normalized_alias="bakpia manis",
            is_active=True,
        ),
        ProductAlias(
            product_id=geplak.id,
            alias="Geplak",
            normalized_alias="geplak",
            is_active=True,
        ),
    ]
    db.add_all(aliases)
    db.commit()

    return (
        db,
        store_a.id,
        store_b.id,
        {
            "bakpia_ori": bakpia_ori.id,
            "bakpia_cokelat": bakpia_cokelat.id,
            "keripik": keripik.id,
            "geplak": geplak.id,
            "inactive": inactive_prod.id,
            "store_b": store_b_prod.id,
        },
    )


@pytest.mark.unit
def test_product_matcher_exact_alias_normalized_fuzzy_ambiguous_and_guards() -> None:
    db, store_a_id, _store_b_id, ids = _seed_catalog()
    matcher = ProductMatcher.from_session(db, store_id=store_a_id)

    # 1. Exact product name match
    r_exact = matcher.match_mention("Bakpia Original")
    assert r_exact.status == MatchStatus.MATCHED
    assert r_exact.matched_product_id == ids["bakpia_ori"]
    assert r_exact.matching_method == MatchingMethod.EXACT_NAME
    assert r_exact.score_is_calibrated is False

    # 2. Exact active alias match
    r_alias = matcher.match_mention("bakpia ori")
    assert r_alias.status == MatchStatus.MATCHED
    assert r_alias.matched_product_id == ids["bakpia_ori"]
    assert r_alias.matching_method == MatchingMethod.EXACT_ALIAS

    # 3. Indonesian pronunciation/spelling normalization
    r_phonetic_1 = matcher.match_mention("kripik singkong")
    assert r_phonetic_1.status == MatchStatus.MATCHED
    assert r_phonetic_1.matched_product_id == ids["keripik"]
    assert r_phonetic_1.matching_method == MatchingMethod.NORMALIZED_NAME

    r_phonetic_2 = matcher.match_mention("bapia kacang ijo")
    assert r_phonetic_2.status == MatchStatus.MATCHED
    assert r_phonetic_2.matched_product_id == ids["bakpia_ori"]
    assert r_phonetic_2.matching_method == MatchingMethod.NORMALIZED_ALIAS

    # 4. Controlled fuzzy match for minor ASR typo
    r_fuzzy = matcher.match_mention("bakpia cokelad")
    assert r_fuzzy.status == MatchStatus.MATCHED
    assert r_fuzzy.matched_product_id == ids["bakpia_cokelat"]
    assert r_fuzzy.matching_method == MatchingMethod.FUZZY_NAME
    assert r_fuzzy.score_is_calibrated is False

    # 5. Ambiguity preserved on shared alias ("bakpia manis") AND generic mention ("bakpia")
    r_amb_alias = matcher.match_mention("bakpia manis")
    assert r_amb_alias.status == MatchStatus.AMBIGUOUS
    assert r_amb_alias.matched_product_id is None
    assert {c.product_id for c in r_amb_alias.candidates} == {
        ids["bakpia_ori"],
        ids["bakpia_cokelat"],
    }

    r_amb_generic = matcher.match_mention("bakpia")
    assert r_amb_generic.status == MatchStatus.AMBIGUOUS
    assert r_amb_generic.matched_product_id is None
    assert {c.product_id for c in r_amb_generic.candidates} == {
        ids["bakpia_ori"],
        ids["bakpia_cokelat"],
    }

    # 6. Different flavor ("bakpia durian") NEVER auto-matches Bakpia Original or Cokelat!
    r_wrong_flavor = matcher.match_mention("bakpia durian")
    assert r_wrong_flavor.status == MatchStatus.NOT_FOUND
    assert r_wrong_flavor.matched_product_id is None

    # 7. Completely unknown product -> NOT_FOUND
    r_unknown = matcher.match_mention("es krim matcha jepang")
    assert r_unknown.status == MatchStatus.NOT_FOUND
    assert r_unknown.matched_product_id is None
    assert r_unknown.candidates == []

    # 8. Inactive product & inactive alias strictly excluded
    assert matcher.match_mention("Yangko Pandan Lama").status == MatchStatus.NOT_FOUND
    assert matcher.match_mention("bakpia lama nonaktif").status == MatchStatus.NOT_FOUND

    # 9. Cross-store tenant isolation: Store A matcher never matches Store B product
    assert matcher.match_mention("Serabi Notosuman").status == MatchStatus.NOT_FOUND

    # 10. Zero products or aliases were auto-created during matching
    assert len(db.scalars(select(Product)).all()) == 6
    assert len(db.scalars(select(ProductAlias)).all()) == 7
