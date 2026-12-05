# Frontend Deployment Guide — Kulakan (Next.js 15)

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Target Stack:** Next.js `15.3.0` (App Router), React `19`, TypeScript `5.8`, Node.js `20+` (terverifikasi pada Node `v24.15.0`).

---

## 1. Opsi Hosting Frontend

### Opsi A (Direkomendasikan): Vercel
- **Root Directory:** `frontend`
- **Framework Preset:** Next.js (terdeteksi otomatis, konfigurasi tambahan pada `frontend/vercel.json`)
- **Build Command:** `npm run build`
- **Install Command:** `npm ci`
- **Region:** `sin1` (Singapore — terdekat dengan pengguna UMKM Indonesia)
- **Keamanan & Header:** `frontend/vercel.json` dan `frontend/next.config.ts` mengaktifkan `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, serta `Permissions-Policy: camera=(self), microphone=(self), geolocation=()` (mengizinkan kamera untuk scan QR/nota dan mikrofon untuk kasir suara hanya pada origin sendiri).

### Opsi B: Container Hosting (`frontend/Dockerfile`)
- Gunakan build multi-stage standalone (`NEXT_OUTPUT_STANDALONE=true`) dengan runtime user non-root `nextjs`:
  ```bash
  docker build -f frontend/Dockerfile \
    --build-arg NEXT_PUBLIC_APP_ENV=staging \
    --build-arg NEXT_PUBLIC_API_BASE_URL=/api/v1 \
    -t kulakan-frontend:staging ./frontend
  ```
- Saat menjalankan container, sertakan env runtime `INTERNAL_API_ORIGIN=https://api-staging.your-domain.example` jika menggunakan proxy rewrite `/api/v1`.

---

## 2. Konfigurasi Komunikasi API & Cookie Autentikasi

Karena backend Kulakan memakai cookie `HttpOnly` (`kulakan_refresh_token`) + cookie CSRF (`kulakan_csrf_token`), konfigurasi domain yang direkomendasikan adalah:

1. **Pola First-Party Rewrite (Paling Andal Lintas Browser/Mobile):**
   - Di hosting frontend, atur:
     - `NEXT_PUBLIC_API_BASE_URL=/api/v1`
     - `INTERNAL_API_ORIGIN=https://<backend-domain>` *(server-only)*
   - Next.js `rewrites()` meneruskan `/api/v1/:path*` ke backend sehingga cookie selalu berstatus same-origin (`SameSite=lax`, `Secure=true`).
2. **Pola Subdomain Sama (`app.domain.id` & `api.domain.id`):**
   - Atur `NEXT_PUBLIC_API_BASE_URL=https://api.domain.id/api/v1`, `CORS_ORIGINS=https://app.domain.id`, dan `REFRESH_COOKIE_DOMAIN=.domain.id` di backend.

---

## 3. Verifikasi Build & Runtime (Hasil Lokal Phase 16)

- **Production Build:** `npm run build` menghasilkan 17 rute App Router (termasuk `/login`, `/dashboard`, `/pos`, `/products`, `/inventory`, `/suppliers`, `/consignment`, `/ocr`, `/reports`, `/settings`, `/supplier-portal`, `/platform`, `/forbidden`, plus error/loading/not-found boundaries).
- **Routing & Refresh Behavior:** App Router menangani refresh langsung pada semua rute terlindungi melalui `AuthProvider` (`/api/v1/auth/refresh` + redirect aman ke `/login` atau `/forbidden`).
- **AI Execution Control:** Tidak ada pemanggilan AI pada saat build, inisialisasi halaman, login, maupun pemuatan dashboard.
- **Status Cloud Staging/Production:** **Pending External Account & Authorization** (belum ada proyek Vercel/hosting cloud yang terhubung dari host lokal).
