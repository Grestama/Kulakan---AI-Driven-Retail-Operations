# Kulakan Phase 4 — Product Catalog & Alias Management Architecture

**Status:** Implemented (Backend Phase 4)  
**PRD References:** `FR-003` (Product Registration, P0), `FR-004` (Product Alias Management, P0), Section 15.1–15.4 (Data Requirements & Data Management).

---

## 1. Overview & Architectural Principles

The Product Catalog module establishes the deterministic store-scoped catalog truth source for Kulakan:
- **Catalog Truth Source:** Product identities, units, categories, statuses, and selling prices reside exclusively in PostgreSQL (`products`, `product_aliases`). AI modules never invent product identities or set selling prices.
- **Modular Monolith Placement:** HTTP serialization in [`app/api/v1/endpoints/products.py`](../../backend/app/api/v1/endpoints/products.py), business logic/repository/validators in `app/modules/products/`, relational ORM definitions in `app/db/models/`, and transactional audit persistence in [`app/modules/audit/service.py`](../../backend/app/modules/audit/service.py).

---

## 2. Database Models & Schema (`20261204_0002`)

### A. `products` (`Product`)
- **Primary Key:** `id` (`UUID`)
- **Store Ownership:** `store_id` (`UUID` FK -> `stores.id`, `ON DELETE RESTRICT`, indexed)
- **Catalog Attributes:** `name` (`String(200)`), `normalized_name` (`String(200)`, indexed), `category` (`String(100)`, indexed), `unit` (`String(50)`), `sale_price` (`Numeric(12, 2)`, never float), `status` (`active` | `inactive`, indexed), `shelf_life_days` (nullable `Integer`)
- **Audit Columns:** `created_at`, `updated_at`, `created_by`, `updated_by`
- **Constraints & Indexes:**
  - `ck_products_valid_status`: `status IN ('active', 'inactive')`
  - `ck_products_non_negative_sale_price`: `sale_price >= 0`
  - `ck_products_positive_shelf_life_days`: `shelf_life_days IS NULL OR shelf_life_days > 0`
  - `uq_products_store_id_normalized_name`: unique `(store_id, normalized_name)`
  - Composite indexes: `ix_products_store_id_status`, `ix_products_store_id_category`, `ix_products_store_id_normalized_name`

### B. `product_aliases` (`ProductAlias`)
- **Primary Key:** `id` (`UUID`)
- **Parent Product:** `product_id` (`UUID` FK -> `products.id`, `ON DELETE RESTRICT`, indexed)
- **Attributes:** `alias` (`String(200)`), `normalized_alias` (`String(200)`, indexed), `is_active` (`Boolean`, default `true`, indexed), `created_by`, `created_at`, `updated_at`
- **Constraints & Indexes:**
  - `uq_product_aliases_product_id_normalized_alias`: unique `(product_id, normalized_alias)` — prevents duplicates on the **same** product while allowing different products in the same store to carry an ambiguous alias.
  - Composite index: `ix_product_aliases_product_id_is_active`

### C. `audit_logs` (`AuditLog` — Minimal Phase 4 Foundation)
- **Columns:** `id`, `store_id`, `actor_id`, `action`, `entity_type`, `entity_id`, `metadata_json` (`JSON`), `created_at`
- **Scope Note:** Minimal transactional audit trail for critical domain events (`FR-037` prep). Full audit query/export APIs belong to a later phase.

---

## 3. Data Validation, Category/Unit Design, Status & Shelf-Life Semantics

Implemented in [`backend/app/modules/products/validators.py`](../../backend/app/modules/products/validators.py):
- **Category & Unit Representation:** Stored directly as validated trimmed display strings on `products` (`MAX_CATEGORY_LENGTH=100`, `MAX_UNIT_LENGTH=50`) rather than premature master tables, matching PRD requirements cleanly. Case-insensitive filtering uses `func.lower(Product.category)`.
- **Selling Price (`NUMERIC(12, 2)` / `Decimal`):** Rejects `bool`, `NaN`, `Infinity`, `< 0`, `> 9999999999.99`, and `> 2` decimal places; quantizes to `0.01`.
- **Product Status:** Products are created `active` and deactivated softly (`inactive`) via `POST /api/v1/products/{product_id}/deactivate` so future transactional/consignment references are never broken.
- **Shelf Life vs. Batch Expiry:** `shelf_life_days` is strictly **product-level metadata** (optional `None` or integer `1..3650`). Actual expiration dates belong to inventory batches (`InventoryBatch`) in a future phase and are **never** auto-assigned here without a verified receiving date.

---

## 4. Deterministic Alias Normalization & Ambiguity Preservation (`FR-004`)

