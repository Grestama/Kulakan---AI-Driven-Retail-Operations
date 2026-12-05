"""Subphase 11.7 Report Export Service — CSV (Spreadsheet) & PDF 1.4 (FR-033 P1).

Design guarantees:
- Strictly enforces ``Permission.REPORTS_READ`` and tenant store isolation.
- CSV export outputs RFC 4180 UTF-8-with-BOM spreadsheet data with CSV formula-injection
  neutralization (preventing ``=``, ``+``, ``-``, ``@``, ``\\t``, ``\\r`` execution in Excel).
- PDF export produces standards-compliant multi-page PDF 1.4 documents with exact xref byte
  offsets, clear APPROVED vs DRAFT banner, operational management report disclaimer, and IDR
  financial + supplier settlement breakdowns without requiring external OS font dependencies.
- Every export records an audit event in ``financial_report_revisions`` and ``audit_logs``.
"""

import csv
import io
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.db.models.financial import FinancialReport, FinancialReportRevision
from app.modules.audit.service import AuditService
from app.modules.financial.enums import FinancialReportStatus, ReportExportFormat
from app.modules.financial.exceptions import FinancialReportNotFoundError
from app.modules.financial.repository import FinancialRepository
from app.modules.financial.serializers import OPERATIONAL_REPORT_DISCLAIMER
from app.shared.exceptions.base import ForbiddenError

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula injection while keeping numeric decimals clean."""
    if value is None:
        return ""
    if isinstance(value, (int, Decimal)):
        return str(value)
    text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _format_idr(amount: Decimal | str | int | None) -> str:
    if amount is None:
        return "Rp 0.00"
    dec = Decimal(str(amount)).quantize(Decimal("0.01"))
    sign = "-" if dec < 0 else ""
    return f"{sign}Rp {abs(dec):,.2f}"


def _pdf_escape(text: str) -> str:
    """Escape text for PDF literal string parentheses using clean ASCII representation."""
    ascii_text = text.encode("ascii", errors="replace").decode("ascii")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_pdf_document(lines: list[tuple[str, bool]]) -> bytes:
    """Build a valid multi-page PDF 1.4 binary document using standard Helvetica Type1 fonts.

    Each entry in ``lines`` is ``(text, is_bold)``.
    """
    page_width = 595
    page_height = 842
    margin_x = 42
    top_y = 800
    bottom_y = 48
    line_height = 14

    # Paginate lines cleanly across A4 portrait pages
    pages_lines: list[list[tuple[str, bool]]] = []
    current_page: list[tuple[str, bool]] = []
    y = top_y
    for text, is_bold in lines:
        # Wrap overly long lines safely at ~88 characters
        remaining = text
        wrapped_chunks: list[str] = []
        while len(remaining) > 88:
            cut = remaining.rfind(" ", 0, 88)
            if cut <= 20:
                cut = 88
            wrapped_chunks.append(remaining[:cut].rstrip())
            remaining = "  " + remaining[cut:].lstrip()
        wrapped_chunks.append(remaining)

        for chunk in wrapped_chunks:
            if y < bottom_y:
                pages_lines.append(current_page)
                current_page = []
                y = top_y
            current_page.append((chunk, is_bold))
            y -= line_height
    if current_page or not pages_lines:
        pages_lines.append(current_page)

    # Assemble PDF objects:
    # 1: Catalog, 2: Pages, 3: Font Helvetica, 4: Font Helvetica-Bold,
    # then for each page i: (5 + 2*i) Page object, (6 + 2*i) Content stream object
    objects: list[bytes] = []
    page_obj_nums = [5 + (2 * i) for i in range(len(pages_lines))]
    kids_str = " ".join(f"{n} 0 R" for n in page_obj_nums)

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(
        f"<< /Type /Pages /Kids [{kids_str}] /Count {len(pages_lines)} >>".encode("ascii")
    )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    for page_idx, plines in enumerate(pages_lines):
        page_num = 5 + (2 * page_idx)
        stream_num = page_num + 1
        _ = page_num
        cmds = ["BT"]
        curr_y = top_y
        for chunk, is_bold in plines:
            font = "/F2" if is_bold else "/F1"
            size = 11 if is_bold else 9
            cmds.append(f"{font} {size} Tf")
            cmds.append(f"1 0 0 1 {margin_x} {curr_y} Tm")
            cmds.append(f"({_pdf_escape(chunk)}) Tj")
            curr_y -= line_height
        # Footer page numbering
        footer = f"Kulakan Operational Financial Report - Page {page_idx + 1} of {len(pages_lines)}"
        cmds.append("/F1 8 Tf")
        cmds.append(f"1 0 0 1 {margin_x} 24 Tm")
        cmds.append(f"({_pdf_escape(footer)}) Tj")
        cmds.append("ET")

        stream_bytes = "\n".join(cmds).encode("ascii")
        page_dict = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_width} {page_height}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {stream_num} 0 R >>"
        ).encode("ascii")
        stream_obj = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        objects.append(page_dict)
        objects.append(stream_obj)

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for obj_idx, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{obj_idx} 0 obj\n".encode("ascii"))
        out.write(body)
        out.write(b"\nendobj\n")

    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))

    out.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return out.getvalue()


def render_report_csv(report: FinancialReport) -> bytes:
    """Render a FinancialReport and its supplier settlements into UTF-8-BOM RFC 4180 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")

    writer.writerow(["Section", "Metric / Entity", "Value / Quantity", "Amount (IDR)", "Notes"])
    writer.writerow(["Metadata", "Report Number", _safe_csv_cell(report.report_number), "", ""])
    writer.writerow(["Metadata", "Report Type", _safe_csv_cell(report.report_type), "", ""])
    writer.writerow(
        [
            "Metadata",
            "Period",
            f"{report.period_start.isoformat()} s/d {report.period_end.isoformat()}",
            "",
            _safe_csv_cell(report.timezone),
        ]
    )
    writer.writerow(
        ["Metadata", "Status", _safe_csv_cell(report.status), "", f"Version {report.version}"]
    )
    writer.writerow(
        [
            "Metadata",
            "Approved At",
            report.approved_at.isoformat() if report.approved_at else "NOT_APPROVED",
            "",
            _safe_csv_cell(report.approval_note or ""),
        ]
    )
    writer.writerow(["Disclaimer", "Notice", _safe_csv_cell(OPERATIONAL_REPORT_DISCLAIMER), "", ""])

    # Sales & Payments
    writer.writerow(["Sales", "Verified Transactions", report.verified_transaction_count, "", ""])
    writer.writerow(
        [
            "Sales",
            "Excluded Unverified Transactions",
            report.excluded_unverified_transaction_count,
            "",
            "Excluded per PRD financial rules",
        ]
    )
    writer.writerow(["Sales", "Total Units Sold", report.total_units_sold, "", ""])
    writer.writerow(["Sales", "Gross Sales", "", report.gross_sales, ""])
    writer.writerow(["Sales", "Discounts", "", report.discount_total, ""])
    writer.writerow(["Sales", "Returns Adjustment", "", report.returns_adjustment_total, ""])
    writer.writerow(["Sales", "Net Sales", "", report.net_sales, ""])
    writer.writerow(["Payments", "Cash Payments Received", "", report.cash_payments_received, ""])
    writer.writerow(
        ["Payments", "Digital Payments Received", "", report.digital_payments_received, ""]
    )
    writer.writerow(["Payments", "Total Payments Received", "", report.total_payments_received, ""])

    # Profit Breakdown
    writer.writerow(["Profit", "Store-Owned Net Sales", "", report.store_owned_net_sales, ""])
    writer.writerow(["Profit", "Consignment Net Sales", "", report.consignment_net_sales, ""])
    writer.writerow(
        [
            "Profit",
            "Store-Owned COGS",
            report.missing_cost_units_count,
            report.store_owned_cogs,
            f"COGS completeness: {report.cogs_completeness_status}",
        ]
    )
    writer.writerow(
        ["Profit", "Supplier Entitlement Total", "", report.supplier_entitlement_total, ""]
    )
    writer.writerow(
        ["Profit", "Store Consignment Commission", "", report.store_consignment_commission, ""]
    )
    writer.writerow(["Profit", "Gross Profit", "", report.gross_profit, ""])
    writer.writerow(["Profit", "Total Operating Expenses", "", report.total_operating_expenses, ""])
    writer.writerow(["Profit", "Estimated Net Profit", "", report.estimated_net_profit, ""])

    # Expenses by category
    snapshot = report.report_snapshot_json or {}
    for cat, amt in sorted((snapshot.get("expenses_by_category") or {}).items()):
        writer.writerow(["Expense Category", _safe_csv_cell(cat), "", amt, ""])

    # Supplier Settlement Statements
    for st in report.settlement_statements:
        sup_name = st.supplier.name if st.supplier is not None else str(st.supplier_id)
        writer.writerow(
            [
                "Supplier Settlement",
                _safe_csv_cell(sup_name),
                st.consignment_units_sold,
                st.supplier_entitlement_amount,
                _safe_csv_cell(
                    f"Statement={st.statement_number}; Status={st.status}; "
                    f"NetConsignmentSales={st.net_consignment_sales}; "
                    f"StoreCommission={st.store_commission_amount}; "
                    f"UnresolvedTerms={st.has_unresolved_terms}"
                ),
            ]
        )

    # Warnings
    for warn in report.data_quality_warnings_json or []:
        writer.writerow(
            [
                "Warning",
                _safe_csv_cell(warn.get("code", "")),
                _safe_csv_cell(warn.get("severity", "")),
                "",
                _safe_csv_cell(warn.get("message", "")),
            ]
        )

    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def render_report_pdf(report: FinancialReport) -> bytes:
    """Render a FinancialReport and supplier settlements into a clean PDF 1.4 binary document."""
    is_approved = report.status == FinancialReportStatus.APPROVED.value
    status_banner = (
        f"STATUS: APPROVED (Version {report.version})"
        if is_approved
        else f"STATUS: {report.status.upper()} - BELUM DISETUJUI (Version {report.version})"
    )

    lines: list[tuple[str, bool]] = [
        ("KULAKAN - LAPORAN KEUANGAN OPERASIONAL & REKONSILIASI PEMASOK", True),
        (status_banner, True),
        (OPERATIONAL_REPORT_DISCLAIMER, False),
        ("-" * 82, False),
        (f"Nomor Laporan : {report.report_number} ({report.report_type.upper()})", False),
        (
            f"Periode       : {report.period_start.isoformat()} s/d "
            f"{report.period_end.isoformat()} ({report.timezone})",
            False,
        ),
        (
            "Disetujui Pada: "
            + (report.approved_at.isoformat() if report.approved_at else "Belum disetujui"),
            False,
        ),
        ("", False),
        ("1. RINGKASAN PENJUALAN & PENERIMAAN PEMBAYARAN", True),
        (f"  Transaksi Tervalidasi       : {report.verified_transaction_count}", False),
        (f"  Transaksi Dikecualikan      : {report.excluded_unverified_transaction_count}", False),
        (f"  Total Unit Terjual          : {report.total_units_sold}", False),
        (f"  Penjualan Kotor (Gross)     : {_format_idr(report.gross_sales)}", False),
        (f"  Diskon                      : {_format_idr(report.discount_total)}", False),
        (f"  Penyesuaian Retur           : {_format_idr(report.returns_adjustment_total)}", False),
        (f"  Penjualan Bersih (Net)      : {_format_idr(report.net_sales)}", True),
        (f"  Pembayaran Tunai Diterima   : {_format_idr(report.cash_payments_received)}", False),
        (f"  Pembayaran Digital Diterima : {_format_idr(report.digital_payments_received)}", False),
        (f"  Total Penerimaan Pembayaran : {_format_idr(report.total_payments_received)}", False),
        ("", False),
        ("2. ESTIMASI LABA OPERASIONAL & BIAYA", True),
        (f"  Penjualan Barang Milik Toko : {_format_idr(report.store_owned_net_sales)}", False),
        (f"  Penjualan Barang Konsinyasi : {_format_idr(report.consignment_net_sales)}", False),
        (
            f"  COGS Barang Milik Toko      : {_format_idr(report.store_owned_cogs)} "
            f"({report.cogs_completeness_status})",
            False,
        ),
        (
            f"  Kewajiban Hak Pemasok       : {_format_idr(report.supplier_entitlement_total)}",
            False,
        ),
        (
            f"  Komisi Konsinyasi Toko      : {_format_idr(report.store_consignment_commission)}",
            False,
        ),
        (f"  Laba Kotor (Gross Profit)   : {_format_idr(report.gross_profit)}", True),
        (f"  Pengeluaran Operasional     : {_format_idr(report.total_operating_expenses)}", False),
        (f"  Estimasi Laba Bersih        : {_format_idr(report.estimated_net_profit)}", True),
        ("", False),
        ("3. REKONSILIASI HAK BAGI HASIL PEMASOK", True),
    ]

    if not report.settlement_statements:
        lines.append(("  Tidak ada transaksi penjualan konsinyasi pada periode ini.", False))
    else:
        for st in report.settlement_statements:
            sup_name = st.supplier.name if st.supplier is not None else str(st.supplier_id)
            lines.append((f"  [{st.statement_number}] {sup_name} (Status: {st.status})", True))
            lines.append(
                (
                    f"    Terjual: {st.consignment_units_sold} unit | "
                    f"Retur: {st.consignment_units_returned} | "
                    f"Rusak: {st.consignment_units_damaged}",
                    False,
                )
            )
            lines.append(
                (
                    f"    Penjualan Bersih: {_format_idr(st.net_consignment_sales)} | "
                    f"Hak Pemasok: {_format_idr(st.supplier_entitlement_amount)} | "
                    f"Komisi Toko: {_format_idr(st.store_commission_amount)}",
                    False,
                )
            )

    warnings = report.data_quality_warnings_json or []
    if warnings:
        lines.append(("", False))
        lines.append(("4. PERINGATAN KELENGKAPAN DATA & REKONSILIASI", True))
        for warn in warnings:
            lines.append((f"  - [{warn.get('code')}] {warn.get('message')}", False))

    return _build_pdf_document(lines)


