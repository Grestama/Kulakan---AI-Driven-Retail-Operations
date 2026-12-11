# Phase 14 & Additional Requirement — Recipe POS Consumption, WhatsApp Receipt Channel & Daily Expiry Monitoring

**Tanggal:** 9 Desember 2026

## 1. Recipe-Based POS Consumption (Phase 6 + Phase 14 Verification)
- Pemisahan katalog `ingredient` vs `menu`, versioning resep immutable, validasi kuantitas positif & konversi satuan kompatibel, serta pemotongan stok FEFO **hanya** setelah transaksi POS berstatus `paid` terverifikasi server-side (`test_phase6_consumption_waste_opname.py` + `test_phase7_procurement.py`).
- Menu tanpa resep atau resep belum aktif/lengkap tidak pernah memotong stok. Void/refund memicu movement `consumption_reversal` secara idempoten.

## 2. WhatsApp Receipt Intake Channel (Official Meta Cloud API -> Existing OCRService)
- **Komponen:**
  - `backend/app/modules/whatsapp/meta_client.py`: ekstraktor `image` & media tidak didukung (`video`/`audio`/`document`/`sticker`), unduhan media resmi 2-langkah Meta Graph API (`download_whatsapp_cloud_media`), serta `send_whatsapp_cloud_text_with_id`.
  - `backend/app/modules/whatsapp/receipt_intake_service.py`: `WhatsAppReceiptIntakeService` dengan idempotensi `wamid` pada tabel `whatsapp_receipt_intakes`.
  - `backend/app/modules/whatsapp/service.py`: terintegrasi ke `handle_production_webhook` (HMAC-SHA256 `X-Hub-Signature-256` tetap wajib) termasuk sinkronisasi `statuses[]` delivery webhook.
  - `backend/app/api/v1/endpoints/whatsapp.py`: `POST /api/v1/whatsapp/ops/intake-receipt-demo` & `GET /api/v1/whatsapp/ops/receipt-intakes`.
- **Jaminan Keamanan & Ketahanan:**
  - Mendelegasikan 100% ke `OCRService.upload_document` + `OCRService.process_document` existing (nol duplikasi OCR).
  - Menolak nomor tidak tertaut, akun `supplier`, pengguna tidak aktif, dan akses lintas tenant.
  - Tidak pernah auto-approve dan tidak pernah mengubah stok dari WhatsApp.
  - Tautan review `/ocr?document_id=<id>` tetap mewajibkan login standar (HTTP 401 tanpa sesi, HTTP 403 lintas toko) — bukan bearer bypass link.
  - Kegagalan OCR atau kegagalan balasan Meta API tetap mempertahankan foto nota yang sudah tersimpan untuk review fallback di Web Kulakan.

## 3. Additional Requirement — Daily Expiry Monitoring Scheduler
- **Komponen:** `backend/app/modules/notifications/daily_expiry_scheduler.py` (`DailyExpiryMonitoringScheduler`), terpasang di FastAPI lifespan (`backend/app/main.py`, aktif di luar `app_env="test"`) dan endpoint status `GET /api/v1/notifications/scheduler-status`.
- **Arsitektur:** Scheduler tunggal yang memanggil `OperationalAlertEngine.evaluate_expiry_alerts` existing (tidak membuat scheduler/mesin notifikasi kedua).
- **Pemisahan Provenance:** Memisahkan batch `confirmed` (terverifikasi), `estimated` (ditandai `[Perkiraan]` dan catatan belum dikonfirmasi — tidak pernah dinyatakan sebagai fakta kemasan), dan `missing` (tidak pernah dibuatkan tanggal fiktif).
- **Idempotensi & Fallback Manual:** Aman dijalankan berulang kali (0 duplikasi notifikasi) dan tersinkron penuh dengan tombol manual **"Periksa Peringatan"** (`POST /api/v1/notifications/evaluate`). Jika scheduler latar belakang gagal, pemeriksaan manual tetap berfungsi penuh. Setiap peringatan tertaut ke Jejak Nota (`trace_endpoint`).
