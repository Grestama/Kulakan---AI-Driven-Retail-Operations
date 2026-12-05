# Kulakan Phase 3 — Authentication, Session Lifecycle & RBAC Architecture

**Status:** Implemented (Backend Phase 3)  
**PRD References:** `FR-001` (User Authentication, P0), `FR-002` (Role-Based Access Control, P0), Section 7 (Stakeholder Analysis), Section 18 (Security & Privacy).

---

## 1. Authentication Architecture

Kulakan uses **one consistent, backend-managed authentication identity system** implemented directly in FastAPI backed by PostgreSQL (`stores`, `users`, `user_sessions`, `refresh_tokens`). Supabase Auth is intentionally **not** used in this architecture because Phase 2 only established PostgreSQL connectivity via SQLAlchemy + `psycopg`, avoiding dual identity sources and split session revocation states.

Authentication uses a **hybrid stateful token design**:
1. **Short-lived Access Token (JWT Bearer):** Carries identity, role, store scope, and server `sid` (session ID) in `Authorization: Bearer <token>` headers for API calls.
2. **Server-Tracked Session (`user_sessions`):** Every protected API request verifies the `UserSession` record in PostgreSQL so logout, role changes, account deactivation, and replay detection revoke access immediately (no waiting for JWT TTL expiry).
3. **Opaque Rotating Refresh Token (`refresh_tokens`):** High-entropy random token stored strictly as a SHA-256 hex digest in PostgreSQL and delivered exclusively in an `HttpOnly` cookie (never `localStorage`).

---

## 2. Password Hashing & Account Security

Implemented in [`backend/app/core/security/password.py`](../../backend/app/core/security/password.py):

- **Algorithm:** **Argon2id** via `argon2-cffi` (`argon2.PasswordHasher(type=argon2.Type.ID)`).
- **Email Normalization:** All account identifiers are normalized via `email.strip().lower()` during provisioning, user creation/updates, and login lookups.
- **Password Policy (`validate_password_policy`):** Rejects blank/whitespace passwords, enforces `8..128` characters, and requires at least one alphabetic character and one numeric digit without echoing the raw password in error payloads or logs.
- **Transparent Rehash:** On successful login, `needs_rehash(...)` transparently upgrades stored Argon2id hashes if parameters evolve.
- **Enumeration & Timing Mitigation:**
  - Unknown emails, wrong passwords, inactive users, and users of inactive stores all return the identical HTTP `401` payload: `{"status": "error", "error": {"code": "UNAUTHORIZED", "message": "Invalid email or password.", ...}}`.
  - Unknown-email logins execute `verify_dummy_password(...)` against an Argon2id dummy hash to minimize response timing variance.
- **Zero Hash Exposure:** `password_hash` is excluded from every Pydantic response schema and never serialized by `/auth/*` or `/users/*`.

---

## 3. Token Lifecycle

Implemented in [`backend/app/core/security/tokens.py`](../../backend/app/core/security/tokens.py):

### Access Tokens (JWT)
- **Default Lifetime:** `15` minutes (`ACCESS_TOKEN_EXPIRE_MINUTES`, configurable `1..1440`).
- **Signed Claims:** `sub` (user UUID), `sid` (session UUID), `role`, `store_id` (`UUID | null`), `type="access"`, `iss` (`JWT_ISSUER`), `aud` (`JWT_AUDIENCE`), `iat`, `nbf`, `exp`, `jti`.
- **Verification Rules:**
  - Inspects JWT header first and explicitly rejects `"none"` or any algorithm outside `{"HS256", "HS384", "HS512"}` or mismatching `settings.jwt_algorithm`.
  - Validates signature using `SECRET_KEY`, plus `iss`, `aud`, `exp`, `iat`, `type == "access"`, and required claims.

### Refresh Tokens (Opaque)
- **Format:** `secrets.token_urlsafe(48)` raw token returned only in cookie `Set-Cookie`.
- **Persistence:** Only `SHA-256` hex digest (`hash_refresh_token`) is persisted in `refresh_tokens.token_hash`.

---

## 4. Session Management

Tables created in migration [`20261204_0001_phase3_auth_rbac_schema.py`](../../backend/migrations/versions/20261204_0001_phase3_auth_rbac_schema.py):

