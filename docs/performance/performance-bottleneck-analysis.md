# Performance Bottleneck Analysis & Optimization Roadmap — Kulakan (Phase 20)

**Document:** Analisis Akar Masalah (*Root Cause*) & Rekomendasi Optimasi Terprioritas  
**Execution Date (UTC):** `2026-12-06T04:25:00Z`  
**Evidence Source:** [`docs/performance/latency-results.csv`](./latency-results.csv) (`3,737` raw observations) + read-only Supabase PG `17.12` probe + static code & bundle audit.

> **Penting:** Sesuai mandat Phase 20, dokumen ini **hanya mendiagnosis dan merekomendasikan**. Tidak ada estimasi persentase peningkatan spekulatif tanpa dasar mekanistik/pengukuran, dan **tidak ada** perubahan business logic, validasi keamanan, perhitungan finansial, atau aturan FEFO.

---

## 1. Klasifikasi Bottleneck Berdasarkan Bukti Aktual

### 1.1. Infrastructure & Cross-Region WAN Bottleneck *(Paling Dominan di Environment Cloud!)*

Pengukuran langsung *read-only* terhadap database yang dikonfigurasi pada `backend/.env` (`aws-1-ap-northeast-1.pooler.supabase.com:5432` — **Tokyo, Japan**) dari host lokal Indonesia (`UTC+8`):

