# Vision OCR Evaluation Report — Kulakan (Phase 15 — STEP 6.2)

**Dokumen:** Evaluasi Kuantitatif Vision OCR, Preprocessing OpenCV & Validasi KPI  
**Referensi:** PRD Section 5.3, Section 12.3, Section 20.2  
**Tanggal:** 2026-12-05  
**Dataset Provenance:** `phase15_controlled_synthetic_20_receipts_simulated_ocr` (`live_field_dataset_verified = false`)  

> **Pernyataan Kejujuran Evaluasi:** Evaluasi ini mengukur komponen aktual **OpenCV Image Quality Gating & Adaptive Preprocessing (`ImageQualityAssessor`, `ImagePreprocessingEngine`)**, **Indonesian Receipt Structuring (`IndonesianReceiptParser`)**, **Master Data Matching**, serta **Arithmetic Cross-Check** menggunakan **20 nota sintetis terkontrol** di 5 kondisi PRD (engine PaddleOCR/Tesseract eksternal tidak terpasang pada host QA lokal). Hasil ini bersifat **Preliminary** dan **tidak mengklaim** tercapainya KPI lapangan `>= 95%` pada foto nota kertas UMKM asli.

---

## 1. Hasil Evaluasi Kuantitatif 5 Kondisi PRD (20 Nota)

### Perbandingan Sebelum vs Sesudah Perbaikan **BUG-005** (Unit `"besek"` pada Parser)

| Kondisi Pengujian | Jumlah Nota | Mean CER | Mean WER | Field Extraction Acc | Product Matching Acc (Before -> After BUG-005) | Critical Field Accuracy |
|---|---:|---:|---:|---:|---:|---:|
| Nota Cetak Bersih (`printed_receipt`) | 4 | `0.00%` | `0.00%` | `100.00%` | `100.00%` -> **`100.00%`** | `100.00%` |
| Nota Buram (`blurry_receipt`) | 4 | `0.98%` | `4.92%` | `81.25%` | `100.00%` -> **`100.00%`** | `85.00%` |
| Pencahayaan Berbeda (`varied_lighting_receipt`) | 4 | `0.21%` | `1.04%` | `93.75%` | `100.00%` -> **`100.00%`** | `100.00%` |
| Tulisan Tangan Terdegradasi (`handwritten_degraded_receipt`) | 4 | `19.16%` | `22.08%` | `75.00%` | `75.00%` -> **`75.00%`** | `75.00%` |
| Variasi Format Pemasok (`varied_supplier_layout`) | 4 | `0.00%` | `0.00%` | `100.00%` | `75.00%` -> **`100.00%`** | `100.00%` |
| **KESELURUHAN (*Overall*)** | **20** | **`4.07%`** | **`5.61%`** | **`90.54%`** | `90.48%` -> **`95.24%`** | **`92.23%`** |

- **Latensi Strukturasi + Matching (CPU Lokal):** Rata-rata **`4.233 ms` per dokumen**.
- **Latensi Pipeline HTTP Lokal Lengkap (`POST /ocr/documents/{id}/process` dengan OpenCV + mock OCR + DB):** Rata-rata **`125.05 ms`** (`p95 159.38 ms`).

---

## 2. Benchmark OpenCV Quality Gating & Adaptive Preprocessing (Aktual)

Diukur langsung pada 5 citra nota sintetis (`680×840` PNG) menggunakan `ImageQualityAssessor` + `ImagePreprocessingEngine`:

| Sampel Citra Uji | Quality Status | Quality Issues Terdeteksi | Blur Score | Brightness | Waktu (ms) | Langkah Preprocessing Terpilih |
|---|---|---|---:|---:|---:|---|
| `clean_printed_680x840` | `acceptable` | *(tidak ada)* | `1689.31` | `245.27` | `42.65 ms` | perspective, grayscale, CLAHE |
| `blurry_gaussian_21` | `unreadable` | `IMAGE_OVEREXPOSED`, `IMAGE_TOO_BLURRY` | `0.70` | `245.27` | `39.54 ms` | grayscale, CLAHE, bilateral denoise |
| `dark_underexposed` | `unreadable` | `IMAGE_UNDEREXPOSED`, `IMAGE_LOW_CONTRAST`, `IMAGE_TOO_BLURRY` | `22.60` | `28.32` | `37.75 ms` | grayscale, CLAHE, bilateral denoise |
| `overexposed_glare` | `acceptable` | *(tidak ada)* | `1778.42` | `251.20` | `35.22 ms` | perspective, grayscale, CLAHE |
| `moderate_shadow_low_contrast` | `acceptable` | *(tidak ada)* | `105.96` | `173.13` | `42.31 ms` | perspective, grayscale, CLAHE, bilateral denoise |

