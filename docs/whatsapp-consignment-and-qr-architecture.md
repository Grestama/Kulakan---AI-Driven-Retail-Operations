# Arsitektur Aktivasi Supplier Invite-Only, Pemisahan 4 QR, Chatbot WhatsApp Dual-Mode & Penerimaan Barang Konsinyasi (Phase 15)

Dokumen ini menjelaskan arsitektur keamanan, model data, endpoint API, dan alur bisnis Phase 15 yang dibangun di atas sistem Role-Based Experience (Phase 13) dan Google OIDC (Phase 14).

---

## 1. Pemisahan Tegas 4 Jenis QR (`backend/app/integrations/qr/codes.py`)

Keempat jenis QR pada Kulakan **tidak boleh saling menggantikan**:

| Jenis QR | Format Payload | Tujuan | Pembatasan Keamanan |
| :--- | :--- | :--- | :--- |
| **1. Supplier Identity QR** | `KULAKAN:SUPPLIER:V1:<24..80 urlsafe>` | Identifikasi mitra & verifikasi kartu oleh pemasok yang sudah aktif | **Bukan** kredensial login dan **dilarang** untuk membuat/mengaktifkan akun baru (`403 SUPPLIER_IDENTITY_QR_NOT_ACTIVATION`). |
| **2. Supplier Activation QR** | `KULAKAN:ACTIVATE:V1:<32..96 urlsafe>` | Undangan resmi dari UMKM untuk aktivasi akun Google supplier baru | Sekali pakai (`used`), memiliki `expires_at`, dapat dicabut (`revoked`), disimpan sebagai hash SHA-256 (`token_hash`). |
| **3. Batch Delivery QR** | `KULAKAN:BATCH:V1:<24..80 urlsafe>` | Identifikasi pengiriman batch konsinyasi & pemindaian serah terima barang | Tidak pernah membuka akses finansial langsung (`supplier-portal/shipments/[batchCode]` mewajibkan login Google + kepemilikan `supplier_id`). |
| **4. QRIS Pembayaran** | EMVCo `000201...` / `QRIS:*` / `*MIDTRANS*` | Pembayaran pelanggan di kasir POS | Ditolak otomatis di seluruh pemindai QR pemasok, aktivasi, maupun batch konsinyasi. |

Token QR Kulakan hanya berisi pengenal acak kriptografis (`secrets.token_urlsafe`), tanpa membocorkan database UUID, nomor telepon, email, atau data keuangan.

---

## 2. Pendaftaran & Aktivasi Supplier Invite-Only

- Halaman login umum (`/login`) hanya mengizinkan registrasi mandiri untuk **Pemilik Toko UMKM** (`allowed_onboarding_flows = ["umkm_owner"]`). Tab registrasi supplier pada `/login` telah dihapus.
- Endpoint lama `POST /api/v1/auth/google/onboarding/supplier` ditutup (`403 SUPPLIER_INVITATION_REQUIRED`).
- Alur resmi aktivasi supplier baru:
  1. UMKM menerbitkan undangan via `POST /api/v1/suppliers/{supplier_id}/activation-invitations` (menghasilkan QR `KULAKAN:ACTIVATE:V1:<token>` + tautan `/supplier-portal/activate?token=<token>` sekali tampil).
  2. Mitra membuka `/supplier-portal/activate` (resolusi pratinjau aman via `POST /api/v1/suppliers/activation/resolve` tanpa membocorkan PII).
  3. Mitra menyelesaikan `Continue with Google` lalu mengirim `POST /api/v1/auth/google/activate-supplier`:
     - Jika `invited_email` (atau `supplier.email`) cocok dengan email Google terverifikasi → akun langsung aktif dan terhubung 1-ke-1 dengan profil mitra.
     - Jika email undangan tidak dibatasi → akun berstatus `pending` (`pending_supplier_id`) menunggu konfirmasi Pemilik Toko.
     - Jika email tidak cocok → ditolak `403 SUPPLIER_EMAIL_VERIFICATION_REQUIRED`.
  4. Undangan langsung ditandai `used` (tidak dapat dipakai ulang).

---

## 3. Dual-Mode WhatsApp Delivery Chatbot

