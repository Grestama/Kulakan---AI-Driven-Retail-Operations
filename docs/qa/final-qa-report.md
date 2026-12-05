# Final QA Report — Kulakan Phase 15 Integration & Quality Assurance

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Cakupan:** Phase 15 — Integration & Quality Assurance (STEP 1 s.d. STEP 10, sesuai PRD Section 11, 19, 20, dan 21)  
**Keputusan Kesiapan Rilis (Release Readiness Verdict):** **`Ready with limitations`**

---

## A. Executive QA Summary

Seluruh rangkaian **Phase 15 — Integration & Quality Assurance** pada platform **Kulakan** telah diselesaikan secara menyeluruh mencakup pengujian fungsional (`FR-001` s.d. `FR-038`), pengujian integrasi lintas modul (6 rantai wajib PRD §20.1 + 8 integrasi tambahan), pengujian end-to-end otomatis dan live browser Chromium pada seluruh 5 peran pemangku kepentingan, evaluasi kuantitatif model AI (Voice AI & Vision OCR), benchmark performa & reliabilitas, audit keamanan (Auth/CSRF/RBAC/IDOR/Webhook/Upload/SQLi/Rate-limit), serta Internal QA Usability & UAT Walkthrough.

- **Defect Ditemukan & Diselesaikan:** 5 defect nyata ditemukan (`0 Critical`, `2 High`, `2 Medium`, `1 Low`) — **seluruh 5 defect telah diperbaiki dan diverifikasi ulang (`0 Unresolved`)** tanpa regresi.
- **Hasil Regresi Akhir:**
  - Backend: **185 passed, 1 skipped, 0 failed**, `ruff check .` **0 errors**, `ruff format --check .` **311 files formatted**, Alembic head **`20261205_0010`**.
  - Frontend: **6 files / 29 passed, 0 failed** (Vitest), `tsc --noEmit` **0 errors**, `eslint .` **0 errors / 0 warnings**, `next build` **17/17 routes**.
  - Live Browser Chromium (5 peran, 10 rute): **6/6 fase PASS**, 0 console error, 0 page crash, 0 horizontal overflow (Desktop/Tablet/Mobile), seluruh waktu muat `< 3 detik` (`549–2.427 ms`).
- **Status Kejujuran Keterbatasan:** Pengujian pada host lokal berjalan dalam mode terisolasi (SQLite lokal, mock/sandbox provider, dataset evaluasi AI sintetis/terkendali) karena kredensial/layanan eksternal (Supabase PostgreSQL live, Midtrans Sandbox kredensial nyata, server Whisper ASR live, server PaddleOCR/Tesseract live) serta **Real-User UMKM Field UAT** belum tersedia di lingkungan ini. Oleh karena itu keputusan rilis resmi adalah **`Ready with limitations`** — siap memasuki tahap staging terintegrasi & pilot lapangan Phase 16.

---

## B. Testing Environment

- **Sistem Operasi & Runtime:** Windows host; Python virtualenv `backend/.venv` (Pytest, Ruff, Alembic, FastAPI TestClient, OpenCV); Node.js/Next.js 15 (`vitest`, `tsc`, `eslint`, `next build`); Chromium live browser terotomasi.
- **Konfigurasi Lingkungan:** Hanya berkas `.env.example` yang tersedia di `backend/` dan `frontend/`. Tidak ada kredensial produksi/sandbox pihak ketiga pada host (`psql`, `docker`, `tesseract`, `ffmpeg`, `playwright` CLI eksternal tidak terpasang).
- **Database Uji:** SQLite file-backed & in-memory terisolasi yang dimigrasi penuh via 10 revisi Alembic (`20261204_0001` → `20261205_0010`), plus verifikasi DDL PostgreSQL offline (`1.536` baris, 34 tabel aplikasi + `alembic_version`).
- **Integritas Dokumen PRD:** Kedua PDF referensi di `docs/` diverifikasi utuh dengan hash SHA-256 identik sebelum dan sesudah pengujian.

---

## C. Requirement Traceability Matrix (RTM)

Seluruh **38 Functional Requirements (`FR-001` s.d. `FR-038`)** telah dipetakan ke kode backend/frontend, kasus uji otomatis, dan bukti live browser pada [requirement-traceability.md](./requirement-traceability.md):
- **Verified (Local / Automated + Live Browser):** 38/38 FR terimplementasi dan terverifikasi pada lingkungan lokal/simulasi.
- **Pending Live External Provider Verification (Phase 16):** 6 FR yang bergantung pada layanan eksternal nyata (`FR-005` Whisper live audio, `FR-010`/`FR-011`/`FR-012` Midtrans Sandbox kredensial & webhook jaringan nyata, `FR-020` PaddleOCR/Tesseract live engine, serta eksekusi PostgreSQL/Supabase live).

