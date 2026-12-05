# Backend Foundation Architecture (`Phase 2`)

This document describes the architectural foundation implemented in `backend/` for **Kulakan**, aligned with [`../PRODUCT REQUIREMENT DOCUMENT.pdf`](../PRODUCT%20REQUIREMENT%20DOCUMENT.pdf) (Sections 14, 15, 16, 17, and 18).

---

## 1. Architectural Responsibilities (Modular Monolith)

Kulakan uses a **modular monolith** architecture in `backend/app/` with strict unidirectional dependency boundaries:

```text
app/api/v1/          (HTTP routing, request/response schemas)
    ├── app/shared/dependencies/  (FastAPI DI providers)
    ├── app/shared/exceptions/    (AppException hierarchy + HTTP error handlers)
    ├── app/core/                 (Settings, Security foundation, Structured logging)
    ├── app/db/                   (Engine, Session lifecycle, Base/Mixins, BaseRepository)
    ├── app/modules/              (Phase 3+: Deterministic domain logic)
    ├── app/ai/                   (Phase 4+: Non-deterministic ASR/NLU/OCR pipelines)
    └── app/integrations/         (Phase 4+: External provider adapters)
```

Key architectural rules:
- **No business logic in API endpoints:** Endpoints validate inputs, call module services (Phase 3+), and return schemas.
- **No circular imports:** `core` never imports `db` or `api`; `db` depends only on `core` and `shared/exceptions`; `api` depends on `core`, `db`, and `shared`.
- **AI vs. Deterministic Separation (PRD Section 12.2d & 16.1):** Future `app/ai/` pipelines only extract structured candidates and confidence scores; pricing, FEFO allocation, payment state transitions, and consignment profit sharing remain deterministic inside `app/modules/`.

---

## 2. Database Connection Flow & Future PRD Domains

### Connection Strategy (`app/db/session.py`)
- **Driver & Dialect:** Synchronous SQLAlchemy 2.x + `psycopg` v3 (`postgresql+psycopg://`), with `postgres://` and `postgresql://` URLs normalized automatically in `Settings`.
- **Pooling:** Configured via `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `DATABASE_POOL_RECYCLE`, `DATABASE_CONNECT_TIMEOUT`, and `pool_pre_ping=True` to avoid stale connection errors against managed PostgreSQL.
- **Supabase Pooler Compatibility:** Supports Direct/Session Pooler (port `5432`) and Transaction Pooler (port `6543` by setting `DATABASE_DISABLE_PREPARED_STATEMENTS=true`, which passes `prepare_threshold=None` to `psycopg`).
- **Session Lifecycle:** `DatabaseManager.get_session()` yields a scoped `Session`, rolls back automatically on any exception, translates `OperationalError`/`InterfaceError` into `DatabaseConnectionError` (`503`) without leaking credentials, and closes the session in `finally`.
- **Repository Foundation:** `BaseRepository[ModelT]` encapsulates common session-bound CRUD primitives (`get_by_id`, `list_all`, `add`, `add_all`, `delete`, `flush`, `refresh`).

### Target PRD Data Domains (Phase 3+)
No business tables are created in Phase 2 (`Base.metadata.tables` is empty). `app/db/base.py` provides `Base` (with `NAMING_CONVENTION`), `UUIDPrimaryKeyMixin`, `TimestampMixin`, and `SoftDeleteMixin` ready for the 17 PRD entities in Section 15.2:
`Store`, `User`, `Supplier`, `Product`, `ProductAlias`, `ConsignmentAgreement`, `InventoryBatch`, `StockMovement`, `Sale`, `SaleItem`, `Payment`, `ConsignmentReceipt`, `Expense`, `OCRDocument`, `OCRExtraction`, `SettlementStatement`, `AuditLog`.

---

## 3. API Request Lifecycle

```text
Client Request
  │
  ▼
RequestLoggingMiddleware        (Validates/assigns X-Request-ID, starts timer, logs completion)
  │
  ▼
SecurityHeadersMiddleware       (Adds X-Content-Type-Options, X-Frame-Options, Referrer-Policy)
  │
  ▼
CORSMiddleware                  (Enforces CORS_ORIGINS; disables credentials if wildcard '*')
  │
  ▼
UnhandledExceptionMiddleware    (Catches unexpected 500 errors inside CORS/Logging/Security layers)
  │
  ▼
