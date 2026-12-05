# Kulakan Phase 12 — Operational Dashboard, Notifications & Activity Audit Architecture

This document specifies the implemented backend architecture for **Phase 12 — Operational Dashboard, Notifications & Activity Logging**, covering PRD requirements **FR-034 (Operational Dashboard [P0])**, **FR-035 (Expiry and Stock Alerts [P1])**, **FR-036 (Supplier Reconciliation Alerts [P1])**, **FR-037 (Activity Logging [P0])**, and **FR-038 (Transaction Integrity [P0])** alongside PRD §§11.2, 13.3, 14–18, and 20–22.

---

## 1. Operational Dashboard Architecture (FR-034 & FR-038)

The Phase 12 dashboard is a **strictly read-only aggregation layer** (`app/modules/dashboard/`) that never mutates transactions, inventory batches, reservations, financial reports, or settlement states.

### Key Architectural Principles
- **Zero Business-Logic Duplication:** Financial totals (net sales, COGS, operating expenses, gross/net profit, consignment net sales, and estimated supplier entitlement) are computed directly via Phase 11's `FinancialCalculationEngine(session).compute(...)`, ensuring cent-for-cent parity with `FinancialReport`.
- **Batch-Accurate Inventory & Reservations:** Available sellable stock is aggregated directly from `inventory_batches` (`GROUP BY product_id`), excluding expired batches (`expiry_date < business_today` or `status = 'expired'`) and `pending_inspection` batches, and subtracting active `stock_reservations` (`status = 'active'`).
- **Store-Timezone Period Resolution:** Every dashboard endpoint resolves period bounds using `store.timezone` (default `Asia/Jakarta`) via `DashboardPeriodPreset`:
  - `today` (default)
  - `yesterday`
  - `last_7_days` (inclusive 7-day window ending `business_today`)
  - `current_month` (`1st` of current store month through `business_today`)
  - `custom` (requires `start_date` and `end_date`; validates `start_date <= end_date` and max span `<= 366` days)
- **Bounded SQL Execution:** Uses SQL `GROUP BY` / `CASE` aggregations to prevent N+1 queries and stay well below the PRD **< 3.0 seconds** dashboard load target.

---

## 2. Dashboard API Documentation

All dashboard endpoints are mounted under `/api/v1/dashboard` and require a valid Bearer access token.

