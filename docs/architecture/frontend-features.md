# Kulakan Phase 14 — Frontend Feature Implementation & Material You Architecture

This document records the complete implementation of **Phase 14 — Frontend Feature Implementation** for **Kulakan** (`frontend/`), connecting all operational modules to the Phase 1–12 FastAPI backend while adopting the **Material You (M3)** visual system grounded in **Primary Blue (`#305a9c`)** and **Secondary Warm Yellow (`#ffc95f`)** alongside the operational clarity guidelines in [`../DESIGN.md`](../DESIGN.md) and [`../PRODUCT REQUIREMENT DOCUMENT.pdf`](../PRODUCT%20REQUIREMENT%20DOCUMENT.pdf).

---

## 1. Frontend Feature Architecture & Material You Visual System

- **Theme & Color Seed:**
  - **Primary Blue (`#305a9c`):** Active navigation pills, primary action buttons, Hero Dashboard KPI surface, focus outlines, and tonal blue containers (`#E8EFFA`).
  - **Secondary Yellow (`#ffc95f`):** Warm accent highlights, secondary buttons/badges, tonal yellow containers (`#FFF6DF`, high-contrast `#2E2000` ink), and the signature **`DateTapeLabel` (`Label Tanggal`)** batch expiry marker (`#FFF1C7`) inspired by `docs/DESIGN.md` §6.
  - **Surface Hierarchy:** Light neutral canvas (`#F4F6FA`), elevated white cards (`rounded-3xl`, `24px`), pill controls (`rounded-full`), floating rounded desktop sidebar rail, and zero decorative AI-slop gradients/glows.
- **Strict Frontend/Backend Separation:** All business math (pricing, FEFO allocation, Midtrans QRIS verification, OCR extraction/duplicate scoring, consignment profit-sharing, financial profit estimates, RBAC & tenancy enforcement) stays exclusively in FastAPI (`backend/`).

---

## 2. Operational Dashboard (`FR-034`) & Notification Center (`FR-035`, `FR-036`)

- **Route & Module:** `/dashboard` → `src/features/dashboard/DashboardFeature.tsx` + `src/features/notifications/NotificationDrawer.tsx`.
- **Capabilities:**
  - Period filter pills (`Hari Ini`, `Kemarin`, `7 Hari`, `Bulan Ini`, `Kustom` date range) driving store-timezone backend aggregation (`GET /api/v1/dashboard/overview`).
  - Displays all **8 FR-034 core metrics**: net realized sales (`Omzet Terealisasi`), transaction counts by status, payment status & QRIS/cash totals, available sellable stock & active reservations, near-expiry & expired batch metrics, consignment units/sales, operating expenses, and estimated supplier entitlement + `operational_disclaimer` and `data_quality_warnings`.
  - Urgent **"Pakai Dulu & Batch Mendesak (FEFO)"** list (`GET /api/v1/dashboard/expiry-summary`) rendered with `DateTapeLabel` (`SEL 08/12 · 2 hari lagi`).
  - **Notification Center Drawer:** Category & unread filter pills (`Semua`, `Belum Dibaca`, `Kedaluwarsa`, `Stok Kritis`, `Rekonsiliasi`), action links, **Mark as Read** (`PATCH /read` — strictly separate from resolution), **Mark All Read** (`PATCH /read-all`), manual resolution with mandatory audit reason (`PATCH /resolve`), and on-demand alert evaluation (`POST /evaluate`).

---

## 3. Product Catalog & Alias Management (`FR-003`, `FR-004`)

- **Route & Module:** `/products` → `src/features/products/ProductsFeature.tsx`.
- **Capabilities:** Paginated catalog with search, status filter, sorting, and live sellable stock badges (when `inventory:read` is granted); Create/Edit modal with `ConfirmationDialog` on edits and deactivation; Product Alias Drawer (`GET/POST /products/{id}/aliases`, `POST /deactivate`) preserving ambiguity warnings without silently merging distinct products.

---

## 4. Inventory & FEFO Management (`FR-024`–`FR-027`)

- **Route & Module:** `/inventory` → `src/features/inventory/InventoryFeature.tsx`.
- **Capabilities:**
  - Tonal KPI strip (`Layak Jual`, `Stok Konsinyasi`, `Perlu Cek Label`, `Lewat Kedaluwarsa`).
  - **Daftar Batch (FEFO):** Filter by product, ownership (`store_owned` / `consignment`), and status; displays `DateTapeLabel` (never fabricates null expiry dates), `Cek Tanggal` inspection modal (`POST /inventory/batches/{id}/inspect-expiry`), and store-owned batch receiving (`POST /inventory/batches`).
  - **Mendekati & Lewat Tanggal:** Side-by-side expired vs near-expiry lists (`GET /inventory/expiry/expired`, `/near`).
  - **Riwayat Mutasi:** Append-only stock ledger (`GET /inventory/movements`).
  - **Penyesuaian Stok Beraudit:** Modal + `ConfirmationDialog` sending `POST /inventory/adjustments` (`damaged`, `supplier_return`, `customer_return`, `expired`, `physical_correction`) with mandatory audit description and idempotency key.
  - **Cek Alokasi FEFO:** Read-only simulator (`POST /inventory/fefo/plan`) visualizing backend batch priority order without mutating stock.

