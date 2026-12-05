"""Deterministic Indonesian Receipt Understanding, Parsing & Arithmetic Validation (10.5)."""

import re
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
from app.modules.ocr.enums import FieldValidationStatus, OCRDocumentType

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
    r"(?:grand\s*total|total\s*(?:bayar|pembelian|harga|tagihan|keseluruhan|akhir|biaya|nota)"
    r"|jumlah\s*total|^total)\s*[:=-]?\s*(?:rp\.?|idr)?\s*([0-9][0-9.,]*[0-9]|[0-9])",
    re.IGNORECASE,
)
_SKIP_LINE_RE = re.compile(
    r"^(?:[-=_*]{3,}|(?:nama\s*)?(?:produk|barang|item|uraian)\b.*\b(?:qty|jml|jumlah|harga|subtotal)"
    r"|terima\s+kasih|cash|tunai|kembali|kembalian|ppn|pajak|diskon|subtotal|sub\s*total|grand\s*total"
    r"|total\b|alamat\b|telp\b|hp\b|wa\b|nota\b|faktur\b|invoice\b|tanggal\b|tgl\b|kasir\b|admin\b)",
    re.IGNORECASE,
)

# Line item pattern 1: "<Product>  <qty> [unit]  x|@  <unit_price>  [=]  <line_total>"
_ITEM_MULT_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{1,80}?)\s+"
    r"(?P<qty>\d{1,5})\s*(?:pcs|kotak|box|dus|kardus|bungkus|bks|besek|toples|kaleng|kantong|pack|pak|kg|gr|buah|bh|botol|btl|lusin|porsi)?\s*"
    r"[x×*@]\s*(?:rp\.?\s*)?(?P<price>\d[\d.,]*)"
    r"(?:\s*[=:]?\s*(?:rp\.?\s*)?(?P<total>\d[\d.,]*))?\s*$",
    re.IGNORECASE,
)

# Line item pattern 2 (tabular 4 columns): "<Product>  <qty> [unit]  <unit_price>  <line_total>"
_ITEM_TABULAR_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{1,80}?)\s+"
    r"(?P<qty>\d{1,5})\s*(?:pcs|kotak|box|dus|kardus|bungkus|bks|besek|toples|kaleng|kantong|pack|pak|kg|gr|buah|bh|botol|btl|lusin|porsi)?\s+"
    r"(?:rp\.?\s*)?(?P<price>\d{1,3}(?:[.,]\d{3})+|\d{3,})\s+"
    r"(?:rp\.?\s*)?(?P<total>\d{1,3}(?:[.,]\d{3})+|\d{3,})\s*$",
    re.IGNORECASE,
)

# Line item pattern 3 (leading qty): "<qty> [unit] <Product> @<price> [=] <total>"
_ITEM_LEADING_QTY_RE = re.compile(
    r"^(?P<qty>\d{1,5})\s*(?:pcs|kotak|box|dus|kardus|bungkus|bks|besek|toples|kaleng|kantong|pack|pak|buah|bh|kg|gr|botol|btl|lusin|porsi)?\s+"
    r"(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{1,80}?)\s+"
    r"(?:[@x×*])?\s*(?:rp\.?\s*)?(?P<price>\d{1,3}(?:[.,]\d{3})+|\d{3,})"
    r"(?:\s*[=:]?\s*(?:rp\.?\s*)?(?P<total>\d{1,3}(?:[.,]\d{3})+|\d{3,}))?\s*$",
    re.IGNORECASE,
)

