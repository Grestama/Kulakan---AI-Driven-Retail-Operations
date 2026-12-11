"""Phase 8 Strict Allowlisted Operational Command Router (Meta Policy Section 4.7 Compliant).

Zero open-domain / general-purpose LLM chat. Every command maps deterministically to an
existing Kulakan backend business service with tenant isolation and RBAC verification.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security.permissions import Permission, role_has_permission
from app.db.models.inventory_batch import InventoryBatch
from app.db.models.product import Product
from app.db.models.user import User
from app.modules.procurement.dashboard_service import ProcurementDashboardService
from app.modules.procurement.price_intelligence_service import PriceIntelligenceService
from app.modules.procurement.restock_service import SmartRestockService
from app.modules.procurement.stock_snapshot import ProcurementStockSnapshotService

ALLOWED_OPERATIONAL_COMMANDS = [
    "BANTUAN",
    "STOK [nama bahan]",
    "BATCH <nama bahan>",
    "KEDALUWARSA",
    "BELANJA",
    "HARGA <nama bahan>",
    "RINGKASAN",
]

_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class CommandExecutionResult:
    matched_command: str
    allowed: bool
    reply_text: str
    web_fallback_path: str


class WhatsAppOperationalCommandRouter:
    """Deterministic task-specific operational bot backed by Kulakan business services."""

    def __init__(self, session: Session, *, web_base_url: str = "") -> None:
        self._session = session
        self._web_base_url = web_base_url.rstrip("/")
        self._snapshot = ProcurementStockSnapshotService(session)
        self._restock = SmartRestockService(session)
        self._prices = PriceIntelligenceService(session)
        self._procurement_dash = ProcurementDashboardService(session)

    def execute_for_user(
        self,
        *,
        store_id: uuid.UUID,
        user: User,
        raw_message: str,
    ) -> CommandExecutionResult:
        cleaned = _WS_RE.sub(" ", raw_message.strip())
        if not cleaned:
            return self._help_response()

        command, arg = self._parse_allowlisted_intent(cleaned)
        if command == "BANTUAN":
            return self._help_response()
        if command == "OUT_OF_SCOPE":
            return CommandExecutionResult(
                matched_command="OUT_OF_SCOPE",
                allowed=False,
                reply_text=(
                    "Bot WhatsApp Kulakan khusus untuk perintah operasional toko "
                    "(bukan asisten AI umum).\n\n"
                    "Perintah yang didukung:\n"
                    "• STOK atau STOK <bahan>\n"
                    "• BATCH <bahan>\n"
                    "• KEDALUWARSA\n"
                    "• BELANJA\n"
                    "• HARGA <bahan>\n"
                    "• RINGKASAN\n"
                    "• BANTUAN\n\n"
                    f"Untuk fitur lengkap (OCR nota, resep, opname), buka aplikasi web Kulakan"
                    f"{self._format_web_hint('/dashboard')}."
                ),
                web_fallback_path="/dashboard",
            )

        # Enforce backend RBAC strictly on the linked Kulakan user role
        required_perm = (
            Permission.DASHBOARD_READ if command == "RINGKASAN" else Permission.INVENTORY_READ
        )
        if not role_has_permission(user.role, required_perm):
            return CommandExecutionResult(
                matched_command=command,
                allowed=False,
                reply_text=(
                    f"Akun Anda ({user.role}) tidak memiliki izin untuk perintah {command}. "
                    "Hubungi pemilik toko untuk pengaturan hak akses."
                ),
                web_fallback_path="/settings",
            )

        if command == "STOK":
            return self._handle_stok(store_id, arg)
        if command == "BATCH":
            return self._handle_batch(store_id, arg)
        if command == "KEDALUWARSA":
            return self._handle_kedaluwarsa(store_id)
        if command == "BELANJA":
            return self._handle_belanja(store_id)
        if command == "HARGA":
            return self._handle_harga(store_id, arg)
        if command == "RINGKASAN":
            return self._handle_ringkasan(store_id)
        return self._help_response()

    @staticmethod
    def _parse_allowlisted_intent(text: str) -> tuple[str, str]:
        tokens = text.split(" ", 1)
        head = tokens[0].upper().lstrip("/")
        rest = tokens[1].strip() if len(tokens) > 1 else ""

        if head in ("BANTUAN", "HELP", "MENU"):
            return "BANTUAN", ""
        if head in ("STOK", "STOCK", "INVENTARIS"):
            return "STOK", rest
        if head in ("BATCH", "FEFO"):
            return "BATCH", rest
        if head in ("KEDALUWARSA", "KADALUARSA", "EXPIRY", "EXPIRED"):
            return "KEDALUWARSA", rest
        if head in ("BELANJA", "RESTOCK", "ORDER"):
            return "BELANJA", rest
        if head in ("HARGA", "PRICE"):
            return "HARGA", rest
        if head in ("RINGKASAN", "SUMMARY", "STATUS"):
            return "RINGKASAN", ""

        # Deterministic Bahasa Indonesia operational phrase routing (still strictly allowlisted)
        lower = text.lower()
        if any(k in lower for k in ("cek stok", "sisa stok", "stok bahan")):
            arg = re.sub(r"^(cek\s+stok|sisa\s+stok|stok\s+bahan)\s*", "", lower).strip()
            return "STOK", arg
        if any(k in lower for k in ("hampir kadaluarsa", "mau kadaluarsa", "hampir kedaluwarsa")):
            return "KEDALUWARSA", ""
        if any(k in lower for k in ("daftar belanja", "bahan mau habis", "perlu dibeli")):
            return "BELANJA", ""
        if any(k in lower for k in ("cek harga", "kenaikan harga", "riwayat harga")):
            arg = re.sub(r"^(cek\s+harga|kenaikan\s+harga|riwayat\s+harga)\s*", "", lower).strip()
            return "HARGA", arg
        return "OUT_OF_SCOPE", ""

    def _help_response(self) -> CommandExecutionResult:
        return CommandExecutionResult(
            matched_command="BANTUAN",
            allowed=True,
            reply_text=(
                "Kulakan — Kanal Operasional WhatsApp (Resmi)\n"
                "Perintah tersedia:\n"
                "1. STOK — ringkasan stok layak pakai\n"
                "2. STOK <nama bahan> — detail stok bahan tertentu\n"
                "3. BATCH <nama bahan> — urutan batch FEFO & masa simpan\n"
                "4. KEDALUWARSA — daftar batch mendesak / kedaluwarsa\n"
                "5. BELANJA — rekomendasi restock berbasis stok minimum\n"
                "6. HARGA <nama bahan> — riwayat harga beli tervalidasi\n"
                "7. RINGKASAN — ringkasan pengadaan & peringatan aktif\n\n"
                "Kelola nota OCR, resep & opname lengkap di web"
                f"{self._format_web_hint('/inventory')}."
            ),
            web_fallback_path="/inventory",
        )

    def _handle_stok(self, store_id: uuid.UUID, query: str) -> CommandExecutionResult:
        states = self._snapshot.compute_states(store_id)
        if query:
            q_lower = query.lower()
            matched = [s for s in states if q_lower in s.product.name.lower()]
            if not matched:
                return CommandExecutionResult(
                    matched_command="STOK",
                    allowed=True,
                    reply_text=(
                        f"Bahan '{query}' tidak ditemukan di katalog toko.\n"
                        f"Periksa katalog lengkap di web{self._format_web_hint('/products')}."
                    ),
                    web_fallback_path="/products",
                )
            lines = [f"Detail Stok ({len(matched[:5])} bahan cocok):"]
            for s in matched[:5]:
                lines.append(
                    f"• {s.product.name}: layak pakai {s.usable_stock} {s.product.unit} "
                    f"(fisik {s.total_physical_stock}, kedaluwarsa {s.expired_stock}, "
                    f"masuk terkonfirmasi {s.confirmed_incoming_stock}, "
                    f"proyeksi {s.projected_available_stock})"
                )
            lines.append(f"\nDetail lengkap: web{self._format_web_hint('/inventory')}")
            return CommandExecutionResult(
                matched_command="STOK",
                allowed=True,
                reply_text="\n".join(lines),
                web_fallback_path="/inventory",
            )

        if not states:
            return CommandExecutionResult(
                matched_command="STOK",
                allowed=True,
                reply_text="Belum ada produk/bahan aktif tercatat di toko ini.",
                web_fallback_path="/inventory",
            )
        lines = [f"Ringkasan Stok Aktif ({len(states)} item, menampilkan 8 teratas):"]
        for s in states[:8]:
            flag = (
                " [RENDAH]"
                if s.product.min_stock_threshold is not None
                and s.projected_available_stock <= s.product.min_stock_threshold
                else ""
            )
            lines.append(f"• {s.product.name}: {s.usable_stock} {s.product.unit} layak pakai{flag}")
        lines.append(f"\nLihat semua batch di web{self._format_web_hint('/inventory')}.")
        return CommandExecutionResult(
            matched_command="STOK",
            allowed=True,
            reply_text="\n".join(lines),
            web_fallback_path="/inventory",
        )

    def _handle_batch(self, store_id: uuid.UUID, query: str) -> CommandExecutionResult:
        if not query:
            return CommandExecutionResult(
                matched_command="BATCH",
                allowed=True,
                reply_text="Format: BATCH <nama bahan>. Contoh: BATCH Ayam",
                web_fallback_path="/inventory",
            )
        prod = self._find_product(store_id, query)
        if prod is None:
            return CommandExecutionResult(
                matched_command="BATCH",
                allowed=True,
                reply_text=f"Bahan '{query}' tidak ditemukan di katalog toko.",
                web_fallback_path="/inventory",
            )
        batches = list(
            self._session.scalars(
                select(InventoryBatch)
                .where(
                    InventoryBatch.store_id == store_id,
                    InventoryBatch.product_id == prod.id,
                    InventoryBatch.remaining_quantity > 0,
                )
                .order_by(
                    InventoryBatch.expiry_date.asc().nullslast(),
                    InventoryBatch.received_at.asc(),
                )
            ).all()
        )
        if not batches:
            return CommandExecutionResult(
                matched_command="BATCH",
                allowed=True,
                reply_text=f"Tidak ada batch bersisa untuk {prod.name}.",
                web_fallback_path="/inventory",
            )
        lines = [f"Prioritas FEFO — {prod.name} ({len(batches)} batch):"]
        for idx, b in enumerate(batches[:6], start=1):
            exp_label = b.expiry_date.isoformat() if b.expiry_date else "perlu inspeksi / tdk ada"
            lines.append(
                f"{idx}. {b.batch_code}: sisa {b.remaining_quantity} {b.unit_snapshot} "
                f"| Exp: {exp_label} | Status: {b.status}"
            )
        lines.append(f"\nKelola batch di web{self._format_web_hint('/inventory')}.")
        return CommandExecutionResult(
            matched_command="BATCH",
            allowed=True,
            reply_text="\n".join(lines),
            web_fallback_path="/inventory",
        )

    def _handle_kedaluwarsa(self, store_id: uuid.UUID) -> CommandExecutionResult:
        today = datetime.now(UTC).date()
        soon = today + timedelta(days=7)
        batches = list(
            self._session.scalars(
                select(InventoryBatch)
                .where(
                    InventoryBatch.store_id == store_id,
                    InventoryBatch.remaining_quantity > 0,
                    InventoryBatch.expiry_date.is_not(None),
                    InventoryBatch.expiry_date <= soon,
                )
                .order_by(InventoryBatch.expiry_date.asc())
            ).all()
        )
        if not batches:
            return CommandExecutionResult(
                matched_command="KEDALUWARSA",
                allowed=True,
                reply_text=(
                    "Tidak ada batch aktif yang kedaluwarsa atau mendekati kedaluwarsa (<= 7 hari)."
                ),
                web_fallback_path="/inventory",
            )
        lines = [f"Peringatan Masa Simpan (<= 7 hari, {len(batches)} batch):"]
        for b in batches[:8]:
            assert b.expiry_date is not None
            diff = (b.expiry_date - today).days
            tag = "KEDALUWARSA" if diff < 0 else ("HARI INI" if diff == 0 else f"H-{diff}")
            lines.append(
                f"• [{tag}] {b.product_name_snapshot} ({b.batch_code}): "
                f"{b.remaining_quantity} {b.unit_snapshot} — Exp {b.expiry_date.isoformat()}"
            )
        lines.append(f"\nTindak lanjuti di web{self._format_web_hint('/inventory')}.")
        return CommandExecutionResult(
            matched_command="KEDALUWARSA",
            allowed=True,
            reply_text="\n".join(lines),
            web_fallback_path="/inventory",
        )

    def _handle_belanja(self, store_id: uuid.UUID) -> CommandExecutionResult:
        recs = self._restock.get_recommendations(store_id, only_needed=True)
        if not recs.items:
            return CommandExecutionResult(
                matched_command="BELANJA",
                allowed=True,
                reply_text=(
                    "Semua bahan terpantau mencukupi stok minimum.\n"
                    "Lihat perencanaan belanja lengkap di web"
                    f"{self._format_web_hint('/inventory?tab=procurement')}."
                ),
                web_fallback_path="/inventory?tab=procurement",
            )
        lines = [
            f"Rekomendasi Belanja ({recs.needs_restock_count} bahan, "
            f"est. Rp{recs.estimated_total_procurement_cost:,.0f}):"
        ]
        for item in recs.items[:8]:
            price_txt = (
                f" (~Rp{item.estimated_total_cost:,.0f})"
                if item.estimated_total_cost is not None
                else ""
            )
            lines.append(
                f"• {item.product_name}: beli {item.recommended_purchase_quantity} "
                f"{item.purchase_unit}{price_txt} "
                f"(proyeksi {item.projected_available_stock} {item.base_unit})"
            )
        lines.append(
            "\nBuat & setujui daftar belanja di web"
            f"{self._format_web_hint('/inventory?tab=procurement')}."
        )
        return CommandExecutionResult(
            matched_command="BELANJA",
            allowed=True,
            reply_text="\n".join(lines),
            web_fallback_path="/inventory?tab=procurement",
        )

    def _handle_harga(self, store_id: uuid.UUID, query: str) -> CommandExecutionResult:
        if not query:
            alerts = self._prices.list_price_alerts(store_id, limit=5)
            if not alerts.items:
                return CommandExecutionResult(
                    matched_command="HARGA",
                    allowed=True,
                    reply_text=(
                        "Belum ada peringatan perubahan harga aktif. "
                        "Gunakan format: HARGA <nama bahan> untuk melihat riwayat harga."
                    ),
                    web_fallback_path="/inventory?tab=procurement",
                )
            lines = [f"Peringatan Perubahan Harga ({alerts.open_count} terbuka):"]
            for a in alerts.items[:5]:
                sign = "+" if a.price_delta >= 0 else ""
                lines.append(
                    f"• {a.product_name}: Rp{a.previous_unit_price:,.0f} -> "
                    f"Rp{a.current_unit_price:,.0f}/{a.normalized_unit} "
                    f"({sign}{a.change_percentage}%)"
                )
            return CommandExecutionResult(
                matched_command="HARGA",
                allowed=True,
                reply_text="\n".join(lines),
                web_fallback_path="/inventory?tab=procurement",
            )

        prod = self._find_product(store_id, query)
        if prod is None:
            return CommandExecutionResult(
                matched_command="HARGA",
                allowed=True,
                reply_text=f"Bahan '{query}' tidak ditemukan di katalog toko.",
                web_fallback_path="/inventory?tab=procurement",
            )
        hist = self._prices.get_product_price_history(store_id, prod.id)
        if hist.latest_normalized_price is None:
            return CommandExecutionResult(
                matched_command="HARGA",
                allowed=True,
                reply_text=(
                    f"Belum ada riwayat pembelian terkonfirmasi yang sebanding untuk {prod.name}."
                ),
                web_fallback_path="/inventory?tab=procurement",
            )
        lines = [
            f"Riwayat Harga — {prod.name} (per {hist.base_unit}):",
            f"• Harga terbaru: Rp{hist.latest_normalized_price:,.0f}/{hist.base_unit}",
        ]
        if (
            hist.previous_same_supplier_price is not None
            and hist.same_supplier_change_pct is not None
        ):
            sign = "+" if (hist.same_supplier_delta or 0) >= 0 else ""
            lines.append(
                f"• Pemasok sama sebelumnya: Rp{hist.previous_same_supplier_price:,.0f} "
                f"({sign}{hist.same_supplier_change_pct}%)"
            )
        if (
            hist.previous_cross_supplier_price is not None
            and hist.cross_supplier_change_pct is not None
        ):
            sign = "+" if (hist.cross_supplier_delta or 0) >= 0 else ""
            lines.append(
                f"• Pemasok pembanding: Rp{hist.previous_cross_supplier_price:,.0f} "
                f"({sign}{hist.cross_supplier_change_pct}%)"
            )
        lines.append(
            "\nLihat tabel perbandingan di web"
            f"{self._format_web_hint('/inventory?tab=procurement')}."
        )
        return CommandExecutionResult(
            matched_command="HARGA",
            allowed=True,
            reply_text="\n".join(lines),
            web_fallback_path="/inventory?tab=procurement",
        )

    def _handle_ringkasan(self, store_id: uuid.UUID) -> CommandExecutionResult:
        summary = self._procurement_dash.get_summary(store_id)
        reply = (
            "Ringkasan Operasional Kulakan:\n"
            f"• Bahan perlu restock: {summary.below_min_stock_count}\n"
            f"• Produk dengan batch kedaluwarsa: {summary.expired_stock_product_count}\n"
            f"• Peringatan harga terbuka: {summary.open_price_alert_count}\n"
            f"• Daftar belanja aktif: {summary.active_shopping_list_count}\n"
            f"• Estimasi biaya restock: Rp{summary.estimated_restock_cost:,.0f}\n\n"
            f"Buka dashboard lengkap di web{self._format_web_hint('/dashboard')}."
        )
        return CommandExecutionResult(
            matched_command="RINGKASAN",
            allowed=True,
            reply_text=reply,
            web_fallback_path="/dashboard",
        )

    def _find_product(self, store_id: uuid.UUID, query: str) -> Product | None:
        q = query.strip().lower()
        products = list(
            self._session.scalars(
                select(Product)
                .where(Product.store_id == store_id, Product.status == "active")
                .order_by(Product.name.asc())
            ).all()
        )
        for p in products:
            if p.name.lower() == q:
                return p
        for p in products:
            if q in p.name.lower():
                return p
        return None

    def _format_web_hint(self, path: str) -> str:
        if self._web_base_url:
            return f" ({self._web_base_url}{path})"
        return f" ({path})"
