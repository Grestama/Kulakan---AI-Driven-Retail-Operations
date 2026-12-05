# Phase 6.0 — Existing Project & Phase 5 Audit Report (Inventory & FEFO Pre-Implementation)

**Date:** 2026-12-05  
**Subphase:** `6.0 — Existing Project & Phase 5 Audit` (Strictly Read-Only — Zero Source Code Modified)  
**Primary Source of Truth:** [`../PRODUCT REQUIREMENT DOCUMENT.pdf`](../PRODUCT%20REQUIREMENT%20DOCUMENT.pdf) (Sections 6.1d, 9.1–9.2, 10.5, 10.7 `FR-024..027`, 10.10 `FR-037..038`, 15.1–15.4, 16.3, 16.5, 18.1–18.4, 20.3, 22.5.3)  
**Policy Companion Document:** [`../decisions/phase-6-inventory-policy.md`](../decisions/phase-6-inventory-policy.md)

---

## 1. Executive Summary

A full read-only audit of the Kulakan workspace (Phases 1–5.5) was conducted prior to designing or implementing Phase 6 (**Inventory & FEFO Engine**).

**Key Conclusions:**
1. **Architecture & Clean Separation Verified:** The backend (`backend/`) is a clean FastAPI + SQLAlchemy 2.x modular monolith with `13` relational ORM tables across `4` linear Alembic migrations (`20261204_0001` → `20261204_0004`). `frontend/` (`44` files, Next.js 15 / React 19 scaffold) and both reference PDFs remain completely decoupled and untouched.
2. **Zero Competing Stock System (Clean Single Source of Truth):** Neither `products` nor any other existing table holds a mutable `stock_quantity` column. `app/modules/inventory/` contains only a placeholder `__init__.py`. Phase 5 explicitly prepared clean handoff fields (`ConsignmentReceipt.inventory_posting_status` and `ConsignmentReceiptItem.inventory_batch_key`) without fabricating stock balances or creating partial inventory tables.
3. **Important Baseline Defect Discovered (Timezone / Date Mismatch):** Executing the existing `95`-test baseline suite yielded **`93 passed, 1 failed, 1 skipped`**. The failure (`tests/integration/test_phase55_regressions.py::test_receipt_integrity_rules_expiry_duplicates_links_and_future_dates`) surfaced a genuine **local-vs-UTC calendar date bug**: running after local midnight (`2026-12-05 02:37 +08:00`, which is still `2026-12-04 18:37 UTC`), `date.today() - 1 day` (`2026-12-04`) equaled `datetime.now(UTC).date()` (`2026-12-04`), bypassing `expiration_date < receipt_date`. This directly highlights why Phase 6 **must** centralize business timezone and expiry-date cutoff policies (crucial for Yogyakarta `Asia/Jakarta` UTC+7 stores).
4. **Documentation vs. Code Drift Identified:** `docs/architecture/supplier-consignment.md` and `backend/README.md` lag behind Phase 5.5 remediations (specifically migration `20261204_0004`, cross-store QR `404` anti-oracle behavior, active agreement re-approval on non-approver edits, and mandatory active `SupplierProduct` links on receipts).
5. **Unresolved Business Decisions Isolated:** Nine policy points not finalized by the PRD (same-day expiry cutoff, null-expiry FEFO priority, store timezone, fractional vs. integer quantities, return direction semantics, adjustment RBAC granularity, stock reservation interface, non-consignment store-owned batches, and cashier stock visibility) are isolated in [`../decisions/phase-6-inventory-policy.md`](../decisions/phase-6-inventory-policy.md) for explicit confirmation before Subphase 6.1.

---

## 2. Existing Architecture & Technology Stack