| Method | Path | Primary Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/dashboard/overview` | `store_owner`, `store_admin` | Full operational overview combining all 8 FR-034 metrics plus unread notification counts |
| `GET` | `/api/v1/dashboard/inventory-summary` | `store_owner`, `store_admin` | Batch-derived sellable stock, active reservations, low-stock & out-of-stock breakdowns |
| `GET` | `/api/v1/dashboard/expiry-summary` | `store_owner`, `store_admin` | Near-expiry, expired, pending-inspection, and unknown-expiry batch summary using `stores.expiry_warning_days` |
| `GET` | `/api/v1/dashboard/consignment-summary` | `store_owner`, `store_admin`, `supplier` (own-scope only) | Consignment sales, stock, estimated supplier entitlement, and settlement/report statuses |
| `GET` | `/api/v1/dashboard/payment-summary` | `store_owner`, `store_admin`, `cashier` | Payment status counts/amounts, QRIS vs. cash split, pending & reconciliation-required queues |

### Common Period Query Parameters
Used by `/overview`, `/consignment-summary`, and `/payment-summary`:
- `period`: `today | yesterday | last_7_days | current_month | custom` (default `today`)
- `start_date`: `YYYY-MM-DD` (required when `period=custom`)
- `end_date`: `YYYY-MM-DD` (required when `period=custom`)
- `store_id`: optional `UUID` (validated against `AuthContext.store_id`; cross-store parameter spoofing returns `403 Forbidden`)

### Example — `GET /api/v1/dashboard/overview?period=today`
```json
{
  "store_id": "745763ef-6cc4-46b4-89b5-2f49b4c64240",
  "generated_at": "2026-12-05T04:39:07.616053Z",
  "period": {
    "preset": "today",
    "period_start": "2026-12-05",
    "period_end": "2026-12-05",
    "timezone": "Asia/Jakarta"
  },
  "revenue": {
    "gross_sales": "125000.00",
    "discount_total": "0.00",
    "net_sales": "125000.00",
    "cash_received_total": "125000.00",
    "qris_sales_total": "75000.00",
    "cash_sales_total": "50000.00",
    "store_owned_sales_total": "50000.00",
    "consignment_sales_total": "75000.00"
  },
  "transactions": {
    "total_transactions": 5,
    "paid_count": 2,
    "awaiting_payment_count": 1,
    "draft_count": 0,
    "failed_count": 1,
    "expired_count": 1,
    "cancelled_count": 0
  },
  "payment_status": {
    "paid_count": 2,
    "paid_amount": "125000.00",
    "pending_count": 1,
    "pending_amount": "40000.00",
    "failed_count": 1,
    "expired_count": 1,
    "reconciliation_required_count": 0
  },
  "inventory": {
    "total_active_products": 3,
    "total_available_sellable_units": 31,
    "total_reserved_units": 2,
    "out_of_stock_products_count": 0,
    "low_stock_products_count": 1,
    "unconfigured_threshold_products_count": 2
  },
  "expiry": {
    "expiry_warning_days": 3,
    "near_expiry_batches_count": 1,
    "near_expiry_units": 10,
    "expired_batches_count": 1,
    "expired_units": 4,
    "pending_inspection_batches_count": 0,
    "unknown_expiry_batches_count": 0
  },
  "consignment": {
    "consignment_units_sold": 3,
    "consignment_net_sales": "75000.00",
    "estimated_supplier_entitlement": "60000.00",
    "estimated_store_commission": "15000.00",
    "unattributed_consignment_sales": "0.00",
    "pending_settlement_statements_count": 1,
    "pending_approval_reports_count": 1
  },
  "expenses": {
    "recorded_expenses_count": 2,
    "total_operating_expenses": "18000.00",
    "estimated_store_owned_cogs": "30000.00",
    "estimated_net_profit": "2000.00"
  },
  "notifications": {
    "unread_count": 3,
    "unresolved_count": 3
  }
}
```

### Example — Supplier Scoped `GET /api/v1/dashboard/consignment-summary`
When called by a `supplier` account (`CONSIGNMENT_READ_OWN`), the response sets `scope: "supplier_own"`, restricts batches and settlement statements to that supplier's own ID, shows **approved-report** statements only, and omits store-private totals (`store_consignment_commission: null`, `pending_approval_reports_count: null`).

---

## 3. Dashboard Metric Data Sources (Cross-Phase Lineage)

| # | PRD FR-034 Metric | Source Module / Tables | Exact Rule |
| :---: | :--- | :--- | :--- |
| 1 | **Omzet Hari Ini / Periode** | Phase 11 `FinancialCalculationEngine` (`sales`, `sale_items`, `payments`) | Realized `paid` sales within period (`paid_at` in `store.timezone`); excludes `draft`, `awaiting_payment`, `failed`, `expired`, `cancelled` |
| 2 | **Jumlah Transaksi** | Phase 8 `sales` | Grouped by `sales.status` within period (`COALESCE(paid_at, transaction_date)` in `store.timezone`) |
| 3 | **Status Pembayaran** | Phase 9 `payments` | Grouped by `payments.status` and `reconciliation_status` (`COALESCE(paid_at, created_at)` in `store.timezone`) |
| 4 | **Stok Tersedia** | Phase 4 `products` + Phase 6 `inventory_batches` + Phase 9 `stock_reservations` | Sum of active, non-expired, non-`pending_inspection` batch `remaining_quantity` minus active `reserved_quantity` |
| 5 | **Produk Mendekati Kedaluwarsa** | Phase 6 `inventory_batches` + `stores.expiry_warning_days` | Batches with `remaining_quantity > 0` and `business_today <= expiry_date <= business_today + warning_days` (expired: `expiry_date < business_today`) |
| 6 | **Barang Konsinyasi Terjual** | Phase 11 `FinancialCalculationEngine` (`stock_movements` + `inventory_batches` + `sale_items`) | Verified `sale_deduction` movements on `source_type = 'consignment'` batches within period |
| 7 | **Pengeluaran** | Phase 11 `expenses` (via `FinancialCalculationEngine`) | Sum of `status = 'recorded'` operational expenses by `expense_date` (excludes `voided`) |
| 8 | **Estimasi Hak Bagi Hasil** | Phase 11 `FinancialCalculationEngine` + `supplier_settlement_statements` + `financial_reports` | Active agreement share terms applied to verified consignment sales; never auto-approves or auto-pays suppliers |

---

## 4. Notification Architecture & Scheduled Evaluation (FR-035, FR-036)

### In-App Channel & Provider Abstraction
Per PRD §17.4, Phase 12 prioritizes persistent **in-app** notifications stored in PostgreSQL (`notifications` table) with no mandatory paid external channels (WhatsApp/SMS/email/Telegram). Delivery is abstracted cleanly behind:
- `app/integrations/notification_provider/base.py` — `NotificationDeliveryProvider` ABC (`channel`, `deliver(notification)`)
- `app/integrations/notification_provider/in_app.py` — `InAppNotificationProvider` (returns structured delivery receipts for persistent in-app rows)

### Multi-Worker-Safe Evaluation (No Infinite Polling Threads)
Background in-process polling threads duplicate work across Uvicorn workers. Instead, Kulakan provides two safe, idempotent evaluation entrypoints backed by `OperationalAlertEngine`:
1. **Scheduled CLI Runner (`backend/scripts/run_alert_checks.py`)** — Designed for cron, Cloud Scheduler, systemd timer, or Kubernetes CronJob:
   ```powershell
   # Evaluate all active stores (from backend/)
   .\.venv\Scripts\python.exe -m scripts.run_alert_checks

   # Evaluate a specific store or deterministic date
   .\.venv\Scripts\python.exe -m scripts.run_alert_checks --store-id <STORE_UUID> --as-of-date 2026-12-05
   ```
2. **Authorized On-Demand API (`POST /api/v1/notifications/evaluate`)** — Triggerable by `store_owner` or `store_admin` (`notifications:manage`).
3. **Event-Driven Hooks** — Integrated directly inside:
   - `FinancialReportService` (`submit_for_approval`, `approve_report`, `create_revision`, `mark_statement_settled`, `mark_statement_disputed`) → syncs `supplier_reconciliation` notifications immediately.
   - `PaymentStatusEngine` (`manual_stock_reconciliation_required`, `failed`, `expired`) → emits `transaction_status` alerts immediately.

---

## 5. Notification Trigger Conditions, Lifecycle & Deduplication

| `notification_type` | Trigger Condition | Default Severity | Recipients | Auto-Resolution Condition |
| :--- | :--- | :--- | :--- | :--- |
| `expiry_warning` (near) | Active batch `remaining_quantity > 0` with `0 <= days_until_expiry <= expiry_warning_days` | `warning` (`critical` if `<= 1` day) | Active `store_owner` & `store_admin` | Batch depleted, disposed/inactive, or expiry date updated beyond window |
| `expiry_warning` (expired) | Active batch `remaining_quantity > 0` with `expiry_date < business_today` | `critical` | Active `store_owner` & `store_admin` | Batch quantity reaches `0` or marked inactive/disposed |
| `low_stock` | Active product with configured threshold (`product.min_stock_threshold` or `store.default_min_stock_threshold`) where `available_sellable <= threshold` | `critical` if `available_sellable == 0`, else `warning` | Active `store_owner` & `store_admin` | Available sellable stock rises above threshold, or threshold cleared/product deactivated |
| `report_approval_required` / `reconciliation_review` | Report submitted (`pending_approval`) → owner/admin; report `approved` with unsettled supplier statements → owner/admin + linked `supplier` (own statement only); statement `disputed` → owner/admin | `info` / `warning` / `critical` | `store_owner` & `store_admin` (plus linked `supplier` **only after owner approval**) | Report approved/superseded or statement marked `settled` |
| `transaction_status` | Payment enters `manual_stock_reconciliation_required`, `failed`, or `expired` | `critical` (manual reconciliation) / `warning` | `store_owner`, `store_admin` (and cashier for own expired/failed checkout where relevant) | Manually resolved by operator or payment reconciled |

### Idempotency & State Separation
- **Active Partial Unique Index:** `uq_notifications_store_recipient_active_dedup` on `(store_id, recipient_user_id, deduplication_key) WHERE resolved_at IS NULL` guarantees repeated cron runs, concurrent workers, or repeated API triggers never create duplicate active alerts.
- **Read vs. Resolved Separation:**
  - `is_read` / `read_at` is **strictly personal** to `recipient_user_id`. Marking a notification read NEVER resolves the underlying operational condition or affects other recipients.
  - `resolved_at` / `resolved_by` / `resolution_reason` marks the operational alert resolved (either automatically by `OperationalAlertEngine` once the underlying batch/stock/settlement condition clears, or manually via `PATCH /api/v1/notifications/{id}/resolve` by `store_owner` / `store_admin`).

---

## 6. Notification & Alert Settings API Documentation

| Method | Path | Permission | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/notifications` | `notifications:read` | List authenticated user's own notifications (`notification_type`, `severity`, `is_read`, `is_resolved`, `offset`, `limit`) |
| `GET` | `/api/v1/notifications/unread-count` | `notifications:read` | Unread & unresolved counters grouped `by_type` and `by_severity` |
| `PATCH` | `/api/v1/notifications/read-all` | `notifications:read` | Mark all unread notifications of the authenticated user as read (never modifies `resolved_at`) |
| `PATCH` | `/api/v1/notifications/{notification_id}/read` | `notifications:read` | Mark a single notification addressed to the authenticated user as read |
| `PATCH` | `/api/v1/notifications/{notification_id}/resolve` | `notifications:manage` | Manually resolve an active notification in the same store with mandatory `reason` (min 3 chars) |
| `POST` | `/api/v1/notifications/evaluate` | `notifications:manage` | Trigger idempotent expiry, low-stock, and reconciliation alert sweep for the store |
| `GET` | `/api/v1/settings/notification` | `notifications:manage` | Read store `expiry_warning_days`, `timezone`, nullable `default_min_stock_threshold`, and channel preferences |
| `PUT` | `/api/v1/settings/notification` | `notifications:manage` | Update store alert thresholds & preferences (records immutable audit event `store.notification_settings_updated`) |

