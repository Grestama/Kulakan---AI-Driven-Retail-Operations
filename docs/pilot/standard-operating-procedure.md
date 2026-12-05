# Standard Operating Procedure (SOP) Operasional Pilot — Kulakan

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** Phase 16 STEP 11.4 (14 SOP Operasional Wajib).

---

## SOP-01 — Login & Pengelolaan Sesi
1. Buka `/login` via HTTPS, masuk dengan email dan kata sandi pribadi.
2. Pada perangkat bersama, wajib klik **Logout** saat selesai shift.
3. Jika lupa kata sandi atau akun terkunci sementara (`HTTP 429` akibat terlalu banyak percobaan), tunggu 1 menit atau hubungi Store Owner / System Admin.

## SOP-02 — Setup Produk & Alias Suara
1. Store Owner / Store Admin membuka `/products` → klik **Tambah Produk**.
2. Isi nama resmi, kategori, satuan, harga jual eksak, stok minimum, dan perkiraan umur simpan (`shelf_life_days`).
3. Tambahkan 2–5 **Alias Suara** sesuai sebutan sehari-hari pelanggan/kasir (mis. *"bakpia ijo"*, *"bakpia ori"*).

## SOP-03 — Transaksi Penjualan (Voice POS & Fallback Manual)
1. Buka `/pos`. Jika Voice AI aktif, tekan **Mulai Rekam**, ucapkan pesanan, tekan **Hentikan**, lalu tinjau setiap item hasil ekstraksi.
2. Apabila ada item `AMBIGUOUS` / `NOT_FOUND`, atau jika Voice AI sedang nonaktif (`AI_INFERENCE_ENABLED=false`) / suasana toko bising, pilih produk langsung dari daftar **Katalog Manual**.
3. Periksa kuantitas, klik **Tinjau & Validasi FEFO**, pastikan stok cukup, lalu klik **Konfirmasi Pesanan**.

## SOP-04 — Verifikasi Pembayaran Dynamic QRIS
1. Setelah pesanan terkonfirmasi (`awaiting_payment`), klik **Buat QRIS** dan tampilkan kode QR kepada pelanggan.
2. Tunggu pembaruan status otomatis dari webhook backend. Jika pelanggan menunjukkan bukti bayar namun layar belum berubah dalam 5–10 detik, klik **Periksa Status**.
3. **Aturan Mutlak:** Jangan menyerahkan barang sebelum status resmi di aplikasi adalah **Lunas (`paid`)** dan Struk Akhir tampil. Jika QRIS kedaluwarsa (`expired`), buat permintaan QRIS ulang dari order terkait atau batalkan pesanan secara resmi.

## SOP-05 — Registrasi Pemasok & QR Identitas Pemasok
1. Store Owner membuka `/suppliers` → tambah data mitra pemasok (nama, kode pemasok, kontak) → tautkan produk yang dipasok.
2. Buat & setujui Perjanjian Konsinyasi pada `/consignment`.
3. Generate **QR Identitas Pemasok** (`KULAKAN:SUPPLIER:V1:...`), cetak atau kirimkan ke pemasok, serta buat akun login Portal Pemasok bila pemasok akan memantau bagi hasil secara mandiri.
4. Jika QR pemasok hilang/bocor, Store Owner segera klik **Cabut / Regenerasi QR**.

## SOP-06 — Pemindaian QR Pemasok Saat Kedatangan Barang
1. Saat pemasok datang membawa barang titipan, Store Admin membuka `/consignment` → klik **Pindai QR Pemasok**.
2. Arahkan kamera ke kartu QR pemasok (atau masukkan kode payload QR). Pastikan nama pemasok dan kode yang muncul cocok dengan pemasok di lokasi. *(Catatan: QRIS pembayaran pelanggan akan otomatis ditolak oleh pemindai ini.)*

## SOP-07 — Penerimaan Barang Konsinyasi
1. Pilih perjanjian konsinyasi aktif, masukkan daftar produk, jumlah fisik diterima, harga pokok/kesepakatan, dan **tanggal kedaluwarsa aktual**.
2. Jika tanggal kedaluwarsa belum tercantum di kemasan, pilih status **Perlu Inspeksi** (dilarang mengarang tanggal).
3. Verifikasi ulang jumlah fisik bersama pemasok, lalu klik **Konfirmasi Penerimaan** untuk menerbitkan tanda terima digital dan membentuk batch stok baru di `/inventory`.

