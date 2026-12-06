# Comprehensive Latency Audit & Performance Benchmark Report — Kulakan (Phase 20)

**Project:** Kulakan — AI-Driven Retail Operations & Consignment Management Platform for MSMEs  
**Audit Date (UTC):** `2026-12-06T04:25:00Z` (`2026-12-06 12:25 WITA / UTC+8`)  
**Total Measured Scenarios:** `102` skenario API unik + `2` probe WAN Supabase PG `17.12` + `3` tingkat konkurensi + `3` skala dataset (`50/250/1,000` batch) + `4` variasi gambar OpenCV  
**Total Raw Observations:** **`3,737`** baris di [`latency-results.csv`](./latency-results.csv) (`102/102` skenario **100% sukses**, `0` error/timeout)  
**Companion Docs:** [`performance-test-plan.md`](./performance-test-plan.md) · [`performance-bottleneck-analysis.md`](./performance-bottleneck-analysis.md) · [`benchmark_phase20.py`](../../backend/scripts/benchmark_phase20.py)

---

## 1. Executive Summary

- **Performa Internal Backend & DB Lokal (SQLite WAL Terisolasi, `150` produk / `250` batch / `150` sales):** Sebagian besar endpoint baca & tulis Kulakan cepat secara lokal — **85 dari 102 skenario memiliki API P50 `< 25 ms`** (tercepat: `GET /health` `4.02 ms`, `GET /ready` `4.70 ms`, `GET /auth/me` `9.38 ms`, `POST /payments/webhooks/midtrans` duplicate replay `7.84 ms`, valid settlement `24.86 ms`).
- **Temuan Kritis Cloud WAN & Amplifikasi Query (Supabase Tokyo):** Probe *read-only* ke database yang dikonfigurasi (`aws-1-ap-northeast-1.pooler.supabase.com:5432`) mengukur:
  - Cold TCP+TLS connect + `SELECT 1`: **`1,883.94 ms`** (verifikasi awal: `1,954.03 ms`).
  - Warm single-query `SELECT 1` RTT (`n=15`): **P50 `87.69 ms`**, **P95 `174.48 ms`**.
  - Warm pooled checkout + `pool_pre_ping=True` (`n=12`): **P50 `358.07 ms`**, **P95 `500.20 ms`** (`+270.38 ms` overhead per checkout!).
  - Karena beberapa endpoint menjalankan **30–122 query SQL sekuensial** (termasuk N+1 query nyata), latensi di atas WAN Tokyo terproyeksi menembus **`~3.0–11.0 detik`** (mis. `dashboard/overview` `31 SQL` → ~`2.99 dtk` P50 / ~`5.68 dtk` P95; `notifications/evaluate` `122 SQL` → ~`10.97 dtk` P50).
- **Status Target PRD:** **Memenuhi sebagian secara lokal, namun BELUM DAPAT DINILAI PENUH secara end-to-end produksi** karena layanan eksternal berbayar (`Whisper`, `PaddleOCR`), `Midtrans Sandbox` live HTTP, dan *live Chromium Web Vitals* Phase 20 berstatus **`NOT MEASURED`** sesuai guardrail keamanan/biaya & hemat token.

---

## 2. Evaluasi Target Awal PRD (§3)

| Requirement (PRD) | Target Awal PRD | Bukti Pengukuran Aktual (Phase 20) | Proyeksi / Catatan Eksternal | Status |
| --- | ---: | --- | --- | --- |
| **Main page navigation & loading** | `<= 3,000 ms` | **Live Chromium Phase 20:** `NOT MEASURED` *(lihat referensi historis Phase 15: `549–2,427 ms` pada API lokal)*. **Backend API lokal Phase 20:** `dashboard/overview` P50 **`71.01 ms`** (`today`) / **`83.11 ms`** (`7d`, P95 `191.14 ms`); `products` P50 `11.32 ms`. | **Peringatan WAN:** Di atas Supabase Tokyo (`87.69 ms` P50 RTT), `31 SQL` + `pre_ping` memproyeksikan **`~2,989 ms` P50 / `~5,680 ms` P95** hanya untuk 1 API `/dashboard/overview`! | **WARNING** *(Local OK; Live CWV NOT MEASURED; Cloud WAN berisiko FAIL)* |
| **Voice command processing** | `<= 5,000 ms` | Pipeline internal (`WAV 1.6s` validation + rule-based NLU + catalog matching `150` SKU, `mock` ASR, `n=25`): P50 **`168.01 ms`**, P95 **`195.89 ms`**, DB `0.60 ms` (`5 SQL`). Guard 503 (`AI_INFERENCE_ENABLED=false`): P50 **`9.45 ms`**. | **Live OpenAI Whisper (`whisper-large-v3`):** **`NOT MEASURED`** (diblokir guardrail biaya `AI_INFERENCE_ENABLED=false`). | **NOT MEASURED** *(E2E live)* / **PASS** *(internal only)* |
| **Simple receipt OCR processing** | `<= 10,000 ms` | Upload lokal (`n=12`): P50 **`55.50 ms`**. Pipeline internal (`OpenCV` + parsing + matching + dup check, `mock` OCR, `n=10`): P50 **`264.91 ms`**, P95 **`295.78 ms`**, DB `4.46 ms` (`47 SQL`). Variasi OpenCV (`n=15`): `clean 16.53`, `blurry 17.69`, `dark 16.64`, `bright 18.97 ms`. Guard 503: P50 **`9.32 ms`**. | **Live PaddleOCR (`PP-OCRv4`):** **`NOT MEASURED`** (`AI_INFERENCE_ENABLED=false`, URL kosong). *Peringatan WAN:* `47 SQL` menambah proyeksi ~`4.39 dtk` di Tokyo! | **NOT MEASURED** *(E2E live)* / **PASS** *(internal only)* |
| **Payment status update (webhook)** | Segera setelah webhook valid diterima | Valid settlement SHA-512 + status `paid` + FEFO deduction 2-item (`n=12`): P50 **`24.86 ms`**, P95 **`45.82 ms`**, DB `3.00 ms` (`30 SQL`). Duplicate replay (`n=25`): P50 **`7.84 ms`**, P95 **`9.70 ms`** (`2 SQL`). Race `8` thread: **`8/8` HTTP 200**, tepat `2` `StockMovement`. | Tidak mencakup latensi push server Midtrans ke endpoint publik & sinkronisasi polling/manual frontend. Di WAN Tokyo, `30 SQL` terproyeksi ~`2.90 dtk`. | **PASS** *(Internal ACID)* / **WARNING** *(WAN query count)* |

