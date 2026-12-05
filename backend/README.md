# Kulakan Backend

Python + FastAPI modular monolith backend for **Kulakan**, completely decoupled from `frontend/` and governed by [`../docs/PRODUCT REQUIREMENT DOCUMENT.pdf`](../docs/PRODUCT%20REQUIREMENT%20DOCUMENT.pdf).

> **Current Scope (Phase 12 — Backend Complete):** Phase 2 core infrastructure + Phase 3 Authentication, RBAC & User Management + Phase 4 Product Catalog & Alias Management + Phase 5 Supplier & Consignment Management (`20261204_0003` + `20261204_0004`) + Phase 6 Inventory & FEFO Engine (`20261205_0005`) + Phase 7 Voice AI Processing + Phase 8 POS & Transaction Engine (`20261205_0006`) + Phase 9 Midtrans Dynamic QRIS Payment Integration (`20261205_0007`) + Phase 10 Vision OCR & Document Processing (`20261205_0008`) + Phase 11 Financial Reporting & Supplier Settlement (`20261205_0009`) + Phase 12 **Operational Dashboard, Notifications & Activity Logging** (`20261205_0010`: `FR-034` read-only operational dashboard at `/api/v1/dashboard/*`, `FR-035` configurable expiry & critical stock alerts + `FR-036` supplier reconciliation alerts at `/api/v1/notifications/*` and `/api/v1/settings/notification` with multi-worker-safe CLI runner `scripts/run_alert_checks.py`, `FR-037` immutable sanitized activity audit trail at `/api/v1/audit-logs*`, and `FR-038` cross-module transaction integrity). Frontend implementation begins in Phase 13 (`frontend/` remains untouched).

---

## 1. Backend Architecture

The backend follows a **modular monolith** pattern with strict separation of responsibilities:

- **`app/api/v1/`** — Versioned HTTP layer (`endpoints/{health,auth,users,products,suppliers,supplier_qr,consignment,inventory,voice,pos,payments,ocr,financial,dashboard,notifications,settings,audit}.py`, `schemas/`, `router.py`). Handles request/response serialization only.
- **`app/core/`** — Cross-cutting core infrastructure:
  - `config/settings.py`: Centralized Pydantic Settings validation and environment management.
  - `security/`: Secret/URL sanitization, security response headers middleware, Argon2id password policy (`password.py`), pinned-algorithm JWT + SHA-256 refresh tokens (`tokens.py`), centralized RBAC role/permission registry (`permissions.py`), reusable FastAPI auth/tenant/ownership dependencies (`dependencies.py`), double-submit CSRF protection (`csrf.py`), in-memory auth rate limiting (`rate_limit.py`), and structured security audit event hooks (`audit_events.py`).
  - `logging/`: Structured JSON logging, `X-Request-ID` correlation middleware, and recursive secret redaction filters.
- **`app/db/`** — Relational persistence foundation & Phase 3–12 entities (34 ORM tables):
  - `base.py`: `Base` (`DeclarativeBase`), constraint naming conventions, and reusable mixins (`UUIDPrimaryKeyMixin`, `TimestampMixin`, `SoftDeleteMixin`).
  - `session.py`: `create_db_engine` and `DatabaseManager` (connection pooling, `get_session`, `check_connection`, `dispose`, SQLite `StaticPool` + `PRAGMA foreign_keys=ON` for tests).
  - `models/`: `Store`, `User`, `UserSession`, `RefreshToken`, `Product`, `ProductAlias`, `AuditLog`, `Supplier`, `SupplierQRIdentity`, `SupplierProduct`, `ConsignmentAgreement`, `ConsignmentReceipt`, `ConsignmentReceiptItem`, `InventoryBatch`, `StockMovement`, `Sale`, `SaleItem`, `Payment`, `PaymentAttempt`, `PaymentNotificationEvent`, `PaymentStatusHistory`, `StockReservation`, `OCRDocument`, `OCRExtraction`, `OCRExtractionField`, `OCRExtractionLineItem`, `OCRRevisionHistory`, `OCRDuplicateMatch`, `Expense`, `FinancialReport`, `FinancialReportSnapshot`, `SupplierSettlementStatement`, `FinancialReportRevision`, `Notification` registered in `Base.metadata` for Alembic.
  - `repositories/base.py`: Generic `BaseRepository[ModelT]` CRUD abstraction.