# Line item pattern 4 (2-column expense/simple receipt): "<Description>  Rp 50.000"
_ITEM_NAME_TOTAL_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9\s./()-]{2,80}?)\s+(?:rp\.?\s*)(?P<total>\d{1,3}(?:[.,]\d{3})+|\d{3,})\s*$",
    re.IGNORECASE,
)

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
            FieldValidationStatus.UNREADABLE,
            "Nilai tidak ditemukan atau tidak terbaca pada nota; silakan isi manual.",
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

        grand_total: Decimal | None = None
        grand_total_raw: str | None = None
        grand_total_region: OCRTextRegion | None = None

        for idx, reg in enumerate(regions):
            line = reg.text.strip()
            if not line:
                continue

            if doc_number is None:
                m_doc = _DOC_NUMBER_RE.search(line)
                if m_doc:
                    doc_number = m_doc.group(1).strip()
                    doc_num_region = reg

            if date_parsed.parsed_date is None:
                m_date_lbl = _DATE_LABEL_RE.search(line)
                candidate_str = m_date_lbl.group(1) if m_date_lbl else line
                cand_date = parse_indonesian_date(candidate_str)
                if cand_date.parsed_date is not None:
                    date_parsed = cand_date
                    date_region = reg

            if supplier_name is None:
                m_sup = _SUPPLIER_LABEL_RE.match(line)
                if m_sup:
                    cand_sup = m_sup.group(1).strip()
                    if cand_sup and not _UNREADABLE_MARKER_RE.search(cand_sup):
                        supplier_name = cand_sup[:200]
                        supplier_region = reg
                elif (
                    idx <= 2
                    and _ORG_HEADER_RE.match(line)
                    and not _DATE_LABEL_RE.search(line)
                    and not _DOC_NUMBER_RE.search(line)
                    and not _UNREADABLE_MARKER_RE.search(line)
                ):
                    supplier_name = line[:200]
                    supplier_region = reg

            m_total = _GRAND_TOTAL_RE.search(line)
            if m_total:
                parsed_tot = parse_indonesian_decimal(m_total.group(1))
                if parsed_tot is not None:
                    # Prefer later / explicit Grand Total line over earlier subtotal
                    grand_total = parsed_tot
                    grand_total_raw = m_total.group(1)
                    grand_total_region = reg

        # 2. Extract multi-item lines
        items: list[ExtractedLineItemDTO] = []
        line_counter = 0
        for reg in regions:
            line = reg.text.strip()
            if not line:
                continue
            if (
                reg is doc_num_region
                or reg is date_region
                or reg is supplier_region
                or reg is grand_total_region
            ):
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
            if matched_line is not None:
                line_counter += 1
                matched_line.line_number = line_counter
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
        arithmetic_valid: bool | None = None
        if grand_total is not None and computed_items_sum is not None:
            if computed_items_sum != grand_total:
                arithmetic_valid = False
                arithmetic_warnings.append(
                    f"Jumlah subtotal seluruh baris ({computed_items_sum}) tidak sama dengan "
                    f"Grand Total pada nota ({grand_total}). Periksa kembali sebelum menyetujui."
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
        fields.append(
            ExtractedFieldDTO(
                field_name="transaction_date",
                extracted_value=date_parsed.raw_match,
                normalized_value=(
                    date_parsed.parsed_date.isoformat() if date_parsed.parsed_date else None
                ),
                ocr_confidence=date_region.confidence if date_region else None,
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
                extraction_confidence=0.92 if grand_total is not None else 0.0,
                source_text=grand_total_region.text if grand_total_region else None,
                bounding_box=grand_total_region.bounding_box if grand_total_region else None,
                validation_status=gt_status,
                validation_note=gt_note,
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

        return StructuredReceiptResult(
            inferred_document_type=inferred_type,
            document_type_ambiguous=type_ambiguous,
            transaction_date=date_parsed.parsed_date,
            date_ambiguous=date_parsed.is_ambiguous,
            date_candidates=list(date_parsed.candidate_dates),
            document_number=doc_number,
            supplier_name=supplier_name,
            grand_total=grand_total,
            computed_items_sum=computed_items_sum,
            arithmetic_valid=arithmetic_valid,
            arithmetic_warnings=arithmetic_warnings,
            fields=fields,
            items=items,
            needs_review_reasons=list(dict.fromkeys(needs_review_reasons)),
            thresholds_calibrated=False,
        )

    @staticmethod
    def _parse_line_item(
        line: str,
        region: OCRTextRegion,
        conf_threshold: float,
    ) -> ExtractedLineItemDTO | None:
        for pattern, ext_conf in (
            (_ITEM_MULT_RE, 0.92),
            (_ITEM_TABULAR_RE, 0.88),
            (_ITEM_LEADING_QTY_RE, 0.85),
        ):
            m = pattern.match(line)
            if not m:
                continue
            name = m.group("name").strip(" -:|.")
            qty = int(m.group("qty"))
            price = parse_indonesian_decimal(m.group("price"))
            total_raw = m.group("total") if "total" in m.groupdict() else None
            line_total = parse_indonesian_decimal(total_raw) if total_raw else None
            if qty <= 0 or not name:
                continue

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
                unit_price=price,
                line_total=line_total,
                ocr_confidence=region.confidence,
                extraction_confidence=ext_conf,
                bounding_box=region.bounding_box,
                validation_status=status,
                validation_note=note,
            )

        # Fallback for 2-column expense lines ("Biaya Listrik Toko  Rp 150.000")
        m_exp = _ITEM_NAME_TOTAL_RE.match(line)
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
                    unit_price=total_val,
                    line_total=total_val,
                    ocr_confidence=region.confidence,
                    extraction_confidence=0.78,
                    bounding_box=region.bounding_box,
                    validation_status=status,
                    validation_note=note,
                )
        return None
