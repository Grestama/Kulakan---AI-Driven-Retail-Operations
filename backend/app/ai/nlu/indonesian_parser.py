"""Deterministic Indonesian formal & informal NLU parser for cashier voice orders."""

import re
import unicodedata

from app.ai.nlu.base import NLUProvider
from app.ai.nlu.schemas import (
    ExtractedVoiceItem,
    NLUResult,
    QuantityValidationStatus,
    VoiceIntent,
)

MAX_REASONABLE_QUANTITY = 10_000

_UNITS = frozenset(
    {
        "kotak",
        "box",
        "boks",
        "dus",
        "kardus",
        "bungkus",
        "bks",
        "pack",
        "pak",
        "pcs",
        "buah",
        "biji",
        "besek",
        "toples",
        "kaleng",
        "botol",
        "plastik",
        "kantong",
        "porsi",
        "paket",
        "ikat",
        "lembar",
        "potong",
        "slice",
        "kg",
        "kilo",
        "kilogram",
        "gram",
        "gr",
        "ons",
        "liter",
        "lusin",
    }
)

_SINGULAR_SE_UNITS = frozenset(
    {
        "sebuah",
        "sekotak",
        "sedus",
        "sebungkus",
        "sepack",
        "sepak",
        "sekaleng",
        "sebotol",
        "sepasang",
        "sebiji",
        "sebesek",
        "setoples",
        "seplastik",
        "seporsi",
        "sepaket",
        "seikat",
        "selembar",
        "sepotong",
    }
)

_COLLECTIVE_NUMBERS: dict[str, int] = {
    "selusin": 12,
    "sekodi": 20,
}

_UNIT_WORDS: dict[str, int] = {
    "satu": 1,
    "dua": 2,
    "tiga": 3,
    "empat": 4,
    "lima": 5,
    "enam": 6,
    "tujuh": 7,
    "delapan": 8,
    "sembilan": 9,
}

_TEENS_AND_TEN: dict[str, int] = {
    "sepuluh": 10,
    "sebelas": 11,
}

_ZERO_WORDS = frozenset({"nol", "kosong"})
_NEGATIVE_WORDS = frozenset({"minus", "min", "negatif"})
_FRACTION_WORDS = frozenset({"setengah", "seperempat", "separuh", "separo"})
_AMBIGUOUS_QTY_WORDS = frozenset({"beberapa", "secukupnya", "banyak", "sedikit", "sekitar"})

_ORDER_TRIGGER_PREFIXES = (
    "tolong masukkan",
    "tolong masukan",
    "tolong masukin",
    "tolong tambahkan",
    "tolong tambahin",
    "tolong tambah",
    "tolong catat",
    "tolong catet",
    "tolong pesan",
    "tolong pesen",
    "tolong ambilkan",
    "tolong ambilin",
    "tolong kasih",
    "mau beli",
    "mau pesan",
    "mau pesen",
    "mau order",
    "saya mau",
    "aku mau",
    "masukkan",
    "masukan",
    "masukin",
    "tambahkan",
    "tambahin",
    "tambah",
    "catatkan",
    "catat",
    "catet",
    "pesankan",
    "pesan",
    "pesen",
    "beli",
    "ambilkan",
    "ambilin",
    "ambil",
    "inputkan",
    "input",
    "order",
    "minta",
    "kasih",
)

_NON_ORDER_PATTERNS = re.compile(
    r"^(?:"
    r"halo|hai|hello|selamat\s+(?:pagi|siang|sore|malam)|"
    r"(?:terima\s+kasih|makasih|thanks)(?:\s+(?:banyak|ya|mbak|mas|bu|pak|kak))*|"
    r"batal(?:kan)?(?:\s+semua|\s+transaksi)?|"
    r"hapus\s+.*|kurangi\s+.*|"
    r"(?:cek|berapa)\s+(?:harga|total|stok).*|"
    r"tunggu\s+sebentar|oke|baik|siap|permisi"
    r")$",
    re.IGNORECASE,
)

