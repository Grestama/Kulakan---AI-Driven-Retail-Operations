# Phase 11 — Business Readiness, Product Validation & Final Demo Preparation Report

**Proyek:** KULAKAN — *Nota Pintar & Manajemen Operasional Berbasis Batch FEFO untuk UMKM Kuliner*  
**Tanggal Penyusunan:** 9 Desember 2026  
**Prinsip Penyusunan:** Seluruh status fitur, metrik pengujian, dan batasan disusun secara jujur berdasarkan implementasi aktual, hasil pengujian otomatis, evaluasi dataset `CORD-v2`, serta audit terhadap `Laporan Kritik dan Solusi Proposal Kulakan.pdf`.

---

## 1. Fokus Produk & Proposisi Nilai Inti (*Nota Pintar*)

Kulakan dipusatkan pada alur inti **Nota Pintar**:
> **Foto Nota Belanja (oleh Pemilik UMKM)** → **OCR & Ekstraksi Terstruktur** → **Pemeriksaan & Koreksi Human-in-the-Loop (HITL)** → **Konfirmasi Pembelian** → **Batch Inventaris & Urutan FEFO** → **Konsumsi Bahan Berbasis Resep & Waste** → **Perencanaan Belanja & Pemantauan Kenaikan Harga Pemasok**.

- **Pemilik UMKM sebagai pengendali utama:** Pemasok tidak diwajibkan mengetik ulang nota atau menggunakan aplikasi khusus. Kanal WhatsApp pemasok & konsinyasi QR bersifat **opsional**.
- **Web sebagai sumber kebenaran utama:** Operasi kompleks (review OCR, manajemen resep versi, stock opname, persetujuan daftar belanja) dijalankan di aplikasi web; WhatsApp hanya kanal operasional tambahan berbasis perintah allowlist.

---

## 2. Matriks Status Implementasi Fitur Aktual (Honest Feature Maturity Matrix)

| Feature | Implementation Status | Evidence | Limitation | Demo Eligibility |
|---|---|---|---|---|
| **Upload Foto Nota & Manajemen Pembelian (`purchases`)** | **WORKING** | `backend/app/modules/ocr/`, `purchases/`, migration `0013`–`0015`, unit & integration tests | Bergantung kualitas foto & pencahayaan nota fisik | **Wajib Demo (Core)** |
| **OCR Ekstraksi & Human-in-the-Loop (HITL) Correction** | **WORKING** (Pipeline & Audit HITL) / **NEEDS TUNING** (Engine Lokal) | Evaluasi nyata 30 nota `CORD-v2` (`docs/qa/phase4-ocr-audit-and-evaluation.md`): Track A WinRT lokal `en-US` `CER=65,89%`, `F1=0,00`; Track B parser teks GT `grand_total Exact=12/30 (40%)`; `thresholds_calibrated=false`. Uji sintetis 20 nota: `92,23%` (diakui sintetis). | OCR lokal Windows belum terkalibrasi untuk nota Indonesia berdesain kompleks/tulisan tangan; wajib HITL koreksi pengguna & cloud/VLM OCR terukur pada produksi. | **Demo dengan Transparansi HITL** |
| **Batch Inventory, Konversi Satuan Eksak & FEFO** | **WORKING** | `backend/app/modules/inventory/` (`units.py`, `fefo_service.py`), migration `0015`, unit tests Phase 5 | Tidak mengonversi massa↔volume tanpa densitas atau kemasan tanpa `pack_size` (sengaja demi akurasi). | **Wajib Demo (Core)** |
| **Resep Versi (BOM), Konsumsi FEFO Otomatis, Reversal, Waste & Stock Opname** | **WORKING** | `backend/app/modules/kitchen/`, migration `0016`, `test_phase6_consumption_waste.py`, tab UI `/inventory?tab=recipes|consumption|waste|opname` | Membutuhkan pemilik melengkapi resep menu agar potongan otomatis berjalan. | **Wajib Demo (Core)** |
| **Procurement Intelligence (Stock Snapshot, Smart Restock, Daftar Belanja, Price Alerts, Belanja Besok Capacity)** | **WORKING** | `backend/app/modules/procurement/`, migration `0017`, `test_phase7_procurement.py`, tab UI `/inventory?tab=procurement` | Rekomendasi bersifat *rule-based* (`Target - ProjectedAvailable`) & kapasitas teoretis; **bukan** model prediksi permintaan ML (`forecasting_readiness = not_ready_insufficient_data`). | **Wajib Demo (Core)** |
| **WhatsApp Operational Bot (Official Meta Cloud API + Account Link + Rate Card)** | **WORKING (Backend & Web Simulator)** / **SIMULATED (Tanpa Kredensial Meta Live)** | `backend/app/modules/whatsapp/` (`command_router.py`, `ops_service.py`, `usage_service.py`), migration `0018`, `test_phase8_whatsapp_ops.py`, UI `/settings` | Pengiriman live ke WhatsApp memerlukan konfigurasi `WHATSAPP_ACCESS_TOKEN`, `PHONE_NUMBER_ID`, & verifikasi Meta Business Manager saat produksi. | **Demo Singkat via Simulator Web (Jujur berlabel DEMO)** |
| **Pembayaran QRIS (Midtrans SHA-512 Webhook)** | **WORKING (Sandbox/Mock + Verifier)** / **OPTIONAL** | `backend/app/integrations/midtrans/signature.py`, `payments/`, `test_phase9_security_hardening.py` | Terpisah dari fitur inti manajemen stok; produksi memerlukan akun merchant Midtrans aktif. | **Opsional / Q&A** |
| **Portal Pemasok & Konsinyasi QR (4 Jenis QR Terpisah)** | **WORKING** (Opsional untuk model konsinyasi) | `supplier_qr`, `shipments`, `supplier-portal`, Phase 13–15 tests | Khusus UMKM yang memakai skema konsinyasi; tidak diwajibkan untuk pembelian bahan baku biasa. | **Opsional / Q&A** |
| **Voice POS & Bahasa Daerah** | **SIMULATED / ROADMAP** | Endpoint NLU dasar tersedia (`/api/v1/voice`); **0 kalimat live audio bahasa daerah tervalidasi** (target 50 kalimat belum diuji lapangan). | **Tidak boleh** diklaim akurat untuk bahasa daerah sebelum pengujian 50 kalimat nyata. | **ROADMAP (Jangan didemokan sebagai fitur jadi)** |
| **Prediksi Permintaan ML & Diskon Dinamis** | **ROADMAP** | Audit `GET /api/v1/procurement/forecasting-readiness` secara jujur melaporkan `not_ready_insufficient_data` (<30 hari penjualan). | Membutuhkan minimal 30 hari transaksi penjualan final & 10 nota historis per UMKM. | **ROADMAP** |

