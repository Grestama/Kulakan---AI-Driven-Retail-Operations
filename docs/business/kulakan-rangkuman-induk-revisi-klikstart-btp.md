# Rangkuman Induk Perkembangan & Kesiapan Bisnis Kulakan (Revisi Proposal KlikStart BTP – Telkom University)

**Tanggal Pembaruan:** 9 Desember 2026  
**Basis Fakta:** Kondisi aktual *codebase* (migrasi `0019`, 64 tabel PostgreSQL/RLS), laporan QA Phase 1–14, perbaikan teknis Phase R1–R2–R5.1, serta dua wawancara eksplorasi awal (*Kedai Smart* dan *Sate Taichan Juang*).  
**Catatan Kejujuran Proposal:** Seluruh metrik pengujian yang ditulis di dokumen ini memisahkan secara tegas antara **kemampuan yang sudah teruji pada sistem**, **target awal**, dan **hipotesis lapangan yang wajib divalidasi pada mini-pilot**.

---

## 1. Benang Merah & Fokus Produk (*Beachhead Market*)

Kulakan adalah platform manajemen operasional untuk **UMKM Kuliner** yang mengubah **foto nota belanja bahan baku** menjadi data inventori per *batch*, urutan pemakaian bahan berbasis kedaluwarsa (**FEFO**), daftar belanja terencana (**Belanja Besok**), serta peringatan kenaikan harga pemasok—dengan seluruh keputusan dapat ditelusuri sumber buktinya melalui fitur **Jejak Nota**.

### Prinsip Desain Inti Kulakan
1. **AI Reads:** OCR mengekstrak teks dan struktur awal nota belanja tanpa mengarang nilai yang tidak terbaca.
2. **Rules Calculate:** Mesin aturan deterministik (aritmetika desimal eksak, FEFO, resep versi, dan stok minimum) menghitung alokasi stok, peringatan masa simpan, serta rekomendasi belanja.
3. **Owner Approves:** Pemilik usaha tetap memegang kendali melalui pemeriksaan *Human-in-the-Loop (HITL)* sebelum data menjadi catatan pembelian atau inventori resmi.
4. **Evidence Trail (*Jejak Nota*):** Setiap rekomendasi "Pakai Dulu", "Beli Dulu", atau "Harga Naik" menampilkan bukti dokumen nota asal dan riwayat koreksinya melalui tombol **Dasar**.
5. **Decision Log:** Koreksi OCR, pemakaian bahan, dan pencatatan *kitchen waste* disimpan sebagai histori evaluasi objektif.
6. **Honest Uncertainty:** Tanggal kedaluwarsa yang kosong tidak pernah ditebak dari tanggal nota, melainkan ditandai *Belum Diketahui (Perlu Pemeriksaan)*; fitur prediktif berbasis ML juga dinonaktifkan hingga data historis memadai.

### Posisi Segmen Awal vs Perluasan Modular
- **Fokus Pengajuan Awal (*Beachhead Market*):** **UMKM Kuliner** (kedai makan, kafe, warung, katering kecil) dengan siklus belanja bahan 1–3 hari sekali dan risiko bahan cepat rusak/basi.
- **Kapasitas Perluasan Modular (Sudah Terbangun):** Toko retail konsinyasi & usaha *hybrid* (`business_profile`: `culinary`, `retail_consignment`, `hybrid`), termasuk POS tunai/QRIS, perjanjian bagi hasil, dan **Portal Pemasok Terisolasi** berbasis undangan QR. Untuk proposal awal KlikStart BTP, modul konsinyasi/POS ditempatkan sebagai **arsitektur ekspansi yang sudah siap**, bukan mencampurkan seluruh permasalahan sekaligus.

---

## 2. Alur Nilai Inti (*Nota Pintar → Keputusan Dapur*)

