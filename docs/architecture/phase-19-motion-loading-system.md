# Phase 19 — Motion System, Adaptive Loading Experience & Smooth Interaction Optimization

> **Scope:** Frontend UI/UX motion, adaptive loading identity, route transitions, scrolling behavior, and GPU rendering optimization — preserving Kulakan's Material You (Nordic Slate & Warm Terracotta Coral) visual identity in both **Light Mode** and **Dark Mode**, `3px` container/button borders (`2px` dividers/badges), expressive container pop-up hover, pure color-swap button hover, CC0 3D stacked cardboard boxes, and all backend-enforced business logic.
>
> **Dependencies Added:** None (`0` external motion/animation libraries installed; pure CSS custom properties, keyframes, `IntersectionObserver`, and React 19 primitives).

---

## 1. Unified Motion & Shimmer Tokens

Centralized in [`frontend/src/styles/tokens.css`](../../frontend/src/styles/tokens.css) and [`frontend/src/styles/tokens.ts`](../../frontend/src/styles/tokens.ts):

### Duration & Easing Scale

| CSS Token | TS Token (`KULAKAN_MOTION`) | Value | Usage |
| --- | --- | --- | --- |
| `--motion-duration-instant` (`--duration-instant`) | `durationInstantMs` | `110ms` | Tiny micro-feedback |
| `--motion-duration-fast` (`--duration-fast`) | `durationFastMs` | `160ms` | Backdrop fade-in, dropdowns, button color swaps |
| `--motion-duration-normal` (`--duration-normal`) | `durationNormalMs` | `220ms` | Page enter, modal/drawer enter, toasts |
| `--motion-duration-slow` (`--duration-slow`) | `durationSlowMs` | `340ms` | Card enter, below-the-fold `ScrollReveal` |
| `--motion-duration-overlay-exit` (`--duration-overlay-exit`) | `durationOverlayExitMs` | `140ms` | Modal/Drawer/Backdrop exit animation |
| `--motion-duration-loader` (`--duration-loader`) | `durationLoaderMs` | `1500ms` | `KulakanMotionLoader` & `ButtonOrbitSpinner` orbit |
| `--motion-duration-ambient` (`--duration-ambient`) | `durationAmbientMs` | `18s` | Subtle decorative ambient drift (`28s` on mobile) |
| `--motion-easing-standard` | `easeStandard` | `cubic-bezier(0.2, 0, 0, 1)` | Default Material 3 easing |
| `--motion-easing-emphasized` / `decelerate` | `easeEmphasizedDecel` | `cubic-bezier(0.05, 0.7, 0.1, 1)` | Enter transitions |
| `--motion-easing-accelerate` | `easeEmphasizedAccel` | `cubic-bezier(0.3, 0, 0.8, 0.15)` | Exit transitions |
| `--motion-easing-spring` | `easeSpringSoft` | `cubic-bezier(0.22, 1, 0.36, 1)` | Soft card entrance & chart growth |
| `--motion-easing-pop` | `easePop` | `cubic-bezier(0.34, 1.56, 0.64, 1)` | Expressive spring pop-up hover on containers |

### Dedicated Theme-Aware Skeleton Shimmer Tokens

| Theme | `--color-skeleton-base` | `--color-skeleton-highlight` |
| --- | --- | --- |
| **Light Mode (`:root`)** | `#eaeff4` | `#f7f9fc` |
| **Dark Mode (`html[data-theme="dark"]`)** | `#222d3e` | `#2f3f57` |

Both modes animate solely via `.animate-shimmer` (`1.5s linear infinite`) and disable motion automatically under `@media (prefers-reduced-motion: reduce)`.

---

## 2. Kulakan Branded Loading System

Implemented in [`frontend/src/components/feedback/KulakanLoader.tsx`](../../frontend/src/components/feedback/KulakanLoader.tsx):

- **`KulakanMotionLoader` (`sm` | `md` | `lg`)** — Reuses the authentic Kulakan `K` badge (`var(--color-brand-badge)`) wrapped inside a breathing frame (`.animate-logo-breathe`) and dual-arc SVG orbit (`.animate-orbit`) with Nordic Slate primary arc (`var(--color-primary)`), Warm Terracotta Coral secondary arc, and satellite dot (`var(--color-secondary)`). Accessible via `role="status"`, `aria-live="polite"`, `aria-label`, and `.sr-only`.
- **`ButtonOrbitSpinner`** — Compact dual-arc `currentColor` SVG spinner replacing generic Lucide `Loader2` inside `Button` (`isLoading` sets `aria-busy="true"` and `disabled` to prevent duplicate submissions).
- **`AppSplashLoader`** — Initial app & session bootstrap screen (`app/loading.tsx`, `app/page.tsx`, `RouteGuard.tsx`). Zero artificial delay — disappears the instant real auth/route initialization finishes.
- **`InlineLoader`** — Non-blocking pill indicator (`ButtonOrbitSpinner` + label + 3-dot coral wave `.animate-dot-wave`) for background refreshes, exports, audit modal fetches, and FEFO simulations.
- **`OperationStatusBanner`** — Honest indeterminate status banner for longer operational tasks (Voice POS transcription/matching, Dynamic QRIS status verification, OCR receipt upload/processing). **Strictly indeterminate — never fabricates progress percentages.**

---

## 3. Navigation Progress Bar & Route Skeletons

