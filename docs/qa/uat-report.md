# User Acceptance Testing (UAT) Report — Kulakan Phase 15 QA

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan PRD:** Section 20.3 (End-to-End Acceptance Scenarios) & Section 20.4 (Stakeholder Acceptance Criteria)  
**Status Keseluruhan UAT:**
- **Internal QA Walkthrough (Simulasi 5 Peran pada Live Full-Stack Lokal):** **PASS (5/5 peran, 9/9 skenario penerimaan PRD terverifikasi)**
- **Real-User UMKM Field UAT (Pelaku Toko & Pemasok Nyata di Lingkungan Staging/Pilot):** **PENDING FIELD UAT (Phase 16)**

> [!IMPORTANT]
> Dokumen ini secara tegas memisahkan **Internal QA Walkthrough** dari **Real-User Field UAT**. Belum ada pelaku UMKM eksternal (pemilik toko oleh-oleh, kasir, admin, maupun pemasok konsinyasi nyata) yang menandatangani UAT pada fase ini, sehingga **tidak ada klaim persetujuan pengguna akhir maupun skor kepuasan pengguna yang dikarang**.

---

## 1. Ringkasan Kesiapan Kriteria Penerimaan per Pemangku Kepentingan

| Peran Pemangku Kepentingan | Kriteria Penerimaan Utama (PRD §20.4) | Internal QA Walkthrough (Backend + Live Chromium) | Real-User Field UAT (Phase 16) |
| :--- | :--- | :--- | :--- |
| **Store Owner** | Dapat memantau dashboard operasional harian/7-hari, membedakan omzet vs COGS vs hak pemasok vs laba bersih, meninjau & menyetujui laporan keuangan, mengekspor CSV/PDF, serta memantau audit log. | **PASS** (terverifikasi API & live browser `/dashboard`, `/reports`, `/settings`) | **Pending Field UAT** |
| **Cashier** | Dapat memproses transaksi melalui perintah suara atau input manual, mengedit keranjang, memeriksa validasi FEFO, menampilkan Dynamic QRIS, mengecek status pembayaran, dan menerbitkan struk akhir setelah pembayaran valid. | **PASS** (terverifikasi API & live browser `/pos` pasca perbaikan BUG-003 & BUG-004) | **Pending Field UAT** |
| **Store Administrator** | Dapat mengelola katalog produk & alias, menerima barang konsinyasi via QR Pemasok, memantau inventori batch FEFO & kedaluwarsa, serta memindai, memverifikasi, menyetujui nota OCR, dan mencatatnya ke pengeluaran. | **PASS** (terverifikasi API & live browser `/products`, `/consignment`, `/inventory`, `/ocr` pasca perbaikan BUG-001 & BUG-002) | **Pending Field UAT** |
| **Supplier** | Dapat masuk ke Portal Pemasok secara mandiri, melihat barang konsinyasi miliknya dan laporan bagi hasil yang telah disetujui toko, serta terisolasi total dari data pemasok lain dan laporan internal toko. | **PASS** (terverifikasi API IDOR suite & live browser `/supplier-portal`) | **Pending Field UAT** |
| **System Administrator** | Dapat memantau kesehatan & kesiapan sistem (`/platform`, `/health/ready`), manajemen akun/peran dasar, dan memastikan isolasi multi-tenant tanpa mencampuri operasional kasir/portal pemasok. | **PASS** (terverifikasi API & live browser `/platform`) | **Pending Field UAT** |

---

## 2. Verifikasi 9 Skenario Penerimaan PRD (§20.3)