### Example — `PUT /api/v1/settings/notification`
Request:
```json
{
  "expiry_warning_days": 5,
  "default_min_stock_threshold": 10,
  "preferences": {
    "in_app_enabled": true,
    "expiry_alerts_enabled": true,
    "low_stock_alerts_enabled": true,
    "reconciliation_alerts_enabled": true,
    "transaction_alerts_enabled": true
  }
}
```
Response (`200 OK`):
```json
{
  "store_id": "745763ef-6cc4-46b4-89b5-2f49b4c64240",
  "timezone": "Asia/Jakarta",
  "expiry_warning_days": 5,
  "default_min_stock_threshold": 10,
  "is_default_min_stock_configured": true,
  "supported_channels": ["in_app"],
  "preferences": {
    "in_app_enabled": true,
    "expiry_alerts_enabled": true,
    "low_stock_alerts_enabled": true,
    "reconciliation_alerts_enabled": true,
    "transaction_alerts_enabled": true
  },
  "updated_at": "2026-12-05T04:39:07.616053Z"
}
```

---

## 7. Alert Configuration & Unconfigured Minimum Stock Policy

Per PRD rules, **Kulakan never fabricates an arbitrary universal minimum stock threshold**:
- Both `products.min_stock_threshold` and `stores.default_min_stock_threshold` default to `NULL`.
- Effective threshold precedence per product:
  1. `product.min_stock_threshold` (if not `NULL`) → `threshold_source = "product"`
  2. `store.default_min_stock_threshold` (if not `NULL`) → `threshold_source = "store_default"`
  3. Otherwise `effective_threshold = None` → `threshold_source = "unconfigured"`
