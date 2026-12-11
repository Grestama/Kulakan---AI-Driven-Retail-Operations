# Phase 3 — Smart Receipt Processing & OCR Enhancement Test Results

**Tanggal Pengujian:** 2026-12-09  
**Lingkup:** Backend Smart Receipt Parser, OpenCV Quality/Preprocessing, Purchase Module & OCR Verification Workflow, Migrasi Alembic `20261209_0013` (SQLite terisolasi), dan Frontend Receipt Review & Manual Fallback UI.

> **Status Dataset Lapangan Nyata:** **0 nota fisik lapangan nyata diuji pada Phase 3** (`live_field_dataset_verified = false`). Semua pengujian parsing menggunakan input OCR sintetis deterministik (`MockOCRProvider` / `OCRProviderResult`) dan citra PNG sintetis yang dirender lewat Pillow/OpenCV. Evaluasi akurasi berbasis dataset nyata (target 30 nota fisik beragam kondisi) serta kalibrasi threshold confidence merupakan cakupan **Phase 4** — oleh karena itu dokumen ini **tidak mengklaim persentase akurasi OCR lapangan**.

---

## 1. Ringkasan Eksekusi Suite Terakhir (Setelah Edit Terakhir)

### Backend (`backend/.venv`)
- `.\.venv\Scripts\ruff.exe check app tests` → **Exit 0 (`All checks passed!`)**
- `.\.venv\Scripts\pytest.exe -m unit -q` (SQLite terisolasi) → **Exit 0 (`184 passed, 43 deselected, 2 warnings in 70.86s`)**, mencakup:
  - `tests/unit/test_phase3_smart_receipt.py` (**11 passed** — seluruh skenario Phase 3)
  - `tests/unit/test_database.py` (memverifikasi metadata ORM & seluruh siklus upgrade/downgrade Alembic `20261209_0013` pada SQLite)
  - `tests/unit/test_ocr_structuring_and_matching.py` dan seluruh unit test modul lain
- `.\.venv\Scripts\pytest.exe tests/integration/test_ocr_api.py -q` (SQLite terisolasi) → **Exit 0 (`3 passed, 1 warning in 5.45s`)**

### Frontend (`frontend/`)
- `npx tsc --noEmit` → **Exit 0** (0 error TypeScript)
- `npm run lint` (`eslint .`) → **Exit 0** (0 error, 0 warning)
- `npx vitest run` → **Exit 0 (`16 passed` file, `80 passed` test dalam `16.63s`)**, termasuk:
  - `tests/unit/phase3-receipt-review.test.tsx` (**3 passed**)
  - `tests/unit/phase2-scope-refinement.test.tsx`, `tests/unit/phase15-qa-reliability.test.tsx`, `tests/unit/phase17-experience.test.tsx` (seluruh regresi OCR tetap hijau)
- `npm run build` (`next build`, Next.js 15.5.29) → **Exit 0** (kompilasi sukses, 21 static pages)

---

## 2. Skenario Uji Sintetis Section L (`backend/tests/unit/test_phase3_smart_receipt.py`)

