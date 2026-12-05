# Kulakan Phase 8 — POS & Transaction Engine Architecture

**Status:** Implemented (Backend Phase 8)  
**PRD References:** `FR-008` (Automatic Cart Generation, P0), `FR-009` (Cart Editing and Confirmation, P0), `FR-026` (FEFO Allocation Integration), `FR-037` (Activity Logging), `FR-038` (Transaction Integrity), Section 9.1, Section 15.1–15.4, Section 16.1–16.3, Section 18.4, Section 22.5.3.

---

## 1. Core Architectural Principle

**Cart is not an order; order is not a payment; payment is not verified until the backend validates it with the payment gateway (Phase 9).**

- **Unified Entity Model (`sales` + `sale_items`):** Carts are represented by `Sale` records in `draft` or `awaiting_confirmation` status with `transaction_number = NULL`, avoiding duplicate cart tables while preserving foreign keys, snapshots, and audit traceability.
- **Deterministic Catalog Pricing:** Every `SaleItem.unit_price_snapshot` is retrieved strictly from `products.sale_price` (`Numeric(12, 2)`, `Decimal`, zero floating-point math). Client, Voice AI, NLU, or LLM price inputs are rejected (`extra="forbid"`).
- **Zero Premature Stock Mutation:** Cart editing, stock validation, and order confirmation (`awaiting_payment`) **never** decrement `InventoryBatch.remaining_quantity` and **never** emit `StockMovement`. All availability checks invoke Phase 6 `FEFOAllocationService.plan_allocation` (read-only).

---

## 2. Database Schema (`20261205_0006`)

### `sales` (`Sale`)
- Primary & tenant keys: `id` (`UUID`), `store_id` (`FK -> stores.id RESTRICT`), `cashier_id` (`FK -> users.id RESTRICT`).
- Order identity & lifecycle: `transaction_number` (nullable `String(64)`, globally unique partial index `WHERE transaction_number IS NOT NULL`, `KUL-ORD-YYYYMMDD-XXXXXXXX` assigned only upon confirmation), `status` (`draft`, `awaiting_confirmation`, `awaiting_payment`, `paid`, `failed`, `expired`, `cancelled`), `input_source` (`manual`, `voice`, `mixed`), `transaction_date`.
- Financial totals: `subtotal` (`Numeric(12, 2)`), `grand_total` (`Numeric(12, 2)`), `currency` (`IDR`), `pricing_snapshot_at`.
- Confirmation, cancellation & idempotency: `confirmed_by`, `confirmed_at`, `cancelled_by`, `cancelled_at`, `cancellation_reason`, `cart_idempotency_key` (unique per store), `checkout_idempotency_key` (unique per store).
- Phase 9 Payment & Stock boundary columns: `stock_deduction_status` (`not_deducted` | `deducted`, check constraint forbids `deducted` unless `status = 'paid'`), `stock_deducted_at`, `paid_at` (check constraint requires non-null when `status = 'paid'`), `payment_reference`, `payment_method`.

### `sale_items` (`SaleItem`)
- Keys & ordering: `id` (`UUID`), `sale_id` (`FK -> sales.id CASCADE`), `product_id` (`FK -> products.id RESTRICT`), `line_number` (`>= 1`, unique per `sale_id`), unique `(sale_id, product_id)`.
- Immutable snapshots: `product_name_snapshot`, `product_category_snapshot`, `unit_snapshot`, `unit_price_snapshot` (`Numeric(12, 2)`), `quantity` (`Integer > 0`), `subtotal` (`Numeric(12, 2)`), `item_source` (`manual` | `voice`).

---

## 3. Transaction Lifecycle State Machine

```text
draft ──► awaiting_confirmation ──► awaiting_payment ──► paid      (Phase 9 verified webhook only)
  │                │                       │         ──► failed    (Phase 9 payment gateway only)
  │                ▼                       │         ──► expired   (Phase 9 payment gateway only)
  │              draft (edit)              │
  └───────────────┴────────────────────────┴───────────► cancelled (audited, unpaid only)
```

- Direct `draft -> awaiting_payment` is allowed only through the explicit cashier checkout confirmation operation after re-validating products, prices, price drift, and FEFO stock availability.
- Transitioning to `paid`, `failed`, or `expired` is blocked on public POS endpoints and reserved strictly for the Phase 9 payment verification integration contract.

