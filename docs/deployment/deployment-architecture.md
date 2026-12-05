# Deployment Architecture & Network Topology — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05

---

## 1. Topologi Deployment Terpisah

Frontend dan Backend dijalankan sebagai layanan terpisah agar skalabilitas, batas keamanan rahasia, dan runtime Python/Node.js tetap optimal:

```text
                       [ Browser Pengguna UMKM ]
           (Store Owner, Cashier, Store Admin, Supplier, SysAdmin)
                                   │
                           HTTPS (TLS 1.2+)
                                   ▼
                 ┌───────────────────────────────────┐
                 │  Frontend Hosting (Next.js 15)    │
                 │  Vercel (sin1) / Container        │
                 │  - Hanya NEXT_PUBLIC_* vars       │
                 │  - Optional /api/v1/* rewrite     │
                 └─────────────────┬─────────────────┘
                                   │ HTTPS + CORS + CSRF + Bearer JWT
                                   │ + HttpOnly Refresh Cookie
                                   ▼
                 ┌───────────────────────────────────┐
                 │  Backend Hosting (FastAPI ASGI)   │
                 │  Container (Uvicorn workers)      │
                 │  - Semua business logic & RBAC    │
                 │  - AI_INFERENCE_ENABLED=false def │
                 │  - Rate limiting & JSON logs      │
                 └────┬──────────┬──────────┬────────┘
                      │          │          │
        TLS/SSL       │    HTTPS │          │ HTTPS (S3 SigV4)
     (port 5432/6543) │          │          │
                      ▼          │          ▼
          ┌─────────────────┐    │   ┌───────────────────────┐
          │ Supabase        │    │   │ Private Object Storage│
          │ PostgreSQL      │    │   │ (S3-Compatible Bucket)│
          │ (34 app tables) │    │   │ - Nota fisik OCR      │
          └─────────────────┘    │   │ - Private-only access │
                                 │   └───────────────────────┘
                                 │
              ┌──────────────────┼──────────────────────┐
              │                  │                      │
        HTTPS │            HTTPS │ (Manual Opt-In) HTTPS│ (Manual Opt-In)
              ▼                  ▼                      ▼
  ┌───────────────────┐ ┌──────────────────┐  ┌────────────────────┐
  │ Midtrans Core API │ │ Speech Provider  │  │ OCR Provider       │
  │ Dynamic QRIS      │ │ (Whisper HTTP)   │  │ (PaddleOCR HTTP)   │
  │ + Webhook -> API  │ │ [Default: OFF]   │  │ [Default: OFF]     │
  └───────────────────┘ └──────────────────┘  └────────────────────┘
```

---

## 2. Alur Komunikasi Kritis

1. **Browser ↔ Frontend ↔ Backend (Opsi First-Party Rewrite — Direkomendasikan):**
   - Jika frontend berada di `https://app.domain` dan backend di `https://api.domain` (atau domain PaaS berbeda seperti `*.vercel.app` dan `*.onrender.com`), atur `NEXT_PUBLIC_API_BASE_URL=/api/v1` dan variabel server-side `INTERNAL_API_ORIGIN=https://<backend-origin>` di hosting frontend.
   - `frontend/next.config.ts` meneruskan `/api/v1/:path*` secara aman dari server Next.js ke backend sehingga cookie `kulakan_refresh_token` (`HttpOnly`, `SameSite=lax`, `Secure`) dan `kulakan_csrf_token` selalu bekerja secara *first-party* lintas browser modern (termasuk Safari/iOS).
2. **Midtrans Webhook → Backend:**
   - Midtrans mengirim HTTP POST JSON langsung ke `https://<backend-origin>/api/v1/payments/webhooks/midtrans`.
   - Tidak memerlukan sesi login pengguna, tetapi dilindungi oleh rate limit (`PAYMENT_WEBHOOK_RATE_LIMIT_PER_MINUTE`), verifikasi SHA-512 memakai `MIDTRANS_SIGNATURE_SECRET_KEY`, validasi nominal/order, dan deduplikasi event di tabel `payment_notification_events`.
3. **Scheduled Alert Worker (Non-AI):**
   - Cron job terpisah (`python -m scripts.run_alert_checks`) terhubung langsung ke PostgreSQL untuk mengevaluasi notifikasi stok kritis, mendekati kedaluwarsa, dan rekonsiliasi pemasok secara idempoten (`uq_notifications_store_recipient_active_dedup`).
   - Tidak pernah menjalankan model AI.

---

## 3. Batas Keamanan Antar Komponen

- **Browser tidak pernah terhubung langsung ke Database, Object Storage, Midtrans API, atau AI Provider.**
- **Frontend tidak pernah menerima secret backend** (`DATABASE_URL`, `SECRET_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `MIDTRANS_SERVER_KEY`, `MIDTRANS_SIGNATURE_SECRET_KEY`, `STORAGE_SECRET_ACCESS_KEY`, `SPEECH_API_KEY`, `OCR_API_KEY`).
- **Akses berkas nota OCR** selalu melalui endpoint terautentikasi dan terisolasi per toko (`GET /api/v1/ocr/documents/{document_id}/file` dengan header `Cache-Control: private, no-store` dan `X-Content-Type-Options: nosniff`).