---

## D. Functional Testing Summary

- **Cakupan:** 16 modul backend, 17 router API (`121` path OpenAPI), 17 rute Next.js, dan seluruh **8 aksi audit wajib FR-037** (`pos_order.confirmed`, `payment.settled`, `consignment_receipt.confirmed`, `inventory.adjusted`, `ocr_document.approved`, `expense.created_from_ocr`, `financial_report.approved`, `settlement.approved` / terkait).
- **Temuan & Resolusi:** **BUG-001** (dokumen OCR `extracted` terkunci dari review/approve di UI) dan **BUG-003** (prioritas URL QR eksternal di POS) berhasil diidentifikasi, diperbaiki, dan lolos uji ulang.
- **Detail:** Lihat [functional-testing.md](./functional-testing.md) dan [test-cases.md](./test-cases.md).

---

## E. Integration Testing Summary

- **6 Rantai Integrasi Wajib PRD §20.1:**
  1. `Voice POS → Product Catalog` — **PASS** (pencocokan katalog & alias, proteksi item ambigu/tidak ditemukan).
  2. `Transaction → Payment Gateway` — **PASS** (order terkonfirmasi menghasilkan Dynamic QRIS valid + status check konsisten pasca **BUG-004**).
  3. `Payment → Inventory` — **PASS** (stok tidak berkurang sebelum lunas; hanya berkurang **tepat satu kali** via FEFO setelah webhook valid; replay webhook 100% idempoten).
  4. `Supplier QR → Consignment Receiving` — **PASS** (payload `KULAKAN:SUPPLIER:V1:...` menghubungkan pemasok & perjanjian ke penerimaan dan batch inventori baru).
  5. `OCR → Cashbook` — **PASS** (backend & UI pasca perbaikan **BUG-002**: nota disetujui langsung dicatat ke pengeluaran `EXP-...` dengan pembaruan status downstream).
  6. `Sales + Consignment + Expense → Financial Report` — **PASS** (pemisahan akuntansi akurat: Omzet `Rp 160k`, COGS Toko `Rp 30k`, Hak Pemasok `Rp 80k`, Komisi Toko `Rp 20k`, Laba Kotor `Rp 50k`, Beban OCR `Rp 36k`, Laba Bersih `Rp 14k`).
- **8 Integrasi Lintas Modul Tambahan:** Seluruhnya **PASS** (Dashboard parity, Expiry/Stock alerts, Supplier Portal approval gating, CSV/PDF export, RBAC/Auth, Audit Logging, Idempotency concurrency, Mock provider persistence).
- **Detail:** Lihat [integration-testing.md](./integration-testing.md).

---

## F. End-to-End Testing Summary

- **9 Skenario Penerimaan PRD §20.3:** 9/9 **PASS** pada test integrasi otomatis (`test_phase15_e2e_qa.py`) dan live Chromium full-stack (5 peran: `kasir`, `admin`, `owner`, `pemasok.sentosa`, `sysadmin`).
- **Bukti Live Browser:** Terverifikasi pada host `http://localhost:3000` & `http://localhost:8000` tanpa origin terblokir, 0 console error, 0 crash, transaksi suara → QRIS lokal `208×208` → webhook signed + duplicate replay → FEFO `6→4` (expired `4/4` aman) → OCR approve → `EXP-20261129-AC1CCF8E` → laporan disetujui `FIN-20261205-E40A6A22` → portal pemasok `STL-20261205-A2D84066` `Rp 40.000` tanpa kebocoran Supplier B.
- **Detail:** Lihat [end-to-end-testing.md](./end-to-end-testing.md).

---

## G. AI Evaluation Summary (Preliminary Synthetic — Bukan Klaim KPI Produksi)

1. **Voice AI (40 ujaran, 64 item, 7 kondisi; `live_audio_verified = false`):**
   - `Mean WER` (simulasi transkripsi): `15.09%` (`0%` pada formal/informal/tenang; `31.17%` varian pelafalan; `44.79%` kebisingan tinggi).
   - `Entity Extraction`: `100.00%`, `Quantity Extraction`: `100.00%`, `Product Matching` / `Voice Item Extraction`: `93.75%`, rata-rata latensi NLU+Match `1.222 ms/ujaran`.
   - Kasus gagal aman (`NOT_FOUND`, 0 salah masuk keranjang): 1 frasa tambahan (`L-05` `"buat oleh-oleh"`) dan 3 kasus kebisingan berat (`N-05`, `N-06`, `N-08`).
   - Status terhadap KPI PRD (`>= 85%` akurasi suara): **Preliminary Pass pada pipeline NLU/matching; Evaluasi ASR Audio Nyata (Whisper) = Blocked / Pending Phase 16**.
