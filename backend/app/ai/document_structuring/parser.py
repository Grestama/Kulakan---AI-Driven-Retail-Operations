"""Deterministic Indonesian Receipt Understanding, Parsing & Arithmetic Validation (10.5)."""

import re
from datetime import date
from decimal import Decimal

from app.ai.document_structuring.normalizer import (
    parse_indonesian_date,
    parse_indonesian_decimal,
)
from app.ai.document_structuring.schemas import (
    ExtractedFieldDTO,
    ExtractedLineItemDTO,
    StructuredReceiptResult,
)
from app.integrations.ocr_provider.base import OCRProviderResult, OCRTextRegion
from app.modules.ocr.enums import (
    ConfidenceGranularity,
    FieldValidationStatus,
    OCRDocumentType,
)

# Provisional per-document-type low-confidence thresholds (uncalibrated — PRD §12.5).
# Deliberately varies by document risk profile; never used to bypass human approval!
PROVISIONAL_OCR_CONFIDENCE_THRESHOLDS: dict[OCRDocumentType, float] = {
    OCRDocumentType.PURCHASE_RECEIPT: 0.78,
    OCRDocumentType.SUPPLIER_DOCUMENT: 0.80,
    OCRDocumentType.CONSIGNMENT_HANDOVER: 0.82,
    OCRDocumentType.EXPENSE_RECEIPT: 0.80,
    OCRDocumentType.UNKNOWN: 0.82,
}

_DOC_NUMBER_RE = re.compile(
    r"(?:no\.?\s*(?:nota|faktur|invoice|inv|bukti|kwitansi|dokumen|ref)|nota\s*no\.?|invoice\s*#?)"
    r"\s*[:#-]?\s*([A-Za-z0-9][A-Za-z0-9/._-]{2,40})",
    re.IGNORECASE,
)
_SUPPLIER_LABEL_RE = re.compile(
    r"^(?:supplier|pemasok|pengirim|vendor|dari|toko\s+pemasok|mitra)\s*[:=-]\s*(.+)$",
    re.IGNORECASE,
)
_ORG_HEADER_RE = re.compile(
    r"^(?:toko|cv\.?|ud\.?|pt\.?|umkm|depot|warung|koperasi|produsen|bakery|pia|bakpia)\b.+",
    re.IGNORECASE,
)
_DATE_LABEL_RE = re.compile(r"(?:tanggal|tgl\.?|date|hari/tgl)\s*[:=-]?\s*(.+)$", re.IGNORECASE)
_GRAND_TOTAL_RE = re.compile(
    r"(?:grand\s*total|net\s*total|total\s*(?:bayar|pembelian|belanja|harga|tagihan|"
    r"keseluruhan|akhir|biaya|nota|transaksi|penjualan)|jumlah\s*total|^total"
    r"(?!\s*(?:sub|disc|diskon|discount|qty|item|items|kembalian|kembali|ppn|tax|pajak)))"
    r"\s*[:=-]?\s*(?:rp\.?|idr)?\s*([0-9]{1,3}(?:[.,][0-9]{3})+|[0-9][0-9.,]*[0-9]|[0-9])",
    re.IGNORECASE,
)
_LEADING_GRAND_TOTAL_RE = re.compile(
    r"^(?:rp\.?|idr)?\s*([0-9]{1,3}(?:[.,][0-9]{3})+|[0-9]{3,})\s+"
    r"(?:grand\s*total|net\s*total|total"
    r"(?!\s*(?:sub|disc|diskon|discount|qty|item|items|kembalian|kembali|ppn|tax|pajak)))\b",
    re.IGNORECASE,
)
_TOTAL_LABEL_ONLY_RE = re.compile(
    r"^(?:grand\s*total|net\s*total|total\s*(?:bayar|pembelian|belanja|harga|tagihan|"
    r"keseluruhan|akhir|biaya|nota)|total)\s*[:=-]?\s*$",
    re.IGNORECASE,
)
_STANDALONE_AMOUNT_RE = re.compile(
    r"^(?:rp\.?|idr)?\s*([0-9]{1,3}(?:[.,][0-9]{3})+|[0-9]{3,})\s*$",
    re.IGNORECASE,
)
_UNIT_TOKENS = (
    r"pcs|kotak|box|dus|kardus|bungkus|bks|besek|toples|kaleng|klg|kantong|"
    r"pack|pak|kg|gr|gram|g|ml|liter|ltr|l|ikat|buah|bh|botol|btl|"
    r"lusin|porsi|sachet|roll|lembar|karung|bal|ekor|tray|rak|ons|butir|btr"
)
_UNIT_ALIAS_MAP: dict[str, str] = {
    "gr": "g",
    "gram": "g",
    "bks": "bungkus",
    "klg": "kaleng",
    "btl": "botol",
    "ltr": "liter",
    "l": "liter",
    "bh": "buah",
    "kardus": "dus",
    "pak": "pack",
    "btr": "butir",
}


