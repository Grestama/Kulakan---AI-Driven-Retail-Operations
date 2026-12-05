# Kulakan Frontend

Next.js 15 (App Router) + React 19 + TypeScript presentation layer for **Kulakan**, completely decoupled from `backend/` and aligned with [`../docs/PRODUCT REQUIREMENT DOCUMENT.pdf`](../docs/PRODUCT%20REQUIREMENT%20DOCUMENT.pdf).

> **Current Scope (Phase 14 — Full Operational Feature Implementation Complete):** Material You (M3) theme built around Kulakan's signature **Primary Blue (`#305a9c`)** and **Warm Yellow (`#ffc95f`)** plus `DateTapeLabel` (*Label Tanggal*) and side-by-side *Periksa Nota* patterns from `docs/DESIGN.md`. All 11 operational modules are connected to the live FastAPI Phase 1–12 backend: Operational Dashboard & Notification Center (`/dashboard`), Product Catalog & Voice Aliases (`/products`), Batch Inventory & FEFO (`/inventory`), Suppliers & Supplier QR (`/suppliers`), Consignment Receiving & Agreements (`/consignment`), Isolated Supplier Portal (`/supplier-portal`), Voice-Based POS & Dynamic QRIS (`/pos`), Vision OCR Verification (`/ocr`), Financial Reporting, Expenses, Settlements & CSV/PDF Exports (`/reports`), Store Settings & Immutable Audit Logs (`/settings`), and Platform Administration (`/platform`). Ready for **Phase 15 — Integration & Quality Assurance**.

For complete architectural, design-system, RBAC, authentication, and responsive specifications, see [`../docs/architecture/frontend-foundation.md`](../docs/architecture/frontend-foundation.md) and [`../docs/architecture/frontend-features.md`](../docs/architecture/frontend-features.md).

---

## 1. Quick Start

From the `frontend/` directory (Node.js 20+ / npm 10+):

```powershell
# 1. Install dependencies
npm install

# 2. Create local public env configuration
Copy-Item .env.example .env.local

# 3. Start development server (connects to FastAPI at http://localhost:8000/api/v1)
npm run dev
```

Open `http://localhost:3000`. Make sure the FastAPI backend is running on `http://localhost:8000` with `CORS_ORIGINS=http://localhost:3000`.

---

## 2. Available Scripts

```powershell
npm run dev         # Start Next.js development server
npm run build       # Create optimized production build
npm run start       # Run production server
npm run typecheck   # Strict TypeScript check (tsc --noEmit)
npm run lint        # ESLint check across src/ and tests/
npm test            # Run Vitest unit & React Testing Library component suite
npm run test:watch  # Watch mode for local TDD
```

---

## 3. Environment Variables

Only `NEXT_PUBLIC_*` public variables may be exposed to the browser (see [`.env.example`](.env.example)):

| Variable | Purpose | Default |
| :--- | :--- | :--- |
| `NEXT_PUBLIC_APP_NAME` | Application display name | `Kulakan` |
| `NEXT_PUBLIC_APP_ENV` | `development`, `staging`, `production`, or `test` | `development` |
| `NEXT_PUBLIC_API_BASE_URL` | FastAPI v1 base URL | `http://localhost:8000/api/v1` |
| `NEXT_PUBLIC_API_TIMEOUT_MS` | HTTP client timeout (ms) | `15000` |
| `NEXT_PUBLIC_CSRF_COOKIE_NAME` | Backend double-submit CSRF cookie name | `kulakan_csrf_token` |
| `NEXT_PUBLIC_CSRF_HEADER_NAME` | Backend CSRF request header name | `X-CSRF-Token` |
| `INTERNAL_API_ORIGIN` *(server-only, optional)* | Rewrite target for `/api/v1/:path*` when deploying across separate root domains | *(unset)* |

> **Security Rule:** Never store database URLs, Supabase service-role keys, Midtrans server keys, or JWT secrets in `frontend/` or any `NEXT_PUBLIC_*` variable.

---

## 4. Directory Structure

- `src/app/` — Next.js App Router segments: `(auth)/login`, `(dashboard)/{dashboard,pos,products,inventory,consignment,suppliers,ocr,reports,settings}`, `supplier-portal`, `platform`, `forbidden`, `error.tsx`, `loading.tsx`, `not-found.tsx`.
- `src/components/` — Reusable UI primitives (`ui/`), feedback & overlays (`feedback/`), business badges/currency (`shared/`), navigation (`navigation/`), shell (`layout/`), and providers (`providers/`).
- `src/features/` — Domain feature modules (`auth/`, `notifications/`, and Phase 14 module directories).
- `src/lib/` — Centralized API client & error normalizer (`api/`), in-memory token & CSRF helpers (`auth/`), public env config (`config/`), RBAC & navigation matrix (`permissions/`), and formatting utilities (`utils/`).
- `src/services/` — Typed REST service layer (`auth.service.ts`, `user.service.ts`, `dashboard.service.ts`, `notification.service.ts`).
- `src/styles/` — Centralized design tokens (`tokens.css`, `tokens.ts`).
- `src/types/` — TypeScript contracts aligned with FastAPI Pydantic schemas (`auth.ts`, `api.ts`, `dashboard.ts`, `notification.ts`).
- `tests/` — Vitest + Testing Library unit & component test suites.
