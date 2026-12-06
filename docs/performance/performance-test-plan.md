# Performance Test Plan — Kulakan (Phase 20)

**Document:** Rencana Pengujian & Metodologi Audit Latency Menyeluruh  
**Project:** Kulakan — AI-Driven Retail Operations & Consignment Management Platform for MSMEs  
**Execution Date (UTC):** `2026-12-06T04:25:00Z` (`2026-12-06 12:25 WITA / UTC+8`)  
**Script:** [`backend/scripts/benchmark_phase20.py`](../../backend/scripts/benchmark_phase20.py)  
**Raw Output:** [`docs/performance/latency-results.csv`](./latency-results.csv) (`3,737` observasi mentah)  
**Historical Reference:** [`docs/qa/performance-testing.md`](../qa/performance-testing.md) *(Phase 15, 2026-12-05 — dipisahkan ketat dari hasil Phase 20)*

---

## 1. Tujuan & Prinsip Audit

1. **Measure First, Optimize Later:** Tidak melakukan refactoring arsitektur, penghapusan validasi, atau perubahan business logic (POS, FEFO, pembayaran, perhitungan finansial) selama pengambilan baseline.
2. **Evidence-Only Reporting:** Seluruh angka berasal dari pengukuran aktual dengan monotonic clock (`time.perf_counter()`). Komponen yang tidak dapat diukur secara aman/gratis diberi status **`NOT MEASURED`** secara eksplisit.
3. **Strict Layer Separation:** Memisahkan secara tegas:
   - **Client-Side E2E / Web Vitals** (browser rendering + jaringan + API).
   - **API Latency (ASGI/HTTP)** (total waktu request→response).
   - **Backend Processing Time** (`api_ms - db_ms`: routing, JWT/Argon2id, Pydantic validation/serialization, Python aggregation, OpenCV, generator CSV/PDF).
   - **Database Latency & Query Count** (hook event SQLAlchemy `before_cursor_execute` / `after_cursor_execute` + penghitungan *duplicate SQL templates* untuk deteksi N+1).
   - **WAN Round-Trip Supabase (Read-Only Probe)** (pengukuran `SELECT 1` aktual ke pooler PostgreSQL cloud).
   - **External Service Latency** (Midtrans Sandbox, OpenAI Whisper, PaddleOCR HTTP).

---

## 2. Lingkungan Pengujian (Test Environment)

| Komponen | Spesifikasi Aktual |
| --- | --- |
| **Operating System** | Microsoft Windows 11 Home Single Language (`10.0.26300`) |
| **CPU** | AMD Ryzen 5 5500U with Radeon Graphics (`6C / 12T`) |
| **RAM** | `15.33 GB` total (`1.39 GB` free saat audit — tercatat sebagai *host memory pressure*) |
| **Backend Runtime** | Python `3.13.5`, FastAPI (`>=0.115`, sync endpoints pada threadpool AnyIO), SQLAlchemy `2.x`, Pydantic `2.x`, `psycopg[binary]` v3, `argon2-cffi`, `opencv-python-headless`, `Pillow` |
| **Frontend Runtime** | Node.js `v24.15.0`, Next.js `15.5.29` (Webpack production build di `.next/`, terisolasi dari `.next-dev/`), React `19`, TypeScript `5.8`, Tailwind CSS `4`, `three` (lazy-imported) |
| **Isolated Benchmark DB** | File-backed SQLite temporary (`PRAGMA journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`, `pool_size=10`, `max_overflow=10`) |
| **Configured Cloud DB (Read-Only Probe)** | Supabase PostgreSQL `17.12` (`aarch64-unknown-linux-gnu`), host `aws-1-ap-northeast-1.pooler.supabase.com:5432` (**Tokyo, Japan — cross-region WAN dari Indonesia UTC+8**), `sslmode=require`, `pool_size=5`, `max_overflow=10`, `pool_pre_ping=True`, `pool_recycle=1800`, `prepare_threshold` default (`DISABLE_PREPARED=False`) |
| **AI & Gateway Guard Flags** | `AI_INFERENCE_ENABLED=false`, `SPEECH_PROVIDER=whisper` (`whisper-large-v3`), `NLU_PROVIDER=rule_based`, `OCR_PROVIDER=paddleocr_http` (`PP-OCRv4`), `MIDTRANS_PROVIDER=midtrans`, `MIDTRANS_ENVIRONMENT=sandbox`, `STORAGE_PROVIDER=local` |
| **Total Registered API Endpoints** | `143` operasi HTTP pada `123` path (`/api/v1/*` + `/`, `/health`, `/ready`) |
| **Supabase Live Schema State** | `35` tabel `public`, `294` index, `pg_stat_statements 1.11` aktif, **`pg_trgm` tidak terpasang**; data live hampir kosong (`stores=1`, `users=1`, `user_sessions=1`, `refresh_tokens=13`, seluruh tabel operasional `0` baris) |

