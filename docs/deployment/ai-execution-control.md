# AI Execution Control & Cost Protection Report — Kulakan Phase 16

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** Section 3 (Special Instructions) & STEP 9 — AI Execution Guard & Cost Control Validation.

---

## 1. Kebijakan Mutlak Eksekusi AI

Kulakan menerapkan kebijakan **Default-Off Manual AI Activation** untuk melindungi biaya API, token, kredit cloud, dan sumber daya server:

1. **Master Switch Default Nonaktif:** `AI_INFERENCE_ENABLED=false` merupakan nilai default pada:
   - `backend/app/core/config/settings.py` (`ai_inference_enabled: bool = False`)
   - `backend/.env.example`
   - `backend/Dockerfile` (`ENV AI_INFERENCE_ENABLED=false`)
   - `infra/local/docker-compose.yml`
   - `infra/deployment/render.yaml`
   - `infra/deployment/env-templates/backend.{staging,production}.env.example`
   - `.github/workflows/ci.yml`
2. **Dilarang Menjalankan AI Secara Otomatis:** Tidak ada panggilan Whisper, PaddleOCR, Tesseract, LLM, YOLO, download bobot model, benchmark AI, maupun batch AI processing saat:
   - FastAPI startup / lifespan (`backend/app/main.py`)
   - Frontend build atau inisialisasi halaman (`frontend/src/`)
   - Health checks (`/`, `/health`, `/ready`, `/api/v1/health/live`, `/api/v1/health/ready`)
   - Login pengguna atau pemuatan `/dashboard`
   - Scheduled cron alert checks (`backend/scripts/run_alert_checks.py`)
   - Development seeding (`backend/scripts/seed_dev_data.py`)
   - CI/CD pipeline (`.github/workflows/ci.yml`)
   - Default Docker Compose (`infra/local/docker-compose.yml`)

---

## 2. Mekanisme Penegakan Teknis (Fail-Closed Guard)

Implementasi penegakan di backend (`Settings.is_ai_inference_allowed`):
- **Saat `AI_INFERENCE_ENABLED=false` (default):**
  - Pada lingkungan `development`, `staging`, dan `production`, **seluruh** permintaan inferensi AI diblokir:
    - `POST /api/v1/voice/process` → mengembalikan `HTTP 503` dengan `error.code = "AI_INFERENCE_DISABLED"` sebelum memanggil `ASRProvider` atau `NLUProvider`.
    - `POST /api/v1/ocr/documents/{document_id}/process` → mengembalikan `HTTP 503` dengan `error.code = "AI_INFERENCE_DISABLED"` sebelum memanggil `OCRProvider` (dokumen gambar yang diunggah tetap aman di storage).
    - `NLU_PROVIDER=llm` → `create_nlu_provider` mengembalikan `_DisabledLLMNLUProvider` yang menolak panggilan LLM (`HTTP 503 AI_INFERENCE_DISABLED`).
    - `GET /api/v1/voice/capabilities` → melaporkan `ai_inference_enabled: false` dan `speech_provider_ready: false`.
  - Pada lingkungan `test`, provider eksternal/model nyata (`whisper`, `paddleocr_http`, `tesseract`, `llm`) tetap diblokir kecuali `ai_inference_enabled=True` diatur secara eksplisit; hanya provider sintetis `mock` yang diizinkan di `app_env="test"` agar suite regresi non-AI tetap deterministik tanpa biaya token.
- **Degradasi Anggun (Non-AI Tetap Berjalan 100%):**
  - Saat AI nonaktif dan tanpa kredensial AI (`SPEECH_API_KEY=""`, `OCR_API_BASE_URL=""`, `NLU_API_KEY=""`), backend dan frontend tetap menyala normal. Login, Dashboard, Produk, Pemasok, QR Pemasok, Penerimaan Konsinyasi, Inventori FEFO, POS Manual, Dynamic QRIS, Pengeluaran, Laporan Keuangan, Portal Pemasok, Notifikasi, dan Audit Log berjalan 100%.