- **`app/shared/`** — Reusable FastAPI dependencies (`dependencies/`) and centralized exception hierarchy + handlers (`exceptions/`).
- **`app/modules/`** — Deterministic domain business logic (`auth/`, `users/`, `products/`, `suppliers/`, `consignment/`, `inventory/`, `pos/`, `payments/`, `ocr/`, `financial/`, `dashboard/`, `notifications/`, and transactional/query `audit/`).
- **`app/ai/`** — Non-deterministic AI processing (`speech`, `nlu`, `product_matching`, `confidence`, `voice_orchestrator`, `evaluation` in Phase 7; `ocr` & `document_structuring` in Phase 10).
- **`app/integrations/`** — Swappable external/format adapters (`supplier_qr/` in Phase 5; `speech_provider/` in Phase 7; `midtrans/` Core API v2 QRIS client, signature verifier & mock in Phase 9; `ocr_provider/` & `object_storage/` in Phase 10; `notification_provider/` persistent in-app provider abstraction in Phase 12).

---

## 2. Technology Stack

- **Language:** Python 3.11+ (verified on Python 3.13.5)
- **Web Framework / ASGI Server:** FastAPI + Uvicorn (`uvicorn[standard]`)
- **Configuration:** Pydantic v2 + Pydantic Settings (`email-validator` for `EmailStr`)
- **Authentication & Security:** `argon2-cffi` (Argon2id hashing), `pyjwt` (HS256/HS384/HS512 access JWTs), opaque SHA-256 hashed refresh tokens, HttpOnly cookies, double-submit CSRF
- **Database & Driver:** Supabase PostgreSQL via SQLAlchemy 2.x (synchronous API) + `psycopg[binary]` (`postgresql+psycopg://`)
- **Migrations:** Alembic
- **Testing & Code Quality:** Pytest + HTTPX (`TestClient`) + Ruff

---

## 3. Python Environment Setup

