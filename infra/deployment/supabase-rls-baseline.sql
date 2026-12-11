-- =============================================================================
-- Kulakan Supabase PostgreSQL Security & Row-Level Security (RLS) Baseline
-- Phase 16 — Database Production Readiness
-- =============================================================================
-- Architecture Note:
--   Kulakan uses FastAPI as the single backend-managed authentication, RBAC,
--   and multi-tenant enforcement gateway connected via a privileged PostgreSQL
--   role (`DATABASE_URL`). The Next.js frontend NEVER queries Supabase PostgREST
--   or holds a Supabase service-role key.
--
-- Purpose of this script:
--   1. Revoke all direct PostgREST access (`anon` and `authenticated` roles)
--      across all 55 Kulakan operational tables + `alembic_version` (56 total).
--   2. Enable Row-Level Security (RLS) with default-deny (no permissive policies
--      for `anon`/`authenticated`) as defense-in-depth if Supabase Data API is
--      left enabled on the project.
--
-- Execution Policy:
--   - Apply ONLY manually by a DBA/operator AFTER running `alembic upgrade head`
--     and verifying a backup exists.
--   - Test on a STAGING Supabase project first before running on production.
-- =============================================================================

BEGIN;

-- 1. Lock down direct table access for Supabase PostgREST client roles
DO $$
DECLARE
    tbl TEXT;
    kulakan_tables TEXT[] := ARRAY[
        'alembic_version',
        'audit_logs',
        'consignment_agreements',
        'consignment_receipt_items',
        'consignment_receipts',
        'consignment_shipment_items',
        'consignment_shipment_revisions',
        'consignment_shipments',
        'expenses',
        'financial_report_revisions',
        'financial_reports',
        'inventory_batches',
        'kitchen_waste_records',
        'notifications',
        'oauth_auth_challenges',
        'ocr_documents',
        'ocr_duplicate_matches',
        'ocr_extraction_fields',
        'ocr_extraction_line_items',
        'ocr_extractions',
        'ocr_failure_records',
        'ocr_field_corrections',
        'ocr_revision_histories',
        'payment_attempts',
        'payment_notification_events',
        'payment_status_histories',
        'payments',
        'price_change_alerts',
        'product_aliases',
        'products',
        'purchase_items',
        'purchases',
        'recipe_ingredients',
        'recipes',
        'refresh_tokens',
        'sale_consumption_allocations',
        'sale_consumption_lines',
        'sale_consumption_reversals',
        'sale_consumptions',
        'sale_items',
        'sales',
        'shopping_list_items',
        'shopping_lists',
        'stock_count_items',
        'stock_count_sessions',
        'stock_movements',
        'stock_reservations',
        'stores',
        'supplier_activation_invitations',
        'supplier_products',
        'supplier_qr_identities',
        'supplier_settlement_lines',
        'supplier_settlement_statements',
        'suppliers',
        'user_auth_identities',
        'user_sessions',
        'users',
        'whatsapp_conversation_sessions',
        'whatsapp_inbound_messages',
        'whatsapp_message_templates',
        'whatsapp_receipt_intakes',
        'whatsapp_store_quotas',
        'whatsapp_usage_records',
        'whatsapp_user_links'
    ];
BEGIN
    FOREACH tbl IN ARRAY kulakan_tables LOOP
        IF to_regclass(format('public.%I', tbl)) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon;', tbl);
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                EXECUTE format('REVOKE ALL ON TABLE public.%I FROM authenticated;', tbl);
            END IF;
        END IF;
    END LOOP;
END $$;

-- 2. Prevent future tables created in `public` from defaulting to open grants
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM authenticated;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM authenticated;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM authenticated;
    END IF;
END $$;

COMMIT;

-- =============================================================================
-- Verification Query (run after applying):
--   SELECT tablename, rowsecurity
--   FROM pg_tables
--   WHERE schemaname = 'public'
--   ORDER BY tablename;
-- Expected: All 64 tables show rowsecurity = true.
-- =============================================================================