**Temuan:** OpenCV secara konsisten memblokir gambar yang sangat buram (`blur_score = 0.70`) dan terlalu gelap (`mean_brightness = 28.32`) dalam `< 43 ms` sebelum membuang panggilan ke server OCR.

---

## 3. Analisis Kesalahan (*Error Analysis*) — 6 Dokumen

| Case ID | Kondisi | CER / WER | Kesalahan Terdeteksi | Deteksi Aritmetika / Guardrail |
|---|---|---|---|---|
| **BL-01** | `blurry_receipt` | `1.57%` / `8.00%` | `line_total` & `grand_total`: `250.000` terbaca `240.000` | **`arithmetic_valid = false`** — sistem otomatis memperingatkan `10 × 25.000 = 250.000 ≠ 240.000`! |
| **BL-04** | `blurry_receipt` | `0.78%` / `4.00%` | `grand_total`: `140.000` terbaca `148.000` | **`arithmetic_valid = false`** — sistem otomatis memperingatkan jumlah baris `140.000 ≠ 148.000`! |
| **LT-04** | `varied_lighting_receipt` | `0.85%` / `4.17%` | `document_number`: `BP-311` terbaca `BP-3l1` (`1 -> l`) | Tidak memengaruhi angka finansial; wajib dicek manusia pada layar *Periksa Nota*. |
| **HW-01** | `handwritten_degraded_receipt` | `26.50%` / `38.10%` | Item `qty` & `line_total` tidak terbaca (`??? [buram]`) | Dikembalikan `None` (nol fabrikasi nilai!) & status dokumen `needs_review`. |
| **HW-03** | `handwritten_degraded_receipt` | `19.49%` / `18.18%` | `qty`: `7` terbaca `1` | **`arithmetic_valid = false`** — sistem otomatis memperingatkan `1 × 18.000 = 18.000 ≠ 126.000`! |
| **HW-04** | `handwritten_degraded_receipt` | `26.23%` / `27.27%` | `transaction_date`: `???` tidak terbaca | Dikembalikan `None` (tidak mengarang tanggal!) & ditandai `needs_review`. |

> **Catatan BUG-005 (Resolved):** Pada run awal sebelum perbaikan, kasus `LY-03` (`"10 besek Geplak Bantul @ 18.000 = 180.000"`) gagal mencocokkan produk karena satuan lokal `"besek"` belum masuk daftar unit opsional di `parser.py`. Setelah penambahan unit kemasan oleh-oleh (`besek`, `toples`, `kaleng`, `kantong`, `kardus`, `porsi`), `LY-03` cocok 100% dan `product_matching_accuracy` keseluruhan naik dari `90.48%` ke `95.24%`.

---

## 4. Validasi KPI PRD (§5) — Status Jujur

| KPI PRD | Target Awal PRD | Hasil Terukur Phase 15 | Status Validasi |
|---|---|---|---|
| **OCR Critical Field Accuracy** | Minimal `95%` | `100.00%` pada nota cetak, pencahayaan bervariasi, & format pemasok; `85.00%` buram; `75.00%` tulisan tangan; **`92.23%` keseluruhan** | **Preliminary / Belum Konklusif** — Wajib dievaluasi ulang dengan foto nota fisik asli (dengan izin pemasok/toko) + engine PaddleOCR/Tesseract live di Phase 16. |
| **Administrative Time Reduction** | Minimal `50%` | Belum diukur terhadap baseline operasional toko nyata | **Pending Field Pilot (Phase 16)** |
| **Transaction Recording Rate** | Minimal `95%` | `100%` transaksi sah tercatat di lingkungan QA terkontrol | **Preliminary (QA Lab)** / **Pending Field Pilot** |
| **Inventory Record Accuracy** | Minimal `95%` | `100%` konsistensi batch FEFO vs `StockMovement` di lingkungan QA | **Preliminary (QA Lab)** / **Pending Field Pilot** |
| **Daily Closing Time Reduction** | Minimal `50%` | Penyusunan laporan harian API `~344 ms` pada skala 40 transaksi; perbandingan baseline manual toko nyata belum diukur | **Pending Field Pilot (Phase 16)** |
| **Consignment Reconciliation Time** | Minimal `50%` | Query settlement `17.54 ms`; perbandingan baseline manual toko nyata belum diukur | **Pending Field Pilot (Phase 16)** |
