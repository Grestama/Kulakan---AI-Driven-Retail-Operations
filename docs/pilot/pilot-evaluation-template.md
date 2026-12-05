# Pilot Evaluation Report Template — Kulakan (PRD Section 19.4)

**Versi Dokumen:** 1.0  
**Status:** **Template Pra-Pilot (Belum Ada Pelaksanaan Pilot Lapangan)** — *Isi dokumen ini hanya setelah periode uji coba bersama toko mitra selesai dilaksanakan.*

---

## 1. Ringkasan Eksekutif Pilot
- **Toko Mitra Pilot:** `[Nama & Lokasi Toko]`
- **Durasi Pilot:** `[Tanggal Mulai s.d. Tanggal Selesai]`
- **Jumlah Peserta Aktif:** `[Owner: _, Kasir: _, Admin: _, Pemasok: _]`
- **Volume Operasional Tercatat:** `[Total Transaksi: _, Total Penerimaan Konsinyasi: _, Total Nota OCR: _, Total Laporan Disetujui: _]`

---

## 2. Evaluasi Pencapaian KPI (Rujukan `kpi-measurement-template.md`)
- Ringkasan perbandingan Baseline vs Pilot untuk waktu administrasi, kecepatan transaksi, tingkat pencatatan, akurasi stok, waktu daily closing, dan waktu rekonsiliasi konsinyasi.

---

## 3. Evaluasi Kinerja AI Lapangan (Hanya Jika Diaktifkan Manual Selama Pilot)
- **Voice AI (Whisper Live + Rule-Based NLU):** Jumlah ujaran nyata, akurasi ekstraksi item, waktu respons p50/p95, jenis kesalahan terbanyak (kebisingan, logat, alias belum terdaftar), dan biaya API aktual selama pilot.
- **Vision OCR (Engine Live + OpenCV):** Jumlah nota fisik nyata berizin (cetak vs tulis tangan), akurasi field kritis, waktu pemrosesan p50/p95, persentase koreksi manusia, dan efektivitas deteksi duplikat.

---

## 4. Evaluasi Usability & Umpan Balik per Peran
- **Store Owner:** `[Masukan utama dashboard, laporan keuangan, dan persetujuan]`
- **Cashier:** `[Masukan utama alur POS suara vs manual dan pembayaran QRIS]`
- **Store Administrator:** `[Masukan utama scan QR pemasok, batch FEFO, dan Periksa Nota OCR]`
- **Supplier:** `[Masukan utama kejelasan Portal Pemasok dan transparansi bagi hasil]`

---

## 5. Daftar Defect & Rekomendasi Perbaikan Pasca-Pilot
| Issue ID | Severity | Ringkasan | Status | Target Rilis |
| :--- | :--- | :--- | :--- | :--- |
| `[PLT-ISS-001]` | `[P1/P2/P3/P4]` | `[...]` | `[Open/Fixed]` | `[Pre-Go-Live / Backlog]` |

---

## 6. Keputusan Go-Live Produksi & Tanda Tangan Persetujuan

- **Rekomendasi Akhir:** `[ ] Go-Live Production` / `[ ] Lanjutkan Pilot dengan Perbaikan` / `[ ] Tunda Go-Live`
- **Persetujuan Pengaktifan Midtrans Production (jika Go-Live):** `[ ] Disetujui` / `[ ] Belum Disetujui`

| Peran | Nama | Tanggal | Tanda Tangan / Persetujuan |
| :--- | :--- | :--- | :--- |
| Store Owner (Mitra Pilot) | `[...]` | `[...]` | `[...]` |
| Perwakilan Kasir / Admin Toko | `[...]` | `[...]` | `[...]` |
| Perwakilan Mitra Pemasok | `[...]` | `[...]` | `[...]` |
| Lead Engineering / Operations Kulakan | `[...]` | `[...]` | `[...]` |
