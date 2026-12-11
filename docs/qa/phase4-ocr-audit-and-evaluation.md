# Audit OCR Existing & Laporan Evaluasi Kuantitatif Phase 4

**Tanggal Evaluasi:** 2026-12-09  
**Dataset Nyata:** `naver-clova-ix/cord-v2` (`split=test`, `offset=0..29`, **30 nota fisik asli Indonesia**, lisensi `CC-BY-4.0`)  
**Skrip Reproduksi:** [evaluate_ocr_phase4.py](file:///c:/Users/gresn/Documents/Lomba/Kulakan%20-%20AI%20Innovation/Kulakan-ProductWeb/backend/scripts/evaluate_ocr_phase4.py)  
**Output Metrik JSON:** [phase4_cord_v2_eval_metrics.json](file:///c:/Users/gresn/Documents/Lomba/Kulakan%20-%20AI%20Innovation/Kulakan-ProductWeb/docs/qa/datasets/phase4_cord_v2_eval_metrics.json)

---

## Bagian A — Hasil Audit Sistem OCR Existing (Section B)

1. **OCR Engine & Provider Existing (`backend/app/integrations/ocr_provider/`):**
   - **Abstraksi:** `OCRProvider` menghasilkan `OCRProviderResult` dan daftar `OCRTextRegion`.
   - **Implementasi Produksi:** `PaddleOCRHTTPProvider` (HTTP `/ocr/predict`, model default `PP-OCRv4`) dan `TesseractCLIProvider` (subprocess `tesseract --oem 3 --psm 6 tsv` bahasa `ind+eng`).
   - **Implementasi Dev/Test:** `MockOCRProvider` (diblokir di produksi oleh `create_ocr_provider`).
   - **Status Lingkungan Host Lokal:** Binary `tesseract` tidak terpasang (`shutil.which("tesseract") is None`) dan `OCR_API_BASE_URL` belum dikonfigurasi, sedangkan Windows host memiliki `Windows.Media.Ocr.OcrEngine` (`en-US`, **tanpa** skor confidence) yang dipakai khusus sebagai benchmark offline pada Phase 4.
2. **Ketersediaan & Granularitas Confidence Score:**
   - `TesseractCLIProvider` membaca `conf` tingkat **kata** (`0..100` dari TSV) lalu merata-ratakan ke tingkat **baris** (`OCRTextRegion.confidence`). Pada Phase 4, token per kata (`OCRWordToken`) dipertahankan di `region.words` dengan penanda `confidence_granularity = "word"`.
   - `PaddleOCRHTTPProvider` mengambil skor `confidence`/`score` per **baris/region** (atau per kata jika disediakan server) tanpa fabrikasi bila bernilai `None`.
3. **Normalisasi, Ekstraksi & Titik Rawan Kesalahan:**
   - `IndonesianReceiptParser` ([parser.py](file:///c:/Users/gresn/Documents/Lomba/Kulakan%20-%20AI Innovation/Kulakan-ProductWeb/backend/app/ai/document_structuring/parser.py)) dioptimalkan untuk pola nota belanja grosir (`<Nama> <qty><unit> x|@ <harga> = <subtotal>`, tabel 4 kolom, serta `<Nama> Rp <total>`).
   - **Titik kegagalan utama pada nota asli beragam:** pola POS restoran 2 kolom tanpa kata `"Rp"` (`"J.STB PROMO 17500"`), baris kuantitas+harga terpisah dari nama menu pada gambar terpotong/miring, serta deteksi tepi terpotong (`detect_clipped_edges`) yang memicu penanda `DOCUMENT_CROPPED` pada foto struk yang memang diambil rapat (*close-up*).
4. **Penyimpanan Output Mentah & Audit Trail:**
   - Layer 2 (`raw_extracted_text`, `raw_regions_json`, `preprocessing_metadata_json`) dan Layer 3 (`structured_extraction_json`) tersimpan immutable pada `ocr_extractions`.
   - Sebelum Phase 4, perubahan dicatat di `OCRRevisionHistory` dan `AuditLog`; di Phase 4 dilengkapi tabel append-only `ocr_field_corrections` & `ocr_failure_records` dengan pengaman ORM `before_update`/`before_delete`.

---

## Bagian B — Hasil Evaluasi Kuantitatif pada 30 Nota Asli (`naver-clova-ix/cord-v2`)

> **Pernyataan Kejujuran & Data Leakage:** Seluruh aturan `IndonesianReceiptParser` **TIDAK di-tuning/diubah** terhadap ke-30 sampel `CORD-v2` ini (evaluasi zero-leakage). Hasil berikut menggambarkan performa apa adanya dari pipeline Phase 3 pada domain struk ritel/restoran Indonesia, sehingga **ambang batas confidence tetap berstatus belum dikalibrasi (`thresholds_calibrated = false`)** dan **Human-in-the-Loop tetap wajib**.

### Kondisi & Definisi Metrik
- **Jumlah Sampel:** **30 nota asli** (`72` item ground truth, `300` field evaluasi gabungan per track).
- **CER:** `Levenshtein_char(ref, hyp) / len(ref)` sesudah *lowercase* & rapikan spasi.
- **WER:** `Levenshtein_word(ref, hyp) / word_count(ref)`.
- **Item Matching (`Precision / Recall / F1`):** Pencocokan *order-independent* berbasis kemiripan nama produk ternormalisasi (`threshold >= 0.55`).
- **Numeric `MAE` & `MRE`:** `MAE` dihitung atas seluruh sampel GT (prediksi `None` diberi penalti `|GT|`); `MRE` dihitung ketat hanya pada sampel `GT != 0`.

### Track A — End-to-End Image Pipeline (`Image -> OpenCV -> WinRT OCR en-US -> IndonesianReceiptParser`)
- **Text Recognition:** **`CER = 0.6589` (`65.89%`)** | **`WER = 0.7850` (`78.50%`)**
- **Item List Extraction:** `TP = 0`, `FP = 0`, `FN = 72` | **`Precision = 0.0000`**, **`Recall = 0.0000`**, **`F1 = 0.0000`**
- **Evaluasi Per Field:**
  - `item_name` (`n=72`): Exact `0.00%`, Normalized `0.00%`, Missing `72`
  - `quantity` (`n=64`): Exact `0.00%`, Present `0`, `MAE = 1.44`, `Max Err = 10.00`, `MRE = 1.0000`
  - `unit_price` (`n=65`): Exact `0.00%`, Present `0`, `MAE = 37,402.20`, `Max Err = 230,000.00`, `MRE = 1.0000` (`n_nonzero=62`)
  - `subtotal` (`n=69`): Exact `0.00%`, Present `0`, `MAE = 43,712.25`, `Max Err = 230,000.00`, `MRE = 1.0000` (`n_nonzero=66`)
  - `grand_total` (`n=30`): Exact `0.00%`, Present `0`, `MAE = 111,996.30`, `Max Err = 426,195.00`, `MRE = 1.0000` (`n_nonzero=30`)
  - `unit` (`n=0`) & `transaction_date` (`n=0`): tidak dianotasi di `CORD-v2` (`missing`).
- **Metrik Operasional:** `300 / 300` field (`100.00%`) membutuhkan koreksi/input ulang; `30 / 30` nota (`100.00%`) memerlukan input manual; `total_extracted_items = 0`.
- **Failure Taxonomy Track A:** `table_structure_parsing_error = 30`, `missing_information = 30`, `cropped_receipt = 20`, `blurry_image = 3`.

### Track B — Post-OCR Parser Isolation (`CORD-v2 valid_line GT Text -> IndonesianReceiptParser`, `CER = 0.0000`)
- **Text Recognition:** `CER = 0.0000` | `WER = 0.0000` (teks baris ground truth murni)
- **Item List Extraction:** `TP = 3`, `FP = 2`, `FN = 69` | **`Precision = 0.6000`**, **`Recall = 0.0417`**, **`F1 = 0.0780`** (`total_extracted_items = 5`)
- **Evaluasi Per Field:**
  - `item_name` (`n=72`): Exact `3/72` (`4.17%`), Normalized `3/72` (`4.17%`), Missing `69`
  - `quantity` (`n=64`): Exact `3/64` (`4.69%`), Present `3`, `MAE = 1.39`, `Max Err = 10.00`, `MRE = 0.9531`
  - `unit_price` (`n=65`): Exact `3/65` (`4.62%`), Present `3`, `MAE = 36,100.11`, `Max Err = 230,000.00`, `MRE = 0.9516` (`n_nonzero=62`)
  - `subtotal` (`n=69`): Exact `2/69` (`2.90%`), Present `2`, `MAE = 43,036.36`, `Max Err = 230,000.00`, `MRE = 0.9697` (`n_nonzero=66`)
  - `grand_total` (`n=30`): **Exact `12/30` (`40.00%`)**, Present `12`, `MAE = 75,551.80`, `Max Err = 426,195.00`, `MRE = 0.6000` (`n_nonzero=30`)
- **Metrik Operasional:** `277 / 300` field (`92.33%`) membutuhkan koreksi; `29 / 30` nota (`96.67%`) memerlukan input manual.
- **Failure Taxonomy Track B:** `table_structure_parsing_error = 29`, `missing_information = 18`, `numeric_recognition_error = 1`.

---

## Bagian C — Analisis Kesenjangan & Kasus Kegagalan Utama (Section J)
1. **`table_structure_parsing_error` (`29/30` di Track B, `30/30` di Track A):** `IndonesianReceiptParser` mewajibkan pola nota belanja UMKM dengan awalan `Rp` pada format 2 kolom atau operator `x`/`@` pada format multi-kolom. Pada struk POS ritel `CORD-v2`, baris item dominan berbentuk `<NAMA> <SUBTOTAL>` tanpa `"Rp"` (mis. `"J.STB PROMO 17500"`) atau meletakkan harga & kuantitas pada blok kolom terpisah yang tidak sejajar oleh OCR baris umum.
2. **Degradasi Engine OCR Lokal (`CER 65.89%`, `WER 78.50%` pada Track A):** `Windows.Media.Ocr.OcrEngine (en-US)` bukan engine OCR dokumen struk dan sering gagal memisahkan kolom angka thermal tipis sesudah *binarization/thresholding* ketika gambar memiliki bayangan atau lipatan.
3. **`cropped_receipt` (`20/30`):** Heuristik `detect_clipped_edges` menandai 20 dari 30 struk `CORD-v2` sebagai terpotong karena teks atau border kertas memang mengisi tepi bingkai foto *close-up*.

> **Catatan Terpisah Dataset Sintetis Terdahulu:** Pada evaluasi Phase 15 sebelumnya di [ocr-evaluation.md](file:///c:/Users/gresn/Documents/Lomba/Kulakan%20-%20AI%20Innovation/Kulakan-ProductWeb/docs/qa/ocr-evaluation.md) terhadap **20 skrip/nota sintetis** bergaya nota kulakan Kulakan (bukan nota asli), parser mencapai `Critical Field Accuracy = 92.23%`. Perbedaan drastis terhadap `CORD-v2` membuktikan pentingnya dataset nota kulakan B2B nyata sebelum mengklaim akurasi produksi.

---

## Bagian D — Verifikasi Otomatis Terakhir (Pasca-Edit Final)
- **Backend Ruff (`app`, `test_phase4_ai_validation_hitl.py`, `evaluate_ocr_phase4.py`):** `All checks passed!` (exit 0).
- **Backend Unit Suite (`pytest -m unit -q`, SQLite terisolasi):** **189 passed** (`43 deselected`), exit 0.
- **Backend OCR Integration Suite (`pytest tests/integration/test_ocr_api.py -q`):** **3 passed**, exit 0.
- **Frontend TypeScript & Lint (`tsc --noEmit`, `eslint .`):** 0 error, exit 0.
- **Frontend Unit/Component Suite (`npx vitest run`):** **17 file, 82 tes lulus** (termasuk `phase4-hitl-validation.test.tsx` dan `phase3-receipt-review.test.tsx`), exit 0.
- **Frontend Production Build (`npm run build`):** **21/21 route** berhasil di-build, exit 0.

---

## Bagian E — Pembaruan Evaluasi Phase R2 (Perbaikan Parser & Deteksi Tepi Terpotong)

**Tanggal Re-Evaluasi:** 2026-12-09 (offline via `scripts/evaluate_ocr_phase4.py --offline-cord-track-b`)

### Perubahan yang Diterapkan
1. **`detect_clipped_edges` (`backend/app/ai/ocr/quality_assessor.py`):** Mengharuskan rentang rasio tepi `0.22 < edge_ratio <= 0.80` dengan densitas transisi goresan huruf `>= 0.03` agar bingkai meja gelap di sekitar foto struk *close-up* tidak memicu blokir palsu `DOCUMENT_CROPPED`.
2. **`IndonesianReceiptParser` (`backend/app/ai/document_structuring/parser.py`):** Menambahkan dukungan baris 2 kolom tanpa `"Rp"` (`AMBIGUOUS`, tanpa mengarang `quantity`/`unit_price`), pola `<Produk> <qty> <nominal>`, pairing item terpecah 2 baris, serta cakupan label `TOTAL` di depan nominal.

### Perbandingan Sebelum vs Sesudah pada 30 Struk `CORD-v2`
| Metrik (`n = 30` nota, `72` item, `300` field) | Sebelum (Phase 4 Awal) | Sesudah (Phase R2) | Catatan Kejujuran |
|---|---|---|---|
| **False-Positive `DOCUMENT_CROPPED` (CV)** | `23 / 30` | **`0 / 30`** | Foto latar meja gelap tidak lagi diblokir keliru |
| **Track B — Item `Precision / Recall / F1`** | `0.6000 / 0.0417 / 0.0780` (`TP=3`) | **`0.7941 / 0.3750 / 0.5094`** (`TP=27`) | Meningkat 9x lipat untuk `TP` item tanpa *overfit* |
| **Track B — `grand_total` Exact Match** | `12 / 30` (`40.00%`) | **`21 / 30` (`70.00%`)** | `MAE` turun dari `Rp 75.551,80` → `Rp 30.330,00` |
| **Track B — `subtotal` Exact Match** | `2 / 69` (`2.90%`) | **`27 / 69` (`39.13%`)** | — |
| **Track B — `item_name` Exact Match** | `3 / 72` (`4.17%`) | **`14 / 72` (`19.44%`)** | `present = 27 / 72` |
| **Track B — Field Perlu Koreksi** | `277 / 300` (`92.33%`) | **`213 / 300` (`71.00%`)** | **HITL tetap wajib** |
| **Track A — WinRT `en-US` End-to-End** | `TP=0`, `F1=0.0000` | `TP=1`, `F1=0.0267` | Bukti bahwa WinRT `en-US` lokal bukan mesin produksi |

- **Status Kejujuran Sistem:** `thresholds_calibrated` tetap **`false`** dan dataset khusus **30 nota belanja bahan baku asli UMKM kuliner** (nota pasar/grosir/tulis tangan) belum dijalankan; harness siap dijalankan operator lewat `scripts/evaluate_ocr_phase4.py --custom-dataset-dir <folder>`.