- **`NavigationProgressBar`** ([`frontend/src/components/navigation/NavigationProgressBar.tsx`](../../frontend/src/components/navigation/NavigationProgressBar.tsx)) — Fixed `3px` top gradient indicator (`z-[95]`, `role="progressbar"`). Uses a single delegated **capture-phase** passive click listener (`{ capture: true, passive: true }`) so it runs *before* Next.js 15 `<Link>` calls `event.preventDefault()`. Debounced by **`140ms`** so fast client transitions never flash; auto-clears immediately on `usePathname()` change or after `8000ms` safety timeout. Ignores modified clicks, external origins, `target="_blank"`, `download`, `#hash`, `mailto:`, `tel:`, and same-route clicks.
- **Content-Matched Skeleton Presets** ([`frontend/src/components/feedback/PageSkeletons.tsx`](../../frontend/src/components/feedback/PageSkeletons.tsx)):
  - `DashboardSkeleton` (`includeHeader?: boolean`)
  - `PosSkeleton` & `PosCatalogSkeleton` (`count?: number`)
  - `TableModuleSkeleton` (`kpiCount?: number`, `rows?: number`)
  - `OcrWorkspaceSkeleton`
  - `ReportsSkeleton` (`includeHeader?: boolean`)
  - `SupplierPortalSkeleton`
- **Native Next.js App Router Boundaries (`loading.tsx`):**
  - `src/app/loading.tsx` → `AppSplashLoader`
  - `src/app/(dashboard)/loading.tsx` → `TableModuleSkeleton`
  - `src/app/(dashboard)/dashboard/loading.tsx` → `DashboardSkeleton includeHeader`
  - `src/app/(dashboard)/pos/loading.tsx` → `PosSkeleton`
  - `src/app/(dashboard)/ocr/loading.tsx` → `OcrWorkspaceSkeleton`
  - `src/app/(dashboard)/reports/loading.tsx` → `ReportsSkeleton`
  - `src/app/(dashboard)/supplier-portal/loading.tsx` → `SupplierPortalSkeleton`

---

## 4. Scrolling, Overlays & Rendering Optimization

- **Native Instant Scrolling ([`frontend/src/app/globals.css`](../../frontend/src/app/globals.css)):** Avoids global `scroll-behavior: smooth` hijack on wheel/touch input. Adds theme-aware thin scrollbars (`scrollbar-color: var(--color-border) transparent; scrollbar-width: thin`) and anchor offset `:where(main, section, h1, h2, h3)[id] { scroll-margin-top: 5.5rem; }` under the sticky topbar.
- **Selective `ScrollReveal` ([`frontend/src/components/ui/ScrollReveal.tsx`](../../frontend/src/components/ui/ScrollReveal.tsx)):** One-time `IntersectionObserver` wrapper (`opacity` + `translate3d`, zero CLS) used selectively for secondary below-the-fold Dashboard sections (analytics charts and FEFO/notifications rows). Renders immediately visible if above the fold, during SSR, when `IntersectionObserver` is unavailable, or under `prefers-reduced-motion: reduce`.
- **Smooth `Modal` & `Drawer` Exit Presence ([`frontend/src/components/feedback/Overlay.tsx`](../../frontend/src/components/feedback/Overlay.tsx)):** `useOverlayPresence(open)` retains the DOM for `140ms` during GPU exit (`.animate-backdrop-out`, `.animate-modal-out`, `.animate-drawer-right-out`, `.animate-drawer-left-out`) while setting `pointer-events-none` and `aria-hidden` immediately; unmounts synchronously under `prefers-reduced-motion: reduce`. Restores keyboard focus to the trigger element on close and applies `overscroll-contain` on scrollable bodies.
- **GPU & Three.js Efficiency:**
  - Removed permanent idle `will-change: transform` from `.kulakan-card-interactive`, `.kulakan-container-pop`, `.kulakan-subtile-pop`, and `.kulakan-3d-card` (applied exclusively inside `@media (hover: hover) and (pointer: fine)` on `:hover`).
  - Added mobile media rule (`@media (max-width: 767px)`) to soften ambient float duration/opacity and shorten reveal offset.
  - Added `visibilitychange` + `IntersectionObserver` pause/resume lifecycle to [`CardboardBoxes3D.tsx`](../../frontend/src/components/ui/CardboardBoxes3D.tsx) so the WebGL `requestAnimationFrame` loop pauses automatically when the browser tab is hidden or the hero box scrolls out of view, with deterministic cleanup via `pauseCleanupRef`.
  - Preserved `.animate-card-enter` and `.animate-page-enter` `backwards` fill-mode so entrance animations never override container pop-up `:hover` transforms.
  - Memoized `navItems` in [`AppShell.tsx`](../../frontend/src/components/layout/AppShell.tsx).

---

## 5. Preserved Visual & Operational Guardrails

- **Light Mode & Dark Mode palettes** unchanged (zero impact on color tokens except dedicated skeleton shimmer pair).
- **`3px` bold container/button borders** (`2px` dividers/badges) preserved inside `@layer utilities`.
- **Hover contract preserved:** bold spring pop-up on containers/cards; pure color-swap inversion on buttons (no translate/lift).
- **Operational media unchanged:** `bg-white` quiet zone for QRIS & supplier QR codes, unfiltered OCR receipt previews, `bg-black` QR camera viewfinder.
- **Zero artificial delays** and **zero fabricated percentages** across all loaders.
- **Backend & AI safety untouched:** `backend/`, `backend/.env`, `docs/*.pdf` unmodified; `AI_INFERENCE_ENABLED=false` guard intact.