_LEADING_POLITE_FILLERS = re.compile(
    r"^(?:(?:halo|hai|permisi|mbak|mas|bu|ibu|pak|bapak|kak|kakak|tolong|coba|eh|anu|ya)\s+)+",
    re.IGNORECASE,
)
_TRAILING_POLITE_FILLERS = re.compile(
    r"(?:\s+(?:ya|yah|dong|deh|nih|sih|aja|saja|tolong|mbak|mas|bu|pak|kak|makasih|terima\s+kasih))+$",
    re.IGNORECASE,
)
_ITEM_SEPARATOR_PATTERN = re.compile(
    r"(?:\s*(?:(?<!\d),(?!\d)|[;\n])+\s*|\s+(?:dan|sama|terus|trus|lalu|plus|juga|serta)\s+|\s*[+&]\s*)",
    re.IGNORECASE,
)
_LEADING_SEGMENT_NOISE = re.compile(
    r"^(?:yang|ada|lagi|terus|trus|sama|dan|juga|tambah|tambahin|masukin|masukkan|beli|pesan|pesen)\s+",
    re.IGNORECASE,
)
_WHITESPACE_RE = re.compile(r"\s+")
_DIGIT_RANGE_RE = re.compile(r"^(\d+)\s*(?:-|sampai|s/d|hingga|atau)\s*(\d+)$", re.IGNORECASE)
_FRACTION_NUM_RE = re.compile(r"^(?:\d+[.,]\d+|\d+/\d+)$")
_NEG_NUM_RE = re.compile(r"^-\d+(?:[.,]\d+)?$")
_INT_WITH_X_OR_UNIT_RE = re.compile(
    r"^(?:x(\d+)|(\d+)x|(\d+)(pcs|box|boks|dus|bks|pak|pack|kg|gr))$", re.IGNORECASE
)


