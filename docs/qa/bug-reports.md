# Defect & Bug Reports — Kulakan Phase 15 QA

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Total Defect Ditemukan:** 5 (`0 Critical`, `2 High`, `2 Medium`, `1 Low`)  
**Status Akhir:** **5 Fixed & Verified (`0 Unresolved`)**

---

## 1. Ringkasan Tabel Defect

| Bug ID | Judul Singkat | Severity | Kategori | Modul Terdampak | Status | Verifikasi Pasca-Perbaikan |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **BUG-001** | Dokumen OCR berstatus `extracted` tidak dapat diedit/disetujui di UI + side-effect `URL.createObjectURL` & mismatch tipe respons approve | **High** | Functional Defect | Frontend OCR (`OcrFeature.tsx`, `ocr.service.ts`) | **Fixed & Verified** | Vitest `phase15-qa-reliability.test.tsx` + Live Chromium `/ocr` |
| **BUG-002** | Handoff UI OCR → Cashbook (Pengeluaran) belum tersedia + lencana status mentah `ready_for_expense_phase11` | **High** | Integration Defect | Frontend OCR & Financial (`financial.service.ts`, `OcrFeature.tsx`) | **Fixed & Verified** | Vitest `phase15-qa-reliability.test.tsx` + Live Chromium `/ocr` (`EXP-20261129-AC1CCF8E`) |
| **BUG-003** | Prioritas URL gambar QR eksternal di atas QR lokal menyebabkan gambar QRIS gagal muat pada jaringan terbatas/mock | **Medium** | Functional / UX Defect | Frontend POS (`PosFeature.tsx`) | **Fixed & Verified** | Vitest `phase15-qa-reliability.test.tsx` + Live Chromium `/pos` (`data:image/png;base64,...`, `208×208`) |
| **BUG-004** | `MockPaymentProvider` dibuat ulang per HTTP request sehingga `/payments/{id}/status/check` dan `/cancel` gagal `HTTP 422` pada mode mock | **Medium** | Integration / Reliability Defect | Backend Payments (`app/api/v1/endpoints/payments.py`) | **Fixed & Verified** | Pytest `test_phase15_security_reliability.py` + Live Chromium `/pos` (`Periksa Status` HTTP 200) |
| **BUG-005** | Parser line-item OCR tidak mengenali satuan kemasan oleh-oleh lokal (`besek`, `toples`, `kaleng`, `kantong`, `kardus`, `porsi`) | **Low** | AI Structuring Defect | Backend OCR Structuring (`app/ai/document_structuring/parser.py`) | **Fixed & Verified** | Benchmark AI Phase 15 (`varied_supplier_layout` `75% → 100%`, overall Product Matching `90.48% → 95.24%`) |

---

## 2. Detail Lengkap Setiap Defect

### BUG-001 — Dokumen OCR berstatus `extracted` terkunci dari verifikasi & persetujuan di UI
- **Severity:** High
- **Kategori:** Functional Defect (FR-022 OCR Data Verification)
- **Berkas Terdampak:**
  - `frontend/src/features/ocr/OcrFeature.tsx`
  - `frontend/src/services/ocr.service.ts`
- **Langkah Reproduksi (Sebelum Perbaikan):**
  1. Masuk sebagai Store Administrator (`admin`) dan buka `/ocr`.
  2. Unggah nota cetak berkualitas baik yang selesai diekstraksi dengan status backend `extracted` (tanpa flag `needs_review`).
  3. Amati form verifikasi dan tombol tindakan (`Setujui`, `Tolak`).
- **Bukti Kegagalan (Sebelum Perbaikan):**
  - `OcrFeature.tsx` hanya memeriksa `processing_status === "needs_review"` untuk menentukan `isReviewable`, padahal backend mendefinisikan `EDITABLE_REVIEW_DOCUMENT_STATUSES = {EXTRACTED, NEEDS_REVIEW}`. Akibatnya, nota bersih justru terkunci dan tidak bisa disetujui.
  - Selain itu ditemukan side-effect pemanggilan `URL.createObjectURL` di dalam state updater React serta ketidakcocokan tipe TypeScript pada `ocrService.approveDocument` (tidak cocok dengan skema `OCRStructuredExtractionResponse` di OpenAPI).
- **Analisis Akar Masalah (Root Cause):** Ketidakcocokan state machine frontend terhadap dua status reviewable backend (`extracted` dan `needs_review`), ditambah kontrak tipe klien yang tertinggal dari skema OpenAPI terbaru.
- **Perbaikan yang Diterapkan:**
  - Memperluas kondisi `isReviewable` pada `OcrFeature.tsx` untuk mencakup `processing_status === "extracted" || processing_status === "needs_review"`.
  - Memindahkan pembuatan/pembersihan object URL keluar dari state updater React (`useEffect` cleanup).
  - Menyelaraskan tipe kembalian `ocrService.approveDocument` menjadi `Promise<OCRStructuredExtractionResponse>`.