From the `backend/` directory:

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
```

```bash
# macOS / Linux
python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
```

Never install dependencies globally (`pip install` outside `.venv`).

---

## 4. Dependency Installation

Install runtime and development dependencies in editable mode from `backend/`:

```powershell
# Windows PowerShell
.\.venv\Scripts\pip.exe install -e ".[dev]"
```

```bash
# macOS / Linux
./.venv/bin/pip install -e ".[dev]"
```

Runtime dependencies (`fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy`, `psycopg[binary]`, `alembic`, `argon2-cffi`, `pyjwt`, `email-validator`, `segno`) and dev dependencies (`pytest`, `httpx`, `ruff`) are separated in [`pyproject.toml`](pyproject.toml).

---

## 5. Environment Variable Configuration

Create a local `.env` file from [`backend/.env.example`](.env.example):

```powershell
Copy-Item .env.example .env
```

Key environment variables:

| Variable | Purpose | Default / Example |
| :--- | :--- | :--- |
| `APP_NAME` | Service display name | `Kulakan API` |
| `APP_ENV` | `development`, `staging`, `production`, or `test` | `development` |
| `DEBUG` | Enables debug mode (blocked in `production`/`staging`) | `true` |
| `API_V1_PREFIX` | Versioned API path prefix | `/api/v1` |
| `APP_HOST` / `APP_PORT` | ASGI bind host and port | `0.0.0.0` / `8000` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` | `INFO` |
| `CORS_ORIGINS` | Comma-separated or JSON array of allowed origins | `http://localhost:3000` |
| `CORS_ALLOW_CREDENTIALS` | Enable CORS credentials (`*` origins rejected when `true`) | `true` |
| `SECRET_KEY` | JWT signing & security key (`>= 32` chars, `>= 12` unique chars, non-placeholder in `staging`/`production`) | `replace-with-...` |
| `JWT_ALGORITHM` | Pinned JWT algorithm (`HS256`, `HS384`, `HS512`; `none` rejected) | `HS256` |
| `JWT_ISSUER` / `JWT_AUDIENCE` | Expected JWT `iss` and `aud` claims | `kulakan-api` / `kulakan-clients` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime in minutes (`1..1440`) | `15` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh session lifetime in days (`1..90`) | `7` |
| `REFRESH_COOKIE_NAME` / `REFRESH_COOKIE_PATH` | HttpOnly refresh cookie name & path | `kulakan_refresh_token` / `/api/v1/auth` |
| `REFRESH_COOKIE_DOMAIN` / `REFRESH_COOKIE_SAMESITE` / `REFRESH_COOKIE_SECURE` | Cookie domain, SameSite (`lax`/`strict`/`none`), and Secure override (`true` enforced in `staging`/`production`) | `""` / `lax` / env-default |
| `CSRF_COOKIE_NAME` / `CSRF_HEADER_NAME` / `CSRF_ENABLED` | Double-submit CSRF cookie & header settings | `kulakan_csrf_token` / `X-CSRF-Token` / `true` |
| `RATE_LIMIT_ENABLED` / `RATE_LIMIT_REQUESTS_PER_MINUTE` | Global rate limit policy metadata | `true` / `60` |
| `AUTH_LOGIN_RATE_LIMIT_PER_MINUTE` / `AUTH_REFRESH_RATE_LIMIT_PER_MINUTE` | Auth endpoint sliding-window rate limits per IP | `10` / `30` |
| `DATABASE_URL` | Runtime PostgreSQL DSN (`postgresql+psycopg://...`) | Required |
| `DATABASE_DIRECT_URL` | Optional direct PostgreSQL DSN preferred by Alembic | `""` |
| `DATABASE_POOL_SIZE` / `DATABASE_MAX_OVERFLOW` / `DATABASE_POOL_RECYCLE` | SQLAlchemy connection pool tuning | `5` / `10` / `1800` |
| `DATABASE_CONNECT_TIMEOUT` | Connection timeout in seconds | `5` |
| `DATABASE_ECHO` | SQLAlchemy SQL echo flag | `false` |
| `DATABASE_DISABLE_PREPARED_STATEMENTS` | Set `true` for Supabase Transaction Pooler (port `6543`) | `false` |

> **Security Rule:** `.env` is ignored by Git. Never commit secrets or place backend credentials inside `frontend/`.

---

## 6. Authentication, RBAC & User Provisioning (Phase 3)

For complete architectural details, security controls, and the role-permission matrix, see [`../docs/architecture/authentication-rbac.md`](../docs/architecture/authentication-rbac.md).

### Overview
- **Single Backend-Managed Identity:** FastAPI manages authentication directly against PostgreSQL (`stores`, `users`, `user_sessions`, `refresh_tokens`) without combining Supabase Auth.
- **Passwords:** Hashed with **Argon2id** (`argon2-cffi`), normalized lowercase emails, consistent `"Invalid email or password."` error responses, and timing-mitigation checks for unknown accounts.
- **Tokens & Sessions:** Short-lived Bearer JWT access tokens (15 min default) paired with opaque high-entropy refresh tokens stored only as SHA-256 hashes in PostgreSQL and delivered in `HttpOnly` cookies. Every `/api/v1/auth/refresh` call rotates the refresh token and revokes the entire session family if a consumed token is replayed.
- **CSRF & Rate Limiting:** Cookie-based endpoints (`/api/v1/auth/refresh` and `/api/v1/auth/logout`) require both Origin/Referer validation and double-submit CSRF matching (`kulakan_csrf_token` cookie + `X-CSRF-Token` header). Login and refresh endpoints enforce per-IP sliding-window rate limiting (`HTTP 429`).
- **5 Canonical Roles:** `store_owner`, `cashier`, `store_admin`, `supplier`, and `system_admin` (`store_admin` and `system_admin` are strictly separated; `system_admin` receives no automatic private tenant data bypass).

### Endpoints