def _normalize_unit(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    return _UNIT_ALIAS_MAP.get(cleaned, cleaned)


_DISCOUNT_RE = re.compile(
    r"^(?:diskon|discount|potongan|disc\.?)\s*[:=-]?\s*-?\s*(?:rp\.?|idr)?\s*"
    r"([0-9][0-9.,]*[0-9]|[0-9])\s*$",
    re.IGNORECASE,
)
_TAX_RE = re.compile(
    r"^(?:ppn(?:\s*\d+%?)?|pajak|tax|vat)\s*[:=-]?\s*(?:rp\.?|idr)?\s*"
    r"([0-9][0-9.,]*[0-9]|[0-9])\s*$",
    re.IGNORECASE,
)
_FEE_RE = re.compile(
    r"^(?:biaya\s*(?:tambahan|kirim|antar|packing|admin|layanan)|ongkir|ongkos\s*kirim|"
    r"service\s*charge)\s*[:=-]?\s*(?:rp\.?|idr)?\s*([0-9][0-9.,]*[0-9]|[0-9])\s*$",
    re.IGNORECASE,
)
_NOTES_RE = re.compile(r"^(?:catatan|ket(?:erangan)?|notes?)\s*[:=-]\s*(.+)$", re.IGNORECASE)
_STORE_INFO_RE = re.compile(
    r"^(?:(?:jl\.?|jalan|pasar|kec\.?|kota|telp|hp|wa)\b.+)$",
    re.IGNORECASE,
)
_EXPLICIT_EXPIRY_RE = re.compile(
    r"\b(?:ed|exp|expired|bbd|kadaluarsa|kedaluwarsa|exp\.?\s*date)\s*[:=-]?\s*"
    r"((?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2})|(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})|"
    r"(?:\d{1,2}\s+[A-Za-z]{3,12}[.,]?\s+\d{2,4}))",
    re.IGNORECASE,
)

_SKIP_LINE_RE = re.compile(
    r"^(?:[-=_*]{3,}|(?:nama\s*)?(?:produk|barang|item|uraian)\b.*\b(?:qty|jml|jumlah|harga|subtotal)"
    r"|terima\s+kasih|cash|tunai|kembali|kembalian|change|ppn|pb[-_ ]?1|pajak|tax|vat|dpp|"
    r"diskon|discount|potongan|disc\.?\b|biaya\s+(?:tambahan|kirim|antar|packing|admin|layanan)|"
    r"ongkir|ongkos\s+kirim|rounding|pembulatan|service\s*(?:charge)?\b|subtotal|sub[\s_]*total|"
    r"subttl|total\s+sub\b|grand\s*total|net\s*total|total\b"
    r"|alamat\b|telp\b|hp\b|wa\b|nota\b|faktur\b|invoice\b|tanggal\b|tgl\b|kasir\b|admin\b|catatan\b|ket\.?\b"
    r"|payment\b|edc\b|debit\b|credit\b|visa\b|mastercard\b)",
    re.IGNORECASE,
)

# Line item pattern 1: "<Product>  <qty>[unit] x|@ <unit_price> [=|<space>] <line_total>"
_ITEM_MULT_RE = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{{1,80}}?)\s+"
    rf"(?P<qty>\d{{1,5}})\s*(?P<unit>{_UNIT_TOKENS})?\s*"
    rf"[x×*@]\s*(?:rp\.?\s*)?(?P<price>\d[\d.,]*)"
    rf"(?:\s*(?:[=:]\s*)?(?:rp\.?\s*)?(?P<total>\d[\d.,]*))?\s*$",
    re.IGNORECASE,
)

# Line item pattern 2 (tabular 4 columns): "<Product>  <qty> [unit]  <unit_price>  <line_total>"
_ITEM_TABULAR_RE = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{{1,80}}?)\s+"
    rf"(?P<qty>\d{{1,5}})\s*(?P<unit>{_UNIT_TOKENS})?\s+"
    rf"(?:rp\.?\s*)?(?P<price>\d{{1,3}}(?:[.,]\d{{3}})+|\d{{3,}})\s+"
    rf"(?:rp\.?\s*)?(?P<total>\d{{1,3}}(?:[.,]\d{{3}})+|\d{{3,}})\s*$",
    re.IGNORECASE,
)

# Line item pattern 3 (leading qty): "<qty> [unit] <Product> [@|x] <price> [=] [total]"
_ITEM_LEADING_QTY_RE = re.compile(
    rf"^(?P<qty>\d{{1,5}})\s*(?P<unit>{_UNIT_TOKENS})?\s*"
    rf"(?:(?P<pre_sep>[x×*])\s+)?(?P<name>[A-Za-z][A-Za-z0-9\s./()&-]{{1,80}}?)\s+"
    rf"(?:(?P<sep>[@x×*])\s*)?(?:rp\.?\s*)?(?P<price>\d{{1,3}}(?:[.,]\d{{3}})+|\d{{3,}})"
    rf"(?:\s*[=:]?\s*(?:rp\.?\s*)?(?P<total>\d{{1,3}}(?:[.,]\d{{3}})+|\d{{3,}}))?\s*$",
    re.IGNORECASE,
)

# Line item pattern 3b (name + qty + single amount): "<Product> <qty> [unit] <amount>"
_ITEM_NAME_QTY_AMOUNT_RE = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9\s./()&+-]{{1,80}}?)\s+"
    rf"(?P<qty>\d{{1,3}})\s*(?P<unit>{_UNIT_TOKENS})?\s+"
    rf"(?:rp\.?\s*)?(?P<total>\d{{1,3}}(?:[.,]\d{{3}})+|\d{{3,}})\s*$",
    re.IGNORECASE,
)

# Continuation line for 2-line split item: "<qty> x <price> [= total]" or "<qty> <price> x <total>"
_ITEM_CONTINUATION_RE = re.compile(
    rf"^(?P<qty>\d{{1,5}})\s*(?P<unit>{_UNIT_TOKENS})?\s+"
    rf"(?:(?:[x×*@]\s*(?:rp\.?\s*)?(?P<price>\d[\d.,]*)"
    rf"(?:\s*(?:[=:]\s*)?(?:rp\.?\s*)?(?P<total>\d[\d.,]*))?)"
    rf"|(?:(?:rp\.?\s*)?(?P<price2>\d[\d.,]*)\s*[x×*@]\s*(?:rp\.?\s*)?(?P<total2>\d[\d.,]*)))\s*$",
    re.IGNORECASE,
)

# Fractional quantity cue (never fabricate whole int — flag ambiguous for owner confirmation)
_ITEM_FRACTIONAL_RE = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{{1,80}}?)\s+"
    rf"(?P<qty>\d+[.,]\d+)\s*(?P<unit>{_UNIT_TOKENS})?\s*"
    rf"[x×*@]\s*(?:rp\.?\s*)?(?P<price>\d[\d.,]*)"
    rf"(?:\s*[=:]?\s*(?:rp\.?\s*)?(?P<total>\d[\d.,]*))?\s*$",
    re.IGNORECASE,
)

# Line item pattern 4 (2-column expense/simple receipt): "<Description>  Rp 50.000"
_ITEM_NAME_TOTAL_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{2,80}?)\s+(?:rp\.?\s*)(?P<total>\d{1,3}(?:[.,]\d{3})+|\d{3,})\s*$",
    re.IGNORECASE,
)

