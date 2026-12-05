"""Indonesian receipt date, Rupiah currency, and text normalizers (Subphase 10.5)."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

_ID_MONTHS: dict[str, int] = {
    "januari": 1,
    "jan": 1,
    "january": 1,
    "februari": 2,
    "feb": 2,
    "pebruari": 2,
    "peb": 2,
    "february": 2,
    "maret": 3,
    "mar": 3,
    "march": 3,
    "april": 4,
    "apr": 4,
    "mei": 5,
    "may": 5,
    "juni": 6,
    "jun": 6,
    "june": 6,
    "juli": 7,
    "jul": 7,
    "july": 7,
    "agustus": 8,
    "agu": 8,
    "ags": 8,
    "aug": 8,
    "august": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "oktober": 10,
    "okt": 10,
    "oct": 10,
    "october": 10,
    "november": 11,
    "nov": 11,
    "nop": 11,
    "nopember": 11,
    "desember": 12,
    "des": 12,
    "dec": 12,
    "december": 12,
}

_ISO_DATE_RE = re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")
_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b")
_NAMED_MONTH_RE = re.compile(
    r"\b(\d{1,2})\s+([A-Za-z]{3,12})[.,]?\s+(\d{2,4})\b",
    re.IGNORECASE,
)

_CURRENCY_PREFIX_RE = re.compile(r"^\s*(?:rp\.?|idr)\s*", re.IGNORECASE)
_CURRENCY_SUFFIX_RE = re.compile(r"(?:,-|/-)\s*$")
_THOUSANDS_DOT_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?$")
_THOUSANDS_COMMA_RE = re.compile(r"^\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?$")
_PLAIN_DECIMAL_COMMA_RE = re.compile(r"^\d+,\d{1,2}$")
_PLAIN_DECIMAL_DOT_RE = re.compile(r"^\d+\.\d{1,2}$")
_PLAIN_INT_RE = re.compile(r"^\d+$")


@dataclass(frozen=True)
class ParsedDateResult:
    """Normalized date parsing result explicitly capturing DD/MM vs MM/DD ambiguity."""

    parsed_date: date | None
    raw_match: str | None
    is_ambiguous: bool = False
    candidate_dates: tuple[date, ...] = ()
    note: str | None = None


def _expand_year(year_int: int) -> int:
    if year_int < 100:
        return 2000 + year_int
    return year_int


def parse_indonesian_date(text: str) -> ParsedDateResult:
    """Parse Indonesian/ISO receipt dates without inventing missing dates.

    Marks ``is_ambiguous=True`` whenever numeric ``A/B/YYYY`` could validly represent either
    DD/MM/YYYY or MM/DD/YYYY (both A and B <= 12 and A != B).
    """
    if not text or not text.strip():
        return ParsedDateResult(parsed_date=None, raw_match=None)

    # 1. Named Indonesian/English month (unambiguous: e.g., "29 November 2026")
    named = _NAMED_MONTH_RE.search(text)
    if named:
        day_i = int(named.group(1))
        month_key = named.group(2).strip().lower()
        year_i = _expand_year(int(named.group(3)))
        month_i = _ID_MONTHS.get(month_key)
        if month_i is not None:
            try:
                parsed = date(year_i, month_i, day_i)
                return ParsedDateResult(
                    parsed_date=parsed,
                    raw_match=named.group(0),
                    is_ambiguous=False,
                    candidate_dates=(parsed,),
                )
            except ValueError:
                return ParsedDateResult(
                    parsed_date=None,
                    raw_match=named.group(0),
                    note="Tanggal pada nota tidak valid secara kalender.",
                )

    # 2. ISO YYYY-MM-DD (unambiguous)
    iso = _ISO_DATE_RE.search(text)
    if iso:
        y, m, d = int(iso.group(1)), int(iso.group(2)), int(iso.group(3))
        try:
            parsed = date(y, m, d)
            return ParsedDateResult(
                parsed_date=parsed,
                raw_match=iso.group(0),
                is_ambiguous=False,
                candidate_dates=(parsed,),
            )
        except ValueError:
            return ParsedDateResult(
                parsed_date=None,
                raw_match=iso.group(0),
                note="Tanggal ISO pada nota tidak valid.",
            )

    # 3. Numeric DD-MM-YYYY or DD/MM/YY (check ambiguity when both <= 12 and unequal)
    num = _NUMERIC_DATE_RE.search(text)
    if num:
        a, b, year_raw = int(num.group(1)), int(num.group(2)), int(num.group(3))
        year_i = _expand_year(year_raw)
        if year_i < 2000 or year_i > 2100:
            return ParsedDateResult(parsed_date=None, raw_match=num.group(0))

        dmy_valid: date | None = None
        mdy_valid: date | None = None
        try:
            dmy_valid = date(year_i, b, a)
        except ValueError:
            dmy_valid = None
        try:
            mdy_valid = date(year_i, a, b)
        except ValueError:
            mdy_valid = None

        if dmy_valid and mdy_valid and a != b:
            return ParsedDateResult(
                parsed_date=dmy_valid,
                raw_match=num.group(0),
                is_ambiguous=True,
                candidate_dates=(dmy_valid, mdy_valid),
                note=(
                    f"Format tanggal '{num.group(0)}' ambigu antara "
                    f"{dmy_valid.isoformat()} (DD/MM) dan {mdy_valid.isoformat()} (MM/DD)."
                ),
            )
        if dmy_valid:
            return ParsedDateResult(
                parsed_date=dmy_valid,
                raw_match=num.group(0),
                is_ambiguous=False,
                candidate_dates=(dmy_valid,),
            )
        if mdy_valid:
            return ParsedDateResult(
                parsed_date=mdy_valid,
                raw_match=num.group(0),
                is_ambiguous=True,
                candidate_dates=(mdy_valid,),
                note=(
                    f"Format tanggal '{num.group(0)}' tampak menggunakan urutan MM/DD; "
                    "mohon periksa."
                ),
            )

    return ParsedDateResult(parsed_date=None, raw_match=None)


def parse_indonesian_decimal(raw: str) -> Decimal | None:
    """Parse Indonesian Rupiah & numeric tokens strictly into exact Decimal(0.01).

    Examples:
        ``"Rp 25.000"`` -> ``Decimal("25000.00")``
        ``"1.250.000,50"`` -> ``Decimal("1250000.50")``
        ``"250,000"`` -> ``Decimal("250000.00")``
        ``"25000.00"`` -> ``Decimal("25000.00")``
    """
    if not raw:
        return None
    cleaned = _CURRENCY_PREFIX_RE.sub("", raw.strip())
    cleaned = _CURRENCY_SUFFIX_RE.sub("", cleaned).strip()
    cleaned = cleaned.replace(" ", "")
    if not cleaned:
        return None

    normalized: str | None = None
    if _THOUSANDS_DOT_RE.fullmatch(cleaned):
        normalized = cleaned.replace(".", "").replace(",", ".")
    elif _THOUSANDS_COMMA_RE.fullmatch(cleaned):
        normalized = cleaned.replace(",", "")
    elif _PLAIN_DECIMAL_COMMA_RE.fullmatch(cleaned):
        normalized = cleaned.replace(",", ".")
    elif _PLAIN_DECIMAL_DOT_RE.fullmatch(cleaned) or _PLAIN_INT_RE.fullmatch(cleaned):
        normalized = cleaned
    else:
        return None

    try:
        val = Decimal(normalized).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    if val < Decimal("0.00"):
        return None
    return val