### Rekomendasi Target Awal untuk Fitur Non-PRD *(BUKAN persyaratan resmi PRD!)*

| Aktivitas Operasional | Criticality | Baseline Lokal P50 / P95 | Rekomendasi Target P95 (Produksi) | Alasan Teknis & Bisnis |
| --- | --- | --- | ---: | --- |
| POS Search / Add / Update Cart | **Kritis** | `13.46–16.32` / `16.89–24.57 ms` | `<= 250 ms` | Interaksi kasir berulang saat antrean pelanggan |
| POS Validate Stock & Confirm Checkout | **Kritis** | `19.46–27.91` / `21.91–38.70 ms` | `<= 500 ms` | Transaksi inti sebelum memunculkan QRIS |
| Create Dynamic QRIS (incl. Midtrans) | **Kritis** | `26.81` / `51.64 ms` *(internal)* | `<= 2,500 ms` | Memuat RTT HTTPS Midtrans Core API |
| Webhook Settlement Processing | **Kritis** | `24.86` / `45.82 ms` | `<= 500 ms` | Mencegah retry timeout dari Midtrans |
| Login (Argon2id) | **Tinggi** | `89.66` / `94.20 ms` | `<= 600 ms` | Argon2id sengaja *CPU-hard* (`~86 ms`) demi keamanan |
| Auth Verification (`/auth/me`) | **Tinggi** | `9.38` / `17.85 ms` | `<= 150 ms` | Dijalankan saat bootstrap & setiap guard request |
| Consignment Confirm Receipt | **Tinggi** | `24.16` / `37.50 ms` | `<= 800 ms` | Transaksi tulis atomik saat pemasok menunggu |
| Financial Report Prepare / Export | **Sedang** | `21.70–43.91` / `28.44–105.95 ms` | `<= 3,000 ms` | Frekuensi harian/mingguan, agregasi multi-tabel |
| Alert Engine (`notifications/evaluate`) | **Sedang** | `74.44` / `91.51 ms` | `<= 1,500 ms` | Dipicu manual oleh owner; butuh batching query |

---

## 3. Feature-Level Latency Report — Seluruh 102 Skenario (§12)

> **Catatan Pembacaan:**
> - **Environment:** `local_windows_sqlite_wal` (`AMD Ryzen 5 5500U`, Python `3.13.5`, `primary_150p_250b_150s`), `2026-12-06T04:25:00Z`, `source = benchmark_phase20.py` → `latency-results.csv`.
> - **Client E2E (Live Browser Phase 20):** `NOT MEASURED` *(lihat §6 untuk referensi Phase 15 & aset build)*.
> - **Kualitas Sampel P95:** `n >= 100` diberi tanda `★` (representatif); `n = 30–50` baseline awal; `n < 30` *smoke / terbatas*. P99 tidak diklaim karena `n < 1,000`.
> - **WAN P50 Proj.:** Proyeksi ilustratif berbasis RTT Supabase Tokyo aktual (`270.38 ms + sql × 87.69 ms`, **bukan** pengukuran live endpoint).

### 3.1. Health & Meta (2 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Health | Liveness probe (`GET /health`) | 50 | 9.36 | NOT MEASURED | 4.02 | 6.08 | 4.02 | 0.00 | 0 (0) | N/A | 81 B | 100% | PASS |
| Health | Readiness probe (`GET /ready`) | 50 | 6.45 | NOT MEASURED | 4.70 | 6.13 | 4.68 | 0.02 | 1 (0) | N/A | 137 B | 100% | PASS |

### 3.2. Authentication & Role Management (8 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Auth & RBAC | Login valid (Argon2id + session + JWT) | 15 | 108.04 | NOT MEASURED | 89.66 | 94.20 | 89.38 | 0.29 | 5 (0) | N/A | 1,318 B | 100% | PASS |
| Auth & RBAC | Login invalid password (Argon2id constant-work) | 10 | 85.07 | NOT MEASURED | 86.50 | 89.13 | 86.44 | 0.07 | 1 (0) | N/A | 156 B | 100% | PASS |
| Auth & RBAC | Verify user profile (`/auth/me`, owner) | 100★ | 16.90 | NOT MEASURED | 9.38 | 17.85 | 9.23 | 0.16 | 3 (0) | N/A | 747 B | 100% | WARNING *(3 SQL)* |
| Auth & RBAC | Verify supplier role context (`/auth/me`) | 30 | 9.62 | NOT MEASURED | 7.55 | 12.43 | 7.43 | 0.13 | 4 (0) | N/A | 257 B | 100% | WARNING *(4 SQL)* |
| Auth & RBAC | Unauthorized rejection (401) | 30 | 5.96 | NOT MEASURED | 5.53 | 7.32 | 5.53 | 0.00 | 0 (0) | N/A | 175 B | 100% | PASS |
| Auth & RBAC | RBAC forbidden check (cashier → reports 403) | 30 | 199.70 | NOT MEASURED | 7.70 | 9.63 | 7.60 | 0.10 | 3 (0) | N/A | 175 B | 100% | PASS |
| Auth & RBAC | Session refresh rotation (cookie + CSRF) | 20 | 14.10 | NOT MEASURED | 8.97 | 11.26 | 8.74 | 0.24 | 7 (0) | N/A | 1,318 B | 100% | PASS |
| Auth & RBAC | Logout revoke session | 1 | — | NOT MEASURED | 11.25 | 11.25 | 10.93 | 0.31 | 4 (0) | N/A | 52 B | 100% | WARNING *(n=1)* |