def _normalize_utterance(text: str) -> str:
    cleaned = unicodedata.normalize("NFC", text).strip()
    # Keep digits, letters, whitespace, punctuation relevant to numbers & item splitting
    cleaned = re.sub(r"[!?\"'()]+", " ", cleaned)
    cleaned = cleaned.rstrip(".")
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _parse_indonesian_number_prefix(
    tokens: list[str],
) -> tuple[int | None, QuantityValidationStatus, int, str | None, str | None]:
    """Try parsing a quantity (and optional unit) from the start of `tokens`.

    Returns: `(quantity, status, tokens_consumed, raw_qty_text, unit_mention)`.
    If no quantity marker starts the token list, returns `(None, MISSING, 0, None, None)`.
    """
    if not tokens:
        return None, QuantityValidationStatus.MISSING, 0, None, None

    t0 = tokens[0].lower()
    t1 = tokens[1].lower() if len(tokens) > 1 else ""
    t2 = tokens[2].lower() if len(tokens) > 2 else ""

    # 1. Explicit negative forms: "-2", "minus 2", "minus dua", "negatif tiga"
    if _NEG_NUM_RE.fullmatch(t0):
        return None, QuantityValidationStatus.INVALID_NEGATIVE, 1, tokens[0], None
    if t0 in _NEGATIVE_WORDS and len(tokens) > 1:
        sub_qty, _, sub_consumed, sub_raw, _ = _parse_indonesian_number_prefix(tokens[1:])
        if sub_consumed > 0 or t1.isdigit():
            consumed = 1 + max(1, sub_consumed)
            raw_txt = " ".join(tokens[:consumed])
            return None, QuantityValidationStatus.INVALID_NEGATIVE, consumed, raw_txt, None

    # 2. Ambiguous ranges: "2-3", "2 sampai 3", "2 atau 3", "dua atau tiga", "kira-kira 2"
    if _DIGIT_RANGE_RE.fullmatch(t0):
        return None, QuantityValidationStatus.AMBIGUOUS, 1, tokens[0], None
    if len(tokens) >= 3 and t1 in {"atau", "sampai", "hingga", "-"}:
        left_is_num = t0.isdigit() or t0 in _UNIT_WORDS or t0 in _TEENS_AND_TEN
        right_is_num = t2.isdigit() or t2 in _UNIT_WORDS or t2 in _TEENS_AND_TEN
        if left_is_num and right_is_num:
            return None, QuantityValidationStatus.AMBIGUOUS, 3, " ".join(tokens[:3]), None
    if t0 in {"kira-kira", "kurang"} and t1 == "lebih":
        return None, QuantityValidationStatus.AMBIGUOUS, 2, " ".join(tokens[:2]), None
    if t0 in _AMBIGUOUS_QTY_WORDS or t0 == "kira-kira":
        consumed = 1
        if len(tokens) > 1 and (t1.isdigit() or t1 in _UNIT_WORDS):
            consumed = 2
        return None, QuantityValidationStatus.AMBIGUOUS, consumed, " ".join(tokens[:consumed]), None

    # 3. Special valid collective: "setengah lusin" == 6
    if t0 == "setengah" and t1 == "lusin":
        return 6, QuantityValidationStatus.VALID, 2, " ".join(tokens[:2]), "lusin"

    # 4. Fractional expressions: "0.5", "1,5", "1/2", "setengah", "seperempat", "dua setengah"
    if _FRACTION_NUM_RE.fullmatch(t0):
        return None, QuantityValidationStatus.FRACTIONAL_UNSUPPORTED, 1, tokens[0], None
    if t0 in _FRACTION_WORDS:
        return None, QuantityValidationStatus.FRACTIONAL_UNSUPPORTED, 1, tokens[0], None
    if (t0.isdigit() or t0 in _UNIT_WORDS) and t1 in _FRACTION_WORDS:
        return (
            None,
            QuantityValidationStatus.FRACTIONAL_UNSUPPORTED,
            2,
            " ".join(tokens[:2]),
            None,
        )

    # 5. Zero: "0", "nol", "kosong"
    if t0 == "0" or t0 in _ZERO_WORDS:
        return None, QuantityValidationStatus.INVALID_ZERO, 1, tokens[0], None

    # 6. Attached digits + x/unit: "2x", "x3", "2pcs", "3box"
    m_attached = _INT_WITH_X_OR_UNIT_RE.fullmatch(t0)
    if m_attached:
        num_str = m_attached.group(1) or m_attached.group(2) or m_attached.group(3)
        unit_str = m_attached.group(4).lower() if m_attached.group(4) else None
        val = int(num_str)
        if val == 0:
            return None, QuantityValidationStatus.INVALID_ZERO, 1, tokens[0], unit_str
        if val > MAX_REASONABLE_QUANTITY:
            return None, QuantityValidationStatus.INVALID_OUT_OF_RANGE, 1, tokens[0], unit_str
        return val, QuantityValidationStatus.VALID, 1, tokens[0], unit_str

    # 7. Plain positive integer digit: "2", "15"
    if t0.isdigit():
        val = int(t0)
        if val == 0:
            return None, QuantityValidationStatus.INVALID_ZERO, 1, tokens[0], None
        if val > MAX_REASONABLE_QUANTITY:
            return None, QuantityValidationStatus.INVALID_OUT_OF_RANGE, 1, tokens[0], None
        consumed = 1
        unit: str | None = None
        if len(tokens) > 1 and t1 == "lusin":
            val *= 12
            consumed = 2
            unit = "lusin"
        return val, QuantityValidationStatus.VALID, consumed, " ".join(tokens[:consumed]), unit

    # 8. Singular "se-" unit prefix: "sekotak", "sebuah", "sebungkus"
    if t0 in _SINGULAR_SE_UNITS:
        return 1, QuantityValidationStatus.VALID, 1, tokens[0], t0[2:]

    # 9. Collective words: "selusin" (12), "sekodi" (20)
    if t0 in _COLLECTIVE_NUMBERS:
        return _COLLECTIVE_NUMBERS[t0], QuantityValidationStatus.VALID, 1, tokens[0], t0[2:]

    # 10. Indonesian word numbers (1..999): "dua", "dua belas", "dua puluh lima", "seratus dua"
    total = 0
    idx = 0
    matched_any = False

    # Hundreds
    if idx < len(tokens) and tokens[idx].lower() == "seratus":
        total += 100
        idx += 1
        matched_any = True
    elif (
        idx + 1 < len(tokens)
        and tokens[idx].lower() in _UNIT_WORDS
        and tokens[idx + 1].lower() == "ratus"
    ):
        total += _UNIT_WORDS[tokens[idx].lower()] * 100
        idx += 2
        matched_any = True

    # Tens / teens / units
    if idx < len(tokens):
        cur = tokens[idx].lower()
        nxt = tokens[idx + 1].lower() if idx + 1 < len(tokens) else ""
        if cur in _TEENS_AND_TEN:
            total += _TEENS_AND_TEN[cur]
            idx += 1
            matched_any = True
        elif cur in _UNIT_WORDS and nxt == "belas":
            total += 10 + _UNIT_WORDS[cur]
            idx += 2
            matched_any = True
        elif cur in _UNIT_WORDS and nxt == "puluh":
            total += _UNIT_WORDS[cur] * 10
            idx += 2
            matched_any = True
            if idx < len(tokens) and tokens[idx].lower() in _UNIT_WORDS:
                total += _UNIT_WORDS[tokens[idx].lower()]
                idx += 1
        elif cur in _UNIT_WORDS:
            total += _UNIT_WORDS[cur]
            idx += 1
            matched_any = True

    if matched_any:
        unit_found: str | None = None
        if idx < len(tokens) and tokens[idx].lower() == "lusin":
            total *= 12
            idx += 1
            unit_found = "lusin"
        if total > MAX_REASONABLE_QUANTITY:
            return (
                None,
                QuantityValidationStatus.INVALID_OUT_OF_RANGE,
                idx,
                " ".join(tokens[:idx]),
                unit_found,
            )
        return total, QuantityValidationStatus.VALID, idx, " ".join(tokens[:idx]), unit_found

    return None, QuantityValidationStatus.MISSING, 0, None, None