### 2.1 Repository Layout
- **`backend/`** — Active backend service (`142` formatted Python files including tests; `13` ORM tables; `4` Alembic revisions).
  - `app/api/v1/` — Versioned FastAPI routers (`health`, `auth`, `users`, `products`, `supplier_qr`, `suppliers`, `consignment`) mounted under `/api/v1`.
  - `app/core/` — `config/settings.py` (Pydantic Settings v2), `logging/` (structured JSON + `X-Request-ID` middleware + recursive secret redaction), `security/` (Argon2id passwords, pinned-alg JWT + SHA-256 rotating refresh tokens, CSRF double-submit, in-memory rate limiting, `permissions.py` RBAC matrix, `dependencies.py` auth/store/supplier guards, security headers middleware).
  - `app/db/` — `base.py` (`Base`, `NAMING_CONVENTION`, `UUIDPrimaryKeyMixin`, `TimestampMixin`, `SoftDeleteMixin`), `session.py` (`create_db_engine`, `DatabaseManager` with synchronous SQLAlchemy sessions, Supabase pooler support, SQLite `StaticPool` + `PRAGMA foreign_keys=ON` for tests), `models/` (`13` models), `repositories/base.py` (`BaseRepository[ModelT]`).
  - `app/modules/` — Implemented: `audit/`, `auth/`, `users/`, `products/`, `suppliers/`, `consignment/`. Reserved placeholders (`__init__.py` only): `inventory/`, `pos/`, `payments/`, `ocr/`, `expenses/`, `reports/`, `notifications/`, `stores/`.
  - `app/integrations/` — Implemented: `supplier_qr/` (`generator.py`, `validator.py`). Reserved placeholders: `midtrans/`, `speech_provider/`, `ocr_provider/`, `object_storage/`, `notification_provider/`.
  - `app/ai/` — Reserved placeholders (`speech/`, `nlu/`, `product_matching/`, `ocr/`, `document_structuring/`, `confidence/`).
  - `app/shared/` — `dependencies/` (`database.py`, `settings.py`), `exceptions/` (`base.py`, `handlers.py`, `middleware.py`).
- **`frontend/`** — Decoupled Next.js `^15.0.0` / React `^19.0.0` / TypeScript `^5.0.0` scaffold (`44` files, placeholder route groups including `(dashboard)/inventory` and `features/inventory`). Out of scope for Phase 6.
- **`docs/`** — Original PRD PDF, proposal critique PDF, architecture docs (`backend-foundation.md`, `authentication-rbac.md`, `product-catalog.md`, `supplier-consignment.md`), and Phase 2.6/2.7 audit reports.

### 2.2 Actual Backend Technology Stack (`backend/pyproject.toml`)
- **Runtime:** Python 3.11+ (verified on Python `3.13.5`), FastAPI (`>=0.115.0,<1.0.0`), Uvicorn (`uvicorn[standard]`), Pydantic v2 (`>=2.9.0`), `pydantic-settings`.
- **Persistence:** SQLAlchemy 2.x synchronous ORM (`>=2.0.36`), `psycopg[binary]` (`>=3.2.0`) for Supabase PostgreSQL, Alembic (`>=1.14.0`).
- **Security & QR:** `argon2-cffi`, `pyjwt`, `email-validator`, `segno` (`1.6.6`).
- **Quality & Testing:** `pytest`, `httpx`, `ruff` (line length `100`, rules `E, F, I, B, UP, N, SIM`).

### 2.3 Cross-Cutting Patterns Phase 6 Must Reuse
- **Middleware & Error Handling (`app/main.py`, `app/shared/exceptions/`):** `RequestLoggingMiddleware` → `SecurityHeadersMiddleware` → `CORSMiddleware` → `UnhandledExceptionMiddleware` → FastAPI handlers producing `{status: "error", error: {code, message, details}, request_id}`. Domain errors subclass `AppException` (`NotFoundError` 404, `ConflictError` 409, `ValidationAppError` 422, `ForbiddenError` 403).
- **Single-Commit Audit Logging (`app/modules/audit/service.py`):** `AuditService.record_event(...)` stages sanitized `AuditLog` entries inside the active SQLAlchemy transaction (`flush()`), and emits structured logs strictly after `session.commit()` via `emit_committed_events()`, or discards queued events via `discard_pending_events()` on rollback.
- **RBAC & Tenant Scoping (`app/core/security/`):** Five canonical roles (`store_owner`, `cashier`, `store_admin`, `supplier`, `system_admin`). **Both `Permission.INVENTORY_READ` (`"inventory:read"`) and `Permission.INVENTORY_MANAGE` (`"inventory:manage"`) already exist** in `permissions.py` and are granted to `store_owner` and `store_admin` (not `cashier`, `supplier`, or `system_admin`). `supplier` holds `Permission.CONSIGNMENT_READ_OWN`, and `get_current_auth_context` resolves `AuthContext.supplier_id` and `AuthContext.store_id` from `Supplier.user_id == user.id`.

---

## 3. Existing Entities & Database Schema (Migrations `0001`–`0004`)

Migration chain verified cleanly at head `20261204_0004`:

