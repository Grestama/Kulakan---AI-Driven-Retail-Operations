# Phase 12 — Smart Receipt, Data Foundation & Evidence Traceability Report

**Tanggal:** 9 Desember 2026  
**Prinsip Utama:** `AI Reads` → `Rules Calculate` → `Owner Approves`

## 1. Pemetaan Modul Existing & Peningkatan

| Modul Existing | Perubahan Phase 12 | Database / Migration | API / UI |
|---|---|---|---|
| `Store` & `Settings` | Profil operasional (`business_type`, `consignment_enabled`, `expiry_usable_until_policy`) untuk memisahkan toko kuliner dari konsinyasi tanpa menghapus data historis | Migration `0019` (`stores`) | `GET/PUT /api/v1/settings/profile`, `StoreProfileAndSchedulerCard` |
| `Product` & `ProductAlias` | Klasifikasi `ingredient` vs `menu` + controlled alias learning saat owner approve (tenant-scoped, anti konflik & unit-compatible) | Existing `products`, `product_aliases` | `OCRVerificationService._persist_confirmed_aliases_in_tx` |
| `Supplier` | Kontak pemasok milik UMKM tanpa syarat akun portal supplier | Existing `suppliers` | `POST /api/v1/ocr/documents/{id}/quick-supplier` |
| `OCRDocument` & `OCRExtractionLineItem` | Validasi aturan deterministik 10 aturan (bukan uncalibrated AI confidence), estimasi shelf-life (`default_shelf_life_estimated`, `expiry_confirmed=False`), idempotensi approval (`approval_idempotency_key`) | Migration `0019` (`ocr_documents`, `ocr_extraction_line_items`, `purchase_items`, `inventory_batches`) | `GET /api/v1/ocr/documents/{id}/validation`, `POST .../apply-default-shelf-life`, header `Idempotency-Key` pada `/approve`, `ReviewQualitySummary.tsx` |
| **Jejak Nota (Traceability)** | Rantai bukti end-to-end tanpa tabel duplikat (`Alert -> Batch -> PurchaseItem -> ReceiptLine -> ReceiptImage -> Corrections -> ApprovalLog`) + proteksi lintas tenant | Relasi FK existing | `GET /api/v1/traceability/{batches,notifications,price-alerts,purchases}/{id}`, `JejakNotaDrawer.tsx` + tombol `"Dasar"` |
| **Decision Log** | Enforcement append-only `AuditLog` (`before_update` & `before_delete` SQLAlchemy event) + kategori 12 peristiwa lifecycle dengan redaksi rahasia | Existing `audit_logs` | `GET /api/v1/audit-logs/decision-log` |

## 2. Catatan Keamanan & Integritas
- **Zero Live DB Mutation:** Migration `0019` (`20261209_0019_phase12_13_14_traceability_priorities_wa_receipts.py`) dan update `infra/deployment/supabase-rls-baseline.sql` (64 tabel) diverifikasi hanya pada SQLite terisolasi (`test_database.py` upgrade `0001 -> 0019` + downgrade cycle), **belum** dijalankan pada Supabase produksi.
- **Atomic Rollback & Idempotency:** Kegagalan di tahap pembuatan `InventoryBatch` (mis. produk tidak aktif) membatalkan seluruh transaksi (0 `Purchase`, 0 `InventoryBatch`, 0 `StockMovement` parsial). Approval ulang dengan `Idempotency-Key` yang sama mengembalikan `idempotent_replay=True` tanpa duplikasi batch.
- **Immutability:** Upaya `UPDATE` atau `DELETE` langsung pada `AuditLog` ditolak oleh event listener dengan `ValueError`.