1. **Input Pemilik UMKM (Kendali Penuh di Pemilik):** Pemilik memotret nota belanja dari pasar, agen, atau pemasok lewat aplikasi web (atau mengirim foto nota melalui kanal opsional WhatsApp). Pemasok bahan baku biasa **tidak diwajibkan** memakai aplikasi atau mengetik ulang nota.
2. **Digitalisasi, Validasi & HITL:** Pemeriksaan kualitas citra (OpenCV) → OCR → parsing struktur item/harga/total → pencocokan katalog & satuan dasar → pemeriksaan 10 aturan deterministik → review dan persetujuan pemilik.
3. **Batch Inventory & FEFO:** Pembelian terkonfirmasi membentuk `InventoryBatch` beridentitas asal nota/pemasok dan ledger `StockMovement` yang bersifat *append-only*. Urutan pakai diprioritaskan pada batch terverifikasi dengan masa simpan terdekat.
4. **Konsumsi Resep, Waste & Opname:** Penjualan menu lunas (POS) memotong bahan sesuai resep versi (*BOM*) mengikuti urutan FEFO (dan berbalik otomatis jika transaksi *void/refund*). Pembuangan bahan (*Kitchen Waste*) mencatat kehilangan stok & nilai kerugian rupiah berdasarkan harga beli batch aktual, sedangkan *Stock Opname* 9-komponen menjaga konsistensi fisik.
5. **Dashboard Prioritas Hari Ini & Pengadaan:**
   - **Pakai Dulu:** Batch mendekati kedaluwarsa atau berisiko rusak bernilai tinggi.
   - **Beli Dulu & Belanja Besok:** Kebutuhan beli berbasis stok layak pakai, batas minimum, pembelian masuk terkonfirmasi, dan proyeksi kebutuhan.
   - **Peringatan Harga:** Deteksi kenaikan harga ternormalisasi satuan (`kg↔gram`, `L↔ml`, `pack_size`) untuk pemasok yang sama.
6. **Transparansi Mitra Pemasok (Khusus Segmen Konsinyasi/Hybrid):** Pemasok terundang melalui *Activation QR/Link* sekali pakai dapat memantau barang titipan, batch stok, penjualan, estimasi bagi hasil, mengajukan pengiriman via **Web Portal** maupun WhatsApp, serta mengajukan sanggahan statement secara mandiri.

---

## 3. Kondisi Aktual Implementasi Sistem (Terverifikasi di Repository)

Basis kode Kulakan per **9 Desember 2026** telah memiliki skema database **64 tabel** (migrasi Alembic `0001`–`0019` dengan rancangan kebijakan PostgreSQL RLS) dan telah teruji pada rangkaian unit test serta integration test otomatis.

| Modul / Kemampuan | Status Aktual | Pembuktian Teknis & Catatan Kejujuran |
|---|---|---|
| **Nota Pintar — Pipeline Upload, Validasi & HITL** | **Working (Alur & HITL)** / **Needs Field Benchmark (Mesin OCR)** | OpenCV + parser + audit koreksi `ocr_field_corrections` berjalan penuh. Uji pada 30 struk ritel `CORD-v2` pasca-Phase R2: false-positive `DOCUMENT_CROPPED` turun `23/30 → 0/30`; parser Track B membaik (`F1: 0,078 → 0,5094`, `grand_total Exact: 40% → 70%`). Namun **uji 30 nota belanja bahan baku asli UMKM kuliner** & **kalibrasi threshold produksi** masih harus dijalankan pada Phase R2/R3 (`thresholds_calibrated = false`). |
| **Katalog Bahan & Menu, Konversi Satuan, Batch FEFO, Ledger** | **Working** | Pemisahan `ingredient` vs `menu`, aritmetika `Decimal` eksak tanpa tebak densitas/isi kemasan, dan ledger *append-only* teruji penuh. |
| **Daily Expiry Monitoring, Jejak Nota & Prioritas Hari Ini** | **Working** | Scheduler harian kedaluwarsa, tombol *Periksa Peringatan*, dan drawer bukti *Dasar* terhubung ke nota asal. |
| **Resep Versi (BOM), Konsumsi FEFO, Waste & Stock Opname** | **Working** | Resep imutabel per transaksi, potongan hanya saat status lunas terverifikasi, reversal otomatis, perhitungan kerugian waste dari harga batch aktual. |
| **Belanja Besok & Price Intelligence (Termasuk KPI Pemasok)** | **Working** | Daftar belanja *rule-based*, normalisasi harga satuan, peringatan kenaikan harga, serta KPI `delivery_reliability`, `quality_rating`, dan `payment_terms` berbasis penerimaan fisik & perjanjian aktif (`unknown` bila belum ada histori). |
| **Portal Pemasok Terisolasi & Konsinyasi 4-QR** | **Working** | Aktivasi undangan sekali pakai + Google OIDC, 6 tab portal baca-saja, pengajuan pengiriman mandiri via Web Portal (`POST /suppliers/me/shipments`), dan sanggahan statement mandiri (`POST /suppliers/me/settlements/{id}/dispute`). **Catatan arsitektur:** relasi akun pemasok ke toko masih 1-ke-1 (*single-store*). |
| **WhatsApp Operasional & Pengiriman Supplier (Bot)** | **Working di Simulator** / **Pending Meta Live** | HMAC-SHA256 webhook, 2-step media intake foto nota, allowlist perintah patuh Meta Policy Section 4.7, dan kuota toko teruji lokal; operasional live menunggu verifikasi Meta Business & template WhatsApp Cloud API (Phase R4). |
| **POS Tunai & Pembayaran QRIS** | **Working (Tunai & Verifier SHA-512)** / **Opsional** | Verifikasi webhook server-to-server Midtrans SHA-512 teruji di sandbox/mock; aktivasi live memerlukan akun merchant Midtrans aktif dan dipisahkan dari inti stok. |
| **Voice POS Bahasa Daerah & ML Demand Forecasting** | **Simulated / Roadmap** | Voice POS masih memakai provider *mock* di dev dan **belum diuji pada 50 rekaman nyata**; ML Forecasting sengaja dinonaktifkan (`not_ready_insufficient_data` sebelum 30 hari transaksi lunas). Keduanya **tidak diklaim sebagai fitur siap pakai**. |
| **Deployment Live Supabase** | **Siap Rollout (Staging Checklist Tersedia)** | Rangkaian migrasi `0001–0019` lolos di SQLite terisolasi; penerapan ke proyek Supabase live & bucket S3 privat mengikuti checklist Phase R1. |