| Revision | Down Revision | Tables / Indexes Created |
| :--- | :--- | :--- |
| `20261204_0001` | `<base>` | `stores`, `users`, `user_sessions`, `refresh_tokens` |
| `20261204_0002` | `20261204_0001` | `products`, `product_aliases`, `audit_logs` |
| `20261204_0003` | `20261204_0002` | `suppliers`, `supplier_qr_identities`, `supplier_products`, `consignment_agreements`, `consignment_receipts`, `consignment_receipt_items` |
| `20261204_0004` | `20261204_0003` | Partial unique index `uq_supplier_qr_identities_one_active_per_supplier` (`WHERE is_active`) |

### Existing 13 ORM Tables
1. **`stores` (`Store`):** `id`, `name`, `status` (`active|inactive`), timestamps. Note: currently has **no** `timezone` or `expiry_alert_threshold_days` configuration columns.
2. **`users` (`User`):** `id`, `store_id` (nullable FK -> `stores.id` `RESTRICT`), `email` (unique), `full_name`, `password_hash`, `role` (5 roles), `is_active`, `last_login_at`, `password_changed_at`, timestamps.
3. **`user_sessions` (`UserSession`)** & **`refresh_tokens` (`RefreshToken`):** Stateful revocable sessions and hashed rotating refresh tokens.
4. **`products` (`Product`):** `id`, `store_id` (FK -> `stores.id` `RESTRICT`), `name`, `normalized_name`, `category`, `unit` (`String(50)`), `sale_price` (`Numeric(12, 2)`), `status` (`active|inactive`), `shelf_life_days` (nullable `Integer > 0`, catalog metadata only), `created_by`, `updated_by`, timestamps. Unique `(store_id, normalized_name)`. **No stock quantity columns exist.**
5. **`product_aliases` (`ProductAlias`):** `id`, `product_id` (FK -> `products.id` `RESTRICT`), `alias`, `normalized_alias`, `is_active`, `created_by`, timestamps.
6. **`audit_logs` (`AuditLog`):** `id`, `store_id`, `actor_id`, `action` (`String(64)`), `entity_type` (`String(64)`), `entity_id`, `metadata_json` (`JSON`), `created_at`.
7. **`suppliers` (`Supplier`):** `id`, `store_id` (FK `RESTRICT`), `user_id` (nullable unique FK -> `users.id` `SET NULL`), `supplier_code` (unique per store), `name`, `normalized_name`, contact fields, `cooperation_status` (`active|suspended|inactive`), `qr_code_id` (nullable unique), `qr_is_active`, `created_by`, `updated_by`, timestamps.
8. **`supplier_qr_identities` (`SupplierQRIdentity`):** Append/revoke history with `qr_code_id` unique and partial unique index guaranteeing at most one active QR per supplier.
9. **`supplier_products` (`SupplierProduct`):** Many-to-many `(store_id, supplier_id, product_id)`, unique `(supplier_id, product_id)`, `relationship_status` (`active|inactive`), `notes`, `created_by`, timestamps.
10. **`consignment_agreements` (`ConsignmentAgreement`):** `id`, `store_id`, `supplier_id`, `agreement_number` (unique per store), `terms_summary`, `terms_data` (`JSONB` on PostgreSQL / `JSON` on SQLite), `effective_from`, `effective_until`, `status` (`draft|pending_approval|active|suspended|expired|terminated`), `version`, approval & termination audit columns.
11. **`consignment_receipts` (`ConsignmentReceipt`):** `id`, `store_id`, `supplier_id`, `agreement_id`, `receipt_number` (unique per store, format `RCP-YYYYMMDD-<8HEX>`), `received_at` (`DateTime(timezone=True)`), `status` (`draft|confirmed|cancelled`), `inventory_posting_status` (`not_applicable|pending_inventory|posted`), `notes`, `created_by`, `updated_by`, `confirmed_by`, `confirmed_at`, `cancelled_by`, `cancelled_at`, `cancellation_reason`, timestamps.
12. **`consignment_receipt_items` (`ConsignmentReceiptItem`):** `id`, `receipt_id` (FK -> `consignment_receipts.id` `CASCADE`), `product_id` (FK -> `products.id` `RESTRICT`), `line_number` (unique per receipt), `quantity` (`Integer > 0`), `product_name_snapshot`, `unit_snapshot`, `batch_reference` (`String(100)`, nullable), `expiration_date` (`Date`, nullable), `expiration_status` (`known|unknown_needs_inspection|not_applicable`), `requires_expiry_inspection` (`Boolean`), `inventory_batch_key` (`String(128)`, nullable, `UNIQUE`, indexed), `notes`, timestamps.