- **`stores`**: Minimal tenant anchor (`id`, `name`, `status` in `active|inactive`, `created_at`, `updated_at`).
- **`users`**: Accounts (`id`, `store_id` FK -> `stores.id` `ON DELETE RESTRICT`, unique `email`, `full_name`, `password_hash`, `role` check-constrained to the 5 roles, `is_active`, `last_login_at`, `password_changed_at`, timestamps). Database check constraint `ck_users_role_store_scope` enforces `store_id IS NOT NULL` for `store_owner`/`cashier`/`store_admin` and `store_id IS NULL` for `system_admin`.
- **`user_sessions`**: Revocable server-side sessions (`id`, `user_id` FK -> `users.id` `ON DELETE CASCADE`, `expires_at`, `last_used_at`, `revoked_at`, `revoked_reason`, `user_agent`, `ip_address`).
- **`refresh_tokens`**: Historical token chain (`id`, `session_id` FK -> `user_sessions.id` `ON DELETE CASCADE`, unique `token_hash`, `expires_at`, `consumed_at`, `revoked_at`, `replaced_by_id` self-FK).

On every protected request (`get_current_auth_context`), the backend verifies:
1. Valid JWT signature and claims.
2. Matching `UserSession` exists, `revoked_at IS NULL`, and `expires_at > now`.
3. Matching `User` exists, `is_active == True`, `role` and `store_id` still match token claims, and `password_changed_at <= session.created_at`.
4. Associated `Store.status == "active"` whenever `store_id IS NOT NULL`.

---

## 5. Refresh Token Rotation & Replay Detection

Implemented in `AuthService.refresh` ([`backend/app/modules/auth/service.py`](../../backend/app/modules/auth/service.py)):

1. Looks up `RefreshToken` by SHA-256 digest of the incoming cookie.
2. **Replay Detection:** If `token.consumed_at IS NOT NULL` (an already-rotated token was replayed), the service **immediately revokes the entire `UserSession` and all unrevoked `RefreshToken`s in that session family** (`revoked_reason="refresh_token_reuse_detected"`), commits, logs a `security_alert` event, clears auth cookies, and returns `401`. Any active JWT bound to that `sid` becomes invalid immediately.
3. Validates `token.revoked_at`, `token.expires_at`, `session.revoked_at`, `session.expires_at`, `user.is_active`, and `store.status == "active"`.
4. Issues a new `RefreshToken` (bounded by `session.expires_at`), sets `old_token.consumed_at = now` and `old_token.replaced_by_id = new_token.id`, updates `session.last_used_at`, commits, and returns a new JWT access token + rotated cookies.

---

## 6. Logout and Revocation

- **`POST /api/v1/auth/logout`**: Revokes the active `UserSession` (`revoked_reason="logout"`) and all active `RefreshToken`s in that session, and clears both refresh and CSRF cookies. Future API calls using the session's access token or refresh token return `401`.
- **Account Deactivation (`POST /api/v1/users/{user_id}/deactivate`)**: Sets `users.is_active = False` and atomically revokes **all** active sessions and refresh tokens for that user (`revoked_reason="account_deactivated"`).
- **Role Change (`PATCH /api/v1/users/{user_id}/role`)**: Atomically revokes **all** active sessions for the target user (`revoked_reason="role_changed"`) so stale JWT role claims cannot survive.

---

## 7. Cookie Configuration

Implemented in [`backend/app/core/security/csrf.py`](../../backend/app/core/security/csrf.py):

| Cookie | Default Name | `HttpOnly` | `Path` | `SameSite` | `Secure` | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Refresh Token | `kulakan_refresh_token` | `True` | `/api/v1/auth` | `lax` (configurable) | `True` in `staging`/`production` | Carries opaque refresh token; never readable by JS (`localStorage` is never used). |
| CSRF Token | `kulakan_csrf_token` | `False` | `/` | `lax` (configurable) | `True` in `staging`/`production` | Double-submit token read by frontend and echoed in `X-CSRF-Token`. |

Guardrails in `Settings` reject `REFRESH_COOKIE_SECURE=false` in `staging`/`production` and reject `SameSite=none` unless `Secure=true`.

---

