# Phase 13 — Procurement Intelligence & Daily Kitchen Prioritization Report

**Tanggal:** 9 Desember 2026  
**Prinsip Utama:** Aturan deterministik yang dapat dijelaskan (`Rules Calculate`), nol skor prioritas arbitrer, nol peramalan permintaan palsu, nol LLM untuk perhitungan angka.

## 1. Fitur Utama yang Diimplementasikan

1. **Prioritas Hari Ini (`GET /api/v1/procurement/daily-priorities` & `PrioritasHariIniCard.tsx`):**
   - **Pakai Dulu:** Urutan deterministik transparan berdasarkan `expiry_status` → sisa masa simpan → kuantitas → nilai perolehan (jika harga tersedia). Batch `expired` ditandai `is_usable_normally=false` dan tidak pernah disarankan untuk produksi normal. Batch `default_shelf_life_estimated` (belum dikonfirmasi) dipisahkan dari tanggal terverifikasi (`confirmed_urgent` / `confirmed_near`).
   - **Beli Dulu (Expiry-Aware untuk Besok):** Mengevaluasi setiap batch terhadap `target_date` (default = besok) sesuai kebijakan toko (`inclusive_expiry_date` atau `strict_before_expiry`). Batch kedaluwarsa, karantina, pending inspection, dan pembelian `draft`/`cancelled` dikecualikan secara eksplisit dengan rincian per batch (`batches_evaluated`). Produk tanpa batas minimum/target ditandai `requires_threshold_configuration=true`.
   - **Harga Naik:** Hanya menampilkan peringatan terbuka dengan `comparison_scope == "same_supplier"` dan `direction == "increase"`.
2. **Peringatan Kenaikan Harga Pemasok Sama (`PriceIntelligenceService`):**
   - `evaluate_price_alerts` sekarang menghasilkan `PriceChangeAlert` **khusus untuk pemasok yang sama** (`supplier_id IS NOT NULL`, `Purchase.status == 'confirmed'`, satuan terkonversi sebanding, `previous_unit_price > 0`).
   - Perbandingan lintas pemasok tetap tersedia secara read-only di `GET /api/v1/procurement/supplier-comparison/{product_id}` tanpa memicu alarm kenaikan harga palsu.
   - `GET /api/v1/procurement/price-history/{product_id}` mendukung filter `supplier_id`, `date_from`, `date_to` serta menandai `insufficient_comparison_data=true` bila pembanding pemasok sama < 2 nota.
3. **Ringkasan Harian Template Deterministik (`GET /api/v1/procurement/daily-summary`):**
   - `generated_by: "deterministic_template_engine"` (tanpa LLM).
4. **Bagikan Manual Daftar Belanja via `wa.me` (`GET /api/v1/procurement/shopping-lists/{list_id}/whatsapp-share`):**
   - Menghasilkan URL `https://wa.me/...` yang ter-encode rapi untuk dibuka manual oleh pemilik (`auto_sent=false`, `uses_whatsapp_api=false`).
   - Daftar belanja kosong ditolak dengan HTTP 422. Jika sebagian item tidak memiliki harga pembanding, total estimasi **tidak ditampilkan** agar tidak menghasilkan angka fiktif (`has_missing_prices=true`).
   - Setiap peringatan harga dan batch prioritas dilengkapi tombol **"Dasar"** (Jejak Nota).