---

## 4. Phase 5 Integration Points (Detailed Audit)

Phase 5 deliberately established explicit integration hooks ready for Phase 6:

1. **Idempotent Line-Item Handoff Key:**
   - Upon `ConsignmentReceiptService.confirm_receipt` (`app/modules/consignment/receipt_service.py`), an atomic compare-and-set `UPDATE ... WHERE id = :id AND status = 'draft'` sets:
     - `receipt.status = "confirmed"`
     - `receipt.inventory_posting_status = "pending_inventory"`
     - `item.inventory_batch_key = f"RCP:{receipt.id}:ITEM:{item.id}"` (globally unique per line item).
   - **Phase 6.2 Integration:** Creating an `InventoryBatch` with a unique reference to `consignment_receipt_item_id` (or unique `source_batch_key = item.inventory_batch_key`) guarantees **1-to-1 idempotent receipt-to-batch creation** even under duplicate requests or retries.
2. **State Machine Handoff (`inventory_posting_status`):**
   - `ConsignmentReceipt` already check-constrains `inventory_posting_status IN ('not_applicable', 'pending_inventory', 'posted')`.
   - `ConsignmentReceiptService.cancel_receipt` (line 574) **already blocks direct cancellation once `inventory_posting_status == "posted"`**, enforcing that post-inventory corrections must flow through traceable `StockMovement` adjustments rather than silently deleting or cancelling a receipt.
3. **Expiration Fidelity Preserved:**
   - `ConsignmentReceiptItem` enforces via DB `CheckConstraint`:
     - `expiration_status == 'known'` ⇒ `expiration_date IS NOT NULL`, `requires_expiry_inspection == False`
     - `expiration_status == 'unknown_needs_inspection'` ⇒ `expiration_date IS NULL`, `requires_expiry_inspection == True`
     - `expiration_status == 'not_applicable'` ⇒ `expiration_date IS NULL`, `requires_expiry_inspection == False`
   - Phase 6 can propagate `expiration_date`, `expiration_status`, and `requires_expiry_inspection` directly into `InventoryBatch` without inventing dates.
4. **Supplier Portal Downstream Boundary (`FR-017`, `FR-018`):**
   - `ReceiptItemResponse` currently returns `quantity_sold = None`, `quantity_returned = None`, `quantity_damaged = None`, `quantity_remaining = None`, and `ReceiptResponse.downstream_metrics_status = "unavailable_pending_phase_6_inventory_pos_and_reporting"`.
   - Once Phase 6 introduces `InventoryBatch` and `StockMovement`, supplier-scoped inventory endpoints (and optionally enriched receipt read projections) can report real `remaining`, `damaged`, `returned`, and `expired` quantities from `InventoryBatch`/`StockMovement`, while keeping `quantity_sold` & settlement values explicitly pending Phase 7–8 (or derived strictly from `sale_deduction` movements once POS writes them).
5. **Product Catalog (`Product` & `ProductRepository`):**
   - `ProductRepository` provides `get_by_id_with_aliases`, `list_products`, and `find_products_matching_term` strictly scoped to `store_id`.
   - `Product` enforces `ondelete="RESTRICT"` on `consignment_receipt_items` and `supplier_products`, and uses soft deactivation (`status = 'inactive'`), preserving historical batch referential integrity.
6. **Supplier QR (`app/integrations/supplier_qr/`):**
   - Strictly isolated opaque `KULAKAN:SUPPLIER:V1:{id}` format with EMVCo/QRIS rejection and DB-level single-active-QR uniqueness (`20261204_0004`). Phase 6 requires **zero changes** to Supplier QR.

---

## 5. Existing Stock Mechanism & Safe Migration Strategy