### 3.3. Product Catalog Management (10 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Products | Initial paginated list (`limit=15`) | 100★ | 28.31 | NOT MEASURED | 11.32 | 14.79 | 10.78 | 0.51 | 6 (0) | N/A | 11,068 B | 100% | PASS |
| Products | Full active catalog load (`limit=200`, POS) | 50 | 25.68 | NOT MEASURED | 19.45 | 27.63 | 18.61 | 0.87 | 6 (0) | N/A | **109,972 B** | 100% | WARNING *(payload)* |
| Products | Search query (`'bakpia'`) | 100★ | 17.51 | NOT MEASURED | 13.46 | 16.89 | 12.61 | 0.83 | 6 (0) | N/A | 11,067 B | 100% | WARNING *(no pg_trgm)* |
| Products | Category + status filter | 50 | 13.15 | NOT MEASURED | 12.98 | 18.07 | 12.39 | 0.66 | 6 (0) | N/A | 10,920 B | 100% | PASS |
| Products | Product lookup / matching query | 50 | 34.08 | NOT MEASURED | 11.43 | 12.94 | 11.03 | 0.39 | 4 (0) | N/A | 143 B | 100% | PASS |
| Products | Product detail load | 50 | 24.70 | NOT MEASURED | 9.81 | 13.36 | 9.55 | 0.27 | 5 (0) | N/A | 729 B | 100% | PASS |
| Products | Product aliases list | 50 | 11.84 | NOT MEASURED | 9.66 | 11.62 | 9.40 | 0.27 | 6 (1) | N/A | 375 B | 100% | PASS |
| Products | Create product | 15 | 41.41 | NOT MEASURED | 13.09 | 14.88 | 12.28 | 0.50 | 9 (2) | N/A | 489 B | 100% | PASS |
| Products | Update product | 15 | 11.82 | NOT MEASURED | 15.47 | 17.74 | 14.48 | 0.57 | 9 (2) | N/A | 489 B | 100% | PASS |
| Products | Deactivate product | 10 | — | NOT MEASURED | 14.88 | 18.36 | 14.31 | 0.97 | 10 (3) | N/A | 491 B | 100% | PASS |

### 3.4. Supplier Management & QR (8 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Suppliers | List suppliers (`limit=15`) | 50 | 22.83 | NOT MEASURED | 9.64 | 12.67 | 9.31 | 0.30 | 5 (0) | N/A | 7,845 B | 100% | PASS |
| Suppliers | Search supplier (`'Sentosa'`) | 50 | 12.88 | NOT MEASURED | 13.05 | 15.93 | 12.63 | 0.44 | 5 (0) | N/A | 7,845 B | 100% | PASS |
| Suppliers | Supplier detail | 50 | 12.19 | NOT MEASURED | 10.68 | 14.00 | 10.45 | 0.22 | 4 (0) | N/A | 550 B | 100% | PASS |
| Suppliers | Supplier mapped products | 50 | 15.33 | NOT MEASURED | 10.06 | 13.56 | 9.76 | 0.28 | 6 (0) | N/A | 2,104 B | 100% | PASS |
| Suppliers | Register supplier | 12 | 19.61 | NOT MEASURED | 13.37 | 23.74 | 12.53 | 0.45 | 8 (2) | N/A | 517 B | 100% | PASS |
| Suppliers | Update supplier | 12 | 11.95 | NOT MEASURED | 11.93 | 14.37 | 11.56 | 0.39 | 8 (2) | N/A | 523 B | 100% | PASS |
| Suppliers | Generate supplier QR identity (`segno`) | 12 | 34.97 | NOT MEASURED | 26.15 | 29.38 | 25.64 | 0.53 | 10 (2) | N/A | 2,961 B | 100% | PASS |
| Suppliers | Scan & verify supplier QR | 30 | 8.63 | NOT MEASURED | 8.82 | 10.12 | 8.63 | 0.18 | 5 (0) | N/A | 245 B | 100% | PASS |

### 3.5. Consignment Management & Supplier Portal (7 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Consignment | List agreements (`limit=50`) | 40 | 18.48 | NOT MEASURED | 10.85 | 13.49 | 10.47 | 0.37 | 5 (0) | N/A | 18,752 B | 100% | PASS |
| Consignment | List consignment receipts (`limit=30`) | 40 | 17.10 | NOT MEASURED | 12.51 | 14.28 | 11.95 | 0.54 | 7 (0) | N/A | 39,266 B | 100% | PASS |
| Consignment | Receipt detail | 40 | 13.08 | NOT MEASURED | 10.51 | 14.84 | 10.27 | 0.25 | 6 (0) | N/A | 1,307 B | 100% | PASS |
| Consignment | Create draft receiving receipt | 12 | 50.20 | NOT MEASURED | 18.31 | 25.92 | 17.13 | 1.51 | 16 (4) | N/A | 1,287 B | 100% | PASS |
| Consignment | Confirm receipt (+ atomic batch & movement) | 10 | — | NOT MEASURED | 24.16 | 37.50 | 21.51 | 2.67 | **27 (10)** | N/A | 1,412 B | 100% | WARNING *(dup SQL)* |
| Consignment | Supplier Portal: own profile (`/suppliers/me`) | 30 | 9.59 | NOT MEASURED | 7.96 | 10.33 | 7.73 | 0.18 | 5 (1) | N/A | 614 B | 100% | PASS |
| Consignment | Supplier Portal: own summary (`current_month`) | 30 | 33.87 | NOT MEASURED | 12.67 | 16.52 | 12.15 | 0.58 | 8 (1) | N/A | 1,235 B | 100% | PASS |

