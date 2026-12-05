# Performance Testing Report — Kulakan (Phase 15 — STEP 7.1–7.3)

**Dokumen:** Laporan Pengujian Performa Frontend, Backend, Database & Konkurensi  
**Referensi:** PRD Section 11.1 & Section 20.2  
**Tanggal:** 2026-12-05  

---

## 1. Kondisi Lingkungan Pengujian Performa

- **Perangkat & OS:** Windows lokal, Python `3.13.5`, Node.js `v24.15.0`, Next.js `15.5.29` (Production Build `next start`), FastAPI/Uvicorn, Chromium Browser (`1440×900`).
- **Skala Dataset Benchmark Backend:** 50 produk aktif + 50 alias, 10 pemasok + 10 perjanjian & nota konsinyasi, 50 batch inventori (termasuk near-expiry & stok rendah), 40 transaksi penjualan lunas hari ini, 15 catatan pengeluaran operasional, pada database SQLite file-backed terisolasi (`scratch/phase15_perf.db` — nol beban ke infrastruktur produksi).

---

## 2. Evaluasi Target Performa PRD (Section 11.1)

| Operasi (PRD) | Target Awal PRD | Hasil Terukur Phase 15 | Pemisahan Latensi | Status |
|---|---|---|---|---|
| **Pemuatan Halaman Utama** | Maksimal `3.000 ms` (3 dtk) | `/login`: **`712 ms`** (`DCL 532 ms`), `/dashboard`: **`1.636 ms`**, `/pos`: **`815 ms`**, seluruh 10 rute: **`549–2.427 ms`** | Render Next.js produksi + API lokal `14–58 ms` | **Pass (Local Production Build)** |
| **Pemrosesan Suara Singkat** | Maksimal `5.000 ms` (5 dtk) | Pipeline lokal (validasi WAV + NLU + DB matcher): avg **`18.94 ms`**, p95 **`19.56 ms`** (`1.18 ms` DB, 5 SQL) | *Tidak mencakup latensi jaringan/GPU Whisper live* | **Preliminary Pass (Local)** / **Blocked (Live Whisper)** |
| **Pemrosesan Nota Sederhana** | Maksimal `10.000 ms` (10 dtk) | Pipeline lokal (OpenCV `35–43 ms` + strukturasi + matching + DB): avg **`125.05 ms`**, p95 **`159.38 ms`** (`7.73 ms` DB, 30 SQL) | *Tidak mencakup latensi jaringan/inferensi PaddleOCR live* | **Preliminary Pass (Local)** / **Blocked (Live OCR)** |
| **Pembaruan Status Transaksi** | Segera setelah notifikasi pembayaran valid diterima | **`65.13 ms`** (`7.64 ms` DB, 24 SQL — verifikasi SHA-512 + simpan event + status `paid` + FEFO deduction atomik) | Langsung dalam satu transaksi ACID saat webhook tiba | **Pass** |

---

## 3. Pengukuran Frontend Performance & Bundle Size

| Rute Aplikasi | Production First Load JS | Waktu Muat Terukur di Chromium | Console Errors | Page Errors |
|---|---:|---:|---:|---:|
| `/login` | `126 kB` | `712 ms` (`DCL 532 ms`) | `0` | `0` |
| `/pos` | `144 kB` | `815 ms` | `0` | `0` |
| `/products` | `134 kB` | `1.805 ms` | `0` | `0` |
| `/consignment` | `135 kB` | `549 ms` | `0` | `0` |
| `/ocr` | `136 kB` | `638 ms` | `0` | `0` |
| `/dashboard` (Hari Ini / 7 Hari) | `134 kB` | `1.636 ms` / `2.427 ms` | `0` | `0` |
| `/reports` | `135 kB` | `687 ms` | `0` | `0` |
| `/settings` | `133 kB` | `923 ms` | `0` | `0` |
| `/supplier-portal` | `131 kB` | `1.331 ms` | `0` | `0` |
| `/platform` | `126 kB` | `814 ms` | `0` | `0` |

- **Shared First Load JS:** `103 kB` (sangat ringan untuk perangkat kasir tablet/smartphone).
- **Kualitas Komponen Berat:** Pengunggahan audio WAV (`order_suara_qa.wav`) dan gambar PNG (`nota_kemasan_qa.png`), serta perenderan tabel produk, batch inventori, dan log audit berjalan tanpa *freeze* UI maupun error konsol.

---

## 4. Benchmark API Backend & Query Database (SQLAlchemy Profiler)

| Endpoint Backend | Runs | Avg (ms) | p50 (ms) | p95 (ms) | Max (ms) | Avg DB (ms) | Median SQL Queries |
|---|---:|---:|---:|---:|---:|---:|---:|
| `GET /api/v1/dashboard/overview?period=today` | 12 | `58.49` | `55.28` | `81.48` | `81.48` | `8.55` | `31` |
| `GET /api/v1/notifications` | 12 | `14.27` | `14.38` | `16.00` | `16.00` | `1.58` | `7` |
| `GET /api/v1/products?search=bakpia` | 12 | `17.18` | `17.06` | `19.66` | `19.66` | `1.44` | `6` |
| `GET /api/v1/inventory/batches?limit=50` | 12 | `16.27` | `16.58` | `17.63` | `17.63` | `1.37` | `6` |
| `GET /api/v1/financial/settlements` | 12 | `17.54` | `17.07` | `21.75` | `21.75` | `1.77` | `7` |
| `POST /api/v1/voice/process` (mock ASR) | 8 | `18.94` | `19.15` | `19.56` | `19.56` | `1.18` | `5` |
| `POST /api/v1/ocr/documents/{id}/process` (OpenCV + mock OCR) | 5 | `125.05` | `118.62` | `159.38` | `159.38` | `7.73` | `30` |
| `POST /api/v1/payments/webhooks/midtrans` | 1 | `65.13` | `65.13` | `65.13` | `65.13` | `7.64` | `24` |

### Pengamatan Bottleneck Awal (Rekomendasi Optimasi Phase 16)
- `GET /api/v1/dashboard/overview` mengeksekusi `31` query SQL (`8.55 ms` pada SQLite lokal). Pada PostgreSQL cloud (Supabase) dengan RTT jaringan `10–30 ms` per query, 31 round-trip serial berpotensi menambah `300–900 ms`. Disarankan pada Phase 16 untuk mengonsolidasikan sebagian agregasi atau mengaktifkan *connection pooling* + caching singkat pada periode historis.

---

## 5. Pengujian Konkurensi (*Concurrent Requests*)

| Skenario Konkurensi | Konfigurasi | Hasil Aktual | Status |
|---|---|---|---|
| **32 Permintaan Baca Paralel** (`dashboard`, `products`, `inventory`, `notifications`) | 8 thread paralel | `32/32` HTTP 200 (`100%` sukses), wall time `1.242.18 ms`, avg `290.35 ms`, p95 `1.000.41 ms`, max `1.056.56 ms` | **Pass** |
| **8 Webhook Duplikat Paralel** (transaksi sama) | 8 thread paralel | `8/8` HTTP 200, `8/8` terdeduplikasi (`duplicate=true`), jumlah baris `StockMovement` untuk transaksi tersebut tetap tepat **`1`** | **Pass** |