- **Does `products` have a stock column?** **NO.** Verified directly in [`backend/app/db/models/product.py`](../../backend/app/db/models/product.py) and [`backend/app/modules/products/schemas.py`](../../backend/app/modules/products/schemas.py).
- **Does consignment confirmation currently mutate stock?** **NO.** Confirmation only transitions `inventory_posting_status` to `'pending_inventory'` and sets `inventory_batch_key`.
- **Is there an existing `StockMovement` or `InventoryBatch` implementation?** **NO.** `backend/app/modules/inventory/__init__.py` is a 1-line docstring placeholder.
- **Migration Strategy (Zero Data Fabrication):**
  - Because there is **no legacy aggregate stock column** on `products`, there is zero dual-source-of-truth conflict and no need to fabricate synthetic origin batches for old product stock.
  - Phase 6 will keep `products` free of any mutable `stock_quantity` column; product-level stock totals must always be aggregated deterministically from `inventory_batches.remaining_quantity` (or queryable views/summaries scoped by `store_id`).
  - For any existing `ConsignmentReceipt` rows already in `status = 'confirmed'` and `inventory_posting_status = 'pending_inventory'` when Phase 6.2 deploys, an explicit idempotent `post_confirmed_receipt(receipt_id)` operation can create their corresponding `InventoryBatch` + inbound `StockMovement` rows and transition `inventory_posting_status` to `'posted'` inside a single atomic transaction without duplicating batches.

---

## 6. Documentation vs. Actual Code Discrepancies Found

Per Global Instructions §1, the following discrepancies between existing documentation and actual repository code were identified (not edited in 6.0):

1. **`docs/architecture/supplier-consignment.md` lags Phase 5.5 remediations:**
   - Lists `20261204_0003` as the latest migration and omits `20261204_0004` (`uq_supplier_qr_identities_one_active_per_supplier`).
   - Does not reflect Phase 5.5 behavior where a non-approver (`store_admin`) editing an `active` agreement reverts `status` to `pending_approval` and clears `approved_by`/`approved_at`.
   - Does not document Phase 5.5 receipt validation tightening: mandatory active `SupplierProduct` link, duplicate `(product_id, batch_reference)` rejection, `expiration_date < receipt_date` rejection, `received_at > now + 24h` rejection, and `consignment_receipt.updated` audit logging.
   - Does not document that cross-store QR scans now return `404` (indistinguishable from unknown QR) rather than `403`, or that `PATCH /suppliers/{id}` with `cooperation_status="inactive"` now automatically revokes the active QR.
2. **`backend/README.md` migration summary (§13):**
   - References migrations `20261204_0001` through `20261204_0003`, omitting `20261204_0004` and the new `tests/integration/test_phase55_regressions.py` test file.
3. **`backend/pyproject.toml` pytest marker description:**
   - Line 40 defines `integration: tests requiring live external services such as Supabase PostgreSQL`, whereas Phases 4–5.5 integration API tests (`test_product_api.py`, `test_supplier_api.py`, `test_consignment_api.py`, `test_phase55_regressions.py`) are marked `@pytest.mark.integration` yet run offline against in-memory SQLite (only `test_database_integration.py` requires live Supabase via `RUN_DB_INTEGRATION_TESTS=true`).

---

## 7. Missing Requirements (PRD Gap Analysis for Phase 6)

| PRD Req | Priority | Required Capability | Current Status | Needed in Phase 6 |
| :--- | :---: | :--- | :--- | :--- |
| **`FR-024`** | P0 | Batch Inventory Recording (batch ID, product, supplier/source, received date, initial qty, remaining qty, nullable expiry date, batch status) | Missing (`inventory/` empty) | **6.1** `InventoryBatch` ORM + migration + **6.2** receipt-to-batch posting + **6.6** read APIs |
| **`FR-025`** | P0 | Expiry Monitoring (near-expiry detection, expired detection, configurable notification threshold, `NULL` expiry never fabricated) | Missing (only receipt-level `expiration_status` exists) | **6.5** `ExpiryMonitoringService` + centralized policy & configurable threshold + **6.6** query APIs |
| **`FR-026`** | P0 | FEFO Stock Allocation (nearest expiry first, expired excluded from normal sales, tie-break by received date + stable ID, multi-batch split) | Missing | **6.4** `FEFOAllocationService` separating read-only planning from atomic idempotent consumption |
| **`FR-027`** | P0 | Inventory Adjustment (damaged, returned, expired, physical stock correction with traceable reasons & actor) | Missing | **6.3** `StockMovementService` & `InventoryAdjustmentService` + **6.6** adjustment endpoint |
| **`PRD 16.3 #3`** | P0 | Separate store-owned stock vs. consignment stock | Missing | **6.1** `ownership_type` / `source_type` (`consignment` vs `store_owned`) + nullable `supplier_id` on `InventoryBatch` |
| **`FR-017` / `FR-018`** | P0 / P1 | Supplier inventory tracking by batch & supplier | Handoff placeholders (`null`) | **6.2–6.6** real batch & movement visibility strictly scoped to `actor.supplier_id` |
| **`FR-037`** | P0 | Activity logging for receiving & stock adjustments | `AuditService` ready | Wire `inventory_batch.*` / `inventory_adjustment.*` / `inventory_allocation.*` events via `AuditService` |
| **`FR-038`** | P0 | Transaction integrity & idempotency (no double deduction or double inbound posting) | Ready pattern | Unique `idempotency_key` on `StockMovement` + unique receipt-item link on `InventoryBatch` + row locking |

