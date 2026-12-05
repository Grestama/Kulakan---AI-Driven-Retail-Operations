# Kulakan Phase 5 — Supplier & Consignment Management Architecture

**Status:** Implemented (Backend Phase 5)  
**PRD References:** `FR-013` (Supplier Registration & Management, P0), `FR-014` (Unique Supplier QR Code, P0), `FR-015` (Supplier QR Scanning, P0), `FR-016` (Digital Consignment Receipt Creation, P0), `FR-017` (Supplier Inventory Tracking Foundation, P0), `FR-018` (Supplier Sales Transparency Foundation, P1), Section 7, Section 15.1–15.4, Section 18.

---

## 1. Overview & Strict Scope Boundaries

Phase 5 builds the store-scoped supplier registry, cryptographic Supplier QR workflow, consignment agreements, digital consignment receipts, and supplier-specific read portal while keeping strict boundaries ahead of Phase 6+:
- **Modular Monolith Placement:** HTTP endpoints live in [`app/api/v1/endpoints/suppliers.py`](../../backend/app/api/v1/endpoints/suppliers.py), [`supplier_qr.py`](../../backend/app/api/v1/endpoints/supplier_qr.py), and [`consignment.py`](../../backend/app/api/v1/endpoints/consignment.py); business modules live in `app/modules/suppliers/` and `app/modules/consignment/`; pure QR rendering & QRIS separation lives in `app/integrations/supplier_qr/`.
- **Zero Fabricated Metrics:** Phase 5 records **received consignment quantities and batch prep metadata**. Downstream quantities (`quantity_sold`, `quantity_returned`, `quantity_damaged`, `quantity_remaining`), settlement payouts, and inventory batches remain explicit `null` / `pending_inventory` integration boundaries until Phase 6 (Inventory & FEFO), Phase 7 (POS), and Phase 8 (Settlement & Reporting) are built.

---

## 2. Database Models & Migration (`20261204_0003`)

Chained on `20261204_0002` with reversible `downgrade()`:

1. **`suppliers` (`Supplier`):** Store-scoped partner record (`store_id` FK -> `stores.id`, unique store `supplier_code`, normalized `name`, contact fields, `cooperation_status` in `active`/`suspended`/`inactive`, 1-to-1 nullable unique `user_id` FK -> `users.id`, cached active `qr_code_id` & `qr_is_active`, audit columns).
2. **`supplier_qr_identities` (`SupplierQRIdentity`):** Append/revoke identity history (`store_id`, `supplier_id`, globally unique opaque `qr_code_id`, `payload_version='V1'`, `is_active`, `issued_at`, `issued_by`, `revoked_at`, `revoked_by`, `revoked_reason`).
3. **`supplier_products` (`SupplierProduct`):** Store-consistent catalog mapping (`store_id`, `supplier_id`, `product_id`, unique `(supplier_id, product_id)`, `relationship_status` in `active`/`inactive`, optional `notes`). Multiple suppliers in the same store may supply the same `Product`.
4. **`consignment_agreements` (`ConsignmentAgreement`):** Structured agreement with store-unique `agreement_number`, `terms_summary`, extensible `terms_data` (`JSONB` on PostgreSQL via `with_variant(JSON(), ...)`, never forcing a single fake storewide rate), `effective_from`/`effective_until` (`effective_until >= effective_from`), lifecycle `status` (`draft`, `pending_approval`, `active`, `suspended`, `expired`, `terminated`), `version`, approval & termination tracking.
5. **`consignment_receipts` (`ConsignmentReceipt`):** Digital receiving header with store-unique `receipt_number`, `supplier_id`, `agreement_id`, `received_at`, `status` (`draft`, `confirmed`, `cancelled`), `inventory_posting_status` (`not_applicable`, `pending_inventory`, `posted`), cancellation & confirmation metadata.
6. **`consignment_receipt_items` (`ConsignmentReceiptItem`):** Receipt line items with `line_number` unique per receipt, positive `quantity`, immutable catalog snapshots (`product_name_snapshot`, `unit_snapshot`), optional `batch_reference`, explicit `expiration_status` (`known`, `unknown_needs_inspection`, `not_applicable`) enforced by database check constraint, `requires_expiry_inspection`, and Phase 6 `inventory_batch_key`.

---

## 3. Unique Supplier QR vs. Payment QRIS (`FR-014`, `FR-015`)

Implemented in [`app/integrations/supplier_qr/`](../../backend/app/integrations/supplier_qr/):
- **Payload Format:** `KULAKAN:SUPPLIER:V1:{qr_code_id}` where `{qr_code_id}` is generated with `secrets.token_urlsafe(24)` (opaque random identifier containing zero PII, DB secrets, or payment keys).
- **On-Demand Rendering:** `segno` generates UTF-8 inline SVG (`svg_image`) and base64 PNG data URI (`png_data_uri`) directly on demand rather than storing redundant binary blobs.
- **QRIS Separation:** `parse_supplier_qr_payload` explicitly detects EMVCo / Indonesian QRIS and Midtrans payment strings (`000201...ID.CO/QRIS/5802ID`, `QRIS:`, `MIDTRANS`) and rejects them with HTTP `422` (`INVALID_SUPPLIER_QR_PAYLOAD`).
- **Lifecycle Controls:**
  - `POST /api/v1/suppliers/{supplier_id}/qr/generate` creates (or idempotently returns) the active QR; passing `{"force_regenerate": true}` revokes the previous active identity cleanly and issues a fresh `qr_code_id`.
  - `POST /api/v1/suppliers/{supplier_id}/qr/revoke` (`store_owner` only) immediately revokes the active QR; revoked or deactivated supplier scans return `409 Conflict`.
  - `POST /api/v1/suppliers/qr/scan` returns safe non-PII `SupplierSummaryResponse` (`id`, `store_id`, `supplier_code`, `name`, `cooperation_status`, `qr_is_active`).

