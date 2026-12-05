# Production Security Hardening Checklist — Kulakan Phase 16

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** STEP 5, STEP 6, & STEP 12.1 — Security Audit.

---

## 1. Matriks Kontrol Keamanan

| Domain Keamanan | Mekanisme Implementasi Aktual | Status Verifikasi |
| :--- | :--- | :--- |
| **Secrets Management** | `SecretStr` pada Pydantic Settings, `.gitignore` memblokir `.env`/`.env.*`, template `.env.example` bebas kredensial, `SecretRedactionFilter` menyensor DSN & Bearer token di log JSON, 0 secret di `frontend/src/`. | **Verified Locally**; Cloud Secret Manager **Pending Cloud Setup** |
| **HTTPS & Transport Security** | `REFRESH_COOKIE_SECURE=true` dipaksa di `staging`/`production`; HSTS (`max-age=31536000; includeSubDomains`) aktif di backend `SecurityHeadersMiddleware` & `frontend/vercel.json`; `MIDTRANS_NOTIFICATION_URL` wajib `https://` di `production`. | **Verified Locally**; Live TLS Cert **Pending Cloud Hosting** |
| **CORS** | Origin whitelist eksplisit (`CORS_ORIGINS`); wildcard `*` ditolak ketika `CORS_ALLOW_CREDENTIALS=true` maupun di `staging`/`production`; partial wildcard ditolak. | **Verified** (`test_config.py`, `test_app.py`) |
| **Authentication & Session** | Argon2id password hashing, JWT `HS256` pinned algorithm (`none` ditolak), opaque SHA-256 refresh token di HttpOnly cookie, token rotation + replay family revocation, double-submit CSRF (`kulakan_csrf_token` + `X-CSRF-Token`), `Cache-Control: no-store` di `/api/v1/auth/*`. | **Verified** (`test_auth.py`, `test_phase15_security_reliability.py`, `test_phase16_deployment_and_ai_guard.py`) |
| **RBAC 5 Peran & Isolasi Pemasok** | Matriks RBAC terpusat (`store_owner`, `cashier`, `store_admin`, `supplier`, `system_admin`); isolasi IDOR Supplier A vs Supplier B terverifikasi (`403` + listing bebas kebocoran); `system_admin` tidak memiliki bypass data privat toko. | **Verified** (`test_rbac.py`, `test_tenant_isolation.py`, `test_phase15_security_reliability.py`, Live Chromium) |
| **Database Permissions & RLS** | Skrip `infra/deployment/supabase-rls-baseline.sql` mencabut grant `anon`/`authenticated` dan mengaktifkan default-deny RLS pada seluruh 35 tabel `public.*`; koneksi wajib `?sslmode=require`. | **SQL Ready**; Eksekusi di Supabase Live **Pending Live DB** |
| **Payment Webhook Security** | Verifikasi SHA-512 wajib menggunakan `MIDTRANS_SIGNATURE_SECRET_KEY` terpisah (dukungan rotasi via `_PREVIOUS`), validasi nominal & order, proteksi out-of-order downgrade, deduplikasi di `payment_notification_events`. | **Verified** (`test_payment_api.py`, `test_phase15_security_reliability.py`) |
| **Private Object Storage** | `STORAGE_PROVIDER=local` diblokir di `production`; akses berkas nota wajib melewati `GET /api/v1/ocr/documents/{id}/file` (terautentikasi + store-scoped + `private, no-store` + `nosniff`); validasi magic bytes & ukuran berkas. | **Verified Locally**; Private S3 Bucket Policy **Pending Live Bucket** |
| **Rate Limiting** | Sliding-window limiter pada Login (`10/m`), Refresh (`30/m`), Voice (`30/m`), OCR (`30/m`), Payment API (`60/m`), Payment Webhook (`120/m`), dan Notification Evaluate (`30/m`). | **Verified** (`test_phase15_security_reliability.py`, `test_phase16_deployment_and_ai_guard.py`) |
| **Sensitive Logging Hygiene** | Structured JSON logging dengan redaksi otomatis password, JWT, API key, dan secret Midtrans; Swagger/OpenAPI otomatis `404` saat `APP_ENV=production`. | **Verified** (`test_logging.py`, `test_app.py`) |
| **Backup Access Security** | Skrip backup `backup-postgres.ps1` + checksum `.sha256`; skrip `restore-postgres.ps1` memblokir restore ke DSN berpola `prod` tanpa flag eksplisit & konfirmasi interaktif. | **Scripts Ready**; Live Storage ACL **Pending Cloud Setup** |

---

## 2. Checklist Pra-Go-Live Keamanan (Wajib Dicek Operator)

- [ ] `SECRET_KEY` berbeda antara staging dan production (dihasilkan dengan `secrets.token_urlsafe(48)`).
- [ ] `DEBUG=false`, `APP_ENV=production`, dan verifikasi `GET /docs` mengembalikan `404`.
- [ ] `infra/deployment/supabase-rls-baseline.sql` telah dijalankan dan seluruh 35 tabel menunjukkan `rowsecurity = true`.
- [ ] Bucket S3/Supabase Storage berstatus **Private** (Public Access = OFF).
- [ ] `MIDTRANS_ENVIRONMENT` tetap `sandbox` hingga merchant QRIS live terverifikasi dan disetujui.
- [ ] `AI_INFERENCE_ENABLED=false` terkonfirmasi di log startup hingga operator mengaktifkan secara sadar.
