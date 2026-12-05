# Monitoring, Logging & Health Check Guide — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** STEP 7 — Monitoring, Logging & Health Check (`backend/app/core/logging/`, `backend/app/api/v1/endpoints/health.py`, `infra/monitoring/health-probe.ps1`).

---

## 1. Health Check Endpoints (Zero AI Execution)

| Endpoint | Fungsi | Pemeriksaan Internal | Kode Status | Memicu AI? |
| :--- | :--- | :--- | :--- | :--- |
| `GET /` | Metadata layanan non-sensitif | Nama layanan, versi, env, status docs | `200 OK` | **TIDAK** |
| `GET /health` | Liveness probe (alias root untuk container/PaaS) | Proses ASGI hidup | `200 OK` | **TIDAK** |
| `GET /api/v1/health/live` | Liveness probe API v1 | Proses ASGI hidup | `200 OK` | **TIDAK** |
| `GET /ready` | Readiness probe (alias root) | `SELECT 1` ke PostgreSQL + latensi ms | `200 OK` / `503` | **TIDAK** |
| `GET /api/v1/health/ready` | Readiness probe API v1 (dikonsumsi `/platform`) | `SELECT 1` ke PostgreSQL + latensi ms | `200 OK` / `503` | **TIDAK** |

---

## 2. Structured JSON Logging & Secret Redaction

Implementasi aktual di `backend/app/core/logging/logger.py` dan `middleware.py`:
- Seluruh log ditulis sebagai **JSON lines** ke `stdout` (kompatibel langsung dengan Render Logs, Cloud Logging, Datadog, Grafana Loki, atau log drain gratis).
- **Field yang dicatat per HTTP request:** `timestamp` (UTC ISO-8601), `level`, `logger`, `request_id` (sinkron dengan header respons `X-Request-ID`), `message`, dan `context` (`method`, `path`, `status_code`, `duration_ms`).
- **Startup Log:** Mencatat `service`, `version`, `environment`, `database_target` (password ter-mask `***@`), dan `ai_inference_enabled` sehingga operator langsung dapat mengonfirmasi status AI nonaktif di log boot.
- **Secret Redaction Otomatis (`SecretRedactionFilter`):** Secara rekursif menyensor password DSN, Bearer token, kunci API, dan nilai field sensitif sebelum dicetak ke log. Password, access token, API secret, kredensial Midtrans, dan isi dokumen sensitif **tidak pernah** dicatat.

---

## 3. Monitoring Operasional & Monitoring AI Tanpa Inference

### Metrik yang Dipantau
1. **Availability:** Probe periodik (`1–5 menit`) ke `GET /health`, `GET /ready`, dan frontend `GET /login` menggunakan uptime monitor ringan atau `infra/monitoring/health-probe.ps1`.
2. **Error Rate & Latency:** Filter log JSON berdasarkan `status_code >= 500` dan `duration_ms > 2000`.
3. **Database Connectivity:** Monitor status `not_ready` (`503`) dan `checks.database.latency_ms` pada `/ready` serta metrik koneksi Supabase Dashboard.
4. **Payment Webhook Health:** Filter log & tabel `payment_notification_events` untuk webhook gagal verifikasi atau status `reconciliation_required`.
5. **Storage & Background Cron Errors:** Pantau status exit job `python -m scripts.run_alert_checks` dan error `OCR_STORAGE_UNAVAILABLE`.
6. **AI Monitoring Tanpa Inference:** Cukup pantau metadata log operasional dari permintaan pengguna yang benar-benar terjadi (`path` `/api/v1/voice/process` & `/api/v1/ocr/documents/*/process`, `status_code`, `duration_ms`, serta jumlah `AI_INFERENCE_DISABLED` vs sukses). **Dilarang** membuat health check atau synthetic ping yang memanggil Whisper/OCR/LLM!

---

## 4. Rekomendasi Alerting (Cost-Conscious)

| Kondisi Alert | Ambang Rekomendasi | Saluran Hemat Biaya |
| :--- | :--- | :--- |
| Backend `/health` atau `/ready` gagal | 2 kegagalan berturut-turut (`>= 2 menit`) | Uptime monitor free tier / email / webhook tim |
| Lonjakan HTTP `5xx` | `> 5%` dalam jendela 5 menit | Log alert hosting provider |
| Webhook Midtrans gagal berturut-turut | `>= 3` error `5xx` / invalid signature anomali dalam 10 menit | Notifikasi operator + audit `payment_notification_events` |
| Cron `run_alert_checks` gagal | Exit code `!= 0` | Email alert Cron platform |
| Error storage S3 (`503`) | `>= 3` kejadian dalam 5 menit | Log alert hosting provider |

*(Tidak ada layanan APM berbayar baru yang diaktifkan pada Phase 16 tanpa persetujuan anggaran.)*