---

## 3. Audit Referensi & Klaim Proposal (`Laporan Kritik` Halaman 1–5)

Seluruh koreksi referensi dari `Laporan Kritik dan Solusi Proposal Kulakan.pdf` wajib dipatuhi dalam pitch deck dan makalah akhir:
1. **Referensi `[1]` (RIGGS — Tesseract OCR):** Tidak melaporkan angka akurasi maupun uji tulisan tangan → **jangan** dikutip sebagai bukti akurasi OCR. Gunakan data pengujian internal Kulakan pada 30 nota `CORD-v2` secara terbuka (termasuk temuan kelemahan engine lokal & peran wajib HITL).
2. **Referensi `[2]` (JOISM):** Studi tentang chatbot penjualan & konsultasi rakitan komputer → hanya relevan sebagai latar kelayakan arsitektur chatbot WhatsApp berbasis perintah, bukan bukti kebutuhan pemasok kuliner.
3. **Referensi `[3]` (Cranfield — FEFO):** Pisahkan literatur tantangan FEFO dari klaim wawancara lapangan (*70 menit rekap nota* harus dicatat sebagai **pernyataan narasumber wawancara**, bukan hasil pengukuran stopwatch).
4. **Referensi `[4]` (Koreksi Penulis):** Penulis yang benar adalah **R. D. Kumalasari, R. Riduwan, dan A. Sutanto** (bukan hanya *"A. Sutanto"*). Baik `[4]` maupun `[5]` tidak membahas bukti transfer QRIS palsu → klaim masalah QRIS palsu wajib disandarkan pada hasil wawancara UMKM atau rujukan resmi BI/ASPI, dan solusinya adalah **verifikasi webhook SHA-512 server penyedia pembayaran**, bukan AI.
5. **Referensi `[6]` (Wageningen — Dynamic Discount):** Studi tentang produk ritel segar siap jual → tidak tepat diterapkan pada bahan baku mentah dapur; dipindahkan ke luar cakupan inti.

---

