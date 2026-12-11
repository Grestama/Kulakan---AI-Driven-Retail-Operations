# Audit Inventaris Batch, Konversi Satuan, FEFO & Migrasi Legacy (Phase 5)

**Tanggal:** 2026-12-09  
**Lingkup:** Evolusi modul inventori & pembelian existing menuju pelacakan batch penuh (*Verified Purchase*, *Verified Consignment*, *Manual Intake*, dan isolasi *Legacy Unclassified*).

---

## 1. Hasil Audit Arsitektur Inventaris Existing
- **Tabel & Model Existing:** Sistem telah memiliki `inventory_batches`, `stock_movements` (*append-only ledger*), `purchases`, dan `purchase_items` beserta layanan `InventoryReceivingService`, `InventoryAdjustmentService`, `FEFOAllocationService`, `ExpiryMonitoringService`, dan `OperationalAlertEngine`. Phase 5 **memperkaya** struktur existing tanpa membangun ulang maupun menambah tabel duplikat (baseline RLS tetap 47 tabel).
- **Celah yang Disempurnakan pada Phase 5:**
  1. `InventoryBatch` belum menyimpan referensi langsung `purchase_id`, `purchase_item_id`, `lot_sequence` (untuk pemecahan lot kedaluwarsa berbeda dalam satu baris pembelian), `origin_classification`, serta catatan satuan transaksi (`transaction_quantity`, `transaction_unit`, `unit_conversion_factor`).
  2. Konversi satuan eksak berbasis `Decimal` (serta blokir konversi massa ↔ volume tanpa densitas dan kemasan tanpa `pack_size`) sebelumnya hanya berupa pengecekan ringan di OCR confidence.
  3. Penegakan status pembelian terkonfirmasi (*only `confirmed`*), prioritas FEFO 6 tingkat beserta status kedaluwarsa hari ini (`expires_today`) & belum berlabel (`unknown_expiry`), rekonsiliasi saldo terhadap ledger `StockMovement`, serta pengaman ORM *append-only* pada `StockMovement` (`before_update` / `before_delete`).

## 2. Skema Tambahan & Strategi Migrasi ([20261209_0015](file:///c:/Users/gresn/Documents/Lomba/Kulakan%20-%20AI%20Innovation/Kulakan-ProductWeb/backend/migrations/versions/20261209_0015_phase5_batch_inventory_and_fefo.py))
- Menambah kolom non-destruktif pada `inventory_batches` (`purchase_id`, `purchase_item_id`, `lot_sequence`, `origin_classification`, `transaction_quantity`, `transaction_unit`, `unit_conversion_factor`) dan `unit_snapshot` pada `stock_movements`.
- **Backfill Data Lama (Idempoten & Tanpa Rekayasa Tanggal):**
  - Batch yang tertaut ke `purchase_items.inventory_batch_id` → ditautkan ke `purchase_id`/`purchase_item_id` dan diberi label `verified_purchase`.
  - Batch yang memiliki `consignment_receipt_id` → `verified_consignment`.
  - Batch lama tanpa pembelian maupun konsinyasi → **`legacy_unclassified`** tanpa mengarang histori pembelian dan tanpa mengubah `expiry_date = NULL`.
- **Catatan Lingkungan Live:** Migrasi `20261209_0013`–`20261209_0015` belum dijalankan pada database live Supabase PostgreSQL; seluruh pengujian migrasi dijalankan terisolasi pada SQLite sementara (`DATABASE_URL` & `DATABASE_DIRECT_URL`).

## 3. Ringkasan Endpoint Baru / Ditingkatkan
- `GET /api/v1/inventory/batches` — dukungan filter `supplier_id`, `expiry_bucket`, `origin_classification`, `received_from`, `received_to`, serta pengurutan prioritas FEFO 6 tingkat.
- `GET /api/v1/inventory/products/summary` — daftar agregat per bahan baku dengan rincian batch terurut (*zero N+1*).
- `GET /api/v1/inventory/expiry/overview` — 4 kategori peringatan (`expired`, `expires_today`, `near_expiry`, `unknown_expiry`) bebas stok kosong (`remaining_quantity > 0` default).
- `GET /api/v1/inventory/reconciliation` — audit konsistensi `SUM(stock_movements.quantity_change) == inventory_batches.remaining_quantity` beserta metrik `legacy_unclassified`.
- `POST /api/v1/purchases/{purchase_id}/post-to-inventory` — wajib `status == 'confirmed'`, mendukung pemecahan multi-lot (`item_splits`) dan `pack_size` per item secara idempoten.

## 4. Hasil Verifikasi Pasca-Implementasi
- **Backend Lint:** `ruff check app tests/unit/test_phase5_batch_inventory_fefo.py tests/unit/test_database.py` -> **All checks passed!** (exit 0).
- **Backend Unit Tests:** `pytest -m unit -q` -> **195 passed, 43 deselected, 3 warnings** in `72.27s` (seluruh test unit pada SQLite sementara, termasuk `test_phase5_batch_inventory_fefo.py` & siklus upgrade/downgrade `test_database.py`).
- **Backend Integration Tests:** `pytest tests/integration/test_inventory_api.py tests/integration/test_ocr_api.py -q` -> **5 passed, 1 warning** in `8.77s`.
- **Frontend TypeScript & Lint:** `npx tsc --noEmit` -> exit 0; `npm run lint` -> exit 0.
- **Frontend Unit Tests:** `npx vitest run` -> **18 passed (18)** test files, **84 passed (84)** tests in `18.02s`.
- **Frontend Production Build:** `npm run build` (`next build`) -> exit 0, `21/21` static/dynamic pages built.