class FinancialExportService:
    """Authorizes, renders, and audits operational financial report exports (FR-033)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = FinancialRepository(session)
        self._audit = AuditService(session)

    def export_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
        *,
        export_format: ReportExportFormat,
    ) -> tuple[bytes, str, str]:
        """Return ``(binary_content, media_type, download_filename)`` and log audit event."""
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to export financial reports.")
        report = self._repo.get_report_by_id(report_id, include_children=True)
        if report is None:
            raise FinancialReportNotFoundError("Financial report was not found.")
        assert_same_store(actor, report.store_id)

        if export_format == ReportExportFormat.CSV:
            content = render_report_csv(report)
            media_type = "text/csv; charset=utf-8"
            filename = f"{report.report_number}_v{report.version}.csv"
        else:
            content = render_report_pdf(report)
            media_type = "application/pdf"
            filename = f"{report.report_number}_v{report.version}.pdf"

        self._session.add(
            FinancialReportRevision(
                store_id=report.store_id,
                financial_report_id=report.id,
                action="report_exported",
                previous_status=report.status,
                new_status=report.status,
                changed_data_json={
                    "format": export_format.value,
                    "filename": filename,
                    "size_bytes": len(content),
                },
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=report.store_id,
            actor_id=actor.user_id,
            action="financial_report.exported",
            entity_type="financial_report",
            entity_id=report.id,
            metadata={
                "report_number": report.report_number,
                "format": export_format.value,
                "status": report.status,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        return content, media_type, filename