2. **Vision OCR (20 nota, 5 kondisi PRD; `live_field_dataset_verified = false`):**
   - Pasca perbaikan **BUG-005**: `Mean CER = 4.07%`, `Mean WER = 5.61%`, `Field Extraction = 90.54%`, `Product Matching = 95.24%` (naik dari `90.48%`; `varied_supplier_layout` `75% → 100%`), `Critical Field Accuracy = 92.23%`, rata-rata structuring+matching `4.233 ms/dokumen`.
   - Preprocessing & quality gate OpenCV nyata (`35.22–42.65 ms`): akurat memblokir citra buram ekstrem (`blur_score = 0.70`) & terlalu gelap (`brightness = 28.32`); validasi silang aritmetika menangkap 100% salah baca angka (`BL-01`, `BL-04`, `HW-03`) dengan 0 fabrikasi field kosong.
   - Status terhadap KPI PRD (`>= 90%` akurasi field kritis OCR): **Preliminary Pass (`92.23%`) pada pipeline structuring/matching; Evaluasi Engine OCR Nyata pada Nota Fisik Lapangan = Blocked / Pending Phase 16**.
- **Detail:** Lihat [voice-ai-evaluation.md](./voice-ai-evaluation.md) dan [ocr-evaluation.md](./ocr-evaluation.md).

---

## H. Performance & Reliability Summary

- **Frontend Page Load (Target PRD `<= 3.000 ms`):** 10/10 rute lulus di localhost (`549 ms – 2.427 ms`).
- **Backend Latency (dataset 50 produk, 10 pemasok, 50 batch, 40 transaksi lunas, 15 pengeluaran):**
  - `dashboard/overview`: avg `58.49 ms` (p95 `81.48 ms`, `31` SQL — dicatat sebagai kandidat optimasi RTT cloud di Phase 16).
  - `notifications` `14.27 ms`, `products` `17.18 ms`, `inventory/batches` `16.27 ms`, `financial/settlements` `17.54 ms`.
  - `voice/process` (mock ASR) avg `18.94 ms` (p95 `19.56 ms`) — memenuhi `<= 5s` di mode mock; inference Whisper nyata menunggu Phase 16.
  - `ocr/process` (OpenCV nyata + mock OCR) avg `125.05 ms` (p95 `159.38 ms`) — memenuhi `<= 10s` di mode mock; inference OCR nyata menunggu Phase 16.
  - `payments/webhooks/midtrans`: `65.13 ms` (pembaruan langsung ke `paid` + pemotongan FEFO).
- **Concurrency & Recovery:** `32/32` paralel reads HTTP 200; `8/8` replay webhook paralel 100% idempoten (`stock_deduction_rows = 1`); kegagalan ASR, OCR, Midtrans timeout, dan putus jaringan UI Dashboard pulih bersih tanpa korup stok/transaksi.
- **Detail:** Lihat [performance-testing.md](./performance-testing.md) dan [reliability-testing.md](./reliability-testing.md).

---

## I. Security Testing Summary

- **Autentikasi & Sesi:** Login JWT cookie HttpOnly, proteksi CSRF double-submit, revokasi token logout, dan rate limiting login (`HTTP 429`) → **PASS**.
- **RBAC 5 Peran & Isolasi IDOR Pemasok:** Seluruh batasan peran teruji ketat; Supplier A diblokir `403` saat mengakses profil/produk/QR/penerimaan/settlement milik Supplier B dan listing bebas kebocoran; akses rute internal toko diblokir di backend dan frontend → **PASS**.
- **Keamanan API, Upload & Webhook:** Payload SQLi tidak merusak tabel dan mengembalikan hasil kosong aman; file upload dengan MIME/ekstensi ter-spoof ditolak; webhook Midtrans dengan signature palsu, mismatch nominal, order tak dikenal, maupun out-of-order downgrade ditolak aman → **PASS**.
- **Kebersihan Rahasia:** Zero secret/credential tersimpan di `frontend/src/` maupun `docs/qa/`.
- **Detail:** Lihat [security-testing.md](./security-testing.md).

---

## J. Usability & UAT Summary

