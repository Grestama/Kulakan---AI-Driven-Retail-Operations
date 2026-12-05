# Kulakan Phase 13 — Frontend Foundation & Design System Architecture

This document specifies the implemented frontend foundation for **Kulakan** (`frontend/`), built in **Phase 13** on top of the Phase 1–12 FastAPI backend and governed by [`../PRODUCT REQUIREMENT DOCUMENT.pdf`](../PRODUCT%20REQUIREMENT%20DOCUMENT.pdf) (Sections 7, 10.1, 13, 14, and 18; `FR-001` & `FR-002`).

---

## 1. Frontend Architecture

- **Framework & Runtime:** Next.js 15 (`15.5.29`, App Router) + React 19 + TypeScript 5 (`strict: true`).
- **Styling & Icons:** Tailwind CSS v4 (`@tailwindcss/postcss`) backed by centralized CSS custom properties (`src/styles/tokens.css` + typed mirror `src/styles/tokens.ts`) and `lucide-react` icons.
- **Strict Frontend/Backend Separation:** All business rules (pricing, FEFO allocation, Midtrans QRIS verification, Vision OCR parsing, consignment profit-sharing, financial reporting, RBAC enforcement, and multi-tenant isolation) remain exclusively in `backend/` (Python + FastAPI + Supabase PostgreSQL). The frontend is a thin, typed, responsive presentation and interaction layer.
- **Server-First Composition:** `src/app/layout.tsx` and static route shells stay Server Components with `next/font/google` font optimization; `"use client"` boundaries are isolated to interactive providers, forms, overlays, and navigation shells.

---

## 2. Frontend Project Structure

```text
frontend/
├── public/                          # Static assets (assets/, icons/, images/)
├── src/
│   ├── app/
│   │   ├── (auth)/
│   │   │   ├── layout.tsx           # Minimal centered authentication layout
│   │   │   └── login/page.tsx       # Real backend login screen
│   │   ├── (dashboard)/
│   │   │   ├── layout.tsx           # Protected responsive AppShell wrapper
│   │   │   ├── dashboard/page.tsx   # FR-034 operational overview shell
│   │   │   ├── pos/page.tsx         # FR-005..012 POS & QRIS shell
│   │   │   ├── products/page.tsx    # FR-003..004 product catalog shell
│   │   │   ├── inventory/page.tsx   # FR-024..027 batch & FEFO shell
│   │   │   ├── consignment/page.tsx # FR-016..018 consignment receiving shell
│   │   │   ├── suppliers/page.tsx   # FR-013..015 supplier & QR shell
│   │   │   ├── ocr/page.tsx         # FR-019..023 vision OCR shell
│   │   │   ├── reports/page.tsx     # FR-028..033 financial reporting shell
│   │   │   └── settings/page.tsx    # FR-002/035/037 store settings shell
│   │   ├── supplier-portal/         # Dedicated isolated Supplier portal
│   │   ├── platform/                # Dedicated System Administrator portal
│   │   ├── forbidden/page.tsx       # 403 Access Denied screen
│   │   ├── error.tsx                # Global error boundary
│   │   ├── loading.tsx              # Global loading screen
│   │   ├── not-found.tsx            # 404 Not Found screen
│   │   ├── globals.css              # Tailwind v4 + token import + a11y rules
│   │   ├── layout.tsx               # Root layout (Plus Jakarta Sans, JetBrains Mono)
│   │   └── page.tsx                 # Role-aware session entry redirect
│   ├── components/
│   │   ├── ui/                      # Button, Input, PasswordInput, FormControls, DisplayPrimitives, LayoutPrimitives, DropdownMenu, DataDisplay
│   │   ├── feedback/                # Alert, ScenarioAlert, Modal, ConfirmationDialog, Drawer, ToastProvider, StateViews
│   │   ├── shared/                  # BrandLogo, CurrencyDisplay, Stock/Payment/Expiry/Role badges, NotificationIndicator
│   │   ├── navigation/              # NavIcon, NavigationItemLink
│   │   ├── layout/                  # AppShell, Sidebar, Topbar, MobileNavigation, ModuleFoundationView
│   │   └── providers/               # AppProviders (ToastProvider + AuthProvider)
│   ├── features/
│   │   ├── auth/                    # AuthProvider, RouteGuard, LoginForm
│   │   ├── notifications/           # NotificationDrawer (live Phase 12 integration)
│   │   └── {dashboard,pos,products,inventory,suppliers,consignment,payments,ocr,expenses,reports}/
│   ├── hooks/                       # useAsyncQuery standardized data hook
│   ├── lib/
│   │   ├── api/                     # client.ts (fetch/timeout/401 refresh), error-normalizer.ts
│   │   ├── auth/                    # session-store.ts (in-memory JWT + CSRF cookie reader)
│   │   ├── config/                  # env.ts (strict NEXT_PUBLIC_* parser)
│   │   ├── permissions/             # rbac.ts (roles, 30 permissions, nav & route matrix)
│   │   └── utils/                   # cn.ts, format.ts (IDR, numbers, Indonesian dates)
│   ├── services/                    # auth.service.ts, user.service.ts, dashboard.service.ts, notification.service.ts
│   ├── styles/                      # tokens.css, tokens.ts
│   └── types/                       # auth.ts, api.ts, dashboard.ts, notification.ts
├── tests/
│   ├── setup.ts                     # Testing Library + jsdom setup
│   └── unit/                        # rbac, api-client, auth-and-shell, design-system tests
├── .env.example
├── eslint.config.mjs
├── next.config.ts
├── postcss.config.mjs
├── tsconfig.json
├── vitest.config.ts
└── README.md
```