# Line item pattern 5 (price-optional item with explicit unit): "<Product> <qty> <unit> [subtotal]"
_ITEM_QTY_UNIT_OPT_PRICE_RE = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{{1,80}}?)\s+"
    rf"(?P<qty>\d{{1,5}})\s*(?P<unit>{_UNIT_TOKENS})"
    rf"(?:\s+(?:rp\.?\s*)?(?P<total>\d{{1,3}}(?:[.,]\d{{3}})+|\d{{3,}}))?\s*$",
    re.IGNORECASE,
)

# Line item pattern 6 (late fallback plain 2-column without "Rp"): "<Product> <amount>"
_ITEM_NAME_PLAIN_AMOUNT_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9\s./()&+-]{1,80}?)\s+(?P<total>\d{1,3}(?:[.,]\d{3})+|\d{3,})\s*$",
    re.IGNORECASE,
)

_NON_ITEM_META_KEYWORDS = frozenset(
    {
        "cash",
        "tunai",
        "kembali",
        "kembalian",
        "change",
        "edc",
        "debit",
        "credit",
        "visa",
        "mastercard",
        "bca",
        "mandiri",
        "bri",
        "bni",
        "cimb",
        "niaga",
        "gopay",
        "ovo",
        "dana",
        "qris",
        "subtotal",
        "sub total",
        "sub_total",
        "subttl",
        "total sub",
        "total",
        "grand total",
        "net total",
        "tax",
        "ppn",
        "pb1",
        "pb-1",
        "pajak",
        "dpp",
        "service",
        "disc",
        "diskon",
        "discount",
        "rounding",
        "pembulatan",
        "qty",
        "items",
        "item",
        "no:",
        "telp",
        "hp",
        "member",
        "point",
        "card",
        "payment",
        "coupon",
        "voucher",
    }
)


def _is_non_item_name(name: str) -> bool:
    cleaned = name.strip()
    if sum(1 for ch in cleaned if ch.isalpha()) < 2:
        return True
    if _SKIP_LINE_RE.match(cleaned):
        return True
    lower = cleaned.lower()
    tokens = set(re.findall(r"[a-z0-9_:-]+", lower))
    if any(kw in tokens for kw in _NON_ITEM_META_KEYWORDS if " " not in kw):
        return True
    return any(
        kw in lower
        for kw in ("sub total", "total sub", "grand total", "net total", "change due")
    )


def _is_plausible_plain_amount(raw_token: str, val: Decimal | None) -> bool:
    if val is None or val < Decimal("100.00"):
        return False
    stripped = raw_token.strip()
    return not (stripped.isdigit() and len(stripped) == 4 and 1900 <= int(stripped) <= 2099)

# Unreadable / garbled line marker (e.g., "???" or "[buram]" with a product hint)
_UNREADABLE_MARKER_RE = re.compile(r"(\?\?\?|\[buram\]|\[tidak terbaca\]|###|___)", re.IGNORECASE)


def _infer_document_type(full_text: str) -> tuple[OCRDocumentType, bool]:
    """Conservatively infer document type from text cues without guessing when ambiguous."""
    lower = full_text.lower()
    scores: dict[OCRDocumentType, int] = {
        OCRDocumentType.CONSIGNMENT_HANDOVER: 0,
        OCRDocumentType.EXPENSE_RECEIPT: 0,
        OCRDocumentType.SUPPLIER_DOCUMENT: 0,
        OCRDocumentType.PURCHASE_RECEIPT: 0,
    }
    for kw in ("konsinyasi", "titip jual", "penyerahan barang", "serah terima"):
        if kw in lower:
            scores[OCRDocumentType.CONSIGNMENT_HANDOVER] += 2
    for kw in (
        "pengeluaran",
        "operasional",
        "listrik",
        "pln",
        "pdam",
        "bensin",
        "bbm",
        "parkir",
        "ongkir",
        "biaya kirim",
        "sewa",
    ):
        if kw in lower:
            scores[OCRDocumentType.EXPENSE_RECEIPT] += 2
    for kw in ("faktur pemasok", "surat jalan", "nota pemasok", "supplier", "pemasok"):
        if kw in lower:
            scores[OCRDocumentType.SUPPLIER_DOCUMENT] += 1
    for kw in ("nota pembelian", "nota pasar", "struk belanja", "pembelian", "kwitansi"):
        if kw in lower:
            scores[OCRDocumentType.PURCHASE_RECEIPT] += 1

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if ranked[0][1] == 0:
        return OCRDocumentType.UNKNOWN, True
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return OCRDocumentType.UNKNOWN, True
    return ranked[0][0], False


def _regions_from_result(ocr_result: OCRProviderResult) -> list[OCRTextRegion]:
    if ocr_result.regions:
        return ocr_result.regions
    lines = [ln.strip() for ln in ocr_result.raw_text.splitlines() if ln.strip()]
    return [OCRTextRegion(text=ln, confidence=None, line_index=i) for i, ln in enumerate(lines)]


def _evaluate_confidence_status(
    *,
    has_value: bool,
    ocr_confidence: float | None,
    threshold: float,
    is_ambiguous: bool = False,
    ambiguity_note: str | None = None,
) -> tuple[FieldValidationStatus, str | None]:
    if not has_value:
        return (
            FieldValidationStatus.MISSING,
            "Informasi tidak ditemukan pada nota (missing); lengkapi manual bila tersedia.",
        )
    if is_ambiguous:
        return FieldValidationStatus.AMBIGUOUS, ambiguity_note
    if ocr_confidence is not None and ocr_confidence < threshold:
        return (
            FieldValidationStatus.LOW_CONFIDENCE,
            f"OCR confidence rendah ({ocr_confidence:.2f} < {threshold:.2f}); "
            "mohon verifikasi manual.",
        )
    return FieldValidationStatus.VALID, None


