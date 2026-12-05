# Security Testing Report — Kulakan (Phase 15 — STEP 8)

**Dokumen:** Laporan Pengujian Keamanan Aplikasi (Auth, RBAC, Isolasi Pemasok, API, Payment, Privasi)  
**Referensi:** PRD Section 18 — Security, Privacy, and Risk Management  
**Tanggal:** 2026-12-05  
**Suite Utama:** `backend/tests/integration/test_phase15_security_reliability.py`, `test_auth.py`, `test_rbac.py`, `test_tenant_isolation.py`, `test_payment_api.py`, `test_ocr_api.py`, dan Live Chromium Browser QA.  

---

## 1. Authentication Security (STEP 8.1)

| Skenario Uji | Ekspektasi Keamanan | Hasil Aktual | Status |
|---|---|---|---|
| Kredensial tidak valid (`WrongPassword999!`) | HTTP `401 Unauthorized`, pesan generik, tanpa membocorkan sandi atau hash | HTTP 401; 0 kebocoran sandi/`password_hash` di body maupun log | **Pass** |
| Endpoint terproteksi tanpa token (`GET /api/v1/products`) | HTTP `401 Unauthorized` | HTTP 401 | **Pass** |
| JWT kedaluwarsa (*expired `exp`*) | HTTP `401 Unauthorized` | HTTP 401 | **Pass** |
| JWT dengan tanda tangan dipalsukan (*tampered HS256*) | HTTP `401 Unauthorized` | HTTP 401 | **Pass** |
| Refresh cookie tanpa header `X-CSRF-Token` | HTTP `403 Forbidden` (*double-submit CSRF guard*) | HTTP 403 | **Pass** |
| Penggunaan ulang Access Token setelah `POST /auth/logout` | Sesi di DB dicabut (`revoked_at`) -> HTTP `401 Unauthorized` | HTTP 401 pada `GET /api/v1/auth/me` pasca-logout | **Pass** |

---

## 2. RBAC Security Matrix — 5 Peran (STEP 8.2)

Seluruh kontrol akses diverifikasi pada **backend API** (bukan sekadar menyembunyikan menu UI):

| Endpoint / Aksi | Store Owner | Store Admin | Cashier | Supplier | System Admin |
|---|---|---|---|---|---|
| `POST /api/v1/products` | `201` (Allowed) | `201` (Allowed) | **`403`** | **`403`** | **`403`** |
| `POST /api/v1/pos/carts` & `/voice/process` | `200/201` | **`403`** | `200/201` | **`403`** | **`403`** |
| `GET /api/v1/ocr/documents` | `200` | `200` | **`403`** | **`403`** | **`403`** |
| `POST /api/v1/financial/reports/{id}/approve` | `200` | **`403`** | **`403`** | **`403`** | **`403`** |
| `GET /api/v1/users` (Manajemen akun toko) | `200` | **`403`** | **`403`** | **`403`** | `200` (Platform) |
| `GET /api/v1/audit-logs` | `200` | `200` (Store scope) | **`403`** | **`403`** | **`403`** (Store scope) |
| `GET /api/v1/suppliers/me` | `200/404` | `200/404` | **`403`** | `200` (Own only) | **`403`** |
| `GET /api/v1/dashboard/overview` | `200` | `200` | **`403`** | **`403`** | **`403`** |

---

## 3. Supplier Data Isolation & Anti-IDOR (STEP 8.3)

Skenario: **Pemasok A** (`Pemasok A Sentosa`) login dan secara aktif mencoba mengakses sumber daya milik **Pemasok B** (`Pemasok B Rahasia`) maupun data internal toko dengan memanipulasi UUID path dan query parameter:

| Percobaan Akses oleh Pemasok A | Target | Respon Backend Aktual | Status |
|---|---|---|---|
| `GET /api/v1/suppliers/me` | Profil sendiri (Pemasok A) | `200 OK` (hanya ID Pemasok A) | **Pass** |
| `GET /api/v1/suppliers/{supplier_b_id}` | Profil Pemasok B (IDOR) | **`403 Forbidden`** | **Pass** |
| `GET /api/v1/suppliers/{supplier_b_id}/products` | Produk Pemasok B (IDOR) | **`403 Forbidden`** | **Pass** |
| `GET /api/v1/suppliers/{supplier_b_id}/qr` | QR Pemasok B (IDOR) | **`403 Forbidden`** | **Pass** |
| `GET /api/v1/consignment/receipts/{receipt_b_id}` | Nota konsinyasi Pemasok B (IDOR) | **`403 Forbidden`** | **Pass** |
| `GET /api/v1/consignment/receipts` | Daftar nota | `200 OK` — terfilter ketat hanya milik Pemasok A (`receipt_b_id` tidak muncul) | **Pass** |
| `GET /api/v1/financial/settlements?supplier_id={supplier_b_id}` | Filter settlement Pemasok B (IDOR) | **`403 Forbidden`** | **Pass** |
| `GET /api/v1/dashboard/overview`, `/financial/reports`, `/ocr/documents`, `/audit-logs`, `/pos/sales` | Data internal toko | **`403 Forbidden`** pada seluruh 5 endpoint | **Pass** |
| Navigasi browser langsung ke `/dashboard`, `/reports`, `/ocr`, `/settings` | Halaman internal UI | Diblokir seluruhnya di Chromium; 0 referensi `UMKM Geplak Rahasia B` di DOM | **Pass** |

