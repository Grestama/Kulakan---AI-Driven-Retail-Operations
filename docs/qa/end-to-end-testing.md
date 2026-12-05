# End-to-End Testing Report — Kulakan (Phase 15 — STEP 5)

**Dokumen:** Laporan Pengujian End-to-End 9 Acceptance Scenarios (PRD Section 20.3)  
**Tanggal:** 2026-12-05  
**Metode Verifikasi:** Kombinasi pengujian E2E backend otomatis (`backend/tests/integration/test_phase15_e2e_qa.py`) dan pengujian *Live Full-Stack Chromium Browser* (`http://localhost:3000` + `http://localhost:8000` dengan database SQLite QA terisolasi).  

---

## Ringkasan 9 Acceptance Scenarios (PRD §20.3)

| Skenario | Nama Skenario PRD §20.3 | Verifikasi API E2E | Verifikasi Live Browser | Status Akhir |
|---|---|---|---|---|
| **Scenario 1** | Successful Voice Transaction | **Pass** | **Pass** | **Pass** |
| **Scenario 2** | Ambiguous Voice Input | **Pass** | **Pass (Unit/RTL)** | **Pass** |
| **Scenario 3** | Successful Supplier Registration | **Pass** | **Pass** | **Pass** |
| **Scenario 4** | Successful Consignment Receipt | **Pass** | **Pass** | **Pass** |
| **Scenario 5** | Successful OCR Processing | **Pass** | **Pass** | **Pass** |
| **Scenario 6** | OCR Low Confidence | **Pass** | **Pass (API & Guard)** | **Pass** |
| **Scenario 7** | Expiry Monitoring | **Pass** | **Pass** | **Pass** |
| **Scenario 8** | Payment Notification Duplicate | **Pass** | **Pass** | **Pass** |
| **Scenario 9** | Daily Closing | **Pass** | **Pass** | **Pass** |

---

## Catatan Rinci per Skenario

### Scenario 1 — Successful Voice Transaction
- **Prasyarat & Data Uji:** Kasir login (`kasir@kulakan.id`); produk aktif `Bakpia Original` (`Rp 25.000`, stok 6 near-expiry + 12 fresh) & `Keripik Singkong` (`Rp 15.000`, stok 20); berkas audio `order_suara_qa.wav` (Browser) dan `"Masukkan dua bakpia kijo dan tiga kripik tempe"` (Pytest).
- **Langkah Eksekusi:** Login kasir → unggah audio di `/pos` → periksa hasil ekstraksi AI → masukkan ke keranjang → konfirmasi checkout FEFO → tampilkan Dynamic QRIS (`208x208` px lokal) → kirim webhook Midtrans SHA-512 `settlement` → klik `Periksa Status` → buka `Lihat Struk Resmi`.
- **Hasil Aktual & State Database:**
  - Browser: Order `KUL-ORD-20261205-A50D6BE3` (`Rp 95.000`), `payment_status = paid`, `sale.status = paid`, stok `BCH-LIVE-NEAR-01` turun `6 -> 4` kotak, `BCH-LIVE-OWN-01` turun `20 -> 17` bungkus, struk final `Rp 95.000` terbuka.
  - Pytest: Order `Rp 160.000` (4 Bakpia + 3 Keripik Tempe), `stock_deduction_status = deducted`, tepat 2 baris `StockMovement` (`total = -7`), `receipt_type = final`.
- **Status:** **Pass**

### Scenario 2 — Ambiguous Voice Input
- **Prasyarat & Data Uji:** Dua produk mengandung kata `"Bakpia"` (`Bakpia Kacang Hijau` dan `Bakpia Cokelat`); transkrip `"Masukkan dua bakpia"`.
- **Langkah Eksekusi:** Kirim audio ke `POST /api/v1/voice/process` → periksa kandidat → coba kirim langsung item `AMBIGUOUS` tanpa resolusi ke `POST /api/v1/pos/carts/from-voice` (dan klik `Masukkan ke Keranjang` di `PosFeature` tanpa memilih kandidat).
- **Hasil Aktual & State Database:** Backend mengembalikan `status = NEEDS_CONFIRMATION`, `match_status = AMBIGUOUS`, `ready_for_cart_draft = False`, `len(candidates) >= 2`. Permintaan cart tanpa resolusi ditolak `HTTP 422`; UI tidak memanggil `createCartFromVoice`; nol baris `Sale` tercipta.
- **Status:** **Pass**

### Scenario 3 — Successful Supplier Registration
- **Prasyarat & Data Uji:** Store Owner mendaftarkan `Bakpia Pathok Sentosa` (`SUP-QA-001` / `SUP-BP-01`), menautkan akun portal, menyetujui perjanjian bagi hasil 80/20, dan menerbitkan QR identitas.
- **Langkah Eksekusi:** `POST /api/v1/suppliers` → `POST /qr/generate` → `POST /api/v1/suppliers/qr/scan` (API & Browser `/consignment`).
- **Hasil Aktual & State Database:** Payload opaque `KULAKAN:SUPPLIER:V1:vSz2GnjfDUJ6e1uqurbO_1YUX7iIkUA-` tersimpan pada `supplier_qr_identities` (aktif tunggal per pemasok) dan memetakan tepat ke `Bakpia Pathok Sentosa (SUP-BP-01)`.
- **Status:** **Pass**

