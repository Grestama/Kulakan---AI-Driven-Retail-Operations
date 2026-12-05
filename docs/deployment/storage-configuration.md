# Object Storage & External Integrations Configuration — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** STEP 6 — Object Storage & External Integrations (`backend/app/integrations/`).

---

## 1. Private Object Storage (Dokumen & Foto Nota OCR)

Kulakan mengisolasi penyimpanan berkas di balik interface `ObjectStorageProvider` (`backend/app/integrations/object_storage/`):
- **Production / Staging (`STORAGE_PROVIDER=s3`):** Menggunakan `S3CompatibleObjectStorage` (kompatibel dengan Supabase Storage S3, Cloudflare R2, AWS S3, atau MinIO di region `ap-southeast-1`).
- **Guardrail Wajib:** `STORAGE_PROVIDER=local` otomatis **diblokir** saat `APP_ENV=production` oleh validator `Settings`.

### Kebijakan Keamanan Bucket
1. **Private Bucket Only:** Nonaktifkan akses publik (`Public Access = OFF`). Tidak ada URL publik anonim untuk nota pemasok, nota pengeluaran, maupun dokumen keuangan.
2. **Akses Terautentikasi per Toko:** Seluruh unduhan berkas melewati `GET /api/v1/ocr/documents/{document_id}/file` yang memeriksa Bearer JWT, RBAC (`ocr:process`), dan isolasi `store_id`, lalu mengembalikan header `Cache-Control: private, no-store` dan `X-Content-Type-Options: nosniff`.
3. **Validasi Tipe & Ukuran Berkas:**
   - Format yang diizinkan: `jpeg`, `png`, `webp` (divalidasi berdasarkan *magic bytes* biner, bukan sekadar ekstensi/MIME header).
   - Batas ukuran gambar: maks `10 MB` (`OCR_MAX_IMAGE_BYTES=10485760`), dimensi `200×200` s.d. `8000×8000`, maks `25 MP` (`OCR_MAX_IMAGE_PIXELS=25000000`).
4. **Kebijakan Retensi (PRD Compliance):**
   - **Audio Suara Kasir:** `VOICE_RETAIN_RAW_AUDIO=false` (default wajib) — audio mentah tidak disimpan permanen di disk maupun object storage.
   - **Foto Nota OCR:** Kode kebijakan retensi dicatat eksplisit pada `OCR_RETENTION_POLICY_CODE` (mis. `PILOT_90D` pada staging/pilot, `PROD_365D` pada production) dan diterapkan bersama lifecycle rule S3 bucket setelah kebijakan bisnis pemilik toko disetujui.
5. **Backup Storage:** Aktifkan bucket versioning atau replikasi lintas-zona pada provider S3 untuk dokumen yang telah disetujui secara finansial.

---

## 2. Integrasi Payment Gateway (Midtrans Core API Dynamic QRIS)

- **Pemisahan Lingkungan:**
  - `MIDTRANS_ENVIRONMENT=sandbox` → `https://api.sandbox.midtrans.com` (wajib untuk staging dan pilot simulasi; `production` dilarang di `APP_ENV=test`).
  - `MIDTRANS_ENVIRONMENT=production` → `https://api.midtrans.com` (hanya diaktifkan setelah akun merchant QRIS disetujui dan Go-Live ditandatangani).
  - `MIDTRANS_PROVIDER=mock` secara otomatis diblokir saat `APP_ENV=production`.
- **Pemisahan Kunci Keamanan:**
  - `MIDTRANS_SERVER_KEY` hanya dipakai backend untuk HTTP Basic Auth ke Core API `/v2/*`.
  - `MIDTRANS_SIGNATURE_SECRET_KEY` (plus opsional `MIDTRANS_SIGNATURE_SECRET_KEY_PREVIOUS` untuk rotasi) dipakai eksklusif untuk verifikasi SHA-512 webhook (tidak ada fallback diam-diam ke Server Key).
  - Tidak ada secret Midtrans yang diekspos ke frontend maupun dicatat di log.
- **Webhook & Idempotensi:**
  - `MIDTRANS_NOTIFICATION_URL` wajib `https://` di `production` (`https://<backend>/api/v1/payments/webhooks/midtrans`).
  - Setiap webhook dideduplikasi di tabel `payment_notification_events`; stok FEFO hanya dipotong **tepat satu kali** setelah pembayaran terverifikasi `paid` oleh backend.

---

## 3. Integrasi Provider AI (Voice ASR, NLU & Vision OCR — Manual Only)

- **Default Nonaktif:** `AI_INFERENCE_ENABLED=false` mengunci seluruh panggilan ke Whisper HTTP (`SPEECH_PROVIDER`), LLM NLU (`NLU_PROVIDER=llm`), PaddleOCR HTTP (`OCR_PROVIDER=paddleocr_http`), dan Tesseract (`OCR_PROVIDER=tesseract`).
- **Timeout & Proteksi Biaya:**
  - Timeout ketat terpasang: `SPEECH_TIMEOUT_SECONDS=15.0`, `NLU_TIMEOUT_SECONDS=10.0`, `OCR_TIMEOUT_SECONDS=20.0`.
  - Tidak ada retry loop tak terkendali ke provider AI berbayar.
  - Mode NLU default adalah `NLU_PROVIDER=rule_based` (parser deterministik Bahasa Indonesia lokal tanpa konsumsi token LLM).
- **Penanganan Kegagalan Integrasi (Graceful Degradation):**
  - **ASR / OCR tidak aktif atau down (`503` / `504` / `502`):** Kasir langsung diarahkan ke input katalog manual di `/pos`; dokumen nota tetap tersimpan aman di storage dan dapat dicatat manual atau diproses ulang nanti.
  - **Midtrans unavailable:** Pesanan tetap pada `awaiting_payment`, stok tidak dipotong ganda, tersedia tombol `Periksa Status` dan `Rekonsiliasi`.
  - **Storage unavailable (`503`):** Upload nota gagal bersih tanpa meninggalkan record yatim.
  - **Database unavailable (`503`):** `/ready` dan `/api/v1/health/ready` mengembalikan `503 not_ready` tanpa kebocoran kredensial.
