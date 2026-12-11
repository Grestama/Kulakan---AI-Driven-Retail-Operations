# Kulakan — Google Authentication & Account Management Setup Guide (Phase 14)

Dokumentasi ini menjelaskan arsitektur, konfigurasi Google Cloud Console, variabel environment, migrasi database, alur keamanan, serta panduan troubleshooting untuk **Google Authentication (OpenID Connect / Google Identity Services)** pada platform Kulakan.

> **Status Konfigurasi Saat Ini:** Seluruh fondasi backend, frontend, migrasi database, dan pengujian otomatis telah diimplementasikan. **Login Google production belum aktif** sampai Anda mengisi `GOOGLE_CLIENT_ID` (dan opsional `GOOGLE_CLIENT_SECRET` + `GOOGLE_REDIRECT_URI` untuk *redirect flow*) dari Google Cloud Console. Jangan pernah menaruh credential palsu atau commit file `.env` ke Git.

---

## 1. Arsitektur Autentikasi

Prinsip utama: **`One Google Identity (sub) → One Verified Kulakan Account → Role-Based Experience`**.

Kulakan **memperluas** sistem autentikasi FastAPI yang sudah ada (bukan membangun layanan autentikasi kedua):

- **Identity Provider (IdP):** Google OpenID Connect (`openid`, `email`, `profile` — scope minimum; **tidak** meminta akses Gmail, Drive, atau Calendar).
- **Verifikasi Token Backend:** `PyJWT` (`pyjwt[crypto]` + `cryptography`) memverifikasi signature **RS256** terhadap Google JWKS resmi (`https://www.googleapis.com/oauth2/v3/certs`) beserta `iss`, `aud`/`azp`, `exp`, `iat`, `nonce`, `email_verified=true`, dan pencegahan *replay* (`id_token_jti`).
- **Session & Token Kulakan:** Tetap memakai `UserSession` di database, **opaque rotating `RefreshToken`** (hash SHA-256) pada cookie `HttpOnly` (`kulakan_refresh_token`), **proteksi CSRF double-submit + Origin check** (`kulakan_csrf_token` / `X-CSRF-Token`), serta **JWT Access Token jangka pendek** (15 menit, disimpan hanya di memori frontend — **tidak pernah** di `localStorage`).
- **Dual Flow Support:**
  1. **Google Identity Services (GIS) ID Token Flow:** `POST /api/v1/auth/google/verify` (membutuhkan `GOOGLE_CLIENT_ID`).
  2. **OAuth 2.0 Authorization Code + PKCE (`S256`) + `state` + `nonce` Redirect Flow:** `GET /api/v1/auth/google/start` → `GET /api/v1/auth/google/callback` (membutuhkan `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, dan `GOOGLE_REDIRECT_URI`).
- **Backward Compatibility:** Autentikasi email + password (`Argon2id`) tetap dipertahankan untuk akun toko/kasir/admin yang sudah ada serta untuk verifikasi *account linking*.

---

## 2. Relasi Database & Migrasi

Migrasi additive reversible tersedia di `backend/migrations/versions/20261207_0011_phase14_google_auth_and_identities.py` (revisi `20261207_0011`, setelah `20261205_0010`).

| Tabel | Peran | Atribut Kunci |
| :--- | :--- | :--- |
| `users` | Akun internal Kulakan | `id`, `store_id`, `email`, `full_name`, `password_hash` *(nullable untuk akun Google-only)*, `role`, `account_status` (`active`/`pending`/`suspended`/`disabled`), `is_active`, `email_verified`, `avatar_url`, `last_login_at`, `created_at` |
| `user_auth_identities` | Identitas login eksternal (terpisah dari `users`) | `user_id` (FK `users.id`), `provider` (`'google'`), `provider_subject` (Google `sub`, **unique per provider**), `provider_email`, `provider_email_verified`, `provider_display_name`, `provider_avatar_url`, `linked_at`, `last_authenticated_at` |
| `oauth_auth_challenges` | Penyimpanan token sementara *single-use* (hash SHA-256) | `challenge_type` (`oauth_state`, `google_onboarding`, `google_account_link`, `id_token_jti`), `token_hash` (unique), `payload_json`, `expires_at`, `consumed_at` |
| `stores` | Tenant toko UMKM | `id`, `name`, `status`, `timezone` |
| `suppliers` | Profil mitra pemasok | `id`, `store_id`, `user_id` *(unique 1-to-1 ke `users.id`)*, `supplier_code`, `email`, `qr_code_id`, `qr_is_active` |

> **Pemisahan Data Google vs Internal:** Kolom `provider_*` pada `user_auth_identities` menyimpan snapshot asli dari Google, sedangkan `users.full_name` & `users.email` adalah profil internal Kulakan. Pergantian email pada akun Google tidak membuat akun duplikat karena lookup selalu menggunakan `(provider='google', provider_subject=sub)`.

### Menjalankan Migrasi Database

```bash
cd backend
alembic upgrade head
```

*(Jalankan hanya terhadap database target yang Anda maksudkan setelah memastikan `DATABASE_URL` / `DATABASE_DIRECT_URL` benar.)*

---

## 3. Panduan Setup Google Cloud Console (Manual)

1. **Buat atau pilih project** di [Google Cloud Console](https://console.cloud.google.com/).
2. Buka menu **APIs & Services → Google Auth Platform** (sebelumnya *OAuth consent screen*).
3. **Konfigurasi Branding & Consent Screen:**
   - App name: `Kulakan`
   - User support email & Developer contact email: email resmi tim/admin Anda.
   - Audience: pilih **External** (tambahkan *Test users* selama mode *Testing* sebelum *Publish*).
   - Scopes (minimum): **`openid`**, **`.../auth/userinfo.email`**, **`.../auth/userinfo.profile`**.
   - Jangan menambahkan scope Gmail, Drive, Calendar, atau layanan Google lainnya.
4. Buka **Clients → Create OAuth Client ID**:
   - Application type: **Web application**
   - Name: misalnya `Kulakan Web (Development)` *(buat client terpisah untuk staging/production)*.
5. **Tambahkan Authorized JavaScript Origins** *(wajib untuk tombol resmi Google Identity Services)*:
   - Development lokal:
     - `http://localhost:3000`
     - `http://localhost` *(opsional jika diuji tanpa port spesifik)*
   - Production: tambahkan origin `https://<DOMAIN_PRODUKSI_ANDA>` **setelah domain resmi tersedia** (jangan mengarang domain placeholder).
6. **Tambahkan Authorized Redirect URIs** *(wajib jika mengaktifkan OAuth Authorization Code redirect flow)*:
   - Development lokal:
     - `http://localhost:8000/api/v1/auth/google/callback`
   - Production:
     - `https://<API_DOMAIN_ANDA>/api/v1/auth/google/callback`
     - *(atau `https://<DOMAIN_PRODUKSI_ANDA>/api/v1/auth/google/callback` jika menggunakan same-origin proxy `INTERNAL_API_ORIGIN`)*
7. Simpan client dan salin **Client ID** serta **Client Secret**.
8. Tempelkan credential **hanya** ke file `.env` lokal / secret manager server (lihat bagian 4). **Jangan** pernah menaruh `GOOGLE_CLIENT_SECRET` di `frontend/.env.local` atau variabel `NEXT_PUBLIC_*`.

---

## 4. Variabel Environment

### Backend (`backend/.env` — lihat `backend/.env.example`)

| Variabel | Wajib | Contoh Lokal | Keterangan |
| :--- | :--- | :--- | :--- |
| `APP_BASE_URL` | Ya | `http://localhost:3000` | URL dasar frontend untuk redirect callback OAuth (`https://` wajib di production) |
| `GOOGLE_OAUTH_ENABLED` | Opsional | `true` | Saklar utama fitur Google Auth |
| `GOOGLE_CLIENT_ID` | **Menunggu Credential** | *(kosong)* | OAuth 2.0 Web Client ID dari Google Cloud Console |
| `GOOGLE_CLIENT_SECRET` | **Opsional / Redirect Flow** | *(kosong)* | **Khusus backend (rahasia!)** — wajib hanya untuk `GET /auth/google/start` & `/callback` |
| `GOOGLE_REDIRECT_URI` | Opsional / Redirect Flow | `http://localhost:8000/api/v1/auth/google/callback` | Harus sama persis dengan Authorized Redirect URI di Google Cloud Console (`https://` wajib di production) |
| `GOOGLE_UMKM_SELF_SIGNUP_STATUS` | Opsional | `active` | Status awal pendaftaran mandiri Pemilik Toko UMKM baru: `active` atau `pending` |
| `GOOGLE_AUTH_RATE_LIMIT_PER_MINUTE` | Opsional | `20` | Batas permintaan per IP per menit pada endpoint Google Auth |
| `GOOGLE_PENDING_TOKEN_TTL_MINUTES` | Opsional | `15` | Masa berlaku token kelanjutan onboarding / account linking *single-use* |

### Frontend (`frontend/.env.local` — lihat `frontend/.env.example`)

| Variabel | Wajib | Keterangan |
| :--- | :--- | :--- |
| `NEXT_PUBLIC_GOOGLE_CLIENT_ID` | **Menunggu Credential** | Public OAuth Web Client ID *(juga diambil otomatis dari `GET /api/v1/auth/google/config` jika backend sudah dikonfigurasi)* |

> **Keamanan:** `frontend` tidak pernah membaca atau menyimpan `GOOGLE_CLIENT_SECRET`.

---

## 5. Ringkasan Endpoint Backend (`/api/v1/auth/*` & `/api/v1/users/*`)

| Method & Path | Akses | Fungsi |
| :--- | :--- | :--- |
| `GET /api/v1/auth/google/config` | Publik | Mengembalikan status aktivasi, public `client_id`, `redirect_flow_enabled`, dan scope minimum |
| `POST /api/v1/auth/google/verify` | Publik (rate-limited) | Memverifikasi Google ID Token (RS256 JWKS), mencegah replay, lalu login / minta onboarding / minta account linking terverifikasi |
| `GET /api/v1/auth/google/start` | Publik (rate-limited) | Memulai OAuth 2.0 Authorization Code + PKCE (`S256`) + `state` cookie `HttpOnly` + `nonce` |
| `GET /api/v1/auth/google/callback` | Publik | Validasi `state`, tukar `code` di server, verifikasi `id_token` + `nonce`, set cookie sesi `HttpOnly`, redirect aman ke frontend |
| `POST /api/v1/auth/google/link-existing` | Publik (rate-limited) | Menghubungkan akun Google ke akun lama **hanya** setelah verifikasi password Argon2id + `continuation_token` *single-use* |
| `POST /api/v1/auth/google/onboarding/umkm` | Publik (rate-limited) | Membuat `Store` baru + `User(role='store_owner')` + `UserAuthIdentity` secara atomik (menolak injeksi field `role`/`store_id`) |
| `POST /api/v1/auth/google/onboarding/supplier` | Publik (rate-limited) | Menghubungkan akun Google baru ke profil `Supplier` via QR aktif yang valid (lihat Bagian 6) |
| `GET /api/v1/auth/me` | Authenticated | Profil ringkas & permission aktif pengguna |
| `GET /api/v1/auth/me/profile` | Authenticated | Profil lengkap memisahkan data internal Kulakan vs identitas Google tertaut |
| `PATCH /api/v1/auth/me/profile` | Authenticated | Ubah `full_name` internal yang diizinkan (email Google, role, status & supplier ID **terkunci**) |
| `POST /api/v1/auth/me/identities/google` | Authenticated | Tautkan akun Google terverifikasi ke sesi akun yang sedang aktif |
| `GET /api/v1/auth/me/sessions` | Authenticated | Daftar sesi login aktif milik sendiri |
| `POST /api/v1/auth/me/sessions/{id}/revoke` | Authenticated | Cabut sesi tertentu milik sendiri |
| `PATCH /api/v1/users/{id}/status` | Owner / System Admin | Kelola `account_status` (`active`, `pending`, `suspended`, `disabled`) & setujui akun pemasok tertunda (`link_supplier_id` opsional) |

---

## 6. Aturan Onboarding, Role Assignment & Supplier QR Linking

1. **Zero Silent Account Merging:** Jika email Google cocok dengan akun lokal lama yang belum tertaut ke Google, sistem **tidak** otomatis menggabungkan akun. Pengguna wajib membuktikan kepemilikan akun lama dengan kata sandi Kulakan (`link-existing`) atau menautkan dari halaman **Profil & Akun** setelah login.
2. **Pemilik Toko (UMKM):** Boleh mendaftar mandiri via *Continue with Google* → mengisi **Nama Lengkap** & **Nama Toko** (opsional zona waktu). Role `store_owner` ditetapkan langsung oleh backend (request tidak boleh mengirim `role`).
3. **Kasir & Administrator Toko:** **Tidak pernah** dapat memilih role sendiri dari registrasi publik. Akun dibuat/dikelola oleh Pemilik Toko yang berwenang di **Pengaturan → Pengguna**.
4. **Mitra Pemasok (Supplier QR → Google Auth → Linking):**
   - QR `KULAKAN:SUPPLIER:V1:...` yang dicabut (`revoked`), tidak terdaftar, milik pemasok nonaktif, atau QRIS pembayaran **ditolak**.
   - Profil pemasok yang sudah tertaut ke akun lain **ditolak** (`409 CONFLICT`).
   - Jika Pemilik Toko **sudah mendaftarkan email pemasok** (`supplier.email`):
     - Email Google **cocok** → akun `supplier` langsung `active`, tertaut ke `supplier.user_id`, dicatat di `audit_logs`, dan masuk ke `/supplier-portal`.
     - Email Google **berbeda** → **ditolak (`403 FORBIDDEN`)** untuk mencegah pembajakan kartu QR fisik.
   - Jika Pemilik Toko **belum mengisi email pemasok**:
     - Akun dibuat berstatus **`pending`** (`is_active=false`, belum menautkan `supplier.user_id`) hingga Pemilik Toko menyetujuinya secara eksplisit.
   - Pada login berikutnya, supplier yang sudah tertaut **langsung masuk** ke `/supplier-portal` tanpa mengulang proses linking.

---

## 7. Manajemen Sesi, Login, Logout & Routing

- **Cookie `HttpOnly`:** Refresh token tidak dapat dibaca JavaScript (`HttpOnly=true`, `SameSite=lax`, `Path=/api/v1/auth`, `Secure=true` otomatis di staging/production).
- **CSRF Double-Submit:** Refresh & logout memverifikasi `Origin`/`Referer` + kesamaan cookie `kulakan_csrf_token` dengan header `X-CSRF-Token`.
- **Token Replay Detection:** Refresh token yang sudah dipakai ulang akan mencabut seluruh `UserSession`; Google ID token yang dikirim ulang akan ditolak (`GOOGLE_TOKEN_REPLAYED`).
- **Routing per Peran:**
  - `store_owner` / `store_admin` → `/dashboard`
  - `cashier` → `/pos`
  - `supplier` → `/supplier-portal` (gerbang QR: `/supplier-portal/qr`)
  - `system_admin` → `/platform`
  - Pengaturan akun & profil semua peran toko → `/account` (dan tab **Akun Saya** di `/settings`); pemasok di tab **06. Profil & QR**.

---

## 8. Troubleshooting

| Gejala | Penyebab Umum | Solusi |
| :--- | :--- | :--- |
| Tombol Google menampilkan status *"Belum dikonfigurasi"* | `GOOGLE_CLIENT_ID` belum diisi di `backend/.env` | Isi `GOOGLE_CLIENT_ID` (dan `NEXT_PUBLIC_GOOGLE_CLIENT_ID`), lalu restart server |
| Popup Google error `origin_mismatch` | Origin browser tidak terdaftar di Google Cloud Console | Tambahkan `http://localhost:3000` (atau domain HTTPS resmi) pada *Authorized JavaScript origins* |
| Error `redirect_uri_mismatch` pada redirect flow | `GOOGLE_REDIRECT_URI` berbeda 1 karakter dengan Google Console | Samakan persis skema, host, port, dan path (`/api/v1/auth/google/callback`) |
| `Cross-Origin-Opener-Policy` warning di konsol | Header COOP terlalu ketat | `frontend/next.config.ts` sudah menyetel `Cross-Origin-Opener-Policy: same-origin-allow-popups` |
| Error `403 SUPPLIER_EMAIL_VERIFICATION_REQUIRED` | Email Google berbeda dari email yang didaftarkan Pemilik Toko | Minta Pemilik Toko memperbarui email pada profil pemasok atau login dengan akun Google yang sesuai |
| Error `403 ACCOUNT_PENDING_APPROVAL` | Akun baru menunggu persetujuan | Pemilik Toko menyetujui akun melalui **Pengaturan → Pengguna** (`PATCH /api/v1/users/{id}/status`) |
| Error `401 GOOGLE_TOKEN_REPLAYED` | ID token yang sama dikirim ulang dua kali | Ulangi klik **Continue with Google** untuk memperoleh token baru |
| Error `503` saat validasi JWKS | Backend tidak bisa menjangkau `www.googleapis.com` | Pastikan akses keluar HTTPS port 443 ke `https://www.googleapis.com/oauth2/v3/certs` tersedia |