- `POST /api/v1/auth/login` — Authenticate email/password, return access token + safe profile, set HttpOnly refresh + CSRF cookies.
- `POST /api/v1/auth/refresh` — Verify CSRF, rotate refresh cookie, detect replay reuse, issue fresh access token.
- `POST /api/v1/auth/logout` — Verify CSRF, revoke active session & refresh tokens, clear cookies.
- `GET /api/v1/auth/me` — Return verified profile and granted permission list for active Bearer session.
- `GET /api/v1/users` — List authorized users (Store Owners see only their own store; `store_id` spoofing rejected with `403`).
- `GET /api/v1/users/{user_id}` — Fetch single user profile within authorized scope.
- `POST /api/v1/users` — Controlled account creation (`store_owner` -> `cashier`/`store_admin`; `system_admin` -> `system_admin`/`store_owner`). No public registration exists.
- `PATCH /api/v1/users/{user_id}` — Update permitted profile fields (`full_name`, `email`; mass-assignment rejected).
- `PATCH /api/v1/users/{user_id}/role` — Controlled role reassignment (self-elevation blocked; last active `store_owner`/`system_admin` protected).
- `POST /api/v1/users/{user_id}/deactivate` — Deactivate account and immediately revoke all active sessions & refresh tokens (last active `store_owner`/`system_admin` protected).

### Initial Account Provisioning CLI

Because public self-registration is intentionally disabled, bootstrap initial accounts safely from `backend/` using the interactive CLI script (prompts securely via `getpass`, no default passwords):

```powershell
# 1. Create an initial platform system_admin
.\.venv\Scripts\python.exe -m scripts.provision_initial_accounts create-system-admin `
    --email admin@kulakan.id `
    --full-name "Platform Admin"

# 2. Create an initial active Store and its store_owner
.\.venv\Scripts\python.exe -m scripts.provision_initial_accounts create-store-owner `
    --store-name "Toko Maju" `
    --email owner@tokomaju.id `
    --full-name "Budi Santoso"
