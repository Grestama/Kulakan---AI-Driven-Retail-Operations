# Usability Testing Report — Kulakan Phase 15 QA

**Versi Dokumen:** 1.0  
**Tanggal Pengujian:** 2026-12-05  
**Acuan PRD:** Section 11.4 (Usability NFR), Section 13 (UI/UX Requirements — hal. 52–55), Section 20.1 & 20.4 (Usability Testing & Role Acceptance)  
**Metode Pengujian:** Internal QA Walkthrough berbasis Chromium live full-stack (`http://localhost:3000` + `http://localhost:8000`) lintas 5 peran pemangku kepentingan dan 3 ukuran viewport.  
**Kejujuran Scope:** Dokumen ini menyajikan hasil **Internal QA Usability Walkthrough** yang dieksekusi oleh tim QA pada fase pengembangan. **Real-User Field Usability / User Satisfaction Survey** bersama pelaku UMKM nyata (pemilik toko, kasir, admin toko, dan pemasok konsinyasi) berstatus **Pending Field UAT (Phase 16)** — tidak ada skor kepuasan pengguna atau SUS score yang dikarang.

---

## 1. Evaluasi Prinsip UX PRD (Hal. 52–53)

| Prinsip UX PRD | Bukti Observasi pada Aplikasi Live | Status Internal QA |
| :--- | :--- | :--- |
| **Mobile-first & Responsive** | Diuji pada 3 viewport (`Desktop 1440×900`, `Tablet 768×1024`, `Mobile 390×844`) di `/dashboard` dan navigasi utama. Hasil: **0 horizontal overflow (`scrollWidth <= innerWidth`)** pada seluruh viewport; sidebar beralih ke drawer mobile secara bersih. | **Pass (Internal QA)** |
| **Navigasi berdasarkan fungsi utama** | Seluruh 8 menu utama PRD (`Dashboard`, `Point of Sale`, `Produk & Inventori`, `Penerimaan Konsinyasi`, `Mitra Pemasok`, `Scan Nota`, `Laporan Keuangan`, `Pengaturan`) plus `Portal Pemasok` dan `Platform Ops` dikelompokkan per peran sesuai RBAC. | **Pass (Internal QA)** |
| **Bahasa yang mudah dipahami** | Copy antarmuka menggunakan Bahasa Indonesia operasional UMKM (`Kasir Suara`, `Periksa Status`, `Catat ke Pengeluaran`, `Hak Pemasok`, `Kedaluwarsa`, `Tercatat di Pengeluaran`). Cacat label mentah `ready_for_expense_phase11` telah diperbaiki pada **BUG-002**. | **Pass (Internal QA)** |
| **Tombol tindakan utama mudah ditemukan** | CTA utama (`Proses Suara`, `Lanjutkan Pembayaran`, `Periksa Status`, `Setujui & Kunci`, `Catat ke Pengeluaran`, `Setujui Laporan`) memiliki kontras tinggi, hirarki visual jelas, dan berada di area atas/panel tindakan utama. | **Pass (Internal QA)** |
| **Warna status yang konsisten** | Skema status konsisten di seluruh modul: hijau (`Lunas`, `Disetujui`, `Ready`, `Tercatat di Pengeluaran`), amber (`Menunggu Pembayaran`, `Mendekati Kedaluwarsa`, `Perlu Review`), merah (`Kedaluwarsa`, `Ditolak`, `Gagal`), biru/netral (`Draft`, `Diproses`). | **Pass (Internal QA)** |
| **Konfirmasi sebelum perubahan penting** | Transaksi Voice POS mewajibkan review keranjang & tombol konfirmasi eksplisit sebelum membuat order pembayaran; item `AMBIGUOUS`/`NOT_FOUND` memblokir auto-add tanpa koreksi kasir; OCR mewajibkan human verification sebelum approve; Laporan Keuangan memakai alur `Draft → Submitted → Approved`. | **Pass (Internal QA)** |
| **Pesan kesalahan yang sederhana** | Gagal jaringan di Dashboard menampilkan pesan ramah + tombol `Coba Lagi` (diverifikasi via unit test & browser); login salah tidak membocorkan detail kredensial; peringatan aritmetika OCR ditampilkan dalam Bahasa Indonesia yang jelas. | **Pass (Internal QA)** |
| **Tidak memadati satu layar** | Setiap modul memisahkan daftar/ringkasan dan panel detail/aksi (split pane atau tab terstruktur); Supplier Portal hanya menampilkan data miliknya tanpa metrik internal toko yang tidak relevan. | **Pass (Internal QA)** |

---

## 2. Evaluasi Usability per Peran Pemangku Kepentingan (5 Role Walkthrough)