## 8. CSRF Strategy

CORS alone does not prevent Cross-Site Request Forgery on cookie-authenticated endpoints. Both cookie-dependent endpoints (`POST /api/v1/auth/refresh` and `POST /api/v1/auth/logout`) enforce `verify_csrf_protection`:

1. **Origin / Referer Check:** If `Origin` (or `Referer` fallback) is present and `CORS_ORIGINS` is not wildcard, it must match an allowed origin in `CORS_ORIGINS`; otherwise `403 FORBIDDEN`.
2. **Double-Submit Token Comparison:** Both the CSRF cookie (`kulakan_csrf_token`) and request header (`X-CSRF-Token`, whitelisted in `CORSMiddleware` `allow_headers`) must be present and match via constant-time `hmac.compare_digest`; otherwise `403 FORBIDDEN`.

---

## 9. Role Definitions

Five canonical roles are defined in [`backend/app/core/security/permissions.py`](../../backend/app/core/security/permissions.py):

| Role | Scope | Primary Responsibility |
| :--- | :--- | :--- |
| `store_owner` | Store-bound (`store_id` required) | Full store operations, store user management, financial reports, and owner approvals. |
| `cashier` | Store-bound (`store_id` required) | POS access, sales creation, reading allowed sales/product catalog data. |
| `store_admin` | Store-bound (`store_id` required) | Product catalog management, operational inventory, supplier/consignment ops, OCR verification, operational expenses/reports. **Explicitly distinct from `system_admin`.** |
| `supplier` | External supplier account (`store_id` nullable; Phase 5 `Supplier` entity link) | Restricted exclusively to own consignment/supplier data (`consignment:read_own`). |
| `system_admin` | Platform-level (`store_id` must be `NULL`) | Platform administration and controlled provisioning of `system_admin` / initial `store_owner` accounts (`platform:manage`). **Does NOT receive automatic bypass access to private store financial reports or store tenant data.** |

---

## 10. Permission Registry & Role-Permission Matrix

Centralized in `Permission` and `ROLE_PERMISSIONS` (`app/core/security/permissions.py`). Access is **denied by default** via `require_permissions(...)`, `require_any_permission(...)`, and `require_roles(...)`.

| Permission | Feature / PRD Capability | `store_owner` | `cashier` | `store_admin` | `supplier` | `system_admin` | Enforcement Status |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `dashboard:read` | Store dashboard | ✓ | — | ✓ | — | — | Defined & RBAC-testable (Module UI/API: Phase 4+) |
| `pos:access` | POS terminal access | ✓ | ✓ | — | — | — | Defined & RBAC-testable (POS module: Phase 6) |
| `sales:create` | Create POS sales transactions | ✓ | ✓ | — | — | — | Defined & RBAC-testable (POS module: Phase 6) |
| `sales:read` | Read authorized sales transactions | ✓ | ✓ | — | — | — | Defined & RBAC-testable (POS module: Phase 6) |
| `products:read` | View store product catalog | ✓ | ✓ | ✓ | — | — | Defined & RBAC-testable (Product module: Phase 4) |
| `products:manage` | Create/edit/archive products | ✓ | — | ✓ | — | — | Defined & RBAC-testable (Product module: Phase 4) |
| `inventory:read` | View inventory & FEFO batches | ✓ | — | ✓ | — | — | Defined & RBAC-testable (Inventory module: Phase 4+) |
| `inventory:manage` | Stock & batch adjustments | ✓ | — | ✓ | — | — | Defined & RBAC-testable (Inventory module: Phase 4+) |
| `suppliers:read` | View store supplier directory | ✓ | — | ✓ | — | — | Defined & RBAC-testable (Supplier module: Phase 5) |
| `suppliers:manage` | Manage store supplier linkages | ✓ | — | ✓ | — | — | Defined & RBAC-testable (Supplier module: Phase 5) |
| `consignment:manage` | Manage consignment receipts & settlements | ✓ | — | ✓* | — | — | Defined & RBAC-testable (Consignment module: Phase 5) |
| `consignment:read_own` | View own consignment & sales info | ✓ | — | ✓* | ✓ | — | Defined; supplier object ownership enforced via `assert_supplier_ownership` (Phase 5 entity link pending) |
| `ocr:process` | Scan / verify nota & OCR documents | ✓ | — | ✓ | — | — | Defined & RBAC-testable (OCR module: Phase 7) |
| `expenses:manage` | Record operational store expenses | ✓ | — | ✓* | — | — | Defined & RBAC-testable (Expenses module: Phase 7+) |
| `reports:read` | View financial/operational reports | ✓ | — | ✓* | — | — | Defined & RBAC-testable (Reports module: Phase 8) |
| `reports:approve` | Owner-level financial report approval | ✓ | — | — | — | — | Defined & RBAC-testable (Reports module: Phase 8) |
| `users:manage` | Manage store accounts (`cashier`/`store_admin`) | ✓ | — | — | — | — | **Implemented & Active in Phase 3 (`/api/v1/users`)** |
| `platform:manage` | Platform administration (`system_admin` / initial `store_owner` provisioning) | — | — | — | — | ✓ | **Implemented & Active in Phase 3 (`/api/v1/users`)** |

