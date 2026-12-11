/**
 * Phase 2 — Product Scope Classification, Maturity Labels & Operational State Standards.
 *
 * Aligns Kulakan around the primary "Nota Pintar" workflow:
 * Pemilik UMKM -> Foto Nota -> Pemeriksaan Data -> Konfirmasi Pembelian -> Batch & Masa Simpan.
 */

import type { SemanticTone } from "@/styles/tokens";

export type ProductScopeTier = "core" | "supporting" | "optional" | "roadmap";

export type FeatureMaturityStatus =
  | "live"
  | "partial"
  | "simulated"
  | "inactive"
  | "not_configured"
  | "optional"
  | "roadmap";

export type OperationalStateKey =
  | "empty"
  | "in_progress"
  | "awaiting_review"
  | "ready_to_confirm"
  | "saved"
  | "failed"
  | "action_required";

export interface ProductScopeItem {
  readonly id: string;
  readonly name: string;
  readonly tier: ProductScopeTier;
  readonly maturity: FeatureMaturityStatus;
  readonly route?: string;
  readonly targetPhase?: string;
  readonly summary: string;
}

export const PRODUCT_SCOPE_CATALOG: readonly ProductScopeItem[] = [
  // 1. CORE FEATURES — Alur Utama Nota Pintar
  {
    id: "receipt_upload",
    name: "Unggah & Foto Nota Pembelian",
    tier: "core",
    maturity: "live",
    route: "/ocr",
    summary: "Jalur utama pemilik UMKM mengunggah atau memotret nota belanja secara privat.",
  },
  {
    id: "receipt_ocr_extraction",
    name: "Pemrosesan OCR & Ekstraksi Nota",
    tier: "core",
    maturity: "partial",
    route: "/ocr",
    targetPhase: "Phase 3–4",
    summary:
      "Pipeline strukturisasi 6-lapis aktif; mesin OCR eksternal perlu diaktifkan & diuji pada 30 nota asli.",
  },
  {
    id: "receipt_human_verification",
    name: "Pemeriksaan & Koreksi Pemilik (HITL)",
    tier: "core",
    maturity: "partial",
    route: "/ocr",
    targetPhase: "Phase 3–4",
    summary:
      "Pemeriksaan header berdampingan foto asli sudah berjalan; edit item per baris disiapkan di Phase 3.",
  },
  {
    id: "purchase_record_confirmation",
    name: "Konfirmasi Pembelian & Posting Batch",
    tier: "core",
    maturity: "partial",
    route: "/ocr",
    targetPhase: "Phase 3 & 5",
    summary:
      "Posting nota terverifikasi ke batch milik toko berjalan bila produk cocok; tabel pembelian khusus disiapkan di Phase 3.",
  },
  {
    id: "batch_inventory_fefo",
    name: "Inventaris Per Batch & Urutan FEFO",
    tier: "core",
    maturity: "partial",
    route: "/inventory",
    targetPhase: "Phase 5–6",
    summary:
      "Pencatatan batch, stok masuk manual, dan penyesuaian berjalan; tab FEFO masih read-only dan menunggu resep/pemakaian dapur.",
  },
  {
    id: "expiry_monitoring",
    name: "Monitoring Masa Simpan & Kedaluwarsa",
    tier: "core",
    maturity: "live",
    route: "/inventory",
    summary:
      "Pemantauan tanggal kedaluwarsa, status perlu inspeksi tanpa fabrikasi tanggal, dan peringatan mendekati ED.",
  },

  // 2. SUPPORTING FEATURES
  {
    id: "suppliers_registry",
    name: "Data Mitra Pemasok & QR Identitas",
    tier: "supporting",
    maturity: "live",
    route: "/suppliers",
    summary:
      "Manajemen pemasok, pemetaan barang, undangan aktivasi akun pemasok, dan QR identitas (terpisah dari QRIS).",
  },
  {
    id: "ingredient_product_catalog",
    name: "Katalog Bahan Baku & Produk",
    tier: "supporting",
    maturity: "live",
    route: "/products",
    summary: "Master katalog bahan/produk aktif, satuan dasar, batas stok kritis, dan alias.",
  },
  {
    id: "operational_dashboard",
    name: "Dashboard Ringkasan Operasional",
    tier: "supporting",
    maturity: "live",
    route: "/dashboard",
    summary: "Ringkasan stok aktif, batch mendesak, antrean nota, dan pengeluaran langsung dari backend.",
  },
  {
    id: "purchase_price_history",
    name: "Riwayat Pembelian, Harga Pemasok & Daftar Belanja",
    tier: "supporting",
    maturity: "roadmap",
    targetPhase: "Phase 7",
    summary: "Perbandingan harga antar nota pembanding dan rekomendasi daftar belanja berbasis stok minimum.",
  },
  {
    id: "users_rbac_audit",
    name: "Manajemen Pengguna, Hak Akses & Audit",
    tier: "supporting",
    maturity: "live",
    route: "/settings",
    summary: "RBAC ketat antar peran (Pemilik, Admin, Kasir, Pemasok) dan jejak audit append-only.",
  },

  // 3. OPTIONAL FEATURES — Dipertahankan & Diisolasi dari Alur Utama
  {
    id: "consignment_whatsapp",
    name: "Konsinyasi & Pengiriman WhatsApp Pemasok",
    tier: "optional",
    maturity: "simulated",
    route: "/consignment",
    targetPhase: "Phase 8",
    summary:
      "Jalur sekunder terpisah dari pembelian toko. Pemasok dapat mengirim draf pengiriman via WA (mode demo), konfirmasi tetap di pemilik.",
  },
  {
    id: "pos_qris_cashier",
    name: "Point of Sale (Kasir) & Dynamic QRIS",
    tier: "optional",
    maturity: "optional",
    route: "/pos",
    targetPhase: "Phase 9",
    summary:
      "Modul kasir opsional; status pembayaran QRIS diverifikasi oleh notifikasi webhook server penyedia pembayaran SHA-512.",
  },
  {
    id: "voice_ordering_id",
    name: "Voice Ordering Kasir (Bahasa Indonesia)",
    tier: "optional",
    maturity: "simulated",
    route: "/pos",
    targetPhase: "Phase 11",
    summary:
      "Asisten suara opsional Bahasa Indonesia dengan konfirmasi manual; belum divalidasi pada 50 rekaman nyata.",
  },

  // 4. ROADMAP FEATURES
  {
    id: "recipes_kitchen_consumption",
    name: "Resep (BOM), Pemakaian Dapur, Waste & Stock Opname",
    tier: "roadmap",
    maturity: "roadmap",
    targetPhase: "Phase 6",
    summary: "Pengurangan stok bahan berbasis resep, pencatatan limbah/terbuang, dan sesi opname massal.",
  },
  {
    id: "regional_language_voice",
    name: "Bahasa Daerah (mis. Bahasa Jawa)",
    tier: "roadmap",
    maturity: "roadmap",
    targetPhase: "Roadmap / Opsional",
    summary: "Belum tersedia di NLU maupun ASR; masuk tahap validasi riset lanjutan.",
  },
  {
    id: "demand_forecast_dynamic_discount",
    name: "Prediksi Permintaan Lanjutan, Diskon Dinamis & Rekomendasi Menu",
    tier: "roadmap",
    maturity: "roadmap",
    targetPhase: "Roadmap / Opsional",
    summary: "Memerlukan riwayat data konsumsi & penjualan yang terkalibrasi terlebih dahulu.",
  },
];