```

---

## 7. Product Catalog & Alias Management (Phase 4)

For full schema details, validation rules, RBAC permissions, and request/response payloads, see [`../docs/architecture/product-catalog.md`](../docs/architecture/product-catalog.md).

- **Catalog Truth Source:** Stores `products` (`name`, `normalized_name`, `category`, `unit`, exact `NUMERIC(12, 2)` `sale_price`, `active`/`inactive` `status`, optional product-level `shelf_life_days`) strictly scoped to `AuthContext.store_id`.
- **Product Aliases & Ambiguity Preservation (`FR-004`):** Multiple normalized aliases per product prevent duplicate aliases on the same product while intentionally allowing distinct products to share similar aliases. `GET /api/v1/products/lookup?q=...` returns `"no_match"`, `"exact"`, or `"ambiguous"` with all matching candidates so future Voice AI never guesses or silently merges products.
- **Endpoints (`/api/v1/products`):**
  - `POST /api/v1/products`, `PATCH /api/v1/products/{product_id}`, `POST /api/v1/products/{product_id}/deactivate` (`products:manage`: `store_owner`, `store_admin`)
  - `GET /api/v1/products`, `GET /api/v1/products/lookup`, `GET /api/v1/products/{product_id}` (`products:read`: `store_owner`, `store_admin`, and active-only for `cashier`)
  - `GET/POST /api/v1/products/{product_id}/aliases`, `PATCH/POST .../deactivate`
- **Audit Trail:** Significant catalog actions (`product.created`, `product.price_changed`, `product.updated`, `product.deactivated`, `product_alias.created`, `product_alias.updated`, `product_alias.deactivated`) persist to `audit_logs` via `AuditService`.

---

## 8. Supplier & Consignment Management (Phase 5)

For full entity schemas, Supplier QR security rules, ConsignmentAgreement & ConsignmentReceipt workflows, expiration handling, and Phase 6 inventory boundary details, see [`../docs/architecture/supplier-consignment.md`](../docs/architecture/supplier-consignment.md).

- **Supplier Registry & Catalog Links (`FR-013`):** Store-scoped `suppliers` (`supplier_code`, normalized `name`, contact metadata, `cooperation_status`), many-to-many `supplier_products` mappings linking active store catalog products cleanly across multiple suppliers, and controlled 1-to-1 supplier login linkage via `POST /api/v1/suppliers/{supplier_id}/account` (`store_owner` only).
- **Unique Supplier QR (`FR-014`, `FR-015`):** Cryptographically random opaque QR payload `KULAKAN:SUPPLIER:V1:{qr_code_id}` rendered on demand as SVG & PNG data URI via `segno` (`app/integrations/supplier_qr/`). Revocation (`store_owner` only) and regeneration (`force_regenerate=true`) immediately invalidate prior QR tokens. Scanning (`POST /api/v1/suppliers/qr/scan`) strictly rejects EMVCo/Midtrans payment QRIS payloads and resolves safe non-PII `SupplierSummaryResponse`.
- **Consignment Agreements:** Extensible JSON/JSONB `terms_data` without fabricating universal storewide commission rates, supporting `draft` / `pending_approval` creation, owner-only `approve`, version-incremented `update`, and `terminate`.
- **Digital Consignment Receipts (`FR-016`):** Store-unique `receipt_number` (`RCP-...`), multi-item receiving drafts linked to active suppliers/agreements, explicit `expiration_status` (`known` with date, `unknown_needs_inspection` without fabricated date, `not_applicable`), and atomic compare-and-set confirmation (`confirm`) that posts Phase 6 `InventoryBatch` + inbound `StockMovement` records in the same transaction (`inventory_posting_status="posted"`).
- **Supplier Portal Foundation (`FR-017`, `FR-018`):** Linked `supplier` accounts can inspect their own profile (`GET /api/v1/suppliers/me`), active supplied catalog items, own agreements, and **confirmed-only** consignment receipts (reflecting real `quantity_remaining`, `quantity_damaged`, and `quantity_returned` from Phase 6 batches/movements, while keeping `quantity_sold` as explicit `null` until Phase 7–8 POS).

### Phase 6 — Inventory & FEFO Engine (`FR-024`–`FR-027`)

- **Batch Inventory & Append-Only Movements (`FR-024`, `FR-027`):** `inventory_batches` is the single source of truth (`products` holds no stock column), separating `consignment` vs. `store_owned` stock, preserving nullable `expiry_date` without fabricated dates, and recording every stock mutation in immutable `stock_movements` (`stock_in`, `stock_out`, `sale_deduction`, `damaged`, `supplier_return`, `customer_return`, `expired`, `physical_correction`) with database check constraints (`remaining_quantity >= 0`, `quantity_after = quantity_before + quantity_change`).
- **Expiry Monitoring (`FR-025`):** Read-only `GET /api/v1/inventory/expiry/near` and `GET /api/v1/inventory/expiry/expired` using per-store configurable `stores.expiry_warning_days` and `stores.timezone` (default `Asia/Jakarta`) via `GET/PATCH /api/v1/inventory/settings`, decoupled cleanly from Phase 12 notifications.
- **FEFO Stock Allocation (`FR-026`):** `POST /api/v1/inventory/fefo/plan` (read-only dry run) and `POST /api/v1/inventory/fefo/consume` (payment-verified, row-locked/guarded atomic deduction with `idempotency_key` replay protection) prioritizing `expiry_date ASC NULLS LAST`, `received_at ASC`, `id ASC`, and excluding expired or `pending_inspection` batches from normal sales.
- **Endpoints (`/api/v1/inventory`):** `GET/PATCH /settings`, `POST/GET /batches`, `GET /batches/{batch_id}`, `POST /batches/{batch_id}/inspect-expiry`, `POST /receipts/{receipt_id}/post`, `GET /products/{product_id}/stock`, `GET /movements`, `POST /adjustments`, `GET /expiry/near`, `GET /expiry/expired`, `POST /fefo/plan`, `POST /fefo/consume`. Direct batch quantity overwrite (`PATCH/PUT/DELETE /batches/{id}`) is intentionally disallowed.

---

## 9. Supabase PostgreSQL Connection Setup

1. Retrieve your Supabase PostgreSQL connection string from the Supabase Dashboard (**Project Settings → Database → Connection string**).
2. Ensure SSL is enabled (`?sslmode=require`).
3. Choose the appropriate connection mode:
   - **Direct / Session Pooler (port `5432`)**: Standard mode for `DATABASE_URL` with `DATABASE_DISABLE_PREPARED_STATEMENTS=false`.
   - **Transaction Pooler (port `6543`)**: Recommended for serverless/high-concurrency runtimes; set `DATABASE_DISABLE_PREPARED_STATEMENTS=true` so `psycopg` disables prepared statements (`prepare_threshold=None`), and set `DATABASE_DIRECT_URL` to the port `5432` direct connection string for Alembic migrations.
4. Standard `postgres://` and `postgresql://` URLs are automatically normalized to `postgresql+psycopg://` by `Settings`.

