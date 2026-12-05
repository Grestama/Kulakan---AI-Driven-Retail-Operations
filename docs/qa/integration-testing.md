# Integration Testing Report — Kulakan (Phase 15 — STEP 4)

**Dokumen:** Laporan Pengujian Integrasi Antarmodul (PRD §20.1 & Integrasi Tambahan)  
**Tanggal:** 2026-12-05  
**Suite Utama:** `backend/tests/integration/test_phase15_e2e_qa.py`, 14 suite integrasi modul backend, `frontend/tests/unit/phase15-qa-reliability.test.tsx`, dan Live Chromium Browser QA.  

---

## 1. Matriks 6 Integrasi Wajib PRD Section 20.1

| # | Rantai Integrasi (PRD §20.1) | Alur yang Diuji | Hasil Verifikasi Aktual | Status |
|---|---|---|---|---|
| **1** | **Voice POS → Product Catalog** | Kasir mengunggah audio WAV (`"dua bakpia kijo dan tiga kripik tempe"` di API; `order_suara_qa.wav` di Browser) → ekstraksi item & qty → pencocokan katalog & alias → keranjang dibuat → edit qty → konfirmasi transaksi. | Nama produk cocok ke katalog resmi (`Bakpia Kacang Hijau` via alias `Bakpia Kijo`; `Bakpia Original` + `Keripik Singkong`); produk ambigu (`"dua bakpia"`) diblokir dari masuk keranjang otomatis (HTTP 422); seluruh harga dan subtotal (`Rp 160.000` API / `Rp 95.000` Browser) dihitung backend. | **Pass** |
| **2** | **Transaction → Payment Gateway** | Kasir mengonfirmasi keranjang → backend membuat order unik `awaiting_payment` → `POST /api/v1/payments/qris` → Midtrans sandbox/mock menghasilkan `gateway_order_id`, `qr_string`, `expiry_time` → frontend menampilkan QRIS. | `transaction_number` unik; nominal tepat sama dengan order terkonfirmasi (`Rp 160.000` / `Rp 95.000`); timeout gateway ditangani aman ke `reconciliation_required` tanpa menandai lunas. Pasca-perbaikan **BUG-003** & **BUG-004**, QR lokal tampil `208x208` dan `Periksa Status` bekerja konsisten. *(Koneksi jaringan Midtrans Sandbox asli: Blocked tanpa server key).* | **Pass (After Fix — Mock/Sim)** |
| **3** | **Payment → Inventory** | Order `awaiting_payment` (stok belum dipotong) → webhook Midtrans SHA-512 valid diterima → status `paid` + FEFO stock deduction atomik → replay webhook berulang → Dashboard diperbarui. | Sebelum webhook: `remaining_quantity` batch tetap utuh (`6`). Setelah webhook valid: stok dipotong tepat satu kali (`6 -> 2` API; `6 -> 4` Browser) dari batch FEFO terdekat, batch `expired` tetap utuh (`5` / `4`), `StockMovement` tercatat akurat; replay 2x (dan 8 thread paralel) menghasilkan `ignored_duplicate` dengan tepat 1 pemotongan stok. | **Pass** |
| **4** | **Supplier QR → Consignment Receiving** | Owner mendaftarkan pemasok, menyetujui perjanjian 80/20, menerbitkan QR → Admin memindai QR → mengidentifikasi `Bakpia Pathok Sentosa` → mencatat penerimaan konsinyasi → konfirmasi nota digital → batch inventori terbentuk. | Identitas pemasok terverifikasi tepat dari payload `KULAKAN:SUPPLIER:V1:...`; nota digital tersimpan (`status=confirmed`, `inventory_posting_status=posted`); batch mewarisi `supplier_id` dan `consignment_receipt_id`. | **Pass** |
| **5** | **OCR → Cashbook** | Admin mengunggah nota pengeluaran PNG → OpenCV + OCR mengekstraksi data → upaya posting sebelum approval ditolak (HTTP 409) → koreksi manual total (`35.000 -> 36.000`) → `/raw` tetap utuh (`35.000`) → Approve → `POST /financial/expenses/from-ocr/{id}` → duplikat posting ditolak (HTTP 409). | Data mentah Layer 2 terpisah permanen dari koreksi Layer 4 & snapshot Layer 5; nota belum disetujui & nota confidence rendah tidak pernah menyentuh tabel `expenses`; pasca-perbaikan **BUG-001** & **BUG-002**, alur lengkap dari upload hingga tombol `Catat ke Pengeluaran` bekerja end-to-end di Chromium (`EXP-20261129-AC1CCF8E`). | **Pass (After Fix)** |
| **6** | **Consignment Sales → Profit Sharing** | Barang konsinyasi diterima (perjanjian 80/20) → dijual & terverifikasi lunas → laporan penutupan harian disusun → hak bagi hasil dihitung dari batch konsinyasi terjual → Pemilik meninjau & menyetujui laporan → Pemasok melihat statement. | Di pytest: 4 unit Bakpia (`Rp 100.000`) menghasilkan hak pemasok `Rp 80.000` & komisi toko `Rp 20.000`, terpisah dari penjualan milik toko (`Rp 60.000`, COGS `Rp 30.000`). Di Browser: 2 unit Bakpia (`Rp 50.000`) menghasilkan `STL-20261205-A2D84066` senilai `Rp 40.000` yang tampil di Portal Pemasok tepat setelah Pemilik menyetujui laporan. | **Pass** |

---

## 2. Integrasi Lintas Modul Tambahan (STEP 4.7)

| Integrasi Tambahan | Hasil Verifikasi Aktual | Status |
|---|---|---|
| **Product Catalog → Inventory** | Produk aktif terhubung ke batch inventori; ringkasan stok di `/products` menampilkan status stok aktual (`Stok Habis` / `Stok Aman`) dari agregasi batch. | **Pass** |
| **Inventory → Dashboard** | Sisa stok layak jual, produk stok rendah, dan jumlah unit kedaluwarsa di `/dashboard/overview` konsisten dengan `/inventory/batches`. | **Pass** |
| **Inventory → Expiry Notification** | Batch mendekati kedaluwarsa (`+3 hari`) dan sudah kedaluwarsa (`-1 hari`) memunculkan alert pada `/dashboard/expiry-summary` dan notifikasi `expiry_warning`. | **Pass** |
| **Inventory → Low Stock Notification** | Produk di bawah ambang minimum (`min_stock_threshold = 8`) memicu notifikasi `low_stock` tanpa penggandaan saat sinkronisasi ulang. | **Pass** |
| **Settlement → Reconciliation Notification** | Pengajuan dan persetujuan laporan memicu notifikasi `report_approval_required` / `reconciliation_review` dan status `ready_for_settlement`. | **Pass** |
| **Financial Reporting → Dashboard** | Angka Omzet, Pengeluaran Operasional, dan Estimasi Hak Pemasok pada `/dashboard/overview` cocok 100% dengan `FinancialReport` pada periode yang sama (`Rp 160k / Rp 36k / Rp 80k` di pytest; `Rp 95k / Rp 36k / Rp 40k` di Browser periode `7 Hari`). | **Pass** |
| **Business Transactions → Audit Logging** | Seluruh mutasi kritikal (POS, Produk, Konsinyasi, Inventori, Pembayaran, OCR, Laporan) menulis baris `AuditLog` dalam transaksi yang sama. | **Pass** |
| **Authentication → All Protected APIs** | Seluruh endpoint terproteksi menolak request tanpa Bearer token valid (HTTP 401), token kedaluwarsa (401), token pasca-logout (401), dan pelanggaran izin (403). | **Pass** |