## 4. Perbandingan Kompetitor Terverifikasi (Mingo & CatatWA)

Berdasarkan verifikasi situs & laporan kritik (9 Desember 2026):

| Dimensi | **Mingo (`mingo.id`)** | **CatatWA (`catatwa.id`)** | **Kulakan (*Nota Pintar*)** |
|---|---|---|---|
| **Kanal Utama** | Chat WhatsApp (teks, foto nota, voice note) | Chat WhatsApp + Web Dashboard | **Web Aplikasi Utama** + WhatsApp Perintah Operasional (Opsional, Meta Cloud API resmi) |
| **Fokus Nilai** | Pencatatan keuangan/pembukuan pribadi & usaha via WA (paket Rp 15.000/bln disebut di laporan kritik) | Pencatatan transaksi, multi-dompet, utang-piutang, stok dasar, ekspor PDF/Excel | **Keputusan Operasional Bahan Baku Kuliner:** Nota → Batch FEFO → Urutan Pakai & Masa Simpan → Resep/Konsumsi/Waste → Rekomendasi Belanja & Deteksi Kenaikan Harga Pemasok |
| **Batch & FEFO Masa Simpan** | Tidak ditemukan sebagai fitur inti | Tidak ditemukan sebagai fitur inti | **Ada & Teruji** (batch per pembelian, prioritas FEFO, blokir stok kedaluwarsa, opname 9-komponen) |
| **Pemantauan Harga Pemasok Terkonversi Satuan** | Tidak ditemukan | Tidak ditemukan | **Ada & Teruji** (normalisasi kg↔gram/pack_size, banding pemasok sama & lintas pemasok) |

---

## 5. Model Bisnis & Unit Economics (3 Skenario Berbasis Biaya Aktual)

### A. Asumsi Biaya Operasional Variabel per UMKM / Bulan
- **Hosting & DB (amortisasi multi-tenant):** ~Rp 12.000/UMKM/bulan (skala 100 UMKM aktif pada 1 cluster managed PostgreSQL + backend + object storage privat).
- **OCR Cloud/VLM (bila mengaktifkan API komersial saat produksi):** ~30–60 nota/bulan × Rp 150–Rp 300/nota = **Rp 4.500 – Rp 18.000/bulan** (untuk paket gratis/uji lokal = Rp 0).
- **WhatsApp Cloud API (Indonesia `+62`, tarif Meta 2025/2026):**
  - Inbound: Rp 0.
  - Service (balasan perintah dlm 24 jam): **1.000 pesan/bulan GRATIS** (di atas itu Rp 356,65/pesan).
  - Utility (notifikasi proaktif kedaluwarsa/restock): Rp 356,65/pesan (+11% PPN = Rp 395,88).
  - Asumsi 30–120 notifikasi Utility/bulan: **Rp 11.876 – Rp 47.506/bulan** (terkendali oleh `whatsapp_store_quotas`).

### B. Proyeksi 3 Skenario Harga Langganan SaaS (Tanpa Klaim Prematur)

| Skenario | Harga / UMKM / Bulan | Biaya Variabel / UMKM / Bulan | Gross Margin / UMKM | Target UMKM Berbayar (Break-Even Fixed Ops Rp 15 Jt/bln) |
|---|---:|---:|---:|---:|
| **Konservatif (Starter Web-Only)** | Rp 49.000 | Rp 16.500 (Hosting + 30 OCR, WA 0 Utility) | Rp 32.500 (**66,3%**) | ~462 UMKM |
| **Base (Pro Nota Pintar + WA Ops Terbatas)** | Rp 99.000 | Rp 35.876 (Hosting + 60 OCR + 30 WA Utility) | Rp 63.124 (**63,8%**) | ~238 UMKM |
| **Optimis (Growth Multi-Cabang + WA Ops)** | Rp 179.000 | Rp 69.506 (Hosting + 120 OCR + 120 WA Utility) | Rp 109.494 (**61,2%**) | ~137 UMKM |

> **Status Validasi Willingness-to-Pay:** Harga di atas adalah model analitis awal yang **wajib divalidasi** melalui uji pilot lapangan sebelum peluncuran komersial.

---

## 6. Protokol Validasi Lapangan & Pilot (Menjawab Kritik Sampel Awal)

