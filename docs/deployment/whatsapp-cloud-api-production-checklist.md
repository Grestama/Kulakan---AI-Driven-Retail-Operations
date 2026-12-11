# Phase R4 — Production Activation Checklist: Meta WhatsApp Cloud API (Kulakan)

**Tujuan:** Menuntaskan status `PARTIALLY WORKING` untuk dua kanal WhatsApp Kulakan (**Operasional & Foto Nota UMKM** serta **Pengajuan Pengiriman Supplier 2-Langkah**) dari mode Simulator Demo menjadi mode `production` yang patuh pada kebijakan Meta WhatsApp Business Platform.

---

## 1. Verifikasi Meta Business & Nomor Telepon Produksi
1. Masuk ke **Meta Business Suite / App Dashboard (`developers.facebook.com`)** dan pastikan entitas usaha terverifikasi.
2. Siapkan **nomor telepon khusus Kulakan** yang tidak sedang terhubung pada aplikasi WhatsApp Consumer atau WhatsApp Business biasa.
3. Catat parameter resmi berikut:
   - `WHATSAPP_PHONE_NUMBER_ID`
   - `WHATSAPP_BUSINESS_ACCOUNT_ID`
   - `WHATSAPP_ACCESS_TOKEN` (System User permanent token dengan izin `whatsapp_business_messaging` dan `whatsapp_business_management`)
   - `WHATSAPP_APP_SECRET` (App Secret untuk verifikasi tanda tangan HMAC-SHA256 `X-Hub-Signature-256`)
   - `WHATSAPP_VERIFY_TOKEN` (token acak aman pilihan operator untuk verifikasi webhook `GET`)

---

## 2. Konfigurasi Variabel Environment Produksi (`backend/.env`)

```env
WHATSAPP_MODE=production
WHATSAPP_DEMO_MODE_ENABLED=false
WHATSAPP_CLOUD_API_BASE_URL=https://graph.facebook.com/v21.0
WHATSAPP_PHONE_NUMBER_ID=<phone-number-id>
WHATSAPP_BUSINESS_ACCOUNT_ID=<waba-id>
WHATSAPP_ACCESS_TOKEN=<system-user-token>
WHATSAPP_VERIFY_TOKEN=<verify-token>
WHATSAPP_APP_SECRET=<meta-app-secret>
WHATSAPP_WEBHOOK_RATE_LIMIT_PER_MINUTE=120
WHATSAPP_REQUEST_TIMEOUT_SECONDS=10.0
```

> **Peringatan Keamanan:** Backend secara otomatis menolak webhook tanpa tanda tangan `X-Hub-Signature-256` yang valid di mode `production`. Jangan pernah menonaktifkan validasi HMAC atau memakai pustaka WhatsApp Web tidak resmi.

---

## 3. Pendaftaran Webhook HTTPS Publik
1. Pada App Dashboard → **WhatsApp → Configuration → Webhook**:
   - **Callback URL:** `https://<domain-api-anda>/api/v1/whatsapp/webhook`
   - **Verify token:** Nilai `WHATSAPP_VERIFY_TOKEN`
2. Klik **Verify and Save**, pastikan endpoint mengembalikan challenge token dengan HTTP `200`.
3. Subscribe field: **`messages`**.

---

## 4. Pendaftaran *Utility Message Templates* (Patuh Meta Section 4.7)
Seluruh pesan proaktif di luar jendela layanan 24 jam wajib memakai template kategori **UTILITY** yang disetujui Meta, serta bebas dari fitur AI chatbot umum (*open-domain LLM*):

| Kode Template di Kulakan | Kategori Meta | Isi Ringkas yang Diajukan |
|---|---|---|
| `kulakan_expiry_alert` | Utility | Peringatan batch bahan mendekati kedaluwarsa (`{{1}}` bahan, batch `{{2}}`, sisa `{{3}}`, tanggal `{{4}}`) + arahan cek menu Pakai Dulu di Web. |
| `kulakan_low_stock_alert` | Utility | Pengingat stok bahan di bawah batas minimum (`{{1}}`, sisa `{{2}}`, rekomendasi belanja `{{3}}`). |
| `kulakan_shipment_received` | Utility | Konfirmasi penerimaan fisik pengiriman konsinyasi supplier (`{{1}}` nomor pengiriman, status `{{2}}`, tautan tracking Portal Pemasok). |

---

## 5. Pengujian End-to-End Live (Pasca-Konfigurasi)

### A. Sisi Pemilik UMKM
1. Buka `/settings` → **Kanal WhatsApp Ops**, tautkan nomor WhatsApp pemilik (`+628...`) dan verifikasi status terhubung.
2. Kirim pesan teks `STOK`, `KEDALUWARSA`, `BELANJA`, dan `RINGKASAN` dari aplikasi WhatsApp nyata ke nomor Kulakan → pastikan balasan sesuai data toko dan tercatat di `whatsapp_usage_records` dengan kategori `service` (gratis dlm 1.000/bulan).
3. Kirim pesan umum di luar domain operasional (mis. *"Buatkan resep nasi goreng enak"*) → pastikan bot menolak secara sopan sesuai *allowlist* kebijakan Meta Section 4.7.
4. Kirim **1 foto nota belanja** via WhatsApp → verifikasi 2-step Graph API *media download* berjalan → cek halaman `/ocr` di Web memastikan *draft* `WhatsAppReceiptIntake` muncul dan masuk ke alur HITL pemilik.

### B. Sisi Supplier Konsinyasi (Opsional)
1. Pemilik UMKM memverifikasi nomor WhatsApp supplier (`POST /api/v1/suppliers/{id}/whatsapp-verify` atau lewat halaman `/suppliers`).
2. Supplier mengirim rincian pengiriman barang dari nomor WhatsApp terverifikasi → terima ringkasan konfirmasi → balas **`YA`** → verifikasi **Batch Delivery QR** dan tautan `/supplier-portal/shipments/{batch_qr_code}` diterima, serta pengiriman tercatat `Menunggu Diterima` (stok belum bertambah sampai diterima fisik oleh UMKM).

### C. Verifikasi Guard Kuota & Biaya
1. Uji pengaturan batas bulanan pada `whatsapp_store_quotas` (`PUT /api/v1/whatsapp/quota`) dan pastikan pesan *Utility* proaktif tertahan saat kuota bulanan toko tercapai agar tagihan Meta tetap terkendali.
