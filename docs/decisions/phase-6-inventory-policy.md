# Phase 6 Inventory & FEFO Business Policy Decisions

**Status:** `SAFE DEFAULTS ISOLATED IN policy.py — PENDING FINAL STAKEHOLDER SIGN-OFF`  
**Created During:** Subphase 6.0 (Pre-Implementation Audit) — Updated during Phase 6 Implementation  
**Purpose:** Isolate business rules that are not explicitly finalized in [`../PRODUCT REQUIREMENT DOCUMENT.pdf`](../PRODUCT%20REQUIREMENT%20DOCUMENT.pdf) so they are governed in a single policy document and centralized in code (`backend/app/modules/inventory/policy.py`), rather than scattered as hidden assumptions across services. Safe, reversible defaults are currently active in `policy.py` and DB schema (`stores.timezone='Asia/Jakarta'`, `stores.expiry_warning_days=3`, `Integer` quantities matching Phase 5, `TREAT_SAME_DAY_AS_EXPIRED=False`, `ALLOW_UNINSPECTED_ALLOCATION=False`).

---

## Decision Register

### `INV-POL-001` — Same-Day Expiration Boundary (`expiry_date == today`)
- **PRD Reference:** FR-025, FR-026, Section 16.5 Rule #5 (*"Produk yang telah melewati tanggal kedaluwarsa diberi status tidak tersedia untuk penjualan normal"*).
- **Ambiguity:** Whether a food product whose printed expiration date is **today** (`expiry_date == business_today`) is still sellable during that business day or already considered expired/unallocatable.
- **Options:**
  1. **Strict Past-Date Cutoff (`expiry_date < business_today` = expired; `expiry_date == business_today` = expiring today / still allocatable unless manually quarantined):** Matches standard Indonesian food label wording *"baik digunakan sebelum / tanggal kedaluwarsa"* inclusive of the printed date and matches Phase 5's `expiration_date < receipt_date` check.
  2. **Inclusive Cutoff (`expiry_date <= business_today` = expired / blocked from normal sale):** Stricter food-safety posture preventing same-day expiry items from being sold automatically.
- **Proposed Default (Pending Approval):** Option 1 (`expiry_date < business_today` is `expired`, while `expiry_date == business_today` is flagged with urgency in expiry monitoring as `expiring_today` / `days_until_expiry = 0`), implemented via a single policy predicate `is_batch_expired(expiry_date, reference_date)` in `inventory/policy.py` so flipping to Option 2 is a 1-line policy toggle.
- **Status:** `PENDING APPROVAL`

---

### `INV-POL-002` — Business Calendar Timezone for Expiry & Receiving Dates
- **PRD Reference:** Target market Yogyakarta, Indonesia (PRD Cover & Section 2.1); Section 15.4 (*"Tanggal disimpan dalam format yang konsisten"*).
- **Ambiguity:** `expiry_date` is a timezone-naive `DATE`, whereas `received_at` and server timestamps are stored in UTC (`DateTime(timezone=True)`). As proven in the Subphase 6.0 baseline audit (`2026-12-05 02:37 +08:00` vs `2026-12-04 18:37 UTC`), comparing `DATE` values against UTC causes a 7-hour midnight shift for Yogyakarta stores (`Asia/Jakarta`, UTC+7).
- **Options:**
  1. **Configurable Application Default Timezone (`INVENTORY_BUSINESS_TIMEZONE="Asia/Jakarta"`) with optional per-store override later:** Immediately aligns date comparisons with Yogyakarta operational days without breaking UTC timestamp storage.
  2. **Add `stores.timezone` column in Migration `0005` (default `"Asia/Jakarta"`):** Store-level timezone configurability from day one.
  3. **Pure UTC (`UTC`):** Simpler, but drifts from local Yogyakarta date between `00:00` and `06:59 WIB`.
- **Proposed Default (Pending Approval):** Option 1 (or Option 2 if per-store settings table/columns are preferred in 6.1) — centralize date resolution in `inventory/policy.py::get_business_today(tz_name)`.
- **Status:** `PENDING APPROVAL`

---

