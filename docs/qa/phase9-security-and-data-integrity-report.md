# Phase 9 — Security, Data Integrity & Payment Validation Audit Report

**Proyek:** Kulakan — Nota Pintar & Manajemen Operasional UMKM Kuliner  
**Tanggal Audit:** 9 Desember 2026  
**Metodologi:** Inspeksi langsung source code backend (`backend/app/`), schema database & migrasi (`0001`–`0018`), middleware keamanan, integrasi webhook, kebijakan RLS Supabase (`infra/deployment/supabase-rls-baseline.sql`), serta pengujian otomatis.

---

## 1. Ringkasan Temuan & Perbaikan (Risk Matrix)

| ID | Tingkat | Area | Bukti Implementasi / Temuan | Perbaikan yang Diterapkan / Verifikasi |
|---|---|---|---|---|
| SEC-01 | High | WhatsApp Webhook GET Verification | `verify_webhook_challenge` sebelumnya membandingkan `verify_token` memakai `==` (rentan timing side-channel). | Diperbaiki menggunakan `hmac.compare_digest` di `backend/app/modules/whatsapp/service.py`. |
| SEC-02 | Medium | HTTP Caching pada Rute Data Sensitif | `SecurityHeadersMiddleware` sebelumnya hanya menambahkan `Cache-Control: no-store` pada `/auth/*`, belum mencakup `/ocr`, `/payments`, `/financial`, `/whatsapp`, `/procurement`, `/recipes`, `/stock-counts`, `/audit-logs`, `/purchases`. | Diperluas mencakup seluruh rute operasional sensitif + ditambahkan `X-Permitted-Cross-Domain-Policies: none` di `backend/app/core/security/middleware.py`. |
| SEC-03 | Medium | Transparansi Privasi (UU No. 27 Tahun 2022 / UU PDP) | Belum tersedia endpoint publik pengungkapan kategori data, retensi, pemroses pihak ketiga, dan hak subjek data. | Ditambahkan endpoint `GET /api/v1/system/privacy-disclosure` pada `backend/app/api/v1/endpoints/system.py`. |
| SEC-04 | Low | Validasi Payload Ketat (`extra="forbid"`) | Seluruh schema input baru pada Phase 6 (Recipes, Consumption, Waste, Stock Opname), Phase 7 (Procurement, Shopping Lists, Price Alerts), dan Phase 8 (WhatsApp Ops) wajib menolak field tak dikenal untuk mencegah mass-assignment. | Diterapkan `ConfigDict(extra="forbid")` pada seluruh request schema baru dan diverifikasi via unit test. |
| SEC-05 | Info (Operasional) | Deployment RLS Baseline pada PostgreSQL Produksi | File `infra/deployment/supabase-rls-baseline.sql` telah diperbarui mencakup 63 tabel (`0001`–`0018`), namun **tidak** dieksekusi otomatis terhadap database Supabase live dari workspace ini. | Wajib dieksekusi manual oleh administrator database pada fase deployment staging/produksi bersamaan dengan `alembic upgrade head`. |

---

## 2. Authentication Security
- **Password Hashing:** Password pengguna di-hash di backend (`app/core/security/passwords.py`), tidak pernah disimpan plain-text.
- **Google OAuth / OIDC:** Menggunakan scope minimal (`openid`, `email`, `profile`), validasi token/state/nonce server-side (`oauth_auth_challenges`), dan tidak pernah mengekspos `GOOGLE_CLIENT_SECRET` ke frontend.
- **Session & Cookie Security:** Sesi berbasis cookie HttpOnly (`user_sessions`, `refresh_tokens`) + validasi CSRF (`app/core/security/csrf.py`) pada mutasi state; logout mencabut sesi/refresh token di backend.
- **Rate Limiting:** Diterapkan pada endpoint autentikasi, OCR, webhook WhatsApp, dan webhook pembayaran (`app/core/security/rate_limit.py`).

## 3. Role-Based Access Control (RBAC — Least Privilege)
Setiap endpoint memvalidasi izin di backend (`require_permissions` / `require_any_permission`), bukan sekadar menyembunyikan tombol di UI:

| Modul | Owner | Admin | Cashier / Staff | Supplier |
|---|---|---|---|---|
| Dashboard & Ringkasan | Penuh | Penuh | Terbatas (POS/Inventaris) | Tidak (portal pemasok terpisah) |
| Pembelian & OCR Nota | Penuh | Penuh | Tidak (sesuai permission) | Tidak |
| Inventaris, Batch & FEFO | Penuh | Penuh | Baca / POS | Hanya barang konsinyasi sendiri |
| Resep, Konsumsi, Waste & Opname | Penuh | Penuh | Baca / terbatas | Tidak |
| Procurement & Daftar Belanja | Penuh | Penuh | Baca | Tidak |
| Pengaturan & Kuota WhatsApp Ops | Penuh | Penuh | Baca / tautan sendiri | Tidak (jalur aktivasi QR terpisah) |
| Pembayaran QRIS & Laporan Keuangan | Penuh | Penuh | POS saja | Hanya estimasi bagi hasil sendiri |

