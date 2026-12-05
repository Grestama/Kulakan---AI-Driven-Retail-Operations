# Pilot Test Scenarios — Kulakan Field Pilot (PRD Section 19.4)

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan PRD:** Halaman 75 (Aktivitas Pilot Testing: transaksi suara, OCR nota berizin, QR pemasok, konsistensi stok, notifikasi kedaluwarsa, rekonsiliasi pemasok, dan pengukuran waktu administrasi).

---

## Daftar Skenario Uji Pilot Bersama Toko Mitra

| ID | Skenario Pilot | Peran Pelaksana | Prasyarat AI / Eksternal | Bukti Keberhasilan (Pass Criteria) |
| :--- | :--- | :--- | :--- | :--- |
| **PLT-01** | **Onboarding & Login Multi-Peran** | Owner, Kasir, Admin, 2 Pemasok | Staging HTTPS + DB Live | Seluruh 5 akun berhasil login, menu sesuai RBAC, rute terlarang diblokir `403`. |
| **PLT-02** | **Setup Katalog & Alias Produk Toko Nyata** | Store Admin / Owner | Non-AI | Minimal 15–30 SKU utama toko + alias bahasa lokal tersimpan tanpa duplikasi. |
| **PLT-03** | **Registrasi Pemasok & Pemindaian QR Fisik** | Owner & Admin | Kamera perangkat (HTTPS) | QR pemasok tercetak dipindai di `/consignment` → mengidentifikasi pemasok tepat `< 3 detik`; QRIS pembayaran ditolak. |
| **PLT-04** | **Penerimaan Barang Konsinyasi & Batch FEFO** | Store Admin | Non-AI | Penerimaan dikonfirmasi → tanda terima digital terbit + batch dengan `expiry_date` terbentuk di `/inventory`. |
| **PLT-05** | **Transaksi POS Manual + Dynamic QRIS Sandbox** | Cashier | Midtrans Sandbox HTTPS | Pesanan terkonfirmasi → QRIS muncul → simulasi bayar Sandbox → webhook update otomatis → stok FEFO berkurang tepat 1× → struk akhir muncul. |
| **PLT-06** | **Transaksi POS Berbasis Suara (Manual Opt-In AI)** | Cashier | `AI_INFERENCE_ENABLED=true` + Whisper Live (uji terpisah!) | 15–20 ujaran kasir nyata dicatat tingkat akurasi ekstraksi item & waktu respons (`<= 5 detik`); item ambigu/bising aman melalui koreksi kasir. |
| **PLT-07** | **Uji Fallback Saat AI Nonaktif / Gangguan** | Cashier & Admin | `AI_INFERENCE_ENABLED=false` | POS manual dan operasional inti tetap berjalan 100% tanpa crash; pesan jelas tampil saat tombol AI ditekan. |
| **PLT-08** | **Scan Nota Fisik Berizin via OCR (Manual Opt-In AI)** | Store Admin | `AI_INFERENCE_ENABLED=true` + OCR Live + Izin Mitra | 10 nota fisik nyata difoto → diekstrak → diverifikasi side-by-side → disetujui → dicatat ke Pengeluaran (`Catat ke Pengeluaran`). |
| **PLT-09** | **Deteksi Duplikat Nota & Kualitas Buram** | Store Admin | Private S3 + OpenCV | Foto buram/gelap ditolak cepat dengan panduan foto ulang; unggah nota yang sama memunculkan peringatan duplikat (`FR-023`). |
| **PLT-10** | **Notifikasi Stok Kritis & Mendekati Kedaluwarsa** | Owner & Admin | Cron `run_alert_checks` | Batch mendekati kedaluwarsa & stok kritis muncul di notifikasi dan Dashboard; batch kedaluwarsa diblokir di POS. |
| **PLT-11** | **Daily Closing & Rekonsiliasi Laporan Keuangan** | Store Owner | Non-AI | Laporan harian disetujui; selisih omzet, COGS, hak pemasok, pengeluaran, dan stok terhadap catatan manual = `Rp 0` & `0 unit`; ekspor CSV/PDF sukses. |
| **PLT-12** | **Verifikasi Portal Pemasok & Isolasi Data** | Pemasok A & Pemasok B | Non-AI | Pemasok A hanya melihat stok & settlement disetujui miliknya; 0 data Pemasok B terlihat; waktu rekonsiliasi dicatat. |
| **PLT-13** | **Pengukuran Baseline vs Pilot Administrasi** | Tim Evaluasi & Owner | Lembar KPI | Waktu transaksi, closing harian, dan rekonsiliasi konsinyasi diukur nyata di `kpi-measurement-template.md`. |