FastAPI Router (/api/v1/...)    (Route matching & Pydantic validation)
  │
  ├──► Endpoint Handler         (Injects Settings / DatabaseManager / Session via Depends)
  │
  └──► Exception Handlers       (Converts AppException / Validation / HTTP / SQLAlchemy errors
                                 into standardized ErrorResponse JSON with request_id)
```

---

## 4. Environment Management

- Configuration is centralized in `app/core/config/settings.py` using `pydantic_settings.BaseSettings` and cached with `@lru_cache`.
- Sensitive fields (`database_url`, `database_direct_url`, `secret_key`) use `pydantic.SecretStr` so values are masked in `str()` / `repr()`.
- **CORS Validation:** Trailing slashes are stripped from configured origins, partial wildcards (`https://*`) are rejected, and wildcard `"*"` in `CORS_ORIGINS` is rejected whenever `CORS_ALLOW_CREDENTIALS=true` (across all environments).
- **Staging & Production Guardrails:** When `APP_ENV` is `production` or `staging`, `Settings` rejects wildcard `"*"` in `CORS_ORIGINS`, rejects `DEBUG=true`, and requires a cryptographically strong, non-placeholder `SECRET_KEY` (`>= 32` characters, `>= 12` unique characters, rejecting placeholder/predictable markers case-insensitively without exposing the secret in error messages). OpenAPI docs (`/docs`, `/redoc`, `/api/v1/openapi.json`) are disabled when `APP_ENV=production`.

---

## 5. Migration Strategy (Alembic)

- `backend/alembic.ini` leaves `sqlalchemy.url` intentionally empty; `backend/migrations/env.py` resolves `get_settings().alembic_database_url` (preferring `DATABASE_DIRECT_URL` if set, otherwise `DATABASE_URL`) at runtime and applies `connect_timeout` for PostgreSQL.
- `target_metadata` is wired to `app.db.models.Base.metadata` with `compare_type=True` and `compare_server_default=True`.
- Migration scripts reside in `backend/migrations/versions/` using timestamped filenames (`YYYYMMDD_HHMM_<rev>_<slug>.py`) and `NullPool` to prevent lingering migration connections.

---

## 6. Exception Handling Strategy

`app/shared/exceptions/` defines an `AppException` hierarchy (`ConfigurationError`, `DatabaseConnectionError`, `DatabaseOperationError`, `NotFoundError`, `ConflictError`, `UnauthorizedError`, `ForbiddenError`, `ValidationAppError`, `ExternalServiceError`), centralized FastAPI handlers, and `UnhandledExceptionMiddleware` returning a uniform envelope across all environments:

```json
{
  "status": "error",
  "error": {
    "code": "DATABASE_UNAVAILABLE",
    "message": "Database service is currently unavailable.",
    "details": null
  },
  "request_id": "..."
}
```

`FastAPI` runs with `debug=False` while `UnhandledExceptionMiddleware` sits inside `CORSMiddleware`, `SecurityHeadersMiddleware`, and `RequestLoggingMiddleware`, ensuring `500` responses never leak stack traces or internal details and always preserve `request_id`, security headers, and CORS headers.

---

## 7. Logging Strategy

- `app/core/logging/logger.py` emits structured JSON logs (`timestamp`, `level`, `logger`, `request_id`, `message`, optional `context`).
- `SecretRedactionFilter` and `app/core/security/sanitization.py` automatically mask database URI passwords (`user:***@`), `Bearer`/`Basic` auth headers, underscore-prefixed secret keys (e.g., `MIDTRANS_SERVER_KEY=...`, `SUPABASE_SERVICE_ROLE_KEY=...`, `ACCESS_TOKEN=...`), quoted secret values, and nested `extra` dictionary/list structures before formatting.
- `RequestLoggingMiddleware` validates incoming `X-Request-ID` headers against `^[A-Za-z0-9._-]{1,64}$` (replacing invalid/oversized values with a fresh UUID4) and logs request method, path, status code, and latency without logging authorization headers, cookies, or request bodies.

---

## 8. Future Integration Boundaries

All external services referenced in PRD Section 17 remain isolated behind `app/integrations/` in future phases:
- `midtrans/` — Dynamic QRIS creation, webhook signature verification, and status reconciliation (secrets strictly server-side).
- `speech_provider/` & `app/ai/speech/`, `app/ai/nlu/` — Indonesian ASR and entity extraction.
- `ocr_provider/` & `app/ai/ocr/`, `app/ai/document_structuring/` — OpenCV preprocessing + OCR extraction with human-in-the-loop review.
- `object_storage/` — S3-compatible receipt image storage.
- `notification_provider/` — Expiry, low-stock, and reconciliation notifications.
