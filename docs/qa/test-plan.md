# QA Test Plan — Kulakan (Phase 15)

**Dokumen:** Rencana Pengujian Menyeluruh (Master Test Plan)  
**Fase:** Phase 15 — Integration & Quality Assurance  
**Referensi Utama:** `docs/PRODUCT REQUIREMENT DOCUMENT.pdf` (v1.0 — Section 5, 10, 11, 12, 13, 16, 17, 18, 19, 20, 21)  
**Tanggal Eksekusi:** 2026-12-05  

---

## 1. Tujuan & Ruang Lingkup Pengujian

Pengujian Phase 15 memverifikasi seluruh implementasi backend (Phase 1–12) dan frontend (Phase 13–14) aplikasi **Kulakan** tanpa menambah fitur di luar ruang lingkup MVP, untuk memastikan:

1. Seluruh 38 kebutuhan fungsional (`FR-001` hingga `FR-038`) berjalan sesuai spesifikasi PRD.
2. Enam rantai integrasi inti PRD §20.1 dan delapan integrasi lintas modul tambahan berfungsi konsisten secara atomik.
3. Sembilan skenario penerimaan bisnis (*Acceptance Scenarios* PRD §20.3) terbukti end-to-end dari UI/API hingga status database.
4. Modul AI (**Voice AI** dan **Vision OCR**) dievaluasi secara kuantitatif menggunakan metrik PRD §20.2 (`WER`, `CER`, `Entity Extraction Accuracy`, `Product Matching Accuracy`, `Quantity Extraction Accuracy`, `Field Extraction Accuracy`, `Critical Field Accuracy`) secara objektif tanpa klaim palsu terhadap KPI pilot lapangan.
5. Performa, keandalan, keamanan (Auth, 5-role RBAC, isolasi data pemasok/IDOR, validasi webhook pembayaran), serta kegunaan per pemangku kepentingan (*stakeholder*) terverifikasi dan terdokumentasi.

---

## 2. Kategori Pengujian Wajib (PRD Section 20)

| # | Kategori Pengujian | Fokus & Cakupan | Metode & Alat |
|---|---|---|---|
| 1 | **Functional Testing** | Seluruh 10 domain modul (`FR-001`–`FR-038`) termasuk validasi batas dan audit logging | `pytest` (unit + API), `vitest` + React Testing Library, Browser QA |
| 2 | **Integration Testing** | 6 integrasi wajib PRD §20.1 + 8 integrasi lintas modul (katalog, inventori, notifikasi, dashboard, audit, auth) | `pytest` integration suites (`test_phase15_e2e_qa.py` + 14 suite modul), Live Full-Stack Browser QA |
| 3 | **End-to-End Testing** | 9 skenario bisnis PRD §20.3 (Voice POS → QRIS → Webhook → FEFO → Consignment → OCR → Daily Closing) | Automated Backend E2E + Live Chromium Browser E2E (Next.js production build + FastAPI terisolasi) |
| 4 | **AI Model Evaluation** | Metrik kualitas Voice AI (5 kondisi bahasa/kebisingan) dan Vision OCR (5 kondisi kualitas/format nota) + analisis error | Harness evaluasi deterministik (`app.ai.evaluation`, `app.ai.ocr_evaluation`) + benchmark terukur |
| 5 | **Performance & Reliability** | Target latensi PRD (`<= 3s` halaman utama, `<= 5s` suara singkat, `<= 10s` nota sederhana, update status pembayaran segera setelah webhook valid), query DB, konkurensi, simulasi kegagalan & pemulihan | Script benchmark API + SQLAlchemy query counter, concurrent thread load test, Browser Navigation Timing API, failure-injection tests |
| 6 | **Security Testing** | Autentikasi, 5-role RBAC, isolasi Supplier A vs Supplier B (IDOR), validasi input/SQLi/upload, rate limiting, keamanan webhook Midtrans (SHA-512, replay, amount mismatch), privasi & audit | `pytest` security suite (`test_phase15_security_reliability.py`), static secret/storage scan, browser cross-role checks |
| 7 | **Usability & UAT** | Evaluasi tugas per peran (`Store Owner`, `Cashier`, `Store Admin`, `Supplier`, `System Admin`), tata letak responsif (desktop/tablet/mobile), dan pemisahan tegas antara *Internal QA Walkthrough* vs *Field UAT* dengan pengguna nyata | Walkthrough browser terstruktur pada 5 peran & multi-viewport; formulir & protokol *Field UAT* (ditandai *Pending Field UAT* karena belum melibatkan pemilik toko/kasir/pemasok eksternal nyata) |

---

## 3. Isolasi Lingkungan Pengujian (Test Environment Guardrails)

