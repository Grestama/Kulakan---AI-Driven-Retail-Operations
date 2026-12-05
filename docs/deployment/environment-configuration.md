# Environment & Configuration Management — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** STEP 2 — Environment & Configuration Management (`backend/app/core/config/settings.py`, `frontend/src/lib/config/env.ts`).

---

## 1. Pemisahan Tiga Lingkungan

| Aspek | Development (`development`) | Staging (`staging`) | Production (`production`) |
| :--- | :--- | :--- | :--- |
| **Database** | Local PostgreSQL / Dev Supabase / Dev SQLite | Dedicated Staging Supabase PostgreSQL | Dedicated Production Supabase PostgreSQL (terpisah total) |
| **Debug & Swagger Docs** | `DEBUG=true`, `/docs` aktif | `DEBUG=false` (wajib), `/docs` aktif | `DEBUG=false` (wajib), `/docs`, `/redoc`, `/openapi.json` otomatis **404** |
| **CORS Origins** | `http://localhost:3000` | HTTPS staging origin spesifik (wildcard diblokir) | HTTPS production origin spesifik (wildcard diblokir) |
| **Cookie Security & HSTS** | `REFRESH_COOKIE_SECURE=false` (localhost HTTP) | `REFRESH_COOKIE_SECURE=true` (wajib) + HSTS aktif | `REFRESH_COOKIE_SECURE=true` (wajib) + HSTS aktif |
| **SECRET_KEY** | Dev key lokal | Acak kuat `>= 32` karakter, `>= 12` karakter unik, non-placeholder | Acak unik terpisah `>= 32` karakter, `>= 12` karakter unik, non-placeholder |
| **Object Storage** | `local` atau staging bucket | `s3` (private staging bucket) | `s3` (**wajib**; `local` diblokir oleh validasi startup) |
| **Midtrans Gateway** | `mock` atau `sandbox` | `midtrans` + `sandbox` | `midtrans` (`mock` diblokir); `sandbox` s.d. merchant live disetujui |
| **AI Inference Guard** | **`AI_INFERENCE_ENABLED=false`** (default) | **`AI_INFERENCE_ENABLED=false`** (default) | **`AI_INFERENCE_ENABLED=false`** (default; aktifkan manual bila disetujui) |

---

## 2. Daftar Template Environment

Seluruh berkas template hanya memuat placeholder yang aman (0 secret asli):
- Local Development Backend: `backend/.env.example`
- Local Development Frontend: `frontend/.env.example`
- Staging Backend: `infra/deployment/env-templates/backend.staging.env.example`
- Production Backend: `infra/deployment/env-templates/backend.production.env.example`
- Staging Frontend: `infra/deployment/env-templates/frontend.staging.env.example`
- Production Frontend: `infra/deployment/env-templates/frontend.production.env.example`

---

## 3. Audit Variabel Frontend vs Backend

### 3.1. Frontend (`frontend/src/lib/config/env.ts`)
Hanya variabel publik berawalan `NEXT_PUBLIC_*` yang dibaca di browser:
- `NEXT_PUBLIC_APP_NAME` — Nama tampilan aplikasi (`Kulakan`).
- `NEXT_PUBLIC_APP_ENV` — `development | staging | production | test`.
- `NEXT_PUBLIC_APP_URL` — URL publik aplikasi (opsional).
- `NEXT_PUBLIC_API_BASE_URL` — Base URL API v1 (`http://localhost:8000/api/v1` di lokal, `/api/v1` jika memakai rewrite).
- `NEXT_PUBLIC_API_TIMEOUT_MS` — Timeout HTTP client dalam milidetik (`15000`).
- `NEXT_PUBLIC_CSRF_COOKIE_NAME` / `NEXT_PUBLIC_CSRF_HEADER_NAME` — Nama cookie & header double-submit CSRF.
- `INTERNAL_API_ORIGIN` *(server-only, TIDAK berawalan `NEXT_PUBLIC_`)* — Target rewrite Next.js di sisi server.
- `NEXT_OUTPUT_STANDALONE` *(build-only, opsional)* — Mengaktifkan output standalone khusus build Docker.

> **Larangan Mutlak:** Jangan pernah menaruh `DATABASE_URL`, `SECRET_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `MIDTRANS_SERVER_KEY`, `MIDTRANS_SIGNATURE_SECRET_KEY`, `STORAGE_SECRET_ACCESS_KEY`, `SPEECH_API_KEY`, `NLU_API_KEY`, atau `OCR_API_KEY` di frontend.

### 3.2. Backend (`backend/app/core/config/settings.py`)
- **Wajib untuk menyalakan backend:** `DATABASE_URL` (dan di `staging`/`production`: `SECRET_KEY` kuat non-placeholder, `DEBUG=false`, `CORS_ORIGINS` non-wildcard, `REFRESH_COOKIE_SECURE` tidak boleh `false`).
- **Opsional saat AI nonaktif (`AI_INFERENCE_ENABLED=false`):** `SPEECH_API_KEY`, `SPEECH_API_BASE_URL`, `NLU_API_KEY`, `OCR_API_BASE_URL`, `OCR_API_KEY`. Backend tetap menyala sehat dan menjalankan seluruh fitur non-AI tanpa mewajibkan kredensial AI.

---

## 4. Secret Management & Rotasi

1. Simpan seluruh secret backend pada **Secret Manager / Environment Variables terenkripsi** milik hosting provider (Render Secret Env / Railway Variables / Cloud Run Secret Manager / Vercel Server Env untuk `INTERNAL_API_ORIGIN`).
2. Berkas `.env` dan `.env.*` (kecuali `.env.example`) sudah diabaikan di `.gitignore`.
3. `SecretStr` pada Pydantic Settings dan `SecretRedactionFilter` pada logger JSON mencegah secret tercetak pada `repr()`, traceback, maupun stdout log.
4. Untuk rotasi `MIDTRANS_SIGNATURE_SECRET_KEY` tanpa downtime, pindahkan kunci lama sementara ke `MIDTRANS_SIGNATURE_SECRET_KEY_PREVIOUS` sebelum mengganti kunci utama, lalu hapus setelah webhook lama selesai.