---

## 5. Supplier, Supplier QR, Consignment & Supplier Portal (`FR-013`–`FR-018`)

- **Suppliers (`/suppliers` → `src/features/suppliers/SuppliersFeature.tsx`):** Supplier CRUD, active product mapping drawer (`GET/POST /suppliers/{id}/products`), Owner-only portal account provisioning (`POST /suppliers/{id}/account`), and **Supplier QR Identity Modal** (`GET/POST /qr/generate`, PNG preview & download, Owner-only `POST /qr/revoke`) explicitly labelled as **Identitas Pemasok (Bukan QRIS Pembayaran)**.
- **Consignment (`/consignment` → `src/features/consignment/ConsignmentFeature.tsx`):**
  - Quick QR Identification Bar supporting live browser camera scanning (`BarcodeDetector`) + manual/USB scanner input (`POST /suppliers/qr/scan`), rejecting payment QRIS payloads cleanly via `ScenarioAlert("invalid_supplier_qr")`.
  - Multi-item consignment receiving draft modal linked to active `ConsignmentAgreement`, confirmation dialog (`POST /confirm` posting batches atomically), digital handover receipt drawer, and Agreement creation + Owner-only approval (`POST /consignment/agreements/{id}/approve`).
- **Supplier Sales Transparency Portal (`/supplier-portal` → `src/features/suppliers/SupplierPortalFeature.tsx`):** Strictly isolated `supplier` view consuming `GET /suppliers/me`, `GET /dashboard/consignment-summary` (`scope="supplier_own"`), own confirmed `consignment/receipts`, and approved `financial/settlements`—never exposing store commissions or other suppliers.

---

## 6. Voice-Based POS & Dynamic QRIS Payment (`FR-005`–`FR-012`)

- **Route & Module:** `/pos` → `src/features/pos/PosFeature.tsx`.
- **Voice Input (`FR-005`–`FR-007`):** Browser `MediaRecorder` microphone capture with live duration indicator + audio file upload fallback (`POST /api/v1/voice/process`), microphone permission guidance (`ScenarioAlert("microphone_denied")`), verbatim transcript preview, explicit ambiguity selection dropdowns (`MATCHED`/`AMBIGUOUS`/`NOT_FOUND`), and editable quantity confirmation before cart insertion (`POST /pos/carts/from-voice`).
- **Cart & Checkout (`FR-008`, `FR-009`):** Manual catalog fallback with official backend prices, quantity adjustments (`PATCH/DELETE /pos/carts/{id}/items/{item_id}`), FEFO validation (`POST /prepare-checkout`), and `ConfirmationDialog` before `POST /confirm` (idempotent).
- **Dynamic QRIS (`FR-010`–`FR-012`):** `POST /api/v1/payments/qris` renders QR image (`qr_code_url` or client-rendered `qrcode` data URL from `qr_string`), displays exact backend amount, expiration time, `ScenarioAlert("payment_unconfirmed")` while pending, `Periksa Status` (`POST /status/check`), `Rekonsiliasi` (`POST /reconcile`), `Batalkan` (`POST /cancel`), and official digital receipt modal (`GET /pos/sales/{id}/receipt/final`) **strictly after backend verifies `status === "paid"`**. Recent sales panel enables resuming pending QRIS checks without duplicate orders.

---

## 7. Vision OCR Document Processing (`FR-019`–`FR-023`)

- **Route & Module:** `/ocr` → `src/features/ocr/OcrFeature.tsx`.
- **Capabilities:** Camera capture + file upload (JPEG/PNG/WEBP, 10 MB guard) -> `POST /api/v1/ocr/documents` & `POST /process`; **Side-by-Side Periksa Nota Workspace** (`docs/DESIGN.md` §7.2) displaying authenticated original receipt photo (`GET /ocr/documents/{id}/file` via Bearer blob) beside editable structured fields, highlighting low-confidence/ambiguous items with `"Cek"` badges, arithmetic mismatch alerts, duplicate document warnings (`FR-023`), `Simpan Koreksi` (`PATCH /fields`), and explicit human `Setujui Hasil Verifikasi` (`POST /approve` with optional downstream posting) or `Tolak Nota` (`POST /reject`).