class IndonesianReceiptParser:
    """Extracts header fields, line items, and arithmetic checks from raw Indonesian OCR output.

    Strictly honors PRD §12.6 & §16.6:
    - Never fabricates missing dates, quantities, prices, suppliers, or expiry dates.
    - Never auto-rewrites inconsistent document numbers to force arithmetic agreement.
    - Preserves separate OCR confidence vs. deterministic extraction confidence.
    """

    def parse(
        self,
        ocr_result: OCRProviderResult,
        *,
        declared_document_type: OCRDocumentType = OCRDocumentType.UNKNOWN,
    ) -> StructuredReceiptResult:
        regions = _regions_from_result(ocr_result)
        inferred_type, type_ambiguous = _infer_document_type(ocr_result.raw_text)
        effective_type = (
            declared_document_type
            if declared_document_type != OCRDocumentType.UNKNOWN
            else inferred_type
        )
        conf_threshold = PROVISIONAL_OCR_CONFIDENCE_THRESHOLDS.get(
            effective_type,
            0.82,
        )

        # 1. Extract header fields (doc number, date, supplier, grand total)
        doc_number: str | None = None
        doc_num_region: OCRTextRegion | None = None

        date_parsed = parse_indonesian_date("")
        date_region: OCRTextRegion | None = None

        supplier_name: str | None = None
        supplier_region: OCRTextRegion | None = None
        supplier_from_explicit_label: bool = False
        org_header_region: OCRTextRegion | None = None

        grand_total: Decimal | None = None
        grand_total_raw: str | None = None
        grand_total_region: OCRTextRegion | None = None

        discount_amount: Decimal | None = None
        discount_raw: str | None = None
        discount_region: OCRTextRegion | None = None

        tax_amount: Decimal | None = None
        tax_raw: str | None = None
        tax_region: OCRTextRegion | None = None

        additional_fee_amount: Decimal | None = None
        additional_fee_raw: str | None = None
        additional_fee_region: OCRTextRegion | None = None

        store_info_parts: list[str] = []
        receipt_notes: str | None = None

        for idx, reg in enumerate(regions):
            line = reg.text.strip()
            if not line:
                continue

            if doc_number is None:
                m_doc = _DOC_NUMBER_RE.search(line)
                if m_doc:
                    doc_number = m_doc.group(1).strip()
                    doc_num_region = reg

            if date_parsed.parsed_date is None and not _EXPLICIT_EXPIRY_RE.search(line):
                m_date_lbl = _DATE_LABEL_RE.search(line)
                candidate_str = m_date_lbl.group(1) if m_date_lbl else line
                cand_date = parse_indonesian_date(candidate_str)
                if cand_date.parsed_date is not None:
                    date_parsed = cand_date
                    date_region = reg

            m_sup = _SUPPLIER_LABEL_RE.match(line)
            if m_sup and not supplier_from_explicit_label:
                cand_sup = m_sup.group(1).strip()
                if cand_sup and not _UNREADABLE_MARKER_RE.search(cand_sup):
                    if supplier_name is not None and supplier_region is not None:
                        if len(store_info_parts) < 2:
                            store_info_parts.append(supplier_name[:140])
                        org_header_region = supplier_region
                    supplier_name = cand_sup[:200]
                    supplier_region = reg
                    supplier_from_explicit_label = True
            elif (
                supplier_name is None
                and idx <= 2
                and _ORG_HEADER_RE.match(line)
                and not _DATE_LABEL_RE.search(line)
                and not _DOC_NUMBER_RE.search(line)
                and not _UNREADABLE_MARKER_RE.search(line)
            ):
                supplier_name = line[:200]
                supplier_region = reg

            if idx <= 4 and _STORE_INFO_RE.match(line) and len(store_info_parts) < 2:
                store_info_parts.append(line[:140])

            m_disc = _DISCOUNT_RE.match(line)
            if m_disc:
                parsed_disc = parse_indonesian_decimal(m_disc.group(1))
                if parsed_disc is not None:
                    discount_amount = parsed_disc
                    discount_raw = m_disc.group(1)
                    discount_region = reg

            m_tax = _TAX_RE.match(line)
            if m_tax:
                parsed_tax = parse_indonesian_decimal(m_tax.group(1))
                if parsed_tax is not None:
                    tax_amount = parsed_tax
                    tax_raw = m_tax.group(1)
                    tax_region = reg

            m_fee = _FEE_RE.match(line)
            if m_fee:
                parsed_fee = parse_indonesian_decimal(m_fee.group(1))
                if parsed_fee is not None:
                    additional_fee_amount = parsed_fee
                    additional_fee_raw = m_fee.group(1)
                    additional_fee_region = reg

            if receipt_notes is None:
                m_notes = _NOTES_RE.match(line)
                if m_notes:
                    receipt_notes = m_notes.group(1).strip()[:500] or None

            m_total = _GRAND_TOTAL_RE.search(line)
            if m_total:
                parsed_tot = parse_indonesian_decimal(m_total.group(1))
                if parsed_tot is not None:
                    # Prefer later / explicit Grand Total line over earlier subtotal
                    grand_total = parsed_tot
                    grand_total_raw = m_total.group(1)
                    grand_total_region = reg
            else:
                m_lead_tot = _LEADING_GRAND_TOTAL_RE.search(line)
                if m_lead_tot:
                    parsed_tot = parse_indonesian_decimal(m_lead_tot.group(1))
                    if parsed_tot is not None:
                        grand_total = parsed_tot
                        grand_total_raw = m_lead_tot.group(1)
                        grand_total_region = reg
                elif _TOTAL_LABEL_ONLY_RE.match(line) and idx + 1 < len(regions):
                    next_line = regions[idx + 1].text.strip()
                    m_next_amt = _STANDALONE_AMOUNT_RE.match(next_line)
                    if m_next_amt:
                        parsed_tot = parse_indonesian_decimal(m_next_amt.group(1))
                        if parsed_tot is not None:
                            grand_total = parsed_tot
                            grand_total_raw = m_next_amt.group(1)
                            grand_total_region = regions[idx + 1]

        store_info = " | ".join(store_info_parts)[:300] if store_info_parts else None

        def _region_granularity(reg: OCRTextRegion) -> ConfidenceGranularity:
            if reg.confidence is None:
                return ConfidenceGranularity.NONE
            try:
                g = ConfidenceGranularity(reg.confidence_granularity)
                return g if g != ConfidenceGranularity.NONE else ConfidenceGranularity.LINE
            except ValueError:
                return ConfidenceGranularity.LINE

        # 2. Extract multi-item lines (including 2-line split name + qty/price continuations)
        items: list[ExtractedLineItemDTO] = []
        line_counter = 0
        consumed_indices: set[int] = set()
        header_region_ids = {
            id(r)
            for r in (
                doc_num_region,
                date_region,
                supplier_region,
                org_header_region,
                grand_total_region,
                discount_region,
                tax_region,
                additional_fee_region,
            )
            if r is not None
        }
        for idx, reg in enumerate(regions):
            if idx in consumed_indices:
                continue
            line = reg.text.strip()
            if not line:
                continue
            if id(reg) in header_region_ids:
                continue
            if _SKIP_LINE_RE.match(line):
                continue

            # Explicit unreadable line hint -> preserve for manual fill instead of dropping!
            if _UNREADABLE_MARKER_RE.search(line):
                line_counter += 1
                clean_hint = _UNREADABLE_MARKER_RE.sub("", line).strip(" -:|")
                items.append(
                    ExtractedLineItemDTO(
                        line_number=line_counter,
                        raw_line_text=line,
                        product_name=clean_hint or None,
                        quantity=None,
                        unit_price=None,
                        line_total=None,
                        ocr_confidence=reg.confidence,
                        confidence_granularity=_region_granularity(reg),
                        extraction_confidence=0.25,
                        bounding_box=reg.bounding_box,
                        arithmetic_consistent=None,
                        validation_status=FieldValidationStatus.UNREADABLE,
                        validation_note=(
                            "Baris item mengandung bagian tidak terbaca; lengkapi manual."
                        ),
                    )
                )
                continue

            matched_line = self._parse_line_item(line, reg, conf_threshold)
            if (
                matched_line is None
                and idx + 1 < len(regions)
                and (idx + 1) not in consumed_indices
                and id(regions[idx + 1]) not in header_region_ids
                and not _is_non_item_name(line)
            ):
                next_reg = regions[idx + 1]
                next_line = next_reg.text.strip()
                m_cont = _ITEM_CONTINUATION_RE.match(next_line)
                if m_cont:
                    c_qty = int(m_cont.group("qty"))
                    c_unit = _normalize_unit(m_cont.group("unit"))
                    c_price_raw = m_cont.group("price") or m_cont.group("price2")
                    c_total_raw = m_cont.group("total") or m_cont.group("total2")
                    c_price = parse_indonesian_decimal(c_price_raw) if c_price_raw else None
                    c_total = parse_indonesian_decimal(c_total_raw) if c_total_raw else None
                    if c_qty > 0 and c_price is not None:
                        confs = [c for c in (reg.confidence, next_reg.confidence) if c is not None]
                        comb_conf = (sum(confs) / len(confs)) if confs else None
                        v_status, v_note = _evaluate_confidence_status(
                            has_value=True,
                            ocr_confidence=comb_conf,
                            threshold=conf_threshold,
                        )
                        matched_line = ExtractedLineItemDTO(
                            line_number=0,
                            raw_line_text=f"{line} | {next_line}",
                            product_name=line.strip(" -:|."),
                            quantity=c_qty,
                            unit=c_unit,
                            unit_price=c_price,
                            line_total=c_total,
                            ocr_confidence=comb_conf,
                            confidence_granularity=_region_granularity(reg),
                            extraction_confidence=0.86,
                            bounding_box=reg.bounding_box,
                            validation_status=v_status,
                            validation_note=v_note,
                        )
                        consumed_indices.add(idx + 1)

            if matched_line is not None:
                line_counter += 1
                matched_line.line_number = line_counter
                if matched_line.confidence_granularity == ConfidenceGranularity.NONE:
                    matched_line.confidence_granularity = _region_granularity(reg)
                items.append(matched_line)

        # 3. Arithmetic validation (NEVER auto-modifies extracted values!)
        arithmetic_warnings: list[str] = []
        line_totals_sum = Decimal("0.00")
        has_any_line_total = False

        for item in items:
            if (
                item.quantity is not None
                and item.unit_price is not None
                and item.line_total is not None
            ):
                expected = (Decimal(item.quantity) * item.unit_price).quantize(Decimal("0.01"))
                if expected != item.line_total:
                    item.arithmetic_consistent = False
                    item.validation_status = FieldValidationStatus.MISMATCH
                    warn = (
                        f"Baris #{item.line_number} ('{item.product_name}'): "
                        f"{item.quantity} × {item.unit_price} = {expected}, "
                        f"berbeda dengan subtotal nota ({item.line_total})."
                    )
                    item.validation_note = warn
                    arithmetic_warnings.append(warn)
                else:
                    item.arithmetic_consistent = True
            if item.line_total is not None:
                line_totals_sum += item.line_total
                has_any_line_total = True

        computed_items_sum = (
            line_totals_sum.quantize(Decimal("0.01")) if has_any_line_total else None
        )
        expected_net_total: Decimal | None = None
        if computed_items_sum is not None:
            expected_net_total = (
                computed_items_sum
                - (discount_amount or Decimal("0.00"))
                + (tax_amount or Decimal("0.00"))
                + (additional_fee_amount or Decimal("0.00"))
            ).quantize(Decimal("0.01"))

        arithmetic_valid: bool | None = None
        if grand_total is not None and expected_net_total is not None:
            if expected_net_total != grand_total:
                arithmetic_valid = False
                if discount_amount or tax_amount or additional_fee_amount:
                    arithmetic_warnings.append(
                        f"Perhitungan bersih item ({expected_net_total}) tidak sama dengan "
                        f"Grand Total pada nota ({grand_total}). Periksa sebelum menyetujui."
                    )
                else:
                    arithmetic_warnings.append(
                        f"Jumlah subtotal seluruh baris ({computed_items_sum}) tidak sama dengan "
                        f"Grand Total pada nota ({grand_total}). Periksa sebelum menyetujui."
                    )
            else:
                arithmetic_valid = len(arithmetic_warnings) == 0
        elif arithmetic_warnings:
            arithmetic_valid = False
        elif items and all(i.arithmetic_consistent is True for i in items):
            arithmetic_valid = True

        # 4. Assemble per-field metadata separating raw OCR, normalized values & statuses
        fields: list[ExtractedFieldDTO] = []

        date_status, date_note = _evaluate_confidence_status(
            has_value=(date_parsed.parsed_date is not None),
            ocr_confidence=date_region.confidence if date_region else None,
            threshold=conf_threshold,
            is_ambiguous=date_parsed.is_ambiguous,
            ambiguity_note=date_parsed.note,
        )

        def _gran(reg: OCRTextRegion | None) -> ConfidenceGranularity:
            if reg is None or reg.confidence is None:
                return ConfidenceGranularity.NONE
            try:
                g = ConfidenceGranularity(reg.confidence_granularity)
                return g if g != ConfidenceGranularity.NONE else ConfidenceGranularity.LINE
            except ValueError:
                return ConfidenceGranularity.LINE

        fields.append(
            ExtractedFieldDTO(
                field_name="transaction_date",
                extracted_value=date_parsed.raw_match,
                normalized_value=(
                    date_parsed.parsed_date.isoformat() if date_parsed.parsed_date else None
                ),
                ocr_confidence=date_region.confidence if date_region else None,
                confidence_granularity=_gran(date_region),
                extraction_confidence=(
                    0.95
                    if date_parsed.parsed_date and not date_parsed.is_ambiguous
                    else (0.60 if date_parsed.is_ambiguous else 0.0)
                ),
                source_text=date_region.text if date_region else None,
                bounding_box=date_region.bounding_box if date_region else None,
                validation_status=date_status,
                validation_note=date_note,
            )
        )

        sup_status, sup_note = _evaluate_confidence_status(
            has_value=(supplier_name is not None),
            ocr_confidence=supplier_region.confidence if supplier_region else None,
            threshold=conf_threshold,
        )
        fields.append(
            ExtractedFieldDTO(
                field_name="supplier_name",
                extracted_value=supplier_name,
                normalized_value=supplier_name.lower() if supplier_name else None,
                ocr_confidence=supplier_region.confidence if supplier_region else None,
                confidence_granularity=_gran(supplier_region),
                extraction_confidence=0.85 if supplier_name else 0.0,
                source_text=supplier_region.text if supplier_region else None,
                bounding_box=supplier_region.bounding_box if supplier_region else None,
                validation_status=sup_status,
                validation_note=sup_note,
            )
        )

        doc_num_status, doc_num_note = _evaluate_confidence_status(
            has_value=(doc_number is not None),
            ocr_confidence=doc_num_region.confidence if doc_num_region else None,
            threshold=conf_threshold,
        )
        fields.append(
            ExtractedFieldDTO(
                field_name="document_number",
                extracted_value=doc_number,
                normalized_value=doc_number.upper() if doc_number else None,
                ocr_confidence=doc_num_region.confidence if doc_num_region else None,
                confidence_granularity=_gran(doc_num_region),
                extraction_confidence=0.90 if doc_number else 0.0,
                source_text=doc_num_region.text if doc_num_region else None,
                bounding_box=doc_num_region.bounding_box if doc_num_region else None,
                validation_status=doc_num_status,
                validation_note=doc_num_note,
            )
        )

        gt_status, gt_note = _evaluate_confidence_status(
            has_value=(grand_total is not None),
            ocr_confidence=grand_total_region.confidence if grand_total_region else None,
            threshold=conf_threshold,
        )
        if arithmetic_valid is False and grand_total is not None:
            gt_status = FieldValidationStatus.MISMATCH
            gt_note = arithmetic_warnings[-1]
        fields.append(
            ExtractedFieldDTO(
                field_name="grand_total",
                extracted_value=grand_total_raw,
                normalized_value=f"{grand_total:.2f}" if grand_total is not None else None,
                ocr_confidence=grand_total_region.confidence if grand_total_region else None,
                confidence_granularity=_gran(grand_total_region),
                extraction_confidence=0.92 if grand_total is not None else 0.0,
                source_text=grand_total_region.text if grand_total_region else None,
                bounding_box=grand_total_region.bounding_box if grand_total_region else None,
                validation_status=gt_status,
                validation_note=gt_note,
            )
        )

        for opt_name, opt_val, opt_raw, opt_reg in (
            ("discount_amount", discount_amount, discount_raw, discount_region),
            ("tax_amount", tax_amount, tax_raw, tax_region),
            (
                "additional_fee_amount",
                additional_fee_amount,
                additional_fee_raw,
                additional_fee_region,
            ),
        ):
            if opt_val is not None:
                opt_status, opt_note = _evaluate_confidence_status(
                    has_value=True,
                    ocr_confidence=opt_reg.confidence if opt_reg else None,
                    threshold=conf_threshold,
                )
                fields.append(
                    ExtractedFieldDTO(
                        field_name=opt_name,
                        extracted_value=opt_raw,
                        normalized_value=f"{opt_val:.2f}",
                        ocr_confidence=opt_reg.confidence if opt_reg else None,
                        extraction_confidence=0.88,
                        source_text=opt_reg.text if opt_reg else None,
                        bounding_box=opt_reg.bounding_box if opt_reg else None,
                        validation_status=opt_status,
                        validation_note=opt_note,
                    )
                )

        needs_review_reasons: list[str] = []
        if effective_type == OCRDocumentType.UNKNOWN:
            needs_review_reasons.append(
                "Jenis dokumen belum pasti; pilih jenis nota secara manual saat verifikasi."
            )
        if not items:
            needs_review_reasons.append(
                "Tidak ada baris item yang berhasil diekstrak secara otomatis; isi item manual."
            )
        for f in fields:
            if f.validation_status in {
                FieldValidationStatus.LOW_CONFIDENCE,
                FieldValidationStatus.UNREADABLE,
                FieldValidationStatus.MISSING,
                FieldValidationStatus.AMBIGUOUS,
                FieldValidationStatus.MISMATCH,
            }:
                needs_review_reasons.append(
                    f"Field '{f.field_name}' memerlukan pemeriksaan ({f.validation_status.value})."
                )
        for item in items:
            if item.validation_status != FieldValidationStatus.VALID:
                needs_review_reasons.append(
                    f"Item baris #{item.line_number} memerlukan pemeriksaan "
                    f"({item.validation_status.value})."
                )
        needs_review_reasons.extend(arithmetic_warnings)

        try:
            res_gran = ConfidenceGranularity(ocr_result.confidence_granularity)
        except ValueError:
            res_gran = ConfidenceGranularity.NONE
        if res_gran == ConfidenceGranularity.NONE and (
            ocr_result.overall_confidence is not None
            or any(r.confidence is not None for r in regions)
        ):
            res_gran = ConfidenceGranularity.LINE
        has_any_conf = bool(
            ocr_result.confidence_available
            or ocr_result.overall_confidence is not None
            or any(r.confidence is not None for r in regions)
        )

        return StructuredReceiptResult(
            inferred_document_type=inferred_type,
            document_type_ambiguous=type_ambiguous,
            transaction_date=date_parsed.parsed_date,
            date_ambiguous=date_parsed.is_ambiguous,
            date_candidates=list(date_parsed.candidate_dates),
            document_number=doc_number,
            supplier_name=supplier_name,
            store_info=store_info,
            receipt_notes=receipt_notes,
            discount_amount=discount_amount,
            tax_amount=tax_amount,
            additional_fee_amount=additional_fee_amount,
            grand_total=grand_total,
            computed_items_sum=computed_items_sum,
            expected_net_total=expected_net_total,
            arithmetic_valid=arithmetic_valid,
            arithmetic_warnings=arithmetic_warnings,
            fields=fields,
            items=items,
            needs_review_reasons=list(dict.fromkeys(needs_review_reasons)),
            confidence_granularity=res_gran,
            confidence_available=has_any_conf,
            thresholds_calibrated=False,
        )

    @staticmethod
    def _parse_line_item(
        line: str,
        region: OCRTextRegion,
        conf_threshold: float,
    ) -> ExtractedLineItemDTO | None:
        # Extract explicit expiry tag ONLY if explicitly labeled on line (never invent from tx date)
        explicit_expiry: date | None = None
        expiry_source: str = "none"
        cleaned_line = line
        m_exp_tag = _EXPLICIT_EXPIRY_RE.search(line)
        if m_exp_tag:
            parsed_exp = parse_indonesian_date(m_exp_tag.group(1))
            if parsed_exp.parsed_date is not None and not parsed_exp.is_ambiguous:
                explicit_expiry = parsed_exp.parsed_date
                expiry_source = "ocr_explicit"
            cleaned_line = (line[: m_exp_tag.start()] + " " + line[m_exp_tag.end() :]).strip(
                " -|/;"
            )
            cleaned_line = re.sub(r"\s{2,}", " ", cleaned_line)

        for pattern, ext_conf in (
            (_ITEM_MULT_RE, 0.92),
            (_ITEM_TABULAR_RE, 0.88),
            (_ITEM_LEADING_QTY_RE, 0.85),
        ):
            m = pattern.match(cleaned_line)
            if not m:
                continue
            name = m.group("name").strip(" -:|.")
            qty = int(m.group("qty"))
            unit = _normalize_unit(m.group("unit") if "unit" in m.groupdict() else None)
            price = parse_indonesian_decimal(m.group("price"))
            total_raw = m.group("total") if "total" in m.groupdict() else None
            line_total = parse_indonesian_decimal(total_raw) if total_raw else None
            sep = m.group("sep") if "sep" in m.groupdict() else None
            if qty <= 0 or not name or _is_non_item_name(name):
                continue

            # When leading-qty 2-column format has NO explicit separator and NO separate subtotal:
            # - qty == 1 -> price & subtotal are identical
            # - qty > 1 -> treat single nominal as line_total (do not fabricate/multiply unit_price)
            if pattern is _ITEM_LEADING_QTY_RE and line_total is None and sep is None:
                if qty == 1 and price is not None:
                    line_total = price
                    status, note = _evaluate_confidence_status(
                        has_value=True,
                        ocr_confidence=region.confidence,
                        threshold=conf_threshold,
                    )
                else:
                    line_total = price
                    price = None
                    status = FieldValidationStatus.AMBIGUOUS
                    note = (
                        "Nominal tunggal dengan kuantitas > 1 tanpa pemisah harga satuan; "
                        "pastikan harga satuan dan subtotal saat verifikasi."
                    )
                    ext_conf = 0.72
            else:
                status, note = _evaluate_confidence_status(
                    has_value=(price is not None),
                    ocr_confidence=region.confidence,
                    threshold=conf_threshold,
                )
            return ExtractedLineItemDTO(
                line_number=0,
                raw_line_text=line,
                product_name=name,
                quantity=qty,
                unit=unit,
                unit_price=price,
                line_total=line_total,
                explicit_expiry_date=explicit_expiry,
                expiry_source="ocr_explicit" if expiry_source == "ocr_explicit" else "none",
                ocr_confidence=region.confidence,
                extraction_confidence=ext_conf,
                bounding_box=region.bounding_box,
                validation_status=status,
                validation_note=note,
            )

        # Fallback for "<Product> <qty> [unit] <amount>" (single nominal amount)
        m_nqa = _ITEM_NAME_QTY_AMOUNT_RE.match(cleaned_line)
        if m_nqa:
            name = m_nqa.group("name").strip(" -:|.")
            qty = int(m_nqa.group("qty"))
            unit = _normalize_unit(m_nqa.group("unit"))
            total_raw = m_nqa.group("total")
            line_total = parse_indonesian_decimal(total_raw)
            if (
                0 < qty <= 500
                and not _is_non_item_name(name)
                and _is_plausible_plain_amount(total_raw, line_total)
            ):
                if qty == 1:
                    v_status, v_note = _evaluate_confidence_status(
                        has_value=True,
                        ocr_confidence=region.confidence,
                        threshold=conf_threshold,
                    )
                    u_price = line_total
                    ext_conf = 0.80
                else:
                    v_status = FieldValidationStatus.AMBIGUOUS
                    v_note = (
                        "Hanya satu nominal harga terdeteksi dengan kuantitas > 1; "
                        "pastikan harga satuan dan subtotal saat verifikasi."
                    )
                    u_price = None
                    ext_conf = 0.72
                return ExtractedLineItemDTO(
                    line_number=0,
                    raw_line_text=line,
                    product_name=name,
                    quantity=qty,
                    unit=unit,
                    unit_price=u_price,
                    line_total=line_total,
                    explicit_expiry_date=explicit_expiry,
                    expiry_source="ocr_explicit" if expiry_source == "ocr_explicit" else "none",
                    ocr_confidence=region.confidence,
                    extraction_confidence=ext_conf,
                    bounding_box=region.bounding_box,
                    validation_status=v_status,
                    validation_note=v_note,
                )

        # Preserve fractional quantity items transparently for human conversion (no silent drop)
        m_frac = _ITEM_FRACTIONAL_RE.match(cleaned_line)
        if m_frac:
            name = m_frac.group("name").strip(" -:|.")
            unit = _normalize_unit(m_frac.group("unit"))
            price = parse_indonesian_decimal(m_frac.group("price"))
            total_raw = m_frac.group("total") if "total" in m_frac.groupdict() else None
            line_total = parse_indonesian_decimal(total_raw) if total_raw else None
            if name:
                return ExtractedLineItemDTO(
                    line_number=0,
                    raw_line_text=line,
                    product_name=name,
                    quantity=None,
                    unit=unit,
                    unit_price=price,
                    line_total=line_total,
                    explicit_expiry_date=explicit_expiry,
                    expiry_source="ocr_explicit" if expiry_source == "ocr_explicit" else "none",
                    ocr_confidence=region.confidence,
                    extraction_confidence=0.65,
                    bounding_box=region.bounding_box,
                    validation_status=FieldValidationStatus.AMBIGUOUS,
                    validation_note=(
                        f"Kuantitas pecahan ({m_frac.group('qty')}) terdeteksi; konversi ke "
                        "satuan bulat terkecil atau lengkapi jumlah secara manual."
                    ),
                )

        # Fallback for 2-column expense lines ("Biaya Listrik Toko  Rp 150.000")
        m_exp = _ITEM_NAME_TOTAL_RE.match(cleaned_line)
        if m_exp:
            name = m_exp.group("name").strip(" -:|.")
            total_val = parse_indonesian_decimal(m_exp.group("total"))
            if name and total_val is not None:
                status, note = _evaluate_confidence_status(
                    has_value=True,
                    ocr_confidence=region.confidence,
                    threshold=conf_threshold,
                )
                return ExtractedLineItemDTO(
                    line_number=0,
                    raw_line_text=line,
                    product_name=name,
                    quantity=1,
                    unit="pcs",
                    unit_price=total_val,
                    line_total=total_val,
                    explicit_expiry_date=explicit_expiry,
                    expiry_source="ocr_explicit" if expiry_source == "ocr_explicit" else "none",
                    ocr_confidence=region.confidence,
                    extraction_confidence=0.78,
                    bounding_box=region.bounding_box,
                    validation_status=status,
                    validation_note=note,
                )

        # Fallback for price-optional / single-price lines with unit ("Telur Ayam 30 butir")
        m_unit_opt = _ITEM_QTY_UNIT_OPT_PRICE_RE.match(cleaned_line)
        if m_unit_opt:
            name = m_unit_opt.group("name").strip(" -:|.")
            qty = int(m_unit_opt.group("qty"))
            unit = _normalize_unit(m_unit_opt.group("unit"))
            total_raw = m_unit_opt.group("total")
            line_total = parse_indonesian_decimal(total_raw) if total_raw else None
            if qty > 0 and name:
                if line_total is None:
                    v_status = FieldValidationStatus.LOW_CONFIDENCE
                    v_note = (
                        "Harga satuan dan subtotal tidak tercantum pada nota; "
                        "opsional atau isi manual."
                    )
                    ext_conf = 0.70
                else:
                    v_status = FieldValidationStatus.AMBIGUOUS
                    v_note = (
                        "Hanya satu nominal harga terdeteksi; pastikan harga satuan dan "
                        "subtotal saat verifikasi."
                    )
                    ext_conf = 0.72
                return ExtractedLineItemDTO(
                    line_number=0,
                    raw_line_text=line,
                    product_name=name,
                    quantity=qty,
                    unit=unit,
                    unit_price=None,
                    line_total=line_total,
                    explicit_expiry_date=explicit_expiry,
                    expiry_source="ocr_explicit" if expiry_source == "ocr_explicit" else "none",
                    ocr_confidence=region.confidence,
                    extraction_confidence=ext_conf,
                    bounding_box=region.bounding_box,
                    validation_status=v_status,
                    validation_note=v_note,
                )

        # Late fallback for 2-column plain lines without "Rp" ("J.STB PROMO 17500")
        m_plain = _ITEM_NAME_PLAIN_AMOUNT_RE.match(cleaned_line)
        if m_plain:
            name = m_plain.group("name").strip(" -:|.")
            total_raw = m_plain.group("total")
            line_total = parse_indonesian_decimal(total_raw)
            if not _is_non_item_name(name) and _is_plausible_plain_amount(total_raw, line_total):
                return ExtractedLineItemDTO(
                    line_number=0,
                    raw_line_text=line,
                    product_name=name,
                    quantity=None,
                    unit=None,
                    unit_price=None,
                    line_total=line_total,
                    explicit_expiry_date=explicit_expiry,
                    expiry_source="ocr_explicit" if expiry_source == "ocr_explicit" else "none",
                    ocr_confidence=region.confidence,
                    extraction_confidence=0.68,
                    bounding_box=region.bounding_box,
                    validation_status=FieldValidationStatus.AMBIGUOUS,
                    validation_note=(
                        "Format 2 kolom tanpa kuantitas/harga satuan; "
                        "verifikasi jumlah & harga satuan."
                    ),
                )
        return None