### Scenario 4 — Successful Consignment Receipt
- **Prasyarat & Data Uji:** QR pemasok terpindai; Admin mencatat penerimaan 2 batch Bakpia (`BCH-NEAR-EXP-01` qty 6, `+3 hari`; `BCH-FRESH-02` qty 10, `+20 hari`).
- **Langkah Eksekusi:** Buat draft nota konsinyasi → konfirmasi nota (`POST /consignment/receipts/{id}/confirm`) → cek `/inventory/batches` & riwayat penerimaan.
- **Hasil Aktual & State Database:** `consignment_receipts.status = confirmed`, `inventory_posting_status = posted`; 2 baris `inventory_batches` tercipta otomatis dengan relasi `consignment_receipt_id` & `supplier_id`; audit `consignment_receipt.confirmed` tercatat.
- **Status:** **Pass**

### Scenario 5 — Successful OCR Processing
- **Prasyarat & Data Uji:** Admin login; gambar nota pengeluaran `nota_kemasan_qa.png` (`Rp 35.000`).
- **Langkah Eksekusi:** Unggah di `/ocr` dengan tipe `expense_receipt` → `Proses OCR Sekarang` → koreksi total ke `Rp 36.000` (`Simpan Koreksi`) → verifikasi `/raw` tetap menyimpan `35.000` → klik `Setujui Hasil Verifikasi` → klik `Catat ke Pengeluaran`.
- **Hasil Aktual & State Database:** Status dokumen `approved`; `ocr_revision_histories` mencatat diff koreksi; `expenses` bertambah 1 baris resmi (`EXP-20261129-AC1CCF8E`, `Rp 36.000`); badge UI berubah menjadi `Tercatat di Pengeluaran`.
- **Status:** **Pass (After BUG-001 & BUG-002 Fix)**

### Scenario 6 — OCR Low Confidence
- **Prasyarat & Data Uji:** Hasil OCR terdegradasi (`overall_confidence = 0.31`, teks `"Nota ??? [buram]\nBakpia ??? ???\nTotal: ???"`).
- **Langkah Eksekusi:** Upload & proses dokumen → periksa status ekstraksi dan tabel `expenses`.
- **Hasil Aktual & State Database:** `processing_status = needs_review`, `effective_grand_total = None` (sistem tidak mengarang angka yang tidak terbaca), jumlah baris `expenses` tidak bertambah.
- **Status:** **Pass**

### Scenario 7 — Expiry Monitoring
- **Prasyarat & Data Uji:** Satu batch sudah kedaluwarsa (`BCH-EXPIRED-QA-000` / `BCH-LIVE-EXPIRED-00`, `-1 hari`, `status=expired`) dan satu batch mendekati kedaluwarsa (`+3 hari`).
- **Langkah Eksekusi:** Buka `/dashboard/expiry-summary` dan `/inventory` → jalankan transaksi penjualan lunas → periksa sisa stok kedua batch.
- **Hasil Aktual & State Database:** Kedua batch tampil pada peringatan kedaluwarsa (`DateTapeLabel` `Lewat 1 hari / Kedaluwarsa` & `3 hari lagi / Layak Jual`). Penjualan FEFO memotong batch `+3 hari` dan tidak pernah mengalokasikan batch `expired` (tetap `5/5` di pytest, `4/4` di Browser).
- **Status:** **Pass**

### Scenario 8 — Payment Notification Duplicate
- **Prasyarat & Data Uji:** Payload webhook Midtrans SHA-512 sah untuk transaksi yang sama dikirim berulang (2x di Browser, 3x serial di pytest E2E, dan 8 thread paralel di benchmark konkurensi).
- **Langkah Eksekusi:** `POST /api/v1/payments/webhooks/midtrans` berulang dengan `order_id`, `transaction_id`, `status_code=200`, `transaction_status=settlement` identik.
- **Hasil Aktual & State Database:** Permintaan pertama memproses `paid` & memotong stok 1x; seluruh replay mengembalikan HTTP 200 `{duplicate: true, processing_status: "ignored_duplicate"}`; nol transaksi baru dan nol pemotongan stok kedua di `stock_movements`.
- **Status:** **Pass**

### Scenario 9 — Daily Closing
- **Prasyarat & Data Uji:** Penjualan lunas (konsinyasi + milik toko) dan pengeluaran terverifikasi dari OCR sudah tercatat.
- **Langkah Eksekusi:** Pemilik Toko membuka `/reports` → susun laporan harian → periksa omzet, pengeluaran, estimasi laba, dan hak bagi hasil pemasok → ajukan & setujui laporan → verifikasi ekspor CSV/PDF dan visibilitas statement di Portal Pemasok.
- **Hasil Aktual & State Database:**
  - Pytest: `gross_sales = Rp 160.000`, `store_owned_cogs = Rp 30.000`, `supplier_entitlement_total = Rp 80.000`, `store_consignment_commission = Rp 20.000`, `gross_profit = Rp 50.000`, `total_operating_expenses = Rp 36.000`, `estimated_net_profit = Rp 14.000`.
  - Browser: Laporan `FIN-20261205-E40A6A22` disetujui (`Disetujui Pemilik`); Pemasok A melihat tepat `STL-20261205-A2D84066` senilai `Rp 40.000` di `/supplier-portal`.
- **Status:** **Pass**