---

## 8. Proposed Phase 6 Implementation Structure (Aligned with Existing Monolith)

```text
backend/
├── app/
│   ├── db/models/
│   │   ├── inventory_batch.py          # (6.1) InventoryBatch ORM model
│   │   ├── stock_movement.py           # (6.1) Append-only StockMovement ORM model
│   │   └── __init__.py                 # Export InventoryBatch, StockMovement
│   ├── modules/inventory/
│   │   ├── __init__.py
│   │   ├── policy.py                   # (6.1/6.4/6.5) Centralized configurable business rules (timezone, expiry cutoff, null-expiry order, default threshold)
│   │   ├── exceptions.py               # (6.1+) Domain exceptions subclassing AppException
│   │   ├── schemas.py                  # (6.1–6.6) Pydantic v2 request/response & FEFO plan DTOs
│   │   ├── repository.py               # (6.1+) Store/supplier-scoped queries, FEFO ordering, PostgreSQL FOR UPDATE locking helper
│   │   ├── receiving_service.py        # (6.2) Idempotent ConsignmentReceipt -> InventoryBatch + inbound StockMovement
│   │   ├── movement_service.py         # (6.3) Append-only StockMovement ledger + atomic batch mutation primitive
│   │   ├── adjustment_service.py       # (6.3) Damaged / returned / expired / physical correction adjustments
│   │   ├── fefo_service.py             # (6.4) Plan (read-only) + Consume (atomic, locked, idempotent, verified-payment gated)
│   │   ├── expiry_service.py           # (6.5) Near-expiry & expired detection (decoupled from Phase 12 notifications)
│   │   └── service.py                  # Facade aggregating inventory services
│   └── api/v1/endpoints/
│       └── inventory.py                # (6.6) /api/v1/inventory/* routes (never exposes direct remaining_quantity overwrite)
├── migrations/versions/
│   └── 20261205_0005_phase6_inventory_batches_and_stock_movements.py  # (6.1) Chained on 20261204_0004
└── tests/
    ├── unit/
    │   ├── test_inventory_models.py    # (6.1)
    │   ├── test_stock_movements.py     # (6.3)
    │   ├── test_fefo_engine.py         # (6.4)
    │   └── test_expiry_monitoring.py   # (6.5)
    └── integration/
        ├── test_receiving_inventory.py # (6.2)
        └── test_inventory_api.py       # (6.6–6.7)
```

**Planned Integration with `ConsignmentReceiptService` (Subphase 6.2):**
- Inside `ConsignmentReceiptService.confirm_receipt`, within the **same database transaction** as the atomic `draft -> confirmed` transition, invoke `InventoryReceivingService.post_confirmed_receipt_in_tx(...)` so that:
  1. Each `ConsignmentReceiptItem` creates exactly one `InventoryBatch` keyed by unique `consignment_receipt_item_id` (and `source_batch_key = item.inventory_batch_key`).
  2. Each created batch appends an inbound `StockMovement` (`quantity_before=0`, `quantity_change=+qty`, `quantity_after=qty`, `idempotency_key=f"receipt_in:{item.id}"`).
  3. `receipt.inventory_posting_status` transitions atomically to `'posted'`.
  4. Any failure rolls back confirmation, batches, movements, and staged `AuditLog` entries together (zero partial state).
- A separate idempotent `post_confirmed_receipt` entry point can also handle any pre-existing `'pending_inventory'` confirmed receipts cleanly.

---

## 9. Potential Conflicts & Technical Risks

