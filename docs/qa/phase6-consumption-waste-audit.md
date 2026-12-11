# Audit Sistem Penjualan, Inventaris, & Desain Konsumsi Bahan Baku (Phase 6)

**Tanggal:** 2026-12-09  
**Lingkup:** Audit arsitektur modul `products`, `pos`, `payments`, `inventory`, dan `financial` sebagai dasar implementasi Recipe Management (BOM + Versioning), Automatic Ingredient Consumption (FEFO), Compensating Reversal/Refund, Kitchen Waste Tracking, dan End-of-Day Stock Opname.

---

## 1. Hasil Audit Modul Penjualan & Katalog Existing (Section B)
1. **Model Katalog (`backend/app/db/models/product.py`):**
   - Menyimpan atribut inti (`id`, `store_id`, `name`, `normalized_name`, `category`, `unit`, `sale_price`, `status`, `shelf_life_days`, `min_stock_threshold`).
   - **Celah:** Belum ada pembeda apakah suatu item merupakan barang jadi jual langsung (`standard`), menu olahan berbasis resep (`menu`), atau bahan baku dapur (`ingredient`), maupun tabel resep (`recipes`, `recipe_ingredients`).
2. **Siklus Transaksi POS (`backend/app/db/models/sale.py`, `sale_item.py`, `backend/app/modules/pos/`):**
   - `Sale.status`: `draft` → `awaiting_confirmation` → `awaiting_payment` → `paid` (atau `failed`, `expired`, `cancelled`).
   - `Sale.transaction_number` bernilai `NULL` selama `draft`/`awaiting_confirmation`.
   - `Sale.stock_deduction_status` menjaga pemotongan stok hanya terjadi sekali setelah status transaksi final (`paid`) via `PaymentTransitionService.apply_verified_status` dan `StockReservationService.commit_attempt_reservations_for_paid_sale`.
   - **Keamanan Draft & Pembatalan Sebelum Bayar:** `CheckoutService.cancel_sale` hanya membolehkan pembatalan `draft`, `awaiting_confirmation`, `awaiting_payment`, `failed`, `expired` (ketika belum dibayar dan `stock_deduction_status == 'not_deducted'`).
   - **Celah:**
     - `StockValidationService` dan `StockReservationService` sebelumnya memperlakukan seluruh `SaleItem` sebagai pengurangan 1:1 terhadap `InventoryBatch` milik `product_id` tersebut. Untuk produk `menu` dengan resep, stok bahan baku berada pada bahan penyusunnya, bukan stok batch pada SKU menu.
     - Belum terdapat alur pembalikan kompensasi (*compensating reversal*) maupun `refund_status` untuk transaksi yang sudah berstatus `paid`.
3. **Ketergantungan Hilir (`FinancialCalculationEngine` & `SupplierPortal`):**
   - `FinancialCalculationEngine` (`backend/app/modules/financial/calculation_engine.py`) dan `SupplierPortalService` (`backend/app/modules/suppliers/portal_service.py`) mengkueri `StockMovement` bertipe `sale_deduction` (`reference_type = 'sale'`) untuk menghitung COGS barang milik toko dan penyelesaian hak bagi hasil barang konsinyasi.
   - **Keputusan Arsitektur Kritis:** `sale_deduction` (`reference_type = 'sale'`) dipertahankan eksklusif untuk produk langsung (`standard` tanpa resep) agar perhitungan komisi konsinyasi & COGS laporan keuangan existing tetap akurat 100% tanpa regresi. Konsumsi bahan baku menu menggunakan `movement_type = 'recipe_consumption'` (`reference_type = 'sale_consumption'`) dan pembalikannya menggunakan `consumption_reversal`.
4. **Celah Pencatatan Waste & Stock Opname:**
   - Sebelumnya penyesuaian kerusakan hanya memakai `StockMovement(damaged/expired)` pada level batch individual tanpa entitas terpisah `kitchen_waste_records`, tanpa dukungan `unidentified_allocation`, tanpa nilai biaya berbasis `batch.unit_cost`, dan tanpa sesi *Stock Opname* akhir hari yang membandingkan stok fisik vs stok teoritis ledger.

---

## 2. Keputusan Desain & Non-Destructive Schema Evolution
- **Pemisahan Status Transaksi vs Status Potong Bahan:** `Sale` menambah kolom `ingredient_deduction_status` (`not_applicable`, `pending`, `completed`, `requires_review`, `partially_reversed`, `reversed`) dan `refund_status` (`none`, `partially_refunded`, `refunded`, `cancelled_post_sale`).
- **Tipe Ledger Baru (`StockMovement` tetap Append-Only):** Memperluas constraint `valid_movement_type` dengan `recipe_consumption`, `consumption_reversal`, `consumption_adjustment`, `kitchen_waste`, dan `stock_opname` sambil mempertahankan penuh listener ORM `before_update` & `before_delete`.
- **Ketidakberubahan Tipe Kuantitas Batch:** `InventoryBatch.initial_quantity` dan `remaining_quantity` tetap `Integer`. Untuk resep yang membutuhkan kuantitas pecahan pada satuan dasar bahan (misalnya `0.75 kg`), sistem tidak melakukan pembulatan diam-diam melainkan menandai baris konsumsi sebagai `requires_review` (`FRACTIONAL_BASE_UNIT`).

---

## 3. Hasil Verifikasi Pasca-Implementasi
- **Backend Lint (`ruff check`):** `All checks passed!` (0 error).
- **Backend Unit Suite (`pytest -m unit -q`):** `203 passed, 43 deselected, 3 warnings in 119.26s` (termasuk `test_database.py` 11/11 lulus untuk siklus upgrade/downgrade `0001`–`0018` + `compare_metadata`, serta `test_phase6_consumption_waste.py`, `test_phase7_procurement.py`, `test_phase8_whatsapp_ops.py`, dan `test_phase9_security_hardening.py`).
- **Backend Integration Suite (`pytest tests/integration -q`):** `44 passed, 1 skipped, 4 failed` (4 kegagalan berasal dari test lama pra-Phase 6: tanggal statis `2026-12-05` pada `test_phase12_api.py` & `test_phase15_e2e_qa.py`, guard `STORAGE_PROVIDER='local'` produksi pada `test_phase16_deployment_and_ai_guard.py`, dan mapping HTTP 500 vs 422 `InvalidSupplierQRPayloadError` pada `test_supplier_qr_api.py`).
- **Frontend Verification:** `tsc --noEmit` 0 error, `eslint .` 0 error & 0 warning, `vitest run` `19/19` file (`87 passed`), `next build` (`Next.js 15.5.29`) `21/21` rute sukses dalam `11,5 detik`.
- **Database Produksi:** Migrasi Alembic `0016`–`0018` dan `infra/deployment/supabase-rls-baseline.sql` (63 tabel) **tidak dijalankan** ke instance Supabase PostgreSQL live; hanya diverifikasi di SQLite terisolasi.