| ID Skenario | Deskripsi Skenario PRD | Bukti Uji Otomatis (`test_phase15_e2e_qa.py`) | Bukti Live Browser (Chromium) | Status |
| :--- | :--- | :--- | :--- | :--- |
| **UAT-S1** | Transaksi Voice POS → Pencocokan Alias → Edit Keranjang → Konfirmasi Order | **Pass** (`Bakpia Kacang Hijau` × 4 + `Keripik Singkong` × 3 = `Rp 160.000`) | **Pass** (`order_suara_qa.wav` → `Rp 95.000`) | **Pass (Internal)** |
| **UAT-S2** | Pembuatan Dynamic QRIS & Proteksi Stok Sebelum Pembayaran Lunas | **Pass** (order `awaiting_payment`, stok belum berkurang sebelum webhook) | **Pass** (QRIS lokal `208×208` px + `Periksa Status` HTTP 200) | **Pass (Internal)** |
| **UAT-S3** | Webhook Pembayaran Valid + Anti-Duplikasi + Pemotongan Stok FEFO Satu Kali | **Pass** (webhook valid → `paid`, replay → `ignored_duplicate`, `deduction_rows = 1`, batch terdekat terpotong, batch expired dilewati) | **Pass** (signed webhook + replay, `BCH-LIVE-NEAR-01` `6→4`, `BCH-LIVE-EXPIRED-00` tetap `4/4`) | **Pass (Internal)** |
| **UAT-S4** | Pembayaran Kedaluwarsa / Dibatalkan Tanpa Pemotongan Stok | **Pass** (`test_phase15_security_reliability.py` & payment suite: status `expired`/`cancelled`, stok tetap utuh) | **Pass** (alur pending & status check tervalidasi) | **Pass (Internal)** |
| **UAT-S5** | Penerimaan Konsinyasi via QR Pemasok → Pembuatan Batch Inventori Baru | **Pass** (QR scan `KULAKAN:SUPPLIER:V1:...` → penerimaan terverifikasi → batch konsinyasi masuk inventori) | **Pass** (`/consignment` scan QR → `Bakpia Pathok Sentosa (SUP-BP-01)`) | **Pass (Internal)** |
| **UAT-S6** | Unggah Nota Fisik → OCR → Verifikasi Manusia → Persetujuan → Pencatatan Pengeluaran | **Pass** (edit total → approve → create expense `Rp 36.000`, status downstream terhubung) | **Pass** (`/ocr` upload `nota_kemasan_qa.png` → edit `36000` → approve → `EXP-20261129-AC1CCF8E`) | **Pass (Internal)** |
| **UAT-S7** | Rekonsiliasi Laporan Keuangan & Pemisahan Hak Pemasok + Persetujuan Pemilik + Ekspor | **Pass** (Omzet `Rp 160k`, COGS `Rp 30k`, Hak Pemasok `Rp 80k`, Komisi `Rp 20k`, Laba Kotor `Rp 50k`, Beban OCR `Rp 36k`, Laba Bersih `Rp 14k`; CSV & PDF valid) | **Pass** (`/reports` buat → ajukan → setujui `FIN-20261205-E40A6A22`) | **Pass (Internal)** |
| **UAT-S8** | Portal Pemasok Hanya Menampilkan Bagi Hasil Disetujui & Nol Kebocoran Lintas Pemasok | **Pass** (Supplier A melihat settlement disetujui; Supplier B IDOR → `403`, listing bersih) | **Pass** (`/supplier-portal` menampilkan `STL-20261205-A2D84066` `Rp 40.000`, 0 data Supplier B, rute internal diblokir) | **Pass (Internal)** |
| **UAT-S9** | Dashboard Operasional, Notifikasi Kritis/Kedaluwarsa, dan Audit Log 8 Aksi Wajib | **Pass** (angka Dashboard sinkron 100% dengan laporan; notifikasi stok/kedaluwarsa aktif; 8/8 aksi wajib FR-037 tercatat) | **Pass** (`/dashboard` `Hari Ini` & `7 Hari` sinkron; `/settings` memuat seluruh audit log inti) | **Pass (Internal)** |

---

## 3. Protokol & Checklist Pelaksanaan Real-User Field UAT (Phase 16)

Agar transisi dari *Internal QA Pass* menuju *Production Sign-Off* terukur dan objektif pada Phase 16, berikut protokol Field UAT yang wajib dijalankan pada lingkungan staging terhubung (Supabase PostgreSQL + Midtrans Sandbox + Whisper ASR + PaddleOCR):

1. **Peserta Pilot:** Minimal 1 Store Owner, 1–2 Cashier, 1 Store Administrator, 2 Supplier aktif (untuk menguji isolasi akun nyata), dan 1 System Administrator.
2. **Skenario Uji Lapangan Wajib:**
   - **Sesi Kasir (15–20 transaksi nyata/simulasi lapangan):** Menguji suara kasir dengan logat daerah dan kebisingan latar toko nyata menggunakan server Whisper aktual, diikuti pembayaran Midtrans Sandbox QRIS riil dan pengecekan waktu pembaruan struk.
   - **Sesi Admin Toko (10 nota fisik nyata):** Memotret nota cetak, nota termal pudar, dan nota tulis tangan melalui ponsel kamera nyata menggunakan engine OCR produksi, lalu memverifikasi dan mencatat ke kas pengeluaran.
   - **Sesi Konsinyasi & Pemilik Toko:** Mencetak QR Pemasok fisik, memindai saat penerimaan barang titipan, melakukan penjualan, menyetujui laporan harian, dan membandingkan angka sistem dengan pencatatan manual toko.
   - **Sesi Pemasok:** Pemasok A dan Pemasok B masuk dari ponsel masing-masing untuk memastikan kejelasan laporan bagi hasil serta keamanan isolasi akun.
3. **Kriteria Lulus Field UAT (Sign-Off Gate):**
   - 0 defect *Critical* dan 0 defect *High* terbuka.
   - Selisih perhitungan omzet, hak pemasok, dan stok antara sistem dan audit manual = `Rp 0` dan `0 unit`.
   - Waktu muat halaman utama di jaringan 4G toko nyata `<= 3 detik`, transaksi suara pendek `<= 5 detik`, OCR nota sederhana `<= 10 detik`.
   - Lembar persetujuan (*Sign-Off Form*) ditandatangani oleh perwakilan Store Owner, Cashier, Store Administrator, dan Supplier.

---

## 4. Status Sign-Off Saat Ini

| Tahap Persetujuan | Pelaksana | Tanggal | Keputusan |
| :--- | :--- | :--- | :--- |
| **Internal QA Engineering Sign-Off (Phase 15)** | QA & Engineering Team | 2026-12-05 | **Approved with Limitations** (siap melangkah ke integrasi staging & Field Pilot Phase 16) |
| **Real-User UMKM Field UAT Sign-Off** | Pemilik Toko, Kasir, Admin, Pemasok Pilot | *Belum Dilaksanakan* | **Pending (Phase 16)** |