---

## 4. Phase 9 Integration Contract (Payment & Stock Consumption Boundary)

- **Order ID for Midtrans:** `Sale.transaction_number` (25 chars, globally unique, safe within Midtrans' 50-char `order_id` limit).
- **Authoritative Gross Amount:** `Sale.grand_total` frozen upon transition to `awaiting_payment`.
- **Stock Reservation Hook (`StockReservationPort`):** Phase 8 provides a clean interface whose default implementation is a read-only no-op; Phase 9 supplies the concrete reservation/release policy once defined.
- **Verified Settlement & Atomic Stock Consumption (`SalePaymentFinalizationContract`):**
  - Only Phase 9 verified payment handlers may mark `Sale.status = 'paid'` (`paid_at`, `payment_reference`, `payment_method`) and invoke Phase 6 FEFO stock consumption with deterministic per-item idempotency keys (`sale:{sale.id}:item:{item.id}`).
  - Note for Phase 9: Because Phase 6 `FEFOAllocationService.consume_allocation` currently commits per single product, Phase 9 multi-item settlement should wrap multi-line FEFO consumption in a single atomic DB transaction so partial deductions across multi-item orders cannot occur.

---

## 5. REST API Endpoints (`/api/v1/pos`) & RBAC Matrix

| Method & Path | Required Permissions | Roles Allowed | Purpose |
| --- | --- | --- | --- |
| `POST /api/v1/pos/carts` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Create editable manual draft cart (`201 Created`). |
| `POST /api/v1/pos/carts/from-voice` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Create draft cart from Phase 7 Voice AI items after strict DB re-validation (`201 Created`). |
| `GET /api/v1/pos/carts/{cart_id}` | `pos:access`, `sales:read` | `store_owner`, `cashier` | View editable draft cart and live catalog price-drift disclosure. |
| `POST /api/v1/pos/carts/{cart_id}/items` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Add active catalog item (or merge qty) and recalculate totals. |
| `PATCH /api/v1/pos/carts/{cart_id}/items/{item_id}` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Update item quantity and recalculate totals from catalog. |
| `DELETE /api/v1/pos/carts/{cart_id}/items/{item_id}` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Remove item and recalculate totals. |
| `POST /api/v1/pos/carts/{cart_id}/clear` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Clear all items from editable draft cart. |
| `POST /api/v1/pos/carts/{cart_id}/recalculate` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Sync cart items with latest catalog prices and report changes. |
| `POST /api/v1/pos/carts/{cart_id}/validate-stock` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Read-only Phase 6 FEFO availability check (`stock_deducted: false`). |
| `POST /api/v1/pos/carts/{cart_id}/prepare-checkout` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Full pre-confirmation check (`draft` → `awaiting_confirmation`). |
| `POST /api/v1/pos/carts/{cart_id}/confirm` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Explicit cashier confirmation (`awaiting_payment`, unique `KUL-ORD-*`, idempotent, zero stock deduction). |
| `GET /api/v1/pos/sales` | `sales:read` or `reports:read` | `store_owner`, `cashier`, `store_admin` (non-drafts only) | Paginated store-scoped transaction history. |
| `GET /api/v1/pos/sales/{sale_id}` | `sales:read` or `reports:read` | `store_owner`, `cashier`, `store_admin` (non-drafts only) | Transaction detail. |
| `GET /api/v1/pos/sales/{sale_id}/receipt/preview` | `sales:read` or `reports:read` | `store_owner`, `cashier`, `store_admin` (non-drafts only) | Non-final preview receipt (`is_final_payment_proof: false`). |
| `GET /api/v1/pos/sales/{sale_id}/receipt/final` | `sales:read` or `reports:read` | `store_owner`, `cashier`, `store_admin` | Final receipt strictly requiring `status = paid` (`409` otherwise). |
| `POST /api/v1/pos/sales/{sale_id}/cancel` | `pos:access`, `sales:create` | `store_owner`, `cashier` | Audited cancellation for draft or unpaid `awaiting_payment` orders. |

`supplier`, `system_admin`, and cross-store users are strictly denied (`403 Forbidden`) across all `/api/v1/pos/*` endpoints.