---

## 3. Kondisi Dataset Uji Terisolasi

Karena database Supabase dev masih kosong (`0` baris operasional) dan tidak boleh dicemari data benchmark, seluruh pengujian CRUD, agregasi, dan konkurensi dijalankan pada database SQLite *file-backed* terisolasi sementara (otomatis dibersihkan pasca-eksekusi):

### 3.1. Primary Realistic MSME Dataset (`primary_150p_250b_150s`)
- `1` toko aktif (`Asia/Jakarta`, `expiry_warning_days=7`, `default_min_stock_threshold=10`) + `3` user (`store_owner`, `cashier`, `supplier`)
- `150` produk aktif + `150` alias aktif (`8` kategori oleh-oleh)
- `25` mitra pemasok + `25` perjanjian konsinyasi aktif (`percentage` 80/20 & `fixed_unit_price`) + `100` relasi `supplier_products` + `40` berita acara penerimaan terkonfirmasi (`40` item)
- `250` batch inventori (campuran `consignment` & `store_owned`, aktif, mendekati kedaluwarsa `1–6` hari, dan lewat kedaluwarsa `1–5` hari)
- `150` transaksi penjualan `paid` (`300` `sale_items`, 50% hari ini & 50% tersebar 1–12 hari lalu) + `150` `payments` & `150` `payment_attempts` + `150` `stock_movements`
- `50` pengeluaran operasional (`5` kategori)
- `35` notifikasi (`20` belum resolved, `15` resolved)
- `100` baris `audit_logs`
- Waktu seeding terukur: `1,026.21 ms`

### 3.2. Dataset Uji Skalabilitas Batch & Transaksi
Untuk menguji pola pertumbuhan kompleksitas ($O(\log N)$ vs $O(N)$):
- **Small:** `50` batches, `40` sales (`150` produk, `25` pemasok)
- **Medium:** `250` batches, `150` sales (`150` produk, `25` pemasok)
- **Large:** `1,000` batches, `400` sales (`150` produk, `25` pemasok)

### 3.3. Aset Uji Sintetis (Lokal, Zero-Cost)
- **Voice AI:** WAV PCM 16-bit mono `16 kHz`, durasi `1.6` detik (`51,244` bytes).
- **Vision OCR:** PNG sintetis `680×900` px dalam 4 variasi pencahayaan/ketajaman:
  - `clean` (`14,170 B`, Laplacian var `2,146.1`, luma `244.9`)
  - `blurry` (`17,265 B`, Gaussian blur `r=3.5`, Laplacian var `0.5`, luma `244.9`)
  - `dark` (`14,486 B`, Laplacian var `962.7`, luma `44.1`)
  - `bright` (`14,380 B`, Laplacian var `728.2`, luma `252.2`)

---

## 4. Standar Sampel, Statistik & Cold vs Warm

- **Pemisahan Cold vs Warm:** Iterasi ke-0 (`mode=cold`) dipisahkan dari perhitungan statistik `warm` (`min`, `avg`, `p50`, `p95`, `p99`, `max`).
- **Kualitas Sampel (mengacu §4.2):**
  - **High-frequency read (`n=100`):** `/auth/me`, `GET /products` (list & search), `GET /inventory/batches`, `GET /dashboard/overview?period=today`, `GET /notifications`, `GET /notifications/unread-count` → **P95 representatif** (`n >= 100`).
  - **Standard read (`n=30–50`):** endpoint baca sekunder lainnya → **baseline awal memadai** (`n >= 30`), P95 diberi catatan sampel sedang.
  - **Write / heavy CPU / Argon2id (`n=5–25`):** login Argon2id, CRUD, checkout, QRIS, webhook settlement, OCR upload/process/approve, report prepare/approve, alert evaluation → **smoke / baseline awal** (P95 terbatas; **P99 tidak diklaim representatif** karena seluruh skenario `< 1,000` observasi).
  - **Single-shot (`n=1`):** `POST /auth/logout` (mencabut sesi uji aktif).
- **Supabase Read-Only Probe:** `1` cold connect + `15` warm single-query `SELECT 1` RTT + `12` warm pooled checkout (`pool_pre_ping=True` + `SELECT 1`) + `4` read-only `EXPLAIN` / catalog checks.
- **Konkurensi:**
  - Campuran 4 endpoint baca paralel (`/dashboard/overview`, `/products?search=bakpia`, `/inventory/batches`, `/notifications/unread-count`) pada `1` (`8` req), `4` (`32` req), dan `8` worker thread (`64` req).
  - *Race test* `8` webhook duplikat paralel pada transaksi 2-item yang sama untuk memverifikasi integritas idempotensi `StockMovement`.

---

