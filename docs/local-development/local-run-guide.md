# Local Development Run Guide — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Target Pembaca:** Pengembang baru atau anggota tim yang pertama kali membuka repository Kulakan dan ingin menjalankan frontend + backend secara lokal di komputer sendiri **tanpa menjalankan model AI otomatis maupun menghabiskan token AI**.

> **Catatan Lingkungan Utama:** Panduan ini memprioritaskan **Windows PowerShell** (sesuai lingkungan pengembangan aktual repositori) serta menyertakan alternatif **macOS / Linux (`bash`/`zsh`)** di setiap tahap penting.

---

## 1. Prerequisites (Prasyarat Software)

| Software | Versi Minimum (Repositori Aktual) | Versi Terverifikasi di Host | Cara Memverifikasi |
| :--- | :--- | :--- | :--- |
| **Python** | `>= 3.11` (`backend/pyproject.toml`) | `Python 3.13.5` | `python --version` |
| **Node.js** | `>= 20.x` (`frontend/README.md`) | `v24.15.0` | `node --version` |
| **npm** *(package manager aktual)* | `>= 10.x` (`package-lock.json`) | `11.12.1` | `npm --version` |
| **Git** | `>= 2.x` | `2.54.0` | `git --version` |
| **Database** | **Supabase PostgreSQL (dev project)** atau **PostgreSQL 16 lokal** *(alternatif cepat tanpa server DB: **SQLite lokal** `sqlite:///./kulakan_dev.db` — didukung penuh oleh SQLAlchemy & Alembic untuk dev lokal)* | SQLite & Alembic verified | `psql --version` *(opsional jika memakai PostgreSQL lokal)* |
| **Docker Desktop** *(opsional)* | Hanya jika ingin menjalankan `infra/local/docker-compose.yml` | *(Tidak wajib untuk native run)* | `docker --version` |
| **Browser** | Google Chrome, Microsoft Edge, atau Firefox versi terbaru | Chromium verified | — |

---

## 2. Clone Repository

Repository lokal saat ini belum memiliki URL remote Git yang terdaftar (`git remote -v` kosong). Jika Anda mengunduh dari remote Git tim Anda, ganti placeholder `<REPOSITORY_URL>` berikut:

```powershell
# Windows PowerShell (atau bash/zsh)
git clone <REPOSITORY_URL> Kulakan-ProductWeb
cd Kulakan-ProductWeb
```

Jika folder repositori sudah tersedia di komputer Anda, cukup buka terminal dan masuk ke direktori root proyek:

```powershell
cd "c:\path\to\Kulakan-ProductWeb"
```

---

## 3. Environment Setup (Frontend & Backend)

### 3.1. Lokasi Template `.env.example`
- Backend: `backend/.env.example`
- Frontend: `frontend/.env.example`

> **Aturan Keamanan:** Jangan pernah memasukkan secret asli ke source code, jangan commit `.env` atau `.env.local` (keduanya sudah diabaikan oleh `.gitignore`), dan jangan pernah menaruh kredensial backend ke variabel `NEXT_PUBLIC_*`.

### 3.2. Membuat File `.env` Backend
**Windows PowerShell:**
```powershell
Copy-Item backend\.env.example backend\.env
```
**macOS / Linux:**
```bash
cp backend/.env.example backend/.env
```

Buka `backend/.env` dan sesuaikan variabel inti berikut untuk development lokal:

- **Wajib (Core Backend):**
  - `APP_ENV=development`
  - `DEBUG=true`
  - `CORS_ORIGINS=http://localhost:3000`
  - `SECRET_KEY=<isi-string-acak-lokal-minimal-32-karakter>` *(buat cepat via `python -c "import secrets; print(secrets.token_urlsafe(32))"`)*
  - `DATABASE_URL` — pilih salah satu database development (JANGAN pernah arahkan ke production!):
    - **Opsi 1 (Supabase Dev / PostgreSQL Lokal):** `postgresql+psycopg://postgres:<dev-password>@db.<dev-ref>.supabase.co:5432/postgres?sslmode=require` *(atau `postgresql+psycopg://kulakan_dev:<dev-pw>@localhost:5432/kulakan_dev`)*
    - **Opsi 2 (Cepat Tanpa Instalasi PostgreSQL — SQLite Lokal Dev):** `sqlite:///./kulakan_dev.db`