def _parse_single_clause(clause: str) -> ExtractedVoiceItem | None:
    """Parse one item clause into product_mention + validated quantity without guessing."""
    original = clause.strip()
    if not original:
        return None

    cleaned = _LEADING_SEGMENT_NOISE.sub("", original).strip()
    cleaned = _TRAILING_POLITE_FILLERS.sub("", cleaned).strip()
    if not cleaned:
        return None

    tokens = cleaned.split()
    if not tokens:
        return None

    # Attempt 1: Leading quantity ("dua kotak bakpia original", "3 geplak", "0 bakpia")
    qty, status, consumed, raw_qty, unit_mention = _parse_indonesian_number_prefix(tokens)
    if consumed > 0:
        rest = tokens[consumed:]
        if rest and unit_mention is None and rest[0].lower() in _UNITS:
            unit_mention = rest[0].lower()
            rest = rest[1:]
        # Strip optional trailing unit if still present after product (rare, keep product intact)
        product_mention = " ".join(rest).strip()
    else:
        # Attempt 2: Trailing quantity ("bakpia original 2", "geplak tiga kotak", "bakpia 0")
        trailing_unit: str | None = None
        search_tokens = list(tokens)
        if len(search_tokens) >= 2 and search_tokens[-1].lower() in _UNITS:
            trailing_unit = search_tokens[-1].lower()
            search_tokens = search_tokens[:-1]

        found_suffix = False
        # Try longest possible suffix up to 4 tokens (e.g., "dua puluh lima", "dua atau tiga")
        max_span = min(4, len(search_tokens) - 1)
        for span in range(max_span, 0, -1):
            candidate_slice = search_tokens[-span:]
            s_qty, s_status, s_consumed, s_raw, s_unit = _parse_indonesian_number_prefix(
                candidate_slice
            )
            if s_consumed == span:
                qty = s_qty
                status = s_status
                raw_qty = s_raw
                unit_mention = s_unit or trailing_unit
                product_mention = " ".join(search_tokens[:-span]).strip()
                found_suffix = True
                break

        if not found_suffix:
            product_mention = cleaned
            qty = None
            status = QuantityValidationStatus.MISSING
            raw_qty = None
            unit_mention = None

    issues: list[str] = []
    if not product_mention:
        issues.append("Nama produk tidak terdeteksi pada frasa ini.")
    if status == QuantityValidationStatus.MISSING:
        issues.append("Kuantitas tidak disebutkan; mohon konfirmasi jumlah secara manual.")
    elif status == QuantityValidationStatus.INVALID_ZERO:
        issues.append("Kuantitas nol tidak valid untuk pesanan.")
    elif status == QuantityValidationStatus.INVALID_NEGATIVE:
        issues.append("Kuantitas negatif tidak valid untuk pesanan.")
    elif status == QuantityValidationStatus.FRACTIONAL_UNSUPPORTED:
        issues.append("Kuantitas pecahan belum didukung otomatis; mohon isi jumlah secara manual.")
    elif status == QuantityValidationStatus.AMBIGUOUS:
        issues.append("Kuantitas bersifat ambigu; mohon konfirmasi angka pasti.")
    elif status == QuantityValidationStatus.INVALID_OUT_OF_RANGE:
        issues.append("Kuantitas melebihi batas wajar transaksi.")

    # Do not invent an empty item if both mention and quantity are completely absent
    if not product_mention and status == QuantityValidationStatus.MISSING:
        return None

    return ExtractedVoiceItem(
        product_mention=product_mention,
        original_phrase=original,
        quantity=qty if status == QuantityValidationStatus.VALID else None,
        quantity_raw=raw_qty,
        quantity_status=status,
        unit_mention=unit_mention,
        extraction_confidence=None,
        validation_issues=issues,
    )


