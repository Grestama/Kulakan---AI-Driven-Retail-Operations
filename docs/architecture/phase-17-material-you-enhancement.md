# Phase 17 — Material You Experience Enhancement, Interactive Visual System & Feature Scope Development

> **Tanggal:** 2026-12-06  
> **Lingkup:** Frontend (`frontend/src/`, `frontend/tests/unit/`)  
> **Status:** Selesai & Terverifikasi (`typecheck` 0 error, `eslint` 0 error/warning, Vitest `37/37` passed, `next build` `17/17` routes, Shared First Load JS `103 kB`)  
> **Kebijakan AI:** `AI_INFERENCE_ENABLED=false` tetap dipertahankan; **nol** eksekusi model AI / unduhan model / API berbayar otomatis.

---

## 1. Arah Desain & Prinsip Utama

Phase 17 menyempurnakan fondasi **Material You (Material 3-inspired UI)** milik Kulakan **tanpa redesign total** dan tanpa mengubah identitas tema terang operasional:

- **Primary Brand Seed (Nordic Slate Navy):** `#39455b` (`--color-primary`), mid `#485d72`, light `#5d6f87`, dengan gradien hero `--hero-gradient-rich` (`#637790 → #495e74 → #344156`).
- **Secondary Accent (Warm Terracotta Coral):** `#f08f5c` (`--color-secondary`), hover `#e27a46`, active `#d36a36`, soft peach `#fdf1ea` (`--color-secondary-soft`), kontras teks `#2a160b` (`7.22:1` AAA).
- **Neutral Gallery Surfaces:** `#f3f4f7` (`--color-bg`), `#ffffff` (`--color-surface`), `#eaeff4` (`--color-surface-subtle`), border `#cfd8e3` / strong `#aab8c7`.
- **Semantic Status Tokens (WCAG AA+ terverifikasi):**
  - Success: `#2e694c` (`6.48:1`)
  - Warning: `#964b1b` (`5.70:1`)
  - Danger: `#b2352c` (`6.11:1`)
  - Info: `#485d72` (`6.81:1`)
- **Shape System:** Seragam `rounded-3xl` pada card, overlay, state views (`EmptyState`, `LoadingState`, `ErrorState`, `SuccessState`, `AccessDeniedState`), dan sidebar; `rounded-2xl` pada field input/textarea/select, dropdown, toast, dan sub-tile; `rounded-full` pada tombol aksi, segmented tabs, period filter, dan indikator aktif navigasi mobile.
- **Sumber Token:** `frontend/src/styles/tokens.css` & `frontend/src/styles/tokens.ts` (`KULAKAN_COLORS`, `KULAKAN_MOTION`, `KULAKAN_RADII`).

---

## 2. Inventaris Komponen UI (Baru & Diperkaya)

| Komponen | Lokasi | Status | Ringkasan |
| --- | --- | --- | --- |
| `AmbientBackground` | `components/ui/AmbientVisuals.tsx` | **Baru** | Orbs & radial gradients dekoratif (`auth`, `hero`, `tonal-peach`, `empty`), wajib `aria-hidden="true"` & `pointer-events-none`. |
| `IsometricCommerce3D` | `components/ui/AmbientVisuals.tsx` | **Baru** | Ilustrasi 3D isometrik kotak oleh-oleh, bola keramik coral, & `DateTape` berbasis CSS 3D `perspective` + SVG berlapis (`showcase` dengan pointer-tilt desktop & `hero-mini`), **0 kB WebGL/Three.js**. |
| `CompositionDonutChart` | `components/ui/Charts.tsx` | **Baru** | Grafik donat SVG interaktif tanpa dependensi pihak ketiga; hover highlight + `tabular-nums`, hanya menampilkan nilai aktual dari caller. |
| `InteractiveBarChart` | `components/ui/Charts.tsx` | **Baru** | Grafik batang proporsional horizontal dengan animasi `.animate-bar-grow` & hover highlight; hanya menampilkan angka backend. |
| `StackedProportionBar` | `components/ui/Charts.tsx` | **Baru** | Bilah proporsi bertumpuk dengan legenda pill interaktif untuk distribusi stok dan kapasitas batch. |
| `KpiCard` | `components/ui/LayoutPrimitives.tsx` | **Baru** | Kartu KPI Material You dengan medali ikon tonal, hover micro-lift, dan slot footer terstruktur. |
| `Tabs` | `components/ui/LayoutPrimitives.tsx` | **Baru** | Segmented pill tabs aksesibel (`role="tablist"`, `role="tab"`, `aria-selected`, badge opsional). |
| `IconButton` | `components/ui/Button.tsx` | **Baru** | Tombol ikon bulat dengan `aria-label` wajib dan micro-interaction konsisten. |
| `Toggle` | `components/ui/FormControls.tsx` | **Baru** | Switch aksesibel (`role="switch"`, `aria-checked`) dengan transisi thumb coral/slate. |
| `Button`, `Card`, `Input`, `Textarea`, `Select`, `RadioGroup` | `components/ui/*` | **Diperkaya** | Penegasan outline tonal, hover lift/border, coral glow pada CTA sekunder, `active:scale-[0.98]`, `interactive` & `emphasis` pada `Card`. |
| `DataTable`, `Skeleton`, `Tooltip`, `DropdownMenu` | `components/ui/*` | **Diperkaya** | Shimmer skeleton, row hover `hover:bg-primary-soft/45`, dukungan `onRowClick`, transisi dropdown/tooltip halus. |
| `Modal`, `Drawer`, `StateViews`, `ToastProvider` | `components/feedback/*` | **Diperkaya** | Animasi masuk GPU-only (`backdrop-in`, `modal-in`, `drawer-right/left`, `toast-in`), `EmptyState` dengan ambient ringan, radius `rounded-3xl`. |
| `AppShell`, `Sidebar`, `Topbar`, `NavigationItemLink`, `MobileNavigation` | `components/layout/*`, `components/navigation/*` | **Diperkaya** | Transisi halaman `230ms` keyed by `pathname`, indikator coral aktif di sidebar, pill container aktif di bottom nav mobile, `backdrop-blur-md` topbar. |