---

## 10. Running the FastAPI Server

From `backend/` with a valid `.env` (or `DATABASE_URL` set):

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive OpenAPI documentation is available in non-production environments at `/docs`, `/redoc`, and `/api/v1/openapi.json` (automatically disabled when `APP_ENV=production`).

---

## 11. API Versioning Convention

All versioned API endpoints are mounted under `API_V1_PREFIX` (default: `/api/v1`) via `app/api/v1/router.py`. Future domain routers will register under `/api/v1/<domain>` without modifying the root application wiring.

---

## 12. Health Check Endpoints

- **`GET /`** — Non-sensitive service metadata (`service`, `version`, `environment`, `api_prefix`, `docs_enabled`).
- **`GET /api/v1/health/live`** — Liveness probe returning `200 OK` (`{"status": "alive", ...}`) without hitting the database.
- **`GET /api/v1/health/ready`** — Readiness probe executing `SELECT 1` via `DatabaseManager.check_connection()`:
  - Returns `200 OK` (`status: "ready"`, `checks.database.status: "up"`, `latency_ms`) when PostgreSQL is reachable.
  - Returns `503 Service Unavailable` (`status: "not_ready"`, `checks.database.status: "down"`, `latency_ms: null`) when PostgreSQL is unreachable, without leaking credentials, SQL statements, or stack traces.

---

## 13. Database Migration Workflow (Alembic)

Alembic is configured in [`alembic.ini`](alembic.ini) and [`migrations/env.py`](migrations/env.py), reading `get_settings().alembic_database_url` and `app.db.models.Base.metadata`.