---

## 4. Consignment Agreement & Digital Receipt Workflows (`FR-016`)

### Consignment Agreements
- New agreements always start in `draft` or `pending_approval` (never pre-approved).
- Updating terms (`PATCH /agreements/{id}`) increments `version` and persists `previous_version`, `new_version`, field-level `changes` (`old` vs `new`), and optional `change_reason` inside `audit_logs` (`consignment_agreement.updated`).
- Activation requires `agreements:approve` (`POST /agreements/{id}/approve`, held exclusively by `store_owner`).

### Digital Consignment Receipts
- Creating a receipt validates active supplier cooperation status, active approved agreement whose `[effective_from, effective_until]` window covers `received_at`, active store products, and positive non-boolean quantities.
- **Expiration Semantics:**
  - `known` -> requires non-null `expiration_date`, `requires_expiry_inspection = false`.
  - `unknown_needs_inspection` -> `expiration_date` must be `null`, `requires_expiry_inspection = true` (prevents fabricated default dates per PRD).
  - `not_applicable` -> `expiration_date` must be `null`, `requires_expiry_inspection = false`.
- **Atomic Confirmation & Immutability:** `POST /consignment/receipts/{id}/confirm` executes an atomic SQL compare-and-set transition (`WHERE id = ... AND status = 'draft'`), populates deterministic `inventory_batch_key` (`RCP:{receipt_id}:ITEM:{item_id}`), and sets `inventory_posting_status = 'pending_inventory'`. Duplicate confirmations and post-confirm `PATCH` edits fail with `409 Conflict`.

---

## 5. RBAC, Tenant Isolation & Controlled 1-to-1 Supplier Linkage

| Role | Suppliers CRUD | QR Generate / Scan | QR Revoke | Agreements Approve | Receipts Confirm | Scope |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `store_owner` | Full | Full | Full | Full | Full | Own `store_id` only (`+ /account` provisioning). |
| `store_admin` | Full | Full | `403` | `403` | Full | Own `store_id` only; no owner-only approvals/revokes. |
| `cashier` | `403` | `403` | `403` | `403` | `403` | POS & catalog read only. |
| `supplier` | Own read (`me`) | Own `GET /qr` | `403` | `403` | `403` | Strictly own `supplier_id`, own agreements, **confirmed** receipts only. |
| `system_admin` | `403` | `403` | `403` | `403` | `403` | Platform admin only; zero private tenant data bypass. |

- Linked `supplier` login accounts are resolved in [`get_current_auth_context`](../../backend/app/core/security/dependencies.py) via `Supplier.user_id == user.id`, populating `AuthContext.supplier_id` and `AuthContext.store_id` when the owning store is active. Unlinked `supplier` accounts receive `403`.

---

## 6. REST Endpoints Summary

### Suppliers & Supplier QR (`/api/v1/suppliers`)
- `GET /api/v1/suppliers/me` — Linked supplier's own profile.
- `POST /api/v1/suppliers`, `GET /api/v1/suppliers`, `GET /api/v1/suppliers/{supplier_id}`, `PATCH /api/v1/suppliers/{supplier_id}`, `POST /api/v1/suppliers/{supplier_id}/deactivate`
- `POST /api/v1/suppliers/{supplier_id}/account` — Store Owner 1-to-1 supplier login linkage/provisioning.
- `POST /api/v1/suppliers/{supplier_id}/products`, `GET /api/v1/suppliers/{supplier_id}/products`, `DELETE /api/v1/suppliers/{supplier_id}/products/{product_id}`, `POST /api/v1/suppliers/{supplier_id}/products/{product_id}/deactivate`
- `POST /api/v1/suppliers/qr/scan`, `POST /api/v1/suppliers/{supplier_id}/qr/generate`, `GET /api/v1/suppliers/{supplier_id}/qr`, `POST /api/v1/suppliers/{supplier_id}/qr/revoke`

### Consignment Agreements & Receipts (`/api/v1/consignment`)
- `POST /api/v1/consignment/agreements`, `GET /api/v1/consignment/agreements`, `GET /api/v1/consignment/agreements/{agreement_id}`, `PATCH /api/v1/consignment/agreements/{agreement_id}`, `POST /api/v1/consignment/agreements/{agreement_id}/approve`, `POST /api/v1/consignment/agreements/{agreement_id}/terminate`
- `POST /api/v1/consignment/receipts`, `GET /api/v1/consignment/receipts`, `GET /api/v1/consignment/receipts/{receipt_id}`, `PATCH /api/v1/consignment/receipts/{receipt_id}`, `POST /api/v1/consignment/receipts/{receipt_id}/confirm`, `POST /api/v1/consignment/receipts/{receipt_id}/cancel`

---

## 7. Migrations & Testing Commands

From `backend/`:
```powershell
$env:DATABASE_URL="postgresql+psycopg://postgres:pw@localhost:5432/kulakan"
.\.venv\Scripts\alembic.exe heads
.\.venv\Scripts\alembic.exe history
.\.venv\Scripts\alembic.exe upgrade head --sql

.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\pytest.exe -v
```
