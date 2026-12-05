# Phase 9 — Midtrans Dynamic QRIS Payment Integration Architecture

This document records the architecture, security model, state machine, FEFO inventory coordination, and operational deployment requirements for **Kulakan Phase 9 — Midtrans Dynamic QRIS Integration** (`FR-010`, `FR-011`, `FR-012`, PRD §§9.1, 10.4, 15.2, 16.2–16.3, 17.1, 17.5, 18.1, 20.3, 22.5.3–22.5.4).

---

## 1. Midtrans Integration Mode Decision

Kulakan uses **Midtrans Core API v2 Dynamic QRIS** (`POST /v2/charge` with `payment_type="qris"`, `GET /v2/{order_id}/status`, `POST /v2/{order_id}/cancel`, `POST /v2/{order_id}/expire`) rather than Snap or BI-SNAP:

- **Direct QRIS payload:** `/v2/charge` returns `qr_string` (EMVCo string) and `actions` (`generate-qr-code` URL), `transaction_id`, `gross_amount`, `currency`, `transaction_status`, `fraud_status`, and `expiry_time` without redirecting the cashier through a Snap popup.
- **Server-controlled amount & method:** Amount, line items, and currency (`IDR`) are derived strictly from the persisted Phase 8 `Sale` record. Client payloads (`CreateQRISPaymentRequest`) enforce `extra="forbid"` and never accept `amount`, `gross_amount`, or `status`.
- **No frontend gateway keys:** Core API QRIS runs 100% server-to-server using `MIDTRANS_SERVER_KEY` (HTTP Basic Auth) and never exposes gateway credentials to the browser.

---

## 2. Midtrans Access Keys & Credential Separation (Oct 28, 2026 Policy)

Per Midtrans's official Access Keys architecture:

| Credential | Env Variable | Usage | Rotation / Exposure Rules |
| :--- | :--- | :--- | :--- |
| **Server Key** | `MIDTRANS_SERVER_KEY` | Backend HTTP Basic Auth (`base64(server_key + ":")`) for `/v2/charge`, `/v2/{order_id}/status`, `/v2/{order_id}/cancel`, `/v2/{order_id}/expire` | Secret (`SecretStr`); never logged, never returned in API responses, never used to verify webhooks |
| **Signature Secret Key** | `MIDTRANS_SIGNATURE_SECRET_KEY` | Dedicated constant-time SHA-512 verification of Midtrans HTTP Notification webhooks (`SHA512(order_id + status_code + gross_amount + signature_secret_key)`) | Secret (`SecretStr`); never falls back to `MIDTRANS_SERVER_KEY`; zero-downtime rotation supported via `MIDTRANS_SIGNATURE_SECRET_KEY_PREVIOUS` |
| **Merchant ID** | `MIDTRANS_MERCHANT_ID` | Cross-checked against webhook & GET Status `merchant_id` when configured | Prevents cross-merchant payload spoofing |

### Environment Guardrails
- `MIDTRANS_PROVIDER=mock` is strictly **blocked** in `APP_ENV=production`.
- `MIDTRANS_ENVIRONMENT=production` is strictly **blocked** in `APP_ENV=test`.
- `MIDTRANS_NOTIFICATION_URL` and `MIDTRANS_API_BASE_URL` must use `https://` when `APP_ENV=production`.
- Missing credentials fail closed with `HTTP 503 PAYMENT_PROVIDER_UNAVAILABLE` — never silently falling back to mock.

---

## 3. Data Model & Database Invariants (`20261205_0007`)

Five normalized relational tables extend the Phase 8 POS schema:

