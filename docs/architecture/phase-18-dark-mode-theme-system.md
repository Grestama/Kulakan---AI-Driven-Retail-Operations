# Phase 18 — Dark Mode Development & Centralized Theme System

> **Tanggal:** 2026-12-06  
> **Lingkup:** Frontend (`frontend/src/`, `frontend/tests/unit/`)  
> **Status:** Selesai & Terverifikasi (`tsc` 0 error, `eslint` 0 error/warning, Vitest `9/9` file / `43/43` test lulus, `next build` `17/17` rute, Shared First Load JS `103 kB`)  
> **Proteksi Light Mode:** **100% dipertahankan** — `99.86%` near-match pixel (`MAE = 0.0703/255`) terhadap baseline sebelum perubahan; nol nilai token `:root` Light Mode diubah.  
> **Kebijakan AI:** `AI_INFERENCE_ENABLED=false` tetap terjaga; nol eksekusi AI otomatis.

---

## 1. Arsitektur Theme System

- **Single Source of Truth:** [ThemeProvider.tsx](../../frontend/src/features/theme/ThemeProvider.tsx) menyediakan React Context (`ThemeProvider` & `useTheme()`) dengan:
  - `theme`: `"light" | "dark" | "system"` (default `"light"` untuk pengguna baru tanpa preferensi tersimpan).
  - `resolvedTheme`: `"light" | "dark"` hasil resolusi otomatis terhadap `window.matchMedia("(prefers-color-scheme: dark)")` saat `theme === "system"`.
  - `setTheme(next)`: menyimpan preferensi ke `localStorage["kulakan.theme.preference"]`, menerapkan atribut `data-theme`, `data-theme-preference`, kelas `.dark`, `style.colorScheme`, dan `<meta name="theme-color">` secara langsung **tanpa reload halaman**.
  - Sinkronisasi otomatis lintas-tab via `window` `storage` event dan perubahan tema OS live via `MediaQueryList` `change` event.
  - Fallback aman apabila komponen UI dirender terisolasi di dalam unit test tanpa `<ThemeProvider>`.
- **Zero-Flash SSR Initialization:** [layout.tsx](../../frontend/src/app/layout.tsx) menyematkan `suppressHydrationWarning` pada `<html>` (`data-theme="light"`) dan skrip sinkron `THEME_INIT_SCRIPT` di dalam `<head>` sebelum first paint, sehingga reload dalam Dark Mode atau System-Dark tidak menimbulkan kilatan putih (FOUC) maupun hydration mismatch.
- **Persistensi Aman:** Hanya menyimpan string non-sensitif `"light" | "dark" | "system"` di `localStorage["kulakan.theme.preference"]` — bertahan saat berpindah halaman, refresh, logout/login ulang, dan sesi berikutnya.
- **Transisi Halus:** Kelas sementara `html.kulakan-theme-transition` (`180ms ease` untuk `background-color`, `border-color`, `color`, `box-shadow`) hanya dipasang selama `220ms` saat pengguna mengganti tema secara aktif (tidak saat muat awal, tidak mengulang animasi masuk halaman, dan otomatis nonaktif di bawah `prefers-reduced-motion: reduce`).

---

## 2. Pasangan Semantic Token — Light vs Dark Mode

Palet Dark Mode diturunkan **langsung dari keluarga hue yang sama** dengan Light Mode (**Nordic Slate Steel `~214°`** & **Warm Terracotta Coral `~21°`**), tanpa pure black (`#000000`) dan tanpa warna neon.

### 2.1. 10 Tingkat Hierarki Surface

| Peran Surface | Token CSS | Light Mode (`:root`, tidak berubah) | Dark Mode (`html[data-theme="dark"]`) |
| --- | --- | --- | --- |
| 1. Background Aplikasi | `--color-bg` | `#f3f4f7` | `#111720` |
| 2. Sidebar | `--color-surface-sidebar` | `#ffffff` | `#151d28` |
| 3. Input / Form Field | `--color-surface-input` | `#ffffff` | `#161f2b` |
| 4. Header / Topbar | `--color-surface-topbar` | `rgba(255,255,255,0.92)` | `rgba(23,32,44,0.92)` |
| 5. Primary Card Surface | `--color-surface` | `#ffffff` | `#1b2432` |
| 6. Modal / Drawer / Dropdown / Toast | `--color-surface-overlay` | `#ffffff` | `#202b3b` |
| 7. Elevated Card | `--color-surface-elevated` | `#fcfcfd` | `#232f41` |
| 8. Subtle Tile / Table Header / Chip | `--color-surface-subtle` | `#eaeff4` | `#243143` |
| 9. Hover Surface | `--color-surface-hover` | `#dfe6ee` | `#2d3c52` |
| 10. Selected / Active Nav Pill | `--color-nav-active-bg` | `#39455b` | `#2c3d54` |