### `INV-POL-003` — FEFO Priority for Batches Without `expiry_date` (`NULL`)
- **PRD Reference:** FR-025 (*"Produk tanpa informasi kedaluwarsa tidak boleh diberi tanggal yang dibuat-buat"*), FR-026, Section 9.2d (*"Jika tanggal kedaluwarsa tidak diketahui, barang harus ditandai untuk pemeriksaan"*).
- **Ambiguity:** Phase 5 distinguishes two `NULL`-expiry states: `not_applicable` (non-perishable items like batik/keychains) and `unknown_needs_inspection` (perishable items lacking readable date labels). The PRD does not specify FEFO ordering between dated batches and undated batches, or whether `unknown_needs_inspection` batches can be sold before inspection.
- **Options:**
  1. **Dated batches first (`expiry_date ASC NULLS LAST`), then `received_at ASC`, then `id ASC`; block `unknown_needs_inspection` batches until inspected/resolved (or put them in `quarantined`/`pending_inspection` status), while `not_applicable` batches remain allocatable via FIFO (`received_at ASC`).**
  2. **Same `NULLS LAST` ordering, but allow `unknown_needs_inspection` batches to be allocated with a warning flag.**
- **Proposed Default (Pending Approval):** Option 1 — prevents accidental sale of unverified perishable goods while keeping non-perishable (`not_applicable`) goods cleanly allocatable via FIFO (`received_at ASC, id ASC`) after dated batches (`expiry_date ASC NULLS LAST`).
- **Status:** `PENDING APPROVAL`

---

### `INV-POL-004` — Quantity Precision (`Integer` vs. `Decimal` / `Numeric`)
- **PRD Reference:** Global Instructions §3 (*"Gunakan Decimal atau tipe numerik database yang sesuai untuk kuantitas apabila satuan produk mendukung pecahan"*); Phase 5 `ConsignmentReceiptItem.quantity` (`Integer > 0`).
- **Ambiguity:** Souvenir retail items (`kotak`, `pcs`, `bungkus`, `besek`) are primarily discrete integers (matching Phase 5), whereas loose goods (`kg`, `gram`, `liter`) could require fractional quantities.
- **Options:**
  1. **`Integer` for Phase 6 (`initial_quantity`, `remaining_quantity`, `quantity_change`):** Exact type parity with Phase 5 `ConsignmentReceiptItem.quantity` (`Integer`), zero decimal formatting noise for discrete retail units.
  2. **`Numeric(12, 3)` (`Decimal`) for Phase 6:** Supports both integer units (`10.000`) and fractional weights (`1.250 kg`), seamlessly ingesting Phase 5 integer receipts via `Decimal(item.quantity)` without altering Phase 5 tables.
- **Proposed Default (Pending Approval):** Awaiting explicit user choice between Option 1 (`Integer`) and Option 2 (`Numeric(12, 3)`).
- **Status:** `PENDING APPROVAL`

---

### `INV-POL-005` — Returned Goods Semantics (`FR-027`)
- **PRD Reference:** FR-017, FR-027 (*"Barang dikembalikan"*), Section 16.4 Rule #5.
- **Ambiguity:** "Returned goods" has two opposite inventory directions in souvenir consignment retail:
  - **Supplier Return (`return_to_supplier`):** Unsold or near-expiry consignment stock returned by the store back to the MSME supplier ⇒ **decreases** store batch `remaining_quantity` (`-qty`).
  - **Customer Return (`customer_return`):** Product returned by a buyer back to the store ⇒ either **increases** batch `remaining_quantity` (`+qty`, if resellable) or records damaged/unresellable return without restocking.
- **Proposed Default (Pending Approval):** Explicitly separate movement types / adjustment reasons into `supplier_return` (stock-out, negative `quantity_change`) and `customer_return` (stock-in, positive `quantity_change` when restocked) rather than using a single ambiguous `"returned"` enum.
- **Status:** `PENDING APPROVAL`

---