def _strip_order_lead_in(text: str) -> tuple[str, bool]:
    """Remove polite filler & order action verbs; return `(remainder, had_explicit_order_verb)`."""
    working = _LEADING_POLITE_FILLERS.sub("", text).strip()
    lower = working.lower()
    for prefix in _ORDER_TRIGGER_PREFIXES:
        if lower == prefix:
            return "", True
        if lower.startswith(prefix + " "):
            remainder = working[len(prefix) :].strip()
            remainder = _LEADING_POLITE_FILLERS.sub("", remainder).strip()
            return remainder, True
    return working, False


class IndonesianRuleBasedNLUProvider(NLUProvider):
    """Deterministic Indonesian NLU parser supporting formal & informal cashier speech."""

    @property
    def provider_name(self) -> str:
        return "rule_based"

    def parse_transcript(self, transcript: str, *, language: str = "id") -> NLUResult:
        normalized = _normalize_utterance(transcript)
        if not normalized:
            return NLUResult(
                raw_transcript=transcript,
                normalized_transcript="",
                intent=VoiceIntent.UNKNOWN,
                items=[],
                provider_name=self.provider_name,
                extraction_confidence=None,
                warnings=["Transkripsi kosong; tidak ada perintah pesanan yang dapat diproses."],
            )

        if _NON_ORDER_PATTERNS.fullmatch(normalized):
            return NLUResult(
                raw_transcript=transcript,
                normalized_transcript=normalized,
                intent=VoiceIntent.UNKNOWN,
                items=[],
                provider_name=self.provider_name,
                extraction_confidence=None,
                warnings=[
                    "Ucapan tidak dikenali sebagai perintah penambahan pesanan ke keranjang."
                ],
            )

        body, had_order_verb = _strip_order_lead_in(normalized)
        body = _TRAILING_POLITE_FILLERS.sub("", body).strip()
        if not body:
            return NLUResult(
                raw_transcript=transcript,
                normalized_transcript=normalized,
                intent=VoiceIntent.UNKNOWN,
                items=[],
                provider_name=self.provider_name,
                extraction_confidence=None,
                warnings=["Tidak ditemukan nama produk atau jumlah pada perintah suara."],
            )

        raw_clauses = [part.strip() for part in _ITEM_SEPARATOR_PATTERN.split(body) if part.strip()]
        extracted_items: list[ExtractedVoiceItem] = []
        for clause in raw_clauses:
            parsed = _parse_single_clause(clause)
            if parsed is not None:
                extracted_items.append(parsed)

        has_any_quantity_signal = any(
            item.quantity_status != QuantityValidationStatus.MISSING for item in extracted_items
        )

        # Without an explicit order verb OR any quantity cue, treat bare chit-chat as UNKNOWN.
        if not extracted_items or (not had_order_verb and not has_any_quantity_signal):
            return NLUResult(
                raw_transcript=transcript,
                normalized_transcript=normalized,
                intent=VoiceIntent.UNKNOWN,
                items=[],
                provider_name=self.provider_name,
                extraction_confidence=None,
                warnings=[
                    "Maksud ucapan tidak jelas. Sebutkan jumlah dan nama produk, "
                    "contoh: 'Masukkan dua bakpia original'."
                ],
            )

        warnings: list[str] = []
        for item in extracted_items:
            warnings.extend(item.validation_issues)

        return NLUResult(
            raw_transcript=transcript,
            normalized_transcript=normalized,
            intent=VoiceIntent.ADD_TO_CART,
            items=extracted_items,
            provider_name=self.provider_name,
            extraction_confidence=None,
            warnings=list(dict.fromkeys(warnings)),
        )