- **Internal QA Usability Walkthrough (5 peran, 3 viewport):** **PASS** (0 overflow di `1440×900`, `768×1024`, `390×844`; konsistensi copy Bahasa Indonesia & warna status; pengaman konfirmasi manusia pada POS, OCR, dan Laporan).
- **Real-User UMKM Field UAT:** **Pending Field UAT (Phase 16)** — belum ada pengujian atau tanda tangan pengguna UMKM nyata sehingga tidak ada skor kepuasan/SUS yang diklaim.
- **Detail:** Lihat [usability-testing.md](./usability-testing.md) dan [uat-report.md](./uat-report.md).

---

## K. Defect Summary

- **Total:** 5 defect (`0 Critical`, `2 High`: BUG-001, BUG-002; `2 Medium`: BUG-003, BUG-004; `1 Low`: BUG-005).
- **Terselesaikan:** **5/5 Fixed & Verified (`0 Unresolved`)**.
- **Detail:** Lihat [bug-reports.md](./bug-reports.md).

---

## L. Regression Testing Summary

- Seluruh suite regresi pasca perbaikan lulus **100%**: Backend `185 passed, 1 skipped, 0 failed`, Ruff `0 errors`, `311` file terformat; Frontend `29 passed, 0 failed`, `tsc` `0 errors`, `eslint` `0 errors/warnings`, `next build` `17/17 routes`; OCR Product Matching naik `90.48% → 95.24%`; Live Browser re-verified 6/6 fase.
- **Detail:** Lihat [regression-testing.md](./regression-testing.md).

---

## M. Known Limitations

1. **Layanan Eksternal Belum Diuji Live (Blocked pada Host Terisolasi):** Supabase PostgreSQL live, Midtrans Sandbox API/webhook eksternal, server Whisper ASR live, dan engine PaddleOCR/Tesseract live belum diuji end-to-end dengan kredensial jaringan aktual.
2. **Evaluasi AI Bersifat Preliminary Synthetic:** Metrik WER/CER/akurasi AI saat ini memvalidasi pipeline preprocessing OpenCV, NLU, structuring, arithmetic check, dan product matching; akurasi audio lingkungan toko nyata dan foto nota termal/tulis tangan kamera nyata wajib diukur ulang di Phase 16.
3. **Real-User UMKM Field UAT Belum Dilaksanakan:** Uji penerimaan pengguna nyata bersama pemilik toko, kasir, admin, dan pemasok UMKM dijadwalkan di Phase 16.
4. **Jumlah Query Dashboard (`31` SQL):** Sangat cepat di SQLite lokal (`58.49 ms`), namun perlu pemantauan & optimasi RTT saat terhubung ke cloud Supabase PostgreSQL.

---

## N. Release Readiness Assessment

- **Verdict:** **`Ready with limitations`**
- **Justifikasi:**
  - **Mengapa tidak `Not ready`:** Nol defect Critical/High/Medium/Low terbuka; seluruh alur inti MVP (`FR-001`–`FR-038`), integritas stok FEFO sekali-potong, pemisahan akuntansi konsinyasi, keamanan RBAC/IDOR/webhook, build produksi frontend, serta seluruh 185 test backend dan 29 test frontend lulus bersih.
  - **Mengapa belum `Ready` penuh untuk produksi publik:** Integrasi live terhadap 4 dependensi eksternal (Supabase PostgreSQL, Midtrans Sandbox/Production, Whisper ASR, PaddleOCR/Tesseract) dan Real-User Field UAT masih tertunda ke tahap deployment & pilot (Phase 16).

---

## O. Phase 16 Readiness (Checklist Pra-Deployment & Pilot)

Sistem **siap melangkah ke Phase 16 (Deployment, External Integration Verification & Field Pilot)** dengan prasyarat eksekusi berikut:
1. Provisioning environment staging dengan kredensial rahasia terkelola (Supabase PostgreSQL + jalankan `alembic upgrade head`, Midtrans Sandbox + public webhook URL HTTPS, server Whisper ASR, server OCR).
2. Eksekusi smoke test integrasi eksternal untuk 6 FR tertunda (`FR-005`, `FR-010`, `FR-011`, `FR-012`, `FR-020`, + PostgreSQL-only test yang sebelumnya di-skip).
3. Pengukuran ulang latensi end-to-end pada cloud staging (termasuk evaluasi optimasi `31` query `/dashboard/overview` dan latensi aktual Whisper/OCR).
4. Pelaksanaan **Real-User Field UAT** bersama perwakilan Store Owner, Cashier, Store Administrator, dan Supplier menggunakan dataset suara & nota fisik nyata untuk memperoleh *Production Sign-Off*.