---

## 3. Hasil Audit Eksekusi Otomatis (STEP 9.1)

| Komponen yang Diaudit | Lokasi Kode / Manifest | Hasil Audit |
| :--- | :--- | :--- |
| FastAPI Lifespan & Startup | `backend/app/main.py` | **Clean** — Hanya inisialisasi logging, DB engine & rate limiter; mencetak `ai_inference_enabled` di log boot. |
| Health Endpoints | `backend/app/main.py`, `endpoints/health.py` | **Clean** — Liveness & `SELECT 1` saja; 0 kode AI. |
| Frontend Mount & Dashboard | `frontend/src/features/{pos,ocr,dashboard}/` | **Clean** — Tidak ada panggilan AI di `useEffect`; AI hanya dipicu klik eksplisit pengguna. |
| Scheduled Alert Runner | `backend/scripts/run_alert_checks.py` | **Clean** — Hanya query SQL stok/expiry/rekonsiliasi; 0 kode AI. |
| Account & Dev Seed Scripts | `backend/scripts/provision_initial_accounts.py`, `seed_dev_data.py` | **Clean** — 0 kode AI. |
| Docker & Compose | `backend/Dockerfile`, `frontend/Dockerfile`, `infra/local/docker-compose.yml` | **Clean** — 0 download model weights, 0 container AI di default profile. |
| CI/CD Pipeline | `.github/workflows/ci.yml` | **Clean** — `AI_INFERENCE_ENABLED="false"`, hanya mock/unit/contract tests. |

---

## 4. Bukti Pengujian AI Execution Guard (Zero Tokens Spent)

Terverifikasi otomatis pada:
- `backend/tests/integration/test_phase16_deployment_and_ai_guard.py`:
  - Menggunakan `_SpyASRProvider` dan `_SpyOCRProvider` untuk membuktikan `call_count == 0` sepanjang startup, health probes, login, dashboard, produk, manual POS, QRIS, upload OCR, dan percobaan panggil `/voice/process` & `/ocr/documents/{id}/process` saat `AI_INFERENCE_ENABLED=false` (keduanya mengembalikan `503 AI_INFERENCE_DISABLED`).
- `frontend/tests/unit/phase16-deployment-guard.test.tsx`:
  - Membuktikan `PosFeature` tidak memanggil `voiceService.processAudio` saat halaman dibuka, dan saat pengguna mengunggah audio ketika AI nonaktif (`503`), UI menampilkan peringatan ramah dalam Bahasa Indonesia tanpa crash sementara katalog manual tetap siap digunakan.

---

## 5. Prosedur Aktivasi AI Secara Manual (Khusus Operator Berwenang)

> **Peringatan:** Hanya jalankan prosedur ini apabila anggaran API, kredensial provider, dan persetujuan operasional telah tersedia.

1. Pastikan kredensial provider valid sudah disimpan di secret manager backend (`SPEECH_API_BASE_URL` + `SPEECH_API_KEY` untuk Whisper; `OCR_API_BASE_URL` + `OCR_API_KEY` untuk PaddleOCR HTTP; biarkan `NLU_PROVIDER=rule_based` agar tidak memakan token LLM tambahan).
2. Pastikan rate limit (`VOICE_RATE_LIMIT_PER_MINUTE=30`, `OCR_RATE_LIMIT_PER_MINUTE=30`) dan timeout (`SPEECH_TIMEOUT_SECONDS=15`, `OCR_TIMEOUT_SECONDS=20`) aktif.
3. Ubah secara manual `AI_INFERENCE_ENABLED=true` di secret manager environment target dan restart layanan backend.
4. Untuk menonaktifkan segera (kill switch biaya), kembalikan `AI_INFERENCE_ENABLED=false` dan restart backend.
