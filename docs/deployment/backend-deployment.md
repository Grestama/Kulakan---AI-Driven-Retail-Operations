# Backend Deployment Guide — Kulakan (FastAPI + Uvicorn)

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Target Stack:** Python `3.11+` (terverifikasi `3.13.5`), FastAPI, Uvicorn (`uvicorn[standard]`), SQLAlchemy `2.x`, `psycopg[binary]`, Alembic.

---

## 1. Mengapa Backend Tetap Terpisah dari Vercel

Backend Kulakan menjalankan:
- Pooling koneksi PostgreSQL jangka panjang (`SQLAlchemy` + `psycopg`),
- Pemrosesan gambar berbasis OpenCV (`opencv-python-headless`) dan upload berkas multipart (nota & audio),
- Webhook Midtrans deterministik dengan proteksi idempotensi transaksional,
- In-memory rate limiting per worker (dan dapat ditingkatkan ke Redis untuk horizontal scaling).

Oleh karena itu backend ditempatkan pada **container / PaaS Python ASGI** terpisah (seperti Render, Railway, Fly.io, atau Google Cloud Run di region Singapore), **bukan** dipindahkan ke fungsi serverless Vercel.

---

## 2. Production Entrypoint & Container Configuration

### Entrypoint Produksi (`backend/Dockerfile`)
```bash
uvicorn app.main:app \
  --host ${APP_HOST:-0.0.0.0} \
  --port ${APP_PORT:-8000} \
  --workers ${UVICORN_WORKERS:-2} \
  --proxy-headers \
  --timeout-graceful-shutdown 30
```

Ketentuan wajib produksi:
- **DILARANG memakai `--reload`** pada staging/production.
- **Non-root user:** Container berjalan sebagai user `kulakan` tanpa privilege root.
- **Graceful Shutdown:** Lifespan FastAPI (`app/main.py`) memanggil `resolved_db_manager.dispose()` saat SIGTERM diterima dalam jendela 30 detik.
- **AI Default Off:** `AI_INFERENCE_ENABLED=false` tertanam sebagai default container; build image maupun startup **tidak** mengunduh bobot model AI atau memanggil provider AI.
- **Health Checks:**
  - Liveness: `GET /health` atau `GET /api/v1/health/live` (200 OK tanpa query DB dan tanpa AI).
  - Readiness: `GET /ready` atau `GET /api/v1/health/ready` (`SELECT 1` pada PostgreSQL, 503 bila DB down, tanpa AI).

---

## 3. Langkah Deployment Staging (Blueprint `infra/deployment/render.yaml`)

1. Hubungkan repository ke Render (atau PaaS container pilihan Anda) di region **Singapore**.
2. Konfigurasikan layanan Web Service dengan `rootDir: backend` dan `dockerfilePath: ./Dockerfile`, health check `/health`, dan `autoDeploy: false` (promosi terkontrol).
3. Isi seluruh variabel rahasia pada secret manager provider mengikuti `infra/deployment/env-templates/backend.staging.env.example` (pastikan `AI_INFERENCE_ENABLED=false`, `MIDTRANS_ENVIRONMENT=sandbox`, `DEBUG=false`).
4. Jalankan migrasi skema **sebelum** mengarahkan lalu lintas pengguna:
   ```bash
   alembic upgrade head
   ```
5. Provision akun awal secara aman via CLI interaktif (tanpa password statis):
   ```bash
   python -m scripts.provision_initial_accounts create-system-admin --email <admin-email> --full-name "<Nama>"
   python -m scripts.provision_initial_accounts create-store-owner --store-name "<Nama Toko>" --email <owner-email> --full-name "<Nama>"
   ```
6. Jadwalkan cron non-AI harian (`07:00 WIB` / `00:00 UTC`):
   ```bash
   python -m scripts.run_alert_checks
   ```
7. Jalankan verifikasi non-AI via `infra/monitoring/health-probe.ps1`.

---

## 4. Proteksi Production Go-Live

Jangan pernah mengubah `MIDTRANS_ENVIRONMENT=production`, mengganti DNS, membuat resource cloud berbayar, atau menjalankan migrasi destruktif tanpa persetujuan tertulis pemilik proyek dan backup database terverifikasi.

**Status Cloud Staging/Production:** **Pending External Account & Cloud Credentials** (seluruh Dockerfile, blueprint, dan konfigurasi telah disiapkan serta diuji secara lokal tanpa AI).