## 5. Aturan Perlindungan Biaya, Pembayaran & Data

- **Zero Paid AI Execution:** `AI_INFERENCE_ENABLED=false` tidak pernah diubah. OpenAI Whisper & PaddleOCR live tidak dipanggil; uji internal menggunakan stub `mock` hanya di `app_env="test"` (sesuai guardrail `Settings.is_ai_inference_allowed`).
- **Zero Production Payments:** Midtrans production/live API tidak dipanggil. Pengujian internal memakai `MockPaymentProvider` + verifikasi tanda tangan SHA-512 asli (`MidtransSignatureVerifier`).
- **Zero Cloud DB Mutation:** Koneksi ke Supabase PostgreSQL hanya menjalankan `SELECT 1`, `SELECT version()`, `pg_stat_user_tables`, `pg_indexes`, `pg_extension`, dan `EXPLAIN` (bukan `EXPLAIN ANALYZE` pada query mutasi).
- **Browser Live Test Policy:** Sesuai instruksi eksplisit pengguna untuk menghindari eksekusi browser/server otomatis yang memakan token, *live Chromium Web Vitals* (`LCP`, `INP`, `CLS`) tidak dijalankan ulang pada Phase 20 (ditandai `NOT MEASURED`, disertai referensi historis Phase 15 secara terpisah).

---

## 6. Cakupan Modul & Skenario (102 Skenario Terukur)

| No | Modul | Jumlah Skenario | Status Eksekusi |
| --- | --- | ---: | --- |
| 0 | Health & Meta (`/health`, `/ready`) | 2 | Measured (`100%` pass) |
| 1 | Authentication & Role Management | 8 | Measured (`100%` pass) |
| 2 | Product Catalog Management | 10 | Measured (`100%` pass) |
| 3 | Supplier Management & QR | 8 | Measured (`100%` pass) |
| 4 | Consignment Management & Supplier Portal | 7 | Measured (`100%` pass) |
| 5 | Inventory & FEFO Engine | 10 | Measured (`100%` pass) |
| 6 | Voice AI Processing | 3 | Internal pipeline + 503 guard measured; Live Whisper `NOT MEASURED` |
| 7 | POS & Transaction Engine | 11 | Measured (`100%` pass) |
| 8 | Midtrans Dynamic QRIS & Webhooks | 6 | Internal + SHA-512 + FEFO + race measured; Live Sandbox RTT `NOT MEASURED` |
| 9 | Vision OCR & Document Processing | 11 | Internal + OpenCV + 4 variants + 503 guard measured; Live PaddleOCR `NOT MEASURED` |
| 10 | Financial Reporting & Settlement | 10 | Measured (`100%` pass) |
| 11 | Operational Dashboard | 7 | Measured (`100%` pass) |
| 12 | Notifications & Alert Engine | 4 | Measured (`100%` pass) |
| 13 | Audit Trail, Idempotency & Settings | 5 | Measured (`100%` pass) |
| — | **Total API Scenarios** | **102** | **`102/102` valid (`3,737` raw rows di CSV)** |

---

## 7. Evaluasi Instrumentation Saat Ini (§8)

| Kemampuan Telemetry | Status di Repo | Lokasi | Catatan |
| --- | --- | --- | --- |
| **Request Timing Middleware (`perf_counter`)** | **Tersedia** | `backend/app/core/logging/middleware.py` | Mencatat `duration_ms` ke structured log |
| **Correlation ID (`X-Request-ID`)** | **Tersedia** | `backend/app/core/logging/middleware.py` | Memvalidasi ASCII `X-Request-ID` masuk atau generate UUID4 & echo ke header respons |
| **`Server-Timing` / DB Timing Header** | **Belum Tersedia** | — | Hanya tersedia lewat `SQLProfiler` pada `benchmark_phase20.py` |
| **DB Slow-Query Logging** | **Belum Tersedia** | `backend/app/db/session.py` | `pg_stat_statements 1.11` sudah aktif di Supabase PG |
| **Frontend API Client Timing & Request ID** | **Belum Tersedia** | `frontend/src/lib/api/client.ts` | Belum mengirim client `X-Request-ID` maupun merekam `performance.now()` |
| **Distributed Tracing (OpenTelemetry)** | **Belum Tersedia** | — | Logging saat ini bersifat per-request lokal, bukan full distributed trace |

*Perubahan kecil pada fase ini hanya berupa penambahan skrip uji non-invasif `backend/scripts/benchmark_phase20.py`; tidak ada perubahan pada middleware/business logic runtime.*

---

## 8. Cara Menjalankan Ulang (Repeatable)

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\benchmark_phase20.py
```

Output otomatis memperbarui `docs/performance/latency-results.csv` tanpa menyentuh data operasional Supabase maupun menjalankan inferensi AI berbayar.
