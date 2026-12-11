# Phase R1 — Production Rollout & Staging Verification Checklist (Kulakan)

**Tujuan:** Panduan operasional langkah demi langkah bagi operator/DBA untuk mempromosikan konfigurasi Kulakan dari lingkungan lokal/SQLite ke **Supabase PostgreSQL (Staging/Production)** dengan RLS aktif (64 tabel), private object storage, Google OAuth produksi, dan kepatuhan retensi data UU PDP.

> **Penting:** Jangan menjalankan migrasi atau skrip RLS ke database produksi sebelum **staging verification** dan **manual backup snapshot** selesai dilakukan.

---

## 1. Pra-Syarat Backup & Kredensial
1. Buat **manual database backup / Point-in-Time Snapshot** di Supabase Dashboard sebelum menjalankan perubahan skema apa pun.
2. Pastikan dua *connection string* PostgreSQL tersedia:
   - `DATABASE_URL`: Session Pooler / Direct connection runtime dengan `sslmode=require`.
   - `DATABASE_DIRECT_URL`: Direct connection port `5432` untuk Alembic migration.

---

## 2. Terapkan Skema Alembic (`0001` → `0019`) & Verifikasi RLS 64 Tabel

Jalankan dari direktori `backend/` dengan virtual environment aktif:

```powershell
# 1. Periksa posisi migrasi saat ini
.\.venv\Scripts\alembic.exe current

# 2. Terapkan seluruh migrasi hingga 0019 (Phase 12-14 traceability, priorities, WA receipt intake)
.\.venv\Scripts\alembic.exe upgrade head

# 3. Verifikasi head berada di 20261209_0019
.\.venv\Scripts\alembic.exe current
```

Setelah migrasi berhasil:
1. Buka **Supabase SQL Editor** (atau `psql` menggunakan role pemilik database).
2. Jalankan isi skrip `infra/deployment/supabase-rls-baseline.sql` secara penuh.
3. Verifikasi seluruh **64 tabel** (`alembic_version` + 63 tabel operasional) memiliki `rowsecurity = true` dan hak akses `anon`/`authenticated` dicabut:
   ```sql
   SELECT tablename, rowsecurity
   FROM pg_tables
   WHERE schemaname = 'public'
   ORDER BY tablename;
   ```
4. Lakukan **uji isolasi multi-tenant**: buat/gunakan 2 akun toko berbeda (`Toko A` dan `Toko B`) di staging dan pastikan endpoint `/api/v1/inventory/batches`, `/api/v1/purchases`, dan `/api/v1/suppliers/me/portal` tidak pernah membocorkan data lintas toko.

---

## 3. Private Object Storage (`STORAGE_PROVIDER=s3`)

Di lingkungan `staging`/`production`, `STORAGE_PROVIDER=local` **dilarang**:
1. Buat bucket privat di Supabase Storage / S3-compatible object storage (misal: `kulakan-documents-private`, Public access = **OFF**).
2. Konfigurasikan variabel environment backend:
   ```env
   STORAGE_PROVIDER=s3
   STORAGE_ENDPOINT_URL=https://<project-ref>.supabase.co/storage/v1/s3
   STORAGE_REGION=ap-southeast-1
   STORAGE_BUCKET_NAME=kulakan-documents-private
   STORAGE_ACCESS_KEY_ID=<s3-access-key>
   STORAGE_SECRET_ACCESS_KEY=<s3-secret-key>
   STORAGE_USE_PATH_STYLE=true
   STORAGE_PRESIGNED_URL_EXPIRE_SECONDS=300
   ```
3. Uji unggah satu foto nota via `/api/v1/ocr/documents` dan pastikan URL publik langsung mengembalikan HTTP 403/404 sedangkan preview berautentikasi memakai *presigned URL* jangka pendek.

---

## 4. Google OAuth 2.0 & Konfigurasi Domain HTTPS Produksi

1. Di **Google Cloud Console → OAuth 2.0 Client**:
   - **Authorized JavaScript origins:** `https://<domain-frontend-anda>`
   - **Authorized redirect URIs:** `https://<domain-api-anda>/api/v1/auth/google/callback`
2. Setel environment backend:
   ```env
   APP_ENV=production
   DEBUG=false
   APP_BASE_URL=https://<domain-frontend-anda>
   CORS_ORIGINS=https://<domain-frontend-anda>
   GOOGLE_OAUTH_ENABLED=true
   GOOGLE_CLIENT_ID=<client-id>
   GOOGLE_CLIENT_SECRET=<client-secret>
   GOOGLE_REDIRECT_URI=https://<domain-api-anda>/api/v1/auth/google/callback
   REFRESH_COOKIE_SECURE=true
   ```
3. Uji alur login Google untuk peran `store_owner` dan aktivasi undangan QR untuk peran `supplier`.

---

## 5. Kebijakan Retensi Data & Kepatuhan UU PDP

1. Tetapkan kode kebijakan retensi dokumen nota yang telah disetujui pengelola bisnis pada `.env`:
   ```env
   OCR_RETENTION_POLICY_CODE=ID-KULAKAN-OCR-365D
   VOICE_RETAIN_RAW_AUDIO=false
   ```
2. Verifikasi endpoint `GET /api/v1/system/privacy-disclosure` menampilkan kategori data, pemroses pihak ketiga, serta kontak penghapusan/koreksi data.
3. Jalankan uji berkala *restore* dari snapshot Supabase ke proyek staging terpisah untuk memverifikasi keutuhan tabel transaksi, batch inventori, dan ledger `stock_movements`.

---

## 6. Gate Pemeriksaan Akhir Pasca-Deploy Staging
- `GET /health` → `200 OK` (`{"status": "alive"}`)
- `GET /ready` → `200 OK` (`{"status": "ready"}`, database terhubung tanpa menjalankan AI saat startup)
- `GET /api/v1/system/capabilities` (dengan bearer token) → mencerminkan status jujur `ocr`, `whatsapp`, `qris_payment`, `google_auth`, dan `storage.provider == "s3"`.