### `INV-POL-006` — Authorization Granularity for Inventory Adjustments
- **PRD Reference:** FR-002, FR-027, Section 18.4 (Human-in-the-Loop Policy).
- **Existing RBAC:** `Permission.INVENTORY_READ` and `Permission.INVENTORY_MANAGE` are already mapped to both `store_owner` and `store_admin`. `cashier`, `supplier`, and `system_admin` have neither.
- **Ambiguity:** Should `store_admin` be permitted to execute all `FR-027` adjustments (damaged, returned, expired, physical stock correction), or should certain adjustments (e.g., physical stock corrections or supplier returns) require `store_owner`?
- **Proposed Default (Pending Approval):** Reuse existing `Permission.INVENTORY_MANAGE` (`store_owner` + `store_admin`) for operational adjustments with full `AuditLog` + `StockMovement` actor traceability (no new roles added). If owner-only approval for specific adjustment types is desired, gate via an explicit policy check without inventing a new role.
- **Status:** `PENDING APPROVAL`

---

### `INV-POL-007` — Stock Reservation Boundary for Phase 8–9 Payments (`FR-012`)
- **PRD Reference:** FR-012 (*"Reservasi stok sementara dilepaskan apabila pembayaran gagal atau kedaluwarsa"*), Section 9.1d, Section 22.5.3 (*"Pembaruan stok final dilakukan setelah pembayaran terkonfirmasi"*).
- **Ambiguity:** Detailed reservation TTL, release scheduler, and Midtrans webhook flow belong to Phase 8–9, yet Phase 6 FEFO allocation must integrate cleanly without a rewrite.
- **Proposed Default (Pending Approval):** In Phase 6, implement clean two-stage FEFO interfaces (`plan_allocation` = read-only dry-run; `consume_allocation` = atomic, row-locked, idempotent deduction requiring `payment_verified=True` and unique `idempotency_key`). Do **not** invent a premature reservation table or expiry cron in Phase 6; document the reservation extension hook (`available_quantity = remaining_quantity - reserved_quantity` when Phase 8–9 introduces reservations).
- **Status:** `PENDING APPROVAL`

---

### `INV-POL-008` — Expiry Monitoring Threshold Configuration (`FR-025`)
- **PRD Reference:** FR-025 (*"Pengguna dapat mengatur ambang waktu notifikasi"*), Section 16.5 Rule #3 (*"sesuai ambang waktu yang ditentukan toko"*).
- **Ambiguity:** Where the user-configurable threshold (in days) is persisted — global setting + API query parameter vs. per-store DB column vs. per-product override.
- **Options:**
  1. **Per-store persisted column (`stores.expiry_warning_days`, default e.g. `3` days given PRD §2.3.4 mentions 3–5 day perishable shelf life, configurable via authorized store setting endpoint) + optional query param override `threshold_days` on expiry endpoints.**
  2. **Settings default (`DEFAULT_EXPIRY_WARNING_DAYS=3`) + per-request `threshold_days` query parameter only (no `stores` table change in 6.1).**
- **Proposed Default (Pending Approval):** Option 1 (add nullable/defaulted `expiry_warning_days` on `stores` or a lightweight store inventory config table in 6.1, plus query-level override in 6.5/6.6) so store owners can persist their store threshold cleanly per FR-025.
- **Status:** `PENDING APPROVAL`

---

### `INV-POL-009` — Cashier Read Visibility of Product Stock Availability
- **PRD Reference:** Section 7.1 (`Cashier`: *"Melayani pelanggan dan mencatat penjualan"*), Section 13.5 (*"Stok tidak mencukupi"*), `FR-002`.
- **Ambiguity:** Currently `cashier` has `PRODUCTS_READ`, `POS_ACCESS`, `SALES_CREATE`, `SALES_READ`, and **does not** have `INVENTORY_READ`.
- **Options:**
  1. **Keep `cashier` denied (`403`) on `/api/v1/inventory/*` administrative endpoints (batches, movements, adjustments, supplier details); expose stock availability to POS via internal service calls when Phase 7/8 POS is built.**
  2. **Allow `cashier` read-only access to product-level available stock summary (`GET /api/v1/inventory/products/{product_id}/stock`) without exposing supplier details, cost terms, or adjustment endpoints.**
- **Proposed Default (Pending Approval):** Option 1 for strict least privilege (zero exposure of supplier/batch admin data to cashiers), or Option 2 strictly limited to aggregated `available_quantity` per product if POS UI needs pre-checkout display.
- **Status:** `PENDING APPROVAL`