### 3.6. Inventory & FEFO Engine (10 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Inventory & FEFO | List batches (`limit=50`) | 100★ | 21.53 | NOT MEASURED | 12.34 | 15.63 | 11.62 | 0.66 | 6 (1) | N/A | 42,191 B | 100% | PASS |
| Inventory & FEFO | Filter active consignment batches | 50 | 12.03 | NOT MEASURED | 10.65 | 14.25 | 10.12 | 0.56 | 6 (1) | N/A | 12,757 B | 100% | PASS |
| Inventory & FEFO | Batch detail | 50 | 17.32 | NOT MEASURED | 10.54 | 13.11 | 10.31 | 0.25 | 6 (1) | N/A | 1,483 B | 100% | PASS |
| Inventory & FEFO | Stock movement history (`limit=20`) | 50 | 11.59 | NOT MEASURED | 9.79 | 12.04 | 9.38 | 0.38 | 5 (0) | N/A | 13,929 B | 100% | PASS |
| Inventory & FEFO | Near-expiry monitoring | 50 | 12.41 | NOT MEASURED | 11.16 | 12.83 | 10.85 | 0.26 | 5 (1) | N/A | 28,144 B | 100% | PASS |
| Inventory & FEFO | Expired-stock checking | 50 | 14.89 | NOT MEASURED | 10.65 | 13.46 | 10.34 | 0.32 | 5 (1) | N/A | 14,282 B | 100% | PASS |
| Inventory & FEFO | Product stock availability lookup | 50 | 11.00 | NOT MEASURED | 10.53 | 13.06 | 10.28 | 0.26 | 6 (1) | N/A | 11,801 B | 100% | PASS |
| Inventory & FEFO | FEFO allocation simulation plan | 50 | 12.80 | NOT MEASURED | 11.53 | 16.21 | 11.20 | 0.31 | 6 (1) | N/A | 546 B | 100% | PASS |
| Inventory & FEFO | Store-owned batch receiving | 12 | 59.29 | NOT MEASURED | 15.86 | 21.27 | 14.05 | 1.87 | 10 (2) | N/A | 849 B | 100% | PASS |
| Inventory & FEFO | Stock adjustment (`physical_correction`) | 12 | 15.80 | NOT MEASURED | 14.26 | 42.17 | 12.65 | 1.61 | 8 (1) | N/A | 643 B | 100% | PASS |

### 3.7. Voice AI Processing (3 skenario + 1 eksternal `NOT MEASURED`)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Voice AI | Capabilities check | 30 | 11.12 | NOT MEASURED | 9.55 | 11.26 | 9.44 | 0.12 | 3 (0) | N/A | 362 B | 100% | PASS |
| Voice AI | AI Guard fast-fail (`503`, `AI_INFERENCE_ENABLED=false`) | 15 | 88.62 | NOT MEASURED | 9.45 | 11.75 | 9.32 | 0.11 | 3 (0) | 0 ms (blocked) | 367 B | 100% | PASS |
| Voice AI | Internal pipeline (`WAV 1.6s` + NLU + catalog match, **mock ASR**) | 25 | 268.62 | NOT MEASURED | **168.01** | **195.89** | 167.46 | 0.60 | 5 (0) | NOT MEASURED | 2,757 B | 100% | WARNING *(no live ASR)* |
| Voice AI | Live OpenAI Whisper (`whisper-large-v3`) inference | 0 | — | NOT MEASURED | — | — | — | — | — | NOT MEASURED | — | — | **NOT MEASURED** |

### 3.8. POS & Transaction Engine (11 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| POS | Create draft cart | 20 | 28.25 | NOT MEASURED | 14.73 | 19.30 | 13.68 | 1.41 | 8 (1) | N/A | 776 B | 100% | PASS |
| POS | Add product to cart + recalculate | 20 | 19.87 | NOT MEASURED | 16.32 | 24.57 | 15.05 | 1.38 | 13 (4) | N/A | 5,239 B | 100% | PASS |
| POS | Update cart item quantity | 20 | 15.04 | NOT MEASURED | 15.59 | 17.25 | 14.31 | 1.33 | 12 (3) | N/A | 5,243 B | 100% | PASS |
| POS | Remove item from cart | 10 | 22.03 | NOT MEASURED | 18.82 | 66.68 | 17.27 | 1.60 | 12 (4) | N/A | 2,800 B | 100% | PASS |
| POS | Recalculate cart totals | 30 | 17.48 | NOT MEASURED | 17.53 | 25.54 | 16.15 | 1.38 | 11 (3) | N/A | 5,351 B | 100% | PASS |
| POS | Validate cart stock availability *(10 item)* | 30 | 38.31 | NOT MEASURED | 27.91 | 38.70 | 26.49 | 1.36 | **36 (28)** | N/A | 6,645 B | 100% | **WARNING (N+1)** |
| POS | Prepare checkout (re-validate price & FEFO) | 15 | 23.37 | NOT MEASURED | 20.03 | 38.75 | 18.62 | 1.81 | 18 (8) | N/A | 3,618 B | 100% | WARNING *(dup SQL)* |
| POS | Confirm checkout (create official order) | 15 | 22.98 | NOT MEASURED | 19.46 | 21.91 | 18.51 | 1.59 | **20 (10)** | N/A | 1,876 B | 100% | WARNING *(dup SQL)* |
| POS | List recent sales (`limit=8`) | 50 | 17.15 | NOT MEASURED | 12.53 | 15.61 | 12.04 | 0.48 | 6 (0) | N/A | 14,188 B | 100% | PASS |
| POS | Sale detail load | 50 | 10.81 | NOT MEASURED | 9.76 | 12.12 | 9.58 | 0.19 | 5 (0) | N/A | 1,770 B | 100% | PASS |
| POS | Final receipt retrieval | 50 | 14.96 | NOT MEASURED | 11.63 | 14.20 | 11.37 | 0.30 | 7 (0) | N/A | 1,138 B | 100% | PASS |

