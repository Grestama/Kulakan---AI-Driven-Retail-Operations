# Infrastructure Overview & Audit Report — Kulakan Phase 16

**Versi Dokumen:** 1.0  
**Tanggal Audit:** 2026-12-05  
**Cakupan:** STEP 1 — Full Infrastructure & Deployment Audit (berdasarkan inspeksi langsung repositori aktual pasca Phase 1–15).

---

## 1. Pemetaan Infrastruktur Aktual

Kulakan mempertahankan arsitektur **frontend dan backend terpisah** dengan backend berbentuk **modular monolith** sesuai PRD Section 14.3 dan hasil implementasi Phase 1–15:

| Component | Current Technology (Actual Repo) | Deployment Requirement | Status Phase 16 |
| :--- | :--- | :--- | :--- |
| **Frontend** | Next.js `15.3.0` (App Router) + React `19` + TypeScript `5.8` + Tailwind CSS `4` (`frontend/`) | Vercel (kandidat utama, `frontend/vercel.json`, region `sin1`) atau Docker standalone (`frontend/Dockerfile`) | **Config & Build Verified Locally**; Cloud Deploy **Pending External Account** |
| **Backend** | Python `3.11+` (teruji pada `3.13.5`) + FastAPI + Uvicorn + SQLAlchemy `2.x` + Alembic (`backend/`) | Container / PaaS hosting khusus Python ASGI (`backend/Dockerfile`, `infra/deployment/render.yaml`, region Singapore) — *tidak* dipindahkan ke Vercel Serverless | **Config & Tests Verified Locally**; Cloud Deploy **Pending External Account** |
| **Database** | Supabase PostgreSQL via `psycopg[binary]` (`34` tabel aplikasi + `alembic_version`, 10 migrasi Alembic `20261204_0001`→`20261205_0010`) | Dedicated Staging & Production Supabase PostgreSQL (SSL wajib, RLS baseline `infra/deployment/supabase-rls-baseline.sql`, backup rutin) | **Schema & Offline DDL Verified**; Live Supabase Connection **Pending Credentials** |
| **Object Storage** | Private `S3CompatibleObjectStorage` (`app/integrations/object_storage/s3.py`) + `LocalPrivateObjectStorage` (dev/test only) | Private S3-compatible bucket (Supabase Storage S3, Cloudflare R2, atau AWS S3 `ap-southeast-1`) — `STORAGE_PROVIDER=local` otomatis diblokir di `production` | **Adapter & Guardrails Verified**; Live Bucket **Pending Credentials** |
| **Payment Gateway** | Midtrans Core API v2 Dynamic QRIS (`app/integrations/midtrans/`) dengan pemisahan Server Key vs Signature Secret Key | Midtrans **Sandbox** untuk staging/pilot awal; Production hanya setelah merchant approval & otorisasi Go-Live | **Sandbox Adapter & Webhook Security Verified**; Live Midtrans Sandbox **Pending Credentials** |
| **AI Providers (Voice & OCR)** | Whisper-compatible HTTP ASR (`app/integrations/speech_provider/`), Rule-based Indonesian NLU default + opsional LLM (`app/ai/nlu/`), OpenCV preprocessing + PaddleOCR HTTP / Tesseract (`app/integrations/ocr_provider/`) | **Manual Activation Only (`AI_INFERENCE_ENABLED=false` default)**; tidak ada auto-download model maupun eksekusi AI saat startup/CI/deployment | **Manual Guard Active & Verified (0 auto calls)**; Live Provider Keys **Pending Operator Activation** |
| **Scheduled Tasks** | CLI multi-worker-safe `python -m scripts.run_alert_checks` (expiry, critical stock, reconciliation alerts — **non-AI**) | External cron / Render Cron Job / Cloud Scheduler (`07:00 WIB` harian) | **Manifest Ready** (`infra/deployment/render.yaml`) |
| **Monitoring & Logging** | Structured JSON logging ke `stdout` + `SecretRedactionFilter` + `X-Request-ID` + `/health`, `/ready`, `/api/v1/health/live`, `/api/v1/health/ready` | Platform log aggregator + HTTP uptime probe (`infra/monitoring/health-probe.ps1`) tanpa memanggil AI | **Endpoints & Probe Script Verified**; External Alert Channel **Pending Cloud Setup** |