- **Validasi Pasca-Perbaikan:**
  - Unit test baru di `frontend/tests/unit/phase15-qa-reliability.test.tsx` memverifikasi dokumen `extracted` dapat diedit & disetujui → **Pass**.
  - Live Chromium E2E: unggah `nota_kemasan_qa.png` → edit total ke `36000` → klik Setujui → berhasil berubah ke `approved` → **Pass**.

---

### BUG-002 — Tidak adanya alur UI untuk mencatat nota OCR disetujui ke Pengeluaran (Cashbook)
- **Severity:** High
- **Kategori:** Integration Defect (PRD §20.1 Integrasi #5: OCR → Cashbook, FR-022 & FR-029)
- **Berkas Terdampak:**
  - `frontend/src/services/financial.service.ts`
  - `frontend/src/features/ocr/OcrFeature.tsx`
- **Langkah Reproduksi (Sebelum Perbaikan):**
  1. Unggah dan setujui dokumen `expense_receipt` di `/ocr`.
  2. Cari tombol atau mekanisme untuk mengirim nota yang sudah diverifikasi tersebut ke catatan pengeluaran operasional.
- **Bukti Kegagalan (Sebelum Perbaikan):**
  - Endpoint backend `POST /api/v1/financial/expenses/from-ocr/{ocr_document_id}` sudah tersedia dan lolos uji backend, tetapi `financial.service.ts` belum memiliki method `createExpenseFromOcr` dan `OcrFeature.tsx` tidak menampilkan panel pencatatan pengeluaran.
  - Status downstream hanya menampilkan string mentah internal `ready_for_expense_phase11` bahkan setelah dokumen tercatat ke pengeluaran.
- **Analisis Akar Masalah (Root Cause):** Integrasi UI antara modul OCR (Phase 10) dan modul Financial Expense Recording (Phase 11) belum tersambung pada fase integrasi frontend.
- **Perbaikan yang Diterapkan:**
  - Menambahkan `createExpenseFromOcr(ocrDocumentId, payload)` pada `frontend/src/services/financial.service.ts`.
  - Menambahkan panel aksi `Catat ke Pengeluaran` pada `OcrFeature.tsx` khusus untuk dokumen `expense_receipt` yang sudah `approved`, diproteksi izin `expenses:manage`, serta menampilkan lencana Bahasa Indonesia (`Siap Dicatat ke Pengeluaran` / `Tercatat di Pengeluaran` saat `downstream_reference_type === "expense"`).
- **Validasi Pasca-Perbaikan:**
  - Unit test baru di `frontend/tests/unit/phase15-qa-reliability.test.tsx` memverifikasi tombol, pemanggilan API `createExpenseFromOcr`, dan pembaruan lencana → **Pass**.
  - Live Chromium E2E: klik `Catat ke Pengeluaran` → menghasilkan `EXP-20261129-AC1CCF8E` dan lencana `Tercatat di Pengeluaran` serta langsung masuk ke `/dashboard` (`Pengeluaran Rp 36.000`) → **Pass**.

---

### BUG-003 — Gambar QRIS rusak ketika URL gambar QR eksternal tidak dapat diakses
- **Severity:** Medium
- **Kategori:** Functional / UX Defect (FR-010 Dynamic QRIS Generation)
- **Berkas Terdampak:**
  - `frontend/src/features/pos/PosFeature.tsx`
- **Langkah Reproduksi (Sebelum Perbaikan):**
  1. Konfirmasi pesanan di `/pos` dan buat Dynamic QRIS dalam lingkungan lokal/mock atau jaringan tanpa akses langsung ke host CDN eksternal Midtrans.
  2. Amati elemen `<img>` QRIS di layar pembayaran kasir.
- **Bukti Kegagalan (Sebelum Perbaikan):**
  - `PosFeature.tsx` mendahulukan `payment.active_attempt?.qr_code_url` dibandingkan `renderedQrDataUrl` (yang sudah di-render secara lokal dari string EMVCo QRIS). Ketika URL eksternal adalah URL sandbox/mock atau terblokir jaringan lokal, browser gagal memuat gambar QR.
- **Analisis Akar Masalah (Root Cause):** Urutan fallback sumber gambar `src` terbalik (`qr_code_url ?? renderedQrDataUrl` alih-alih memprioritaskan hasil render lokal deterministik dari payload EMVCo).
- **Perbaikan yang Diterapkan:**
  - Membalik prioritas menjadi `renderedQrDataUrl ?? payment.active_attempt?.qr_code_url` sehingga data URL QR lokal yang dirender dari string QRIS valid selalu ditampilkan lebih dulu, dengan URL eksternal sebagai fallback.
- **Validasi Pasca-Perbaikan:**
  - Unit test di `frontend/tests/unit/phase15-qa-reliability.test.tsx` memverifikasi `renderedQrDataUrl` menjadi `src` utama → **Pass**.
  - Live Chromium E2E: elemen QRIS merender `data:image/png;base64,...` dengan dimensi `208×208` px secara instan → **Pass**.

---

### BUG-004 — Kegagalan `HTTP 422` pada pengecekan status & pembatalan pembayaran dalam mode `MockPaymentProvider`
- **Severity:** Medium
- **Kategori:** Integration / Reliability Defect (FR-011 Payment Status Verification)
- **Berkas Terdampak:**
  - `backend/app/api/v1/endpoints/payments.py`
- **Langkah Reproduksi (Sebelum Perbaikan):**
  1. Jalankan backend dengan `MIDTRANS_PROVIDER=mock`.
  2. Buat QRIS pembayaran melalui `POST /api/v1/payments/qris`.
  3. Panggil `POST /api/v1/payments/{payment_id}/status/check` atau klik `Periksa Status` di `/pos`.
- **Bukti Kegagalan (Sebelum Perbaikan):**
  - Endpoint mengembalikan `HTTP 422 PAYMENT_VERIFICATION_MISMATCH` dengan pesan `404 Transaction doesn't exist` dari provider mock.
- **Analisis Akar Masalah (Root Cause):** Dependency `get_payment_provider` membuat instance `MockPaymentProvider()` kosong baru di setiap HTTP request, sehingga state transaksi yang baru dibuat pada request `POST /payments/qris` hilang pada request `status/check` berikutnya.
- **Perbaikan yang Diterapkan:**
  - Menyimpan dan menggunakan kembali instance `MockPaymentProvider` non-produksi pada `request.app.state._mock_payment_provider`, tanpa mengubah perilaku provider produksi Midtrans live.
- **Validasi Pasca-Perbaikan:**
  - Regression test khusus di `backend/tests/integration/test_phase15_security_reliability.py` memverifikasi `create QRIS → status/check → cancel` sukses HTTP 200 lintas request → **Pass**.
  - Live Chromium E2E: klik `Periksa Status` saat pending mengembalikan HTTP 200 dengan status `pending` secara konsisten → **Pass**.

---

### BUG-005 — Parser OCR line-item gagal mengenali satuan kemasan oleh-oleh tradisional Indonesia
- **Severity:** Low
- **Kategori:** AI Document Structuring Defect (FR-021 Structured Data Extraction)
- **Berkas Terdampak:**
  - `backend/app/ai/document_structuring/parser.py`
- **Langkah Reproduksi (Sebelum Perbaikan):**
  1. Jalankan ekstraksi terstruktur pada nota pemasok dengan format variasi lokal (`LY-03`): `"10 besek Geplak Bantul @ 18.000 = 180.000"`.
  2. Periksa hasil `item_name` dan pencocokan katalog produk.
- **Bukti Kegagalan (Sebelum Perbaikan):**
  - Regex daftar satuan pada parser tidak mencantumkan `besek`, `toples`, `kaleng`, `kantong`, `kardus`, dan `porsi`, sehingga kata `"besek"` ikut terbaca sebagai bagian nama produk (`"besek Geplak Bantul"`), menyebabkan product matching pada kasus `LY-03` gagal (akurasi irisan `varied_supplier_layout` hanya `75.00%`, overall `90.48%`).
- **Analisis Akar Masalah (Root Cause):** Kosakata satuan kemasan UMKM lokal/toko oleh-oleh belum lengkap pada daftar token unit regex parser.
- **Perbaikan yang Diterapkan:**
  - Menambahkan satuan kemasan Indonesia (`besek`, `toples`, `kaleng`, `kantong`, `kardus`, `porsi`) ke pola ekspresi reguler line-item parser OCR.
- **Validasi Pasca-Perbaikan:**
  - Re-run `phase15_ai_benchmark.py` (20 nota / 5 kondisi): `LY-03` kini cocok akurat ke `Geplak Bantul`; irisan `varied_supplier_layout` naik `75.00% → 100.00%` dan akurasi *Product Matching* keseluruhan OCR naik `90.48% → 95.24%` tanpa regresi pada kasus uji lain → **Pass**.

---

## 3. Catatan Observasi Non-Defect (Optimization Backlog Phase 16)
- **OPT-001 (Performance Observation):** `GET /api/v1/dashboard/overview` mengeksekusi `31` query SQL (`58.49 ms` pada SQLite lokal). Meskipun lulus jauh di bawah batas PRD pada lokal, pada database cloud Supabase PostgreSQL dengan latensi jaringan `10–30 ms` per RTT hal ini berpotensi menambah `300–900 ms`. Direkomendasikan konsolidasi query agregasi atau short-TTL caching pada Phase 16.