---

## 8. Financial Reporting, Expenses, Settlements, Settings & Platform (`FR-028`–`FR-033`, `FR-037`)

- **Financial Reporting (`/reports` → `src/features/reports/ReportsFeature.tsx`):** Prepare `daily`/`weekly`/`monthly`/`custom` reports (`POST /financial/reports`), inspect revenue/COGS/gross profit/expenses/supplier entitlement/estimated net profit + mandatory operational management disclaimer, submit for approval (`POST /submit`), Owner-only approval (`POST /approve`), CSV & PDF downloads (`GET /export?format=csv|pdf` via `apiClient.getBlob`), operational expenses CRUD + audited void (`GET/POST /financial/expenses`, `POST /void`), and supplier settlement tracking (`GET /financial/settlements`, Owner `POST /settle`).
- **Store Settings & Audit (`/settings` → `src/features/settings/SettingsFeature.tsx`):** Notification threshold & preference management (`GET/PUT /settings/notification`), Owner-only store staff management (`GET/POST /users`, `POST /deactivate`), and immutable read-only `FR-037` Activity Audit Trail (`GET /audit-logs`).
- **Platform Admin (`/platform` → `src/features/platform/PlatformFeature.tsx`):** Backend readiness status (`GET /health/ready`) and platform account visibility (`GET /users`) strictly isolated from private tenant store operations.

---

## 9. Complete Backend API Integration Mapping

All 11 operational routes consume real FastAPI v1 endpoints across 10 typed services in `src/services/`:
`authService`, `userService`, `dashboardService`, `notificationService`, `productService`, `inventoryService`, `supplierService`, `consignmentService`, `voiceService`, `posService`, `paymentService`, `ocrService`, `financialService`.

---

## 10. RBAC & Business Rule Compliance

- **5-Role Enforcement:** `store_owner`, `store_admin`, `cashier`, `supplier`, and `system_admin` each receive strictly permission-filtered menus, landing routes, action buttons (e.g., `Setujui Laporan`, `Cabut QR`, `Staf Toko` hidden from non-owners), and `AccessDeniedState` guards backed by FastAPI RBAC & tenant isolation.
- **Integrity Invariants Preserved:** No client-side price calculation from AI, no manual "mark QRIS paid", no direct stock mutation without audit trail, no fabricated expiry dates or consignment sharing percentages, no auto-approval of OCR or financial reports, and no tokens stored in `localStorage`/`sessionStorage`.

---

## 11. Testing, Build & Responsive Validation Summary

- **Vitest Unit & Component Suite (`npm test`):** **5 files passed, 24 tests passed, 0 failed** (`6.26s`).
- **TypeScript (`npm run typecheck`):** **0 errors**.
- **ESLint (`npm run lint`):** **0 errors, 0 warnings**.
- **Production Build (`npm run build`):** **17/17 routes** built cleanly in `4.2s` (Shared First Load JS `103 kB`; feature routes `126–144 kB`).
- **Live Browser QA (`http://localhost:3000` <-> live FastAPI `http://localhost:8000/api/v1`):**
  - Verified `/dashboard`, `/products`, `/inventory`, `/suppliers` (live QR generation), `/consignment`, `/ocr`, `/reports` (live report creation), `/settings` (thresholds + immutable audit log), `/pos` (live cart + checkout + graceful gateway `503` handling), `/supplier-portal`, `/platform`, and clean logout across 4 live roles with **0 console errors**.
  - Verified **0 horizontal overflow (`hasOverflow === false`)** on both `/dashboard` and `/pos` across all 6 viewports (`320px`, `375px`, `768px`, `1024px`, `1280px`, `1440px`).

---

## 12. Known Limitations & Phase 15 Readiness

- **Payment Gateway Configuration Requirement:** Live Midtrans Dynamic QRIS generation requires valid sandbox/production `MIDTRANS_SERVER_KEY` (or mock payment provider setting) on the FastAPI backend; without it, `POST /api/v1/payments/qris` returns `503 Service Unavailable`, which the POS UI handles gracefully without dropping or duplicating the confirmed order.
- **Cash Finalization Endpoint:** Backend Phase 8–9 currently exposes Dynamic QRIS payment finalization via Midtrans webhooks/reconciliation without a dedicated HTTP cash-settlement endpoint; cash sales finalization should be evaluated in Phase 15 if needed.
- **External AI Providers:** Live Whisper ASR and PaddleOCR/Tesseract require configured backend provider URLs/credentials; the frontend cleanly falls back to manual POS catalog input and manual OCR field correction whenever an AI provider is unavailable.