### 3.9. Midtrans Dynamic QRIS & Webhooks (6 skenario + 1 eksternal `NOT MEASURED`)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Midtrans QRIS | Create Dynamic QRIS *(internal, mock gateway)* | 14 | 61.82 | NOT MEASURED | 26.81 | 51.64 | 24.83 | 2.40 | **33 (12)** | NOT MEASURED | 2,302 B | 100% | WARNING *(33 SQL)* |
| Midtrans QRIS | Get payment by sale ID | 40 | 13.70 | NOT MEASURED | 11.57 | 15.40 | 11.25 | 0.36 | 8 (0) | N/A | 2,302 B | 100% | PASS |
| Midtrans QRIS | Get QRIS display payload | 40 | 18.83 | NOT MEASURED | 11.67 | 13.19 | 11.27 | 0.36 | 10 (1) | N/A | 752 B | 100% | PASS |
| Midtrans QRIS | Webhook settlement (SHA-512 + `paid` + FEFO 2-item) | 12 | 37.73 | NOT MEASURED | **24.86** | **45.82** | 21.82 | 3.00 | **30 (8)** | N/A *(inbound)* | 205 B | 100% | PASS *(internal)* |
| Midtrans QRIS | Duplicate webhook idempotent replay | 25 | 9.26 | NOT MEASURED | **7.84** | **9.70** | 7.74 | 0.11 | **2 (0)** | N/A | 205 B | 100% | PASS |
| Midtrans QRIS | Status check *(internal, mock gateway)* | 15 | 15.14 | NOT MEASURED | 14.91 | 17.94 | 14.42 | 0.60 | 15 (6) | NOT MEASURED | 2,302 B | 100% | WARNING *(no live API)* |
| Midtrans QRIS | Live Midtrans Sandbox HTTPS charge/status RTT | 0 | — | NOT MEASURED | — | — | — | — | — | NOT MEASURED | — | — | **NOT MEASURED** |

### 3.10. Vision OCR & Document Processing (11 skenario + 4 variasi OpenCV + 1 eksternal `NOT MEASURED`)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Vision OCR | Upload printed receipt PNG (`local` storage) | 12 | 209.52 | NOT MEASURED | 55.50 | 62.94 | 53.62 | 2.09 | 11 (1) | N/A *(local disk)* | 1,321 B | 100% | PASS |
| Vision OCR | AI Guard fast-fail (`503`, `AI_INFERENCE_ENABLED=false`) | 15 | 58.71 | NOT MEASURED | 9.32 | 10.52 | 9.20 | 0.10 | 3 (0) | 0 ms (blocked) | 220 B | 100% | PASS |
| Vision OCR | Internal pipeline (`OpenCV`+parse+match+dup, **mock OCR**) | 10 | 305.54 | NOT MEASURED | **264.91** | **295.78** | 259.88 | 4.46 | **47 (23)** | NOT MEASURED | 17,828 B | 100% | **WARNING (47 SQL)** |
| Vision OCR | List OCR documents (`limit=20`) | 40 | 16.82 | NOT MEASURED | 16.66 | 28.19 | 16.06 | 0.58 | 5 (0) | N/A | 17,704 B | 100% | PASS |
| Vision OCR | Get structured extraction workspace | 40 | 21.83 | NOT MEASURED | 19.05 | 29.98 | 18.44 | 0.66 | 8 (0) | N/A | 14,013 B | 100% | PASS |
| Vision OCR | Get raw OCR text (audit modal) | 40 | 14.13 | NOT MEASURED | 12.91 | 19.21 | 12.58 | 0.31 | 5 (0) | N/A | 1,697 B | 100% | PASS |
| Vision OCR | Get revision history (audit modal) | 40 | 17.49 | NOT MEASURED | 16.57 | 20.63 | 16.02 | 0.54 | 8 (0) | N/A | 2,736 B | 100% | PASS |
| Vision OCR | Download receipt binary blob (`local` disk) | 30 | 17.14 | NOT MEASURED | 18.37 | 20.96 | 18.03 | 0.33 | 4 (0) | N/A | 14,198 B | 100% | PASS |
| Vision OCR | Human field correction (`PATCH /fields`) | 10 | 76.86 | NOT MEASURED | 58.78 | 99.45 | 54.96 | 3.40 | **43 (28)** | N/A | 20,189 B | 100% | **WARNING (N+1)** |
| Vision OCR | Approve verified OCR document | 6 | — | NOT MEASURED | 19.77 | 45.93 | 17.81 | 1.90 | 17 (4) | N/A | 17,499 B | 100% | WARNING *(n=6)* |
| Vision OCR | Post approved OCR to expense cashbook | 5 | — | NOT MEASURED | 14.42 | 19.08 | 13.10 | 1.46 | 12 (3) | N/A | 772 B | 100% | WARNING *(n=5)* |
| Vision OCR | Live PaddleOCR (`PP-OCRv4`) & handwritten receipts | 0 | — | NOT MEASURED | — | — | — | — | — | NOT MEASURED | — | — | **NOT MEASURED** |

*Micro-benchmark OpenCV preprocessing (`imdecode` + grayscale + Laplacian variance + Gaussian blur + adaptive threshold, `680×900` PNG, `n=15`):*
- `clean` (`14,170 B`, `lap_var=2,146.1`, `luma=244.9`): **P50 `16.53 ms`**, P95 `19.72 ms`
- `blurry` (`17,265 B`, `lap_var=0.5`, `luma=244.9`): **P50 `17.69 ms`**, P95 `19.98 ms`
- `dark` (`14,486 B`, `lap_var=962.7`, `luma=44.1`): **P50 `16.64 ms`**, P95 `17.33 ms`
- `bright` (`14,380 B`, `lap_var=728.2`, `luma=252.2`): **P50 `18.97 ms`**, P95 `20.83 ms`