Karena validasi awal hanya melibatkan 2 usaha kuliner (belum cukup untuk generalisasi), rencana pilot 14 hari disiapkan secara terukur (tidak ada hasil wawancara yang dikarang):
- **Target Sampel Pilot:** Minimal **5–10 UMKM kuliner** (warung makan, kedai kopi, katering rumahan) + **2–3 pemasok bahan baku**.
- **Metrik yang Diukur Secara Empiris (Stopwatch & Log Sistem):**
  1. Waktu rekap nota manual vs alur Foto Nota + HITL Kulakan (detik/nota).
  2. Akurasi ekstraksi per kolom pada **30+ nota asli peserta pilot** (nama barang, qty, satuan, harga satuan, subtotal, total).
  3. Persentase bahan mendekati kedaluwarsa yang berhasil dipakai lebih dulu lewat daftar FEFO.
  4. Jumlah peringatan kenaikan harga pemasok yang ditindaklanjuti pemilik.
  5. Kesediaan membayar (*Willingness-to-Pay*) nyata setelah 14 hari pemakaian.

---

## 7. Naskah Demo 5 Menit (Berfokus pada Fitur WORKING Aktual)

| Menit | Alur yang Didemokan | Bukti Layar & Pesan Kunci |
|---|---|---|
| **0:00 – 0:45** | **Masalah & Fokus *Nota Pintar*** | Tunjukkan Dashboard operasional (`/dashboard`): pemilik UMKM langsung melihat bahan mendekati kedaluwarsa, ringkasan dapur, dan alert pengadaan — tanpa bergantung pada pemasok. |
| **0:45 – 1:45** | **Foto Nota → Review HITL → Konfirmasi Pembelian** | Unggah foto nota di `/ocr`, tunjukkan pemisahan hasil OCR vs koreksi pengguna (HITL), jelaskan secara jujur bahwa sistem **tidak pernah** menebak tanggal kedaluwarsa atau memposting stok tanpa konfirmasi pemilik. |
| **1:45 – 2:45** | **Batch Inventory & Urutan FEFO** | Buka `/inventory`: tunjukkan batch baru yang terbentuk, urutan prioritas FEFO (kedaluwarsa terdekat duluan), dan pemisahan stok layak pakai vs kedaluwarsa. |
| **2:45 – 3:45** | **Resep Versi → Konsumsi FEFO & Waste → Stock Opname** | Buka tab `Resep (BOM)`, `Konsumsi Bahan`, `Waste Dapur`, dan `Stock Opname`: tunjukkan transaksi terjual otomatis mengurangi batch tertua dan biaya waste dihitung ketat dari harga beli batch aktual. |
| **3:45 – 4:30** | **Procurement Intelligence & Deteksi Kenaikan Harga** | Buka tab `Pengadaan & Harga`: tunjukkan rekomendasi restock berbasis stok minimum (`Target - Projected`), peringatan kenaikan harga ternormalisasi satuan (`kg↔gram`), kapasitas porsi *rule-based*, serta transparansi status *Forecasting Readiness*. |
| **4:30 – 5:00** | **Kanal Tambahan WhatsApp Ops (Mode Simulator Demo)** | Buka `/settings` → `Kanal WhatsApp Ops`: ketik `BELANJA` dan `RINGKASAN`, tunjukkan penolakan otomatis atas pertanyaan umum (patuh Meta Policy Section 4.7) serta kalkulator biaya Meta Indonesia. |

---

## 8. Bank Pertanyaan & Jawaban Juri (23 Q&A Jujur & Teknis)

1. **Q: Berapa akurasi OCR Kulakan pada nota asli?**  
   **A:** Pada uji 30 nota asli `CORD-v2`, OCR lokal Windows `en-US` belum memadai (`CER 65,89%`, `F1 0,00`), sedangkan parser atas teks GT mencapai `40%` exact grand total; karena itu kami membangun pipeline HITL wajib-konfirmasi, jejak koreksi per field (`ocr_field_corrections`), dan arsitektur siap integrasi Vision OCR komersial/VLM saat produksi.
2. **Q: Mengapa angka 92,23% di laporan awal berbeda?**  
   **A:** `92,23%` berasal dari 20 nota sintetis terkontrol (`docs/qa/ocr-evaluation.md`). Kami memisahkannya secara eksplisit dari hasil 30 nota nyata `CORD-v2` agar tidak terjadi klaim menyesatkan.
3. **Q: Bagaimana jika nota pembelian tidak mencantumkan tanggal kedaluwarsa?**  
   **A:** Kulakan menandainya `unknown_needs_inspection` (`expiry_date = NULL`) dan tidak pernah memakai tanggal transaksi nota atau menebak masa simpan secara diam-diam.