| Probe Supabase PostgreSQL 17.12 | Sampel (`n`) | Min (ms) | Avg (ms) | **P50 (ms)** | **P95 (ms)** | Max (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold TCP+TLS+Session Connect + `SELECT 1` | 1 *(+1 verifikasi awal `1,954.03`)* | `1,883.94` | — | **`1,883.94`** | — | `1,954.03` |
| Warm single-query `SELECT 1` (dalam 1 koneksi terbuka, tanpa pre-ping) | 15 | `87.13` | `99.30` | **`87.69`** | **`174.48`** | `175.14` |
| Warm pooled checkout (`with engine.connect()` + `pool_pre_ping=True` + `SELECT 1`) | 12 | `348.05` | `403.36` | **`358.07`** | **`500.20`** | `505.93` |

**Implikasi Fisik (Query Amplification):**
- Setiap **1 query SQL sekuensial** membayar ~**`87.7 ms` P50 (`174.5 ms` P95)** RTT jaringan lintas-region ke Tokyo.
- `pool_pre_ping=True` + *implicit* `BEGIN`/`ROLLBACK` reset-on-return pada `backend/app/db/session.py:45` menambah **`+270.38 ms` P50 (`4.08×` lipat)** **sebelum query bisnis pertama dieksekusi**.
- `DATABASE_POOL_SIZE=5` + `max_overflow=10` (maks. `15` koneksi DB paralel) bersama seluruh endpoint FastAPI yang sinkron (`def`) berarti bila `>15` request datang bersamaan dengan durasi `1–3 dtk` di WAN Tokyo, request ke-16 akan mengantre di `QueuePool`.
- **Host RAM Pressure:** Perangkat uji hanya memiliki `1.39 GB` free RAM dari `15.33 GB` saat audit, yang turut memperlebar ekor `max`/`P95` lokal (mis. lonjakan `cold=199.7 ms` pada RBAC check & GC pause ringan).

---

### 1.2. Database Bottlenecks (N+1 Queries, Redundant PK Lookups & Missing `pg_trgm`)

Profiler SQLAlchemy (`SQLProfiler`) menangkap **tepat setiap SQL statement** dan mendeteksi query duplikat (*identical normalized SQL templates*) di dalam satu HTTP request:

| Rank | Endpoint / Skenario | Median SQL | Duplicate SQL | Bukti Query Berulang Terbanyak (*Exact Pattern*) | Local DB P50 | Proyeksi WAN Tokyo P50* |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| 1 | `POST /api/v1/notifications/evaluate` | **122** | **113** | `×83 SELECT notifications...`, `×30 SELECT users...` | `5.13 ms` | **~`10.97 dtk`** |
| 2 | `POST /api/v1/ocr/documents/{id}/process` | **47** | **23** | `×4 SELECT ocr_duplicate_matches...`, `×3 SELECT ocr_documents...` | `4.46 ms` | **~`4.39 dtk`** *(+OpenCV+OCR)* |
| 3 | `PATCH /api/v1/ocr/documents/{id}/fields` | **43** | **28** | `×13 SELECT ocr_duplicate_matches...`, `×4 SELECT ocr_extractions...` | `3.40 ms` | **~`4.04 dtk`** |
| 4 | `POST /api/v1/pos/carts/{id}/validate-stock` *(10 item)* | **36** | **28** | `×11 SELECT stores...`, `×10 SELECT inventory_batches...` | `1.36 ms` | **~`3.43 dtk`** |
| 5 | `POST /api/v1/financial/reports/{id}/approve` | **35** | **22** | `×15 SELECT notifications...`, `×4 SELECT financial_reports...` | `3.83 ms` | **~`3.34 dtk`** |
| 6 | `POST /api/v1/payments/qris` | **33** | **12** | `×3 SELECT sales...`, `×3 SELECT sale_items...` | `2.40 ms` | **~`3.16 dtk`** *(+Midtrans)* |
| 7 | `GET /api/v1/dashboard/overview` *(7d/month)* | **31** | **9** | `×3 SELECT stores...`, `×3 SELECT inventory_batches...` | `4.84 ms` | **~`2.99 dtk`** |
| 8 | `POST /api/v1/payments/webhooks/midtrans` *(settlement)* | **30** | **8** | Verifikasi + status + FEFO 2 item + movement + audit | `3.00 ms` | **~`2.90 dtk`** |
| 9 | `POST /api/v1/financial/reports` *(prepare)* | **29** | **7** | Agregasi sales, COGS, consignment, expenses | `4.09 ms` | **~`2.81 dtk`** |
| 10 | `POST /api/v1/consignment/receipts/{id}/confirm` | **27** | **10** | `×4 SELECT stores...`, `×3 SELECT consignment_receipts...` | `2.67 ms` | **~`2.64 dtk`** |
| 11 | `POST /api/v1/pos/carts/{id}/confirm` | **20** | **10** | `×4 SELECT stores...`, `×3 SELECT sales...` | `1.59 ms` | **~`2.02 dtk`** |
| 12 | **Semua Endpoint Terautentikasi** (`get_current_auth_context`) | **3–5** | `0` | 3 PK lookup terpisah: `user_sessions` → `users` → `stores` (+ `suppliers` + `stores` untuk role `supplier`) | `0.16 ms` | **~`0.53–0.71 dtk`** *(hanya auth!)* |

*\*Formula proyeksi WAN Tokyo P50 (diberi label **PROYEKSI**, bukan pengukuran endpoint live): `pre_ping_checkout_overhead (270.38 ms) + sql_count × 87.69 ms`. Belum termasuk waktu CPU backend maupun RTT layanan eksternal.*

#### Temuan `EXPLAIN` (SQLite Terisolasi & Supabase PostgreSQL 17.12 Read-Only)
- **Indeks FEFO sudah optimal:** `inventory_batches` memakai `ix_inventory_batches_store_product_fefo (store_id, product_id, status)` **tanpa** `TEMP B-TREE` sort di SQLite maupun PostgreSQL. Terbukti `POST /inventory/fefo/plan` tetap konstan pada **`9.45 ms` (50 batch) → `12.34 ms` (250 batch) → `9.63 ms` (1,000 batch)** (`6 SQL`).
- **Indeks `audit_logs` & `sales` terpakai:** `ix_audit_logs_store_created_at` dan `ix_sales_store_status_created` aktif digunakan.
- **Celah Search `ILIKE '%term%'`:** Ekstensi `pg_trgm` **tidak terpasang** di Supabase PG (`SELECT extname FROM pg_extension` hanya mengembalikan `pg_stat_statements 1.11`). Plan `products_search_ilike` menunjukkan `Index Scan using ix_products_store_id_status` diikuti sequential **`Filter: ((name)::text ~~* '%bakpia%'::text)`** dan in-memory **`Sort (Sort Key: name)`** (`USE TEMP B-TREE FOR ORDER BY` di SQLite). Masih cepat di `150` produk (`13.46 ms`), namun akan memburuk linier saat katalog mencapai ribuan SKU.
- **Celah Indeks `notifications` unread:** Pada SQLite, `SELECT count(id) FROM notifications WHERE store_id = ? AND is_read = 0 AND resolved_at IS NULL` memilih indeks tunggal `ix_notifications_is_read (is_read=?)` alih-alih indeks komposit `(store_id, is_read, resolved_at)` — pada lingkungan multi-tenant banyak toko, pemindaian lintas-toko akan terjadi.
- **Verifikasi `EXPLAIN` Auth 1-Query Join (PG 17.12):**
  ```
  Nested Loop Left Join  (cost=0.43..5.32 rows=1 width=48)
    -> Nested Loop  (cost=0.28..4.83 rows=1 width=48)
         -> Index Scan using pk_user_sessions on user_sessions s
         -> Index Scan using pk_users on users u
    -> Index Only Scan using pk_stores on stores st
  ```
  Membuktikan penggabungan 3 lookup auth menjadi 1 query `JOIN` hanya membutuhkan 1 round-trip dengan biaya PK scan minimal.

---

### 1.3. Backend Processing & Payload Serialization Bottlenecks

1. **In-Memory Python Aggregation pada `DashboardOverview` & `FinancialCalculationEngine`:**
   - Saat skala naik **50→1,000 batch** & **40→400 sales**:
     - `dashboard/overview` P50 melonjak **`37.93 ms → 59.53 ms → 130.54 ms`** (`3.44×`), **P95 melonjak `49.70 ms → 81.04 ms → 293.50 ms` (`5.91×`)**!
     - `db_p50` hanya `7.44 ms` pada 1,000 batch; **`123.10 ms` (94.3%) adalah CPU Python** (hidrasi ORM object & iterasi agregasi di memori Python alih-alih `GROUP BY` / `SUM` di SQL).
2. **Voice AI Internal Pipeline CPU Overhead (`168.01 ms` P50, `195.89 ms` P95, hanya `5 SQL`):**
   - `167.46 ms` (99.6%) berada di CPU backend (parsing WAV + fuzzy catalog matching terhadap `150` produk & `150` alias). Masih jauh di bawah batas PRD `5,000 ms`, namun perlu dipantau bila katalog melampaui `1,000` SKU.
3. **Vision OCR Internal Pipeline CPU Overhead (`264.91 ms` P50, `295.78 ms` P95, `47 SQL`):**
   - `259.88 ms` adalah CPU backend (OpenCV preprocess `16.5–19.0 ms` per gambar `680×900`, quality validation, line-item parsing, fuzzy matching, dan duplicate fingerprint comparison).
4. **Payload JSON Besar Tanpa Kompresi (`GZipMiddleware` Tidak Terpasang di `backend/app/main.py`):**
   - `GET /api/v1/financial/reports` (list `10` laporan!): **`155,467 B` (`151.8 KB` uncompressed!)** — kemungkinan menyertakan payload detail/snapshot per laporan dalam endpoint *list*.
   - `GET /api/v1/financial/reports/{id}`: **`133,197 B` (`130.1 KB`)**.
   - `GET /api/v1/products?status=active&limit=200` (dipanggil saat mount `/pos`): **`109,972 B` (`107.4 KB`)**.
   - `GET /api/v1/financial/sales-summary`: **`79,401 B` (`77.5 KB`)**.
   - `GET /api/v1/financial/settlements`: **`70,656 B` (`69.0 KB`)**.
   - `GET /api/v1/dashboard/inventory-summary?limit=200`: **`69,790 B` (`68.2 KB`)**.
   - `GET /api/v1/dashboard/overview?period=last_7_days`: **`53,003 B` (`51.8 KB`)**.
5. **Konkurensi & GIL/Thread Contention:**
   - Pada campuran baca paralel (SQLite lokal terisolasi):
     - `1` worker: `37.89 req/s`, P50 `12.93 ms`, P95 `66.30 ms`
     - `4` worker: `32.03 req/s`, P50 `37.39 ms`, P95 `430.84 ms`
     - `8` worker: `23.95 req/s`, P50 `73.78 ms`, P95 **`1,255.49 ms`** (`0%` error)
   - Penurunan throughput saat thread naik (`37.89 → 23.95 req/s`) mengonfirmasi bahwa endpoint berat CPU Python (`dashboard/overview` memakan `~70 ms` Python lock/GIL per call) memperlambat request ringan yang antre di proses single-worker Python.

---

### 1.4. Frontend Bottlenecks (Static Code & Production Build Audit)

1. **Duplicate & Over-Fetching API Requests:**
   - **`ProductsFeature.tsx:93-111`:** Setiap perubahan `search`, `statusFilter`, `sortBy`, atau pagination `offset` **selalu memanggil ulang `GET /dashboard/inventory-summary?limit=200` (`69.8 KB`, `5 SQL`)** bersama `GET /products?limit=15`, padahal ringkasan stok tidak bergantung pada filter/halaman tabel produk!
   - **`AppShell.tsx:32-53`:** `useEffect([canReadNotifications, pathname])` memanggil `GET /notifications/unread-count` (`5 SQL`) di **setiap perpindahan rute**. Di `/dashboard`, `DashboardFeature.tsx:177` juga memanggil `GET /notifications?is_resolved=false&limit=5` (`7 SQL`) yang **sudah mengembalikan field `unread_count`**.
2. **Artificial `200 ms` Initial Mount Delay:**
   - **`ProductsFeature.tsx:139-144`** dan **`SuppliersFeature.tsx:129-132`** membungkus *initial fetch* pertama pada `useEffect` di dalam `setTimeout(..., 200)` — menunda pemuatan halaman awal sebesar **`200 ms`** penuh meski pengguna belum mengetik pencarian.
3. **Zero Client-Side Caching / In-Flight Deduplication (`frontend/src/lib/api/client.ts`):**
   - Tidak ada SWR/React Query cache atau TTL pendek untuk data katalog/profil; kembali ke `/pos` atau `/dashboard` selalu memicu fetch penuh (`110 KB` katalog di `/pos`, `3` API paralel di `/dashboard`).
4. **Heavy Lazy 3D Chunks on `/dashboard` & `/login`:**
   - `bd904a5c.e13dc50c25c97a93.js` (`384.05 KB` raw / `100.20 KB` gzip) + `b536a0f1.99fe9da46a8a80bf.js` (`359.84 KB` raw / `85.88 KB` gzip) = **`743.89 KB` raw (`186.08 KB` gzip)** Three.js & GLTFLoader. **Terkonfirmasi lazy-loaded** (tidak membengkakkan Shared First Load JS yang tetap `103 kB`), dan model `cardboard-boxes.glb` sangat kecil (`24.69 KB` raw / `7.03 KB` gzip), namun pada jaringan toko 3G lambat (`~1.5 Mbps`), unduhan + parsing `186 KB` gzip JS tetap memakan waktu setelah render awal.
5. **CSS Bundle Sangat Ringan:** `33d5903beac8349a.css` hanya **`91.31 KB` raw (`16.00 KB` gzip)** untuk seluruh Light Mode + Dark Mode + border 3px + sistem motion Phase 19.

---

### 1.5. External Services Bottleneck Status

| Layanan Eksternal | Provider Dikonfigurasi | Status Pengukuran | Catatan Risiko |
| --- | --- | --- | --- |
| **Speech-to-Text (ASR)** | OpenAI Whisper (`whisper-large-v3`) | `NOT MEASURED` (`AI_INFERENCE_ENABLED=false`) | Timeout dikonfigurasi `15.0s`; risiko utama terhadap target PRD `5.0s` |
| **Vision OCR** | PaddleOCR HTTP (`PP-OCRv4`) | `NOT MEASURED` (`AI_INFERENCE_ENABLED=false`, URL kosong) | Timeout dikonfigurasi `20.0s`; risiko utama terhadap target PRD `10.0s` |
| **Midtrans Core API** | Midtrans Sandbox (`api.sandbox.midtrans.com`) | `NOT MEASURED` (eksternal; internal mock terukur) | Timeout `15.0s`; memengaruhi `POST /payments/qris` & `status/check` |
| **Object Storage** | `local` (`STORAGE_PROVIDER=local`) | Measured (local disk: upload `55.50 ms`, download `18.37 ms` P50) | Produksi wajib `s3` (`ap-southeast-1`) yang akan menambah RTT upload/download |

---

## 2. Prioritized Optimization Roadmap (P0 – P3)

> Setiap item mencakup 9 elemen wajib §10. **Tidak ada** klaim persentase spekulatif tanpa bukti terukur.

### P0 — Critical Performance Issues

#### P0-1: Relokasi Region Database / Co-Locate Backend + Evaluasi `pool_pre_ping` & Transaction Pooler
1. **Feature Affected:** Seluruh `143` endpoint API (terutama `/dashboard`, `/pos`, `/payments`, `/consignment`, `/ocr`).
2. **Identified Bottleneck:** Cross-region WAN RTT ke Tokyo (`ap-northeast-1`) + `pool_pre_ping=True` overhead pada setiap checkout koneksi.
3. **Actual Evidence:** `SELECT 1` warm P50 **`87.69 ms`** (`P95 174.48 ms`); cold connect **`1,883.94 ms`**; checkout dengan `pool_pre_ping=True` P50 **`358.07 ms`** (`+270.38 ms` ekstra per checkout).
4. **Root Cause:** Database berada di region `ap-northeast-1` (Tokyo) sementara pengguna berada di Indonesia (`ap-southeast-1` Singapore / `ap-southeast-3` Jakarta jauh lebih dekat), dan `backend/app/db/session.py:45` memaksa `pool_pre_ping=True` pada port session pooler `5432`.
5. **Proposed Solution:** Deploy backend pada region yang sama dengan database (idealnya Singapore `ap-southeast-1` atau Jakarta `ap-southeast-3`), evaluasi Supabase transaction pooler (port `6543` dengan `DATABASE_DISABLE_PREPARED_STATEMENTS=true`), dan ganti `pool_pre_ping` per-request dengan `pool_recycle` sehat + retry sekali pada error koneksi *stale* untuk query idempoten.
6. **Expected Impact:** Menghapus amplifikasi RTT `~88 ms/query` lintas samudra serta overhead checkout `~270 ms/request` saat backend & DB berada di satu region.
7. **Implementation Complexity:** Rendah (konfigurasi infrastruktur & `db/session.py`).
8. **Regression Risk:** Rendah–Sedang (uji transaksi & prepared statements bila pindah ke port `6543`).
9. **Testing Method:** Ulangi probe `SELECT 1` (`cold`, `warm single RTT`, `warm checkout`) & uji integrasi transaksi ACID di staging.

#### P0-2: Eliminasi N+1 Query pada `POST /api/v1/pos/carts/{id}/validate-stock`, `confirm`, & `POST /api/v1/payments/qris`
1. **Feature Affected:** Alur kasir POS & pembuatan pembayaran QRIS dinamis (alur pendapatan paling kritis).
2. **Identified Bottleneck:** Repeated `SELECT stores` (`×11` pada validate-stock, `×4` pada confirm) dan `SELECT inventory_batches` per item (`×10`), plus re-fetch `sales`/`sale_items` (`×3`) di pembuatan QRIS.
3. **Actual Evidence:** `validate-stock` = **`36 SQL` (`28` duplikat)**; `confirm` = **`20 SQL` (`10` duplikat)**; `create QRIS` = **`33 SQL` (`12` duplikat)** → proyeksi WAN Tokyo `2.0–3.4 dtk` sebelum Midtrans RTT.
4. **Root Cause:** Helper validasi FEFO & `get_store_config` dipanggil berulang di dalam loop per line-item tanpa request-scoped memoization atau batch fetch `WHERE product_id IN (...)`.
5. **Proposed Solution:** Cache objek `Store` per `Session` (`session.info["store_cache"]`), batch-load seluruh `inventory_batches` aktif & `StockReservation` untuk semua `product_id` keranjang dalam 1 query `IN (...)`, dan teruskan ORM `Sale` + `items` yang sudah di-`selectinload` antar service internal (tetap pertahankan `SELECT ... FOR UPDATE` saat reservasi/deduksi!).
6. **Expected Impact:** Menurunkan jumlah SQL `validate-stock` dari $O(3 \times \text{items})$ menjadi konstan $O(1)$ round-trip dan memangkas query berulang di checkout & QRIS tanpa mengubah aturan FEFO atau validasi harga.
7. **Implementation Complexity:** Sedang.
8. **Regression Risk:** Sedang (area transaksi & stok — wajib full suite test POS & payment).
9. **Testing Method:** Jalankan `test_pos_*`, `test_payment_*`, `benchmark_phase20.py`, dan bandingkan `sql_median` & `sql_dup_median`.

#### P0-3: Gabungkan 3–5 Query Auth Menjadi 1 `JOIN` di `get_current_auth_context`
1. **Feature Affected:** Semua endpoint terautentikasi (`135+` operasi HTTP).
2. **Identified Bottleneck:** 3 PK lookup sekuensial (`user_sessions`, `users`, `stores`) pada setiap request (+ 2 query tambahan untuk role `supplier`).
3. **Actual Evidence:** `/auth/me` = `3 SQL` (owner) / `4 SQL` (supplier); `EXPLAIN` pada Supabase PG 17.12 menunjukkan 1 query `Nested Loop Left Join` hanya memiliki cost `0.43..5.32`.
4. **Root Cause:** `backend/app/core/security/dependencies.py:79-115` memanggil `db.get(...)` secara terpisah untuk masing-masing tabel.
5. **Proposed Solution:** Ganti 3 `db.get()` menjadi 1 `select(UserSession, User, Store, Supplier).join(User).outerjoin(Store).outerjoin(Supplier)` dengan **seluruh validasi status aktif, revokasi, expiry, role claim, dan `password_changed_at` tetap identik**. Simpan `Store` hasil auth di `db.info` agar service tidak melakukan `SELECT stores` lagi.
6. **Expected Impact:** Menghapus minimal `2` SQL round-trip pada **setiap** request terautentikasi (termasuk menghapus `×3–×11` `SELECT stores` tambahan).
7. **Implementation Complexity:** Rendah.
8. **Regression Risk:** Rendah (logika keamanan tetap server-backed per request, tidak ada JWT stateless bypass).
9. **Testing Method:** Jalankan `test_auth.py`, `test_rbac.py`, `test_tenant_isolation.py`, serta cek `sql_median` `/auth/me` turun menjadi `1`.

---

### P1 — High Priority

#### P1-1: Konsolidasi N+1 Query `POST /api/v1/notifications/evaluate` (`122 SQL` → Batch)
1. **Feature Affected:** Dashboard ("Periksa Peringatan") & engine notifikasi operasional.
2. **Identified Bottleneck:** **`122 SQL` (`113` duplikat)**: `×83 SELECT notifications...` dan `×30 SELECT users...`.
3. **Actual Evidence:** `74.44 ms` P50 lokal (`cold 242.44 ms`), proyeksi WAN Tokyo **`~10.97 dtk` P50**.
4. **Root Cause:** `OperationalAlertEngine` memeriksa deduplikasi notifikasi dan daftar user penerima satu-per-satu di dalam loop kandidat alert.
5. **Proposed Solution:** Pre-load 1 kali daftar user penerima aktif per toko dan `SELECT deduplication_key, id FROM notifications WHERE store_id = ? AND resolved_at IS NULL`, lakukan deduplikasi di memori, lalu *bulk insert/update*.
6. **Expected Impact:** Menurunkan jumlah SQL dari ratusan menjadi ~`6–10` query tetap, menghilangkan risiko timeout tombol "Periksa Peringatan" di cloud.
7. **Implementation Complexity:** Rendah–Sedang.
8. **Regression Risk:** Rendah (tetap jaga `UNIQUE` constraint `deduplication_key`).
9. **Testing Method:** `test_phase12_dashboard_notifications_audit.py` + `benchmark_phase20.py`.

#### P1-2: Konsolidasi Query & SQL-Side Aggregation pada `GET /api/v1/dashboard/overview`
1. **Feature Affected:** Dashboard Operasional (`today`, `last_7_days`, `current_month`).
2. **Identified Bottleneck:** `30–31 SQL` (`8–9` duplikat) + pertumbuhan CPU Python **`3.44×` P50 / `5.91×` P95** dari `50` ke `1,000` batch (`37.93 → 130.54 ms`, P95 `49.70 → 293.50 ms` di SQLite lokal; proyeksi WAN Tokyo **`~2.99 dtk` P50** mendekati/melewati batas PRD `3 dtk`).
3. **Actual Evidence:** `benchmark_phase20.py` primary & scaling table (`db_p50` hanya `7.44 ms`, CPU Python `123.10 ms` pada `1,000` batch / `400` sales).
4. **Root Cause:** Hidrasi baris ORM penuh di `FinancialCalculationEngine` + pemanggilan ulang `SELECT stores` (`×3`) dan `SELECT inventory_batches` (`×3`) antar sub-ringkasan `DashboardService`.
5. **Proposed Solution:** Pindahkan agregasi `SUM`/`COUNT` periode ke SQL `GROUP BY` terindeks (sambil menjaga kesamaan hasil *cent-for-cent* dengan `FinancialCalculationEngine`), bagikan hasil `Store` dan snapshot batch antar helper dalam satu call `get_overview`, dan pertimbangkan *short-TTL cache* (mis. 15–30 dtk) untuk periode historis (`yesterday`, bulan lalu).
6. **Expected Impact:** Memangkas jumlah query & mencegah pertumbuhan linear waktu CPU saat transaksi toko bertambah ribuan baris.
7. **Implementation Complexity:** Sedang–Tinggi.
8. **Regression Risk:** Sedang (wajib cocok 100% *cent-for-cent* dengan laporan keuangan!).
9. **Testing Method:** Golden comparison test Dashboard vs Financial Report + scaling benchmark `50/250/1,000/5,000` rows.

#### P1-3: Aktifkan `GZipMiddleware` & Rampingkan List Payload `/financial/reports`
1. **Feature Affected:** Laporan Keuangan, POS Catalog, Inventory Summary, Dashboard.
2. **Identified Bottleneck:** Payload JSON `53–155 KB` dikirim tanpa kompresi; list 10 laporan saja sebesar **`155.5 KB`**.
3. **Actual Evidence:** `GET /financial/reports` = `155,467 B`, `GET /financial/reports/{id}` = `133,197 B`, `GET /products?limit=200` = `109,972 B`, `GET /dashboard/inventory-summary?limit=200` = `69,790 B`; `backend/app/main.py` belum memasang `GZipMiddleware`.
4. **Root Cause:** Tidak ada HTTP response compression, dan serializer summary list laporan menyertakan data detail/peringatan besar yang hanya dibutuhkan di tampilan detail.
5. **Proposed Solution:** Tambahkan `GZipMiddleware(minimum_size=1024)` pada FastAPI (atau pastikan reverse proxy/CDN mengaktifkan Brotli/Gzip), serta buang field snapshot raksasa dari `FinancialReportSummary` endpoint *list* (pertahankan di endpoint detail `/{id}`).
6. **Expected Impact:** Menurunkan *transfer bytes* respons JSON secara drastis pada koneksi toko seluler/Wi-Fi lambat dengan risiko minimal.
7. **Implementation Complexity:** Rendah.
8. **Regression Risk:** Sangat rendah (verifikasi tidak ada komponen frontend list yang membaca field yang dipangkas).
9. **Testing Method:** Inspeksi `Content-Encoding: gzip`, ukuran byte respons, dan `npm test` + `pytest`.

#### P1-4: Hapus Redundant Fetch & Delay `200 ms` Awal di Frontend (`ProductsFeature`, `SuppliersFeature`, `AppShell`)
1. **Feature Affected:** `/products`, `/suppliers`, dan setiap perpindahan rute di `AppShell`.
2. **Identified Bottleneck:** Re-fetch `inventory-summary?limit=200` (`69.8 KB`) pada setiap ketikan pencarian/sort/page produk; artificial `setTimeout(200)` saat *initial mount*; panggilan `notifications/unread-count` di setiap navigasi rute (duplikat di `/dashboard`).
3. **Actual Evidence:** `ProductsFeature.tsx:93-111,139-144`, `SuppliersFeature.tsx:129-132`, `AppShell.tsx:32-53`.
4. **Root Cause:** `loadProducts` menggabungkan fetch halaman produk dengan fetch ringkasan stok global dalam satu `useCallback`; efek debounce `200 ms` tidak membedakan mount awal vs perubahan input `search`.
5. **Proposed Solution:** Pisahkan `inventory-summary` ke `useEffect` sekali saat mount (refresh hanya pasca-mutasi), lewati `setTimeout(200)` pada *first mount* (debounce hanya saat `search` berubah), dan sinkronkan `unreadCount` lewat callback/event store agar `/dashboard` tidak memanggil notifikasi dua kali.
6. **Expected Impact:** Memangkas `200 ms` latensi muat awal `/products` & `/suppliers` dan menghilangkan request `69.8 KB` berulang saat kasir/owner mencari produk.
7. **Implementation Complexity:** Rendah.
8. **Regression Risk:** Sangat rendah.
9. **Testing Method:** Unit test Vitest (hitung jumlah pemanggilan mock service saat mount vs mengetik search vs pindah halaman).

---

### P2 — Medium Priority

#### P2-1: Batch Duplicate-Check Queries pada OCR `process` (`47 SQL`) & `PATCH /fields` (`43 SQL`)
1. **Feature Affected:** Modul Vision OCR (`/ocr`).
2. **Identified Bottleneck:** `47 SQL` (`23` duplikat) pada `process`, `43 SQL` (`28` duplikat) pada `PATCH /fields` (`×13 SELECT ocr_duplicate_matches...`).
3. **Actual Evidence:** `264.91 ms` P50 (`process`) & `58.78 ms` P50 (`PATCH /fields`) lokal; proyeksi WAN `~4.0–4.4 dtk` SQL saja sebelum live PaddleOCR.
4. **Root Cause:** Deteksi duplikat nota melakukan query `ocr_duplicate_matches` satu-per-satu dalam loop dokumen kandidat.
5. **Proposed Solution:** Batch-fetch `ocr_duplicate_matches` dengan `WHERE document_id = ? AND matched_document_id IN (...)` dan gunakan bulk upsert.
6. **Expected Impact:** Memangkas mayoritas dari `23–28` query duplikat sehingga menyisakan headroom lebih besar untuk target PRD OCR `10 detik`.
7. **Implementation Complexity:** Sedang.
8. **Regression Risk:** Rendah–Sedang (uji ulang `test_ocr_workflow_and_duplicates.py`).
9. **Testing Method:** `pytest tests/unit/test_ocr_*` + `benchmark_phase20.py`.

#### P2-2: Batch Notification & Settlement Queries pada `POST /financial/reports/{id}/approve` (`35 SQL`) & `consignment/confirm` (`27 SQL`)
1. **Feature Affected:** Persetujuan laporan keuangan & konfirmasi berita acara konsinyasi.
2. **Identified Bottleneck:** `×15 SELECT notifications...` dan `×4 SELECT financial_reports...` pada approve; `×4 SELECT stores...` dan `×3 SELECT consignment_receipts...` pada confirm.
3. **Actual Evidence:** `48.71 ms` P50 (`35 SQL`, `22` duplikat) & `24.16 ms` P50 (`27 SQL`, `10` duplikat).
4. **Root Cause:** Loop notifikasi/settlement tanpa pre-loading dan re-read entity setelah flush internal.
5. **Proposed Solution:** Pre-load notifikasi terbuka dalam 1 query, bagikan instance `Store` dan `FinancialReport`/`ConsignmentReceipt` dalam sesi transaksi yang sama.
6. **Expected Impact:** Menurunkan durasi transaksi tulis & waktu penahanan *row lock* di PostgreSQL.
7. **Implementation Complexity:** Rendah–Sedang.
8. **Regression Risk:** Rendah–Sedang.
9. **Testing Method:** `test_financial_*`, `test_consignment.py`, dan `benchmark_phase20.py`.

#### P2-3: Multi-Worker Uvicorn / Process Concurrency di Deployment Produksi
1. **Feature Affected:** Seluruh API saat beberapa kasir/pemilik mengakses bersamaan.
2. **Identified Bottleneck:** Throughput single-process turun dari `37.89 req/s` (`1` worker) → `23.95 req/s` (`8` worker), P95 naik dari `66.30 ms` → `1,255.49 ms`.
3. **Actual Evidence:** Hasil uji konkurensi `benchmark_phase20.py`.
4. **Root Cause:** Python GIL contention pada operasi CPU-bound sinkron (`dashboard/overview`, `Argon2id`, `OpenCV`, fuzzy matching) bila dijalankan dalam 1 proses tunggal.
5. **Proposed Solution:** Jalankan multi-worker Uvicorn (`--workers 2..4` sesuai vCPU) dengan ukuran DB pool terkoordinasi (`workers × pool_size <= batas pooler Supabase`), dan pindahkan `ocr/process` berat ke background job queue apabila trafik meningkat.
6. **Expected Impact:** Mencegah request kasir ringan tertahan oleh CPU-bound dashboard/OCR/Argon2id dari user lain.
7. **Implementation Complexity:** Rendah (konfigurasi proses/container).
8. **Regression Risk:** Rendah (catatan: `InMemoryRateLimiter` di `main.py:38` bersifat per-proses; ganti ke Redis/DB jika multi-instance produksi).
9. **Testing Method:** Uji konkurensi staging `4 / 8 / 16` user paralel.

#### P2-4: Tambah Indeks Komposit `notifications (store_id, is_read, resolved_at)` & Ekstensi `pg_trgm` (Saat Katalog Tumbuh)
1. **Feature Affected:** Badge unread notifikasi & pencarian produk/pemasok (`ILIKE '%term%'`).
2. **Identified Bottleneck:** Query unread memakai indeks 1-kolom `ix_notifications_is_read`; `pg_trgm` tidak aktif sehingga `ILIKE '%term%'` memindai semua produk toko + sort in-memory.
3. **Actual Evidence:** `EXPLAIN QUERY PLAN` (SQLite) & `EXPLAIN` + `pg_extension` (Supabase PG 17.12).
4. **Root Cause:** Skema migrasi belum menyertakan partial/composite index unread multi-tenant dan GIN trigram index.
5. **Proposed Solution:** Buat migrasi Alembic *non-destructive* (`CREATE INDEX CONCURRENTLY`) untuk `notifications (store_id) WHERE is_read = false AND resolved_at IS NULL`, serta aktifkan `pg_trgm` + GIN index pada `products.normalized_name` & `product_aliases.normalized_alias` saat toko melampaui ~`1,000` SKU.
6. **Expected Impact:** Menjaga performa pencarian & badge notifikasi tetap stabil pada pertumbuhan multi-tenant jangka panjang.
7. **Implementation Complexity:** Rendah.
8. **Regression Risk:** Sangat rendah.
9. **Testing Method:** Bandingkan `EXPLAIN` sebelum & sesudah migrasi di PostgreSQL staging.

---

### P3 — Low Priority

#### P3-1: Optimasi Observability & Lightweight `Server-Timing` Header
1. **Feature Affected:** Seluruh API & frontend diagnostics.
2. **Identified Bottleneck:** Belum ada `Server-Timing` (`db;dur=...;desc="n queries"`) dan client `X-Request-ID` propagation di `frontend/src/lib/api/client.ts`.
3. **Actual Evidence:** Audit `middleware.py` dan `client.ts`.
4. **Root Cause:** Instrumentation awal hanya mencatat total `duration_ms` di log server.
5. **Proposed Solution:** Tambahkan header `Server-Timing` opsional (gated oleh config non-sensitif) + client `X-Request-ID` header & ring-buffer timing `performance.now()` saat debug.
6. **Expected Impact:** Mempercepat korelasi regresi latency di staging/produksi secara *real-time*.
7. **Implementation Complexity:** Rendah.
8. **Regression Risk:** Sangat rendah.
9. **Testing Method:** Unit test header response & memastikan 0 credential/PII tercatat.

#### P3-2: Defer Unduhan Lazy Three.js (`186 KB` Gzip) pada Koneksi Lambat (`saveData` / `2g`)
1. **Feature Affected:** `/dashboard` & `/login` (`CardboardBoxes3D`).
2. **Identified Bottleneck:** `743.89 KB` raw (`186.08 KB` gzip) chunk Three.js + GLTFLoader tetap diunduh di jaringan lambat meski bukan konten operasional inti.
3. **Actual Evidence:** Analisis `.next/static/chunks/` (`bd904a5c` `100.20 KB` gz + `b536a0f1` `85.88 KB` gz).
4. **Root Cause:** Dynamic `import("three")` langsung dijalankan pada `useEffect` mount tanpa memeriksa `navigator.connection?.saveData` atau `requestIdleCallback`.
5. **Proposed Solution:** Pertahankan SVG fallback jika `navigator.connection?.saveData === true` / `effectiveType` `slow-2g`/`2g`, dan tunda `import("three")` menggunakan `requestIdleCallback` (tidak mengganggu FCP/LCP utama).
6. **Expected Impact:** Mengurangi persaingan bandwidth/CPU saat startup awal di perangkat kasir kelas entry-level tanpa mengubah tampilan desktop.
7. **Implementation Complexity:** Sangat rendah.
8. **Regression Risk:** Sangat rendah (fallback SVG sudah teruji).
9. **Testing Method:** Unit test & verifikasi manual Chrome DevTools network throttling.

#### P3-3: Evaluasi Optimasi Pencocokan Fuzzy Voice AI (`168 ms` CPU pada 150 Produk)
1. **Feature Affected:** `POST /api/v1/voice/process` (matching katalog internal).
2. **Identified Bottleneck:** `167.46 ms` backend CPU per panggilan (meski hanya `5 SQL`).
3. **Actual Evidence:** `benchmark_phase20.py` (`p50 168.01 ms`, `db_p50 0.60 ms`).
4. **Root Cause:** Evaluasi string similarity penuh Python terhadap seluruh daftar produk & alias.
5. **Proposed Solution:** Pre-filter token/trigram kandidat sebelum menghitung Levenshtein/SequenceMatcher penuh bila jumlah produk melebihi `500` SKU.
6. **Expected Impact:** Menghemat waktu CPU internal agar menyisakan margin lebih besar bagi respons ASR Whisper (`<= 5 dtk` PRD).
7. **Implementation Complexity:** Rendah–Sedang.
8. **Regression Risk:** Rendah (uji ulang `test_voice_matching.py` & `test_voice_ai_evaluation.py`).
9. **Testing Method:** `pytest tests/unit/test_voice_*` + benchmark ulang dengan `150` & `1,000` produk.


---

## Addendum — Hasil Eksekusi & Verifikasi Optimasi P0–P1 (2026-12-06)

Sesuai arahan pengguna, **P0-1 (Supabase WAN region/pooler)** **dilewati/diabaikan** karena Supabase hanya digunakan sebagai database sementara tahap awal, bukan database server produksi akhir. Seluruh file `backend/.env` dan `backend/app/db/session.py` **tidak diubah**.

Enam optimasi level aplikasi (**P0-3, P0-2, P1-1, P1-2, P1-3, P1-4**) telah diimplementasikan tanpa mengubah business logic, keamanan/RBAC, urutan FEFO, locking `FOR UPDATE`, proteksi `IntegrityError`, rumus finansial, maupun kontrak schema API.

### Status Eksekusi

| ID | Optimasi | Status | File Utama |
|---|---|---|---|
| **P0-1** | Supabase region / session pooler | **Dilewati** | — (diabaikan sesuai instruksi pengguna) |
| **P0-3** | Auth 1-query `JOIN` + request-scoped strong `Store` cache (`session.info`) | **Selesai** | `backend/app/core/security/dependencies.py`, repo `inventory`, `dashboard`, `notifications`, `financial` |
| **P0-2** | Batch FEFO candidates & stock reservations (eliminasi N+1 POS & QRIS) | **Selesai** | `backend/app/modules/inventory/repository.py`, `backend/app/modules/payments/reservation_port.py`, `backend/app/modules/payments/reservation_service.py`, `backend/app/modules/pos/stock_validation_service.py` |
| **P1-1** | Batch deduplikasi alert, batch lookup supplier/manager & gabung query unread breakdown | **Selesai** | `backend/app/modules/notifications/repository.py`, `backend/app/modules/notifications/service.py`, `backend/app/modules/notifications/alert_engine.py` |
| **P1-2** | Agregasi SQL skalar expiry & active batch snapshot, hapus re-hydration `sales`/`sale_items`, `payments`, `expenses` & `notifications` ganda | **Selesai** | `backend/app/modules/financial/repository.py`, `backend/app/modules/financial/calculation_engine.py`, `backend/app/modules/dashboard/repository.py`, `backend/app/modules/dashboard/service.py` |
| **P1-3** | Kompresi respons HTTP via `GZipMiddleware(minimum_size=1024)` (schema tetap utuh) | **Selesai** | `backend/app/main.py` |
| **P1-4** | Hapus delay mount 200 ms (debounce hanya `search`), pisahkan `inventory-summary` dari filter/search `ProductsFeature`, hindari fetch ganda `unread-count` di `/dashboard` | **Selesai** | `frontend/src/features/products/ProductsFeature.tsx`, `frontend/src/features/suppliers/SuppliersFeature.tsx`, `frontend/src/components/layout/AppShell.tsx`, `frontend/src/features/dashboard/DashboardFeature.tsx`, `frontend/src/lib/notifications/unreadSync.ts` |

### Benchmark Before vs After (Isolated SQLite WAL, `150p / 250b / 150s`)

| Endpoint / Skenario | SQL Before (dup) | SQL After (dup) | Perubahan SQL | P50 Before → After | P95 Before → After |
|---|---:|---:|---:|---:|---:|
| `GET /api/v1/auth/me` (owner) | 3 (0) | **1 (0)** | **-66.7%** | 9.38 → **7.53 ms** | 17.85 → **9.53 ms** (-46.6%) |
| `GET /api/v1/auth/me` (supplier) | 4 (0) | **1 (0)** | **-75.0%** | 7.55 → 8.98 ms | 12.43 → **11.49 ms** |
| `GET /api/v1/notifications/unread-count` | 5 (0) | **2 (0)** | **-60.0%** | 8.95 → 10.49 ms | 12.23 → 13.01 ms |
| `POST /api/v1/pos/carts/{id}/validate-stock` (10 item) | 36 (28) | **6 (0)** | **-83.3%** (-100% dup) | 27.91 → **14.84 ms** (-46.8%) | 38.70 → **18.28 ms** (-52.8%) |
| `POST /api/v1/pos/carts/{id}/prepare-checkout` | 18 (8) | **12 (3)** | **-33.3%** (-62.5% dup) | 20.03 → 21.47 ms | 38.75 → **34.94 ms** |
| `POST /api/v1/pos/carts/{id}/confirm` | 20 (10) | **13 (5)** | **-35.0%** (-50.0% dup) | 19.46 → **18.82 ms** | 21.91 → **20.81 ms** |
| `POST /api/v1/payments/qris` (mock gateway, 3 item) | 33 (12) | **28 (8)** | **-15.2%** (-33.3% dup) | 26.81 → 32.52 ms | 51.64 → 52.52 ms |
| `POST /api/v1/consignment/receipts/{id}/confirm` | 27 (10) | **22 (6)** | **-18.5%** (-40.0% dup) | 24.16 → 26.03 ms | 37.50 → 38.33 ms |
| `POST /api/v1/notifications/evaluate` | 122 (113) | **10 (1)** | **-91.8%** (-99.1% dup) | 74.44 → **38.01 ms** (-48.9%) | 91.51 → **43.67 ms** (-52.3%) |
| `GET /api/v1/dashboard/overview?period=today` | 30 (8) | **19 (1)** | **-36.7%** (-87.5% dup) | 71.01 → **54.95 ms** (-22.6%) | 99.42 → **69.13 ms** (-30.5%) |
| `GET /api/v1/dashboard/overview?period=last_7_days` | 31 (9) | **20 (1)** | **-35.5%** (-88.9% dup) | 83.11 → **68.87 ms** (-17.1%) | 191.14 → **146.13 ms** (-23.6%) |
| `GET /api/v1/dashboard/overview?period=current_month` | 31 (9) | **20 (1)** | **-35.5%** (-88.9% dup) | 79.94 → **65.79 ms** (-17.7%) | 190.12 → **128.65 ms** (-32.3%) |

*Catatan:* Pada database SQLite in-process lokal, perbedaan ±1–5 ms pada skenario write berdurasi singkat adalah jitter CPU/FS normal; manfaat utama pengurangan round-trip SQL (`-112` SQL di `notifications/evaluate`, `-30` SQL di `validate-stock`, `-11` SQL di `dashboard/overview`, dan `-2` s/d `-3` SQL di setiap request auth) akan terasa jauh lebih besar pada database PostgreSQL produksi berbasis jaringan.

### Scaling `GET /api/v1/dashboard/overview?period=today` (Apples-to-Apples)

| Skala Dataset | SQL Before → After | P50 Before → After | P95 Before → After |
|---|---:|---:|---:|
| `50` batch / `40` sales | 29 → **19** | 37.93 → **34.70 ms** (-8.5%) | 49.70 → **39.91 ms** (-19.7%) |
| `250` batch / `150` sales | 29 → **19** | 59.53 → **51.86 ms** (-12.9%) | 81.04 → **58.00 ms** (-28.4%) |
| `1,000` batch / `400` sales | 29 → **19** | 130.54 → **91.19 ms** (-30.1%) | 293.50 → **117.61 ms** (-59.9%) |

Rasio pertumbuhan P95 (`50b/40s` → `1,000b/400s`) turun dari **`5.91×`** menjadi **`2.95×`**.

### Verifikasi Kompresi `GZipMiddleware` (ASGI Wire Bytes)

| Endpoint | Raw (`identity`) | GZip (`gzip`) | Penghematan |
|---|---:|---:|---:|
| `GET /api/v1/financial/reports?limit=50` (5 laporan) | 336,163 B | **38,306 B** | **-88.6%** |
| `GET /api/v1/products?status=active&limit=200` | 109,972 B | **11,433 B** | **-89.6%** |
| `GET /api/v1/dashboard/inventory-summary?limit=200` | 66,046 B | **6,003 B** | **-90.9%** |

### Ringkasan Verifikasi Kualitas

- **Ekuivalensi numerik & urutan FEFO:** **5/5 lulus** (`list_fefo_candidates_bulk`, `aggregate_expiry_metrics`, `aggregate_active_store_batches_snapshot`, `FinancialCalculationEngine` dengan/tanpa snapshot + kategori beban, dan `list_non_paid_sales_in_utc_window`).
- **Backend lint:** `ruff check app` lulus (`0` error).
- **Backend unit test:** `145` unit test aplikasi lulus (`pytest -m unit -q`). Satu tes pra-ada `tests/unit/test_database.py::test_alembic_phase5_migration_upgrade_and_downgrade_cycle` gagal karena `backend/.env` menyetel `DATABASE_DIRECT_URL` (Alembic membaca `DATABASE_DIRECT_URL` alih-alih `DATABASE_URL` SQLite temp yang di-monkeypatch; tidak terkait perubahan P0–P1 dan gagal sebelum langkah `downgrade`).
- **Frontend checks:** `npm run typecheck` (`0` error), `npm run lint` (`0` error/warning), dan `npm test` (`10/10` file, **`51/51` test lulus**).