### 3.11. Financial Reporting & Settlement (10 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Financial Reports | Sales summary aggregation (7 days) | 30 | 81.24 | NOT MEASURED | 72.08 | 171.80 | 69.60 | 2.48 | 17 (5) | N/A | **79,401 B** | 100% | WARNING *(payload/CPU)* |
| Financial Reports | Prepare & persist financial report | 10 | 102.84 | NOT MEASURED | 43.91 | 105.95 | 39.81 | 4.09 | **29 (7)** | N/A | 25,450 B | 100% | WARNING *(29 SQL)* |
| Financial Reports | List financial reports (`limit=20`) | 40 | 15.94 | NOT MEASURED | 14.08 | 16.61 | 13.32 | 0.69 | 5 (0) | N/A | **155,467 B** | 100% | **WARNING (152 KB)** |
| Financial Reports | Report detail load | 40 | 20.49 | NOT MEASURED | 19.33 | 26.54 | 18.76 | 0.63 | 8 (0) | N/A | **133,197 B** | 100% | WARNING *(130 KB)* |
| Financial Reports | Approve report (+ supplier settlements) | 5 | — | NOT MEASURED | 48.71 | 50.60 | 44.78 | 3.83 | **35 (22)** | N/A | 26,349 B | 100% | **WARNING (N+1)** |
| Financial Reports | Export report CSV (formula-safe) | 30 | 20.89 | NOT MEASURED | 21.70 | 44.53 | 19.91 | 1.89 | 11 (1) | N/A | 28,300 B | 100% | PASS |
| Financial Reports | Export report PDF 1.4 | 30 | 20.71 | NOT MEASURED | 24.10 | 28.44 | 22.09 | 1.93 | 11 (1) | N/A | 45,332 B | 100% | PASS |
| Financial Reports | List operational expenses (`limit=50`) | 40 | 17.11 | NOT MEASURED | 11.93 | 15.45 | 11.52 | 0.40 | 5 (0) | N/A | 30,314 B | 100% | PASS |
| Financial Reports | Create manual expense | 12 | 13.51 | NOT MEASURED | 13.07 | 15.07 | 11.86 | 1.25 | 8 (2) | N/A | 607 B | 100% | PASS |
| Financial Reports | List supplier settlements (`limit=50`) | 40 | 25.65 | NOT MEASURED | 18.12 | 25.02 | 17.27 | 0.89 | 7 (0) | N/A | **70,656 B** | 100% | WARNING *(payload)* |

### 3.12. Dashboard & Notifications (11 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Dashboard | Overview (`period=today`) | 100★ | 117.80 | NOT MEASURED | 71.01 | 99.42 | 66.75 | 4.45 | **30 (8)** | N/A | 35,936 B | 100% | **WARNING (30 SQL)** |
| Dashboard | Overview (`period=last_7_days`) | 40 | 86.87 | NOT MEASURED | 83.11 | **191.14** | 78.22 | 4.84 | **31 (9)** | N/A | **53,003 B** | 100% | **WARNING (31 SQL)** |
| Dashboard | Overview (`period=current_month`) | 40 | 80.86 | NOT MEASURED | 79.94 | **190.12** | 75.36 | 4.66 | **31 (9)** | N/A | **50,809 B** | 100% | **WARNING (31 SQL)** |
| Dashboard | Inventory summary (`limit=200`, via `/products`) | 50 | 15.27 | NOT MEASURED | 17.15 | 22.70 | 15.82 | 1.27 | 5 (1) | N/A | **69,790 B** | 100% | WARNING *(over-fetch)* |
| Dashboard | Expiry summary (`limit=6`) | 50 | 12.74 | NOT MEASURED | 12.26 | 16.33 | 11.74 | 0.54 | 7 (2) | N/A | 10,490 B | 100% | PASS |
| Dashboard | Payment summary (`period=today`) | 50 | 13.08 | NOT MEASURED | 11.61 | 15.30 | 11.20 | 0.40 | 6 (1) | N/A | 1,067 B | 100% | PASS |
| Dashboard | Consignment summary (`current_month`) | 40 | 69.38 | NOT MEASURED | 69.76 | **181.03** | 66.96 | 2.78 | **21 (6)** | N/A | 17,893 B | 100% | WARNING *(CPU/SQL)* |
| Notifications | List active notifications (`limit=5`) | 100★ | 26.13 | NOT MEASURED | 10.90 | 13.73 | 10.43 | 0.43 | 7 (1) | N/A | 5,067 B | 100% | PASS |
| Notifications | Unread count *(tiap ganti rute!)* | 100★ | 9.56 | NOT MEASURED | 8.95 | 12.23 | 8.72 | 0.24 | 5 (0) | N/A | 186 B | 100% | WARNING *(dup call)* |
| Notifications | Mark notification as read | 20 | 9.32 | NOT MEASURED | 9.52 | 12.51 | 9.30 | 0.24 | 6 (1) | N/A | 647 B | 100% | PASS |
| Notifications | Evaluate operational alerts engine | 10 | **242.44** | NOT MEASURED | 74.44 | 91.51 | 69.37 | 5.13 | **122 (113)** | N/A | 327 B | 100% | **FAIL (N+1: 122 SQL)** |

### 3.13. Audit, Idempotency & Settings (5 skenario)

| Feature | Scenario | `n` | Cold (ms) | Client E2E | API P50 (ms) | API P95 (ms) | Backend P50 | DB P50 (ms) | SQL (Dup) | External | Payload | Success | Status |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| Audit & Settings | List audit logs (`limit=30`) | 50 | 23.41 | NOT MEASURED | 11.53 | 15.65 | 11.08 | 0.47 | 6 (1) | N/A | 15,951 B | 100% | PASS |
| Audit & Settings | Filter audit logs by action (`sale.paid`) | 40 | 10.75 | NOT MEASURED | 10.23 | 12.00 | 9.89 | 0.36 | 6 (1) | N/A | 12,438 B | 100% | PASS |
| Audit & Settings | Store notification settings load | 40 | 14.15 | NOT MEASURED | 8.94 | 13.96 | 8.78 | 0.16 | 4 (1) | N/A | 410 B | 100% | PASS |
| Audit & Settings | Users list (owner) | 40 | 15.96 | NOT MEASURED | 9.06 | 12.07 | 8.79 | 0.29 | 5 (1) | N/A | 981 B | 100% | PASS |
| Audit & Settings | Idempotent cart replay protection | 25 | 9.44 | NOT MEASURED | 9.42 | 12.99 | 9.23 | 0.19 | 5 (0) | N/A | 773 B | 100% | PASS |