---

## 4. API Security & Hardening (STEP 8.4)

| Kategori Uji | Payload / Metode | Hasil Aktual | Status |
|---|---|---|---|
| **SQL Injection Resistance** | `GET /api/v1/products?search=' OR 1=1; DROP TABLE products; --` | Parameterized SQLAlchemy mengembalikan `200 OK` (`total=0`); tabel `products` tetap utuh (`total=1`). | **Pass** |
| **File Upload Validation (OCR)** | Berkas PDF (`%PDF-1.7`) menyamar sebagai `evil.png` (`image/png`) | Magic-byte inspection menolak dengan `HTTP 422 Unprocessable Entity`. | **Pass** |
| **Audio Upload Validation (Voice)** | Berkas `.wav` kosong (`0 bytes`) | Ditolak dengan `HTTP 422 Unprocessable Entity`. | **Pass** |
| **Rate Limiting** | 25 percobaan login gagal beruntun (batas `20/menit`) | Memicu **`HTTP 429 Too Many Requests`**. | **Pass** |
| **Error Disclosure** | Simulasi outage provider (`503`/`502`), invalid login (`401`), validation (`422`) | Format JSON terstruktur tanpa stack trace, tanpa `SECRET_KEY`, tanpa `DATABASE_URL`. | **Pass** |

---

## 5. Payment Webhook Security (STEP 8.5)

| Skenario Serangan Pembayaran | Hasil Aktual | Dampak pada Stok & Order | Status |
|---|---|---|---|
| **Signature SHA-512 Palsu** (`"0" * 128`) | Ditolak `HTTP 401/403`; dicatat di `payment_notification_events` (`rejected_invalid_signature`) & audit | Stok tetap utuh (`15/15`), order tetap `awaiting_payment` | **Pass** |
| **Tampered Amount Mismatch** (signature sah untuk `Rp 500` pada order `Rp 50.000`) | Ditolak `HTTP 422` (`rejected_mismatch`) & dicatat di audit | Stok tetap utuh (`15/15`), order tetap `awaiting_payment` | **Pass** |
| **Unknown `order_id`** (`KUL-UNKNOWN-9999`) | Ditolak `HTTP 422` (`payment_webhook.unknown_order`) | Nol perubahan data | **Pass** |
| **Out-of-Order Downgrade** (`paid` -> `expire`) | HTTP `200` dengan `processing_status = ignored_out_of_order`, `payment_status` tetap `paid` | Status lunas dan stok tidak pernah di-downgrade | **Pass** |
| **Webhook Replay** (2x–8x paralel) | HTTP `200` dengan `duplicate = true`, `ignored_duplicate` | Tepat 1 `StockMovement` per transaksi | **Pass** |

---

## 6. Privacy & Data Protection Audit (STEP 8.6)

- **Frontend Secret & Storage Scan:** 0 pemakaian `localStorage`/`sessionStorage` (token akses disimpan murni di memori JS; `session-store.ts` hanya mencantumkan nama keduanya di komentar dokumentasi larangan). 0 kemunculan `MIDTRANS_SERVER_KEY`, `MIDTRANS_SIGNATURE`, `SECRET_KEY`, `DATABASE_URL`, atau `STORAGE_SECRET` pada `frontend/src/`.
- **Private Receipt & Audio Protection:** Akses foto nota `GET /api/v1/ocr/documents/{id}/file` mewajibkan Bearer token dengan permission `ocr:process` dan isolasi `store_id` + header `Cache-Control: private, no-store` & `X-Content-Type-Options: nosniff`. Audio Voice POS diproses in-memory (`VOICE_RETAIN_RAW_AUDIO=false` secara default) tanpa eksposur ke pengguna lain.
- **Password & Secret Redaction:** Konfigurasi `Settings` memakai `SecretStr` dan `redact_database_url`; kata sandi tidak pernah tertulis ke respons maupun log audit.