\* **PRD Scope Notes:** Exact operational thresholds for `store_admin` access to financial reports (`reports:read` vs owner-only `reports:approve`), expense ceilings, and supplier settlement visibility are defined at the coarse-grained level above in Phase 3 and will be narrowed cleanly when the Consignment (Phase 5) and Financial Reports (Phase 8) modules are built. `system_admin` intentionally has **no** financial report or tenant-data bypass permissions.

---

## 11. Tenant Isolation & Supplier Ownership

Implemented in [`backend/app/core/security/dependencies.py`](../../backend/app/core/security/dependencies.py):

- **Store Scoping (`require_store_scope`):** Resolves `store_id` exclusively from the authenticated server-backed `AuthContext` (rejects `system_admin` and `supplier` accounts from store-scoped routes).
- **Object-Level Isolation (`assert_same_store`):** Verifies `context.store_id == resource_store_id` with **no `system_admin` bypass**. Prevents IDOR across Store A and Store B records.
- **Parameter Spoofing Prevention (`assert_store_parameter_matches_scope`):** Rejects any client-supplied `store_id` query or body parameter that differs from `context.store_id` with HTTP `403`.
- **Supplier Ownership Foundation (`assert_supplier_ownership`):** Requires `role == supplier` and `consignment:read_own`, enforces `resource_supplier_user_id == context.user_id`, and denies profile-scoped access (`context.supplier_id is None`) by default until Phase 5 introduces the `Supplier` entity linkage.

---

## 12. User Provisioning Workflow

Public open registration does **not** exist:

1. **Initial Bootstrap (CLI):** Operators provision the first `system_admin` and initial `Store` + `store_owner` accounts using [`backend/scripts/provision_initial_accounts.py`](../../backend/scripts/provision_initial_accounts.py) via `getpass` interactive prompts (never default passwords).
2. **Store Staff Provisioning (API):** Authenticated `store_owner` accounts create `cashier` and `store_admin` accounts strictly within their own `store_id` via `POST /api/v1/users`.
3. **Controlled Platform Provisioning (API):** Authenticated `system_admin` accounts provision additional `system_admin` or initial `store_owner` accounts for existing stores. Direct unlinked `supplier` creation is blocked until Phase 5.
4. **Invariants Enforced:**
   - Self-role modification / self-elevation is always rejected (`403`).
   - Mass assignment of `role`, `store_id`, or `is_active` inside `PATCH /users/{id}` is rejected (`422 extra_forbidden`).
   - Deactivating or demoting the **last active `store_owner`** of a store (or last active `system_admin`) is blocked (`409 Conflict`).

---

## 13. API Endpoint Documentation

### Authentication (`/api/v1/auth`)