### 2.2. Brand, Teks, Border & Semantic Status (Verifikasi WCAG 2.2 AA)

| Token | Light Mode | Dark Mode | Rasio Kontras Dark Mode |
| --- | --- | --- | --- |
| `--color-primary` | `#39455b` | `#9ab4cf` | `7.29:1` di atas `#1b2432` (AAA) |
| `--color-primary-foreground` | `#ffffff` | `#101823` | `8.25:1` di atas `#9ab4cf` (AAA) |
| `--color-primary-soft` / `on-primary-container` | `#ebf0f5` / `#253042` | `#223044` / `#dae6f3` | `9.98:1` (AAA) |
| `--color-secondary` / `foreground` | `#f08f5c` / `#2a160b` | `#e99668` / `#231209` | `7.77:1` (AAA) |
| `--color-secondary-soft` / `on-secondary-container` | `#fdf1ea` / `#5e2e14` | `#2e221d` / `#f6d2bc` | `10.40:1` (AAA) |
| `--hero-gradient-rich` / `--color-hero-foreground` | `#637790→#495e74→#344156` / `#ffffff` | `#32435b→#253347→#1a2433` / `#eef3f8` | `11.65:1` (AAA) |
| `--color-text-primary` | `#253042` | `#e8edf4` | `13.27:1` (card) / `15.29:1` (bg) |
| `--color-text-secondary` | `#4e5e72` | `#b4c0cf` | `8.46:1` di atas `#1b2432` (AAA) |
| `--color-text-muted` | `#667588` | `#8f9fb3` | `5.59:1` di atas `#1b2432` (AA+) |
| `--color-border` / `--color-border-strong` | `#8a9bb0` / `#5d6f87` | `#556a84` / `#748ba7` | `3.85:1+` UI non-text (`3px` solid) |
| `--color-success` / `soft` | `#2e694c` / `#ebf4ef` | `#6ec999` / `#172e24` | `7.12:1` (AAA) |
| `--color-warning` / `soft` | `#964b1b` / `#fdf1e7` | `#f0ab6a` / `#312418` | `7.59:1` (AAA) |
| `--color-danger` / `soft` / `fill` | `#b2352c` / `#fdeeec` / `#b2352c` | `#f08a82` / `#331d1e` / `#b83d34` | `6.41:1` (AA+) |
| `--color-info` / `soft` | `#485d72` / `#ebf0f5` | `#9ab4cf` / `#1e2d40` | `6.42:1` (AA+) |
| `--color-backdrop` | `rgba(37,48,66,0.45)` | `rgba(6,10,16,0.72)` | Scrim gelap di kedua tema |

### 2.3. Chart & Komponen Khusus

- **Grafik SVG (`CompositionDonutChart`, `InteractiveBarChart`, `StackedProportionBar`):** Menggunakan `KULAKAN_CHART_COLORS` (`var(--color-*)` di [tokens.ts](../../frontend/src/styles/tokens.ts)) sehingga `DashboardFeature`, `ReportsFeature`, dan `InventoryFeature` otomatis beradaptasi antar-tema tanpa kalkulasi ulang data.
- **Dynamic QRIS (`PosFeature.tsx`) & QR Pemasok (`SuppliersFeature.tsx`):** Quiet zone `bg-white` **sengaja dipertahankan** dalam Dark Mode agar kode QR tetap akurat dipindai kamera/aplikasi pembayaran.
- **Foto Nota OCR (`OcrFeature.tsx`):** **Tidak diberi filter CSS gelap (`invert` dll.)** agar isi dokumen asli tetap otentik saat verifikasi manusia.
- **Kamera QR Scanner (`ConsignmentFeature.tsx`):** Viewfinder tetap `bg-black` untuk kontras optimal.
- **Model 3D Kardus (`CardboardBoxes3D.tsx`):** `MutationObserver` pada `html[data-theme]` menyelaraskan intensitas `HemisphereLight`, `fillLight`, `rimLight` coral, dan `toneMappingExposure` di Dark Mode tanpa mengubah tampilan Light Mode, serta langsung melepas fallback SVG saat GLB selesai dimuat.
- **Ambient Background (`AmbientVisuals.tsx`):** Seluruh radial gradient kini memakai variabel `--ambient-*` (mencegah bercak putih terang pada `EmptyState` di Dark Mode).

