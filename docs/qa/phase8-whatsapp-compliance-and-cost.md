# Phase 8 — WhatsApp Business Integration Compliance, Architecture & Cost Analysis

**Tanggal Audit Kebijakan & Tarif:** 9 Desember 2026  
**Status Integrasi:** Official Meta WhatsApp Cloud API (`Graph API v21.0`) — Dual-Mode (`production` dengan HMAC-SHA256 webhook & `demo` terisolasi untuk simulasi di web).

---

## 1. Verifikasi Kebijakan Resmi Meta WhatsApp Business Platform

| Kebijakan / Dokumen | Ketentuan Utama yang Diterapkan di Kulakan | Implementasi Aktual |
|---|---|---|
| **WhatsApp Business Solution Terms — Section 4.7 (AI Providers, efektif 15 Jan 2026)** | Melarang distribusi chatbot AI serbaguna (*general-purpose / open-domain LLM assistant*) melalui WhatsApp Business API. Bot operasional spesifik bisnis tetap diizinkan. | `WhatsAppOperationalCommandRouter` hanya memproses **daftar perintah allowlist** (`STOK`, `BATCH`, `KEDALUWARSA`, `BELANJA`, `HARGA`, `RINGKASAN`, `BANTUAN`). Pertanyaan bebas/umum ditolak otomatis (`OUT_OF_SCOPE`) dan diarahkan ke web Kulakan. Zero open-domain LLM di kanal WhatsApp. |
| **Larangan Pelatihan Model AI dengan Business Solution Data** | Data percakapan WhatsApp tidak boleh dipakai melatih model AI eksternal secara tidak sah. | Tidak ada pengiriman pesan WhatsApp ke penyedia LLM eksternal. Semua evaluasi perintah dijalankan deterministik di backend Kulakan. |
| **Customer Service Window (24 Jam) & Template Message Policy** | Balasan pesan Service bebas format hanya valid dalam jendela 24 jam sejak pesan masuk pelanggan; pesan proaktif di luar jendela 24 jam wajib memakai template terverifikasi Meta. | Tabel `whatsapp_message_templates` mencatat `meta_approval_status` (`draft`, `pending_meta_review`, `approved`, `rejected`) dan `send_whatsapp_cloud_template` mengirim struktur template resmi Meta Cloud API. |
| **API Resmi & Keamanan Webhook** | Dilarang menggunakan pustaka tidak resmi / automasi WhatsApp Web (risiko pemblokiran permanen). | 100% Meta WhatsApp Cloud API resmi (`httpx` -> Graph API). Verifikasi `GET /webhook` memakai `hmac.compare_digest`; `POST /webhook` wajib lolos verifikasi HMAC-SHA256 `X-Hub-Signature-256` terhadap raw body bytes. |
| **Web sebagai Sumber Utama & Pemasok Opsional** | WhatsApp hanyalah kanal tambahan; operasi kompleks (koreksi OCR, resep, stock opname, persetujuan keuangan) tetap di Web. Pemasok tidak diwajibkan memakai WhatsApp. | Setiap balasan bot menyertakan tautan fallback ke rute web terkait (`/inventory`, `/inventory?tab=procurement`, `/dashboard`). Pemasok tetap opsional. |

---

## 2. Arsitektur Keamanan, Account Linking & Pemisahan QR

1. **Verifikasi Akun Satu Kali (`whatsapp_user_links`):**
   - Nomor WhatsApp staf/pemilik UMKM dihubungkan ke `User` aktif di tenant yang sesuai menggunakan kode verifikasi 6 karakter acak yang disimpan sebagai hash SHA-256 (`verification_code_hash`), berlaku 15 menit, sekali pakai, dan dapat diputus (`DELETE /api/v1/whatsapp/ops/links/{link_id}`).
   - Akun dengan peran `supplier` ditolak di endpoint tautan staf UMKM karena menggunakan alur undangan & aktivasi QR terpisah.
   - **RBAC Backend:** Setiap perintah WhatsApp memverifikasi peran & izin `User` terkait (`Permission.INVENTORY_READ` / `Permission.DASHBOARD_READ`); nomor telepon tidak pernah menjadi satu-satunya bukti hak akses.
2. **Pemisahan Tegas Fungsi QR & Kanal:**
   - **Supplier Identity QR**: identifikasi profil pemasok (bukan kredensial login).
   - **Supplier Activation QR**: undangan sekali pakai untuk mengaktifkan akun pemasok.
   - **Batch Delivery QR**: identifikasi kiriman fisik konsinyasi yang menunggu validasi UMKM.
   - **QRIS Payment**: pembayaran pelanggan yang hanya valid melalui verifikasi webhook SHA-512 Midtrans.
   - **WhatsApp Operational Linking**: kode verifikasi 6 karakter untuk menautkan akun internal UMKM.

---

## 3. Estimasi Biaya Meta WhatsApp Cloud API — Indonesia (+62)

Tarif per pesan terkirim (referensi tarif resmi Meta Indonesia 2025/2026):

| Kategori Pesan | Tarif Dasar / Pesan | Kuota Gratis | Catatan |
|---|---:|---|---|
| **Inbound (Pesan Masuk)** | Rp 0,00 | Tidak terbatas | Gratis diterima via webhook resmi. |
| **Service (Balasan dlm 24 jam)** | Rp 356,65 | **1.000 pesan/bulan** per nomor bisnis | Perintah `STOK`, `BATCH`, `BELANJA`, `HARGA`, `RINGKASAN` yang dipicu pengguna masuk kategori ini. |
| **Utility (Notifikasi Proaktif)** | Rp 356,65 | 0 (berbayar per pesan terkirim) | Peringatan kedaluwarsa / stok minimum di luar jendela 24 jam (wajib template `approved`). |
| **Authentication** | Rp 356,65 | 0 | Tidak dipakai untuk OTP login (Kulakan menggunakan Google OAuth + sesi cookie). |
| **Marketing** | Rp 586,33 | 0 | Tidak digunakan untuk operasional inti Kulakan. |
| **Pajak (PPN Indonesia)** | +11% | — | Dihitung transparan di `/api/v1/whatsapp/ops/usage` apabila ditagihkan secara lokal. |

### Skenario Biaya Operasional per UMKM / Bulan
- **UMKM Kecil (100 perintah Service + 30 notifikasi Utility/bulan):** Service gratis (`100 <= 1.000`), Utility `30 × Rp 356,65 = Rp 10.699,50` (+11% PPN = **Rp 11.876,45/bulan**).
- **UMKM Menengah (600 perintah Service + 150 notifikasi Utility/bulan):** Service gratis, Utility `150 × Rp 356,65 = Rp 53.497,50` (+11% PPN = **Rp 59.382,23/bulan**).
- **Kontrol Kuota (`whatsapp_store_quotas`):** Setiap toko memiliki `monthly_outbound_limit` (default 1.000), `monthly_utility_limit` (default 300), dan `monthly_budget_cap_idr` (default Rp 150.000). Bila tercapai, pengiriman keluar dihentikan otomatis dengan arahan beralih ke dashboard web (Rp 0 biaya pesan).
