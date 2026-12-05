# Pilot Readiness Checklist — Kulakan (PRD Section 19.4)

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan PRD:** Section 19.4 (Pilot Testing Phase, hal. 75) & Phase 16 STEP 11.  
**Penilaian Kesiapan Pilot Saat Ini:** **`Ready with limitations`** *(Aplikasi, skema DB, keamanan RBAC, AI guard, SOP, dan materi pilot siap; aktivasi lingkungan cloud staging, kredensial eksternal live, perangkat toko, serta persetujuan mitra toko nyata berstatus **Pending**).*

> [!IMPORTANT]
> **Kejujuran Status:** Belum ada toko mitra nyata yang menjalankan pilot atau transaksi operasional sungguhan. Jangan mengaktifkan pembayaran live (`MIDTRANS_ENVIRONMENT=production`) sebelum seluruh item prasyarat di bawah berstatus terverifikasi dan disetujui.

---

## 1. Checklist Lingkungan & Infrastruktur Pilot

| Item | Deskripsi Kebutuhan | Status |
| :--- | :--- | :--- |
| Pilot Frontend URL (HTTPS) | Deploy `frontend/` ke Vercel/hosting HTTPS staging | **Pending External Hosting** |
| Pilot Backend URL (HTTPS) | Deploy `backend/Dockerfile` ke Render/container HTTPS + `/health` & `/ready` = `200` | **Pending External Hosting** |
| Pilot Database (Supabase PostgreSQL) | Database terpisah dari dev & prod, `alembic upgrade head` (`20261205_0010`), `supabase-rls-baseline.sql` diterapkan | **Pending Live DB** |
| Backup & Restore Drill | Uji `backup-postgres.ps1` & `restore-postgres.ps1` pada DB staging terisolasi | **Pending Live DB** *(Simulasi lokal SQLite PASS)* |
| Private Object Storage (S3) | Bucket privat (`Public Access = OFF`), `OCR_RETENTION_POLICY_CODE=PILOT_90D` | **Pending Live Bucket** |
| Midtrans Sandbox | Kredensial sandbox (`MIDTRANS_ENVIRONMENT=sandbox`), webhook HTTPS teruji | **Pending Sandbox Keys** |
| AI Execution Control | Default `AI_INFERENCE_ENABLED=false`; aktifkan manual hanya setelah kuota & budget Whisper/OCR disetujui | **Verified Locally (`OFF` by default)** |
| Scheduled Alert Cron (Non-AI) | Cron harian `python -m scripts.run_alert_checks` aktif (`07:00 WIB`) | **Manifest Ready** |

---

## 2. Checklist Akun, Peran & Data Awal Toko Mitra

- [ ] **System Administrator** telah di-provision via `python -m scripts.provision_initial_accounts create-system-admin`.
- [ ] **Store & Store Owner** mitra pilot telah di-provision via `create-store-owner` (tanpa dummy data).
- [ ] **Cashier** dan **Store Administrator** dibuat oleh Store Owner melalui `/settings` / API `/api/v1/users`.
- [ ] Minimal **2 Supplier** aktif didaftarkan di `/suppliers` (termasuk QR unik `KULAKAN:SUPPLIER:V1:...` tercetak dan 2 akun login Portal Pemasok untuk verifikasi isolasi).
- [ ] Katalog produk inti toko + **alias bahasa sehari-hari kasir** (`FR-004`) diinput di `/products`.
- [ ] Perjanjian konsinyasi (`ConsignmentAgreement`) disetujui Store Owner di `/consignment`.
- [ ] Stok awal berbasis batch + tanggal kedaluwarsa (`expiry_date`) dimasukkan melalui penerimaan konsinyasi / batch inventori di `/inventory`.
- [ ] Pengaturan ambang peringatan kedaluwarsa (`expiry_warning_days`) & stok minimum (`default_min_stock_threshold`) dikonfigurasi di `/settings`.
- [ ] Persetujuan tertulis mitra diperoleh untuk penggunaan foto nota fisik dan perekaman suara selama sesi pilot (sesuai PRD hal. 75).

---

## 3. Checklist Kesiapan Perangkat & Jaringan Toko

| Kebutuhan Perangkat | Spesifikasi Minimum Pilot | Verifikasi Izin Browser |
| :--- | :--- | :--- |
| **Perangkat Kasir (POS)** | Tablet/Laptop/Smartphone Android/iOS dengan layar `>= 390 px` & mikrofon jernih | Izin **Mikrofon** di browser (hanya bekerja di **HTTPS** atau `localhost`) |
| **Perangkat Admin Toko (QR & OCR)** | Smartphone berkamera autofokus (`>= 8 MP`) atau laptop + kamera | Izin **Kamera** di browser (wajib **HTTPS**), pencahayaan meja nota memadai |
| **Perangkat Pemilik & Pemasok** | Smartphone atau Laptop dengan Chrome/Safari/Edge versi terbaru | Tidak butuh izin kamera/mikrofon |
| **Koneksi Internet** | Wi-Fi toko stabil + tethering 4G cadangan | Uji latensi halaman utama `<= 3 detik` |

---

## 4. Kriteria Go / No-Go Sebelum Memulai Pilot Lapangan

Pilot dengan toko mitra **hanya boleh dimulai** apabila:
1. Seluruh item Infrastruktur Pilot (Staging HTTPS, Supabase DB, RLS, Backup Drill, S3 Private, Midtrans Sandbox) berstatus **Verified**.
2. Tidak ada defect *Critical* atau *High* terbuka.
3. Seluruh peserta pilot (Owner, Kasir, Admin, 2 Pemasok) telah mengikuti sesi onboarding 30–45 menit menggunakan [user-onboarding-guide.md](./user-onboarding-guide.md) dan [standard-operating-procedure.md](./standard-operating-procedure.md).
4. Data baseline pra-pilot (waktu transaksi manual, waktu closing harian, waktu rekonsiliasi pemasok) telah dicatat pada [kpi-measurement-template.md](./kpi-measurement-template.md).
