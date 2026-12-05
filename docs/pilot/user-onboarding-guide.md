# User Onboarding Guide — Kulakan Pilot

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Sasaran Pembaca:** Store Owner, Cashier, Store Administrator, Supplier, dan System Administrator pada toko mitra pilot.

---

## 1. Cara Masuk & Menjaga Keamanan Akun

1. Buka alamat aplikasi Kulakan (`https://<pilot-domain>/login`) menggunakan Google Chrome, Microsoft Edge, atau Safari versi terbaru.
2. Masukkan email dan kata sandi pribadi yang diberikan oleh Pemilik Toko atau Administrator Sistem.
3. **Jangan berbagi akun** antar kasir atau antar pemasok karena setiap aksi penting tercatat di Audit Log atas nama akun Anda.
4. Selalu klik **Keluar (Logout)** saat pergantian shift pada perangkat kasir bersama.

---

## 2. Panduan Cepat per Peran

### A. Kasir (`Cashier`) — Menu Utama: `/pos`
1. **Transaksi Manual (Selalu Tersedia):** Ketik atau pilih produk dari katalog, atur jumlah, klik **Tinjau & Validasi**, lalu **Konfirmasi Pesanan**.
2. **Transaksi Suara (Jika AI Diaktifkan Operator):** Klik **Mulai Rekam**, ucapkan pesanan alami (mis. *"Dua bakpia kacang hijau sama tiga keripik singkong"*), lalu klik **Hentikan**.
3. **Wajib Periksa Sebelum Masuk Keranjang:** Jika muncul tanda *Ambigu* atau *Tidak Ditemukan*, pilih produk yang benar secara manual — sistem tidak pernah menebak harga atau memaksa item ambigu.
4. **Pembayaran Dynamic QRIS:** Klik **Buat QRIS**, tunjukkan QR ke pelanggan. Klik **Periksa Status** bila pelanggan sudah membayar namun layar belum berubah.
5. **Struk Akhir:** Hanya serahkan barang dan cetak/tunjukkan struk setelah status resmi berubah menjadi **Lunas (`paid`)**. Jika layanan suara nonaktif/gangguan, langsung lanjutkan dengan input manual.

### B. Admin Toko (`Store Administrator`) — Menu: `/products`, `/suppliers`, `/consignment`, `/inventory`, `/ocr`
1. **Produk & Alias (`/products`):** Tambahkan nama resmi produk, harga jual, satuan, serta *alias suara* (mis. `"bakpia ori"`, `"bakpia ijo"`) agar perintah suara lebih akurat.
2. **Penerimaan Konsinyasi (`/consignment`):** Pindai QR unik milik pemasok (`KULAKAN:SUPPLIER:V1:...`), pilih perjanjian konsinyasi aktif, masukkan jumlah barang masuk & **tanggal kedaluwarsa** (atau tandai *Belum Diketahui — Perlu Inspeksi* bila label belum jelas; jangan mengarang tanggal!), lalu klik **Konfirmasi Penerimaan** agar batch stok otomatis tercatat.
3. **Inventori & FEFO (`/inventory`):** Pantau batch yang mendekati kedaluwarsa (berlabel amber/merah). Sistem otomatis memprioritaskan batch tercepat kedaluwarsa (FEFO) saat penjualan dan memblokir batch kedaluwarsa.
4. **Scan Nota (`/ocr`):** Foto nota fisik di tempat terang, tidak buram, dan seluruh tepi nota terlihat. Jika OCR AI aktif, klik proses lalu **wajib periksa & koreksi angka** pada tampilan side-by-side *Periksa Nota* sebelum klik **Setujui**. Untuk nota pengeluaran yang disetujui, klik **Catat ke Pengeluaran**.

### C. Pemilik Toko (`Store Owner`) — Menu: `/dashboard`, `/reports`, `/settings` + akses manajemen penuh toko
1. **Dashboard (`/dashboard`):** Pantau ringkasan `Hari Ini` / `7 Hari` mencakup Omzet Bruto, Jumlah Transaksi, Pengeluaran, Hak Pemasok, Stok Kritis, dan Batch Mendekati Kedaluwarsa.
2. **Laporan & Persetujuan (`/reports`):** Tinjau pemisahan antara **Omzet Penjualan**, **COGS Barang Toko**, **Hak Bagi Hasil Pemasok**, **Pengeluaran**, dan **Estimasi Laba Bersih**. Ajukan dan klik **Setujui Laporan** setelah angka terverifikasi, lalu ekspor CSV/PDF bila diperlukan.
3. **Pengaturan & Audit (`/settings`):** Kelola akun staf toko, atur ambang peringatan stok & kedaluwarsa, serta tinjau jejak aktivitas pada Audit Log.

### D. Mitra Pemasok (`Supplier`) — Menu Khusus: `/supplier-portal`
1. Masuk menggunakan akun pemasok yang dibuatkan oleh Pemilik Toko.
2. Lihat daftar barang konsinyasi Anda yang diterima toko, sisa stok, barang terjual, serta **Pernyataan Bagi Hasil yang telah disetujui toko**.
3. Data Anda terisolasi sepenuhnya — Anda tidak dapat melihat data pemasok lain maupun laporan internal toko.

### E. System Administrator (`System Administrator`) — Menu: `/platform`
1. Pantau status kesiapan layanan (`Ready`), latensi database, jumlah akun terdaftar, dan kelola provisioning awal toko/owner melalui CLI/panel platform.
2. Tidak mengakses data kasir/transaksi pribadi toko tanpa otorisasi resmi.
