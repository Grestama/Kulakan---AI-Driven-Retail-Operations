# Deployment Rollback & Incident Response Procedure — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** STEP 12.4 — Deployment Rollback.

---

## 1. Aturan Emas Rollback

> [!CAUTION]
> **JANGAN PERNAH menjalankan `alembic downgrade` secara otomatis terhadap database production yang sudah menerima transaksi penjualan, pembayaran QRIS, atau pergerakan stok.** Rollback database destruktif dapat menghapus catatan keuangan dan merusak konsistensi rekonsiliasi dengan Midtrans.

---

## 2. Rollback Frontend (Next.js / Vercel / Container)

- **Vercel:** Buka tab **Deployments** → pilih deployment stabil sebelumnya → klik **Instant Rollback** (waktu pemulihan `< 1 menit`).
- **Docker / Container:** Redeploy image tag sebelumnya (`kulakan-frontend:<prev-sha>`) dengan environment variables yang identik.
- **Verifikasi:** Jalankan `GET /login` dan uji login di browser tanpa error console.

---

## 3. Rollback Backend (FastAPI / Render / Container)

- **Render / PaaS:** Gunakan fitur **Rollback to Previous Deploy** atau redeploy image tag sebelumnya (`kulakan-backend:<prev-sha>`).
- **Pastikan Kompatibilitas Skema:** Gunakan pola *expand-and-contract* pada migrasi di masa depan sehingga versi kode backend `N-1` tetap dapat berjalan di atas skema database `N`.
- **Verifikasi:** Jalankan `infra/monitoring/health-probe.ps1` untuk memastikan `/health` (`200`), `/ready` (`200`), header keamanan, dan `ai_inference_enabled=false` sesuai.

---

## 4. Keterbatasan Pemulihan Database & Strategi Aman

- Jika bug aplikasi menghasilkan kesalahan tulis namun skema valid: rollback **kode aplikasi** terlebih dahulu, lalu perbaiki data melalui mekanisme transaksi kompensasi yang tercatat di audit log (mis. penyesuaian stok resmi atau revisi laporan), bukan dengan memutar balik database secara paksa.
- Hanya lakukan restore snapshot database (mengikuti `backup-and-recovery.md`) apabila terjadi kerusakan struktural atau kehilangan data masif yang disetujui secara tertulis oleh pemilik sistem.

---

## 5. Pemulihan Environment Variable, Secret & Webhook

1. **Environment Variable Recovery:** Simpan catatan versi perubahan konfigurasi (nama variabel & waktu ubah, *bukan* nilai rahasianya) di log operasional; pulihkan konfigurasi melalui riwayat revision secret manager provider.
2. **Secret Rotation:**
   - `SECRET_KEY`: Ganti nilai di secret manager backend → redeploy → semua JWT/refresh lama otomatis ditolak.
   - `MIDTRANS_SIGNATURE_SECRET_KEY`: Salin kunci lama ke `MIDTRANS_SIGNATURE_SECRET_KEY_PREVIOUS`, masukkan kunci baru ke `MIDTRANS_SIGNATURE_SECRET_KEY`, redeploy, uji webhook sandbox, lalu kosongkan `_PREVIOUS` setelah 24 jam.
   - `DATABASE_URL` / `STORAGE_SECRET_ACCESS_KEY`: Buat kredensial baru terlebih dahulu, perbarui secret manager & redeploy, verifikasi `/ready`, baru cabut kredensial lama.
3. **Webhook Recovery (Midtrans):** Jika backend sempat downtime sehingga webhook tertunda, kasir atau pemilik toko cukup menggunakan tombol **Periksa Status** / endpoint `POST /api/v1/payments/{payment_id}/reconcile` untuk menarik status resmi langsung dari Midtrans GET Status API secara idempoten.

---

## 6. Alur Tanggap Insiden Ringkas

1. **Deteksi & Klasifikasi:** Severity P1 (transaksi/pembayaran/DB down) vs P2 (modul non-kritis terganggu).
2. **Mitigasi Cepat:** Matikan fitur terdampak (mis. pastikan `AI_INFERENCE_ENABLED=false` bila insiden berasal dari provider AI) atau lakukan rollback kode.
3. **Komunikasi Mitra Pilot:** Informasikan fallback manual (input POS manual / pencatatan sementara) kepada toko mitra.
4. **Post-Mortem:** Catat akar masalah, dampak data/keuangan, dan tindakan pencegahan menggunakan template di `docs/pilot/issue-reporting-template.md`.
