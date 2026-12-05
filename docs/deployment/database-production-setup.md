# Database Production Readiness — Kulakan (Supabase PostgreSQL)

**Versi Dokumen:** 1.0  
**Tanggal:** 2026-12-05  
**Acuan:** STEP 3 — Database Production Readiness (`backend/app/db/`, `backend/migrations/`, `infra/deployment/supabase-rls-baseline.sql`).

---

## 1. Validasi Skema Aktual (34 Tabel Aplikasi + `alembic_version`)

Seluruh entitas PRD Phase 3–12 telah divalidasi pada metadata SQLAlchemy (`app.db.models.Base.metadata`) dan sinkron dengan 10 migrasi Alembic berurutan:

| Domain | Tabel Aktual (`public.*`) |
| :--- | :--- |
| **Auth, Tenant & RBAC** | `stores`, `users`, `user_sessions`, `refresh_tokens`, `audit_logs` |
| **Katalog Produk** | `products`, `product_aliases` |
| **Pemasok & Konsinyasi** | `suppliers`, `supplier_qr_identities`, `supplier_products`, `consignment_agreements`, `consignment_receipts`, `consignment_receipt_items` |
| **Inventori & FEFO** | `inventory_batches`, `stock_movements`, `stock_reservations` |
| **POS & Pembayaran QRIS** | `sales`, `sale_items`, `payments`, `payment_attempts`, `payment_notification_events`, `payment_status_histories` |
| **Vision OCR** | `ocr_documents`, `ocr_extractions`, `ocr_extraction_fields`, `ocr_extraction_line_items`, `ocr_revision_histories`, `ocr_duplicate_matches` |
| **Keuangan & Bagi Hasil** | `expenses`, `financial_reports`, `financial_report_revisions`, `supplier_settlement_statements`, `supplier_settlement_lines` |
| **Notifikasi** | `notifications` |
| **Metadata Migrasi** | `alembic_version` |

---

## 2. Validasi Migrasi Alembic

- **Single Head Verified:** `alembic heads` → `20261205_0010 (head)` (tidak ada cabang/konflik).
- **Rantai Migrasi Lengkap (10 revisi):** `20261204_0001` → `20261204_0002` → `20261204_0003` → `20261204_0004` → `20261205_0005` → `20261205_0006` → `20261205_0007` → `20261205_0008` → `20261205_0009` → `20261205_0010`.
- **Verifikasi Offline PostgreSQL DDL:** `alembic upgrade head --sql` berhasil men-generate **`1.536` baris DDL PostgreSQL** bersih lengkap dengan foreign key, check constraint (`remaining_quantity >= 0`, `downstream_posting_requires_approval`), dan partial unique index (`uq_notifications_store_recipient_active_dedup`, active QR uniqueness, active payment attempt uniqueness).
- **Prosedur Aman Migrasi Staging/Production:**
  1. Ambil backup database terlebih dahulu (`infra/deployment/backup-postgres.ps1` atau snapshot Supabase).
  2. Gunakan `DATABASE_DIRECT_URL` (port `5432`, `?sslmode=require`) agar Alembic tidak terhalang Transaction Pooler.
  3. Jalankan `alembic current`, tinjau `alembic upgrade head --sql`, lalu jalankan `alembic upgrade head`.
  4. **DILARANG** menjalankan `alembic downgrade` secara otomatis di production yang dapat menghapus data transaksi aktif.

---

## 3. Supabase Security & Row-Level Security (RLS)

Karena Kulakan menggunakan arsitektur **Single Backend-Managed Identity** (FastAPI menjadi satu-satunya klien yang mengakses PostgreSQL; frontend tidak pernah memegang `SUPABASE_SERVICE_ROLE_KEY` maupun memanggil PostgREST):
1. Terapkan `infra/deployment/supabase-rls-baseline.sql` setelah `alembic upgrade head` pada staging lalu production.
2. Skrip tersebut:
   - Mengaktifkan `ENABLE ROW LEVEL SECURITY` pada seluruh 35 tabel (`public.*`) dengan kebijakan **default-deny** terhadap role `anon` dan `authenticated`.
   - Mencabut seluruh hak akses (`REVOKE ALL`) tabel & sequence dari role `anon` dan `authenticated` serta mengatur `ALTER DEFAULT PRIVILEGES`.
3. Pastikan `DATABASE_URL` selalu memakai TLS (`?sslmode=require`) dan **tidak pernah** diekspos ke frontend atau log.

---

## 4. Koneksi, Pooling & Catatan Performa Query

- **Session Pooler / Direct (Port `5432`):** Gunakan `DATABASE_DISABLE_PREPARED_STATEMENTS=false`, `DATABASE_POOL_SIZE=5..10`, `DATABASE_MAX_OVERFLOW=10`, `DATABASE_POOL_RECYCLE=1800`, `pool_pre_ping=True`.
- **Transaction Pooler (Port `6543`):** Wajib atur `DATABASE_DISABLE_PREPARED_STATEMENTS=true` (`prepare_threshold=None` di `psycopg`) dan gunakan `DATABASE_DIRECT_URL` (port `5432`) khusus migrasi Alembic.
- **Catatan Observasi Performa (dari Phase 15):** Endpoint `GET /api/v1/dashboard/overview` menjalankan `31` query SQL (`58,49 ms` di SQLite lokal). Tidak dilakukan perubahan indeks spekulatif pada Phase 16 tanpa profiling PostgreSQL staging; konsolidasi agregasi SQL / short-TTL caching direkomendasikan setelah pengukuran `EXPLAIN ANALYZE` pada staging Supabase live.

---

## 5. Pemisahan Seed Data Development vs Production

- **Development Only:** `backend/scripts/seed_dev_data.py` secara ketat menolak berjalan apabila `APP_ENV != "development"` (exit code `2`) dan tidak menyimpan password statis.
- **Staging / Production Provisioning:** Hanya gunakan `backend/scripts/provision_initial_accounts.py` (meminta password secara interaktif melalui `getpass` sesuai kebijakan kekuatan password Argon2id) tanpa dummy produk/transaksi.