- Products with `threshold_source = "unconfigured"` are transparently counted in `unconfigured_threshold_products_count` and **never trigger assumed low-stock alerts**.
- Per-product thresholds can be configured via `POST /api/v1/products` or `PATCH /api/v1/products/{product_id}` (`min_stock_threshold: int | null`).

---

## 8. Activity Logging Architecture & FR-037 Event Mapping

Phase 12 extends the existing append-only `audit_logs` table (no duplicate `activity_logs` table) and `AuditService.record_event(...)` with:
- **`actor_role`**: automatically resolved from `users.role` if not explicitly passed.
- **`previous_value` & `new_value`**: structured JSON/JSONB before/after snapshots recursively sanitized via `sanitize_log_value(...)` (secrets, passwords, tokens, and API keys are always redacted).
- **`correlation_id`**: automatically populated from `request_id_ctx.get()` (`X-Request-ID`).
- **Strict Immutability:** Exposed exclusively via read-only endpoints `GET /api/v1/audit-logs` and `GET /api/v1/audit-logs/{audit_log_id}` (`audit:read`). No `PUT`, `PATCH`, or `DELETE` endpoints exist.

### All 8 Required FR-037 Business Activities

| # | FR-037 Activity | Domain Service Hook | Recorded `action` Value(s) |
| :---: | :--- | :--- | :--- |
| 1 | Sale creation | `CartService.create_cart` / `CheckoutService.confirm_checkout` | `sale.created`, `sale.confirmed` |
| 2 | Sale modification / cancellation | `CartService.{add_item,update_item,remove_item}` / `CheckoutService.cancel_sale` | `sale.modified`, `sale.cancelled` |
| 3 | Product price modification | `ProductService.update_product` | `product.price_changed` (with `previous_value.sale_price` & `new_value.sale_price`) |
| 4 | Consignment goods receiving | `ConsignmentReceiptService.{create_receipt,confirm_receipt}` | `consignment_receipt.created`, `consignment_receipt.confirmed` |
| 5 | Inventory adjustment | `InventoryAdjustmentService.create_adjustment` | `inventory.adjusted` (with `previous_value.remaining_quantity` & `new_value.remaining_quantity`) |
| 6 | OCR document processing | `OCRVerificationService.{update_fields,approve_document,reject_document}` | `ocr_document.fields_updated`, `ocr_document.approved`, `ocr_document.rejected` |
| 7 | Financial report approval | `FinancialReportService.{submit_for_approval,approve_report,create_revision}` | `financial_report.submitted_for_approval`, `financial_report.approved`, `financial_report.revised` |
| 8 | Consignment sharing agreement modification | `ConsignmentAgreementService.{update_agreement,approve_agreement,terminate_agreement}` | `consignment_agreement.updated`, `consignment_agreement.approved`, `consignment_agreement.terminated` |

