# Issue Reporting Template — Kulakan Pilot

**Versi Dokumen:** 1.0  
**Tujuan:** Formulir standar pelaporan kendala teknis, bug aplikasi, ketidakcocokan stok/keuangan, atau kendala operasional selama masa pilot bersama toko mitra.

---

## 1. Template Laporan Kendala (Salin untuk Setiap Insiden)

```markdown
### Issue ID: PLT-ISS-[Nomor Urut]

- **Tanggal & Waktu Kejadian (WIB):** [YYYY-MM-DD HH:MM]
- **Lingkungan:** [Staging / Pilot]
- **Pelapor & Peran:** [Nama — Store Owner / Cashier / Store Admin / Supplier / SysAdmin]
- **Perangkat & Browser:** [Contoh: Android Samsung A54 — Chrome 131 / Laptop Windows — Edge]
- **Koneksi Jaringan:** [Wi-Fi Toko / 4G Tethering]
- **Halaman / Fitur Terdampak:** [Contoh: /pos, /ocr, /consignment, /reports, /supplier-portal]
- **Severity:** [ ] P1-Critical (Transaksi/Pembayaran/Data terhenti)  [ ] P2-High  [ ] P3-Medium  [ ] P4-Low
- **Mode AI saat kejadian:** [ ] AI Nonaktif (AI_INFERENCE_ENABLED=false)  [ ] AI Aktif Manual

#### Ringkasan Masalah
[Jelaskan secara singkat apa yang terjadi.]

#### Langkah Reproduksi
1. [Langkah 1]
2. [Langkah 2]
3. [Langkah 3]

#### Hasil yang Diharapkan vs Hasil Aktual
- **Diharapkan:** [...]
- **Aktual:** [...]

#### Bukti Teknis (Jangan sertakan password atau API key!)
- **Pesan Error di Layar:** [...]
- **X-Request-ID (bila tersedia di pesan error/network):** [...]
- **Nomor Transaksi / Kode Batch / ID Nota (jika terkait):** [...]
- **Tangkapan Layar / Foto:** [Lampirkan]

#### Tindakan Fallback Sementara yang Dilakukan di Toko
- [Contoh: Transaksi dilanjutkan menggunakan input POS manual / status QRIS dicek di dashboard Midtrans]

#### Status Tindak Lanjut Tim Teknis
- **Akar Masalah:** [Diisi Tim Teknis]
- **Tindakan Perbaikan:** [Diisi Tim Teknis]
- **Status:** [ ] Open  [ ] In Progress  [ ] Resolved  [ ] Verified by Store
```

---

## 2. Panduan Klasifikasi Severity Pilot

- **P1 — Critical:** Aplikasi tidak bisa diakses, gagal login total, kesalahan perhitungan nominal transaksi/stok ganda/hak pemasok, atau kebocoran data antar pemasok. *(Target respons segera + aktifkan fallback operasional.)*
- **P2 — High:** Salah satu alur utama terhambat (mis. QRIS gagal muncul, penerimaan konsinyasi gagal tersimpan) namun ada workaround sementara.
- **P3 — Medium:** Ketidaknyamanan UI/UX, kesalahan salinan teks, atau akurasi pengenalan suara/OCR pada kasus tertentu yang masih bisa dikoreksi manual.
- **P4 — Low:** Saran fitur tambahan atau penyempurnaan minor pasca-pilot.