| Method & Path | Auth / Guards | Request Schema | Response Schema | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `POST /api/v1/auth/login` | Public + IP Rate Limit (`429`) | `LoginRequest` (`email`, `password`) | `AuthTokenResponse` (`access_token`, `token_type`, `expires_in`, `user`) | Sets `HttpOnly` refresh cookie + CSRF cookie. Consistent `401` on invalid/inactive. |
| `POST /api/v1/auth/refresh` | Refresh Cookie + CSRF (`403`) + IP Rate Limit (`429`) | Cookie (`kulakan_refresh_token`) + `X-CSRF-Token` | `AuthTokenResponse` | Rotates refresh token; replay revokes session family + clears cookies on `401`. |
| `POST /api/v1/auth/logout` | Refresh Cookie or Bearer + CSRF (`403`) | Cookie / `Authorization: Bearer` + `X-CSRF-Token` | `LogoutResponse` (`status`, `message`) | Revokes session + active refresh tokens, clears cookies. |
| `GET /api/v1/auth/me` | Bearer JWT + Active Session & Account | — | `AuthenticatedUserResponse` | Returns `id`, `full_name`, `email`, `role`, `store_id`, `is_active`, `permissions`. |

### User Management (`/api/v1/users`)

All endpoints require Bearer JWT + active session + (`users:manage` OR `platform:manage`) and enforce tenant isolation.

| Method & Path | Request / Query | Response Schema | Rules |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/users` | `store_id?`, `role?`, `is_active?`, `offset`, `limit` | `UserListResponse` | `store_owner` scoped strictly to own `store_id`; foreign `store_id` rejected (`403`). |
| `GET /api/v1/users/{user_id}` | Path UUID | `UserResponse` | Cross-store user access rejected (`403`). |
| `POST /api/v1/users` | `CreateUserRequest` | `UserResponse` (`201`) | `store_owner` -> `cashier`/`store_admin` only; `system_admin` -> `system_admin`/`store_owner`. |
| `PATCH /api/v1/users/{user_id}` | `UpdateUserRequest` (`full_name?`, `email?`) | `UserResponse` | `extra="forbid"`; normalized email uniqueness checked (`409`). |
| `PATCH /api/v1/users/{user_id}/role` | `UpdateUserRoleRequest` (`role`) | `UserResponse` | Blocks self-role change (`403`), escalation (`403`), last owner demotion (`409`); revokes active sessions. |
| `POST /api/v1/users/{user_id}/deactivate` | Path UUID | `UserResponse` | Blocks last active owner/sysadmin (`409`); revokes all active sessions & refresh tokens immediately. |

---

## 14. Environment Variables

See Section 5 of [`backend/README.md`](../../backend/README.md) and [`backend/.env.example`](../../backend/.env.example) for the complete reference of `JWT_*`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `REFRESH_COOKIE_*`, `CSRF_*`, and `AUTH_*_RATE_LIMIT_PER_MINUTE`.

---

## 15. Security Limitations & Current Boundaries

1. **In-Memory Rate Limiter:** `InMemoryRateLimiter` (`app/core/security/rate_limit.py`) is per-process and single-node only. Multi-worker Uvicorn/Gunicorn or horizontally scaled production deployments require replacing or backing this limiter with Redis.
2. **Deferred Account Lifecycle Features:** Password reset flows, email verification, MFA, account hard-deletion, and public/invite onboarding are intentionally outside Phase 3 (`FR-001` / `FR-002`) and not implemented.
3. **Supplier Entity Linkage Deferred to Phase 5:** `AuthContext.supplier_id` defaults to `None` until Phase 5 adds the `Supplier` table and user linkage; profile-level supplier queries are denied by default until then.
4. **Full AuditLog Table Deferred to Phase 8:** Security events currently emit sanitized structured logs via `app.security.audit` (`audit_events.py`) rather than persisting to a relational `audit_logs` table.
5. **Live Supabase Verification (`AUD-007`):** Because no live Supabase PostgreSQL credentials exist in the workspace, Phase 3 migrations and queries have been verified via SQLite in-memory/file tests and offline PostgreSQL SQL generation (`alembic upgrade head --sql`), not against a live Supabase instance yet.

---

## 16. Testing Commands

Run from `backend/`:

```powershell
# Lint & formatting
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .

# All automated unit tests (live Supabase test skipped by default)
.\.venv\Scripts\pytest.exe -v

# Offline Alembic schema checks (PostgreSQL dialect)
$env:DATABASE_URL="postgresql+psycopg://postgres:pw@localhost:5432/kulakan"
.\.venv\Scripts\alembic.exe heads
.\.venv\Scripts\alembic.exe history
.\.venv\Scripts\alembic.exe upgrade head --sql
```