Additional Phase 12 audit actions: `store.notification_settings_updated`, `notification.resolved`.

---

## 9. Complete 5-Role RBAC Permission Matrix (Phase 12)

| Endpoint / Capability | `store_owner` | `store_admin` | `cashier` | `supplier` | `system_admin` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `GET /api/v1/dashboard/overview` | Allow (own store) | Allow (own store) | `403` | `403` | `403` |
| `GET /api/v1/dashboard/inventory-summary` | Allow (own store) | Allow (own store) | `403` | `403` | `403` |
| `GET /api/v1/dashboard/expiry-summary` | Allow (own store) | Allow (own store) | `403` | `403` | `403` |
| `GET /api/v1/dashboard/consignment-summary` | Allow (full store) | Allow (full store) | `403` | Allow (`supplier_own` approved-only) | `403` |
| `GET /api/v1/dashboard/payment-summary` | Allow (own store) | Allow (own store) | Allow (own store) | `403` | `403` |
| `GET /api/v1/notifications`, `/unread-count`, `PATCH /read*` | Allow (own inbox) | Allow (own inbox) | Allow (own inbox) | Allow (own inbox) | `403` |
| `PATCH /api/v1/notifications/{id}/resolve` | Allow (own store) | Allow (own store) | `403` | `403` | `403` |
| `POST /api/v1/notifications/evaluate` | Allow (own store) | Allow (own store) | `403` | `403` | `403` |
| `GET/PUT /api/v1/settings/notification` | Allow (own store) | Allow (own store) | `403` | `403` | `403` |
| `GET /api/v1/audit-logs`, `/{id}` | Allow (own store) | Allow (own store) | `403` | `403` | `403` |

- **Cross-Store Isolation:** Supplying another store's `store_id` query/body parameter or accessing another store's notification/audit ID strictly returns `403 Forbidden`.
- **`system_admin` Boundary:** Platform `system_admin` (`store_id = None`) receives no automatic bypass into private tenant operational dashboards, notifications, settings, or store audit logs.

---

## 10. Database Migration `20261205_0010`

File: [`backend/migrations/versions/20261205_0010_phase12_dashboard_notifications_and_audit.py`](../../backend/migrations/versions/20261205_0010_phase12_dashboard_notifications_and_audit.py) (revises `20261205_0009`).

- **`stores` table:**
  - `default_min_stock_threshold INTEGER NULL` (`CHECK (default_min_stock_threshold IS NULL OR default_min_stock_threshold >= 0)`)
  - `notification_preferences_json JSON/JSONB NULL`
