# Voice AI Evaluation Report — Kulakan (Phase 15 — STEP 6.1)

**Dokumen:** Evaluasi Kuantitatif Voice AI (ASR/NLU/Product Matching)  
**Referensi:** PRD Section 5.3, Section 12.2, Section 20.2  
**Tanggal:** 2026-12-05  
**Dataset Provenance:** `phase15_controlled_synthetic_40_utterances_simulated_asr` (`live_audio_verified = false`)  

> **Pernyataan Kejujuran Evaluasi:** Evaluasi ini mengukur pipeline **NLU Bahasa Indonesia (`NLUService`) + Pencocokan Katalog/Alias (`ProductMatcher`) + Evaluasi Confidence** menggunakan **40 ujaran berlabel (64 item target)** dengan transkrip hipotesis ASR simulasi terkontrol di lingkungan lokal (server Whisper live belum terpasang pada host QA). Hasil ini berstatus **Preliminary / Belum Konklusif untuk Pilot Lapangan** dan **tidak diklaim** sebagai pembuktian target KPI PRD >= 95% pada audio mikrofon toko nyata.

---

## 1. Metode & Normalisasi Evaluasi

- **Normalisasi Teks sebelum WER:** Seluruh teks referensi dan hipotesis dinormalisasi ke huruf kecil (*lowercase*), tanda baca dihapus (`[^\w\s]`), dan spasi dirapikan melalui `app.ai.evaluation.compute_word_error_rate` (jarak edit Levenshtein tingkat kata dibagi jumlah kata referensi).
- **Pemisahan Metrik:** `WER` diukur terpisah dari akurasi ekstraksi entitas (*Entity Extraction*), akurasi kuantitas (*Quantity Extraction*), akurasi pencocokan produk (*Product Matching*), dan akurasi gabungan (*Voice Item Extraction Accuracy*) agar kesalahan transkripsi tidak tercampur dengan akurasi NLU/matching.
- **Katalog Uji:** 8 produk khas oleh-oleh Yogyakarta beserta alias lokal (`Bakpia Original` / `Bakpia ori` / `Bakpia kacang hijau`, `Bakpia Cokelat` / `Bakpia coklat`, `Bakpia Pathok 25` / `Pathok 25`, `Geplak Bantul` / `Geplak` / `Geplak gula`, `Keripik Singkong` / `Keripik ubi`, `Keripik Tempe` / `Kripik tempe`, `Yangko Kotagede` / `Yangko`, `Wingko Babat` / `Wingko`).
- **Latensi Pipeline Lokal (NLU + Matching):** Rata-rata **`1.222 ms` per ujaran**; endpoint HTTP lengkap `POST /api/v1/voice/process` (validasi WAV + mock ASR + NLU + DB matcher) rata-rata **`18.94 ms`** (`p95 19.56 ms`).

---

## 2. Hasil Metrik per Kondisi Pengujian (40 Ujaran, 64 Item)

| Kondisi Pengujian | Ujaran | Item Target | Mean WER | Entity Extraction Acc | Quantity Extraction Acc | Product Matching Acc | Voice Item Extraction Acc |
|---|---:|---:|---:|---:|---:|---:|---:|
| Bahasa Indonesia Formal (`formal_id`) | 5 | 10 | `0.00%` | `100.00%` | `100.00%` | `100.00%` | `100.00%` |
| Bahasa Indonesia Informal (`informal_id`) | 5 | 9 | `0.00%` | `100.00%` | `100.00%` | `100.00%` | `100.00%` |
| Variasi Pelafalan (`pronunciation_variants`) | 5 | 7 | `31.17%` | `100.00%` | `100.00%` | `100.00%` | `100.00%` |
| Istilah Lokal Toko (`local_store_terms`) | 6 | 10 | `0.00%` | `100.00%` | `100.00%` | `90.00%` | `90.00%` |
| Lingkungan Tenang Simulasi (`quiet_store_simulated`) | 5 | 8 | `0.00%` | `100.00%` | `100.00%` | `100.00%` | `100.00%` |
| Lingkungan Bising Simulasi (`noisy_store_simulated`) | 10 | 16 | `44.79%` | `100.00%` | `100.00%` | `81.25%` | `81.25%` |
| Edge Case Verifikasi Manusia (`human_verification_edge`) | 4 | 4 | `0.00%` | `100.00%` | `100.00%` | `100.00%` | `100.00%` |
| **KESELURUHAN (*Overall*)** | **40** | **64** | **`15.09%`** | **`100.00%`** | **`100.00%`** | **`93.75%`** | **`93.75%`** |