---

## 4. Uji Skalabilitas Data (`50` vs `250` vs `1,000` Batch)

`n=15` warm iterations per titik skala (database SQLite WAL terisolasi):

| Endpoint | `50` batch / `40` sales (P50 / P95 / DB / SQL) | `250` batch / `150` sales (P50 / P95 / DB / SQL) | `1,000` batch / `400` sales (P50 / P95 / DB / SQL) | Rasio 1,000 ÷ 50 (P50 / P95) |
| --- | --- | --- | --- | --- |
| `GET /dashboard/overview?period=today` | `37.93` / `49.70` / `2.26 ms` / `29` | `59.53` / `81.04` / `3.71 ms` / `29` | **`130.54` / `293.50`** / `7.44 ms` / `29` | **`3.44×` / `5.91×` (Linear CPU!)** |
| `GET /dashboard/inventory-summary?limit=200` | `13.99` / `16.92` / `0.59 ms` / `5` | `14.46` / `15.84` / `1.13 ms` / `5` | `19.60` / `21.95` / `2.19 ms` / `5` | `1.40×` / `1.30×` |
| `GET /inventory/batches?limit=50` | `11.80` / `15.70` / `0.42 ms` / `6` | `13.18` / `17.56` / `0.75 ms` / `6` | `11.86` / `14.70` / `1.09 ms` / `6` | `1.01×` / `0.94×` *(Terindeks)* |
| `POST /inventory/fefo/plan` | `9.45` / `11.42` / `0.23 ms` / `6` | `12.34` / `14.49` / `0.32 ms` / `6` | **`9.63` / `10.66`** / `0.24 ms` / `6` | **`1.02×` / `0.93×` ($O(\log N)$)** |
| `GET /products?search=bakpia` *(150 SKU konstan)* | `10.81` / `13.50` / `0.66 ms` / `6` | `10.98` / `12.73` / `0.65 ms` / `6` | `11.32` / `13.43` / `0.73 ms` / `6` | `1.05×` / `0.99×` |

---

## 5. Uji Konkurensi & Integritas Transaksi