| Risk ID | Severity | Area | Finding & Mitigation |
| :--- | :---: | :--- | :--- |
| **RISK-01** | **HIGH** | Timezone / Calendar Date Drift (Reproduced in Baseline) | **Reproduced failure:** At `2026-12-05 02:37 +08:00` (`2026-12-04 18:37 UTC`), `test_receipt_integrity_rules_expiry_duplicates_links_and_future_dates` failed (`201 != 422`) because tests used local `date.today()` (`2026-12-05`) while `receipt_service.py` used `datetime.now(UTC).date()` (`2026-12-04`). For Yogyakarta stores (`Asia/Jakarta`, UTC+7), UTC date lags local business date for 7 hours every morning (00:00–06:59 WIB), risking wrong expiry cutoffs and false acceptance of expired deliveries. **Mitigation:** Fix test/service date alignment and centralize business timezone in `inventory/policy.py` (default configurable via `Settings` / per-store setting). |
| **RISK-02** | **MEDIUM** | Quantity Type (`Integer` vs. `Numeric/Decimal`) | Phase 5 `ConsignmentReceiptItem.quantity` is `Integer > 0` (rejecting floats). Global Instructions §3 notes using `Decimal`/numeric if units support fractions. **Mitigation:** Confirm with stakeholder in `phase-6-inventory-policy.md` before 6.1 whether quantities are integer-only or `Numeric(12, 3)` (`Decimal`) from day one (noting `Numeric(12, 3)` accepts `Decimal(item.quantity)` from Phase 5 without altering Phase 5 schemas). |
| **RISK-03** | **MEDIUM** | Store-Owned vs. Consignment Stock (`PRD 16.3 #3`) | PRD explicitly requires distinguishing store-owned stock from consignment stock. Designing `InventoryBatch.supplier_id` or `consignment_receipt_item_id` as `NOT NULL` would break direct store purchases (OCR purchase receipts in later phases). **Mitigation:** Make `supplier_id`, `consignment_receipt_id`, and `consignment_receipt_item_id` nullable on `InventoryBatch`, paired with a check-constrained `source_type` (`consignment` vs. `store_owned`) enforcing `supplier_id IS NOT NULL` when `source_type = 'consignment'`. |
| **RISK-04** | **MEDIUM** | SQLite vs. PostgreSQL Concurrency Locking | PostgreSQL supports `SELECT ... FOR UPDATE` row locks for FEFO consumption; SQLite ignores `FOR UPDATE` and uses database-level write locks. **Mitigation:** Use `with_for_update()` when dialect is PostgreSQL **plus** atomic guarded `UPDATE inventory_batches SET remaining_quantity = remaining_quantity - :qty WHERE id = :id AND remaining_quantity >= :qty` (checking `rowcount == 1`) + `CheckConstraint("remaining_quantity >= 0")` so both PostgreSQL and SQLite prevent negative stock / overselling. |
| **RISK-05** | **MEDIUM** | Confirmed Receipt Cancellation After Posting | `receipt_service.py` line 574 already blocks `cancel_receipt` when `inventory_posting_status == 'posted'`. Once 6.2 transitions confirmed receipts directly to `'posted'`, any Phase 5 test expecting cancellation of a *confirmed* receipt would need review (verified: existing Phase 5 tests only cancel `draft` receipts, so no existing test breaks; confirm policy for reversing posted receipts via inventory adjustment instead). |
| **RISK-06** | **LOW** | AuditLog Action Length & Metadata | `AuditLog.action` and `entity_type` are `String(64)`. All Phase 6 action names (e.g., `inventory_batch.created`, `inventory_adjustment.recorded`, `inventory_fefo.consumed`) must stay `<= 64` chars and omit secrets/PII. |
| **RISK-07** | **LOW** | Live Supabase Migration Verification | Live Supabase DB credentials are not present in this workspace; migrations `0001`–`0004` (and upcoming `0005`) are verified via SQLite upgrade/downgrade/metadata parity and offline PostgreSQL DDL (`alembic upgrade head --sql`), while live Supabase application remains `NOT VERIFIED`. |

---

## 10. Unresolved Business Rules

All business rules not definitively specified by the PRD have been recorded in [`../decisions/phase-6-inventory-policy.md`](../decisions/phase-6-inventory-policy.md) with status **`PENDING APPROVAL`**:

1. **`INV-POL-001` — Same-Day Expiry Boundary:** Is a batch with `expiry_date == business_today` still allocatable until end-of-day (`expiry_date < business_today` is expired), or already expired/unallocatable on the calendar date (`expiry_date <= business_today`)?
2. **`INV-POL-002` — Business Timezone Source:** Default `Asia/Jakarta` (WIB, UTC+7) in settings vs. per-store configurable timezone column on `stores` vs. UTC?
3. **`INV-POL-003` — Null Expiry Priority in FEFO:** How should batches with `expiry_date IS NULL` (`not_applicable` vs. `unknown_needs_inspection`) behave during FEFO allocation? Specifically: should `unknown_needs_inspection` batches be blocked/quarantined until inspected or allowed last (`NULLS LAST`), and should `not_applicable` batches sort after dated batches (`NULLS LAST`)?
4. **`INV-POL-004` — Quantity Data Type:** Discrete `Integer` (matching Phase 5 `ConsignmentReceiptItem.quantity`) vs. `Numeric(12, 3)` (`Decimal`) to future-proof fractional units (`kg`/`liter`)?
5. **`INV-POL-005` — Returned Goods Direction (`FR-027`):** Split `returned` explicitly into `supplier_return` (stock-out to supplier, `-qty`) and `customer_return` (stock-in back to shelf/inspection, `+qty`)?
6. **`INV-POL-006` — Inventory Adjustment RBAC:** Allow both `store_owner` and `store_admin` (current `Permission.INVENTORY_MANAGE`), or restrict certain adjustment types (e.g., positive physical corrections / high-value write-offs) to `store_owner`?
7. **`INV-POL-007` — Stock Reservation Interface (Phase 8–9 Prep):** Keep Phase 6 focused on `plan_fefo_allocation` + `consume_fefo_allocation` (payment-verified flag required), reserving reservation table/TTL implementation for Phase 8–9, or reserve an optional `reserved_quantity` placeholder?
8. **`INV-POL-008` — Expiry Monitoring Threshold Storage:** Store default threshold in settings + per-request query override (`threshold_days`), or add a persistent per-store configuration column (`stores.expiry_alert_days`) in migration `0005`?
9. **`INV-POL-009` — Cashier Read Access to Stock:** Keep `cashier` blocked from `/api/v1/inventory/*` admin endpoints (current `ROLE_PERMISSIONS`), or allow `cashier` read-only product stock availability lookup for POS?

---

## 11. Baseline Test & Quality Verification Results

Executed read-only from `backend/` on `2026-12-05 02:37 +08:00` (`2026-12-04 18:37 UTC`) with zero source changes:

| Check | Command | Result | Details |
| :--- | :--- | :---: | :--- |
| Ruff Lint | `.\.venv\Scripts\ruff.exe check .` | **PASS** | `All checks passed!` |
| Ruff Format | `.\.venv\Scripts\ruff.exe format --check .` | **PASS** | `142 files already formatted` |
| Alembic Head | `.\.venv\Scripts\alembic.exe heads` | **PASS** | `20261204_0004 (head)` |
| Alembic History | `.\.venv\Scripts\alembic.exe history` | **PASS** | Clean linear chain `<base> -> 0001 -> 0002 -> 0003 -> 0004 (head)` |
| Pytest Full Suite | `.\.venv\Scripts\pytest.exe -v` | **FAIL (1 timezone bug)** | **`93 passed, 1 failed, 1 skipped, 1 warning`** (`95` collected, `43.25s`) |
| Live Supabase Integration | `test_live_supabase_readiness_endpoint` | **SKIPPED / NOT VERIFIED** | Skipped because `RUN_DB_INTEGRATION_TESTS` is not enabled and live Supabase credentials are not configured |

### Baseline Failure Detail (Not Modified in Subphase 6.0)
- **Test:** `tests/integration/test_phase55_regressions.py::test_receipt_integrity_rules_expiry_duplicates_links_and_future_dates` (line 212)
- **Observed:** `AssertionError: assert 201 == 422`
- **Root Cause:** Test computed `expiration_date = (date.today() - timedelta(days=1)).isoformat()` using local OS date (`2026-12-05 - 1d = 2026-12-04`), while `ConsignmentReceiptService.create_receipt` defaulted `received_at = datetime.now(UTC)` (`2026-12-04T18:37:33+00:00`, UTC date `2026-12-04`), so `expiration_date (2026-12-04) < receipt_date (2026-12-04)` evaluated to `False`.
- **Action Plan:** Resolve cleanly in Subphase 6.1/6.2 alongside the centralized store timezone policy (`INV-POL-002`) so both tests and production expiry checks operate deterministically regardless of server vs. local midnight boundary.