---

## 3. Sistem Motion & Penempatan Visual 3D Strategis

- **Durasi & Easing:** Transisi cepat & tenang (`150ms–230ms` untuk interaksi UI/page enter, spring lembut `--ease-spring-soft`), animasi GPU-only (`transform`, `opacity`).
- **Keyframes (`tokens.css`):** `page-enter`, `card-enter` (+ `.stagger-1..4`), `backdrop-in`, `modal-in`, `drawer-right`, `drawer-left`, `dropdown-in`, `toast-in`, `float-a`, `float-b`, `float-3d`, `shimmer`, `bar-grow`, `voice-bar`.
- **Aksesibilitas Gerak:** Blok `@media (prefers-reduced-motion: reduce)` menonaktifkan seluruh keyframe ambient/transisi dan menonaktifkan pointer-tilt pada `IsometricCommerce3D`.
- **Disiplin Visual 3D & Ambient (Anti-Clutter):**
  - **Dipasang pada:** `/login` (desktop showcase `IsometricCommerce3D variant="showcase"` + `AmbientBackground variant="auth"`), `/dashboard` hero (`hero-mini` + ambient `hero` + `tonal-peach` pada kartu konsinyasi), `/supplier-portal` hero (`hero` + `tonal-peach`), dan `EmptyState` (`empty`).
  - **Dijaga bersih (tanpa blob/3D dekoratif):** Ruang kerja fokus tinggi seperti `/pos` (katalog & QRIS), `/inventory`, `/consignment`, workspace verifikasi `/ocr`, dan tabel `/reports`.

---

## 4. Pemetaan Cakupan Fitur PRD (Audit 5 Kategori)

| Modul / Fitur | Rute | Kategori Audit | Catatan Implementasi & Ketergantungan API |
| --- | --- | --- | --- |
| Autentikasi & Sesi Tertutup (RBAC) | `/login`, `/forbidden` | **Implemented & Verified** | Split showcase 3D desktop + ambient pada `/login`; form, CSRF refresh, dan redirect per peran aktif (`authService`). |
| Dashboard Operasional | `/dashboard` | **Implemented & Enhanced** | Filter periode, Akses Cepat RBAC (`Kasir POS`, `Konsinyasi`, `Scan Nota`), `KpiCard`, grafik donat `CompositionDonutChart`, `StackedProportionBar` stok, dan `InteractiveBarChart` bertab (`Pembayaran`/`Transaksi`/`Pengeluaran`) dari `dashboardService.getOverview` + `getExpirySummary`. |
| Tren Harian / Perbandingan Periode Sebelumnya | `/dashboard` | **Enhancement Candidate (Backend Gap)** | Backend `dashboard.py` hanya menyediakan agregasi periode aktif (`/overview`, `/inventory-summary`, `/expiry-summary`, `/consignment-summary`, `/payment-summary`) tanpa endpoint time-series harian atau delta periode lalu. Sengaja **tidak** disimulasikan di frontend. |
| Point of Sale (Voice AI + Manual) & Dynamic QRIS | `/pos` | **Implemented & Enhanced** | Waveform CSS saat merekam, toggle **Ubah Transkripsi** sebelum masuk keranjang, fallback `ErrorState` katalog produk, strip pemisahan **3 status eksplisit** (`Transaksi` / `Pembayaran` / `Stok FEFO`), serta hitung mundur masa berlaku QRIS (`qris_expires_at`). |
| Vision OCR Scan Nota & Verifikasi | `/ocr` | **Implemented & Enhanced** | Kamera `capture="environment"`, posting buku pengeluaran (`createExpenseFromOcr`), indikator keyakinan bacaan OCR berbasis skor non-null backend, plus **wiring baru** ke 3 endpoint backend yang sebelumnya belum terhubung: `GET /ocr/documents/{id}/raw`, `GET /ocr/documents/{id}/history`, dan `POST /ocr/documents/{id}/duplicates/{match_id}/review`. |
| Inventori Batch FEFO & Mutasi Stok | `/inventory` | **Implemented & Enhanced** | Tabel batch FEFO, simulator dry-run FEFO, penyesuaian stok beraudit (`ConfirmationDialog`), plus **Drawer Detail Batch** baru (`GET /inventory/batches/{batch_id}`) berisi `StackedProportionBar` kapasitas & riwayat mutasi per batch. |
| Laporan Keuangan, Cashbook & Settlement | `/reports` | **Implemented & Enhanced** | Penyusunan laporan, ekspor CSV/PDF, buku pengeluaran, settlement pemasok, plus grafik komposisi laporan (`InteractiveBarChart` dari angka resmi backend), grafik perbandingan multi-laporan tersimpan (`>= 2` laporan), dan `ConfirmationDialog` pengajuan persetujuan. |
| Portal Transparansi Pemasok | `/supplier-portal` | **Implemented & Enhanced** | Terisolasi hanya untuk data pemasok terkait (`supplierService`, `dashboardService.getConsignmentSummary`, `consignmentService`, `financialService`), diperkaya hero ambient & kartu tonal interaktif. |
| Pusat Notifikasi | Drawer Global | **Implemented & Enhanced** | Filter pill interaktif, indikator belum dibaca, elevasi hover, aksi baca & penyelesaian beraudit (`notificationService`). |
| Produk, Konsinyasi, Pemasok, Pengaturan, Platform | `/products`, `/consignment`, `/suppliers`, `/settings`, `/platform` | **Implemented & Inherited UI Upgrade** | Terhubung ke backend masing-masing dan otomatis mewarisi seluruh peningkatan primitif Material You (border, hover, radius, shimmer skeleton, overlay motion, pagination). |