| Skenario | Workers | Total Req | HTTP 200 | Error Rate | Wall Time (ms) | Throughput (req/s) | P50 (ms) | P95 (ms) | Max (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Mixed read workload (`overview`, `search`, `batches`, `unread`) | 1 | 8 | 8 | 0.0% | `211.12` | **`37.89`** | `12.93` | `66.30` | `69.18` |
| Mixed read workload | 4 | 32 | 32 | 0.0% | `999.12` | `32.03` | `37.39` | `430.84` | `454.17` |
| Mixed read workload | 8 | 64 | 64 | 0.0% | `2,672.59` | `23.95` | `73.78` | **`1,255.49`** | `1,329.12` |
| **Duplicate Webhook Race** *(order 2-item sama)* | **8** | **8** | **8** | **0.0%** | `113.39` | `70.55` | `101.90` | `107.33` | — |

- **Verifikasi Integritas Race Test:** Jumlah baris `stock_movements` untuk order 2-item tetap tepat **`2`** baris (nol *double deduction*).

---

## 6. Frontend Assets, Build Sizes & Perbandingan Light/Dark Mode

- **Production Build Phase 19/20 (`frontend/.next/`):**
  - **Shared First Load JS:** **`103 kB`** (tidak bertambah sejak Phase 15–19!).
  - **Total `.next/static` JS:** `61` file (`2,142.91 KB` raw total seluruh rute & chunk lazy).
  - **Lazy 3D Chunks (`/dashboard` & `/login` saja):** `bd904a5c` `384.05 KB` raw (**`100.20 KB` gzip**) + `b536a0f1` `359.84 KB` raw (**`85.88 KB` gzip**); model `cardboard-boxes.glb` `24.69 KB` raw (**`7.03 KB` gzip**).
  - **Single CSS Bundle:** `33d5903beac8349a.css` `91.31 KB` raw (**`16.00 KB` gzip**).
  - **Route First Load JS:** `/` `116 kB`, `/login` `134 kB`, `/dashboard` `150 kB`, `/pos` `159 kB`, `/ocr` `151 kB`, `/reports` `149 kB`, `/inventory` `149 kB`, `/consignment` `148 kB`, `/products` `147 kB`, `/settings` `146 kB`, `/supplier-portal` `144 kB`, `/suppliers` `142 kB`, `/platform` `140 kB`, `/forbidden` `122 kB`.
- **Light Mode vs Dark Mode:** Kedua tema diimplementasikan murni melalui CSS custom properties (`:root` vs `html[data-theme="dark"]`) di dalam **satu file CSS yang sama (`16.00 KB` gzip)**, tanpa JS theme re-render untuk warna dan tanpa unduhan aset tambahan. *Pengukuran frame-time live Chromium untuk toggle tema berstatus `NOT MEASURED` pada Phase 20.*
- **Referensi Historis Chromium Phase 15 *(pre-Phase 17/18/19, JANGAN disamakan dengan baseline Phase 20!)*:** `/login` `712 ms`, `/pos` `815 ms`, `/dashboard` `1,636 ms` (`7d: 2,427 ms`), `/products` `1,805 ms`, `/consignment` `549 ms`, `/ocr` `638 ms`, `/reports` `687 ms` (`docs/qa/performance-testing.md`).

---

## 7. Jawaban 13 Pertanyaan Analisis Akhir (§13)

1. **Fitur paling cepat?** `GET /health` (**`4.02 ms`** P50, `0 SQL`) dan `GET /ready` (**`4.70 ms`** P50, `1 SQL`). Untuk fitur bisnis terautentikasi: `GET /api/v1/auth/me` role supplier (**`7.55 ms`**), `POST /payments/webhooks/midtrans` duplicate replay (**`7.84 ms`**, `2 SQL`), dan `GET /suppliers/me` (**`7.96 ms`**).
2. **Fitur paling lambat?** Secara lokal (P50): `POST /ocr/documents/{id}/process` (**`264.91 ms`**, *mock OCR*) diikuti `POST /voice/process` (**`168.01 ms`**, *mock ASR*) dan `POST /auth/login` (**`89.66 ms`**, Argon2id). Secara proyeksi WAN Supabase Tokyo: **`POST /notifications/evaluate`** (**`122 SQL` → ~`10.97 dtk` P50**!).
3. **Fitur dengan P95 tertinggi?** Secara lokal: `POST /ocr/documents/{id}/process` (**`295.78 ms`**, `n=10`), `POST /voice/process` (**`195.89 ms`**, `n=25`), `GET /dashboard/overview?period=last_7_days` (**`191.14 ms`**, `n=40`), `GET /dashboard/overview?period=current_month` (**`190.12 ms`**, `n=40`), `GET /dashboard/consignment-summary` (**`181.03 ms`**, `n=40`), `GET /financial/sales-summary` (**`171.80 ms`**, `n=30`). Pada skala `1,000` batch: `GET /dashboard/overview` mencapai **`293.50 ms` P95**.
4. **Fitur paling sering timeout?** **`0` timeout** pada seluruh `3,737` observasi lokal (`100%` sukses). Namun pada environment Supabase Tokyo saat ini, `POST /notifications/evaluate` (`122 SQL`) dan `POST /ocr/documents/{id}/process` (`47 SQL` + live OCR) memiliki risiko timeout tertinggi.
5. **Sumber utama latency?** Di **lokal**: **Backend CPU Python** (`94–99%` durasi pada `dashboard/overview`, `voice/process`, `ocr/process`, `login` Argon2id). Di **cloud (`backend/.env` saat ini)**: **Cross-region WAN DB RTT (`87.69 ms` P50 ke Tokyo) + `pool_pre_ping` (`+270.38 ms`) yang diamplifikasi oleh jumlah query SQL (`30–122 SQL`)**.
6. **Ada API request duplikat?** **Ya (terbukti di kode frontend):** `ProductsFeature.tsx` memanggil ulang `dashboard/inventory-summary?limit=200` (`69.8 KB`) pada setiap search/filter/sort/page; `AppShell.tsx` memanggil `notifications/unread-count` di setiap perpindahan rute (duplikat dengan `listNotifications` di `/dashboard`).
7. **Ada database query tidak efisien?** **Ya (terbukti oleh `SQLProfiler` & `EXPLAIN`):** N+1 query di `notifications/evaluate` (`122 SQL`, `113` dup), `pos/validate-stock` (`36 SQL`, `28` dup, `×11 SELECT stores`), `ocr/fields` (`43 SQL`, `28` dup), `ocr/process` (`47 SQL`, `23` dup), `reports/approve` (`35 SQL`, `22` dup), `payments/qris` (`33 SQL`, `12` dup), `dashboard/overview` (`31 SQL`, `9` dup), plus 3–5 lookup auth terpisah di `get_current_auth_context`, dan belum adanya `pg_trgm` serta indeks komposit unread `notifications`.
8. **Ada bottleneck saat data meningkat?** **Ya pada `dashboard/overview`** (`37.93 → 130.54 ms` P50, `49.70 → 293.50 ms` P95 untuk `50 → 1,000` batch / `40 → 400` sales). **Tidak pada `inventory/fefo/plan`** (`9.45 → 9.63 ms`) dan `inventory/batches` (`11.80 → 11.86 ms`) karena composite index FEFO bekerja optimal.
9. **Perbedaan performa Light vs Dark Mode?** Secara arsitektur & aset **tidak ada perbedaan** (1 file CSS `16.00 KB` gzip, murni CSS variables). Pengukuran runtime browser live berstatus `NOT MEASURED`.
10. **Apakah animasi/motion menyebabkan interaction delay?** Berdasarkan audit kode Phase 19–20, animasi hanya memakai properti GPU (`transform`/`opacity`), `will-change` idle sudah dihapus, WebGL 3D berhenti saat tab hidden/off-screen, dan navbar kapsul sudah dioptimalkan ke GPU `transform` + hysteresis (memperbaiki jank `max-width`/`height`). Namun `INP` & FPS live Chromium berstatus `NOT MEASURED`.
11. **Apakah target performa PRD telah terpenuhi?** **Belum dapat dinyatakan terpenuhi penuh (terpenuhi sebagian pada layer internal lokal):** komponen live `Whisper`, `PaddleOCR`, dan live `Chromium` berstatus `NOT MEASURED`; proyeksi WAN Supabase Tokyo menunjukkan `/dashboard/overview` berisiko melampaui `3 detik`.
12. **Fitur mana yang harus dioptimasi dahulu?** Urutan: (1) Co-location region DB + `pool_pre_ping` (**P0-1**), (2) Auth 1-query `JOIN` (**P0-3**), (3) N+1 POS `validate-stock` / `confirm` / `payments/qris` (**P0-2**), (4) N+1 `notifications/evaluate` (**P1-1**), (5) `dashboard/overview` SQL aggregation (**P1-2**).
13. **Perbaikan dampak terbesar dengan risiko terendah?**
    - Mengaktifkan `GZipMiddleware` di FastAPI (`main.py`) (**P1-3**).
    - Menggabungkan 3 `db.get()` auth menjadi 1 `JOIN` + cache `Store` per-session (**P0-3**).
    - Menghapus `setTimeout(200)` mount awal & memisahkan fetch `inventory-summary` di `ProductsFeature.tsx` / `SuppliersFeature.tsx` (**P1-4**).
    - Co-locate region DB ke Singapore/Jakarta (**P0-1**).
