# Deployment Validation & Non-AI Smoke Test Report — Kulakan Phase 16

**Versi Dokumen:** 1.0  
**Tanggal Pengujian:** 2026-12-05  
**Acuan:** STEP 10 (Deployment Validation & Smoke Test) & STEP 12 (Final Security, Cost & Release Audit).  
**Mode Eksekusi AI:** **`AI_INFERENCE_ENABLED=false`** (ZERO real AI inference, ZERO model downloads, ZERO AI tokens consumed).

---

## 1. Ringkasan Hasil Validasi Otomatis & Lokal (Verified)

| Komponen / Pemeriksaan | Perintah / Target Uji | Hasil Aktual Terukur | Status |
| :--- | :--- | :--- | :--- |
| **Backend Lint (`ruff check .`)** | `backend/` (`313` berkas) | `All checks passed!` (`0 errors`) | **PASS** |
| **Backend Format (`ruff format --check .`)** | `backend/` | `313 files already formatted` | **PASS** |
| **Alembic Single Head** | `alembic heads` | `20261205_0010 (head)` | **PASS** |
| **PostgreSQL Offline Migration DDL** | `alembic upgrade head --sql` | `1.536` baris DDL bersih (`10` revisi, `34` tabel app + `alembic_version`) | **PASS** |
| **Backend Non-AI Full Test Suite** | `AI_INFERENCE_ENABLED=false pytest -q` | **`188 passed, 1 skipped, 0 failed`** (`127,07s`) *(1 skipped: test khusus PostgreSQL live)* | **PASS** |
| **Phase 16 AI Guard & Security Suite** | `test_phase16_deployment_and_ai_guard.py` | `3/3 passed`: AI default-off (`503 AI_INFERENCE_DISABLED`, spy `call_count=0`), HSTS/headers/`no-store`, rate limit `429` payment & notification, dev-seed isolation (`rc=2`), backup/restore drill | **PASS** |
| **Frontend Typecheck** | `npm run typecheck` (`tsc --noEmit`) | `0 errors` | **PASS** |
| **Frontend Lint** | `npm run lint` (`eslint .`) | `0 errors, 0 warnings` | **PASS** |
| **Frontend Unit & UI Test Suite** | `npm test` (`vitest run`) | **`7 files / 31 passed, 0 failed`** (termasuk `phase16-deployment-guard.test.tsx`: 0 AI call saat mount & fallback manual saat `503`) | **PASS** |
| **Frontend Production Build** | `npm run build` (`next build`) | **`17/17 routes` sukses (`6,0s`)**, Shared First Load JS `103 kB`, rute `113–144 kB` | **PASS** |

---

## 2. Live Local Production-Mode Smoke Test (`infra/monitoring/health-probe.ps1`)

Dijalankan secara langsung terhadap **FastAPI Uvicorn mode produksi (tanpa `--reload`, `APP_ENV=staging`, `AI_INFERENCE_ENABLED=false`)** di `http://127.0.0.1:8000` (berbasis DB terisolasi yang dimigrasi dari kosong via `alembic upgrade head`) dan **Next.js Production Server (`next start`)** di `http://127.0.0.1:3000`:

| Probe | Target | Hasil Aktual | Latensi |
| :--- | :--- | :--- | :---: |
| Backend Root | `GET /` | `HTTP 200` | `19 ms` |
| Backend Liveness Alias | `GET /health` | `HTTP 200` (`status: "alive"`) | `14 ms` |
| Backend API Liveness | `GET /api/v1/health/live` | `HTTP 200` (`nosniff`, `DENY`, `X-Request-ID`) | `16 ms` |
| Backend Readiness Alias | `GET /ready` | `HTTP 200` (`status: "ready"`, `database: "up"`) | `20 ms` |
| Backend API Readiness | `GET /api/v1/health/ready` | `HTTP 200` (`latency_ms: 0.29`, `environment: "staging"`) | `14 ms` |
| CORS Origin Allowlist | `GET /api/v1/health/live` (`Origin: http://127.0.0.1:3000`) | `HTTP 200` (`Access-Control-Allow-Origin` cocok) | `15 ms` |
| Frontend Login Page | `GET /login` | `HTTP 200` | `21 ms` |
| Startup Log AI Guard | `stdout` JSON log | `"Starting Kulakan backend"` mencatat `"ai_inference_enabled": false` | — |

Kedua proses server sementara dihentikan bersih setelah probe selesai (`HEALTH_PROBE_EXIT=0`).

---

## 3. Status Cloud Staging & Integrasi Eksternal (Transparan — Tidak Dikarang)

| Item Cloud / Eksternal | Status Aktual | Alasan & Prasyarat Eksekusi |
| :--- | :--- | :--- |
| **Cloud Staging URL (Vercel + Render/Container)** | **Pending External Hosting Account** | Host lokal tidak terhubung ke akun cloud maupun kredensial deployment. Manifest siap di `frontend/vercel.json`, `frontend/Dockerfile`, `backend/Dockerfile`, dan `infra/deployment/render.yaml`. |
| **Supabase PostgreSQL Live & RLS Apply** | **Pending Live Credentials** | Membutuhkan DSN Supabase staging; migrasi `alembic upgrade head`, skrip `supabase-rls-baseline.sql`, dan uji `pg_dump`/`pg_restore` siap dijalankan operator. |
| **Private S3-Compatible Bucket Live** | **Pending Live Credentials** | Membutuhkan endpoint & kunci bucket privat `ap-southeast-1`. |
| **Midtrans Sandbox Live Webhook Reachability** | **Pending Sandbox Keys & Public HTTPS URL** | Membutuhkan `MIDTRANS_SERVER_KEY` & `MIDTRANS_SIGNATURE_SECRET_KEY` Sandbox serta URL HTTPS publik staging. |
| **Real AI Inference (Whisper / PaddleOCR)** | **Intentionally Disabled (`AI_INFERENCE_ENABLED=false`)** | Sesuai kebijakan kontrol biaya Phase 16; hanya diaktifkan manual oleh operator setelah kuota & budget disetujui. |
| **Real-User UMKM Field Pilot** | **Pending Store Partner Onboarding** | Belum ada toko mitra nyata yang menjalankan operasional; paket lengkap SOP, onboarding, checklist, dan template KPI telah siap di `docs/pilot/`. |

---

## 4. Final Release Gate Assessment (STEP 12.3)

- **Keputusan Resmi:** **`Ready with limitations`**
- **Ringkasan Release Gate:**
  - `0` critical deployment blockers pada kode, skema database, build produksi, keamanan, maupun AI Execution Guard.
  - `0` credential/secret terekspos di kode, template, maupun dokumentasi.
  - Seluruh prasyarat cloud staging (hosting account, Supabase live DB, S3 private bucket, Midtrans Sandbox keys, dan real-user pilot onboarding) tercatat jelas sebagai item eksternal yang siap dieksekusi operator.
