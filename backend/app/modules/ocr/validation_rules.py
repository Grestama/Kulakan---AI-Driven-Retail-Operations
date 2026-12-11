"""Phase 12 Section F — Deterministic Rule-Based Receipt Validation Engine.

Strictly obeys Kulakan Core Principles:
  1. AI Reads (OCR extracts raw text & candidate fields).
  2. Rules Calculate (deterministic business & arithmetic rules flag anomalies with clear reasons).
  3. Owner Approves (owner inspects, corrects, and approves before inventory/purchase writes).

NEVER uses uncalibrated model confidence scores as the primary trigger for doubtful status.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field

from app.db.models.ocr_document import OCRDocument, OCRDuplicateMatch, OCRExtraction
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.units import normalize_unit, resolve_exact_conversion_factor
from app.modules.ocr.enums import DuplicateMatchReviewStatus


class DeterministicReceiptStatus(StrEnum):
    VALID = "valid"
    NEEDS_REVIEW = "needs_review"
    MISSING_INFORMATION = "missing_information"
    POTENTIAL_DUPLICATE = "potential_duplicate"


class DeterministicValidationIssue(BaseModel):
    rule_code: str
    status: DeterministicReceiptStatus
    severity: str  # "warning" | "blocking" | "info"
    field_path: str
    line_number: int | None = None
    explanation: str


class DeterministicReceiptValidationResponse(BaseModel):
    document_id: str
    overall_status: DeterministicReceiptStatus
    can_approve_to_inventory: bool
    issue_count: int
    blocking_count: int
    issues: list[DeterministicValidationIssue] = Field(default_factory=list)
    rule_engine_note: str = (
        "Validasi dijalankan dengan aturan deterministik (aritmetika, kelengkapan kolom, "
        "pemetaan katalog, kompatibilitas satuan, tanggal, dan pemeriksaan duplikat) tanpa "
        "mengandalkan angka confidence AI yang belum terkalibrasi."
    )


def evaluate_deterministic_receipt_validation(
    document: OCRDocument,
    extraction: OCRExtraction,
    duplicates: list[OCRDuplicateMatch],
    *,
    product_base_units: dict[str, str] | None = None,
    today: date | None = None,
) -> DeterministicReceiptValidationResponse:
    """Evaluate all Phase 12F deterministic validation rules on a receipt extraction."""
    from app.modules.ocr.serializers import (
        compute_active_items_sum,
        compute_expected_net_total,
        effective_header_charges,
        effective_header_values,
        line_effective_line_total,
        line_effective_product_name,
        line_effective_quantity,
        line_effective_unit,
        line_effective_unit_price,
    )

    ref_today = today or datetime.now(UTC).date()
    issues: list[DeterministicValidationIssue] = []

    eff_doc_num, eff_tx_date, eff_supplier, eff_total = effective_header_values(extraction)
    eff_disc, eff_tax, eff_fee, _store_info, _notes = effective_header_charges(extraction)
    active_items = [it for it in extraction.line_items if not it.is_deleted_by_user]

    # Rule 7: Potential duplicate (similarity is NOT proof — requires owner decision)
    pending_dups = [
        d for d in duplicates if d.review_status == DuplicateMatchReviewStatus.SUSPECTED.value
    ]
    if pending_dups:
        issues.append(
            DeterministicValidationIssue(
                rule_code="POTENTIAL_DUPLICATE_RECEIPT",
                status=DeterministicReceiptStatus.POTENTIAL_DUPLICATE,
                severity="blocking",
                field_path="document.duplicate_status",
                explanation=(
                    f"Nota memiliki kemiripan dengan {len(pending_dups)} nota sebelumnya. "
                    "Kemiripan bukan bukti pasti duplikasi; pemilik wajib memeriksa dan memutuskan."
                ),
            )
        )

    # Rule 2 & 8: Header missing fields & invalid transaction date
    if not eff_supplier and extraction.matched_supplier_id is None:
        issues.append(
            DeterministicValidationIssue(
                rule_code="MISSING_SUPPLIER_INFO",
                status=DeterministicReceiptStatus.MISSING_INFORMATION,
                severity="warning",
                field_path="header.supplier",
                explanation=(
                    "Nama pemasok pada nota belum terbaca atau belum dihubungkan ke kontak pemasok."
                ),
            )
        )

    if eff_tx_date is None:
        issues.append(
            DeterministicValidationIssue(
                rule_code="MISSING_TRANSACTION_DATE",
                status=DeterministicReceiptStatus.MISSING_INFORMATION,
                severity="warning",
                field_path="header.transaction_date",
                explanation=(
                    "Tanggal transaksi nota tidak ditemukan; pemilik perlu mengisi tanggal belanja."
                ),
            )
        )
    elif eff_tx_date > ref_today + timedelta(days=1) or eff_tx_date.year < 2000:
        issues.append(
            DeterministicValidationIssue(
                rule_code="INVALID_TRANSACTION_DATE",
                status=DeterministicReceiptStatus.NEEDS_REVIEW,
                severity="warning",
                field_path="header.transaction_date",
                explanation=(
                    f"Tanggal transaksi ({eff_tx_date.isoformat()}) terlihat tidak wajar "
                    "atau melampaui tanggal hari ini."
                ),
            )
        )

    if eff_total is None:
        issues.append(
            DeterministicValidationIssue(
                rule_code="MISSING_GRAND_TOTAL",
                status=DeterministicReceiptStatus.MISSING_INFORMATION,
                severity="warning",
                field_path="header.total_amount",
                explanation="Total transaksi nota belum terbaca.",
            )
        )

    if not active_items:
        issues.append(
            DeterministicValidationIssue(
                rule_code="MISSING_LINE_ITEMS",
                status=DeterministicReceiptStatus.MISSING_INFORMATION,
                severity="blocking",
                field_path="line_items",
                explanation=(
                    "Belum ada baris barang aktif pada nota; tambahkan atau koreksi "
                    "item terlebih dahulu."
                ),
            )
        )

    # Line-level deterministic checks (Rules 3, 4, 5, 6, 9 + Expiry provenance G)
    for item in active_items:
        ln = item.line_number
        name = line_effective_product_name(item)
        qty = line_effective_quantity(item)
        unit = line_effective_unit(item)
        unit_price = line_effective_unit_price(item)
        line_total = line_effective_line_total(item)

        if not name:
            issues.append(
                DeterministicValidationIssue(
                    rule_code="UNREADABLE_ITEM_NAME",
                    status=DeterministicReceiptStatus.MISSING_INFORMATION,
                    severity="blocking",
                    field_path=f"line_items[{ln}].product_name",
                    line_number=ln,
                    explanation=f"Baris #{ln}: Nama barang tidak terbaca dari nota.",
                )
            )
        if item.matched_product_id is None:
            issues.append(
                DeterministicValidationIssue(
                    rule_code="UNMAPPED_PRODUCT",
                    status=DeterministicReceiptStatus.NEEDS_REVIEW,
                    severity="blocking",
                    field_path=f"line_items[{ln}].matched_product_id",
                    line_number=ln,
                    explanation=(
                        f"Baris #{ln} ('{name or '-'}'): Nama produk belum terhubung "
                        "dengan katalog bahan baku toko."
                    ),
                )
            )
        if qty is None or qty <= 0:
            issues.append(
                DeterministicValidationIssue(
                    rule_code="UNREADABLE_QUANTITY",
                    status=DeterministicReceiptStatus.MISSING_INFORMATION,
                    severity="blocking",
                    field_path=f"line_items[{ln}].quantity",
                    line_number=ln,
                    explanation=f"Baris #{ln}: Jumlah barang tidak terbaca atau tidak valid.",
                )
            )
        if unit_price is None:
            issues.append(
                DeterministicValidationIssue(
                    rule_code="UNREADABLE_UNIT_PRICE",
                    status=DeterministicReceiptStatus.MISSING_INFORMATION,
                    severity="warning",
                    field_path=f"line_items[{ln}].unit_price",
                    line_number=ln,
                    explanation=f"Baris #{ln}: Harga satuan tidak terbaca dari nota.",
                )
            )
        if not unit:
            issues.append(
                DeterministicValidationIssue(
                    rule_code="UNKNOWN_UNIT",
                    status=DeterministicReceiptStatus.MISSING_INFORMATION,
                    severity="warning",
                    field_path=f"line_items[{ln}].unit",
                    line_number=ln,
                    explanation=f"Baris #{ln}: Satuan barang tidak diketahui.",
                )
            )
        elif (
            product_base_units
            and item.matched_product_id is not None
            and str(item.matched_product_id) in product_base_units
        ):
            base_u = product_base_units[str(item.matched_product_id)]
            if normalize_unit(unit) != normalize_unit(base_u):
                try:
                    resolve_exact_conversion_factor(unit, base_u)
                except InvalidInventoryDataError:
                    issues.append(
                        DeterministicValidationIssue(
                            rule_code="INCOMPATIBLE_UNIT",
                            status=DeterministicReceiptStatus.NEEDS_REVIEW,
                            severity="warning",
                            field_path=f"line_items[{ln}].unit",
                            line_number=ln,
                            explanation=(
                                f"Baris #{ln}: Satuan nota '{unit}' memerlukan konversi/pack_size "
                                f"yang valid terhadap satuan dasar katalog '{base_u}'."
                            ),
                        )
                    )

        # Rule 9: Subtotal consistency
        if qty is not None and unit_price is not None and line_total is not None:
            expected_line = (Decimal(qty) * unit_price).quantize(Decimal("0.01"))
            if abs(expected_line - line_total) > Decimal("1.00"):
                issues.append(
                    DeterministicValidationIssue(
                        rule_code="LINE_SUBTOTAL_MISMATCH",
                        status=DeterministicReceiptStatus.NEEDS_REVIEW,
                        severity="warning",
                        field_path=f"line_items[{ln}].line_total",
                        line_number=ln,
                        explanation=(
                            f"Baris #{ln}: Subtotal item (Rp{line_total:,.0f}) tidak sesuai "
                            f"dengan perkalian jumlah ({qty}) x harga satuan (Rp{unit_price:,.0f}) "
                            f"= Rp{expected_line:,.0f}."
                        ),
                    )
                )

        # Section G: Expiry provenance separation (Explicit / Manual / Estimated / Missing)
        if item.expiration_date is None and item.expiration_status != "not_applicable":
            issues.append(
                DeterministicValidationIssue(
                    rule_code="MISSING_EXPIRY_DATE",
                    status=DeterministicReceiptStatus.MISSING_INFORMATION,
                    severity="info",
                    field_path=f"line_items[{ln}].expiration_date",
                    line_number=ln,
                    explanation=(
                        f"Baris #{ln}: Tanggal kedaluwarsa tidak tercantum di nota "
                        "(status: Needs Input; tidak disamakan dengan tanggal nota)."
                    ),
                )
            )
        elif item.expiry_source == "default_shelf_life_estimated" and not item.expiry_confirmed:
            issues.append(
                DeterministicValidationIssue(
                    rule_code="UNCONFIRMED_ESTIMATED_EXPIRY",
                    status=DeterministicReceiptStatus.NEEDS_REVIEW,
                    severity="warning",
                    field_path=f"line_items[{ln}].expiration_date",
                    line_number=ln,
                    explanation=(
                        f"Baris #{ln}: Tanggal kedaluwarsa berasal dari perkiraan masa simpan "
                        "bawaan (Estimated) dan belum dikonfirmasi pemilik."
                    ),
                )
            )

    # Rule 1: Receipt grand total vs sum of items (+ tax/fees - discount)
    items_sum = compute_active_items_sum(extraction.line_items)
    if eff_total is not None and items_sum is not None:
        expected_net = compute_expected_net_total(
            items_sum=items_sum,
            discount=eff_disc,
            tax=eff_tax,
            fee=eff_fee,
        )
        if expected_net is not None and abs(expected_net - eff_total) > Decimal("1.00"):
            issues.append(
                DeterministicValidationIssue(
                    rule_code="RECEIPT_TOTAL_MISMATCH",
                    status=DeterministicReceiptStatus.NEEDS_REVIEW,
                    severity="warning",
                    field_path="header.total_amount",
                    explanation=(
                        f"Total nota (Rp{eff_total:,.0f}) tidak cocok dengan total rincian "
                        f"item + komponen biaya (Rp{expected_net:,.0f})."
                    ),
                )
            )

    # Determine deterministic overall status
    if any(i.status == DeterministicReceiptStatus.POTENTIAL_DUPLICATE for i in issues):
        overall = DeterministicReceiptStatus.POTENTIAL_DUPLICATE
    elif any(i.status == DeterministicReceiptStatus.NEEDS_REVIEW for i in issues):
        overall = DeterministicReceiptStatus.NEEDS_REVIEW
    elif any(i.status == DeterministicReceiptStatus.MISSING_INFORMATION for i in issues):
        overall = DeterministicReceiptStatus.MISSING_INFORMATION
    else:
        overall = DeterministicReceiptStatus.VALID

    blocking_count = sum(1 for i in issues if i.severity == "blocking")
    return DeterministicReceiptValidationResponse(
        document_id=str(document.id),
        overall_status=overall,
        can_approve_to_inventory=(blocking_count == 0),
        issue_count=len(issues),
        blocking_count=blocking_count,
        issues=issues,
    )
