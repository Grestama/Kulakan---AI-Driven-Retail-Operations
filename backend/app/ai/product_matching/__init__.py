"""Product entity matching package linking NLU mentions to active store catalogs."""

from app.ai.product_matching.matcher import ProductMatcher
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

__all__ = [
    "CatalogProductRecord",
    "MatchStatus",
    "MatchingMethod",
    "ProductMatchCandidate",
    "ProductMatchResult",
    "ProductMatcher",
    "canonicalize_indonesian_phonetics",
    "extract_meaningful_tokens",
    "normalize_for_voice_matching",
]