1. **`payments`** (1-to-1 with `sales.id`): Aggregate payment status (`pending`, `reconciliation_required`, `paid`, `failed`, `expired`, `cancelled`), `reconciliation_status` (`none`, `reconciliation_required`, `reconciled`, `manual_stock_reconciliation_required`), `active_attempt_id`, `gateway_order_id`, `gateway_transaction_id`, `paid_at` (DB check: `status != 'paid' OR paid_at IS NOT NULL`).
2. **`payment_attempts`**: Immutable retry history per `Payment`.
   - `gateway_order_id = "{sale.transaction_number}-P{attempt_number:02d}"` (<= 29 chars, well within Midtrans' 50-char limit) guarantees each QRIS retry has a fresh Midtrans `order_id` while `Sale.transaction_number` stays stable.
   - Partial unique index `uq_payment_attempts_one_active_per_payment` enforces **at most one active attempt** (`initiating`, `pending`, `reconciliation_required`) per `Payment` at the database level.
   - Store-scoped unique `(store_id, idempotency_key)` prevents duplicate charge creation on network/UI retries.
3. **`payment_notification_events`**: Durable webhook inbox storing sanitized diagnostic subsets (never storing `signature_key` or credentials), `verification_status`, `processing_status`, and unique deterministic `event_dedup_key` (`midtrans:{tx_id}:{order_id}:{status}:{code}:{fraud}`).
4. **`payment_status_histories`**: Append-only transition audit trail (`previous_status`, `new_status`, `gateway_transaction_status`, `source`, `reason`, `actor_id`, `created_at`).
5. **`stock_reservations`**: Temporary FEFO batch locks holding `reserved_quantity > 0` in status `active`, `consumed`, or `released` with nullable `expires_at` aligned strictly to Midtrans's returned `expiry_time` (never fabricating local TTL timers).

---

## 4. State Machine & Failure / Reconciliation Flows

### Payment Creation (Two-Phase Durable Flow)
1. Validate confirmed `Sale` (`awaiting_payment`, `expired`, or `failed`), idempotency key, and single active attempt lock.
2. Reserve FEFO batches in `stock_reservations` (subtracting already-active reservations across concurrent orders; **never decrementing `inventory_batches.remaining_quantity`**) and commit `PaymentAttempt(status="initiating")`.
3. Invoke Midtrans `POST /v2/charge` outside DB locks.
4. Persist outcome:
   - **Success (`201`):** Store `qr_string`, `qr_code_url`, `gateway_transaction_id`, and Midtrans `expiry_time`; transition attempt to `pending`.
   - **Timeout / 5xx / transport drop:** Mark `reconciliation_required`, **preserve** stock reservations, and return `504` / `502` with `payment_id` so staff/automation reconciles via `GET /v2/{order_id}/status`.
   - **Definitive 4xx rejection (`400`, `406`, `401`/`403`, `429`):** Mark attempt `failed`, release stock reservations cleanly, and return structured error.

### Webhook & GET Status Verification (`FR-011`)
- Public endpoint `POST /api/v1/payments/webhooks/midtrans` requires **no user session**, is rate-limited (`PAYMENT_WEBHOOK_RATE_LIMIT_PER_MINUTE`), verifies SHA-512 signature in constant time FIRST, tolerates unknown Midtrans JSON fields (`extra="ignore"`), and validates `order_id`, `transaction_id`, `merchant_id`, `gross_amount`, `currency`, and `payment_type`.
- Verified `PaymentNotificationEvent` persistence, `Payment`/`PaymentAttempt`/`Sale` status update, and FEFO stock deduction execute in **one single atomic database transaction**. Any DB failure rolls back completely and returns non-2xx so Midtrans retries safely.
- **Monotonicity & out-of-order protection:** Once `PAID`, delayed `pending`/`expire`/`deny` notifications are recorded as `ignored_out_of_order` and never downgrade payment status or double-deduct stock.
- **Safe cancellation:** `POST /api/v1/payments/{payment_id}/cancel` calls Midtrans `/v2/{order_id}/cancel` first; if Midtrans returns `412` (already settled or expired), the backend automatically queries `GET /v2/{order_id}/status` and reconciles against Midtrans truth so a paid order is never cancelled.

### FEFO Stock Reservation & Single Deduction (`FR-012` & `FR-026`)
- `DatabaseStockReservationPort` wires directly into Phase 8 `StockValidationService`, ensuring both POS cart checkout and concurrent QRIS creation see `remaining_quantity - active_reserved_quantity`.
- Verified settlement atomically executes guarded SQL updates (`WHERE remaining_quantity >= qty AND status = 'active'`) + append-only `StockMovement(movement_type="sale_deduction", reference_type="sale", reference_id=str(sale.id))` using Phase 6's deterministic idempotency keys, marks reservations `consumed`, and transitions `Sale.status = "paid"` + `Sale.stock_deduction_status = "deducted"`.
- **Late verified success after expiry release:** Attempts fresh FEFO reallocation across unreserved stock. If unreserved stock is exhausted, the backend **never drops verified funds**, **never lets `remaining_quantity` go negative**, and **never fabricates `StockMovement` rows** — it records `Sale.status = "paid"`, keeps `stock_deduction_status = "not_deducted"`, flags `reconciliation_status = "manual_stock_reconciliation_required"`, and logs a high-priority `AuditLog`.
- **Receipt gating:** Phase 8 `GET /api/v1/pos/sales/{sale_id}/receipt/final` remains strictly blocked (`HTTP 409`) while `pending`/`expired`/`failed` and unlocks automatically once `Sale.status == "paid"` with `paid_at` and `payment_reference`.

---

## 5. REST API Endpoints (`/api/v1/payments`)

| Method & Path | Access Control | Purpose |
| :--- | :--- | :--- |
| `POST /api/v1/payments/qris` | `POS_ACCESS` + `SALES_CREATE` (store-scoped) | Create or retry Dynamic QRIS payment (`Idempotency-Key` supported; no client amount allowed) |
| `GET /api/v1/payments/{payment_id}` | `SALES_READ` or `REPORTS_READ` (store-scoped) | Fetch Payment & active/latest QRIS attempt |
| `GET /api/v1/payments/by-sale/{sale_id}` | `SALES_READ` or `REPORTS_READ` (store-scoped) | Lookup Payment by Sale ID |
| `GET /api/v1/payments/{payment_id}/qris` | `SALES_READ` or `REPORTS_READ` (store-scoped) | Fetch safe QRIS display payload (`qr_string`, `qr_code_url`, `qris_expires_at`) |
| `GET /api/v1/payments/{payment_id}/attempts` | `SALES_READ` or `REPORTS_READ` (store-scoped) | Inspect all retry attempts & status transition audit history |
| `POST /api/v1/payments/{payment_id}/status/check` | `POS_ACCESS` + `SALES_CREATE` (store-scoped) | Trigger authoritative Midtrans `GET /v2/{order_id}/status` inquiry |
| `POST /api/v1/payments/{payment_id}/reconcile` | `POS_ACCESS` + `SALES_CREATE` or `REPORTS_APPROVE` (store-scoped) | Reconcile timed-out, pending, or delayed-webhook payments |
| `POST /api/v1/payments/{payment_id}/cancel` | `POS_ACCESS` + `SALES_CREATE` (store-scoped) | Notify Midtrans `/cancel` first (with `412` auto-reconcile) and release reservations |
| `POST /api/v1/payments/webhooks/midtrans` | Public (rate-limited + SHA-512 signature verified) | Receive & durably process Midtrans HTTP notifications |

---

## 6. Deployment Prerequisites for Live Sandbox & Production Verification

Automated tests verify all Core API v2 contracts, signature verification, failure modes, and FEFO stock atomicity using `httpx.MockTransport` and `MockPaymentProvider` without sending real transactions. Before declaring live production readiness, operations must complete:

1. Obtain real Midtrans Sandbox (then Production) **Merchant ID**, **Server Key**, and dedicated **Signature Secret Key** from Midtrans Dashboard (MAP) and inject via environment secrets (`MIDTRANS_MERCHANT_ID`, `MIDTRANS_SERVER_KEY`, `MIDTRANS_SIGNATURE_SECRET_KEY`).
2. Confirm QRIS payment channel activation on the Midtrans merchant account (and configure `MIDTRANS_QRIS_ACQUIRER` if required by the merchant agreement).
3. Configure a publicly reachable **HTTPS** webhook URL (`https://<domain>/api/v1/payments/webhooks/midtrans`) in Midtrans Dashboard -> Settings -> Configuration -> Payment Notification URL and in `MIDTRANS_NOTIFICATION_URL`.
4. Run end-to-end live Sandbox verification (charge QRIS -> simulate payment in Midtrans Sandbox Simulator -> verify real webhook delivery, signature match, FEFO deduction, and final receipt -> verify expiry & cancel flows).
5. Replace the in-memory webhook rate limiter with a distributed store (e.g., Redis) if deploying horizontally across multiple worker processes.