export interface OperationalStateMeta {
  readonly key: OperationalStateKey;
  readonly label: string;
  readonly tone: SemanticTone;
  readonly description: string;
}

export const OPERATIONAL_STATE_STANDARDS: Record<OperationalStateKey, OperationalStateMeta> = {
  empty: {
    key: "empty",
    label: "Belum Ada Data",
    tone: "neutral",
    description: "Belum ada catatan yang tersimpan pada bagian ini.",
  },
  in_progress: {
    key: "in_progress",
    label: "Proses Berlangsung",
    tone: "info",
    description: "Sistem sedang memproses permintaan atau membaca dokumen.",
  },
  awaiting_review: {
    key: "awaiting_review",
    label: "Menunggu Pemeriksaan",
    tone: "warning",
    description: "Data sudah terbaca dan wajib diperiksa pemilik sebelum dikonfirmasi.",
  },
  ready_to_confirm: {
    key: "ready_to_confirm",
    label: "Siap Dikonfirmasi",
    tone: "info",
    description: "Data telah diverifikasi dan siap disimpan ke tujuan operasional.",
  },
  saved: {
    key: "saved",
    label: "Berhasil Disimpan",
    tone: "success",
    description: "Tercatat resmi pada database operasional.",
  },
  failed: {
    key: "failed",
    label: "Gagal Diproses",
    tone: "danger",
    description: "Proses gagal; silakan coba ulang atau gunakan pencatatan manual.",
  },
  action_required: {
    key: "action_required",
    label: "Membutuhkan Tindakan",
    tone: "warning",
    description: "Terdapat peringatan atau ketidakcocokan yang perlu ditindaklanjuti pengguna.",
  },
};