---

## 3. Design System Documentation

### Visual Direction
Calm, warm, modern Indonesian UMKM retail administration—avoiding cluttered templates, heavy gradients, or decorative noise—so store owners, cashiers, admins, and suppliers with diverse digital literacy levels can operate quickly and confidently.

### Color Tokens (`src/styles/tokens.css` & `src/styles/tokens.ts`)
| Token | Hex | Role |
| :--- | :--- | :--- |
| `--color-primary` / hover / soft | `#0F6B5E` / `#0B564B` / `#EAF6F3` | Primary brand actions & active nav (`>= 5.8:1` white contrast) |
| `--color-secondary` / hover / soft | `#C2672D` / `#A55422` / `#FDF3EC` | Warm UMKM terracotta accent |
| `--color-bg` / `--color-surface` | `#F6F8F7` / `#FFFFFF` | Alabaster canvas & crisp white elevated cards |
| `--color-surface-subtle` / `--color-border` | `#F0F3F2` / `#DBE2DF` | Subtle containers, table headers, hairline dividers |
| `--color-text-primary` / `secondary` / `muted` | `#14211F` / `#465754` / `#647571` | High-legibility ink hierarchy |
| `--color-success` / soft | `#157347` / `#E8F7EF` | Paid transactions, safe stock, approved reports |
| `--color-warning` / soft | `#9A5B00` / `#FEF5E4` | Near-expiry, low stock, verification needed |
| `--color-danger` / soft | `#B91C1C` / `#FEECEC` | Expired stock, out-of-stock, failures, critical errors |
| `--color-info` / soft | `#1D5FA7` / `#EAF3FC` | Pending QRIS, operational info |
| `--color-neutral` / soft | `#475552` / `#EEF2F1` | Draft, unconfigured threshold, neutral state |

### Typography & Layout Tokens
- **Primary Sans:** `Plus Jakarta Sans` (weights `400`, `500`, `600`, `700`).
- **Financial & Monospace:** `JetBrains Mono` + `.tabular-nums` (`font-variant-numeric: tabular-nums`) on all Rupiah prices, quantities, batch codes, and pagination counts so columns align vertically.
- **Dimensions:** Sidebar `264px` (`16.5rem`), Topbar `64px` (`4rem`), primary control height `44px` (`min-h-11`, comfortable mobile touch target), max content container `1312px` (`82rem`).

---

## 4. Reusable Component Library

| Category | Directory | Components |
| :--- | :--- | :--- |
| **Basic Controls** | `src/components/ui/` | `Button` (5 variants, 3 sizes, loading/disabled), `Input`, `PasswordInput` (toggle visibility), `Textarea`, `Select`, `Checkbox`, `RadioGroup`, `Badge`, `StatusBadge`, `Avatar`, `Tooltip`, `Divider` |
| **Layout Primitives** | `src/components/ui/` | `Card` (`Header`/`Title`/`Description`/`Content`/`Footer`), `Container`, `PageHeader`, `SectionHeader`, `Breadcrumb`, `DropdownMenu` |
| **Data Components** | `src/components/ui/` | `DataTable<T>` (responsive scroll, numeric alignment, skeleton & empty states), `TablePagination` (offset/limit), `SearchInput`, `FilterBar`, `Skeleton` |
| **Feedback & Overlays** | `src/components/feedback/` | `Alert`, `ScenarioAlert` (all 10 PRD page 55 Indonesian error/guidance scenarios), `Modal`, `ConfirmationDialog`, `Drawer`, `ToastProvider`/`useToast`, `EmptyState`, `LoadingState`, `ErrorState`, `SuccessState`, `AccessDeniedState` |
| **Business Components** | `src/components/shared/` | `BrandLogo`, `CurrencyDisplay`, `StockStatusBadge`, `PaymentStatusBadge`, `ExpiryStatusBadge`, `UserRoleBadge`, `NotificationIndicator` |
| **Shell & Navigation** | `src/components/layout/` & `navigation/` | `AppShell`, `Sidebar`, `Topbar`, `MobileNavigation`, `NavigationItemLink`, `NavIcon`, `ModuleFoundationView` |

