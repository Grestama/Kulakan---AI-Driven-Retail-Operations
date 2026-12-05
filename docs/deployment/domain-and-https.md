# Domain, HTTPS, CORS & Network Security Configuration — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** STEP 5 — Domain, HTTPS & Network Configuration.

---

## 1. Kebutuhan Domain & TLS/HTTPS

| Komponen | Pola Domain Rekomendasi | Domain Sementara (Sebelum Custom Domain) | Kewajiban TLS |
| :--- | :--- | :--- | :--- |
| **Frontend Web App** | `https://app.<domain-anda>` (prod) / `https://staging.<domain-anda>` (staging) | `https://<project>.vercel.app` | HTTPS Wajib (Auto TLS) |
| **Backend API** | `https://api.<domain-anda>` (prod) / `https://api-staging.<domain-anda>` (staging) | `https://<service>.onrender.com` | HTTPS Wajib (Auto TLS) |
| **Midtrans Webhook URL** | `https://api.<domain-anda>/api/v1/payments/webhooks/midtrans` | `https://<service>.onrender.com/api/v1/payments/webhooks/midtrans` | **HTTPS Wajib** (divalidasi di `Settings` untuk production) |
| **Private Object Storage** | Endpoint HTTPS S3-compatible internal backend | Endpoint HTTPS provider (`ap-southeast-1`) | HTTPS Wajib (server-to-server saja) |

> **Status Domain Saat Ini:** Belum ada custom domain yang dibeli atau diubah DNS-nya. Tidak ada perubahan DNS dilakukan tanpa otorisasi eksplisit.

---

## 2. Kebijakan HTTPS, Cookie & Security Headers

1. **Zero Mixed-Content:** Seluruh endpoint API, asset frontend, dan callback webhook menggunakan `https://` pada staging/production.
2. **Cookie Autentikasi Aman (`backend/app/core/config/settings.py`):**
   - `REFRESH_COOKIE_SECURE=true` otomatis diberlakukan pada `staging` dan `production` (konfigurasi `false` ditolak saat startup).
   - `kulakan_refresh_token` memakai `HttpOnly=true`, `Path=/api/v1/auth`, `SameSite=lax` (direkomendasikan bersama `INTERNAL_API_ORIGIN` rewrite). Jika terpaksa cross-site (`SameSite=none`), validator mewajibkan `REFRESH_COOKIE_SECURE=true`.
3. **Header Keamanan Backend (`backend/app/core/security/middleware.py`):**
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: strict-origin-when-cross-origin`
   - `Permissions-Policy: camera=(), microphone=(), geolocation=()`
   - `Strict-Transport-Security: max-age=31536000; includeSubDomains` (aktif otomatis di `staging` & `production`)
   - `Cache-Control: no-store` pada seluruh respons `/api/v1/auth/*`
4. **Header Keamanan Frontend (`frontend/next.config.ts` & `frontend/vercel.json`):**
   - `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, dan `Permissions-Policy: camera=(self), microphone=(self), geolocation=()`.

---

## 3. Konfigurasi CORS Ketat

- **Development:** `CORS_ORIGINS=http://localhost:3000`, `CORS_ALLOW_CREDENTIALS=true`.
- **Staging:** `CORS_ORIGINS=https://staging.<domain-anda>` (atau URL preview spesifik).
- **Production:** `CORS_ORIGINS=https://app.<domain-anda>`.
- **Guardrails di Kode:** Wildcard `*` **ditolak keras** oleh `Settings` apabila `CORS_ALLOW_CREDENTIALS=true` ataupun pada environment `staging`/`production`. Partial wildcard (`https://*.domain`) juga ditolak.
- **Metode & Header Diizinkan:** `GET, POST, PUT, PATCH, DELETE, OPTIONS` dengan header `Authorization`, `Content-Type`, `Idempotency-Key`, `X-Request-ID`, dan `X-CSRF-Token`.

---

## 4. Rate Limiting per Endpoint Berisiko

Seluruh endpoint sensitif memiliki sliding-window rate limiter berbasis IP (`backend/app/core/security/rate_limit.py`), mengembalikan `HTTP 429`:

| Endpoint / Grup | Variabel Konfigurasi | Default / Menit |
| :--- | :--- | :--- |
| `POST /api/v1/auth/login` | `AUTH_LOGIN_RATE_LIMIT_PER_MINUTE` | `10` |
| `POST /api/v1/auth/refresh` | `AUTH_REFRESH_RATE_LIMIT_PER_MINUTE` | `30` |
| `POST /api/v1/voice/process` | `VOICE_RATE_LIMIT_PER_MINUTE` | `30` |
| `POST /api/v1/ocr/documents` & `/process` | `OCR_RATE_LIMIT_PER_MINUTE` | `30` |
| `POST /api/v1/payments/{qris,status/check,reconcile,cancel}` | `PAYMENT_API_RATE_LIMIT_PER_MINUTE` | `60` |
| `POST /api/v1/payments/webhooks/midtrans` | `PAYMENT_WEBHOOK_RATE_LIMIT_PER_MINUTE` | `120` |
| `POST /api/v1/notifications/evaluate` | `NOTIFICATION_RATE_LIMIT_PER_MINUTE` | `30` |

> **Catatan Scaling:** Rate limiter saat ini menggunakan `InMemoryRateLimiter` per proses worker (cukup untuk pilot single-instance / 1–2 worker). Untuk horizontal multi-instance scaling pasca-pilot, migrasikan backend limiter ke Redis bersama atau edge rate-limit (Cloudflare / WAF).
