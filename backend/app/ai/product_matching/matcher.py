"""Multi-stage catalog & alias Product Entity Matcher preserving ambiguity (FR-004, FR-007)."""

import uuid
from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from app.ai.confidence.policy import (
    IS_THRESHOLD_CALIBRATED,
    MAX_MATCH_CANDIDATES,
    PROVISIONAL_AMBIGUITY_SCORE_MARGIN,
    PROVISIONAL_CANDIDATE_MIN_SCORE,
    PROVISIONAL_FUZZY_SINGLE_MIN_SCORE,
    PROVISIONAL_TOKEN_MATCH_MIN_RATIO,
)
from app.ai.product_matching.normalizer import (
    canonicalize_indonesian_phonetics,
    extract_meaningful_tokens,
    normalize_for_voice_matching,
)
from app.ai.product_matching.schemas import (
    CatalogProductRecord,
    MatchingMethod,
    MatchStatus,
    ProductMatchCandidate,
    ProductMatchResult,
)
from app.db.models.product import Product
from app.modules.products.repository import ProductRepository


def _to_catalog_record(product: Product) -> CatalogProductRecord:
    active_aliases = tuple(alias.alias for alias in product.aliases if alias.is_active)
    active_norm = tuple(alias.normalized_alias for alias in product.aliases if alias.is_active)
    return CatalogProductRecord(
        id=product.id,
        store_id=product.store_id,
        name=product.name,
        normalized_name=product.normalized_name,
        category=product.category,
        unit=product.unit,
        active_aliases=active_aliases,
        active_normalized_aliases=active_norm,
    )


def _distinguishing_info(product: CatalogProductRecord, matched_term: str) -> str:
    base = f"Kategori: {product.category} | Satuan: {product.unit}"
    if matched_term.lower() != product.name.lower():
        return f"{base} | Cocok via alias: '{matched_term}'"
    return base


def _score_phrase_similarity(
    mention_canonical: str,
    mention_tokens: tuple[str, ...],
    target_canonical: str,
    target_tokens: tuple[str, ...],
    *,
    category_tokens: tuple[str, ...] = (),
) -> tuple[float, bool]:
    """Compute uncalibrated similarity score + flag whether mention has conflicting extra tokens.

    Returns `(similarity_score, has_unmatched_mention_token)`.
    """
    if not mention_canonical or not target_canonical:
        return 0.0, True

    char_ratio = SequenceMatcher(None, mention_canonical, target_canonical).ratio()

    if not mention_tokens or not target_tokens:
        return round(char_ratio, 4), True

    # For each token in the cashier's mention, find its best similarity against target tokens.
    token_scores: list[float] = []
    unmatched_mention_tokens = 0
    for m_tok in mention_tokens:
        best_tok = max(SequenceMatcher(None, m_tok, t_tok).ratio() for t_tok in target_tokens)
        if best_tok < PROVISIONAL_TOKEN_MATCH_MIN_RATIO and category_tokens:
            cat_best = max(SequenceMatcher(None, m_tok, c_tok).ratio() for c_tok in category_tokens)
            best_tok = max(best_tok, cat_best * 0.9)
        token_scores.append(best_tok)
        if best_tok < PROVISIONAL_TOKEN_MATCH_MIN_RATIO:
            unmatched_mention_tokens += 1

    mention_coverage = sum(token_scores) / len(token_scores)

    # Also measure how much of the target product name/alias was specified by the mention.
    target_hits = [
        max(SequenceMatcher(None, t_tok, m_tok).ratio() for m_tok in mention_tokens)
        for t_tok in target_tokens
    ]
    target_coverage = sum(target_hits) / len(target_hits)

    # Combine character similarity + bidirectional token coverage.
    combined = (0.40 * char_ratio) + (0.35 * mention_coverage) + (0.25 * target_coverage)

    # Penalize heavily if the cashier spoke a differentiating word not present in the target
    # (e.g., "bakpia durian" must NOT auto-match "Bakpia Original"!).
    has_conflict = unmatched_mention_tokens > 0
    if has_conflict:
        penalty = 0.25 * (unmatched_mention_tokens / len(mention_tokens))
        combined = max(0.0, combined - penalty)

    # Cap partial generic mentions (e.g., "bakpia" vs "bakpia original") below single auto-match
    # when target has unspecified flavor/qualifier tokens, preserving candidate disambiguation.
    if len(mention_tokens) < len(target_tokens) and not has_conflict:
        # Boost slightly if every spoken token is a direct prefix/subset of target so all
        # sibling flavors surface cleanly as candidates, while preventing premature auto-pick.
        combined = min(0.78, max(combined, 0.72 * mention_coverage))

    return round(min(1.0, max(0.0, combined)), 4), has_conflict