Phase 3 migration `20261204_0001` (`migrations/versions/20261204_0001_phase3_auth_rbac_schema.py`) creates `stores`, `users`, `user_sessions`, and `refresh_tokens`. Phase 4 migration `20261204_0002` (`migrations/versions/20261204_0002_phase4_product_catalog_schema.py`) adds `products`, `product_aliases`, and `audit_logs`. Phase 5 migrations `20261204_0003` and `20261204_0004` add `suppliers`, `supplier_qr_identities`, `supplier_products`, `consignment_agreements`, `consignment_receipts`, and `consignment_receipt_items` with active QR partial uniqueness. Phase 6 migration `20261205_0005` (`migrations/versions/20261205_0005_phase6_inventory_batches_and_stock_movements.py`) adds `stores.timezone`, `stores.expiry_warning_days`, `inventory_batches`, and `stock_movements` with full foreign keys, indexes, check constraints, and reversible `downgrade()`. Phase 8 migration `20261205_0006` (`migrations/versions/20261205_0006_phase8_sales_and_sale_items.py`) adds `sales` and `sale_items` with transaction lifecycle constraints, partial unique transaction number & idempotency indexes, and exact `NUMERIC(12, 2)` money columns. Phase 9 migration `20261205_0007` (`migrations/versions/20261205_0007_phase9_payments_and_stock_reservations.py`) adds `payments`, `payment_attempts` (with partial unique active-attempt & transaction-ID indexes), `payment_notification_events` (durable deduplicated webhook inbox), `payment_status_histories`, and `stock_reservations`. See [`../docs/architecture/midtrans-payments.md`](../docs/architecture/midtrans-payments.md) for Phase 9 Midtrans Core API QRIS security, Access Keys separation, FEFO reservation coordination, and live Sandbox/Production deployment prerequisites. Phase 10 migration `20261205_0008` (`migrations/versions/20261205_0008_phase10_vision_ocr_documents.py`) adds `ocr_documents`, `ocr_extractions`, `ocr_extraction_fields`, `ocr_extraction_line_items`, `ocr_revision_histories`, and `ocr_duplicate_matches` with database-enforced approval-before-posting checks (`downstream_posting_requires_approval`) and store-scoped upload idempotency uniqueness. See [`../docs/architecture/vision-ocr.md`](../docs/architecture/vision-ocr.md) for Phase 10 Vision OCR private object storage, OpenCV preprocessing, PaddleOCR/Tesseract integration, 6-layer human verification, duplicate detection (`FR-023`), and Phase 5/6/11 handoff boundaries. Phase 11 migration `20261205_0009` (`migrations/versions/20261205_0009_phase11_financial_reporting_and_settlement.py`) adds `expenses`, `financial_reports`, `financial_report_snapshots`, `supplier_settlement_statements`, and `financial_report_revisions`. Phase 12 migration `20261205_0010` (`migrations/versions/20261205_0010_phase12_dashboard_notifications_and_audit.py`) adds `stores.default_min_stock_threshold`, `stores.notification_preferences_json`, `products.min_stock_threshold`, extended `audit_logs` columns (`actor_role`, `previous_value`, `new_value`, `correlation_id`), and `notifications` with partial unique active deduplication (`uq_notifications_store_recipient_active_dedup`). See [`../docs/architecture/dashboard-notifications-audit.md`](../docs/architecture/dashboard-notifications-audit.md) for Phase 12 Dashboard, Notifications, Alert Runner CLI (`.\.venv\Scripts\python.exe -m scripts.run_alert_checks`), Activity Logging (`FR-037`), and full 5-role RBAC documentation.

Common commands (run from `backend/`):

```powershell
# Offline inspection (works without a live database connection)
.\.venv\Scripts\alembic.exe heads
.\.venv\Scripts\alembic.exe history

# Preview generated PostgreSQL DDL without modifying the database (offline mode)
.\.venv\Scripts\alembic.exe upgrade head --sql

# Online inspection & execution (requires a reachable PostgreSQL database)
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\alembic.exe revision --autogenerate -m "describe_schema_change"
.\.venv\Scripts\alembic.exe upgrade head
```

**Safety Rules:** Never run destructive resets or drop tables automatically against Supabase; always inspect autogenerated migration scripts before applying `upgrade head`.

---

## 14. Running Tests

From `backend/`:

