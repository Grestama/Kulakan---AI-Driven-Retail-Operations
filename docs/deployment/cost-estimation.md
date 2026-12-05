# Infrastructure Cost Estimation & Risk Analysis — Kulakan Phase 16

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** STEP 12.2 — Cost Audit.

> [!IMPORTANT]
> **Kejujuran Biaya:** Host pengembangan saat ini tidak terhubung ke akun billing cloud mana pun. Sesuai aturan Phase 16, **tidak ada angka harga bulanan yang dikarang** — seluruh item harga spesifik paket provider ditandai **`Pending Cost Verification`** sampai tim memilih akun dan paket resmi di portal masing-masing vendor.

---

## 1. Matriks Evaluasi Potensi Biaya Infrastruktur

| Service | Komponen Kulakan & Pola Pemakaian | Model Harga (Pricing Model) | Risiko Biaya & Kontrol Mitigasi | Status Verifikasi Harga |
| :--- | :--- | :--- | :--- | :--- |
| **Frontend Hosting** (Kandidat: Vercel) | Next.js 15 App Router (`frontend/`), bandwidth aset statis, server-side rewrite `/api/v1/*` | Tier gratis (Hobby/non-komersial) vs Pro per seat + bandwidth/invocation | **Rendah** pada pilot 1–3 toko; hindari pemindahan backend berat ke serverless function | **Pending Cost Verification** |
| **Backend Hosting** (Kandidat: Render / Railway / Fly.io / Cloud Run) | Container FastAPI + Uvicorn (1–2 worker, OpenCV headless, `backend/Dockerfile`) + 1 cron job harian (`run_alert_checks`) | Per instance RAM/CPU bulanan (always-on) atau pay-per-use container | **Sedang** — disarankan paket starter always-on selama jam operasional toko agar tidak mengalami cold start saat kasir bertransaksi | **Pending Cost Verification** |
| **Database** (Supabase PostgreSQL) | 34 tabel aplikasi + `alembic_version`, query operasional, koneksi pooler, automated daily backup / PITR | Tier Free (tanpa auto-backup & bisa pause bila idle) vs Pro bulanan + storage/egress | **Sedang** — untuk pilot nyata bersama mitra sangat disarankan paket berbayar yang tidak auto-pause dan menyediakan backup otomatis | **Pending Cost Verification** |
| **Object Storage** (S3-Compatible: Supabase Storage / Cloudflare R2 / AWS S3) | Foto nota fisik OCR privat (`<= 10 MB/nota`, kebijakan retensi `PILOT_90D`/`PROD_365D`); audio mentah **tidak disimpan** (`VOICE_RETAIN_RAW_AUDIO=false`) | Per GB storage + operasi PUT/GET (+ egress tergantung provider) | **Rendah** — penyimpanan audio mentah dimatikan secara default; ukuran gambar nota dibatasi dan diproteksi rate limit | **Pending Cost Verification** |
| **Custom Domain & DNS** | Domain `app.<domain>` dan `api.<domain>` + SSL otomatis hosting | Registrasi tahunan per domain | **Rendah** — tahap staging/pilot awal dapat memakai domain bawaan provider (`*.vercel.app` / `*.onrender.com`) | **Pending Cost Verification** |
| **Monitoring & Logging** | Structured JSON logs ke stdout platform + uptime HTTP probe (`/health`, `/ready`) | Termasuk dalam log retention bawaan platform / uptime monitor tier gratis | **Rendah** — tidak mengaktifkan layanan APM berbayar baru di Phase 16 | **Pending Cost Verification** |
| **Payment Gateway** (Midtrans Dynamic QRIS) | Transaksi QRIS pelanggan melalui Midtrans Core API v2 | Biaya transaksi MDR per transaksi lunas (Sandbox gratis untuk pengujian) | **Terkontrol (Proporsional Omzet)** — tahap staging/pilot simulasi menggunakan **Sandbox (biaya 0)** | **Pending Cost Verification** |
| **AI Providers** (Whisper ASR, PaddleOCR HTTP, opsional LLM NLU) | Transkripsi suara kasir & ekstraksi teks nota fisik **hanya saat dipicu manual** | Per menit audio / per request / per token (atau biaya server jika self-hosted) | **Terkontrol Ketat:** `AI_INFERENCE_ENABLED=false` default, `NLU_PROVIDER=rule_based` default (0 token LLM), rate limit `30 req/menit`, timeout ketat, 0 background/CI AI execution | **Controlled — Pending Provider Plan Selection** |

---

## 2. Rekomendasi Pengendalian Biaya Selama Pilot

1. Pertahankan `AI_INFERENCE_ENABLED=false` sampai skenario non-AI (login, katalog, konsinyasi QR, inventori FEFO, POS manual, QRIS Sandbox, laporan keuangan) lulus uji staging.
2. Pertahankan `NLU_PROVIDER=rule_based` untuk ekstraksi pesanan Bahasa Indonesia (teruji `100%` entity & quantity extraction di Phase 15 tanpa biaya token LLM).
3. Pertahankan `VOICE_RETAIN_RAW_AUDIO=false` agar tidak ada biaya penyimpanan audio tak terbatas.
4. Aktifkan billing alert / spending cap pada akun provider AI (Whisper/OCR) sebelum menyalakan `AI_INFERENCE_ENABLED=true` untuk pilot.
