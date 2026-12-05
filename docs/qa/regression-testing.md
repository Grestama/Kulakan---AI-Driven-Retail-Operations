# Regression Testing Report — Kulakan Phase 15 QA

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Cakupan Regresi:** Seluruh suite otomatis backend, kualitas kode & migrasi skema, seluruh suite otomatis frontend, build produksi Next.js, benchmark AI, serta re-verifikasi live Chromium pasca seluruh 5 perbaikan defect (**BUG-001** s.d. **BUG-005**).

---

## 1. Perbandingan Baseline (Pra-Phase 15) vs Post-Fix (Pasca-Phase 15)

| Dimensi Pengujian | Baseline Pra-Phase 15 | Post-Fix Pasca-Phase 15 | Delta / Catatan | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Backend Pytest Suite** | `180 passed, 1 skipped, 0 failed` (`125.81s`) | `185 passed, 1 skipped, 0 failed` (`188.93s`) | `+5` test integrasi/E2E/keamanan baru (`test_phase15_e2e_qa.py`, `test_phase15_security_reliability.py`); `1 skipped` adalah test PostgreSQL-only yang secara eksplisit di-skip pada lingkungan tanpa server PostgreSQL live | **PASS** |
| **Backend Ruff Lint (`ruff check .`)** | `0 errors` | `0 errors` (`All checks passed!`) | Bersih 100% setelah perbaikan 3 baris komentar E501 | **PASS** |
| **Backend Ruff Format (`ruff format --check .`)** | `309 files formatted` | `311 files already formatted` | `+2` file test Phase 15 sesuai standar format | **PASS** |
| **Database Schema / Alembic** | `20261205_0010 (head)` (35 tabel SQLite, 1.536 baris DDL PostgreSQL) | `20261205_0010 (head)` (tidak ada migrasi destruktif baru) | Stabil, tanpa regresi skema | **PASS** |
| **Frontend Vitest Suite** | `5 files, 24 passed, 0 failed` | `6 files, 29 passed, 0 failed` | `+5` unit/UI reliability test baru (`phase15-qa-reliability.test.tsx` mencakup BUG-001, BUG-002, BUG-003, Dashboard retry, POS ambiguous guard) | **PASS** |
| **Frontend TypeScript (`tsc --noEmit`)** | `0 errors` | `0 errors` | Termasuk sinkronisasi tipe `approveDocument` (BUG-001) & `createExpenseFromOcr` (BUG-002) | **PASS** |
| **Frontend ESLint (`eslint .`)** | `0 errors, 0 warnings` | `0 errors, 0 warnings` | Bersih 100% | **PASS** |
| **Frontend Production Build (`next build`)** | `17/17 routes` (`5.1s`) | `17/17 routes` (`6.2s`, Shared First Load JS `103 kB`, rute `126–144 kB`) | Tanpa error kompilasi maupun peringatan bundle | **PASS** |
| **OCR Benchmark — Product Matching** | `90.48%` (`varied_supplier_layout`: `75.00%`) | `95.24%` (`varied_supplier_layout`: `100.00%`) | `+4.76` poin pasca perbaikan **BUG-005**, 0 regresi pada 4 kondisi lain | **IMPROVED** |
| **Live Full-Stack Chromium E2E (5 Peran)** | *Belum dijalankan sebelum Phase 15* | **6/6 fase PASS**, 10 rute `< 3s`, 0 console error, 0 overflow pada 3 viewport | Memverifikasi langsung perbaikan BUG-001, BUG-002, BUG-003, BUG-004 | **PASS** |

---

## 2. Daftar Suite Pengujian Baru yang Ditambahkan pada Phase 15

1. **`backend/tests/integration/test_phase15_e2e_qa.py`** (1 skenario E2E komprehensif):
   - Menguji seluruh 6 rantai integrasi PRD §20.1, seluruh 9 skenario penerimaan PRD §20.3, konsistensi angka keuangan lintas modul (`Omzet Rp 160k`, `COGS Rp 30k`, `Hak Pemasok Rp 80k`, `Komisi Rp 20k`, `Laba Kotor Rp 50k`, `Pengeluaran OCR Rp 36k`, `Laba Bersih Rp 14k`), ekspor CSV/PDF, gating portal pemasok, dan seluruh 8 aksi audit wajib FR-037.
2. **`backend/tests/integration/test_phase15_security_reliability.py`** (4 suite integrasi):
   - Autentikasi JWT, CSRF double-submit, logout/revokasi token, login HTTP 429 rate limiting.
   - Matriks RBAC 5 peran & isolasi IDOR Supplier A vs Supplier B.
   - Pengujian keamanan SQLi, upload ter-spoof, validasi signature/nominal/order/out-of-order webhook Midtrans, serta simulasi pemulihan gangguan ASR/OCR/Midtrans timeout.
   - Regression test khusus **BUG-004** (persistensi `MockPaymentProvider` lintas request).
3. **`frontend/tests/unit/phase15-qa-reliability.test.tsx`** (5 test UI):
   - Regression **BUG-001** (dokumen OCR berstatus `extracted` dapat diedit & disetujui).
   - Regression **BUG-002** (handoff UI `Catat ke Pengeluaran` + pembaruan lencana).
   - Regression **BUG-003** (prioritas data URL QR lokal di atas URL eksternal).
   - Pemulihan kegagalan jaringan pada Dashboard (`Coba Lagi`).
   - Pengaman item Voice POS berstatus `AMBIGUOUS`.

---

## 3. Verifikasi Integritas Aset & Lingkungan Pasca-Regresi

- **Integritas Dokumen PRD Asli:** Kedua file PDF PRD di `docs/` tidak diubah (diverifikasi ulang melalui hash SHA-256).
- **Kebersihan Proses Latar Belakang:** Seluruh server demo sementara (FastAPI & Next.js) dihentikan bersih pasca pengujian live browser.
- **Kebersihan Repositori & Rahasia:** Tidak ada kredensial, password uji, API key, atau token mentah yang disimpan ke dokumentasi `docs/qa/` maupun kode aplikasi `frontend/src/`.
- **Kesimpulan Regresi:** Seluruh perbaikan defect **BUG-001 s.d. BUG-005** terverifikasi **0 regresi** di seluruh lapisan backend, AI parsing, dan frontend.