---

## 5. Main Navigation Structure (PRD Page 53)

All 8 PRD main menus plus isolated role portals are configured declaratively in `src/lib/permissions/rbac.ts`:
1. **Dashboard** (`/dashboard`) — `dashboard:read`
2. **Point of Sale** (`/pos`) — `pos:access`
3. **Produk dan Inventori** (`/products`, sub-route `/inventory`) — `products:manage` / `inventory:read` / `products:read`
4. **Penerimaan Konsinyasi** (`/consignment`) — `consignment:read`
5. **Mitra Pemasok** (`/suppliers`) — `suppliers:read`
6. **Scan Nota** (`/ocr`) — `ocr:process`
7. **Laporan Keuangan** (`/reports`) — `reports:read`
8. **Pengaturan** (`/settings`) — `notifications:manage` / `users:manage` / `audit:read`
- **Portal Pemasok** (`/supplier-portal`) — `supplier` role (`consignment:read_own`)
- **Administrasi Platform** (`/platform`) — `system_admin` role (`platform:manage`)

---

## 6. Role & Permission Mapping (FR-002)

Mirrors `backend/app/core/security/permissions.py` (30 permissions across 5 roles) and always evaluates runtime `user.permissions` returned by `/api/v1/auth/login`, `/auth/refresh`, and `/auth/me`:

| Role | Label | Landing Route | Visible Navigation Menus | Denied Examples |
| :--- | :--- | :--- | :--- | :--- |
| `store_owner` | Pemilik Toko | `/dashboard` | All 8 store menus | `/supplier-portal`, `/platform` |
| `store_admin` | Administrator Toko | `/dashboard` | 7 menus (excludes `Point of Sale`, owner-only approvals & `users:manage`) | `/pos`, `/supplier-portal`, `/platform` |
| `cashier` | Kasir | `/pos` | `Point of Sale`, `Produk dan Inventori` (catalog read-only) | `/dashboard`, `/inventory`, `/consignment`, `/suppliers`, `/ocr`, `/reports`, `/settings` |
| `supplier` | Mitra Pemasok | `/supplier-portal` | `Portal Pemasok` only | All internal store routes (`/dashboard`, `/pos`, `/suppliers`, `/reports`, `/settings`) |
| `system_admin` | Administrator Sistem | `/platform` | `Administrasi Platform` only | All private store operational routes |

> **Security Invariant:** Frontend route guards (`ProtectedRoute`) and hidden navigation items improve UX only; every API endpoint enforces authentication, RBAC permissions, store tenancy, and supplier ownership server-side in FastAPI.

---

## 7. Authentication & Session Flow (FR-001)

1. **Login (`POST /api/v1/auth/login`):** Submits `{ email, password }` with `credentials: "include"`. Stores the returned short-lived JWT `access_token` **strictly in JavaScript memory** (`src/lib/auth/session-store.ts`) — NEVER in `localStorage` or `sessionStorage`. Backend sets `HttpOnly` `kulakan_refresh_token` and readable `kulakan_csrf_token` cookies.
2. **Session Restoration Across Reloads:** On page load, if `kulakan_csrf_token` cookie exists, `AuthProvider` calls `POST /api/v1/auth/refresh` with `credentials: "include"` and `X-CSRF-Token` header to receive a fresh in-memory JWT + verified `user` profile.
3. **Single-Flight 401 Silent Refresh:** `apiClient` deduplicates concurrent `401` responses into a single `/auth/refresh` call (preventing backend refresh replay revocation), retries once, and if refresh fails clears auth state and redirects to `/login?reason=session_expired`.
4. **Confirmed Logout (`POST /api/v1/auth/logout`):** Clicking `Keluar` opens `ConfirmationDialog`, then calls `/auth/logout` with `credentials: "include"` + `X-CSRF-Token` + Bearer header, clears in-memory token & React state, and redirects cleanly to `/login`.
5. **No Unsupported Auth Flows:** Public self-registration and forgot-password links are intentionally omitted because Phase 3 backend uses closed account provisioning (`store_owner` & `system_admin`).

---

## 8. API Client & Service Layer