---

## 3. Verifikasi Guardrail Manusia (*Human Verification*)

Seluruh 4 skenario batas (`human_verification_edge`) lulus **100%**:
- **Produk ambigu (`H-01`: `"Masukkan tiga bakpia"`, `H-04`: `"Masukkan dua keripik"`):** Mengembalikan `match_status = AMBIGUOUS`, `ready_for_cart_draft = false`, disertai daftar kandidat produk — tidak pernah dimasukkan sembarangan ke keranjang.
- **Produk tidak dikenal (`H-02`: `"Masukkan dua dodol garut"`):** Mengembalikan `match_status = NOT_FOUND` dengan rekomendasi pencarian katalog manual.
- **Kuantitas tidak disebut (`H-03`: `"Tambahkan bakpia cokelat"`):** Mengembalikan `quantity = null` (`enter_quantity`), tidak mengarang kuantitas default secara diam-diam.

---

## 4. Analisis Kesalahan (*Error Analysis*) — 4 dari 64 Item

| Case ID | Kondisi | Hipotesis ASR | Mention Terekstrak | Ekspektasi | Aktual | WER | Akar Masalah & Rekomendasi |
|---|---|---|---|---|---|---:|---|
| **L-05** | `local_store_terms` | `"Catat selusin bakpia ori buat oleh-oleh"` | `"bakpia ori buat oleh-oleh"` | `bakpia_ori` (12) | `NOT_FOUND` (12) | `0.00%` | Frasa percakapan ekor (`"buat oleh-oleh"`) belum dipangkas oleh daftar *trailing filler* NLU. Aman (meminta pilihan kasir), disarankan perluas *trailing stop-phrase* di Phase 16. |
| **N-05** | `noisy_store_simulated` | `"masukkan dua geplak ban dan satu kripik tempeh"` | `"geplak ban"` | `geplak` (2) | `NOT_FOUND` (2) | `37.50%` | Pemotongan kata akibat noise berat (`bantul -> ban`) menurunkan skor fuzzy di bawah ambang aman. Sistem memilih `NOT_FOUND` (tidak salah pilih). |
| **N-06** | `noisy_store_simulated` | `"masukan tiga bapia patok dua lima dan dua yanko"` | `"bapia patok dua lima"` | `bakpia_25` (3) | `NOT_FOUND` (3) | `75.00%` | Kombinasi salah eja (`bapia patok`) + angka terucap (`dua lima` alih-alih `25`) di dalam nama produk. Rekomendasi: normalisasi kata bilangan pada nama produk bernomor di Phase 16. |
| **N-08** | `noisy_store_simulated` | `"pesen dua kotak bakpia co kelat"` | `"bakpia co kelat"` | `bakpia_cok` (2) | `NOT_FOUND` (2) | `60.00%` | Pemisahan suku kata (`co kelat`) akibat distorsi ASR; aman tertolak ke `NOT_FOUND` untuk verifikasi kasir. |

---

## 5. Perbandingan Jujur Terhadap Target KPI PRD (§5)

| KPI PRD | Target Awal PRD | Hasil Terukur (Dataset Simulasi) | Status Validasi |
|---|---|---|---|
| **Voice Item Extraction Accuracy** | Minimal `95%` | `100.00%` pada kondisi bersih (`formal`, `informal`, `pronunciation`, `quiet`), `93.75%` keseluruhan (termasuk noise berat WER `44.79%`) | **Preliminary / Belum Konklusif** — Wajib divalidasi ulang dengan rekaman audio asli kasir toko + Whisper live pada tahap pilot Phase 16. |