- **Storage & Payment (Aman untuk Lokal):**
  - `STORAGE_PROVIDER=local` *(menyimpan unggahan nota sementara secara privat di disk lokal)*
  - `MIDTRANS_PROVIDER=mock` dan `MIDTRANS_ENVIRONMENT=sandbox` *(untuk uji lokal tanpa transaksi nyata; ganti `MIDTRANS_PROVIDER=midtrans` + isi `MIDTRANS_SERVER_KEY` & `MIDTRANS_SIGNATURE_SECRET_KEY` Sandbox hanya jika ingin menguji Midtrans Sandbox live)*
- **Kebijakan AI (WAJIB Nonaktif Secara Default):**
  - `AI_INFERENCE_ENABLED=false` *(biarkan `false` agar startup & pemakaian lokal tidak memanggil model AI atau menghabiskan token)*
  - `SPEECH_API_KEY=` *(biarkan kosong)*
  - `OCR_API_BASE_URL=` *(biarkan kosong)*
  - `NLU_PROVIDER=rule_based`

### 3.3. Membuat File `.env.local` Frontend
**Windows PowerShell:**
```powershell
Copy-Item frontend\.env.example frontend\.env.local
```
**macOS / Linux:**
```bash
cp frontend/.env.example frontend/.env.local
```

Pastikan isi `frontend/.env.local`:
```env
NEXT_PUBLIC_APP_NAME=Kulakan
NEXT_PUBLIC_APP_ENV=development
NEXT_PUBLIC_APP_URL=http://localhost:3000
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
NEXT_PUBLIC_API_TIMEOUT_MS=15000
NEXT_PUBLIC_CSRF_COOKIE_NAME=kulakan_csrf_token
NEXT_PUBLIC_CSRF_HEADER_NAME=X-CSRF-Token
```

---

## 4. Database Setup, Migrasi & Seed Development

Pastikan `DATABASE_URL` di `backend/.env` mengarah **hanya ke database development** (bukan staging/production).

### 4.1. Menjalankan Migrasi Alembic (dari folder `backend/`)
**Windows PowerShell:**
```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```
**macOS / Linux:**
```bash
cd backend
./.venv/bin/alembic upgrade head
./.venv/bin/alembic current
```
Output `alembic current` harus menunjukkan **`20261205_0010 (head)`**.

*(Tips Supabase: jika menggunakan Supabase Transaction Pooler port `6543` di `DATABASE_URL`, set `DATABASE_DISABLE_PREPARED_STATEMENTS=true` dan isi `DATABASE_DIRECT_URL` dengan koneksi direct port `5432` untuk Alembic.)*

### 4.2. Provisioning Akun Awal & Sample Data Khusus Development
Pilih salah satu:
- **Opsi A — Akun Awal Bersih (seperti Production, tanpa data sampel):**
  ```powershell
  # Buat Store & Store Owner (password diminta secara aman lewat prompt getpass)
  .\.venv\Scripts\python.exe -m scripts.provision_initial_accounts create-store-owner `
      --store-name "Toko Oleh-Oleh Lokal" `
      --email owner@lokal.kulakan.id `
      --full-name "Pemilik Toko Lokal"

  # Opsional: buat System Admin
  .\.venv\Scripts\python.exe -m scripts.provision_initial_accounts create-system-admin `
      --email sysadmin@lokal.kulakan.id `
      --full-name "Platform Admin Lokal"
  ```
- **Opsi B — Seed Data Sampel Khusus Development (Store + Owner + 2 Produk + Alias + Pemasok + Batch):**
  *(Skrip ini otomatis menolak berjalan jika `APP_ENV != development` dan tidak memanggil AI apa pun.)*
  ```powershell
  .\.venv\Scripts\python.exe -m scripts.seed_dev_data --email owner@dev.kulakan.id
  ```

---

## 5. Backend Setup & Menjalankan FastAPI

Jalankan dari direktori root repositori:

**Windows PowerShell:**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -e ".[dev]"

# Pastikan backend/.env sudah dibuat (lihat Bagian 3.2), lalu migrasi DB:
.\.venv\Scripts\alembic.exe upgrade head

# Jalankan server FastAPI development:
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/pip install -e ".[dev]"
./.venv/bin/alembic upgrade head
./.venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Verifikasi backend aktif (di browser atau terminal baru):
- Root metadata: `http://localhost:8000/`
- Liveness check: `http://localhost:8000/health` dan `http://localhost:8000/api/v1/health/live`
- Readiness check (cek koneksi DB, tanpa AI): `http://localhost:8000/ready` dan `http://localhost:8000/api/v1/health/ready`
- Swagger / OpenAPI (aktif pada mode `development`): `http://localhost:8000/docs`

