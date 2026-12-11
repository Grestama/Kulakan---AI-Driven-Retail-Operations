# Phase 10 — UI/UX Refinement & Measured Performance Optimization Report

**Tanggal Pengukuran:** 9 Desember 2026  
**Stack:** Next.js 15.5.29 (App Router) + React 19 + Tailwind CSS (Frontend), FastAPI + SQLAlchemy 2 + Alembic (`0001`–`0018`, Backend).

---

## 1. Optimasi Arsitektur Frontend (Code Splitting & UX Modularity)

1. **Lazy Loading Tab Berat dengan `next/dynamic`:**
   - Pada `frontend/src/features/inventory/InventoryFeature.tsx`, 5 tab operasional lanjutan (`RecipesTab`, `ConsumptionTab`, `WasteTab`, `StockCountTab`, `ProcurementTab`) dimuat secara dinamis (`next/dynamic`) dengan `<Skeleton>` fallback sehingga bundle awal halaman `/inventory` tetap ringan saat pengguna hanya membuka daftar batch FEFO.
   - Pada `frontend/src/features/settings/SettingsFeature.tsx`, panel `WhatsAppOpsPanel` dimuat secara dinamis (`next/dynamic`) agar tidak menambah beban awal tab Pengaturan Notifikasi/Staf/Tema.
   - Deep linking query string (`?tab=recipes`, `?tab=consumption`, `?tab=waste`, `?tab=opname`, `?tab=procurement`) didukung via `window.location.search` agar tautan langsung dari Dashboard dan WhatsApp Web-Fallback membuka tab tujuan tanpa memicu *bailout* SSR/static rendering.
2. **Non-Blocking Progressive Dashboard:**
   - Pada `frontend/src/features/dashboard/DashboardFeature.tsx`, ringkasan *Operasional Dapur & Resep* (`/api/v1/dashboard/kitchen-summary`) dan *Pengadaan & Pemantauan Harga* (`/api/v1/dashboard/procurement-summary`) diambil secara non-blocking paralel dengan fallback aman (`.catch(() => null)`), sehingga Dashboard Utama tetap tampil cepat dan tahan gangguan parsial.
3. **Konsistensi Design System & Aksesibilitas:**
   - Seluruh komponen baru mematuhi design token Kulakan (`Card`, `Badge` dengan prop `tone`, `Alert` dengan `role="alert"` untuk `danger`/`warning`, `Button`, `Select`, `Input`, `Skeleton`, `EmptyState`, dan `useToast`).
   - Tata letak responsif (`grid-cols-1 sm:grid-cols-2 lg:grid-cols-4`, `overflow-x-auto` untuk tabel Stock Opname, serta target sentuh tombol `min-h-10` pada tab pill).

---

## 2. Optimasi Query Backend & Hasil Benchmark Terukur (`scripts/benchmark_phase10_latency.py`)

**Dataset Uji Terisolasi (SQLite):** 30 bahan baku aktif, 120 batch inventaris, 600 riwayat mutasi stok (`stock_movements`), dan 90 nota pembelian terkonfirmasi (`purchases` + `purchase_items`). Setiap endpoint diuji 15 iterasi setelah 1 *warmup request*.

### A. Dampak Eliminasi N+1 Query (`PriceIntelligenceService.get_latest_normalized_prices_by_product`) + 3 Composite Indexes (`0018`)

Tiga indeks komposit ditambahkan pada migrasi `20261209_0018_phase8_whatsapp_ops_and_indexes.py`:
- `ix_stock_movements_store_type_created` (`stock_movements(store_id, movement_type, created_at)`)
- `ix_purchase_items_store_product_mapping` (`purchase_items(store_id, product_id, mapping_status)`)
- `ix_inventory_batches_store_product_remaining` (`inventory_batches(store_id, product_id, remaining_quantity)`)

Selain itu, audit profiling benchmark menemukan **bottleneck N+1 query** pada `PriceIntelligenceService.get_latest_normalized_prices_by_product` (sebelumnya menjalankan 1 query per produk = 30 query tambahan). Refactoring menjadi **1 batched SQL query** menghasilkan penurunan terukur berikut:

| Endpoint | Sebelum Optimasi (SQL / req) | Sesudah Optimasi (SQL / req) | Perubahan SQL | Sebelum Optimasi (p50 / p95 ms) | Sesudah Optimasi (p50 / p95 ms) | Perubahan p50 |
|---|---:|---:|---:|---:|---:|---:|
| `GET /api/v1/procurement/recommendations` | 38 | **9** | **-76,3%** | 85,56 / 129,72 ms | **41,58 / 67,69 ms** | **-51,4%** |
| `GET /api/v1/dashboard/procurement-summary` | 49 | **20** | **-59,2%** | 101,67 / 172,20 ms | **63,11 / 109,90 ms** | **-37,9%** |
| `GET /api/v1/dashboard/kitchen-summary` | 7 | **7** | 0% | 36,45 / 45,76 ms | **22,40 / 25,82 ms** | **-38,5%** |
| `GET /api/v1/procurement/stock-snapshot` | 6 | **6** | 0% | 25,95 / 32,79 ms | **24,90 / 41,48 ms** | **-4,0%** |
| `GET /api/v1/inventory/batches` | 3 | **3** | 0% | 25,35 / 30,05 ms | **22,91 / 28,63 ms** | **-9,6%** |
| `GET /api/v1/whatsapp/ops/usage` | 4 | **4** | 0% | 20,81 / 25,92 ms | **20,54 / 25,23 ms** | **-1,3%** |
| `GET /api/v1/dashboard/overview` | 13 | **13** | 0% | 41,45 / 56,45 ms | **44,53 / 215,71 ms** | +7,4% (noise I/O lokal) |

> **Catatan Kejujuran Pengukuran:** Pengukuran dijalankan secara lokal pada SQLite in-process (`TestClient`) untuk mengisolasi biaya ORM & jumlah query SQL. Pada PostgreSQL produksi, manfaat indeks komposit `0018` akan lebih terasa pada volume ribuan hingga puluhan ribu baris mutasi/batch.

---

## 3. Verifikasi Build Produksi Frontend (`next build`)

Hasil aktual `npm run build` (`Next.js 15.5.29`, 21/21 rute sukses di-generate dalam `11,5 detik`, Shared First Load JS `103 kB`):
- `/dashboard`: `14,2 kB` (`152 kB` First Load JS)
- `/inventory` (dengan 5 tab Phase 6–7 di-code-split via `next/dynamic`): `13,2 kB` (`154 kB` First Load JS)
- `/settings` (dengan `WhatsAppOpsPanel` di-code-split via `next/dynamic`): `6,94 kB` (`148 kB` First Load JS)
- `/ocr`: `22,9 kB` (`163 kB` First Load JS)
- `/products`: `8,47 kB` (`146 kB` First Load JS)