## 4. Multi-Tenant Data Isolation
- Seluruh entitas inti (`products`, `purchases`, `inventory_batches`, `stock_movements`, `recipes`, `sale_consumptions`, `kitchen_waste_records`, `stock_count_sessions`, `shopping_lists`, `price_change_alerts`, `whatsapp_user_links`, `whatsapp_usage_records`, `payments`, `audit_logs`) memiliki kolom `store_id` yang diindeks.
- `assert_store_parameter_matches_scope` dan `assert_same_store` menolak akses lintas-toko (`403 Forbidden`) meskipun `store_id` atau UUID entitas tenant lain dikirimkan dari klien.
- `infra/deployment/supabase-rls-baseline.sql` mencakup seluruh **63 tabel** untuk pertahanan berlapis (*defense in depth*) pada PostgreSQL/Supabase.

## 5. Payment Validation & Pemisahan QRIS dari Fitur Inti Stok
- **Verifikasi Kriptografis Server-Side:** `backend/app/integrations/midtrans/signature.py` menghitung `SHA-512(order_id + status_code + gross_amount + server_key)` dan memverifikasinya memakai `hmac.compare_digest`.
- **Anti Klaim Palsu:** Kulakan **tidak pernah** memverifikasi keabsahan pembayaran QRIS menggunakan AI/OCR gambar bukti transfer atau nominal kode unik dinamis. Status `paid` dan pengurangan stok (`sale_deduction` / `recipe_consumption`) hanya dipicu setelah status pembayaran terverifikasi di `PaymentStatusEngine`.
- **Pemisahan Fitur Inti:** Modul POS & QRIS bersifat opsional dan terpisah dari alur inti *Nota Pintar* (Foto Nota -> OCR -> Review HITL -> Konfirmasi Pembelian -> Batch FEFO -> Procurement).

## 6. Webhook Security (Midtrans & Meta WhatsApp Cloud API)
- **Midtrans Webhook:** Wajib lolos verifikasi SHA-512 + idempotensi `PaymentNotificationEvent`.
- **Meta WhatsApp Webhook (`GET` & `POST`):**
  - `GET /api/v1/whatsapp/webhook`: memverifikasi `hub.verify_token` dengan `hmac.compare_digest`.
  - `POST /api/v1/whatsapp/webhook`: memverifikasi `X-Hub-Signature-256` HMAC-SHA256 atas raw bytes body request menggunakan `WHATSAPP_APP_SECRET` (`hmac.compare_digest`) + idempotensi `provider_message_id` / `wamid`.
  - Simulator Demo tidak pernah ditandai `signature_verified=True` (dijaga di level kode & DB constraint).

## 7. Pemisahan 4 Jenis QR & Tautan WhatsApp
1. **Supplier Identity QR** — identifikasi profil pemasok, bukan kredensial autentikasi.
2. **Supplier Activation QR** — undangan sekali pakai, bertenggat waktu, dapat dicabut.
3. **Batch Delivery QR** — identifikasi kiriman konsinyasi menunggu inspeksi fisik UMKM.
4. **QRIS Payment** — pembayaran pelanggan terverifikasi webhook Midtrans SHA-512.
5. **WhatsApp Operational Link** — kode verifikasi 6 karakter ter-hash SHA-256 (TTL 15 menit) untuk akun internal UMKM.

## 8. Data Integrity & Append-Only Ledgers
- `StockMovement`: dilindungi SQLAlchemy `before_update`/`before_delete` listener (append-only; koreksi dilakukan lewat movement kompensasi).
- `SaleConsumptionReversal`: append-only listener untuk pengembalian/pembatalan penjualan pasca-bayar.
- `OCRFieldCorrection` & `AuditLog`: menyimpan jejak nilai sebelum/sesudah, aktor, waktu, dan alasan koreksi.
- Seluruh perhitungan uang dan konversi satuan menggunakan `Decimal` eksak (tidak pernah `float`).

## 9. File Upload & Storage Security
- Upload nota (`backend/app/modules/ocr/upload_service.py`) memvalidasi ekstensi, magic bytes, ukuran maksimum file, menyimpan file di jalur privat (tidak diekspos publik tanpa autentikasi), dan memverifikasi kepemilikan `store_id` pada setiap pembacaan gambar.

## 10. Secret Management & Error Handling
- Seluruh secret (`JWT_SECRET`, `GOOGLE_CLIENT_SECRET`, `MIDTRANS_SERVER_KEY`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`) disimpan memakai Pydantic `SecretStr` di backend environment, tidak pernah dikembalikan oleh endpoint `/api/v1/system/capabilities` atau `/api/v1/whatsapp/config`.
- Error handling terpusat tidak membocorkan stack trace internal ke respons klien produksi.

## 11. Privasi & Kepatuhan UU No. 27 Tahun 2022 (UU PDP)
- Pengungkapan terstruktur tersedia melalui `GET /api/v1/system/privacy-disclosure`, merinci pengendali/pemroses data, kategori data, retensi, pihak ketiga opsional, serta hak subjek data (akses, koreksi HITL, pencabutan/unlink).

## 12. Keterbatasan yang Diakui Secara Terbuka
- Integrasi live Meta WhatsApp Cloud API, Google OAuth produksi, dan Midtrans produksi bergantung pada kredensial environment saat deployment; pada lingkungan pengujian lokal, pengujian dilakukan memakai test suite terisolasi & mock HTTP/webhook signature valid.
- Kebijakan RLS PostgreSQL (`supabase-rls-baseline.sql`) harus diterapkan manual pada instance PostgreSQL produksi/staging saat migrasi dijalankan.