---

## 6. Frontend Setup & Menjalankan Next.js

Buka **terminal kedua** di root repositori:

**Windows PowerShell:**
```powershell
cd frontend
npm ci
# Pastikan frontend/.env.local sudah dibuat (lihat Bagian 3.3)
npm run dev
```

**macOS / Linux:**
```bash
cd frontend
npm ci
npm run dev
```

Buka browser dan kunjungi **`http://localhost:3000`** (akan mengarah ke `/login`).

---

## 7. Recommended Startup Sequence (Urutan Menyalakan)

1. **Database:** Pastikan layanan PostgreSQL / Supabase dev dapat dijangkau (lewati langkah ini bila memakai SQLite lokal `sqlite:///./kulakan_dev.db`).
2. **Terminal 1 — Backend (`http://localhost:8000`):**
   ```powershell
   cd backend
   .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
   ```
   Tunggu hingga log JSON menampilkan `"Starting Kulakan backend"` dengan `"ai_inference_enabled": false` dan `"Application startup complete"`.
3. **Terminal 2 — Frontend (`http://localhost:3000`):**
   ```powershell
   cd frontend
   npm run dev
   ```
   Tunggu hingga muncul `Ready in ...` pada `http://localhost:3000`.
4. *(Opsional — Verifikasi Cepat Non-AI dari Terminal 3 di root):*
   ```powershell
   .\infra\monitoring\health-probe.ps1 -BackendUrl http://localhost:8000 -FrontendUrl http://localhost:3000
   ```

*(Alternatif Docker Opsional — hanya jika Docker Desktop terpasang di komputer Anda: jalankan `docker compose -f infra/local/docker-compose.yml up --build` yang hanya menyalakan PostgreSQL dev + Backend dengan `AI_INFERENCE_ENABLED=false` + Frontend, tanpa container AI apa pun.)*

---

## 8. Cara Menghentikan Aplikasi (How to Stop)

- **Menghentikan Frontend:** Fokus ke Terminal 2, tekan **`Ctrl + C`** (di PowerShell ketik `Y` bila diminta konfirmasi `Terminate batch job`).
- **Menghentikan Backend:** Fokus ke Terminal 1, tekan **`Ctrl + C`** (FastAPI otomatis menjalankan graceful shutdown dan menutup pool database).
- **Menghentikan Docker Compose (jika digunakan):**
  ```powershell
  docker compose -f infra/local/docker-compose.yml down
  ```
  *(Tambahkan `-v` hanya jika ingin menghapus volume data PostgreSQL development lokal.)*

---

## 9. Local Troubleshooting

