# Backup & Disaster Recovery Plan — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** PRD Section 11.10 & 18.1, Phase 16 STEP 8 — Database Backup & Disaster Recovery.

---

## 1. Strategi Backup Database

Karena kapabilitas backup terkelola bergantung pada paket langganan Supabase yang dipilih tim (belum diverifikasi pada akun cloud live), Kulakan menerapkan strategi **dua lapis** yang realistis:

| Lapisan Backup | Mekanisme | Frekuensi | Retensi | Enkripsi & Akses | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Lapis 1 (Managed Provider)** | Automated Daily Backups / Point-in-Time Recovery (PITR) bawaan Supabase (tersedia sesuai paket Pro/Team; paket Free tidak menyediakan daily backup otomatis) | Harian (atau PITR jika aktif) | 7–30 hari sesuai paket | Enkripsi at-rest provider; akses terbatas Admin proyek | **Pending Verification on Live Supabase Plan** |
| **Lapis 2 (Logical Operator Backup)** | Skrip `infra/deployment/backup-postgres.ps1` berbasis `pg_dump --format=custom --compress=6` + file checksum `.sha256` | Harian pasca jam tutup toko (`22:00 WIB`) & **wajib** sebelum setiap migrasi skema | Minimal 14 hari harian + 4 mingguan | Simpan di storage backup privat terenkripsi (AES-256/SSE-S3), akses terbatas System Admin | **Script Ready** (`pg_dump` dibutuhkan di host operator) |

---

## 2. Target RPO & RTO yang Realistis

> **Catatan Kejujuran:** Angka di bawah merupakan **target operasional awal** yang realistis untuk tim MVP/pilot, **bukan** kontrak SLA yang dijamin sebelum paket Supabase dan proses otomatisasi backup cloud diverifikasi.

- **RPO (Recovery Point Objective):**
  - Dengan backup logikal harian (`22:00 WIB`): maksimal **24 jam** (dapat diturunkan menjadi **<= 15 menit** apabila Supabase PITR diaktifkan pada paket berbayar).
- **RTO (Recovery Time Objective):**
  - Pemulihan database pilot (< 5 GB) + reconnect backend + verifikasi konsistensi: target **1–2 jam** oleh operator terlatih.

---

## 3. Prosedur Pemulihan (7 Langkah Standar)

1. **Verifikasi Backup:** Periksa integritas berkas `.dump` dengan mencocokkan hash pada `.dump.sha256`.
2. **Siapkan Lingkungan Pemulihan Terisolasi:** Buat database kosong terpisah (jangan menimpa database rusak sebelum bukti insiden diamankan).
3. **Eksekusi Restore:** Jalankan `infra/deployment/restore-postgres.ps1 -BackupFile <file.dump> -TargetDatabaseUrl <isolated-dsn>`.
4. **Validasi Skema:** Jalankan `alembic current` dan pastikan revisi berada pada `20261205_0010` serta seluruh 35 tabel ada.
5. **Verifikasi Konsistensi Data:** Periksa jumlah baris `stores`, `users`, `products`, `inventory_batches`, `sales`, `payments`, `stock_movements`, `financial_reports`, `audit_logs`, dan cek tidak ada `remaining_quantity < 0`.
6. **Sambungkan Ulang Aplikasi:** Arahkan `DATABASE_URL` pada secret manager backend ke instance yang telah pulih dan restart worker dengan graceful shutdown.
7. **Verifikasi Pasca-Pemulihan:** Jalankan `infra/monitoring/health-probe.ps1`, login uji, dan periksa Dashboard serta transaksi terakhir (tanpa menjalankan AI otomatis).

---

## 4. Bukti Uji Simulasi Restore (STEP 8.3)

- **Simulasi Terisolasi yang Telah Dijalankan (Phase 16):** Diuji secara otomatis dalam `backend/tests/integration/test_phase16_deployment_and_ai_guard.py::test_phase16_dev_seed_isolation_and_isolated_backup_restore_simulation` menggunakan API backup konsisten lokal (`sqlite3.backup`) → salin ke target DB terisolasi → verifikasi `DatabaseManager.check_connection()` sehat dan keutuhan 100% baris `stores`, `users`, `products`, `inventory_batches` → **PASS**.
- **PostgreSQL Live `pg_dump` / `pg_restore` Drill:** **Pending Staging PostgreSQL & `psql`/`pg_dump` Client Tools** (wajib dijalankan satu kali di staging sebelum pilot mitra dimulai).

---

## 5. Playbook Insiden Cepat

- **Database Tidak Tersedia:** Cek status Supabase & `/ready` (`503`); jika masalah pooler port `6543`, uji fallback ke direct port `5432` dengan `DATABASE_DISABLE_PREPARED_STATEMENTS=false`; hentikan perubahan skema hingga pulih.
- **Database Rusak / Data Korup:** Hentikan write traffic (maintenance mode), ambil snapshot kondisi rusak untuk forensik, jalankan Prosedur Pemulihan 7 Langkah ke instance baru.
- **Object Storage Tidak Tersedia:** Fitur non-OCR (POS, QRIS, Inventori, Laporan) tetap beroperasi normal; informasikan admin toko bahwa unggah nota ditunda hingga storage pulih.
- **Backend Gagal / Crash:** Inspeksi log JSON stdout (`level=ERROR`), rollback container/deploy ke versi stabil terakhir (lihat `rollback-procedure.md`).
- **Rotasi Secret Darurat:** Putar `SECRET_KEY` (seluruh sesi lama otomatis invalid dan pengguna login ulang), putar kredensial DB/S3/Midtrans via secret manager; untuk Midtrans webhook gunakan `MIDTRANS_SIGNATURE_SECRET_KEY_PREVIOUS` selama masa transisi.