---

## 2. Hasil Audit Repositori (Pra- vs Pasca-Phase 16)

### 2.1. Kekuatan yang Sudah Ada dari Phase 1–15
- Pemisahan `frontend/` dan `backend/` bersih tanpa kebocoran secret (`frontend/src/lib/config/env.ts` hanya membaca `NEXT_PUBLIC_*`).
- `backend/app/core/config/settings.py` sudah memiliki guardrail lingkungan (`DEBUG=false`, larangan wildcard CORS, minimum entropi `SECRET_KEY`, larangan `mock` provider dan `local` storage di `production`, paksa `REFRESH_COOKIE_SECURE=true` di `staging`/`production`).
- Autentikasi backend tunggal (Argon2id + JWT `HS256` + HttpOnly refresh cookie + rotasi + double-submit CSRF) dan 5 peran RBAC ketat.
- Provisioning akun awal aman melalui CLI interaktif `backend/scripts/provision_initial_accounts.py` (tanpa password statis).
- Skema database stabil pada 10 migrasi Alembic berurutan (`20261205_0010 (head)`), menghasilkan `1.536` baris DDL PostgreSQL yang bersih.

### 2.2. Celah Deployment yang Diidentifikasi & Ditutup pada Phase 16
1. **AI Execution Guard (`AI_INFERENCE_ENABLED=false` default):** Sebelumnya belum ada master switch default-off untuk mencegah eksekusi AI otomatis atau biaya tak terkendali. Kini ditambahkan `AI_INFERENCE_ENABLED=false` di `Settings`, ditegakkan di Voice AI, OCR Processing, dan LLM NLU (mengembalikan `HTTP 503 AI_INFERENCE_DISABLED` tanpa memanggil provider).
2. **Container & Hosting Manifests:** `infra/` sebelumnya hanya berisi `.gitkeep`. Kini dilengkapi `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/vercel.json`, `infra/local/docker-compose.yml`, `infra/deployment/render.yaml`, template env staging/production, skrip backup/restore PostgreSQL, baseline SQL RLS Supabase, dan skrip probe kesehatan.
3. **CI/CD Pipeline Non-AI:** `.github/workflows/ci.yml` kini ditambahkan untuk validasi lint, format, Alembic head/SQL, unit/integration non-AI, typecheck, ESLint, Vitest, dan Next.js production build dengan `AI_INFERENCE_ENABLED=false`.
4. **Root Health Aliases & Security Headers Hardening:** Ditambahkan alias `/health` & `/ready` di root FastAPI, header HSTS + `Permissions-Policy` + `Cache-Control: no-store` pada `/api/v1/auth/*`, security headers pada `frontend/next.config.ts`, serta rate limit tambahan untuk payment API dan evaluasi notifikasi.
5. **Pemisahan Seed Development vs Production:** Ditambahkan `backend/scripts/seed_dev_data.py` yang menolak keras berjalan di luar `APP_ENV=development`.

---

## 3. Ketergantungan Eksternal & Rekomendasi Hosting

- **Frontend Hosting (Rekomendasi: Vercel, region `sin1` Singapore):** Cocok untuk Next.js 15 App Router, mendukung HTTPS otomatis, preview deployment per PR, dan `INTERNAL_API_ORIGIN` rewrite sehingga cookie refresh tetap *first-party*.
- **Backend Hosting (Rekomendasi: Render / Railway / Fly.io / Cloud Run container di region Singapore):** Menjalankan `backend/Dockerfile` dengan Uvicorn multi-worker stateful-friendly, dukungan OpenCV headless, timeout request yang dapat dikontrol untuk upload gambar/audio, dan latensi rendah ke Supabase Singapore (`ap-southeast-1`).
- **Database & Storage (Supabase PostgreSQL + S3-compatible private bucket di `ap-southeast-1`):** Meminimalkan RTT antara backend dan database (penting karena `/api/v1/dashboard/overview` saat ini menjalankan `31` query SQL per panggilan — kandidat optimasi pasca-pilot).
- **Status Kredensial Host Saat Ini:** Host lokal tidak menyimpan kredensial cloud/merchant live maupun Docker/PostgreSQL client CLI; seluruh deployment cloud dan integrasi eksternal ditandai transparan sebagai **Pending External Credentials / Authorization**.