| # | Skenario Section L | Test Function | Kondisi & Output Aktual | Status |
|---|---|---|---|---|
| 1 | Nota cetak rapi + satuan + diskon, pajak/PPN, biaya tambahan | `test_parser_scenario_1_clean_printed_receipt_with_units_and_charges` | Mengekstrak `supplier_name="CV Sumber Makmur"`, `store_info`, `document_number`, `transaction_date`, `discount_amount=5000.00`, `tax_amount=20900.00`, `additional_fee_amount=10000.00`, `unit="kg"`, `arithmetic_valid=True`, `explicit_expiry_date=None`. | **PASS** |
| 2 | Nota panjang multi-item (15 baris item) | `test_parser_scenario_2_long_15_item_receipt` | Ke-15 item terekstrak utuh tanpa pemotongan; `computed_items_sum == 1200000.00`, `arithmetic_valid=True`. | **PASS** |
| 3 | Nota rapat dengan simbol mepet (`5kg@12.000=60.000`, `3dus x 40.000 = 120.000`) | `test_parser_scenario_3_dense_receipt_tight_symbols` | Terurai benar menjadi nama produk, `quantity`, `unit` (`kg`, `dus`), `unit_price`, dan `line_total`; `arithmetic_valid=True`. | **PASS** |
| 4 | Format variatif (leading qty + alias satuan `bks`→`bungkus`, `klg`→`kaleng`) | `test_parser_scenario_4_leading_qty_and_unit_aliases` | Pola leading quantity mengenali `4 bks` dan `2 klg` lalu menormalkan satuan menjadi `bungkus` dan `kaleng`. | **PASS** |
| 5 | Gambar blur & kontras rendah | `test_preprocessing_scenario_5_blurry_rejection_and_low_contrast_enhancement` | Citra blur (`blur_kernel=21`) ditandai `UNREADABLE` dengan kode `IMAGE_TOO_BLURRY`; citra kontras rendah melalui `grayscale_conversion` & `clahe_contrast_enhancement` pada `ImagePreprocessingEngine`. | **PASS** |
| 6 | Field opsional hilang (tanpa supplier/nomor/tanggal/harga) | `test_parser_scenario_6_missing_optional_header_and_price_never_fabricated` | Header opsional tetap `None`; baris `"Telur Ayam 30 butir"` terparsing dengan `unit="butir"`, `unit_price=None`, `line_total=None` tanpa mengarang harga. | **PASS** |
| 7 | Teks tidak terbaca (`???`, `[buram]`) & kuantitas pecahan (`1.5 kg`) | `test_parser_scenario_7_unreadable_tokens_and_fractional_qty_flagged` | Baris `[buram]` ditandai `UNREADABLE`; baris `1.5 kg` ditandai `AMBIGUOUS` dengan `quantity=None` (tidak dibulatkan diam-diam). | **PASS** |
| 8 | Pemisahan ketat `transaction_date` vs `expiry_date` (`ED:`/`EXP:`) | `test_parser_scenario_8_explicit_expiry_strictly_separated_from_transaction_date` | Item berlabel `ED: 2027-03-15` mengisi `explicit_expiry_date=2027-03-15` (`expiry_source="ocr_explicit"`); item tanpa label `ED` tetap `None` (`expiry_source="none"`, tidak menyalin tanggal nota `2026-11-28`). | **PASS** |
| 9 | Item belum ada di katalog + edit/hapus/tambah item + Purchase & `supplier_id` | `test_ocr_to_purchase_and_supplier_inventory_batch_e2e` | Item tak terdaftar tetap `matched_product_id=None` (`not_found`); PATCH edit satuan+ED, `delete=True`, dan tambah manual `line_item_id=None` sukses; approve dengan `create_purchase_record=True` & `post_to_downstream=True` membuat 1 `Purchase` dan 2 `InventoryBatch` dengan `supplier_id` tersimpan serta `expiry_date=None` pada item tanpa ED. | **PASS** |

### Test Tambahan Backend Phase 3 (`test_phase3_smart_receipt.py`)
- `test_manual_draft_fallback_and_standalone_manual_purchase`: memverifikasi `POST /api/v1/ocr/documents/{id}/manual-draft` (transisi `uploaded` → `needs_review` dengan `ocr_provider="manual_entry"`), `POST /api/v1/purchases` + `Idempotency-Key` replay, serta isolasi tenant 403 (`store_b` dilarang membatalkan `Purchase` milik `store_a`). → **PASS**
- `test_migration_20261209_0013_upgrade_downgrade_isolated_sqlite`: memverifikasi upgrade & downgrade `20261207_0012 ↔ 20261209_0013` pada file SQLite terpisah (`DATABASE_URL` dan `DATABASE_DIRECT_URL` dioverride penuh). → **PASS**

---

## 3. Skenario Uji Frontend (`frontend/tests/unit/phase3-receipt-review.test.tsx`)

| # | Skenario Pengujian | Hasil |
|---|---|---|
| 1 | Pemilihan file foto nota, render pratinjau, muncul tombol `Ganti Foto`, `Hapus Foto`, `Unggah & Isi Manual`, dan hapus foto membersihkan pratinjau. | **PASS** |
| 2 | Review & koreksi baris item OCR (`Hasil OCR` → edit satuan → `Dikoreksi`, pilih `Status Kedaluwarsa="known"` memunculkan input `Tanggal Kedaluwarsa`, tanggal transaksi tetap terpisah dan tidak disalin ke ED, hapus baris OCR, tambah baris `Input Manual`), memverifikasi payload `PATCH` persis mengirim `unit`, `expiration_status`, `expiration_date`, `delete: true` (bukan `is_deleted`), dan `line_item_id: null`. | **PASS** |
| 3 | Jalur fallback saat OCR gagal (`Isi Manual` memanggil `ocrService.createManualDraft`) dan modal `Pembelian Manual` (`ManualPurchaseModal` memanggil `purchaseService.createPurchase`). | **PASS** |

---

## 4. Catatan Operasional Database & Lingkungan Lokal
- Paket binary eksternal `tesseract` belum terpasang di mesin pengujian lokal dan `AI_INFERENCE_ENABLED` default `false`, sehingga pengujian backend dijalankan memakai `MockOCRProvider` + `ImageQualityAssessor` + `ImagePreprocessingEngine` + `IndonesianReceiptParser`.
- Migrasi `20261209_0013_phase3_purchases_and_ocr_receipt_fields.py` serta pembaruan `infra/deployment/supabase-rls-baseline.sql` (44 tabel operasional + `alembic_version`) **belum diterapkan** ke database Supabase live. Operator perlu menjalankan backup, `alembic upgrade head`, dan menerapkan RLS policy untuk tabel `purchases` serta `purchase_items` di lingkungan staging/produksi.