class ProductMatcher:
    """Matches NLU product mentions strictly against active store catalog products & aliases."""

    def __init__(self, catalog: list[CatalogProductRecord]) -> None:
        self._catalog = catalog

    @classmethod
    def from_session(cls, session: Session, *, store_id: uuid.UUID) -> "ProductMatcher":
        """Build a read-only ProductMatcher scoped strictly to active products of `store_id`."""
        repo = ProductRepository(session)
        active_products = repo.list_active_catalog_for_matching(store_id)
        return cls([_to_catalog_record(p) for p in active_products])

    def match_mention(self, product_mention: str) -> ProductMatchResult:
        """Execute staged catalog matching: exact name -> exact alias -> normalized -> fuzzy."""
        normalized_mention = normalize_for_voice_matching(product_mention)
        if not normalized_mention or not self._catalog:
            return ProductMatchResult(
                original_mention=product_mention,
                normalized_mention=normalized_mention,
                status=MatchStatus.NOT_FOUND,
                matching_method=MatchingMethod.NONE,
                matching_score=None,
                score_is_calibrated=IS_THRESHOLD_CALIBRATED,
                candidates=[],
                reason="Nama produk kosong atau katalog toko aktif belum tersedia.",
            )

        # Stage 1: Exact product name match (highest precedence)
        exact_name_hits = [
            p for p in self._catalog if normalize_for_voice_matching(p.name) == normalized_mention
        ]
        if len(exact_name_hits) == 1:
            prod = exact_name_hits[0]
            cand = self._build_candidate(prod, prod.name, MatchingMethod.EXACT_NAME, 1.0)
            return self._matched_result(product_mention, normalized_mention, cand)

        # Stage 2: Exact active alias match (preserves store-wide ambiguity across products!)
        exact_alias_cands: list[ProductMatchCandidate] = []
        for prod in self._catalog:
            for raw_alias in prod.active_aliases:
                if normalize_for_voice_matching(raw_alias) == normalized_mention:
                    exact_alias_cands.append(
                        self._build_candidate(prod, raw_alias, MatchingMethod.EXACT_ALIAS, 1.0)
                    )
                    break
        if len(exact_alias_cands) == 1:
            return self._matched_result(product_mention, normalized_mention, exact_alias_cands[0])
        if len(exact_alias_cands) > 1:
            return self._ambiguous_result(
                product_mention,
                normalized_mention,
                exact_alias_cands,
                reason="Alias cocok dengan beberapa produk aktif; diperlukan konfirmasi kasir.",
            )

        # Stage 3: Indonesian orthographic/phonetic normalized exact match (name, then alias)
        canonical_mention = canonicalize_indonesian_phonetics(product_mention)
        norm_name_cands = [
            self._build_candidate(p, p.name, MatchingMethod.NORMALIZED_NAME, 1.0)
            for p in self._catalog
            if canonicalize_indonesian_phonetics(p.name) == canonical_mention
        ]
        if len(norm_name_cands) == 1:
            return self._matched_result(product_mention, normalized_mention, norm_name_cands[0])
        if len(norm_name_cands) > 1:
            return self._ambiguous_result(
                product_mention,
                normalized_mention,
                norm_name_cands,
                reason="Variasi ejaan cocok dengan beberapa produk aktif; perlu konfirmasi kasir.",
            )

        norm_alias_cands: list[ProductMatchCandidate] = []
        for prod in self._catalog:
            for raw_alias in prod.active_aliases:
                if canonicalize_indonesian_phonetics(raw_alias) == canonical_mention:
                    norm_alias_cands.append(
                        self._build_candidate(prod, raw_alias, MatchingMethod.NORMALIZED_ALIAS, 1.0)
                    )
                    break
        if len(norm_alias_cands) == 1:
            return self._matched_result(product_mention, normalized_mention, norm_alias_cands[0])
        if len(norm_alias_cands) > 1:
            return self._ambiguous_result(
                product_mention,
                normalized_mention,
                norm_alias_cands,
                reason="Variasi alias cocok dengan beberapa produk aktif; perlu konfirmasi kasir.",
            )

        # Stage 4: Controlled token + fuzzy matching with differentiating-token safety guard
        mention_tokens = extract_meaningful_tokens(product_mention)
        scored_candidates: list[tuple[ProductMatchCandidate, bool]] = []

        for prod in self._catalog:
            cat_tokens = extract_meaningful_tokens(prod.category)
            best_score = 0.0
            best_term = prod.name
            best_method = MatchingMethod.FUZZY_NAME
            best_conflict = True

            # Evaluate product name
            name_canon = canonicalize_indonesian_phonetics(prod.name)
            name_tokens = extract_meaningful_tokens(prod.name)
            score_name, conflict_name = _score_phrase_similarity(
                canonical_mention,
                mention_tokens,
                name_canon,
                name_tokens,
                category_tokens=cat_tokens,
            )
            if score_name > best_score:
                best_score = score_name
                best_term = prod.name
                best_method = MatchingMethod.FUZZY_NAME
                best_conflict = conflict_name

            # Evaluate each active alias
            for raw_alias in prod.active_aliases:
                alias_canon = canonicalize_indonesian_phonetics(raw_alias)
                alias_tokens = extract_meaningful_tokens(raw_alias)
                score_alias, conflict_alias = _score_phrase_similarity(
                    canonical_mention,
                    mention_tokens,
                    alias_canon,
                    alias_tokens,
                    category_tokens=cat_tokens,
                )
                if score_alias > best_score:
                    best_score = score_alias
                    best_term = raw_alias
                    best_method = MatchingMethod.FUZZY_ALIAS
                    best_conflict = conflict_alias

            if best_score >= PROVISIONAL_CANDIDATE_MIN_SCORE:
                scored_candidates.append(
                    (
                        self._build_candidate(prod, best_term, best_method, best_score),
                        best_conflict,
                    )
                )

        if not scored_candidates:
            return ProductMatchResult(
                original_mention=product_mention,
                normalized_mention=normalized_mention,
                status=MatchStatus.NOT_FOUND,
                matching_method=MatchingMethod.NONE,
                matching_score=None,
                score_is_calibrated=IS_THRESHOLD_CALIBRATED,
                candidates=[],
                reason="Produk tidak ditemukan pada katalog aktif toko.",
            )

        scored_candidates.sort(
            key=lambda pair: (-pair[0].similarity_score, pair[0].product_name.lower())
        )
        top_cand, top_has_conflict = scored_candidates[0]
        ranked_cands = [pair[0] for pair in scored_candidates[:MAX_MATCH_CANDIDATES]]

        # Ambiguity rule: if runner-up is within margin, NEVER pick arbitrarily!
        if len(scored_candidates) > 1:
            runner_up_score = scored_candidates[1][0].similarity_score
            if (top_cand.similarity_score - runner_up_score) < PROVISIONAL_AMBIGUITY_SCORE_MARGIN:
                return self._ambiguous_result(
                    product_mention,
                    normalized_mention,
                    ranked_cands,
                    reason=(
                        "Beberapa produk memiliki kemiripan tinggi; kasir wajib memilih produk "
                        "yang tepat."
                    ),
                )

        # Single high-scoring fuzzy candidate WITHOUT conflicting extra tokens
        if top_cand.similarity_score >= PROVISIONAL_FUZZY_SINGLE_MIN_SCORE and not top_has_conflict:
            return ProductMatchResult(
                original_mention=product_mention,
                normalized_mention=normalized_mention,
                status=MatchStatus.MATCHED,
                matched_product_id=top_cand.product_id,
                matched_product_name=top_cand.product_name,
                matched_product_unit=top_cand.unit,
                matched_product_category=top_cand.category,
                matching_method=top_cand.matching_method,
                matching_score=top_cand.similarity_score,
                score_is_calibrated=IS_THRESHOLD_CALIBRATED,
                candidates=ranked_cands,
                reason="Cocok melalui pencocokan fuzzy terkendali (memerlukan konfirmasi kasir).",
            )

        # If a conflicting flavor/token was spoken (e.g. "bakpia durian" when only ori/cokelat
        # exist), never auto-match; surface candidates if >1 or mark NOT_FOUND if weak conflict.
        if top_has_conflict:
            return ProductMatchResult(
                original_mention=product_mention,
                normalized_mention=normalized_mention,
                status=MatchStatus.NOT_FOUND,
                matching_method=MatchingMethod.NONE,
                matching_score=top_cand.similarity_score,
                score_is_calibrated=IS_THRESHOLD_CALIBRATED,
                candidates=ranked_cands,
                reason=(
                    "Varian atau nama produk tidak cocok secara pasti dengan katalog aktif; "
                    "silakan pilih manual dari kandidat atau periksa katalog."
                ),
            )

        # Partial generic match with single candidate (e.g., "bakpia" when 1 bakpia exists):
        # keep AMBIGUOUS so cashier confirms rather than guessing.
        return self._ambiguous_result(
            product_mention,
            normalized_mention,
            ranked_cands,
            reason="Penyebutan produk bersifat parsial/kurang spesifik; mohon konfirmasi kandidat.",
        )

    @staticmethod
    def _build_candidate(
        product: CatalogProductRecord,
        matched_term: str,
        method: MatchingMethod,
        score: float,
    ) -> ProductMatchCandidate:
        return ProductMatchCandidate(
            product_id=product.id,
            product_name=product.name,
            category=product.category,
            unit=product.unit,
            matched_term=matched_term,
            matching_method=method,
            similarity_score=round(score, 4),
            score_is_calibrated=IS_THRESHOLD_CALIBRATED,
            distinguishing_info=_distinguishing_info(product, matched_term),
        )

    @staticmethod
    def _matched_result(
        original_mention: str,
        normalized_mention: str,
        candidate: ProductMatchCandidate,
    ) -> ProductMatchResult:
        return ProductMatchResult(
            original_mention=original_mention,
            normalized_mention=normalized_mention,
            status=MatchStatus.MATCHED,
            matched_product_id=candidate.product_id,
            matched_product_name=candidate.product_name,
            matched_product_unit=candidate.unit,
            matched_product_category=candidate.category,
            matching_method=candidate.matching_method,
            matching_score=candidate.similarity_score,
            score_is_calibrated=IS_THRESHOLD_CALIBRATED,
            candidates=[candidate],
            reason=f"Produk cocok secara pasti melalui {candidate.matching_method.value}.",
        )

    @staticmethod
    def _ambiguous_result(
        original_mention: str,
        normalized_mention: str,
        candidates: list[ProductMatchCandidate],
        *,
        reason: str,
    ) -> ProductMatchResult:
        return ProductMatchResult(
            original_mention=original_mention,
            normalized_mention=normalized_mention,
            status=MatchStatus.AMBIGUOUS,
            matching_method=candidates[0].matching_method if candidates else MatchingMethod.NONE,
            matching_score=candidates[0].similarity_score if candidates else None,
            score_is_calibrated=IS_THRESHOLD_CALIBRATED,
            candidates=candidates[:MAX_MATCH_CANDIDATES],
            reason=reason,
        )