### 2.1 Cashier (`kasir`)
- **Rute yang Diuji:** `/login` → `/pos` (Voice POS, Cart Editing, Dynamic QRIS, Status Check, Final Receipt).
- **Tugas Utama & Hasil Walkthrough:**
  1. Unggah/rekam audio pesanan (`order_suara_qa.wav`) dan telaah item terdeteksi → **Pass** (produk `Bakpia Original` × 2 dan `Keripik Singkong` × 3 langsung dipetakan dengan subtotal `Rp 95.000`).
  2. Tinjau validasi FEFO dan konfirmasi pesanan → **Pass** (ringkasan pesanan dan total jelas sebelum membuat QRIS).
  3. Tampilkan Dynamic QRIS ke pelanggan → **Pass** setelah perbaikan **BUG-003** (QR lokal `data:image/png;base64,...` berukuran `208×208` px tampil jernih bahkan tanpa ketergantungan host CDN eksternal).
  4. Klik `Periksa Status` saat pembayaran masih pending → **Pass** setelah perbaikan **BUG-004** (HTTP 200 dengan indikator status menunggu tanpa error 422).
  5. Terima status lunas dan tampilkan struk akhir → **Pass** (Final Receipt `Rp 95.000` dengan metode QRIS dan status terverifikasi tampil otomatis setelah webhook valid).
  6. Pengaman item ambigu (`AMBIGUOUS`) → **Pass** (terverifikasi via Vitest `phase15-qa-reliability.test.tsx`: kasir diminta memilih kandidat secara manual sebelum masuk keranjang).
- **Catatan Usability untuk Field UAT:** Perlu observasi langsung kecepatan kasir menggunakan tombol mikrofon di perangkat tablet/smartphone murah dengan koneksi 4G toko nyata serta jarak pindai QRIS dari layar kasir.

### 2.2 Store Administrator (`admin`)
- **Rute yang Diuji:** `/products`, `/consignment`, `/inventory`, `/ocr`.
- **Tugas Utama & Hasil Walkthrough:**
  1. Buka katalog produk & pencarian → **Pass** (load `1.805 ms`, tabel responsif, alias produk mudah dilihat).
  2. Pindai/masukkan payload QR Pemasok pada Penerimaan Konsinyasi (`KULAKAN:SUPPLIER:V1:...`) → **Pass** (load `549 ms`, otomatis mengidentifikasi `Bakpia Pathok Sentosa (SUP-BP-01)` beserta perjanjian aktif).
  3. Verifikasi pemotongan stok FEFO dan isolasi batch kedaluwarsa di `/inventory` → **Pass** (batch `BCH-LIVE-NEAR-01` berkurang `6 → 4`, sedangkan `BCH-LIVE-EXPIRED-00` tetap `4/4` dengan lencana `Kedaluwarsa` dan tidak pernah terpotong).
  4. Unggah nota fisik di `/ocr`, koreksi total dari OCR ke `Rp 36.000`, setujui, lalu catat ke buku kas pengeluaran → **Pass** setelah perbaikan **BUG-001** dan **BUG-002** (dokumen berstatus `extracted` kini langsung dapat diedit & disetujui; tombol `Catat ke Pengeluaran` menghasilkan `EXP-20261129-AC1CCF8E` dan menampilkan lencana `Tercatat di Pengeluaran`).
- **Catatan Usability untuk Field UAT:** Perlu evaluasi kenyamanan form penerimaan konsinyasi beritem banyak (> 10 SKU dalam 1 pengiriman) dan pencahayaan kamera ponsel admin saat memotret nota termal pudar.

### 2.3 Store Owner (`owner`)
- **Rute yang Diuji:** `/dashboard` (`Hari Ini` & `7 Hari`), `/reports`, `/settings` (Audit Log).
- **Tugas Utama & Hasil Walkthrough:**
  1. Evaluasi ringkasan operasional pada `/dashboard` → **Pass** (load `1.636 ms` untuk `Hari Ini`, `2.427 ms` untuk `7 Hari`; pemisahan `Omzet Rp 95.000`, `Pengeluaran Rp 36.000`, `Hak Pemasok Rp 40.000` terbaca jelas dan konsisten).
  2. Buat, ajukan, dan setujui laporan keuangan harian (`FIN-20261205-E40A6A22`) → **Pass** (load `687 ms`, angka penjualan, COGS toko, hak pemasok, komisi toko, pengeluaran OCR, dan estimasi laba bersih tersaji terpisah sesuai PRD).
  3. Periksa jejak audit aktivitas di `/settings` → **Pass** (load `923 ms`, seluruh aksi penting `pos_order.confirmed`, `payment.settled`, `ocr_document.approved`, `expense.created_from_ocr`, `financial_report.approved` tercatat rapi dengan aktor dan waktu).