4. **Q: Bagaimana membedakan Kulakan dari Mingo dan CatatWA?**  
   **A:** Mingo dan CatatWA berfokus pada pembukuan kas/chat via WhatsApp. Kulakan menjadikan web sebagai inti operasional bahan baku dapur: pemecahan stok per batch, urutan pakai FEFO, konsumsi berbasis resep versi, waste aktual, dan perbandingan harga pemasok yang dinormalisasi satuannya.
5. **Q: Apakah pemasok harus ikut memakai aplikasi atau WhatsApp Kulakan?**  
   **A:** Tidak. Pemilik UMKM memegang kendali penuh melalui foto nota belanja. Kanal pemasok/konsinyasi QR bersifat opsional bagi toko yang memiliki mitra konsinyasi.
6. **Q: Bagaimana cara Kulakan memverifikasi pembayaran QRIS palsu?**  
   **A:** Bukan lewat AI atau kode unik nominal, melainkan melalui verifikasi tanda tangan kriptografis **SHA-512** webhook server-to-server Midtrans (`MidtransSignatureVerifier`) dengan idempotensi event, dan modul QRIS dipisahkan sebagai fitur opsional dari inti manajemen stok.
7. **Q: Apakah bot WhatsApp Kulakan melanggar kebijakan AI Meta (Januari 2026)?**  
   **A:** Tidak. Sesuai Section 4.7 WhatsApp Business Solution Terms, Kulakan **tidak** menyediakan chatbot AI umum (*open-domain LLM*) di WhatsApp. Bot hanya menjalankan perintah operasional spesifik yang di-allowlist (`STOK`, `BATCH`, `KEDALUWARSA`, `BELANJA`, `HARGA`, `RINGKASAN`, `BANTUAN`) dan menolak pertanyaan di luar cakupan.
8. **Q: Berapa biaya operasional WhatsApp Cloud API per UMKM?**  
   **A:** Di Indonesia (`+62`), pesan masuk gratis dan 1.000 pesan Service pertama per bulan gratis. Pesan Utility proaktif Rp 356,65/pesan (+11% PPN = Rp 395,88). Dengan 30 notifikasi/bulan biayanya ~Rp 11.876/UMKM/bulan, ditambah proteksi batas kuota & anggaran per toko (`whatsapp_store_quotas`).
9. **Q: Mengapa tidak menggunakan library WhatsApp Web tidak resmi yang gratis?**  
   **A:** Karena melanggar ketentuan Meta dan berisiko pemblokiran permanen nomor usaha UMKM. Kulakan hanya memakai Meta WhatsApp Cloud API resmi dengan Web App sebagai saluran utama bebas biaya pesan.
10. **Q: Bagaimana konversi satuan bekerja jika nota dalam kg tetapi resep dalam gram?**  
    **A:** Modul `units.py` menggunakan aritmetika `Decimal` eksak (`1 kg = 1.000 gram`, `1 L = 1.000 ml`), dan secara tegas menolak konversi massa↔volume tanpa densitas atau kemasan↔unit dasar tanpa `pack_size`.
11. **Q: Bagaimana jika pemilik mengubah resep di tengah bulan — apakah histori HPP/stok lama ikut berubah?**  
    **A:** Tidak. Resep menggunakan versioning imutabel (`recipe_version`, `effective_from`, `effective_until`). Transaksi lama tetap merujuk ke versi resep saat transaksi terjadi.
12. **Q: Apa yang terjadi jika stok bahan kurang saat transaksi POS sudah lunas dibayar?**  
    **A:** Transaksi tidak dibatalkan paksa dan stok tidak dipaksa menjadi negatif; sistem menandai `ingredient_deduction_status = requires_review` dan menyediakan tombol *Coba Alokasi Ulang* setelah stok baru masuk.
13. **Q: Bagaimana biaya bahan terbuang (*kitchen waste*) dihitung?**  
    **A:** Diambil ketat dari `unit_cost` batch asal. Jika batch belum memiliki harga beli (`unit_cost = NULL`), biaya waste dilaporkan `NULL` (tidak dikarang).
