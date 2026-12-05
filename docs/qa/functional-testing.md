# Functional Testing Report — Kulakan (Phase 15 — STEP 3)

**Dokumen:** Laporan Pengujian Fungsional per Modul (`FR-001` – `FR-038`)  
**Tanggal:** 2026-12-05  

---

## Ringkasan Hasil Pengujian Fungsional

| # | Modul (STEP 3) | Cakupan Requirement | Status Pengujian | Catatan & Defect Terkait |
|---|---|---|---|---|
| 3.1 | Authentication & RBAC | `FR-001`, `FR-002` | **Pass** | Login valid/invalid, logout revokasi sesi, session restoration via cookie + CSRF, expiry JWT, 5 peran RBAC lulus di unit, API, dan browser. |
| 3.2 | Product Catalog & Aliases | `FR-003`, `FR-004` | **Pass** | CRUD produk & alias, validasi duplikat/harga/kategori/satuan, soft-deactivation (produk nonaktif diblokir dari POS), pencarian, filter, pagination lulus. |
| 3.3 | Supplier & Consignment | `FR-013`–`FR-018` | **Pass** | Registrasi & profil pemasok, generate/revoke/scan QR, perjanjian bagi hasil, penerimaan konsinyasi + nota digital + batch, transparansi portal pemasok lulus. |
| 3.4 | Inventory & FEFO | `FR-024`–`FR-027` | **Pass** | Pencatatan batch (`consignment` & `store_owned`), penambahan/pengurangan stok, `StockMovement`, adjustment beralasan, near-expiry, expired exclusion, dan produk tanpa tanggal kedaluwarsa (`unknown_needs_inspection`/`not_applicable`) lulus. |
| 3.5 | Voice POS | `FR-005`–`FR-009` | **Pass (Mock ASR)** | Perekaman/unggah audio, validasi MIME/ukuran, STT (mock), ekstraksi produk & kuantitas, pencocokan katalog/alias, penanganan `AMBIGUOUS` & `NOT_FOUND`, pembuatan/edit/konfirmasi keranjang lulus. *(Whisper live: Blocked).* |
| 3.6 | Payment (Dynamic QRIS) | `FR-010`–`FR-012` | **Pass (After Fix — Mock/Sim)** | Checkout, QRIS generation, pending/success/failed/expired, webhook verification & replay, retry, dan recovery timeout lulus penuh pasca-perbaikan **BUG-003** & **BUG-004**. *(Midtrans Sandbox live key: Blocked).* |
| 3.7 | Vision OCR | `FR-019`–`FR-023` | **Pass (After Fix — Mock OCR)** | Upload & validasi OpenCV, ekstraksi teks & strukturasi, confidence/arithmetic warning, koreksi manual (raw immutable), duplicate warning, verifikasi & approval lulus penuh pasca-perbaikan **BUG-001**, **BUG-002**, & **BUG-005**. *(PaddleOCR/Tesseract live: Blocked).* |
| 3.8 | Financial Reporting & Settlement | `FR-028`–`FR-033` | **Pass** | Daily sales summary, filter periode, expense recording (manual & dari OCR), pemisahan Gross/Net Sales, COGS, Gross Profit, Net Profit Estimate, perhitungan bagi hasil konsinyasi, review settlement, persetujuan Pemilik Toko, riwayat revisi, ekspor CSV & PDF lulus. |
| 3.9 | Dashboard & Notification | `FR-034`–`FR-036` | **Pass** | Seluruh 8 metrik FR-034, alert kedaluwarsa & stok kritis, unread count, mark-as-read, resolusi, dan anti-duplikasi notifikasi lulus. |
| 3.10 | Activity Logging (Audit Trail) | `FR-037`, `FR-038` | **Pass** | Seluruh 8 aktivitas wajib STEP 3.10 terverifikasi menghasilkan record `AuditLog` append-only di DB dan tampil di `/settings`. |

---

## Detail Verifikasi Khusus STEP 3.10 (Audit Logging)

Seluruh 8 kategori aktivitas wajib pada STEP 3.10 diverifikasi secara otomatis pada `backend/tests/integration/test_phase15_e2e_qa.py` dan secara visual di halaman `/settings` pada Chromium:

| Aktivitas Wajib PRD / STEP 3.10 | Action Key Aktual di `audit_logs` | Terverifikasi |
|---|---|---|
| Transaksi dibuat | `pos_order.confirmed` (plus `pos_cart.created` / `pos_cart.created_from_voice`) | **Pass** |
| Transaksi diubah | `pos_cart.item_updated` (plus `pos_cart.item_added` / `pos_cart.item_removed`) | **Pass** |
| Harga produk diubah | `product.price_changed` (dengan `previous_value` & `new_value`) | **Pass** |
| Barang diterima | `consignment_receipt.confirmed` & `inventory_batch.created` | **Pass** |
| Stok disesuaikan | `inventory_adjustment.recorded` | **Pass** |
| Dokumen diproses | `ocr_document.uploaded`, `ocr_document.extracted`, `ocr_document.fields_corrected`, `ocr_document.approved` | **Pass** |
| Laporan disetujui | `financial_report.approved` (plus `financial_report.prepared`, `financial_report.submitted`, `financial_report.exported`) | **Pass** |
| Ketentuan bagi hasil diubah | `consignment_agreement.updated` (plus `consignment_agreement.approved`) | **Pass** |

---

## Catatan Pembatasan Fungsional yang Ditemukan

1. **Pembayaran Tunai (Cash POS):** Sesuai desain backend Phase 8–9, finalisasi transaksi POS melalui HTTP API dilakukan lewat verifikasi Midtrans Dynamic QRIS; tidak terdapat endpoint settlement tunai terpisah di POS (didokumentasikan secara transparan pada *Known Limitations*).
2. **Akses UI Ditolak (RBAC Route Guard):** Pada browser QA, navigasi langsung Kasir/Pemasok ke rute terlarang (mis. `/reports`) diblokir secara aman dengan tampilan inline *"Anda Tidak Memiliki Akses ke Halaman Ini"* (tanpa memanggil API terlarang maupun membocorkan data), sambil tetap berada di URL asal — perilaku aman ini konsisten dengan desain `RouteGuard` Phase 13.