- **`products` table:**
  - `min_stock_threshold INTEGER NULL` (`CHECK (min_stock_threshold IS NULL OR min_stock_threshold >= 0)`)
- **`audit_logs` table:**
  - `actor_role VARCHAR(32) NULL`
  - `previous_value JSON/JSONB NULL`
  - `new_value JSON/JSONB NULL`
  - `correlation_id VARCHAR(64) NULL`
  - Indexes: `ix_audit_logs_correlation_id`, `ix_audit_logs_store_action_created`, `ix_audit_logs_store_actor_created`
- **`notifications` table (new — 34th schema table):**
  - Columns: `id`, `store_id`, `recipient_user_id`, `notification_type`, `severity`, `channel`, `title`, `message`, `entity_type`, `entity_id`, `deduplication_key`, `is_read`, `read_at`, `resolved_at`, `resolved_by`, `resolution_reason`, `metadata_json`, `created_at`, `updated_at`
  - Check constraints: `valid_notification_type`, `valid_severity`, `valid_channel`, `consistent_read_state`
  - Partial unique index: `uq_notifications_store_recipient_active_dedup` (`WHERE resolved_at IS NULL`)
  - Query indexes: `ix_notifications_recipient_read_created`, `ix_notifications_store_type_resolved`, `ix_notifications_entity`
- Full reversible `downgrade()` verified against SQLite (`0010 -> 0009 -> 0010`) and PostgreSQL offline DDL (`alembic upgrade head --sql`).

---

## 11. Testing & Measured Performance

### Test Suites
- **Unit (`tests/unit/test_phase12_dashboard_notifications_audit.py`):** Period resolution & WIB timezone edge cases, DB constraints & partial unique deduplication, alert engine rules (near-expiry, expired, unconfigured vs. product vs. store-default thresholds, active reservations, idempotency, auto-resolution), `AuditService` redaction/role/correlation capture, and idempotent CLI runner `scripts.run_alert_checks`.
- **Integration (`tests/integration/test_phase12_api.py`):** Empty-DB safety, cent-for-cent Phase 11 parity across all 8 FR-034 metrics, full notification/settings/reconciliation lifecycle, all 8 FR-037 activity log hooks + immutability, full 5-role RBAC + supplier isolation + cross-store security, and performance + 4-thread concurrent read safety.

### Measured Benchmark (30 Products, 60 Batches, 50 Paid Sales, 20 Expenses)
Measured on local SQLite test workload via `TestClient` + SQLAlchemy `before_cursor_execute` listener:

| Endpoint | HTTP Status | Measured Latency | SQL Statement Count | PRD Target |
| :--- | :---: | :---: | :---: | :---: |
| `GET /api/v1/dashboard/overview` | `200` | `309.50 ms` | `28` | `< 3,000 ms` |
| `GET /api/v1/dashboard/inventory-summary` | `200` | `17.09 ms` | `5` | `< 3,000 ms` |
| `GET /api/v1/dashboard/expiry-summary` | `200` | `18.94 ms` | `7` | `< 3,000 ms` |
| `GET /api/v1/dashboard/consignment-summary` | `200` | `39.18 ms` | `19` | `< 3,000 ms` |
| `GET /api/v1/dashboard/payment-summary` | `200` | `14.30 ms` | `6` | `< 3,000 ms` |

---

## 12. Known Limitations & Phase 13 Frontend Readiness

- **External Delivery Channels Deferred:** Only persistent `in_app` notifications are enabled in Phase 12. Adding email/WhatsApp/push later requires implementing a new `NotificationDeliveryProvider` subclass without changing alert engine or DB schemas.
- **Scheduler Execution Responsibility:** `scripts/run_alert_checks.py` must be invoked by an external scheduler (cron / Cloud Scheduler / Kubernetes CronJob) in deployed environments to detect time-based expiry transitions automatically between user requests.
- **No In-App Streaming Push (SSE/WebSocket):** Phase 13 Next.js frontend should poll `GET /api/v1/notifications/unread-count` for the header badge and fetch `/api/v1/dashboard/overview` on dashboard mount/filter change.
- **Read-Only Audit Trail Retention:** `audit_logs` is append-only; archival/partitioning policy for multi-year production volumes can be added at the PostgreSQL ops layer without API changes.