```powershell
# Run full test suite (live Supabase integration test skips unless RUN_DB_INTEGRATION_TESTS=true)
.\.venv\Scripts\pytest.exe -v

# Run only unit tests explicitly
.\.venv\Scripts\pytest.exe -m unit -v

# Run focused Phase 3 auth / RBAC / tenant isolation / user management suites
.\.venv\Scripts\pytest.exe tests/unit/test_password_and_tokens.py tests/unit/test_auth.py tests/unit/test_rbac.py tests/unit/test_tenant_isolation.py tests/unit/test_users.py -v

# Run focused Phase 4 product catalog & alias tests
.\.venv\Scripts\pytest.exe tests/unit/test_products.py tests/integration/test_product_api.py tests/integration/test_product_alias_api.py -v

# Run focused Phase 5 supplier, Supplier QR & consignment tests
.\.venv\Scripts\pytest.exe tests/unit/test_suppliers.py tests/unit/test_supplier_qr.py tests/unit/test_consignment.py tests/integration/test_supplier_api.py tests/integration/test_supplier_qr_api.py tests/integration/test_consignment_api.py tests/integration/test_phase55_regressions.py -v

# Run focused Phase 6 inventory, FEFO, expiry monitoring & adjustment tests
.\.venv\Scripts\pytest.exe tests/unit/test_inventory_engine.py tests/integration/test_inventory_api.py -v

# Run focused Phase 7 Voice AI, audio validation, NLU, matching, API & AI evaluation tests
.\.venv\Scripts\pytest.exe tests/unit/test_voice_architecture.py tests/unit/test_voice_speech.py tests/unit/test_voice_nlu.py tests/unit/test_voice_matching.py tests/unit/test_voice_confidence.py tests/unit/test_voice_ai_evaluation.py tests/integration/test_voice_api.py -v

# Run focused Phase 8 POS, Cart, Pricing, FEFO Stock Validation, Checkout, Receipt & API tests
.\.venv\Scripts\pytest.exe tests/unit/test_pos_domain.py tests/unit/test_pos_cart_and_pricing.py tests/unit/test_pos_checkout_stock_receipt.py tests/integration/test_pos_api.py -v

# Run focused Phase 9 Midtrans Dynamic QRIS Payment, Webhook, Reconciliation & Stock Reservation tests
.\.venv\Scripts\pytest.exe tests/unit/test_payment_domain.py tests/unit/test_midtrans_provider.py tests/unit/test_payment_services.py tests/integration/test_payment_api.py -v

# Run focused Phase 10 Vision OCR, Private Storage, Preprocessing, Structuring, Verification, Duplicates, Evaluation & API tests
.\.venv\Scripts\pytest.exe tests/unit/test_ocr_domain.py tests/unit/test_ocr_storage_and_vision.py tests/unit/test_ocr_provider.py tests/unit/test_ocr_structuring_and_matching.py tests/unit/test_ocr_workflow_and_duplicates.py tests/unit/test_ocr_evaluation.py tests/integration/test_ocr_api.py -v

# Run focused Phase 11 Financial Reporting, Expenses, Profit Engine, Supplier Settlement, Exports & API tests
.\.venv\Scripts\pytest.exe tests/unit/test_financial_domain.py tests/unit/test_financial_calculations_and_exports.py tests/integration/test_financial_api.py -v

# Run focused Phase 12 Operational Dashboard, Notifications, Alert CLI, Activity Audit, RBAC & Performance tests
.\.venv\Scripts\pytest.exe tests/unit/test_phase12_dashboard_notifications_audit.py tests/integration/test_phase12_api.py -v

# Run scheduled operational alert checks via CLI (cron / Cloud Scheduler / Kubernetes CronJob)
.\.venv\Scripts\python.exe -m scripts.run_alert_checks

# Run live Supabase integration test (requires valid DATABASE_URL in .env/environment)
$env:RUN_DB_INTEGRATION_TESTS="true"
.\.venv\Scripts\pytest.exe -m integration -v
```

---

## 15. Running Code Quality Checks

From `backend/`:

```powershell
# Lint check
.\.venv\Scripts\ruff.exe check .

# Format check
.\.venv\Scripts\ruff.exe format --check .
```

---

## 16. Troubleshooting Common Setup Errors

- **`ValidationError: database_url Field required` on startup**: Ensure `backend/.env` exists (copied from `.env.example`) or `DATABASE_URL` is exported in the shell.
- **Database readiness returns `503` against Supabase**: Verify `sslmode=require` in `DATABASE_URL`, confirm Supabase network/IP restrictions, and if using port `6543` (Transaction Pooler), set `DATABASE_DISABLE_PREPARED_STATEMENTS=true`.
- **`APP_ENV=production` or `staging` refuses to start**: Guardrails intentionally block `DEBUG=true`, `"*"` in `CORS_ORIGINS` (and `CORS_ALLOW_CREDENTIALS=true` with `"*"` in any environment), `REFRESH_COOKIE_SECURE=false`, and placeholder, predictable, or short (`< 32` chars / `< 12` unique chars) `SECRET_KEY` values.
- **Global `pip` or wrong Python version**: Always invoke `.\.venv\Scripts\python.exe`, `.\.venv\Scripts\pytest.exe`, `.\.venv\Scripts\alembic.exe`, and `.\.venv\Scripts\uvicorn.exe` inside `backend/`.