- **Normalization (`normalize_catalog_text`):** Strips leading/trailing whitespace, collapses repeated internal whitespace to a single space, applies Unicode `NFC`, and lowercases (`"  Bakpia   Original "` -> `"bakpia original"`). Original display text is preserved intact.
- **No AI/Fuzzy Invention:** No LLM/ASR/fuzzy matching is performed in Phase 4. `"Bakpia Cokelat"` and `"Bakpia Original"` always remain separate catalog items.
- **Ambiguity Preservation:** If `"Bakpia Original"` and `"Bakpia Cokelat"` both register alias `"Bakpia"`:
  - `create_alias` succeeds and reports `has_ambiguous_matches=True` with `ambiguous_product_ids`.
  - `GET /api/v1/products/lookup?q=bakpia` returns `match_status="ambiguous"`, `is_ambiguous=True`, `candidate_count=2`, and both candidate objects so future Voice AI / POS UI can prompt the cashier for confirmation.

---

## 5. RBAC Permissions & Tenant Isolation

Enforced via Phase 3 [dependencies.py](../../backend/app/core/security/dependencies.py) and [permissions.py](../../backend/app/core/security/permissions.py):

| Role | `products:read` | `products:manage` | Visibility & Scope |
| :--- | :---: | :---: | :--- |
| `store_owner` | ✓ | ✓ | Full active & inactive products/aliases in **own** `store_id` only. |
| `store_admin` | ✓ | ✓ | Full active & inactive products/aliases in **own** `store_id` only. |
| `cashier` | ✓ | — | Active products & active aliases in **own** `store_id` only; inactive queries & mutations return `403`. |
| `supplier` | — | — | `403 Forbidden` (supplier-scoped product data deferred to Phase 5). |
| `system_admin` | — | — | `403 Forbidden` (no automatic tenant catalog bypass). |

Every query scopes by `store_id` from verified `AuthContext`; cross-store IDs and mismatched client `store_id` query/body overrides return `403`. Aliases inherit their parent product's `store_id` and validate `(alias_id, product_id)` ownership (`404` on mismatch).

---

## 6. REST API Endpoints (`/api/v1/products`)

| Method & Path | Permission | Purpose |
| :--- | :--- | :--- |
| `POST /api/v1/products` | `products:manage` | Register a product (`201 Created`). |
| `GET /api/v1/products` | `products:read` | List with `search`, `category`, `status`, `sort_by`, `sort_order`, `offset`, `limit`. |
| `GET /api/v1/products/lookup` | `products:read` | Deterministic exact/alias lookup (`q=...`) returning `no_match`/`exact`/`ambiguous`. |
| `GET /api/v1/products/{product_id}` | `products:read` | Fetch product details + aliases. |
| `PATCH /api/v1/products/{product_id}` | `products:manage` | Update permitted fields (supports `shelf_life_days: null`). |
| `POST /api/v1/products/{product_id}/deactivate` | `products:manage` | Softly deactivate product. |
| `GET /api/v1/products/{product_id}/aliases` | `products:read` | List product aliases (`include_inactive` for owner/admin). |
| `POST /api/v1/products/{product_id}/aliases` | `products:manage` | Add alias (`201 Created`) + ambiguity metadata. |
| `PATCH /api/v1/products/{product_id}/aliases/{alias_id}` | `products:manage` | Rename/update alias on owning product. |
| `POST /api/v1/products/{product_id}/aliases/{alias_id}/deactivate` | `products:manage` | Softly deactivate alias. |

### Example `POST /api/v1/products`
```json
// Request
{
  "name": "Bakpia Original",
  "category": "Oleh-Oleh",
  "unit": "kotak",
  "sale_price": "35000.00",
  "shelf_life_days": 7,
  "aliases": ["Bakpia ori", "Bakpia kacang hijau"]
}
```
```json
// Response (201 Created)
{
  "id": "b62f8c7a-...",
  "store_id": "11111111-...",
  "name": "Bakpia Original",
  "normalized_name": "bakpia original",
  "category": "Oleh-Oleh",
  "unit": "kotak",
  "sale_price": "35000.00",
  "status": "active",
  "shelf_life_days": 7,
  "aliases": [
    { "id": "...", "alias": "Bakpia ori", "normalized_alias": "bakpia ori", "is_active": true }
  ]
}
```

### Example `GET /api/v1/products/lookup?q=bakpia` (Ambiguous)
```json
{
  "query": "bakpia",
  "normalized_query": "bakpia",
  "match_status": "ambiguous",
  "is_ambiguous": true,
  "candidate_count": 2,
  "candidates": [
    { "id": "...", "name": "Bakpia Cokelat", "sale_price": "38000.00" },
    { "id": "...", "name": "Bakpia Original", "sale_price": "35000.00" }
  ]
}
```

---

## 7. Migrations & Testing Commands

From `backend/`:
```powershell
# Offline Alembic checks
$env:DATABASE_URL="postgresql+psycopg://postgres:pw@localhost:5432/kulakan"
.\.venv\Scripts\alembic.exe heads
.\.venv\Scripts\alembic.exe history
.\.venv\Scripts\alembic.exe upgrade head --sql

# Lint, formatting & full test suite
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\pytest.exe -v
```
