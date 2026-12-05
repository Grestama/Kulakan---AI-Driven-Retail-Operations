# KPI Measurement Template — Kulakan Pilot (PRD Section 5.3 & 19.4)

**Versi Dokumen:** 1.0  
**Status Pengisian:** **Template Kosong (Pending Real-User Pilot Data)** — *Tidak ada hasil pilot yang diklaim sebelum data lapangan aktual dikumpulkan bersama toko mitra.*

---

## 1. Informasi Sesi Pengukuran

- **Nama Toko Mitra:** `[Isi Nama Toko]`
- **Periode Baseline (Sebelum Kulakan):** `[YYYY-MM-DD s.d. YYYY-MM-DD]`
- **Periode Pilot (Menggunakan Kulakan):** `[YYYY-MM-DD s.d. YYYY-MM-DD]`
- **Status Mode AI pada Sesi Pilot:** `[ ] Nonaktif (POS Manual + QR + Laporan)` / `[ ] Aktif Manual (Whisper / OCR)`
- **Evaluator Lapangan:** `[Nama Evaluator]`

---

## 2. Tabel Pengukuran KPI Baseline vs Pilot

| ID KPI | Indikator Kinerja (PRD §5.3 & §11.2) | Target PRD | Pengukuran Baseline (Manual) | Pengukuran Pilot (Kulakan) | Perubahan (%) / Selisih | Status |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| **KPI-01** | **Waktu Administrasi Harian Total** *(menit/hari)* | Turun minimal `50%` | `[___ menit]` | `[___ menit]` | `[___ %]` | `Pending` |
| **KPI-02** | **Waktu per Transaksi Kasir** *(detik/transaksi)* | Lebih cepat / efisien dari manual | `[___ detik]` | `[___ detik]` | `[___ %]` | `Pending` |
| **KPI-03** | **Tingkat Pencatatan Transaksi (`Transaction Recording Rate`)** | Minimal `95%` | `[___ %]` | `[___ %]` | `[___ poin]` | `Pending` |
| **KPI-04** | **Akurasi Ekstraksi Item Suara (`Voice Item Extraction`)** *(jika AI diaktifkan manual)* | Minimal `95%` (target prototype PRD) | `N/A` | `[___ %]` *(dari N ujaran nyata)* | — | `Pending` |
| **KPI-05** | **Akurasi Field Kritis OCR (`OCR Critical Field Accuracy`)** *(jika AI diaktifkan manual)* | Minimal `95%` (target prototype PRD) | `N/A` | `[___ %]` *(dari N nota nyata)* | — | `Pending` |
| **KPI-06** | **Akurasi Catatan Inventori vs Opname Fisik (`Inventory Accuracy`)** | Minimal `95%` | `[___ %]` | `[___ %]` | `[___ poin]` | `Pending` |
| **KPI-07** | **Waktu Penutupan Harian (`Daily Closing Time`)** *(menit/hari)* | Turun minimal `50%` | `[___ menit]` | `[___ menit]` | `[___ %]` | `Pending` |
| **KPI-08** | **Waktu Rekonsiliasi Konsinyasi Pemasok** *(menit/periode)* | Turun minimal `50%` | `[___ menit]` | `[___ menit]` | `[___ %]` | `Pending` |
| **KPI-09** | **Waktu Muat Halaman Utama di Jaringan Toko** *(detik)* | Maks `3 detik` | `N/A` | `[___ detik]` | — | `Pending` |
| **KPI-10** | **Waktu Pemrosesan Suara Pendek / OCR Nota Sederhana** *(detik)* | Suara `<= 5 dtk` / OCR `<= 10 dtk` | `N/A` | `[___ / ___ dtk]` | — | `Pending` |
| **KPI-11** | **Kepuasan Pengguna (`User Satisfaction / SUS`)** | Positif lintas 4 peran toko/pemasok | `N/A` | `[___ / 100]` | — | `Pending` |

---

## 3. Catatan Metodologi Pengukuran

1. Gunakan stopwatch atau timestamp log sistem (`created_at` → `paid_at`, durasi closing) agar pengukuran objektif.
2. Catat jumlah sampel (`N`) dan kondisi lingkungan (jam ramai vs sepi, kebisingan latar, jenis nota cetak vs tulis tangan).
3. Verifikasi akurasi inventori dengan membandingkan saldo batch sistem terhadap hasil stock opname fisik di akhir minggu pilot.