- **`src/lib/api/client.ts`:** Single typed HTTP gateway (`apiClient.get/post/put/patch/delete`) managing base URL, query string serialization, Bearer token injection, CSRF double-submit headers, `AbortController` timeouts, single-flight 401 refresh, and error normalization.
- **`src/lib/api/error-normalizer.ts`:** Normalizes FastAPI `{ status: "error", error: { code, message, details }, request_id }` across HTTP `400`, `401`, `403`, `404`, `409`, `422` (extracting per-field errors), `429`, `500`, `502–504`, network failures, and timeouts into plain Indonesian `ApiClientError` instances (`userTitle`, `userMessage`, `nextStep`, `requestId`, `isRetryable`) without leaking stack traces.
- **Typed Services (`src/services/`):** `authService`, `userService`, `dashboardService`, and `notificationService` matched 1-to-1 with backend Pydantic schemas.

---

## 9. Environment Configuration

Configured via [`frontend/.env.example`](../../frontend/.env.example) and parsed centrally in `src/lib/config/env.ts`:
- `NEXT_PUBLIC_APP_NAME` (default `Kulakan`)
- `NEXT_PUBLIC_APP_ENV` (`development | staging | production | test`)
- `NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000/api/v1`)
- `NEXT_PUBLIC_API_TIMEOUT_MS` (default `15000`)
- `NEXT_PUBLIC_CSRF_COOKIE_NAME` (default `kulakan_csrf_token`)
- `NEXT_PUBLIC_CSRF_HEADER_NAME` (default `X-CSRF-Token`)
- Optional server-only `INTERNAL_API_ORIGIN` (used by `next.config.ts` `/api/v1/:path*` rewrite proxy if deploying frontend and backend on separate root domains where cross-site CSRF cookies cannot be read from `document.cookie`).

---

## 10. Responsive Design & Accessibility Guidelines

- **Breakpoints Verified:** `320px`, `375px`, `768px`, `1024px`, `1280px`, `1440px`.
  - `< 768px` (smartphone): slide-over mobile navigation drawer (`Buka menu navigasi`) + compact bottom quick navigation bar (up to 4 role-permitted items), `min-h-11` (`44px`) touch targets, scrollable tables.
  - `768px–1023px` (tablet): slide-over drawer via topbar menu button without bottom bar clutter, responsive multi-column grids.
  - `>= 1024px` (desktop): persistent `264px` left sidebar + slim `64px` topbar + centered content container (`max-w-[82rem]`).
- **Accessibility:** Semantic landmarks (`<aside>`, `<header>`, `<nav>`, `<main>`), `"Lewati ke konten utama"` skip link, visible keyboard focus rings (`:focus-visible`), `aria-current="page"`, `aria-invalid`/`aria-describedby` form errors, `role="dialog"`/`aria-modal="true"` with Escape dismissal, `prefers-reduced-motion` support, and icon + text pairing on every status indicator.

---

## 11. Testing & Validation Results

- **Automated Unit & Component Tests (`npm test` / Vitest):** 4 suites, **20 passed, 0 failed** (`rbac.test.ts`, `api-client.test.ts`, `auth-and-shell.test.tsx`, `design-system.test.tsx`).
- **Static Checks:** `npm run typecheck` (`tsc --noEmit`) → **0 errors**; `npm run lint` (`eslint .`) → **0 errors, 0 warnings**.
- **Production Build (`npm run build`):** **17/17 routes** built cleanly; Shared First Load JS = `103 kB`, app routes `112–121 kB`.
- **Live Browser E2E & Responsive QA (`http://localhost:3000` -> live FastAPI `http://localhost:8000/api/v1`):**
  - Initial navigation + redirect settle: **`1,283 ms`** (well under PRD `3,000 ms` target).
  - Real `POST /api/v1/auth/login`, full reload `POST /api/v1/auth/refresh`, live `GET /api/v1/notifications/unread-count` & drawer, logout confirmation, and live RBAC isolation for `store_owner`, `cashier`, and `supplier` all verified with **0 console errors** and **0 unexpected network errors**.
  - **0 horizontal overflow** verified across `320px`, `375px`, `768px`, `1024px`, `1280px`, and `1440px`.

---

## 12. Known Limitations & Phase 14 Readiness

- **Scope Boundary (Intentional):** Business module pages (`/dashboard`, `/pos`, `/products`, `/inventory`, `/consignment`, `/suppliers`, `/ocr`, `/reports`, `/settings`, `/supplier-portal`, `/platform`) currently render structured `ModuleFoundationView` route shells without full business forms or charts; those workflows belong to **Phase 14**.
- **Cross-Domain Cookie Deployment Note:** When frontend (e.g., Vercel) and backend run on different root domains in production, configure `NEXT_PUBLIC_API_BASE_URL=/api/v1` + server-only `INTERNAL_API_ORIGIN` (using built-in `next.config.ts` rewrite) or share a parent domain with `REFRESH_COOKIE_DOMAIN` + `SameSite=None; Secure` so `kulakan_csrf_token` remains readable.
- **No Unimplemented Auth Features:** Self-registration and password reset require backend endpoints before UI flows can be added.