export interface OcrStatusResolution {
  readonly stateKey: OperationalStateKey;
  readonly label: string;
  readonly tone: SemanticTone;
}

/**
 * Resolve unambiguous operational state for an OCR receipt document.
 * Strictly prevents implying stock has been added when downstream posting has not occurred.
 */
export function resolveOcrOperationalStatus(doc: {
  processing_status: string;
  downstream_posting_status?: string | null;
  downstream_reference_type?: string | null;
  duplicate_status?: string | null;
}): OcrStatusResolution {
  const proc = doc.processing_status;
  const downstream = doc.downstream_posting_status ?? "not_posted";

  if (proc === "failed" || downstream === "posting_failed") {
    return {
      stateKey: "failed",
      label: downstream === "posting_failed" ? "Gagal Posting" : "Gagal Diproses",
      tone: "danger",
    };
  }
  if (proc === "rejected") {
    return {
      stateKey: "failed",
      label: "Ditolak",
      tone: "danger",
    };
  }
  if (proc === "uploaded" || proc === "validating" || proc === "processing") {
    return {
      stateKey: "in_progress",
      label: "Proses Berlangsung",
      tone: "info",
    };
  }
  if (doc.duplicate_status === "suspected") {
    return {
      stateKey: "action_required",
      label: "Perlu Cek Duplikat",
      tone: "warning",
    };
  }
  if (proc === "extracted" || proc === "needs_review") {
    return {
      stateKey: "awaiting_review",
      label: "Menunggu Pemeriksaan",
      tone: "warning",
    };
  }
  if (proc === "approved") {
    if (downstream === "posted_to_inventory") {
      return {
        stateKey: "saved",
        label: "Berhasil Disimpan (Stok)",
        tone: "success",
      };
    }
    if (downstream === "posted_to_consignment") {
      return {
        stateKey: "saved",
        label: "Berhasil Disimpan (Konsinyasi)",
        tone: "success",
      };
    }
    if (doc.downstream_reference_type === "expense") {
      return {
        stateKey: "saved",
        label: "Berhasil Disimpan (Pengeluaran)",
        tone: "success",
      };
    }
    if (downstream === "ready_for_expense_phase11") {
      return {
        stateKey: "ready_to_confirm",
        label: "Siap Dikonfirmasi ke Pengeluaran",
        tone: "info",
      };
    }
    return {
      stateKey: "action_required",
      label: "Disetujui — Belum Masuk Stok",
      tone: "warning",
    };
  }
  return {
    stateKey: "empty",
    label: "Belum Ada Data",
    tone: "neutral",
  };
}