---

## 4. Keselarasan dengan SDGs & Posisi Kompetitif

### Dampak yang Dituju (Khususnya SDG 12, 8, dan 9)
- **SDG 12 (*Responsible Consumption and Production*):** Menekan risiko bahan terbuang (*food waste*) melalui pencatatan batch, urutan FEFO, pengurangan resep, pelacakan *Kitchen Waste* (`kg` dan `Rp`), serta pembelian berbasis stok layak pakai.
- **SDG 8 & SDG 9:** Mengurangi kerja administrasi berulang pada pemilik usaha mikro menggunakan perangkat web yang sudah dimiliki.
- **Status Pembuktian:** Dampak efisiensi waktu (menit/hari) dan pengurangan waste (kg dan rupiah) baru merupakan **target dampak** sampai pengukuran *before-vs-after* di pilot selesai dilaksanakan.

### Perbedaan terhadap Alternatif yang Ada (Mingo / CatatWA)
Berdasarkan pengamatan halaman publik kompetitor (Mingo dan CatatWA) pada 4 Desember 2026:
- Kompetitor tersebut berfokus pada pencatatan kas/transaksi dan pembukuan berbasis chat WhatsApp.
- Keunggulan spesifik yang dibangun dan dapat didemonstrasikan Kulakan adalah **rantai keputusan operasional bahan baku kuliner**: mengubah nota belanja → batch stok berkedaluwarsa → prioritas pakai FEFO → konsumsi resep & nilai kerugian waste → rekomendasi belanja dan deteksi kenaikan harga pemasok ternormalisasi satuan. *(Kulakan memosisikan keunggulan dari fitur nyata yang bisa didemokan, tanpa mengklaim secara mutlak hal yang tidak tercantum di halaman publik kompetitor).*

---

## 5. Model Bisnis & Unit Economics (Terkalibrasi Biaya Riil)

Perhitungan biaya variabel per UMKM per bulan mengacu pada analisis biaya infrastruktur, OCR cloud/self-hosted, dan tarif resmi WhatsApp Cloud API Indonesia (`+62`, dengan 1.000 pesan Service gratis/bulan dan tarif pesan Utility proaktif Rp356,65 + PPN 11% = Rp395,88/pesan):

| Paket Langganan | Target Segmen | Harga / Bulan | Estimasi Biaya Variabel / UMKM | Gross Margin | Batasan Kejujuran |
|---|---|---:|---:|---:|---|
| **Gratis (Trial / Mikro)** | Uji coba Nota Pintar Web | Rp0 | ~Rp0–Rp12.000 (kuota awal terbatas, mis. ≤15 nota/bln, tanpa WA proaktif) | Akuisisi | Untuk menurunkan hambatan adopsi awal |
| **Starter (Web-Only)** | UMKM Kuliner Harian | **Rp49.000** | **~Rp16.500** (amortisasi infra Rp12.000 + ~30–60 nota OCR, tanpa WA proaktif) | **~Rp32.500 (66,3%)** | Margin positif dijaga dengan *fair-use* nota wajar & OCR efisien |
| **Pro (Nota Pintar + WA Ops)** | UMKM Aktif Multi-Pemasok | **Rp99.000** | **~Rp35.876** (infra + 60 nota OCR + kuota 30 WA Utility/bln) | **~Rp63.124 (63,8%)** | Kuota pesan Utility dikontrol per toko (`whatsapp_store_quotas`) |
| **Growth (Multi-Cabang / Hybrid)** | Kuliner + Konsinyasi / Cabang | **Rp179.000** | **~Rp69.506** (infra + 120 nota OCR + 120 WA Utility/bln) | **~Rp109.494 (61,2%)** | Ditujukan untuk fase ekspansi pasca-pilot |

