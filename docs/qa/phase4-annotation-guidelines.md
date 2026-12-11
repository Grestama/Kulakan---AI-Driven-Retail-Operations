# Pedoman Anotasi Ground Truth & Audit Konsistensi Dataset OCR (Phase 4 — Section E)

**Dataset Evaluasi Awal:** `naver-clova-ix/cord-v2` (NAVER CLOVA Consolidated Receipt Dataset v2, split `test`, offset `0..29`, lisensi `CC-BY-4.0`)  
**Jumlah Sampel Usable:** **30 nota fisik asli Indonesia** (`CORD-TEST-0000` s.d. `CORD-TEST-0029`)  
**Manifes Reproduktif:** [cord_v2_30_manifest.json](file:///c:/Users/gresn/Documents/Lomba/Kulakan%20-%20AI%20Innovation/Kulakan-ProductWeb/docs/qa/datasets/cord_v2_30_manifest.json)

---

## 1. Struktur Dataset & Field Wajib
Setiap entri pada manifes dataset memuat kolom berikut:
1. `receipt_id` (`CORD-TEST-0000` .. `CORD-TEST-0029`) dan referensi sumber `hf://datasets/naver-clova-ix/cord-v2/test/<idx>`.
2. `image_sha256` & dimensi piksel gambar asli (`backend/data/eval/images/` diabaikan dari Git agar biner tidak membengkak di repositori).
3. `ocr_output` (teks mentah hasil `Windows.Media.Ocr.OcrEngine (en-US)` sesudah preprocessing OpenCV, beserta status `confidence_supplied: false`).
4. `extracted_structured_data` (hasil Track A *End-to-End* dan Track B *Post-OCR Parser Isolation*).
5. `ground_truth` (teks baris berurutan dari `valid_line` serta item & `grand_total` terstruktur dari `gt_parse`).
6. `corrected_result` (`null` pada evaluasi batch otomatis tanpa sesi manusia aktif; diisi saat koreksi melalui antarmuka HITL produksi).
7. `error_categories` (menggunakan 9 taksonomi standar Section J).
8. `evaluation_status` (`evaluated`).

---

## 2. Pedoman Anotasi Konsisten (6 Aturan Section E)
1. **Nama Barang (`item_name`):** Mengikuti teks literal yang tertulis pada struk (`gt_parse.menu[].nm`, baik singkatan POS seperti `"J.STB PROMO"` maupun nama produk normal) tanpa melakukan penerjemahan atau penggabungan paksa dengan katalog UMKM.
2. **Kuantitas (`quantity`) vs Harga:** Kuantitas hanya diisi bilangan bulat positif apabila tertulis eksplisit pada kolom `cnt` (`1 x`, `2`, dst.); angka rupiah atau kode promo tidak boleh dibaca sebagai kuantitas. Apabila tidak tertulis pada nota, diisi `null` (`missing`).
3. **Satuan (`unit`):** Dicatat persis sesuai unit yang tertulis di nota. Karena `CORD-v2` berasal dari struk ritel/F&B tanpa anotasi satuan grosir terpisah (`kg`, `dus`, `ikat`, `kotak`), seluruh item pada dataset ini diberi status **`unit: null` (`missing`)** dan **tidak dikarang**.
4. **Harga Satuan (`unit_price`) vs Subtotal (`subtotal`):** Nilai `menu.price` pada `CORD-v2` merupakan subtotal baris; `unit_price` diisi langsung dari `menu.unitprice` bila tersedia atau tepat `subtotal / quantity` saat pembagian bulat presisi, dan dibiarkan `null` bila ambigu.
5. **Tanggal Transaksi vs Tanggal Kedaluwarsa:** Keduanya wajib dipisahkan secara ketat. Pada 30 sampel `CORD-v2`, `gt_parse` tidak menganotasi header tanggal transaksi maupun tanggal kedaluwarsa sehingga `transaction_date` diberi status **`missing`** dan **`expiry_date` selalu `null`**.
6. **Penandaan `missing`:** Informasi yang tidak tercantum pada skema atau gambar nota ditandai `missing` (`null`), **bukan** `low_confidence` atau nilai tebakan.

---

## 3. Pemeriksaan Anotasi Sekunder (*Secondary Consistency Audit* — 6/30 Sampel / 20%)
Audit konsistensi aritmetika sekunder dilakukan pada 6 sampel terstratifikasi (`idx = 0, 5, 10, 15, 20, 25`):

| Receipt ID | Σ `menu.price` | GT `subtotal_price` | GT `total_price` | Konsisten? | Catatan Interpretasi |
|---|---:|---:|---:|---|---|
| `CORD-TEST-0000` | `60000.00` | `60000.00` | `60000.00` | **Ya** | Diskon `-60.000` & `TAX 5.455` tercatat di blok terpisah `sub_total`. |
| `CORD-TEST-0005` | `28182.00` | `28182.00` | `31000.00` | **Ya** | Selisih `31000 - 28182 = 2818` adalah pajak PB1 10% sebelum pembulatan. |
| `CORD-TEST-0010` | `17000.00` | `17000.00` | `17000.00` | **Ya** | 1 item ritel tunggal tanpa pajak terpisah. |
| `CORD-TEST-0015` | `63000.00` | *(tidak ada)* | `63000.00` | **Ya** | `sub_total` absen; jumlah baris menu tepat sama dengan `total_price`. |
| `CORD-TEST-0020` | `325600.00` | `325600.00` | `377859.00` | **Ya** | Selisih `52259.00` berasal dari service charge + pajak pada blok `sub_total`. |
| `CORD-TEST-0025` | `43000.00` | *(tidak ada)* | `43000.00` | **Ya** | Jumlah item sama persis dengan `total_price`. |

**Kesimpulan Audit Sekunder:** **6 dari 6 (100%)** sampel audit konsisten secara aritmetika antara penjumlahan baris item terhadap `subtotal_price` atau `total_price`. Perbedaan `subtotal_price` vs `total_price` pada struk restoran (`CORD-TEST-0005`, `CORD-TEST-0020`) disebabkan pajak PB1/service charge, yang menegaskan pentingnya pemisahan field `discount`, `tax`, dan `additional_fee` yang dibangun sejak Phase 3.
