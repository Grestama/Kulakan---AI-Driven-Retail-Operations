"""Indonesian text & pronunciation normalization helpers extending Phase 4 catalog rules."""

import re

from app.modules.products.validators import normalize_catalog_text

_PUNCTUATION_TO_SPACE_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")

# Safe orthographic/pronunciation canonicalizations for Indonesian souvenir retail speech.
# Strictly avoids conflating distinct flavors or different products (FR-004).
_INDONESIAN_TOKEN_CANONICAL_MAP: dict[str, str] = {
    "coklat": "cokelat",
    "choklat": "cokelat",
    "cokolat": "cokelat",
    "coklad": "cokelat",
    "kripik": "keripik",
    "kerpik": "keripik",
    "krupuk": "kerupuk",
    "patok": "pathok",
    "pathuk": "pathok",
    "patuk": "pathok",
    "bapia": "bakpia",
    "bakpya": "bakpia",
    "bakpiya": "bakpia",
    "geplag": "geplak",
    "yanko": "yangko",
    "ijo": "hijau",
    "orijinal": "original",
    "orisinil": "original",
    "stoberi": "strawberry",
    "stroberi": "strawberry",
    "strawbery": "strawberry",
    "duren": "durian",
    "kejo": "keju",
    "singkon": "singkong",
    "pisan": "pisang",
    "tempeh": "tempe",
}

_MATCH_FILLER_TOKENS = frozenset({"yang", "rasa", "varian", "merk", "merek", "cap", "isi", "nya"})


def normalize_for_voice_matching(value: str) -> str:
    """Apply Phase 4 normalization plus punctuation stripping for ASR-transcribed mentions."""
    base = normalize_catalog_text(value)
    no_punct = _PUNCTUATION_TO_SPACE_RE.sub(" ", base)
    return _WHITESPACE_RE.sub(" ", no_punct).strip()


def canonicalize_indonesian_phonetics(value: str) -> str:
    """Normalize common Indonesian spelling & pronunciation variants token-by-token."""
    cleaned = normalize_for_voice_matching(value)
    if not cleaned:
        return ""
    tokens = [_INDONESIAN_TOKEN_CANONICAL_MAP.get(tok, tok) for tok in cleaned.split()]
    return " ".join(tokens)


def extract_meaningful_tokens(value: str) -> tuple[str, ...]:
    """Return canonicalized tokens stripped of non-differentiating Indonesian filler words."""
    canonical = canonicalize_indonesian_phonetics(value)
    if not canonical:
        return ()
    tokens = canonical.split()
    filtered = [tok for tok in tokens if tok not in _MATCH_FILLER_TOKENS]
    return tuple(filtered or tokens)