> **Status Validasi Komersial:** Model harga di atas sudah sehat secara *unit economics* (menghindari jebakan rugi paket "Rp25.000 tak terbatas"), tetapi angka konversi dan *Willingness-to-Pay (WTP)* masih merupakan **hipotesis analitis yang wajib diuji pada mini-pilot 14 hari**.

---

## 6. Kelengkapan Proposal KlikStart BTP yang Perlu Diisi Tim

Untuk melengkapi berkas pengajuan bisnis **KlikStart BTP – Telkom University**, lengkapi keempat blok berikut dengan data riil tim dan wilayah pilot:

1. **Ukuran Pasar (TAM – SAM – SOM):**
   - **TAM:** `[Isi jumlah UMKM kuliner / makanan-minuman Indonesia menurut sumber resmi KemenkopUKM / BPS yang diverifikasi tim]` × estimasi ARPU tahunan.
   - **SAM:** `[Isi jumlah UMKM kuliner aktif di wilayah target Jawa Barat / Bandung / Yogyakarta yang berbelanja bahan rutin ≥2x/minggu dan memakai smartphone/browser]`.
   - **SOM (Tahun 1):** `[Isi target realistis akuisisi 6–12 bulan pertama, mis. 50–150 UMKM berbayar pasca inkubasi]`.
2. **Strategi Go-to-Market (GTM):**
   - Akuisisi langsung melalui komunitas kuliner kampus/lokal sekitar Telkom University (`Bandung Selatan / Bojongsoang`) serta jaringan UMKM binaan inkubator.
   - *Onboarding* tatap muka 15 menit (foto nota pertama + input 3–5 resep terlaris) untuk meminimalkan hambatan adopsi awal.
3. **Susunan Tim & Peran:**
   - `[Isi Nama & Peran: Business/Hustler, Product/UI-UX, Backend/AI Engineer, Field Pilot Lead]`.
4. **Rencana Penggunaan Dukungan Inkubasi (Milestone 3–6 Bulan):**
   - **Bulan 1:** Rollout staging Supabase + deploy OCR produksi + uji 30 nota belanja asli UMKM kuliner + validasi wawancara tambahan (≥5 UMKM & ≥1 pemasok).
   - **Bulan 2–3:** Mini-pilot 5–10 UMKM kuliner (pengukuran *stopwatch*, resep nyata, waste kg/Rp, dan WTP) + aktivasi live Meta WhatsApp Cloud API.
   - **Bulan 4–6:** Iterasi produk pasca-pilot, konversi pelanggan berbayar awal (Starter/Pro), dan persiapan modul multi-store supplier & perluasan segmen hybrid.

---

## 7. Checklist Bukti yang Masih Harus Dieksekusi di Lapangan

| Kategori | Pekerjaan Lapangan | Status Saat Ini |
|---|---|---|
| **Validasi Pasar** | Lengkapi lokasi aktual *Kedai Smart* & *Sate Taichan Juang* + izin penggunaan nama/data; tambah ≥3–5 UMKM kuliner & ≥1 pemasok konsinyasi | Menunggu eksekusi lapangan (Phase R3) |
| **Akurasi AI & Nota Nyata** | Kumpulkan & uji 30 nota belanja fisik asli UMKM kuliner memakai `scripts/evaluate_ocr_phase4.py --custom-dataset-dir` + kalibrasi threshold | Harness siap, foto nota asli belum dikumpulkan (Phase R2/R3) |
| **Efisiensi & Dampak** | Pengukuran *stopwatch* pencatatan manual vs Nota Pintar + uji 3–5 resep aktual + pencatatan *Kitchen Waste* (kg & Rp) selama 14 hari | Menunggu mini-pilot (Phase R3) |
| **Validasi Komersial** | Uji WTP langsung terhadap paket Rp49.000 (Starter Web) & Rp99.000 (Pro+WA) pada peserta pilot | Menunggu mini-pilot (Phase R3) |
| **Produksi & WhatsApp Live** | Eksekusi `alembic upgrade head` (`0019`) + RLS ke Supabase live (Phase R1) dan onboarding Meta WhatsApp Business Cloud API (Phase R4) | Checklist operasional siap |