## SOP-08 — Pemeriksaan Inventori & Penyesuaian Stok
1. Buka `/inventory` untuk memeriksa stok tersedia per produk dan per batch (terpisah antara barang milik toko vs konsinyasi).
2. Jika terjadi barang rusak, retur pemasok, atau selisih opname fisik, gunakan menu **Penyesuaian Stok** dengan alasan jelas — seluruh perubahan tercatat sebagai mutasi append-only di `stock_movements`.

## SOP-09 — Pemantauan Kedaluwarsa & Notifikasi Kritis
1. Setiap pagi pukul `07:00 WIB`, sistem cron non-AI (`scripts.run_alert_checks`) mengevaluasi batch mendekati kedaluwarsa dan stok di bawah ambang minimum.
2. Store Admin / Store Owner memeriksa ikon **Notifikasi** dan bagian **Batch Kritis** di `/dashboard` serta `/inventory`.
3. Pisahkan barang yang sudah kedaluwarsa dari rak penjualan fisik (sistem otomatis memblokir batch kedaluwarsa agar tidak terjual di POS) dan catat pemusnahan/retur.

## SOP-10 — Digitalisasi & Verifikasi Nota Fisik (OCR)
1. Store Admin membuka `/ocr`, pilih jenis nota (`expense_receipt` / `consignment_receipt` / dll.), lalu foto/unggah nota dalam kondisi pencahayaan terang dan fokus tajam.
2. Jika OCR AI diaktifkan operator, klik **Proses OCR**; jika OCR AI masih nonaktif (`AI_INFERENCE_ENABLED=false`), catat pengeluaran langsung secara manual di `/reports` sambil menyimpan foto nota sebagai arsip privat.
3. Pada layar side-by-side **Periksa Nota**, cocokkan setiap field (nomor nota, tanggal, pemasok, daftar item, grand total) dengan gambar nota asli, koreksi bila perlu, selesaikan peringatan duplikat jika ada, lalu klik **Setujui**.
4. Untuk nota pengeluaran yang disetujui, klik **Catat ke Pengeluaran** agar otomatis masuk ke buku kas dan memunculkan lencana **Tercatat di Pengeluaran**.

## SOP-11 — Penutupan Harian (Daily Closing)
1. Menjelang tutup toko, pastikan seluruh transaksi QRIS pending telah diverifikasi (`Periksa Status` / dibatalkan bila pelanggan batal membeli).
2. Store Owner membuka `/reports`, buat/periksa Laporan Keuangan Harian (`daily`), cocokkan **Omzet Bruto**, **Pengeluaran**, **COGS Barang Toko**, **Hak Pemasok**, dan **Laba Bersih** dengan kas fisik & mutasi Midtrans.
3. Klik **Ajukan** lalu **Setujui Laporan**, dan unduh salinan CSV/PDF untuk arsip toko.

## SOP-12 — Rekonsiliasi & Bagi Hasil Pemasok
1. Pada akhir periode konsinyasi (mingguan/bulanan), Store Owner membuka tab **Bagi Hasil Pemasok** di `/reports`.
2. Periksa rincian unit terjual per batch konsinyasi dan nominal hak pemasok.
3. Klik **Setujui Pernyataan Bagi Hasil** agar pernyataan resmi otomatis tampil di `/supplier-portal` milik pemasok bersangkutan, lalu lakukan transfer pembayaran sesuai kesepakatan toko.

## SOP-13 — Pelaporan Masalah (Issue Reporting)
1. Catat setiap kendala (waktu kejadian, peran/akun, halaman, pesan error, tangkapan layar, dan `X-Request-ID` bila ada) menggunakan [issue-reporting-template.md](./issue-reporting-template.md).
2. Untuk insiden P1 (kasir tidak bisa transaksi / pembayaran tidak terverifikasi), langsung aktifkan fallback operasional (POS manual / pengecekan dashboard Midtrans) dan hubungi tim teknis.

## SOP-14 — Backup & Pemulihan Operasional
1. Operator teknis memastikan backup database harian berhasil pasca jam tutup toko (`22:00 WIB`) sesuai [backup-and-recovery.md](../deployment/backup-and-recovery.md).
2. Uji pemulihan berkala hanya dilakukan pada database terisolasi — **dilarang** menimpa database operasional aktif.