---

## 5. Ketergantungan API Baru yang Dihubungkan di Phase 17

Semua endpoint di bawah **sudah tersedia di backend** (tidak ada perubahan skema DB atau backend):

1. `GET /api/v1/ocr/documents/{id}/raw` → `ocrService.getRawExtraction`
2. `GET /api/v1/ocr/documents/{id}/history` → `ocrService.getProcessingHistory`
3. `POST /api/v1/ocr/documents/{id}/duplicates/{match_id}/review` → `ocrService.reviewDuplicateMatch`
4. `GET /api/v1/inventory/batches/{batch_id}` → `inventoryService.getBatch` (sebelumnya sudah ada di service, kini terhubung ke `Drawer` UI `InventoryFeature`)

---

## 6. Hasil Pengujian & Build

Seluruh pengujian dijalankan tanpa memicu inferensi AI sungguhan:

| Pemeriksaan | Perintah | Hasil |
| --- | --- | --- |
| TypeScript | `cd frontend && npm run typecheck` | **Lulus (0 error)** |
| ESLint | `cd frontend && npm run lint` | **Lulus (0 error, 0 warning)** |
| Unit Tests | `cd frontend && npm test` | **Lulus — 8/8 test files, 37/37 tests (`10.41s`)** |
| Production Build | `cd frontend && npm run build` | **Lulus — 17/17 routes (`9.6s`), Shared First Load JS `103 kB`** |

**Cakupan test baru (`frontend/tests/unit/phase17-experience.test.tsx` — 6 tests):**
- Semantik aksesibilitas `KpiCard`, `IconButton`, `Tabs`, `Toggle`
- Atribut non-blocking `aria-hidden="true"` pada `AmbientBackground` & `IsometricCommerce3D`
- Rendering jujur `CompositionDonutChart`, `InteractiveBarChart`, `StackedProportionBar` (kondisi kosong & terisi + interaksi hover)
- Akses cepat RBAC & perpindahan tab analitik di `DashboardFeature`
- Pembukaan Drawer Detail Batch & pemanggilan `inventoryService.getBatch` di `InventoryFeature`
- Indikator keyakinan non-null, tinjauan duplikat (`reviewDuplicateMatch`), serta modal `Teks Mentah & Riwayat` (`getRawExtraction` + `getProcessingHistory`) di `OcrFeature`

---

## 7. Keterbatasan yang Diketahui

1. **Belum ada endpoint tren harian (time-series) di backend** untuk dashboard — grafik tren garis harian & delta persentase periode sebelumnya belum dapat ditampilkan tanpa menambah endpoint backend baru.
2. **Eksekusi visual browser live pada port lokal** tidak dijalankan otomatis pada akhir sesi ini karena server lokal dikelola langsung oleh pengguna dan verifikasi kode telah divalidasi lewat `tsc`, `eslint`, `vitest` (37 tests), dan `next build` (17/17 halaman).
3. **Inferensi Voice AI & Vision OCR** tetap manual dan dikawal oleh `AI_INFERENCE_ENABLED=false` secara default (tidak pernah jalan otomatis).