14. **Q: Bagaimana stock opname memastikan tidak ada selisih yang ditutupi?**  
    **A:** Sesi opname menghitung stok ekspektasi dari 9 komponen ledger (saldo awal, pembelian masuk, konsinyasi, konsumsi resep, penjualan langsung, waste, penyesuaian lain) dan mencatat selisih fisik sebagai mutasi `stock_opname` pada ledger `stock_movements` yang append-only.
15. **Q: Apakah daftar belanja otomatis membuat transaksi pembelian dan menambah stok?**  
    **A:** Tidak pernah. Daftar belanja terpisah dari `purchases`; stok fisik baru bertambah setelah transaksi pembelian dikonfirmasi dan diposting ke batch inventaris.
16. **Q: Apakah Kulakan sudah memiliki AI demand forecasting?**  
    **A:** Belum dan kami nyatakan jujur. Endpoint `/api/v1/procurement/forecasting-readiness` memverifikasi apakah data mencapai ambang minimal (30 hari penjualan final & 10 nota); sebelum tercapai, sistem memakai aturan transparan stok minimum & kapasitas bahan aktual.
17. **Q: Bagaimana keamanan data antar-UMKM dijaga?**  
    **A:** Isolasi multi-tenant di backend (`store_id` diverifikasi dari sesi/token, bukan parameter klien), RBAC di setiap endpoint, header `Cache-Control: no-store`, validasi `extra="forbid"`, serta baseline PostgreSQL RLS untuk seluruh 64 tabel (`alembic_version` + 63 tabel operasional sesuai `supabase-rls-baseline.sql` pasca-Phase 14).
18. **Q: Bagaimana kepatuhan terhadap UU PDP (UU No. 27 Tahun 2022)?**  
    **A:** Pengungkapan kategori data, tujuan, retensi, pemroses pihak ketiga, dan hak subjek data tersedia publik melalui `GET /api/v1/system/privacy-disclosure`, dengan hak koreksi HITL dan unlink WhatsApp kapan saja.
19. **Q: Bagaimana status fitur Voice POS Bahasa Daerah?**  
    **A:** Diposisikan sebagai fitur opsional/roadmap. Belum dilakukan uji lapangan 50 kalimat audio nyata, sehingga belum diklaim siap produksi.
20. **Q: Bagaimana performa aplikasi bila data batch dan mutasi membesar?**  
    **A:** Pada benchmark Phase 10 (30 bahan, 120 batch, 600 mutasi, 90 nota), eliminasi N+1 query + 3 composite index menurunkan query `/procurement/recommendations` dari 38 → 9 query/req (-76,3%) dan p50 dari 85,56 ms → 41,58 ms (-51,4%), serta tab lanjutan frontend di-code-split dengan `next/dynamic`.
21. **Q: Mengapa data perbandingan pemasok mencantumkan `delivery_reliability = unknown`?**  
    **A:** Karena sistem belum mengumpulkan penilaian pengiriman/kualitas pemasok secara terstruktur; kami menampilkan `unknown` secara jujur ketimbang membuat skor palsu.
22. **Q: Apakah migrasi database sudah diuji *upgrade* dan *downgrade*?**  
    **A:** Ya, seluruh rantai migrasi `0001` hingga `0019` telah diuji otomatis *upgrade head*, *compare_metadata* (0 diff tabel/kolom), dan *downgrade* pada SQLite terisolasi melalui `test_database.py` (lihat pula laporan Phase 12–14 di `docs/qa/`).
23. **Q: Apa rencana jika internet atau layanan eksternal bermasalah saat demo?**  
    **A:** Lihat Bagian 9 (Backup Plan Demo).

---

## 9. Rencana Cadangan Demo (Failure Backup Plan)

1. **Koneksi Internet / API Cloud Eksternal Terputus:** Backend FastAPI + Frontend Next.js dapat dijalankan 100% lokal dengan database terisolasi dan mode Simulator WhatsApp/Midtrans lokal tanpa ketergantungan jaringan luar.
2. **Foto Nota Gagal Terbaca Sempurna Saat Live Demo:** Tunjukkan secara langsung kekuatan alur **Human-in-the-Loop (HITL)** — perbaiki 1 kolom di antarmuka review, simpan, lalu tunjukkan jejak koreksi tercatat dan batch FEFO tetap tercipta akurat.
3. **Keterbatasan Waktu (< 5 Menit):** Fokus pada 3 layar utama saja: `/ocr` (Nota Pintar HITL) → `/inventory` (FEFO & Resep/Waste) → `/inventory?tab=procurement` (Smart Restock & Price Alerts).