| Masalah Umum | Penyebab & Solusi Aktual |
| :--- | :--- |
| **Python dependency error / `uvicorn` tidak ditemukan** | Jangan gunakan `pip` global. Selalu panggil melalui `.\.venv\Scripts\python.exe`, `.\.venv\Scripts\pip.exe install -e ".[dev]"`, dan `.\.venv\Scripts\uvicorn.exe` dari dalam folder `backend/`. |
| **Node dependency error** | Pastikan `node --version` minimal `v20+`. Hapus `frontend/node_modules` lalu jalankan `npm ci` ulang dari folder `frontend/`. |
| **Port `8000` atau `3000` already in use** | Cek proses pemakai port di PowerShell: `Get-NetTCPConnection -LocalPort 8000,3000 -ErrorAction SilentlyContinue \| Select-Object LocalPort,OwningProcess`, hentikan dengan `Stop-Process -Id <PID>`, atau jalankan port alternatif sambil menyelaraskan `CORS_ORIGINS` dan `NEXT_PUBLIC_API_BASE_URL`. |
| **Missing `DATABASE_URL` (`ValidationError`)** | Pastikan `backend/.env` sudah dibuat dari `backend/.env.example` dan server dijalankan dari dalam folder `backend/`. |
| **Database / Supabase connection failure (`503` pada `/ready`)** | Pastikan `?sslmode=require` ada untuk Supabase, password tidak mengandung karakter khusus yang belum di-URL-encode, dan jika memakai port `6543` set `DATABASE_DISABLE_PREPARED_STATEMENTS=true`. Untuk pengembangan cepat offline, pakai `DATABASE_URL=sqlite:///./kulakan_dev.db`. |
| **CORS error di Console Browser** | Pastikan `CORS_ORIGINS` di `backend/.env` persis sama dengan URL frontend (`http://localhost:3000`, tanpa trailing slash berbeda) dan restart backend setelah mengubah `.env`. |
| **API base URL mismatch (Network Error)** | Pastikan `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1` di `frontend/.env.local` (harus menyertakan `/api/v1`) dan restart `npm run dev`. |
| **Authentication / CSRF failure saat refresh/logout** | Pastikan frontend diakses di `http://localhost:3000` (bukan `127.0.0.1:3000` jika `CORS_ORIGINS` hanya `localhost:3000`), serta cookie tidak diblokir browser. |
| **File upload OCR gagal (`415` / `413` / `503`)** | Pastikan `STORAGE_PROVIDER=local` di `backend/.env`, ukuran gambar `<= 10 MB`, dan format asli adalah JPEG/PNG/WEBP (bukan file lain yang diubah ekstensinya). |
| **Microphone / Camera permission denied** | Browser mengizinkan akses mikrofon/kamera hanya pada `http://localhost` atau `https://`. Izinkan akses pada ikon gembok/info di bilah alamat browser lalu muat ulang halaman. |
| **Payment Sandbox error (`422` / `503`)** | Untuk pengujian lokal tanpa kredensial Midtrans, gunakan `MIDTRANS_PROVIDER=mock` dan `MIDTRANS_ENVIRONMENT=sandbox`. Untuk Midtrans Sandbox nyata, pastikan `MIDTRANS_SERVER_KEY` dan `MIDTRANS_SIGNATURE_SECRET_KEY` (terpisah) sudah terisi benar. |
| **Pesan `AI_INFERENCE_DISABLED` (`503`) saat uji Voice / OCR** | **Ini perilaku pengaman yang disengaja!** `AI_INFERENCE_ENABLED=false` mencegah pemakaian token AI otomatis. Gunakan input katalog manual di `/pos` atau pencatatan pengeluaran manual di `/reports`. |

---

## 10. Kebijakan Eksekusi AI di Lingkungan Lokal

- Aplikasi **dapat dijalankan sepenuhnya tanpa menjalankan model AI apa pun**.
- `AI_INFERENCE_ENABLED=false` adalah **default wajib** di `Settings` dan `backend/.env.example`.
- Menyalakan backend, membuka frontend, login, membuka dashboard, mengelola katalog/stok/konsinyasi/POS manual/QRIS/laporan, maupun menjalankan `pytest` **tidak akan pernah** mengunduh bobot model AI atau menghabiskan token API AI.
- Pengujian otomatis default menggunakan `mock`/`stub` pada `APP_ENV=test`.
- **Jika suatu saat Anda secara sadar ingin mengaktifkan AI secara manual di lokal** (atas tanggung jawab kuota/biaya sendiri): isi kredensial provider (`SPEECH_API_KEY` / `OCR_API_BASE_URL`) di `backend/.env`, ubah `AI_INFERENCE_ENABLED=true`, lalu restart backend. Matikan kembali menjadi `AI_INFERENCE_ENABLED=false` setelah selesai.

---

## 11. Local Verification Checklist

Centang seluruh item berikut untuk memastikan instalasi lokal Anda berjalan sempurna:

- [ ] Backend hidup: `http://localhost:8000/health` mengembalikan `200 OK` (`{"status": "alive", ...}`).
- [ ] Database terhubung: `http://localhost:8000/ready` mengembalikan `200 OK` (`"status": "ready"`, `"database": {"status": "up"}`).
- [ ] Log startup backend menampilkan `"ai_inference_enabled": false`.
- [ ] Frontend dapat diakses di `http://localhost:3000/login` tanpa error console.
- [ ] Login berhasil menggunakan akun yang di-provision dan mengarahkan ke rute sesuai peran.
- [ ] Rute terlindungi (`/dashboard`, `/pos`, `/products`, `/inventory`, `/reports`) memuat data dari API lokal tanpa error CORS.
- [ ] Tidak ada secret atau kredensial yang terekspos di browser (`NEXT_PUBLIC_*` only) maupun di log.
- [ ] Menekan fitur Voice POS / OCR proses saat `AI_INFERENCE_ENABLED=false` menampilkan pemberitahuan ramah tanpa membuat aplikasi crash dan tanpa mengonsumsi token AI.