| Komponen | Kebijakan Isolasi Phase 15 | Status Aktual |
|---|---|---|
| **Database** | Dilarang keras memakai database produksi/Supabase live untuk uji destruktif. Menggunakan SQLite terisolasi per sesi/file sementara (`tmp_path` / direktori `scratch/`) dengan seluruh 10 migrasi Alembic (`20261204_0001`–`20261205_0010`) + dry-run DDL PostgreSQL (`alembic upgrade head --sql`). | Terpenuhi (Live Supabase tidak dikonfigurasi di lokal; `test_live_supabase_readiness_endpoint` berstatus `SKIPPED`/`Blocked` sesuai aturan). |
| **Payment Gateway** | Dilarang mengirim transaksi uang nyata. Menggunakan `MIDTRANS_PROVIDER=mock` + `MIDTRANS_ENVIRONMENT=sandbox` + dedicated test `MIDTRANS_SIGNATURE_SECRET_KEY` (hanya di memori/env proses pengujian, tidak pernah masuk repo). | Terpenuhi (kredensial Midtrans Sandbox eksternal belum disuplai → uji jaringan ke `api.sandbox.midtrans.com` dicatat `Blocked`). |
| **Voice AI & Vision OCR** | Menggunakan `SPEECH_PROVIDER=mock`, `OCR_PROVIDER=mock` + `STORAGE_PROVIDER=local` di direktori temporer untuk pengujian fungsional/integrasi/keamanan, serta harness evaluasi terlabel untuk pengukuran metrik AI. | Terpenuhi (server Whisper & PaddleOCR/Tesseract eksternal belum tersedia di host lokal → hasil AI ditandai secara jujur sebagai *Preliminary / Synthetic Controlled*, bukan bukti pilot audio/foto lapangan). |
| **Kerahasiaan (Secrets)** | Tidak ada secret, kata sandi asli, kunci API, atau token mentah yang disimpan ke `docs/qa/` maupun `frontend/`. | Terverifikasi melalui scan otomatis. |

---

## 4. Klasifikasi Defect & Kriteria Keluar (*Exit Criteria*)

### 4.1 Klasifikasi Severity Defect

| Severity | Definisi | Kebijakan Penanganan |
|---|---|---|
| **Critical** | Kerusakan integritas finansial, pemotongan stok ganda/sebelum lunas, kebocoran data antar pemasok/tenant, bypass autentikasi/RBAC, atau kegagalan fatal alur inti. | Wajib diperbaiki sebelum lulus Phase 15 (0 unresolved). |
| **High** | Fitur bisnis inti MVP gagal atau terblokir tanpa workaround layak (mis. dokumen OCR bersih tidak dapat disetujui di UI, alur OCR → Cashbook terputus). | Wajib diperbaiki sebelum lulus Phase 15 (0 unresolved untuk alur MVP inti). |
| **Medium** | Gangguan fungsi atau pengalaman pengguna yang masih memiliki workaround atau terjadi pada mode simulasi/konfigurasi tertentu. | Diperbaiki pada Phase 15 bila akar masalah jelas & berisiko rendah; sisanya didokumentasikan. |
| **Low** | Masalah minor kosmetik, teks, atau optimasi lanjutan yang tidak menghambat operasional. | Diperbaiki bila ringan atau dicatat sebagai *Deferred* untuk Phase 16+. |

### 4.2 Baseline Sebelum Perbaikan Phase 15 (Hasil STEP 1)

| Suite / Tool | Hasil Baseline | Catatan |
|---|---|---|
| Backend `pytest` | **180 passed, 1 skipped, 0 failed** (125.81s) | 1 skipped: `test_live_supabase_readiness_endpoint` (`RUN_DB_INTEGRATION_TESTS` tidak aktif). |
| Backend `ruff check .` | **0 error** | Seluruh 309 file Python lulus lint. |
| Backend `ruff format --check .` | **309 files formatted** | Tidak ada deviasi format. |
| Alembic Migration Check | **10/10 revisi lulus** (`20261205_0010` head) | 34 tabel aplikasi + `alembic_version` terbentuk di SQLite; 1.536 baris DDL PostgreSQL valid. |
| Frontend `vitest` | **5 files, 24 passed, 0 failed** | Seluruh komponen/RBAC/API client/Phase 14 unit test lulus. |
| Frontend `tsc --noEmit` | **0 error** | Strict TypeScript bersih. |
| Frontend `eslint .` | **0 error, 0 warning** | Tidak ada peringatan lint. |
| Frontend `next build` | **17/17 routes built** (5.1s) | Shared First Load JS `103 kB`; halaman fitur `126–144 kB`. |
| Integritas Dokumen PRD | **Utuh (SHA-256 cocok)** | Kedua file PDF di `docs/` tidak berubah. |

### 4.3 Exit Criteria Phase 15

1. Seluruh 38 `FR-001`–`FR-038`, 6 rantai integrasi PRD §20.1, dan 9 skenario E2E PRD §20.3 telah diuji dan terdokumentasi beserta status jujur (`Pass`, `Fail`, `Blocked`, `Preliminary`).
2. Evaluasi Voice AI & Vision OCR menghasilkan metrik numerik yang dapat direproduksi lengkap dengan analisis kesalahan dan pemisahan status *Preliminary (Synthetic)* vs *Field Pilot KPI*.
3. Benchmark performa, pengujian reliabilitas/pemulihan, pengujian keamanan (termasuk Supplier A vs B IDOR & webhook security), dan walkthrough kegunaan 5 peran selesai dijalankan.
4. Seluruh defect **Critical** dan **High** pada alur MVP inti telah diperbaiki pada akar masalahnya dan lulus *full regression testing* (backend + frontend + build).
5. Seluruh keterbatasan (layanan eksternal belum terhubung, *Field UAT* dengan pelaku UMKM nyata belum dilaksanakan) dinyatakan secara transparan dalam penilaian kesiapan rilis dan kesiapan Phase 16.