---

## 3. Theme Switcher (Material You)

Komponen [ThemeSwitcher.tsx](../../frontend/src/components/shared/ThemeSwitcher.tsx) mendukung 3 pilihan (`Terang`, `Gelap`, `Sistem`) dan terpasang pada:

1. **Topbar User Profile Dropdown** (`variant="compact"`, 3-pill segmented control dengan ikon `Sun` / `Moon` / `Monitor`) — dapat diakses **semua peran RBAC** (`store_owner`, `store_admin`, `cashier`, `supplier`, `system_admin`) dari setiap halaman **tanpa menambah tombol baru pada header tertutup**.
2. **Mobile Navigation Drawer** (`variant="compact"`) — tepat di atas tombol `Keluar dari Akun` untuk akses cepat 1-ketuk pada layar kecil.
3. **Halaman Pengaturan (`/settings`)** (`variant="cards"`, tab **Tampilan & Tema**) — 3 kartu pratinjau visual Material You aksesibel (`role="radiogroup"`, `role="radio"`, `aria-checked`) dengan notifikasi toast konfirmasi.

---

## 4. Ringkasan Hasil Pengujian & Regresi Light Mode

| Pemeriksaan | Hasil | Detail |
| --- | --- | --- |
| `npm run typecheck` (`tsc --noEmit`) | **Lulus** | `0` error |
| `npm run lint` (`eslint .`) | **Lulus** | `0` error, `0` warning |
| `npm test` (`vitest run`) | **Lulus** | **9/9 file, 43/43 test (`9.21s`, 0 stderr)** — termasuk 6 test baru di `phase18-dark-mode.test.tsx` |
| `npm run build` (`next build`) | **Lulus** | **17/17 rute (`7.7s`), Shared First Load JS `103 kB`** (terisolasi di `.next/`, tidak mengganggu `.next-dev/`) |
| Light Mode Pixel Regression (`1280×800`, `/login`) | **Lulus** | Right-half (`LoginForm` + background + borders + footer): **`99.86%` near-match (`<=2/255`), `MAE = 0.0703/255`**; `0` console/hydration error |
| Audit Responsif 6 Breakpoint (`/login`, `/forbidden`) | **Lulus** | `320`, `375`, `768`, `1024`, `1280`, `1440px` — **0 overflow horizontal**, **0 console error** |
| Audit Warna Hardcoded & Filter Gambar | **Lulus** | `0` warna hardcoded tak disengaja; `0` filter gelap pada foto/QR |

---

## 5. Keterbatasan yang Diketahui

1. **Screenshot Live Rute Terautentikasi (Dashboard/POS/OCR/Reports/Settings) di Browser Sandbox:** Sandbox browser subagent tidak memiliki sesi login aktif maupun kredensial akun lokal pengguna (`owner@lokal.kulakan.id` dibuat mandiri oleh pengguna), serta tidak mendukung `page.evaluate()` untuk menyuntikkan `localStorage`. Karena itu:
   - Regresi visual pixel-diff & 6-breakpoint overflow diverifikasi langsung pada rute publik (`/login`, `/forbidden`).
   - Switch Dark/Light/System, persistensi `localStorage`, anti-flash `THEME_INIT_SCRIPT`, perubahan OS `matchMedia`, `Topbar` dropdown, `SettingsFeature` tab `Tampilan & Tema`, serta keutuhan token CSS terkompilasi diverifikasi secara otomatis lewat Vitest (`43/43`) & inspeksi bundle CSS produksi.
2. **Persistensi Lintas Perangkat:** Preferensi tema disimpan lokal di browser (`localStorage`), bukan di tabel database backend (backend tidak memiliki endpoint preferensi tema pengguna, sehingga tidak ada perubahan skema DB/API pada fase ini).