Kedua mode berjalan di atas **pipeline bisnis yang sama** (`WhatsAppBotService`):

- **Mode Demo (`WHATSAPP_MODE=demo`, default lokal/pengujian):**
  - Diakses UMKM melalui tab **Simulator WhatsApp** di `/consignment` (`POST /api/v1/whatsapp/demo/simulate`, `/demo/history`, `/demo/reset`).
  - Isolasi ketat: `channel_mode = "demo"`, `signature_verified = false` (ditegakkan oleh DB check constraint), `is_demo = true`, nomor batch berawalan `DEMO-SHP-...`.
  - Mengonfirmasi penerimaan shipment demo hanya mengisi `demo_inventory_preview_json` dan **tidak pernah** menulis `consignment_receipts`, `inventory_batches`, atau `stock_movements`.
- **Mode Produksi (`WHATSAPP_MODE=production`):**
  - `GET /api/v1/whatsapp/webhook` melayani tantangan verifikasi Meta Cloud API (`hub.mode=subscribe`, `hub.verify_token`).
  - `POST /api/v1/whatsapp/webhook` memverifikasi header `X-Hub-Signature-256` menggunakan HMAC-SHA256 atas **raw HTTP body bytes** dengan `WHATSAPP_APP_SECRET`, serta menerapkan idempoten berdasarkan `provider_message_id`.
  - Identitas pengirim WhatsApp **hanya** diambil dari field terverifikasi webhook (`from`), lalu dicocokkan terhadap `suppliers.whatsapp_phone_e164` yang sudah berstatus `whatsapp_phone_verified = true`.
  - **Konfirmasi 2 Langkah:** Pesan pengiriman diparsing terhadap katalog produk aktif milik mitra. Pesan ambigu atau produk tidak dikenal hanya memicu klarifikasi dan **tidak** membuat shipment. Setelah ringkasan disetujui (`YA`), barulah dibuat `ConsignmentShipment(status="awaiting_receipt")` + **Batch Delivery QR**.

---

## 4. Penerimaan Fisik Barang & Integritas Inventori FEFO

1. Petugas UMKM memindai **Batch Delivery QR** (`POST /api/v1/consignment/shipments/scan`) pada tab **Pengiriman Batch QR** di `/consignment`.
2. Petugas memeriksa jumlah fisik diterima (`accepted_quantity`), rusak (`damaged_quantity`), ditolak (`rejected_quantity`), penggantian produk katalog (`received_product_id`), dan status kedaluwarsa (`known`, `unknown_needs_inspection`, `no_expiry` → dipetakan ke `not_applicable` pada `ConsignmentReceiptItem`).
3. Konfirmasi `POST /api/v1/consignment/shipments/{id}/accept` pada batch non-demo bersifat **idempoten**, hanya memposting baris dengan `accepted_quantity > 0` ke `ConsignmentReceipt` terkonfirmasi dan `InventoryReceivingService.post_confirmed_receipt_in_tx` untuk menghasilkan `InventoryBatch` FEFO & `StockMovement`.
4. Penolakan (`POST /api/v1/consignment/shipments/{id}/reject`) mengubah status ke `rejected` tanpa menulis stok maupun bagi hasil.
5. Setiap langkah tercatat di `consignment_shipment_revisions` dan `audit_logs`.

---

## 5. Konfigurasi Meta Cloud API untuk Produksi

Tambahkan variabel berikut hanya pada `backend/.env` server produksi (jangan pernah diekspos ke `NEXT_PUBLIC_*`):

```env
WHATSAPP_MODE=production
WHATSAPP_DEMO_MODE_ENABLED=false
WHATSAPP_CLOUD_API_BASE_URL=https://graph.facebook.com/v21.0
WHATSAPP_PHONE_NUMBER_ID=<phone-number-id-meta>
WHATSAPP_BUSINESS_ACCOUNT_ID=<waba-id-meta>
WHATSAPP_ACCESS_TOKEN=<system-user-permanent-token>
WHATSAPP_VERIFY_TOKEN=<random-verify-token-32-chars>
WHATSAPP_APP_SECRET=<meta-app-secret>
```