- **Catatan Usability untuk Field UAT:** Perlu validasi langsung apakah pemilik toko UMKM langsung memahami perbedaan antara *Omzet Bruto*, *Kas Masuk Bersih Toko*, dan *Kewajiban Hak Pemasok* tanpa perlu pelatihan panjang.

### 2.4 Supplier (`pemasok.sentosa`)
- **Rute yang Diuji:** `/supplier-portal` + percobaan akses paksa rute terlarang (`/dashboard`, `/reports`, `/ocr`, `/settings`).
- **Tugas Utama & Hasil Walkthrough:**
  1. Lihat ringkasan profil, barang konsinyasi terjual, dan pernyataan bagi hasil yang telah disetujui → **Pass** (load `1.331 ms`; menampilkan `Bakpia Pathok Sentosa (SUP-BP-01)`, `2 unit` terjual, pernyataan disetujui `STL-20261205-A2D84066` senilai `Rp 40.000`).
  2. Isolasi tampilan & akses rute internal → **Pass** (tidak ada data pemasok lain yang terlihat; upaya akses langsung ke rute internal ditolak dengan aman).
- **Catatan Usability untuk Field UAT:** Perlu uji lapangan pada layar ponsel pemasok (360–390 px) untuk memastikan rincian per batch konsinyasi dan bukti bagi hasil mudah dipahami dan diunduh/dicetak bila diperlukan.

### 2.5 System Administrator (`sysadmin`)
- **Rute yang Diuji:** `/platform`.
- **Tugas Utama & Hasil Walkthrough:**
  1. Pantau status kesiapan layanan, latensi DB, jumlah akun terdaftar, dan isolasi multi-tenant → **Pass** (load `814 ms`; menampilkan status `Ready`, `DB Latency: 0.5 ms`, `6 akun`, serta banner isolasi multi-tenant yang jelas).
  2. Verifikasi pemisahan ruang kerja → **Pass** (`sysadmin` tidak memiliki akses tidak sah ke kasir toko maupun portal pribadi pemasok).

---

## 3. Pengujian Responsivitas & Kualitas Runtime Browser

| Aspek Pengujian | Hasil Observasi Live Chromium | Status |
| :--- | :--- | :--- |
| **Desktop (`1440×900`)** | 0 horizontal overflow, layout grid multi-kolom seimbang | **Pass** |
| **Tablet (`768×1024`)** | 0 horizontal overflow, kartu ringkasan dan tabel menyesuaikan bersih | **Pass** |
| **Mobile (`390×844`)** | 0 horizontal overflow, navigasi beralih ke drawer mobile | **Pass** |
| **Console Error Runtime** | **0 console errors** di seluruh 10 rute yang diuji | **Pass** |
| **Uncaught Page Exception / Crash** | **0 page crashes / blank screens** | **Pass** |
| **Waktu Muat Halaman Utama (Target PRD `<= 3.000 ms`)** | Rentang `549 ms – 2.427 ms` across seluruh 10 halaman (100% di bawah target 3 detik pada localhost) | **Pass (Localhost)** |

---

## 4. Temuan UX yang Diperbaiki & Catatan Peningkatan Lanjutan

### 4.1 Perbaikan UX pada Phase 15
1. **BUG-001 (OCR Review Blocker):** Sebelumnya, dokumen nota yang hasil ekstraksinya bersih (`extracted`) malah terkunci dari pengeditan dan tidak menampilkan tombol Setujui/Tolak. Kini alur verifikasi manusia konsisten untuk `extracted` maupun `needs_review`.
2. **BUG-002 (Jembatan OCR → Pengeluaran):** Sebelumnya, setelah nota pengeluaran disetujui, pengguna hanya melihat teks teknis mentah `ready_for_expense_phase11` tanpa tombol tindak lanjut. Kini tersedia panel `Catat ke Pengeluaran` satu klik dan lencana ramah `Tercatat di Pengeluaran`.
3. **BUG-003 (Reliabilitas Tampilan QRIS):** Sebelumnya, kode QRIS mengutamakan URL gambar eksternal yang bisa rusak pada jaringan terbatas/mock. Kini QR lokal berbasis EMVCo (`data:image/png;base64,...`) diprioritaskan agar kasir selalu mendapat gambar QRIS tajam seketika.

### 4.2 Rekomendasi UX untuk Phase 16 (Field Pilot)
- Mengukur waktu penyelesaian tugas (*Time-on-Task*) dan tingkat kesalahan klik pada kasir dan admin toko nyata saat jam sibuk.
- Melakukan kuesioner pasca-uji (*System Usability Scale / SUS* atau wawancara terstruktur) pada 5–10 pengguna UMKM nyata untuk memvalidasi target kepuasan pengguna PRD.
- Menambahkan dukungan *keyboard shortcut* cepat di `/pos` bagi kasir yang memilih fallback input manual saat suasana toko sangat bising.
