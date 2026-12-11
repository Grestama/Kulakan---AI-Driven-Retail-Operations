-- =============================================================================
-- Kulakan Full PostgreSQL Schema for Supabase SQL Editor
-- Generated from SQLAlchemy Base.metadata (Alembic head: 20261212_0022)
--
-- URUTAN EKSEKUSI DI SUPABASE SQL EDITOR:
--   1. Jalankan file ini (schema_supabase.sql) terlebih dahulu.
--   2. Jalankan scripts/seed_demo_supabase.sql untuk 4 akun & data demo.
--
-- Aman dijalankan ulang (IF NOT EXISTS & idempotent FK constraints).
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS audit_logs (
	store_id UUID, 
	actor_id UUID, 
	actor_role VARCHAR(32), 
	action VARCHAR(64) NOT NULL, 
	entity_type VARCHAR(64) NOT NULL, 
	entity_id UUID NOT NULL, 
	previous_value JSONB, 
	new_value JSONB, 
	metadata_json JSON, 
	correlation_id VARCHAR(64), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_audit_logs PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS cashier_shifts (
	store_id UUID NOT NULL, 
	cashier_id UUID NOT NULL, 
	shift_number VARCHAR(64) NOT NULL, 
	status VARCHAR(16) DEFAULT 'open' NOT NULL, 
	opened_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	closed_at TIMESTAMP WITH TIME ZONE, 
	opening_cash NUMERIC(12, 2) DEFAULT 0.00 NOT NULL, 
	expected_cash NUMERIC(12, 2), 
	actual_cash NUMERIC(12, 2), 
	cash_variance NUMERIC(12, 2), 
	cash_sales_total NUMERIC(12, 2) DEFAULT 0.00 NOT NULL, 
	qris_sales_total NUMERIC(12, 2) DEFAULT 0.00 NOT NULL, 
	total_transactions_count INTEGER DEFAULT '0' NOT NULL, 
	opening_notes VARCHAR(500), 
	closing_notes VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_cashier_shifts PRIMARY KEY (id), 
	CONSTRAINT ck_cashier_shifts_valid_status CHECK (status IN ('open', 'closed')), 
	CONSTRAINT ck_cashier_shifts_non_negative_opening_cash CHECK (opening_cash >= 0), 
	CONSTRAINT ck_cashier_shifts_non_negative_actual_cash CHECK (actual_cash IS NULL OR actual_cash >= 0)
);

CREATE TABLE IF NOT EXISTS consignment_agreements (
	store_id UUID NOT NULL, 
	supplier_id UUID NOT NULL, 
	agreement_number VARCHAR(64) NOT NULL, 
	terms_summary VARCHAR(1000) NOT NULL, 
	terms_data JSONB NOT NULL, 
	effective_from DATE NOT NULL, 
	effective_until DATE, 
	status VARCHAR(32) DEFAULT 'draft' NOT NULL, 
	version INTEGER DEFAULT '1' NOT NULL, 
	approved_by UUID, 
	approved_at TIMESTAMP WITH TIME ZONE, 
	terminated_by UUID, 
	terminated_at TIMESTAMP WITH TIME ZONE, 
	termination_reason VARCHAR(500), 
	created_by UUID, 
	updated_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_consignment_agreements PRIMARY KEY (id), 
	CONSTRAINT ck_consignment_agreements_valid_agreement_status CHECK (status IN ('draft', 'pending_approval', 'active', 'suspended', 'expired', 'terminated')), 
	CONSTRAINT ck_consignment_agreements_valid_effective_dates CHECK (effective_until IS NULL OR effective_until >= effective_from), 
	CONSTRAINT uq_consignment_agreements_store_id_agreement_number UNIQUE (store_id, agreement_number)
);

CREATE TABLE IF NOT EXISTS consignment_receipts (
	store_id UUID NOT NULL, 
	supplier_id UUID NOT NULL, 
	agreement_id UUID NOT NULL, 
	receipt_number VARCHAR(64) NOT NULL, 
	received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(32) DEFAULT 'draft' NOT NULL, 
	inventory_posting_status VARCHAR(32) DEFAULT 'not_applicable' NOT NULL, 
	notes VARCHAR(1000), 
	created_by UUID, 
	updated_by UUID, 
	confirmed_by UUID, 
	confirmed_at TIMESTAMP WITH TIME ZONE, 
	cancelled_by UUID, 
	cancelled_at TIMESTAMP WITH TIME ZONE, 
	cancellation_reason VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_consignment_receipts PRIMARY KEY (id), 
	CONSTRAINT ck_consignment_receipts_valid_receipt_status CHECK (status IN ('draft', 'confirmed', 'cancelled')), 
	CONSTRAINT ck_consignment_receipts_valid_inventory_posting_status CHECK (inventory_posting_status IN ('not_applicable', 'pending_inventory', 'posted')), 
	CONSTRAINT uq_consignment_receipts_store_id_receipt_number UNIQUE (store_id, receipt_number)
);

CREATE TABLE IF NOT EXISTS consignment_receipt_items (
	receipt_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	line_number INTEGER NOT NULL, 
	quantity INTEGER NOT NULL, 
	product_name_snapshot VARCHAR(200) NOT NULL, 
	unit_snapshot VARCHAR(50) NOT NULL, 
	batch_reference VARCHAR(100), 
	expiration_date DATE, 
	expiration_status VARCHAR(32) NOT NULL, 
	requires_expiry_inspection BOOLEAN DEFAULT false NOT NULL, 
	inventory_batch_key VARCHAR(128), 
	notes VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_consignment_receipt_items PRIMARY KEY (id), 
	CONSTRAINT ck_consignment_receipt_items_positive_quantity CHECK (quantity > 0), 
	CONSTRAINT ck_consignment_receipt_items_valid_expiration_status CHECK (expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')), 
	CONSTRAINT ck_consignment_receipt_items_expiration_date_matches_status CHECK ((expiration_status = 'known' AND expiration_date IS NOT NULL) OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') AND expiration_date IS NULL)), 
	CONSTRAINT uq_receipt_items_receipt_id_line_number UNIQUE (receipt_id, line_number)
);

CREATE TABLE IF NOT EXISTS consignment_shipments (
	store_id UUID NOT NULL, 
	supplier_id UUID NOT NULL, 
	agreement_id UUID, 
	shipment_number VARCHAR(48) NOT NULL, 
	batch_qr_code VARCHAR(128) NOT NULL, 
	source_channel VARCHAR(32) DEFAULT 'whatsapp' NOT NULL, 
	is_demo BOOLEAN DEFAULT false NOT NULL, 
	status VARCHAR(32) DEFAULT 'awaiting_receipt' NOT NULL, 
	whatsapp_sender_e164 VARCHAR(32), 
	raw_message_text TEXT, 
	confirmation_message_text TEXT, 
	confirmed_by_supplier_at TIMESTAMP WITH TIME ZONE, 
	received_receipt_id UUID, 
	accepted_by_user_id UUID, 
	accepted_at TIMESTAMP WITH TIME ZONE, 
	rejected_reason TEXT, 
	notes TEXT, 
	demo_inventory_preview_json JSONB, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_consignment_shipments PRIMARY KEY (id), 
	CONSTRAINT ck_consignment_shipments_valid_shipment_source_channel CHECK (source_channel IN ('whatsapp', 'whatsapp_demo', 'manual')), 
	CONSTRAINT ck_consignment_shipments_valid_shipment_status CHECK (status IN ('draft', 'awaiting_receipt', 'received_full', 'received_partial', 'pending_inspection', 'rejected', 'cancelled')), 
	CONSTRAINT ck_consignment_shipments_demo_shipment_never_posts_real_receipt CHECK (NOT (is_demo AND received_receipt_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS consignment_shipment_items (
	shipment_id UUID NOT NULL, 
	line_number INTEGER NOT NULL, 
	declared_product_id UUID, 
	declared_product_name VARCHAR(200) NOT NULL, 
	declared_quantity INTEGER NOT NULL, 
	declared_unit VARCHAR(40) DEFAULT 'pcs' NOT NULL, 
	received_product_id UUID, 
	received_product_name_snapshot VARCHAR(200), 
	accepted_quantity INTEGER DEFAULT '0' NOT NULL, 
	damaged_quantity INTEGER DEFAULT '0' NOT NULL, 
	rejected_quantity INTEGER DEFAULT '0' NOT NULL, 
	expiration_date DATE, 
	expiration_status VARCHAR(32) DEFAULT 'unknown_needs_inspection' NOT NULL, 
	inspection_status VARCHAR(32) DEFAULT 'pending' NOT NULL, 
	notes TEXT, 
	consignment_receipt_item_id UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_consignment_shipment_items PRIMARY KEY (id), 
	CONSTRAINT ck_consignment_shipment_items_shipment_item_declared_qt_14cd CHECK (declared_quantity > 0), 
	CONSTRAINT ck_consignment_shipment_items_shipment_item_accepted_qty_nonneg CHECK (accepted_quantity >= 0), 
	CONSTRAINT ck_consignment_shipment_items_shipment_item_damaged_qty_nonneg CHECK (damaged_quantity >= 0), 
	CONSTRAINT ck_consignment_shipment_items_shipment_item_rejected_qty_nonneg CHECK (rejected_quantity >= 0), 
	CONSTRAINT ck_consignment_shipment_items_valid_shipment_item_expir_16d7 CHECK (expiration_status IN ('known', 'unknown_needs_inspection', 'no_expiry')), 
	CONSTRAINT ck_consignment_shipment_items_valid_shipment_item_inspe_1dde CHECK (inspection_status IN ('pending', 'accepted', 'partial', 'substituted', 'rejected', 'pending_inspection')), 
	CONSTRAINT uq_consignment_shipment_items_line UNIQUE (shipment_id, line_number)
);

CREATE TABLE IF NOT EXISTS consignment_shipment_revisions (
	shipment_id UUID NOT NULL, 
	store_id UUID NOT NULL, 
	actor_user_id UUID, 
	actor_type VARCHAR(32) DEFAULT 'umkm_user' NOT NULL, 
	event_type VARCHAR(48) NOT NULL, 
	previous_status VARCHAR(32), 
	new_status VARCHAR(32) NOT NULL, 
	changes_json JSONB NOT NULL, 
	reason TEXT, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_consignment_shipment_revisions PRIMARY KEY (id), 
	CONSTRAINT ck_consignment_shipment_revisions_valid_shipment_revisi_bdd1 CHECK (actor_type IN ('supplier_whatsapp', 'supplier_portal', 'umkm_user', 'system'))
);

CREATE TABLE IF NOT EXISTS expenses (
	store_id UUID NOT NULL, 
	expense_number VARCHAR(64) NOT NULL, 
	expense_date DATE NOT NULL, 
	category VARCHAR(32) NOT NULL, 
	description VARCHAR(500) NOT NULL, 
	vendor_name VARCHAR(200), 
	amount NUMERIC(12, 2) NOT NULL, 
	currency VARCHAR(3) DEFAULT 'IDR' NOT NULL, 
	payment_method VARCHAR(32) DEFAULT 'cash' NOT NULL, 
	reference_number VARCHAR(100), 
	ocr_document_id UUID, 
	status VARCHAR(24) DEFAULT 'recorded' NOT NULL, 
	idempotency_key VARCHAR(128), 
	notes VARCHAR(500), 
	created_by UUID, 
	updated_by UUID, 
	voided_by UUID, 
	voided_at TIMESTAMP WITH TIME ZONE, 
	void_reason VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_expenses PRIMARY KEY (id), 
	CONSTRAINT ck_expenses_positive_amount CHECK (amount > 0), 
	CONSTRAINT ck_expenses_valid_category CHECK (category IN ('utilities', 'packaging', 'supplies', 'rent', 'transport', 'labor', 'maintenance', 'marketing', 'store_purchase', 'other')), 
	CONSTRAINT ck_expenses_valid_payment_method CHECK (payment_method IN ('cash', 'bank_transfer', 'qris', 'e_wallet', 'other')), 
	CONSTRAINT ck_expenses_valid_status CHECK (status IN ('recorded', 'voided')), 
	CONSTRAINT ck_expenses_voided_requires_voided_at CHECK (status != 'voided' OR voided_at IS NOT NULL), 
	CONSTRAINT uq_expenses_store_id_expense_number UNIQUE (store_id, expense_number)
);

CREATE TABLE IF NOT EXISTS financial_reports (
	store_id UUID NOT NULL, 
	report_number VARCHAR(64) NOT NULL, 
	report_type VARCHAR(24) NOT NULL, 
	period_start DATE NOT NULL, 
	period_end DATE NOT NULL, 
	timezone VARCHAR(64) DEFAULT 'Asia/Jakarta' NOT NULL, 
	currency VARCHAR(3) DEFAULT 'IDR' NOT NULL, 
	status VARCHAR(24) DEFAULT 'draft' NOT NULL, 
	version INTEGER DEFAULT '1' NOT NULL, 
	parent_report_id UUID, 
	revision_reason VARCHAR(500), 
	verified_transaction_count INTEGER DEFAULT '0' NOT NULL, 
	excluded_unverified_transaction_count INTEGER DEFAULT '0' NOT NULL, 
	total_units_sold INTEGER DEFAULT '0' NOT NULL, 
	gross_sales NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	discount_total NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	returns_adjustment_total NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	net_sales NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	cash_payments_received NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	digital_payments_received NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	total_payments_received NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	store_owned_net_sales NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	consignment_net_sales NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	store_owned_cogs NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	supplier_entitlement_total NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	store_consignment_commission NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	gross_profit NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	total_operating_expenses NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	estimated_net_profit NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	cogs_completeness_status VARCHAR(32) DEFAULT 'not_applicable' NOT NULL, 
	missing_cost_units_count INTEGER DEFAULT '0' NOT NULL, 
	has_unresolved_issues BOOLEAN DEFAULT false NOT NULL, 
	data_quality_warnings_json JSON NOT NULL, 
	report_snapshot_json JSON NOT NULL, 
	idempotency_key VARCHAR(128), 
	prepared_by UUID, 
	prepared_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	approved_by UUID, 
	approved_at TIMESTAMP WITH TIME ZONE, 
	approval_note VARCHAR(500), 
	superseded_by_report_id UUID, 
	superseded_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_financial_reports PRIMARY KEY (id), 
	CONSTRAINT ck_financial_reports_valid_report_type CHECK (report_type IN ('daily', 'weekly', 'monthly', 'custom')), 
	CONSTRAINT ck_financial_reports_valid_status CHECK (status IN ('draft', 'pending_approval', 'approved', 'superseded')), 
	CONSTRAINT ck_financial_reports_valid_cogs_completeness CHECK (cogs_completeness_status IN ('complete', 'incomplete_missing_unit_cost', 'not_applicable')), 
	CONSTRAINT ck_financial_reports_valid_period_range CHECK (period_end >= period_start), 
	CONSTRAINT ck_financial_reports_positive_version CHECK (version >= 1), 
	CONSTRAINT ck_financial_reports_non_negative_tx_count CHECK (verified_transaction_count >= 0), 
	CONSTRAINT ck_financial_reports_non_negative_excluded_tx_count CHECK (excluded_unverified_transaction_count >= 0), 
	CONSTRAINT ck_financial_reports_non_negative_units_sold CHECK (total_units_sold >= 0), 
	CONSTRAINT ck_financial_reports_non_negative_missing_cost_units CHECK (missing_cost_units_count >= 0), 
	CONSTRAINT ck_financial_reports_approved_requires_approver_and_timestamp CHECK (status != 'approved' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)), 
	CONSTRAINT uq_financial_reports_store_id_report_number UNIQUE (store_id, report_number)
);

CREATE TABLE IF NOT EXISTS supplier_settlement_statements (
	store_id UUID NOT NULL, 
	financial_report_id UUID NOT NULL, 
	supplier_id UUID NOT NULL, 
	statement_number VARCHAR(64) NOT NULL, 
	period_start DATE NOT NULL, 
	period_end DATE NOT NULL, 
	currency VARCHAR(3) DEFAULT 'IDR' NOT NULL, 
	status VARCHAR(24) DEFAULT 'draft' NOT NULL, 
	consignment_units_sold INTEGER DEFAULT '0' NOT NULL, 
	consignment_units_returned INTEGER DEFAULT '0' NOT NULL, 
	consignment_units_damaged INTEGER DEFAULT '0' NOT NULL, 
	gross_consignment_sales NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	discount_adjustment NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	return_damage_adjustment NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	net_consignment_sales NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	supplier_entitlement_amount NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	store_commission_amount NUMERIC(14, 2) DEFAULT 0.00 NOT NULL, 
	has_unresolved_terms BOOLEAN DEFAULT false NOT NULL, 
	unresolved_issues_json JSON NOT NULL, 
	agreement_snapshots_json JSON NOT NULL, 
	settled_by UUID, 
	settled_at TIMESTAMP WITH TIME ZONE, 
	settlement_method VARCHAR(32), 
	settlement_reference VARCHAR(128), 
	settlement_note VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_supplier_settlement_statements PRIMARY KEY (id), 
	CONSTRAINT ck_supplier_settlement_statements_valid_status CHECK (status IN ('draft', 'ready_for_settlement', 'settled', 'disputed', 'superseded')), 
	CONSTRAINT ck_supplier_settlement_statements_valid_settlement_method CHECK (settlement_method IS NULL OR settlement_method IN ('cash', 'bank_transfer_manual', 'other')), 
	CONSTRAINT ck_supplier_settlement_statements_valid_period_range CHECK (period_end >= period_start), 
	CONSTRAINT ck_supplier_settlement_statements_settled_requires_acto_9993 CHECK (status != 'settled' OR (settled_by IS NOT NULL AND settled_at IS NOT NULL)), 
	CONSTRAINT uq_supplier_settlement_store_statement_number UNIQUE (store_id, statement_number), 
	CONSTRAINT uq_supplier_settlement_report_supplier UNIQUE (financial_report_id, supplier_id)
);

CREATE TABLE IF NOT EXISTS supplier_settlement_lines (
	store_id UUID NOT NULL, 
	statement_id UUID NOT NULL, 
	sale_id UUID, 
	sale_item_id UUID, 
	stock_movement_id UUID, 
	batch_id UUID, 
	product_id UUID NOT NULL, 
	agreement_id UUID, 
	agreement_version INTEGER, 
	line_type VARCHAR(24) NOT NULL, 
	product_name_snapshot VARCHAR(200) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_sale_price NUMERIC(12, 2) NOT NULL, 
	gross_amount NUMERIC(14, 2) NOT NULL, 
	net_amount NUMERIC(14, 2) NOT NULL, 
	sharing_scheme VARCHAR(32), 
	supplier_rate_pct NUMERIC(6, 3), 
	store_rate_pct NUMERIC(6, 3), 
	supplier_share_amount NUMERIC(14, 2) NOT NULL, 
	store_commission_amount NUMERIC(14, 2) NOT NULL, 
	note VARCHAR(500), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_supplier_settlement_lines PRIMARY KEY (id), 
	CONSTRAINT ck_supplier_settlement_lines_valid_line_type CHECK (line_type IN ('sale', 'damage_adjustment', 'return_adjustment', 'unresolved'))
);

CREATE TABLE IF NOT EXISTS financial_report_revisions (
	store_id UUID NOT NULL, 
	financial_report_id UUID NOT NULL, 
	action VARCHAR(64) NOT NULL, 
	previous_status VARCHAR(32), 
	new_status VARCHAR(32), 
	changed_data_json JSON, 
	reason VARCHAR(500), 
	actor_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_financial_report_revisions PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS inventory_batches (
	store_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	supplier_id UUID, 
	consignment_receipt_id UUID, 
	consignment_receipt_item_id UUID, 
	purchase_id UUID, 
	purchase_item_id UUID, 
	lot_sequence INTEGER, 
	origin_classification VARCHAR(32) DEFAULT 'manual_intake' NOT NULL, 
	transaction_quantity NUMERIC(14, 3), 
	transaction_unit VARCHAR(50), 
	unit_conversion_factor NUMERIC(14, 6), 
	batch_code VARCHAR(64) NOT NULL, 
	source_batch_key VARCHAR(128), 
	source_type VARCHAR(32) DEFAULT 'consignment' NOT NULL, 
	batch_reference VARCHAR(100), 
	product_name_snapshot VARCHAR(200) NOT NULL, 
	unit_snapshot VARCHAR(50) NOT NULL, 
	received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	initial_quantity INTEGER NOT NULL, 
	remaining_quantity INTEGER NOT NULL, 
	unit_cost NUMERIC(12, 2), 
	expiry_date DATE, 
	expiration_status VARCHAR(32) NOT NULL, 
	expiry_source VARCHAR(32) DEFAULT 'none' NOT NULL, 
	expiry_confirmed BOOLEAN DEFAULT false NOT NULL, 
	requires_expiry_inspection BOOLEAN DEFAULT false NOT NULL, 
	status VARCHAR(32) DEFAULT 'active' NOT NULL, 
	notes VARCHAR(500), 
	created_by UUID, 
	updated_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_inventory_batches PRIMARY KEY (id), 
	CONSTRAINT ck_inventory_batches_valid_source_type CHECK (source_type IN ('consignment', 'store_owned')), 
	CONSTRAINT ck_inventory_batches_consignment_requires_supplier CHECK (source_type != 'consignment' OR supplier_id IS NOT NULL), 
	CONSTRAINT ck_inventory_batches_positive_initial_quantity CHECK (initial_quantity > 0), 
	CONSTRAINT ck_inventory_batches_non_negative_remaining_quantity CHECK (remaining_quantity >= 0), 
	CONSTRAINT ck_inventory_batches_non_negative_unit_cost CHECK (unit_cost IS NULL OR unit_cost >= 0), 
	CONSTRAINT ck_inventory_batches_valid_expiration_status CHECK (expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')), 
	CONSTRAINT ck_inventory_batches_valid_batch_expiry_source CHECK (expiry_source IN ('none', 'ocr_explicit', 'manual', 'default_shelf_life_estimated')), 
	CONSTRAINT ck_inventory_batches_expiry_date_matches_status CHECK ((expiration_status = 'known' AND expiry_date IS NOT NULL) OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') AND expiry_date IS NULL)), 
	CONSTRAINT ck_inventory_batches_valid_batch_status CHECK (status IN ('active', 'depleted', 'expired', 'quarantined', 'pending_inspection')), 
	CONSTRAINT ck_inventory_batches_valid_origin_classification CHECK (origin_classification IN ('verified_purchase', 'verified_consignment', 'manual_intake', 'legacy_unclassified')), 
	CONSTRAINT ck_inventory_batches_positive_lot_sequence CHECK (lot_sequence IS NULL OR lot_sequence >= 1), 
	CONSTRAINT ck_inventory_batches_positive_transaction_quantity CHECK (transaction_quantity IS NULL OR transaction_quantity > 0), 
	CONSTRAINT ck_inventory_batches_positive_unit_conversion_factor CHECK (unit_conversion_factor IS NULL OR unit_conversion_factor > 0), 
	CONSTRAINT uq_inventory_batches_store_id_batch_code UNIQUE (store_id, batch_code)
);

CREATE TABLE IF NOT EXISTS sale_consumptions (
	store_id UUID NOT NULL, 
	sale_id UUID NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	idempotency_key VARCHAR(128) NOT NULL, 
	sale_transaction_date TIMESTAMP WITH TIME ZONE NOT NULL, 
	total_items_evaluated INTEGER DEFAULT '0' NOT NULL, 
	total_ingredient_lines INTEGER DEFAULT '0' NOT NULL, 
	completed_lines_count INTEGER DEFAULT '0' NOT NULL, 
	pending_lines_count INTEGER DEFAULT '0' NOT NULL, 
	review_lines_count INTEGER DEFAULT '0' NOT NULL, 
	notes VARCHAR(500), 
	processed_by UUID, 
	processed_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_sale_consumptions PRIMARY KEY (id), 
	CONSTRAINT ck_sale_consumptions_valid_sale_consumption_status CHECK (status IN ('completed', 'pending', 'requires_review', 'partially_reversed', 'reversed', 'not_applicable')), 
	CONSTRAINT uq_sc_store_idempotency UNIQUE (store_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS sale_consumption_lines (
	store_id UUID NOT NULL, 
	consumption_id UUID NOT NULL, 
	sale_id UUID NOT NULL, 
	sale_item_id UUID NOT NULL, 
	menu_product_id UUID NOT NULL, 
	menu_name_snapshot VARCHAR(200) NOT NULL, 
	menu_quantity_sold INTEGER NOT NULL, 
	recipe_id UUID, 
	recipe_version_snapshot INTEGER, 
	recipe_output_quantity_snapshot NUMERIC(12, 3), 
	ingredient_product_id UUID, 
	ingredient_name_snapshot VARCHAR(200), 
	recipe_quantity_per_output NUMERIC(14, 3), 
	recipe_unit VARCHAR(50), 
	conversion_factor NUMERIC(14, 6), 
	base_unit VARCHAR(50), 
	required_quantity_recipe_unit NUMERIC(14, 3), 
	required_quantity_base_decimal NUMERIC(16, 6), 
	required_quantity_base_int INTEGER, 
	deducted_quantity_base INTEGER DEFAULT '0' NOT NULL, 
	reversed_quantity_base INTEGER DEFAULT '0' NOT NULL, 
	available_quantity_snapshot INTEGER DEFAULT '0' NOT NULL, 
	shortage_quantity_base INTEGER DEFAULT '0' NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	issue_code VARCHAR(64), 
	issue_message VARCHAR(500), 
	resolution_note VARCHAR(500), 
	resolved_by UUID, 
	resolved_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_sale_consumption_lines PRIMARY KEY (id), 
	CONSTRAINT ck_sale_consumption_lines_positive_menu_qty CHECK (menu_quantity_sold > 0), 
	CONSTRAINT ck_sale_consumption_lines_non_negative_req_base_int CHECK (required_quantity_base_int IS NULL OR required_quantity_base_int >= 0), 
	CONSTRAINT ck_sale_consumption_lines_non_negative_deducted CHECK (deducted_quantity_base >= 0), 
	CONSTRAINT ck_sale_consumption_lines_non_negative_reversed CHECK (reversed_quantity_base >= 0), 
	CONSTRAINT ck_sale_consumption_lines_non_negative_avail CHECK (available_quantity_snapshot >= 0), 
	CONSTRAINT ck_sale_consumption_lines_non_negative_shortage CHECK (shortage_quantity_base >= 0), 
	CONSTRAINT ck_sale_consumption_lines_valid_scl_status CHECK (status IN ('completed', 'pending_insufficient_stock', 'requires_review', 'recipe_not_configured', 'manually_resolved', 'partially_reversed', 'reversed'))
);

CREATE TABLE IF NOT EXISTS sale_consumption_allocations (
	store_id UUID NOT NULL, 
	consumption_id UUID NOT NULL, 
	consumption_line_id UUID NOT NULL, 
	sale_id UUID NOT NULL, 
	batch_id UUID NOT NULL, 
	batch_code_snapshot VARCHAR(64) NOT NULL, 
	expiry_date_snapshot DATE, 
	unit_cost_snapshot NUMERIC(12, 2), 
	movement_id UUID NOT NULL, 
	allocated_quantity_base INTEGER NOT NULL, 
	reversed_quantity_base INTEGER DEFAULT '0' NOT NULL, 
	allocation_source VARCHAR(24) DEFAULT 'fefo_auto' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_sale_consumption_allocations PRIMARY KEY (id), 
	CONSTRAINT ck_sale_consumption_allocations_positive_allocated_qty CHECK (allocated_quantity_base > 0), 
	CONSTRAINT ck_sale_consumption_allocations_non_negative_reversed_qty CHECK (reversed_quantity_base >= 0), 
	CONSTRAINT ck_sale_consumption_allocations_reversed_within_allocated CHECK (reversed_quantity_base <= allocated_quantity_base), 
	CONSTRAINT ck_sale_consumption_allocations_valid_allocation_source CHECK (allocation_source IN ('fefo_auto', 'manual_retry', 'manual_adjustment'))
);

CREATE TABLE IF NOT EXISTS sale_consumption_reversals (
	store_id UUID NOT NULL, 
	sale_id UUID NOT NULL, 
	consumption_id UUID, 
	allocation_id UUID, 
	original_movement_id UUID, 
	compensating_movement_id UUID, 
	batch_id UUID, 
	product_id UUID NOT NULL, 
	reversal_type VARCHAR(24) NOT NULL, 
	quantity_base INTEGER NOT NULL, 
	restocked BOOLEAN DEFAULT true NOT NULL, 
	skip_restock_reason VARCHAR(255), 
	reason VARCHAR(500) NOT NULL, 
	idempotency_key VARCHAR(128) NOT NULL, 
	operation_key VARCHAR(128) NOT NULL, 
	actor_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_sale_consumption_reversals PRIMARY KEY (id), 
	CONSTRAINT ck_sale_consumption_reversals_positive_reversal_qty CHECK (quantity_base > 0), 
	CONSTRAINT ck_sale_consumption_reversals_valid_reversal_type CHECK (reversal_type IN ('cancellation', 'refund', 'partial_refund')), 
	CONSTRAINT uq_scr_store_idempotency UNIQUE (store_id, idempotency_key), 
	CONSTRAINT uq_sale_consumption_reversals_compensating_movement_id UNIQUE (compensating_movement_id)
);

CREATE TABLE IF NOT EXISTS kitchen_waste_records (
	store_id UUID NOT NULL, 
	ingredient_product_id UUID NOT NULL, 
	ingredient_name_snapshot VARCHAR(200) NOT NULL, 
	batch_id UUID, 
	batch_code_snapshot VARCHAR(64), 
	allocation_status VARCHAR(32) NOT NULL, 
	quantity_input NUMERIC(14, 3) NOT NULL, 
	unit_input VARCHAR(50) NOT NULL, 
	pack_size NUMERIC(14, 3), 
	conversion_factor NUMERIC(14, 6) NOT NULL, 
	quantity_base INTEGER NOT NULL, 
	base_unit VARCHAR(50) NOT NULL, 
	waste_category VARCHAR(32) NOT NULL, 
	reason VARCHAR(500) NOT NULL, 
	unit_cost_snapshot NUMERIC(12, 2), 
	estimated_cost_value NUMERIC(14, 2), 
	movement_id UUID, 
	idempotency_key VARCHAR(128), 
	recorded_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	recorded_by UUID, 
	resolved_by UUID, 
	resolved_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_kitchen_waste_records PRIMARY KEY (id), 
	CONSTRAINT ck_kitchen_waste_records_positive_waste_qty_input CHECK (quantity_input > 0), 
	CONSTRAINT ck_kitchen_waste_records_positive_waste_qty_base CHECK (quantity_base > 0), 
	CONSTRAINT ck_kitchen_waste_records_positive_waste_factor CHECK (conversion_factor > 0), 
	CONSTRAINT ck_kitchen_waste_records_positive_waste_pack_size CHECK (pack_size IS NULL OR pack_size > 0), 
	CONSTRAINT ck_kitchen_waste_records_non_negative_waste_cost CHECK (estimated_cost_value IS NULL OR estimated_cost_value >= 0), 
	CONSTRAINT ck_kitchen_waste_records_valid_waste_category CHECK (waste_category IN ('damaged', 'expired', 'contaminated', 'prep_loss', 'cooking_error', 'unused', 'other')), 
	CONSTRAINT ck_kitchen_waste_records_valid_waste_allocation_status CHECK (allocation_status IN ('allocated', 'unidentified_allocation')), 
	CONSTRAINT ck_kitchen_waste_records_waste_batch_matches_allocation_status CHECK ((allocation_status = 'allocated' AND batch_id IS NOT NULL) OR (allocation_status = 'unidentified_allocation' AND batch_id IS NULL)), 
	CONSTRAINT uq_kitchen_waste_records_movement_id UNIQUE (movement_id)
);

CREATE TABLE IF NOT EXISTS stock_count_sessions (
	store_id UUID NOT NULL, 
	count_number VARCHAR(64) NOT NULL, 
	count_date DATE NOT NULL, 
	period_start_utc TIMESTAMP WITH TIME ZONE NOT NULL, 
	period_end_utc TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(24) DEFAULT 'draft' NOT NULL, 
	notes VARCHAR(500), 
	idempotency_key VARCHAR(128), 
	created_by UUID, 
	approved_by UUID, 
	cancelled_by UUID, 
	approved_at TIMESTAMP WITH TIME ZONE, 
	cancelled_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_stock_count_sessions PRIMARY KEY (id), 
	CONSTRAINT ck_stock_count_sessions_valid_stock_count_status CHECK (status IN ('draft', 'awaiting_approval', 'approved', 'cancelled')), 
	CONSTRAINT uq_scs_store_count_number UNIQUE (store_id, count_number)
);

CREATE TABLE IF NOT EXISTS stock_count_items (
	store_id UUID NOT NULL, 
	session_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	batch_id UUID, 
	product_name_snapshot VARCHAR(200) NOT NULL, 
	batch_code_snapshot VARCHAR(64), 
	unit_snapshot VARCHAR(50) NOT NULL, 
	opening_stock INTEGER NOT NULL, 
	purchase_receipt_in INTEGER NOT NULL, 
	adjustment_in INTEGER NOT NULL, 
	sales_consumption_out INTEGER NOT NULL, 
	waste_out INTEGER NOT NULL, 
	other_out INTEGER NOT NULL, 
	theoretical_closing_stock INTEGER NOT NULL, 
	system_current_stock INTEGER NOT NULL, 
	physical_closing_stock INTEGER, 
	variance_quantity INTEGER, 
	variance_reason VARCHAR(500), 
	adjustment_movement_id UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_stock_count_items PRIMARY KEY (id), 
	CONSTRAINT ck_stock_count_items_non_negative_physical_closing CHECK (physical_closing_stock IS NULL OR physical_closing_stock >= 0), 
	CONSTRAINT uq_stock_count_items_adjustment_movement_id UNIQUE (adjustment_movement_id)
);

CREATE TABLE IF NOT EXISTS notifications (
	store_id UUID NOT NULL, 
	recipient_user_id UUID NOT NULL, 
	recipient_role VARCHAR(32) NOT NULL, 
	notification_type VARCHAR(40) NOT NULL, 
	severity VARCHAR(16) DEFAULT 'warning' NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	message VARCHAR(1000) NOT NULL, 
	related_entity_type VARCHAR(64), 
	related_entity_id UUID, 
	deduplication_key VARCHAR(255) NOT NULL, 
	channel VARCHAR(32) DEFAULT 'in_app' NOT NULL, 
	metadata_json JSONB, 
	is_read BOOLEAN DEFAULT false NOT NULL, 
	read_at TIMESTAMP WITH TIME ZONE, 
	resolved_at TIMESTAMP WITH TIME ZONE, 
	resolved_by UUID, 
	resolution_reason VARCHAR(255), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_notifications PRIMARY KEY (id), 
	CONSTRAINT ck_notifications_valid_notification_type CHECK (notification_type IN ('expiry_warning', 'low_stock', 'reconciliation_review', 'report_approval_required', 'transaction_status')), 
	CONSTRAINT ck_notifications_valid_severity CHECK (severity IN ('info', 'warning', 'critical')), 
	CONSTRAINT ck_notifications_valid_channel CHECK (channel IN ('in_app')), 
	CONSTRAINT ck_notifications_consistent_read_state CHECK ((NOT is_read AND read_at IS NULL) OR (is_read AND read_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS ocr_documents (
	store_id UUID NOT NULL, 
	uploaded_by UUID, 
	document_type VARCHAR(32) DEFAULT 'unknown' NOT NULL, 
	document_type_confirmed BOOLEAN DEFAULT false NOT NULL, 
	original_filename VARCHAR(255) NOT NULL, 
	storage_provider VARCHAR(32) NOT NULL, 
	storage_key VARCHAR(512) NOT NULL, 
	mime_type VARCHAR(64) NOT NULL, 
	file_size_bytes INTEGER NOT NULL, 
	sha256_checksum VARCHAR(64) NOT NULL, 
	image_width INTEGER, 
	image_height INTEGER, 
	image_quality_status VARCHAR(24) DEFAULT 'not_evaluated' NOT NULL, 
	image_quality_report_json JSON, 
	processing_status VARCHAR(24) DEFAULT 'uploaded' NOT NULL, 
	duplicate_status VARCHAR(24) DEFAULT 'not_checked' NOT NULL, 
	active_extraction_id UUID, 
	upload_idempotency_key VARCHAR(128), 
	verified_by UUID, 
	verified_at TIMESTAMP WITH TIME ZONE, 
	approved_by UUID, 
	approved_at TIMESTAMP WITH TIME ZONE, 
	rejected_by UUID, 
	rejected_at TIMESTAMP WITH TIME ZONE, 
	rejection_reason VARCHAR(500), 
	downstream_posting_status VARCHAR(32) DEFAULT 'not_posted' NOT NULL, 
	downstream_reference_type VARCHAR(64), 
	downstream_reference_id VARCHAR(128), 
	downstream_posted_at TIMESTAMP WITH TIME ZONE, 
	retention_policy_code VARCHAR(64), 
	retention_expires_at TIMESTAMP WITH TIME ZONE, 
	approval_idempotency_key VARCHAR(128), 
	notes VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_ocr_documents PRIMARY KEY (id), 
	CONSTRAINT ck_ocr_documents_positive_file_size CHECK (file_size_bytes > 0), 
	CONSTRAINT ck_ocr_documents_valid_document_type CHECK (document_type IN ('purchase_receipt', 'supplier_document', 'consignment_handover', 'expense_receipt', 'unknown')), 
	CONSTRAINT ck_ocr_documents_valid_processing_status CHECK (processing_status IN ('uploaded', 'validating', 'processing', 'extracted', 'needs_review', 'approved', 'rejected', 'failed')), 
	CONSTRAINT ck_ocr_documents_valid_image_quality_status CHECK (image_quality_status IN ('not_evaluated', 'acceptable', 'warning', 'unreadable')), 
	CONSTRAINT ck_ocr_documents_valid_duplicate_status CHECK (duplicate_status IN ('not_checked', 'none', 'suspected', 'confirmed_duplicate', 'confirmed_distinct')), 
	CONSTRAINT ck_ocr_documents_valid_downstream_posting_status CHECK (downstream_posting_status IN ('not_posted', 'pending_downstream_action', 'posted_to_inventory', 'posted_to_consignment', 'ready_for_expense_phase11', 'posting_failed')), 
	CONSTRAINT ck_ocr_documents_approved_requires_approved_at CHECK (processing_status != 'approved' OR approved_at IS NOT NULL), 
	CONSTRAINT ck_ocr_documents_rejected_requires_rejected_at CHECK (processing_status != 'rejected' OR rejected_at IS NOT NULL), 
	CONSTRAINT ck_ocr_documents_downstream_posting_requires_approval CHECK (downstream_posting_status IN ('not_posted', 'pending_downstream_action') OR processing_status = 'approved')
);

CREATE TABLE IF NOT EXISTS ocr_extractions (
	store_id UUID NOT NULL, 
	document_id UUID NOT NULL, 
	attempt_number INTEGER NOT NULL, 
	ocr_provider VARCHAR(64) NOT NULL, 
	ocr_model_version VARCHAR(128), 
	processing_status VARCHAR(24) DEFAULT 'processing' NOT NULL, 
	raw_extracted_text TEXT, 
	raw_regions_json JSON, 
	preprocessing_metadata_json JSON, 
	structured_extraction_json JSON, 
	verified_data_json JSON, 
	extracted_document_number VARCHAR(100), 
	extracted_transaction_date DATE, 
	extracted_supplier_name VARCHAR(200), 
	matched_supplier_id UUID, 
	supplier_match_status VARCHAR(24) DEFAULT 'not_applicable' NOT NULL, 
	supplier_match_score NUMERIC(5, 4), 
	supplier_match_candidates_json JSON, 
	extracted_grand_total NUMERIC(14, 2), 
	extracted_discount_amount NUMERIC(14, 2), 
	extracted_tax_amount NUMERIC(14, 2), 
	extracted_additional_fee NUMERIC(14, 2), 
	extracted_store_info VARCHAR(300), 
	extracted_notes VARCHAR(500), 
	arithmetic_valid BOOLEAN, 
	arithmetic_warnings_json JSON, 
	overall_ocr_confidence NUMERIC(5, 4), 
	confidence_granularity VARCHAR(24) DEFAULT 'none' NOT NULL, 
	confidence_available BOOLEAN DEFAULT false NOT NULL, 
	error_code VARCHAR(64), 
	error_message VARCHAR(500), 
	processing_duration_ms INTEGER, 
	created_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_ocr_extractions PRIMARY KEY (id), 
	CONSTRAINT ck_ocr_extractions_positive_attempt_number CHECK (attempt_number >= 1), 
	CONSTRAINT ck_ocr_extractions_valid_processing_status CHECK (processing_status IN ('processing', 'completed', 'partial', 'failed')), 
	CONSTRAINT ck_ocr_extractions_valid_supplier_match_status CHECK (supplier_match_status IN ('matched', 'ambiguous', 'not_found', 'not_applicable')), 
	CONSTRAINT ck_ocr_extractions_valid_extraction_confidence_granularity CHECK (confidence_granularity IN ('character', 'word', 'line', 'block', 'none')), 
	CONSTRAINT uq_ocr_extractions_document_id_attempt_number UNIQUE (document_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS ocr_extraction_fields (
	store_id UUID NOT NULL, 
	document_id UUID NOT NULL, 
	extraction_id UUID NOT NULL, 
	field_name VARCHAR(64) NOT NULL, 
	extracted_value TEXT, 
	normalized_value TEXT, 
	corrected_value TEXT, 
	ocr_confidence NUMERIC(5, 4), 
	confidence_granularity VARCHAR(24) DEFAULT 'none' NOT NULL, 
	extraction_confidence NUMERIC(5, 4), 
	source_text TEXT, 
	bounding_box_json JSON, 
	validation_status VARCHAR(24) DEFAULT 'valid' NOT NULL, 
	validation_note VARCHAR(500), 
	corrected_by UUID, 
	corrected_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_ocr_extraction_fields PRIMARY KEY (id), 
	CONSTRAINT ck_ocr_extraction_fields_valid_validation_status CHECK (validation_status IN ('valid', 'low_confidence', 'unreadable', 'missing', 'ambiguous', 'mismatch', 'user_corrected', 'user_verified')), 
	CONSTRAINT ck_ocr_extraction_fields_valid_field_confidence_granularity CHECK (confidence_granularity IN ('character', 'word', 'line', 'block', 'none')), 
	CONSTRAINT uq_ocr_extraction_fields_extraction_field_name UNIQUE (extraction_id, field_name)
);

CREATE TABLE IF NOT EXISTS ocr_extraction_line_items (
	store_id UUID NOT NULL, 
	document_id UUID NOT NULL, 
	extraction_id UUID NOT NULL, 
	line_number INTEGER NOT NULL, 
	raw_line_text TEXT, 
	extracted_product_name VARCHAR(255), 
	extracted_quantity INTEGER, 
	extracted_unit VARCHAR(50), 
	extracted_unit_price NUMERIC(14, 2), 
	extracted_line_total NUMERIC(14, 2), 
	corrected_product_name VARCHAR(255), 
	corrected_quantity INTEGER, 
	corrected_unit VARCHAR(50), 
	corrected_unit_price NUMERIC(14, 2), 
	corrected_line_total NUMERIC(14, 2), 
	extracted_expiry_date DATE, 
	expiry_source VARCHAR(32) DEFAULT 'none' NOT NULL, 
	expiry_confirmed BOOLEAN DEFAULT false NOT NULL, 
	entry_source VARCHAR(24) DEFAULT 'ocr' NOT NULL, 
	expiration_status VARCHAR(32), 
	expiration_date DATE, 
	matched_product_id UUID, 
	product_match_status VARCHAR(24) DEFAULT 'not_found' NOT NULL, 
	product_match_score NUMERIC(5, 4), 
	product_match_candidates_json JSON, 
	ocr_confidence NUMERIC(5, 4), 
	confidence_granularity VARCHAR(24) DEFAULT 'none' NOT NULL, 
	extraction_confidence NUMERIC(5, 4), 
	bounding_box_json JSON, 
	arithmetic_consistent BOOLEAN, 
	validation_status VARCHAR(24) DEFAULT 'valid' NOT NULL, 
	validation_note VARCHAR(500), 
	is_deleted_by_user BOOLEAN DEFAULT false NOT NULL, 
	corrected_by UUID, 
	corrected_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_ocr_extraction_line_items PRIMARY KEY (id), 
	CONSTRAINT ck_ocr_extraction_line_items_positive_line_number CHECK (line_number >= 1), 
	CONSTRAINT ck_ocr_extraction_line_items_valid_product_match_status CHECK (product_match_status IN ('matched', 'ambiguous', 'not_found', 'not_applicable')), 
	CONSTRAINT ck_ocr_extraction_line_items_valid_validation_status CHECK (validation_status IN ('valid', 'low_confidence', 'unreadable', 'missing', 'ambiguous', 'mismatch', 'user_corrected', 'user_verified')), 
	CONSTRAINT ck_ocr_extraction_line_items_valid_line_confidence_granularity CHECK (confidence_granularity IN ('character', 'word', 'line', 'block', 'none')), 
	CONSTRAINT ck_ocr_extraction_line_items_valid_expiration_status CHECK (expiration_status IS NULL OR expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')), 
	CONSTRAINT ck_ocr_extraction_line_items_valid_ocr_line_expiry_source CHECK (expiry_source IN ('none', 'ocr_explicit', 'manual', 'default_shelf_life_estimated')), 
	CONSTRAINT ck_ocr_extraction_line_items_valid_ocr_line_entry_source CHECK (entry_source IN ('ocr', 'ocr_corrected', 'manual')), 
	CONSTRAINT uq_ocr_extraction_line_items_extraction_line UNIQUE (extraction_id, line_number)
);

CREATE TABLE IF NOT EXISTS ocr_revision_histories (
	store_id UUID NOT NULL, 
	document_id UUID NOT NULL, 
	extraction_id UUID, 
	action VARCHAR(64) NOT NULL, 
	previous_status VARCHAR(32), 
	new_status VARCHAR(32), 
	changed_fields_json JSON, 
	reason VARCHAR(500), 
	actor_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_ocr_revision_histories PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS ocr_duplicate_matches (
	store_id UUID NOT NULL, 
	document_id UUID NOT NULL, 
	matched_document_id UUID NOT NULL, 
	similarity_score NUMERIC(5, 4) NOT NULL, 
	match_reasons_json JSON NOT NULL, 
	evidence_json JSON, 
	review_status VARCHAR(24) DEFAULT 'suspected' NOT NULL, 
	reviewed_by UUID, 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	review_note VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_ocr_duplicate_matches PRIMARY KEY (id), 
	CONSTRAINT ck_ocr_duplicate_matches_distinct_documents CHECK (document_id != matched_document_id), 
	CONSTRAINT ck_ocr_duplicate_matches_valid_review_status CHECK (review_status IN ('suspected', 'confirmed_duplicate', 'confirmed_distinct')), 
	CONSTRAINT uq_ocr_duplicate_matches_pair UNIQUE (document_id, matched_document_id)
);

CREATE TABLE IF NOT EXISTS ocr_field_corrections (
	store_id UUID NOT NULL, 
	document_id UUID NOT NULL, 
	extraction_id UUID NOT NULL, 
	line_item_id UUID, 
	field_name VARCHAR(64) NOT NULL, 
	original_ocr_value TEXT, 
	previous_value TEXT, 
	corrected_value TEXT, 
	validation_status VARCHAR(24) DEFAULT 'user_corrected' NOT NULL, 
	failure_category VARCHAR(48), 
	ocr_confidence_at_edit NUMERIC(5, 4), 
	reason VARCHAR(500), 
	training_consent_status VARCHAR(24) DEFAULT 'not_approved' NOT NULL, 
	corrected_by UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_ocr_field_corrections PRIMARY KEY (id), 
	CONSTRAINT ck_ocr_field_corrections_valid_correction_validation_status CHECK (validation_status IN ('valid', 'low_confidence', 'unreadable', 'missing', 'ambiguous', 'mismatch', 'user_corrected', 'user_verified')), 
	CONSTRAINT ck_ocr_field_corrections_valid_correction_failure_category CHECK (failure_category IS NULL OR failure_category IN ('blurry_image', 'cropped_receipt', 'incorrect_character_recognition', 'numeric_recognition_error', 'table_structure_parsing_error', 'item_mapping_error', 'missing_information', 'invalid_extraction', 'provider_failure')), 
	CONSTRAINT ck_ocr_field_corrections_valid_training_consent_status CHECK (training_consent_status IN ('not_approved', 'pending_review', 'approved_curated', 'excluded'))
);

CREATE TABLE IF NOT EXISTS ocr_failure_records (
	store_id UUID NOT NULL, 
	document_id UUID, 
	extraction_id UUID, 
	failure_category VARCHAR(48) NOT NULL, 
	source_stage VARCHAR(32) NOT NULL, 
	error_code VARCHAR(64), 
	field_name VARCHAR(64), 
	detail VARCHAR(500), 
	actor_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_ocr_failure_records PRIMARY KEY (id), 
	CONSTRAINT ck_ocr_failure_records_valid_failure_category CHECK (failure_category IN ('blurry_image', 'cropped_receipt', 'incorrect_character_recognition', 'numeric_recognition_error', 'table_structure_parsing_error', 'item_mapping_error', 'missing_information', 'invalid_extraction', 'provider_failure')), 
	CONSTRAINT ck_ocr_failure_records_valid_failure_source_stage CHECK (source_stage IN ('upload_quality_gate', 'ocr_provider', 'structuring_parser', 'catalog_matching', 'human_correction', 'human_rejection'))
);

CREATE TABLE IF NOT EXISTS payments (
	store_id UUID NOT NULL, 
	sale_id UUID NOT NULL, 
	provider VARCHAR(32) NOT NULL, 
	payment_method VARCHAR(32) NOT NULL, 
	amount NUMERIC(12, 2) NOT NULL, 
	currency VARCHAR(3) DEFAULT 'IDR' NOT NULL, 
	status VARCHAR(32) DEFAULT 'pending' NOT NULL, 
	reconciliation_status VARCHAR(48) DEFAULT 'none' NOT NULL, 
	active_attempt_id UUID, 
	gateway_order_id VARCHAR(64), 
	gateway_transaction_id VARCHAR(128), 
	paid_at TIMESTAMP WITH TIME ZONE, 
	created_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_payments PRIMARY KEY (id), 
	CONSTRAINT ck_payments_valid_status CHECK (status IN ('pending', 'reconciliation_required', 'paid', 'failed', 'expired', 'cancelled')), 
	CONSTRAINT ck_payments_valid_reconciliation_status CHECK (reconciliation_status IN ('none', 'reconciliation_required', 'reconciled', 'manual_stock_reconciliation_required')), 
	CONSTRAINT ck_payments_positive_amount CHECK (amount > 0), 
	CONSTRAINT ck_payments_paid_requires_paid_at CHECK (status != 'paid' OR paid_at IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS payment_attempts (
	store_id UUID NOT NULL, 
	payment_id UUID NOT NULL, 
	sale_id UUID NOT NULL, 
	attempt_number INTEGER NOT NULL, 
	provider VARCHAR(32) NOT NULL, 
	payment_method VARCHAR(32) NOT NULL, 
	acquirer VARCHAR(64), 
	amount NUMERIC(12, 2) NOT NULL, 
	currency VARCHAR(3) DEFAULT 'IDR' NOT NULL, 
	gateway_order_id VARCHAR(64) NOT NULL, 
	gateway_transaction_id VARCHAR(128), 
	idempotency_key VARCHAR(128) NOT NULL, 
	status VARCHAR(32) DEFAULT 'initiating' NOT NULL, 
	gateway_transaction_status VARCHAR(32), 
	fraud_status VARCHAR(32), 
	qr_string TEXT, 
	qr_code_url VARCHAR(1000), 
	qris_expires_at TIMESTAMP WITH TIME ZONE, 
	gateway_status_code VARCHAR(16), 
	gateway_status_message VARCHAR(500), 
	error_code VARCHAR(64), 
	paid_at TIMESTAMP WITH TIME ZONE, 
	created_by UUID, 
	payment_config_id UUID, 
	gateway_environment VARCHAR(16), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_payment_attempts PRIMARY KEY (id), 
	CONSTRAINT ck_payment_attempts_positive_attempt_number CHECK (attempt_number >= 1), 
	CONSTRAINT ck_payment_attempts_positive_amount CHECK (amount > 0), 
	CONSTRAINT ck_payment_attempts_valid_status CHECK (status IN ('initiating', 'pending', 'reconciliation_required', 'paid', 'failed', 'expired', 'cancelled')), 
	CONSTRAINT uq_payment_attempts_payment_id_attempt_number UNIQUE (payment_id, attempt_number), 
	CONSTRAINT uq_payment_attempts_store_id_idempotency_key UNIQUE (store_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS payment_notification_events (
	store_id UUID, 
	payment_id UUID, 
	payment_attempt_id UUID, 
	provider VARCHAR(32) NOT NULL, 
	event_dedup_key VARCHAR(255) NOT NULL, 
	gateway_order_id VARCHAR(64) NOT NULL, 
	gateway_transaction_id VARCHAR(128), 
	notification_type VARCHAR(64) NOT NULL, 
	gateway_transaction_status VARCHAR(32), 
	gateway_status_code VARCHAR(16), 
	verification_status VARCHAR(32) NOT NULL, 
	processing_status VARCHAR(32) DEFAULT 'received' NOT NULL, 
	processing_note VARCHAR(500), 
	minimal_payload_json JSON, 
	received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	processed_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	CONSTRAINT pk_payment_notification_events PRIMARY KEY (id), 
	CONSTRAINT ck_payment_notification_events_valid_verification_status CHECK (verification_status IN ('verified', 'rejected_invalid_signature', 'rejected_mismatch')), 
	CONSTRAINT ck_payment_notification_events_valid_processing_status CHECK (processing_status IN ('received', 'processed', 'ignored_duplicate', 'ignored_out_of_order', 'failed'))
);

CREATE TABLE IF NOT EXISTS payment_status_histories (
	store_id UUID NOT NULL, 
	payment_id UUID NOT NULL, 
	payment_attempt_id UUID NOT NULL, 
	previous_status VARCHAR(32), 
	new_status VARCHAR(32) NOT NULL, 
	gateway_transaction_status VARCHAR(32), 
	source VARCHAR(32) NOT NULL, 
	reason VARCHAR(500), 
	actor_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_payment_status_histories PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS store_payment_configs (
	store_id UUID NOT NULL, 
	merchant_account_id UUID, 
	provider VARCHAR(32) DEFAULT 'midtrans' NOT NULL, 
	environment VARCHAR(16) NOT NULL, 
	credential_version INTEGER DEFAULT '1' NOT NULL, 
	merchant_id VARCHAR(64) NOT NULL, 
	server_key_encrypted TEXT NOT NULL, 
	server_key_masked VARCHAR(64) NOT NULL, 
	encryption_key_version VARCHAR(16) DEFAULT 'v1' NOT NULL, 
	qris_acquirer VARCHAR(32), 
	qris_expiry_minutes INTEGER DEFAULT '15' NOT NULL, 
	is_active_version BOOLEAN DEFAULT true NOT NULL, 
	is_enabled BOOLEAN DEFAULT false NOT NULL, 
	verification_status VARCHAR(32) DEFAULT 'unverified' NOT NULL, 
	last_verified_at TIMESTAMP WITH TIME ZONE, 
	last_verification_message VARCHAR(255), 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	created_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_store_payment_configs PRIMARY KEY (id), 
	CONSTRAINT ck_store_payment_configs_valid_provider CHECK (provider IN ('midtrans')), 
	CONSTRAINT ck_store_payment_configs_valid_environment CHECK (environment IN ('sandbox', 'production')), 
	CONSTRAINT ck_store_payment_configs_positive_credential_version CHECK (credential_version >= 1), 
	CONSTRAINT ck_store_payment_configs_valid_qris_expiry_minutes CHECK (qris_expiry_minutes >= 15 AND qris_expiry_minutes <= 1440), 
	CONSTRAINT ck_store_payment_configs_valid_verification_status CHECK (verification_status IN ('unverified', 'verified', 'invalid')), 
	CONSTRAINT uq_store_payment_configs_version UNIQUE (store_id, provider, environment, credential_version)
);

CREATE TABLE IF NOT EXISTS shopping_lists (
	store_id UUID NOT NULL, 
	list_number VARCHAR(48) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	status VARCHAR(24) DEFAULT 'draft' NOT NULL, 
	planned_for_date DATE, 
	notes VARCHAR(500), 
	total_estimated_cost NUMERIC(14, 2) DEFAULT '0.00' NOT NULL, 
	linked_purchase_id UUID, 
	created_by UUID, 
	approved_by UUID, 
	approved_at TIMESTAMP WITH TIME ZONE, 
	updated_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_shopping_lists PRIMARY KEY (id), 
	CONSTRAINT ck_shopping_lists_valid_shopping_list_status CHECK (status IN ('draft', 'ready_for_review', 'approved', 'partially_purchased', 'purchased', 'cancelled')), 
	CONSTRAINT ck_shopping_lists_non_negative_total_estimated_cost CHECK (total_estimated_cost >= 0), 
	CONSTRAINT uq_shopping_lists_store_list_number UNIQUE (store_id, list_number)
);

CREATE TABLE IF NOT EXISTS shopping_list_items (
	store_id UUID NOT NULL, 
	shopping_list_id UUID NOT NULL, 
	line_number INTEGER NOT NULL, 
	product_id UUID, 
	item_name_snapshot VARCHAR(200) NOT NULL, 
	preferred_supplier_id UUID, 
	recommended_quantity NUMERIC(14, 3) DEFAULT '0.000' NOT NULL, 
	planned_quantity NUMERIC(14, 3) NOT NULL, 
	purchased_quantity NUMERIC(14, 3) DEFAULT '0.000' NOT NULL, 
	unit VARCHAR(50) NOT NULL, 
	estimated_unit_price NUMERIC(14, 2), 
	estimated_subtotal NUMERIC(14, 2), 
	reason_code VARCHAR(48) DEFAULT 'manual' NOT NULL, 
	reason_detail VARCHAR(500), 
	status VARCHAR(24) DEFAULT 'pending' NOT NULL, 
	linked_purchase_id UUID, 
	linked_purchase_item_id UUID, 
	notes VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_shopping_list_items PRIMARY KEY (id), 
	CONSTRAINT ck_shopping_list_items_positive_line_number CHECK (line_number >= 1), 
	CONSTRAINT ck_shopping_list_items_non_negative_recommended_qty CHECK (recommended_quantity >= 0), 
	CONSTRAINT ck_shopping_list_items_positive_planned_qty CHECK (planned_quantity > 0), 
	CONSTRAINT ck_shopping_list_items_non_negative_purchased_qty CHECK (purchased_quantity >= 0), 
	CONSTRAINT ck_shopping_list_items_non_negative_estimated_unit_price CHECK (estimated_unit_price IS NULL OR estimated_unit_price >= 0), 
	CONSTRAINT ck_shopping_list_items_non_negative_estimated_subtotal CHECK (estimated_subtotal IS NULL OR estimated_subtotal >= 0), 
	CONSTRAINT ck_shopping_list_items_valid_shopping_list_item_status CHECK (status IN ('pending', 'partially_purchased', 'purchased', 'cancelled')), 
	CONSTRAINT uq_shopping_list_items_list_line UNIQUE (shopping_list_id, line_number)
);

CREATE TABLE IF NOT EXISTS price_change_alerts (
	store_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	supplier_id UUID, 
	comparison_scope VARCHAR(24) NOT NULL, 
	baseline_purchase_item_id UUID NOT NULL, 
	latest_purchase_item_id UUID NOT NULL, 
	normalized_unit VARCHAR(50) NOT NULL, 
	previous_unit_price NUMERIC(14, 2) NOT NULL, 
	current_unit_price NUMERIC(14, 2) NOT NULL, 
	price_delta NUMERIC(14, 2) NOT NULL, 
	change_percentage NUMERIC(8, 2) NOT NULL, 
	direction VARCHAR(16) NOT NULL, 
	severity VARCHAR(16) DEFAULT 'info' NOT NULL, 
	status VARCHAR(24) DEFAULT 'open' NOT NULL, 
	dedup_key VARCHAR(160) NOT NULL, 
	acknowledged_by UUID, 
	acknowledged_at TIMESTAMP WITH TIME ZONE, 
	note VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_price_change_alerts PRIMARY KEY (id), 
	CONSTRAINT ck_price_change_alerts_valid_comparison_scope CHECK (comparison_scope IN ('same_supplier', 'cross_supplier')), 
	CONSTRAINT ck_price_change_alerts_valid_price_direction CHECK (direction IN ('increase', 'decrease')), 
	CONSTRAINT ck_price_change_alerts_valid_alert_severity CHECK (severity IN ('info', 'warning', 'high')), 
	CONSTRAINT ck_price_change_alerts_valid_alert_status CHECK (status IN ('open', 'acknowledged', 'dismissed')), 
	CONSTRAINT uq_price_change_alerts_store_dedup UNIQUE (store_id, dedup_key)
);

CREATE TABLE IF NOT EXISTS products (
	store_id UUID NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	normalized_name VARCHAR(200) NOT NULL, 
	category VARCHAR(100) NOT NULL, 
	unit VARCHAR(50) NOT NULL, 
	sale_price NUMERIC(12, 2) NOT NULL, 
	status VARCHAR(20) DEFAULT 'active' NOT NULL, 
	catalog_type VARCHAR(20) DEFAULT 'standard' NOT NULL, 
	shelf_life_days INTEGER, 
	min_stock_threshold INTEGER, 
	target_stock_level INTEGER, 
	preferred_supplier_id UUID, 
	reorder_lead_time_days INTEGER, 
	default_purchase_unit VARCHAR(50), 
	default_purchase_pack_size NUMERIC(14, 3), 
	reorder_notes VARCHAR(500), 
	created_by UUID, 
	updated_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_products PRIMARY KEY (id), 
	CONSTRAINT ck_products_valid_status CHECK (status IN ('active', 'inactive')), 
	CONSTRAINT ck_products_valid_catalog_type CHECK (catalog_type IN ('standard', 'menu', 'ingredient')), 
	CONSTRAINT ck_products_non_negative_sale_price CHECK (sale_price >= 0), 
	CONSTRAINT ck_products_positive_shelf_life_days CHECK (shelf_life_days IS NULL OR shelf_life_days > 0), 
	CONSTRAINT ck_products_non_negative_min_stock_threshold CHECK (min_stock_threshold IS NULL OR min_stock_threshold >= 0), 
	CONSTRAINT ck_products_non_negative_target_stock_level CHECK (target_stock_level IS NULL OR target_stock_level >= 0), 
	CONSTRAINT ck_products_valid_target_vs_min_stock CHECK (target_stock_level IS NULL OR min_stock_threshold IS NULL OR target_stock_level >= min_stock_threshold), 
	CONSTRAINT ck_products_non_negative_lead_time CHECK (reorder_lead_time_days IS NULL OR reorder_lead_time_days >= 0), 
	CONSTRAINT ck_products_positive_default_purchase_pack_size CHECK (default_purchase_pack_size IS NULL OR default_purchase_pack_size > 0), 
	CONSTRAINT uq_products_store_id_normalized_name UNIQUE (store_id, normalized_name)
);

CREATE TABLE IF NOT EXISTS product_aliases (
	product_id UUID NOT NULL, 
	alias VARCHAR(200) NOT NULL, 
	normalized_alias VARCHAR(200) NOT NULL, 
	is_active BOOLEAN DEFAULT true NOT NULL, 
	created_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_product_aliases PRIMARY KEY (id), 
	CONSTRAINT uq_product_aliases_product_id_normalized_alias UNIQUE (product_id, normalized_alias)
);

CREATE TABLE IF NOT EXISTS purchases (
	store_id UUID NOT NULL, 
	ocr_document_id UUID, 
	ocr_extraction_id UUID, 
	supplier_id UUID, 
	purchase_number VARCHAR(64) NOT NULL, 
	supplier_name_snapshot VARCHAR(200), 
	invoice_number VARCHAR(100), 
	transaction_date DATE, 
	subtotal_amount NUMERIC(14, 2), 
	discount_amount NUMERIC(14, 2) DEFAULT '0.00', 
	tax_amount NUMERIC(14, 2) DEFAULT '0.00', 
	additional_fee_amount NUMERIC(14, 2) DEFAULT '0.00', 
	total_amount NUMERIC(14, 2), 
	currency VARCHAR(3) DEFAULT 'IDR' NOT NULL, 
	status VARCHAR(24) DEFAULT 'confirmed' NOT NULL, 
	source_type VARCHAR(24) DEFAULT 'ocr_receipt' NOT NULL, 
	inventory_posting_status VARCHAR(32) DEFAULT 'not_posted' NOT NULL, 
	idempotency_key VARCHAR(128), 
	notes VARCHAR(500), 
	confirmed_by UUID, 
	confirmed_at TIMESTAMP WITH TIME ZONE, 
	cancelled_by UUID, 
	cancelled_at TIMESTAMP WITH TIME ZONE, 
	cancel_reason VARCHAR(500), 
	created_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_purchases PRIMARY KEY (id), 
	CONSTRAINT ck_purchases_valid_purchase_status CHECK (status IN ('draft', 'awaiting_review', 'confirmed', 'cancelled')), 
	CONSTRAINT ck_purchases_valid_purchase_source_type CHECK (source_type IN ('ocr_receipt', 'manual')), 
	CONSTRAINT ck_purchases_valid_inventory_posting_status CHECK (inventory_posting_status IN ('not_posted', 'partially_posted', 'posted_to_inventory', 'cancelled')), 
	CONSTRAINT ck_purchases_non_negative_discount_amount CHECK (discount_amount IS NULL OR discount_amount >= 0), 
	CONSTRAINT ck_purchases_non_negative_tax_amount CHECK (tax_amount IS NULL OR tax_amount >= 0), 
	CONSTRAINT ck_purchases_non_negative_additional_fee_amount CHECK (additional_fee_amount IS NULL OR additional_fee_amount >= 0), 
	CONSTRAINT ck_purchases_non_negative_total_amount CHECK (total_amount IS NULL OR total_amount >= 0), 
	CONSTRAINT uq_purchases_store_purchase_number UNIQUE (store_id, purchase_number)
);

CREATE TABLE IF NOT EXISTS purchase_items (
	store_id UUID NOT NULL, 
	purchase_id UUID NOT NULL, 
	ocr_line_item_id UUID, 
	product_id UUID, 
	inventory_batch_id UUID, 
	line_number INTEGER NOT NULL, 
	raw_item_name VARCHAR(255), 
	normalized_item_name VARCHAR(255) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit VARCHAR(50) DEFAULT 'pcs' NOT NULL, 
	pack_size NUMERIC(14, 3), 
	unit_price NUMERIC(14, 2), 
	subtotal NUMERIC(14, 2), 
	expiration_status VARCHAR(32) DEFAULT 'unknown_needs_inspection' NOT NULL, 
	expiration_date DATE, 
	expiry_source VARCHAR(32) DEFAULT 'none' NOT NULL, 
	entry_source VARCHAR(24) DEFAULT 'ocr' NOT NULL, 
	mapping_status VARCHAR(24) DEFAULT 'unmapped' NOT NULL, 
	notes VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_purchase_items PRIMARY KEY (id), 
	CONSTRAINT ck_purchase_items_positive_purchase_line_number CHECK (line_number >= 1), 
	CONSTRAINT ck_purchase_items_positive_purchase_item_quantity CHECK (quantity > 0), 
	CONSTRAINT ck_purchase_items_positive_purchase_pack_size CHECK (pack_size IS NULL OR pack_size > 0), 
	CONSTRAINT ck_purchase_items_non_negative_purchase_unit_price CHECK (unit_price IS NULL OR unit_price >= 0), 
	CONSTRAINT ck_purchase_items_non_negative_purchase_subtotal CHECK (subtotal IS NULL OR subtotal >= 0), 
	CONSTRAINT ck_purchase_items_valid_purchase_expiration_status CHECK (expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')), 
	CONSTRAINT ck_purchase_items_purchase_expiry_date_matches_status CHECK ((expiration_status = 'known' AND expiration_date IS NOT NULL) OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') AND expiration_date IS NULL)), 
	CONSTRAINT ck_purchase_items_valid_purchase_expiry_source CHECK (expiry_source IN ('none', 'ocr_explicit', 'manual', 'default_shelf_life_estimated')), 
	CONSTRAINT ck_purchase_items_valid_purchase_entry_source CHECK (entry_source IN ('ocr', 'ocr_corrected', 'manual')), 
	CONSTRAINT ck_purchase_items_valid_purchase_mapping_status CHECK (mapping_status IN ('mapped', 'unmapped')), 
	CONSTRAINT uq_purchase_items_purchase_line UNIQUE (purchase_id, line_number)
);

CREATE TABLE IF NOT EXISTS recipes (
	store_id UUID NOT NULL, 
	menu_product_id UUID NOT NULL, 
	recipe_version INTEGER NOT NULL, 
	output_quantity NUMERIC(12, 3) DEFAULT 1.000 NOT NULL, 
	output_unit VARCHAR(50) DEFAULT 'porsi' NOT NULL, 
	effective_from TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	effective_until TIMESTAMP WITH TIME ZONE, 
	status VARCHAR(24) DEFAULT 'draft' NOT NULL, 
	change_note VARCHAR(500), 
	is_complete BOOLEAN DEFAULT false NOT NULL, 
	created_by UUID, 
	updated_by UUID, 
	activated_by UUID, 
	activated_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_recipes PRIMARY KEY (id), 
	CONSTRAINT ck_recipes_positive_recipe_version CHECK (recipe_version >= 1), 
	CONSTRAINT ck_recipes_positive_output_quantity CHECK (output_quantity > 0), 
	CONSTRAINT ck_recipes_valid_recipe_status CHECK (status IN ('draft', 'active', 'superseded', 'archived')), 
	CONSTRAINT ck_recipes_valid_effective_window CHECK (effective_until IS NULL OR effective_until >= effective_from), 
	CONSTRAINT uq_recipes_store_menu_version UNIQUE (store_id, menu_product_id, recipe_version)
);

CREATE TABLE IF NOT EXISTS recipe_ingredients (
	store_id UUID NOT NULL, 
	recipe_id UUID NOT NULL, 
	ingredient_product_id UUID NOT NULL, 
	line_number INTEGER NOT NULL, 
	quantity NUMERIC(14, 3) NOT NULL, 
	unit VARCHAR(50) NOT NULL, 
	pack_size NUMERIC(14, 3), 
	preparation_notes VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_recipe_ingredients PRIMARY KEY (id), 
	CONSTRAINT ck_recipe_ingredients_positive_line_number CHECK (line_number >= 1), 
	CONSTRAINT ck_recipe_ingredients_positive_quantity CHECK (quantity > 0), 
	CONSTRAINT ck_recipe_ingredients_positive_pack_size CHECK (pack_size IS NULL OR pack_size > 0), 
	CONSTRAINT uq_recipe_ingredients_recipe_ingredient UNIQUE (recipe_id, ingredient_product_id), 
	CONSTRAINT uq_recipe_ingredients_recipe_line UNIQUE (recipe_id, line_number)
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
	session_id UUID NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	consumed_at TIMESTAMP WITH TIME ZONE, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	replaced_by_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_refresh_tokens PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS sales (
	store_id UUID NOT NULL, 
	cashier_id UUID NOT NULL, 
	shift_id UUID, 
	transaction_number VARCHAR(64), 
	status VARCHAR(32) DEFAULT 'draft' NOT NULL, 
	input_source VARCHAR(16) DEFAULT 'manual' NOT NULL, 
	transaction_date TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	subtotal NUMERIC(12, 2) DEFAULT 0.00 NOT NULL, 
	grand_total NUMERIC(12, 2) DEFAULT 0.00 NOT NULL, 
	currency VARCHAR(3) DEFAULT 'IDR' NOT NULL, 
	pricing_snapshot_at TIMESTAMP WITH TIME ZONE, 
	confirmed_by UUID, 
	confirmed_at TIMESTAMP WITH TIME ZONE, 
	cancelled_by UUID, 
	cancelled_at TIMESTAMP WITH TIME ZONE, 
	cancellation_reason VARCHAR(500), 
	cart_idempotency_key VARCHAR(128), 
	checkout_idempotency_key VARCHAR(128), 
	stock_deduction_status VARCHAR(24) DEFAULT 'not_deducted' NOT NULL, 
	ingredient_deduction_status VARCHAR(24) DEFAULT 'not_applicable' NOT NULL, 
	refund_status VARCHAR(24) DEFAULT 'none' NOT NULL, 
	stock_deducted_at TIMESTAMP WITH TIME ZONE, 
	paid_at TIMESTAMP WITH TIME ZONE, 
	payment_reference VARCHAR(128), 
	payment_method VARCHAR(32), 
	notes VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_sales PRIMARY KEY (id), 
	CONSTRAINT ck_sales_valid_status CHECK (status IN ('draft', 'awaiting_confirmation', 'awaiting_payment', 'paid', 'failed', 'expired', 'cancelled')), 
	CONSTRAINT ck_sales_valid_input_source CHECK (input_source IN ('manual', 'voice', 'mixed')), 
	CONSTRAINT ck_sales_valid_stock_deduction_status CHECK (stock_deduction_status IN ('not_deducted', 'deducted')), 
	CONSTRAINT ck_sales_valid_ingredient_deduction_status CHECK (ingredient_deduction_status IN ('not_applicable', 'pending', 'completed', 'requires_review', 'partially_reversed', 'reversed')), 
	CONSTRAINT ck_sales_valid_refund_status CHECK (refund_status IN ('none', 'partially_refunded', 'refunded', 'cancelled_post_sale')), 
	CONSTRAINT ck_sales_non_negative_subtotal CHECK (subtotal >= 0), 
	CONSTRAINT ck_sales_non_negative_grand_total CHECK (grand_total >= 0), 
	CONSTRAINT ck_sales_transaction_number_matches_lifecycle CHECK ((status IN ('draft', 'awaiting_confirmation') AND transaction_number IS NULL) OR (status IN ('awaiting_payment', 'paid', 'failed', 'expired') AND transaction_number IS NOT NULL) OR (status = 'cancelled')), 
	CONSTRAINT ck_sales_paid_requires_paid_at CHECK (status != 'paid' OR paid_at IS NOT NULL), 
	CONSTRAINT ck_sales_stock_deduction_requires_paid CHECK (stock_deduction_status != 'deducted' OR status = 'paid')
);

CREATE TABLE IF NOT EXISTS sale_items (
	sale_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	line_number INTEGER NOT NULL, 
	product_name_snapshot VARCHAR(200) NOT NULL, 
	product_category_snapshot VARCHAR(100) NOT NULL, 
	unit_snapshot VARCHAR(50) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_price_snapshot NUMERIC(12, 2) NOT NULL, 
	subtotal NUMERIC(12, 2) NOT NULL, 
	item_source VARCHAR(16) DEFAULT 'manual' NOT NULL, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_sale_items PRIMARY KEY (id), 
	CONSTRAINT ck_sale_items_positive_line_number CHECK (line_number >= 1), 
	CONSTRAINT ck_sale_items_positive_quantity CHECK (quantity > 0), 
	CONSTRAINT ck_sale_items_non_negative_unit_price CHECK (unit_price_snapshot >= 0), 
	CONSTRAINT ck_sale_items_non_negative_subtotal CHECK (subtotal >= 0), 
	CONSTRAINT ck_sale_items_valid_item_source CHECK (item_source IN ('manual', 'voice')), 
	CONSTRAINT uq_sale_items_sale_id_product_id UNIQUE (sale_id, product_id), 
	CONSTRAINT uq_sale_items_sale_id_line_number UNIQUE (sale_id, line_number)
);

CREATE TABLE IF NOT EXISTS stock_movements (
	store_id UUID NOT NULL, 
	batch_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	supplier_id UUID, 
	movement_type VARCHAR(32) NOT NULL, 
	quantity_change INTEGER NOT NULL, 
	quantity_before INTEGER NOT NULL, 
	quantity_after INTEGER NOT NULL, 
	unit_snapshot VARCHAR(50), 
	reference_type VARCHAR(64) NOT NULL, 
	reference_id VARCHAR(128), 
	reason VARCHAR(128), 
	description VARCHAR(500), 
	actor_id UUID, 
	operation_key VARCHAR(128), 
	idempotency_key VARCHAR(128), 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_stock_movements PRIMARY KEY (id), 
	CONSTRAINT ck_stock_movements_valid_movement_type CHECK (movement_type IN ('stock_in', 'stock_out', 'sale_deduction', 'damaged', 'supplier_return', 'customer_return', 'expired', 'physical_correction', 'recipe_consumption', 'consumption_reversal', 'consumption_adjustment', 'kitchen_waste', 'stock_opname')), 
	CONSTRAINT ck_stock_movements_non_zero_change CHECK (quantity_change != 0), 
	CONSTRAINT ck_stock_movements_non_negative_before CHECK (quantity_before >= 0), 
	CONSTRAINT ck_stock_movements_non_negative_after CHECK (quantity_after >= 0), 
	CONSTRAINT ck_stock_movements_consistent_balance CHECK (quantity_after = quantity_before + quantity_change)
);

CREATE TABLE IF NOT EXISTS stock_reservations (
	store_id UUID NOT NULL, 
	sale_id UUID NOT NULL, 
	sale_item_id UUID NOT NULL, 
	payment_attempt_id UUID NOT NULL, 
	batch_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	reserved_quantity INTEGER NOT NULL, 
	status VARCHAR(24) DEFAULT 'active' NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	consumed_at TIMESTAMP WITH TIME ZONE, 
	released_at TIMESTAMP WITH TIME ZONE, 
	release_reason VARCHAR(255), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_stock_reservations PRIMARY KEY (id), 
	CONSTRAINT ck_stock_reservations_positive_reserved_quantity CHECK (reserved_quantity > 0), 
	CONSTRAINT ck_stock_reservations_valid_status CHECK (status IN ('active', 'consumed', 'released')), 
	CONSTRAINT uq_stock_reservations_attempt_item_batch UNIQUE (payment_attempt_id, sale_item_id, batch_id)
);

CREATE TABLE IF NOT EXISTS stores (
	name VARCHAR(255) NOT NULL, 
	status VARCHAR(32) DEFAULT 'active' NOT NULL, 
	timezone VARCHAR(64) DEFAULT 'Asia/Jakarta' NOT NULL, 
	expiry_warning_days INTEGER DEFAULT '3' NOT NULL, 
	default_min_stock_threshold INTEGER, 
	notification_preferences_json JSONB, 
	business_type VARCHAR(32) DEFAULT 'culinary' NOT NULL, 
	consignment_enabled BOOLEAN DEFAULT true NOT NULL, 
	expiry_usable_until_policy VARCHAR(32) DEFAULT 'inclusive_expiry_date' NOT NULL, 
	max_store_admins INTEGER DEFAULT '1' NOT NULL, 
	max_cashiers INTEGER DEFAULT '3' NOT NULL, 
	partner_token VARCHAR(16), 
	partner_token_updated_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_stores PRIMARY KEY (id), 
	CONSTRAINT ck_stores_valid_status CHECK (status IN ('active', 'inactive')), 
	CONSTRAINT ck_stores_valid_expiry_warning_days CHECK (expiry_warning_days >= 1 AND expiry_warning_days <= 365), 
	CONSTRAINT ck_stores_non_negative_default_min_stock_threshold CHECK (default_min_stock_threshold IS NULL OR default_min_stock_threshold >= 0), 
	CONSTRAINT ck_stores_valid_store_business_type CHECK (business_type IN ('culinary', 'retail_consignment', 'hybrid')), 
	CONSTRAINT ck_stores_valid_expiry_usable_until_policy CHECK (expiry_usable_until_policy IN ('inclusive_expiry_date', 'strict_before_expiry')), 
	CONSTRAINT ck_stores_valid_max_store_admins CHECK (max_store_admins >= 1 AND max_store_admins <= 20), 
	CONSTRAINT ck_stores_valid_max_cashiers CHECK (max_cashiers >= 1 AND max_cashiers <= 50)
);

CREATE TABLE IF NOT EXISTS suppliers (
	store_id UUID NOT NULL, 
	user_id UUID, 
	supplier_code VARCHAR(64) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	normalized_name VARCHAR(200) NOT NULL, 
	contact_person VARCHAR(200), 
	phone VARCHAR(32), 
	email VARCHAR(320), 
	address VARCHAR(500), 
	business_location VARCHAR(255), 
	cooperation_status VARCHAR(32) DEFAULT 'active' NOT NULL, 
	qr_code_id VARCHAR(128), 
	qr_is_active BOOLEAN DEFAULT true NOT NULL, 
	created_by UUID, 
	whatsapp_phone_e164 VARCHAR(32), 
	whatsapp_phone_verified BOOLEAN DEFAULT false NOT NULL, 
	whatsapp_verified_at TIMESTAMP WITH TIME ZONE, 
	whatsapp_verified_by UUID, 
	updated_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_suppliers PRIMARY KEY (id), 
	CONSTRAINT ck_suppliers_valid_cooperation_status CHECK (cooperation_status IN ('active', 'suspended', 'inactive')), 
	CONSTRAINT uq_suppliers_store_id_supplier_code UNIQUE (store_id, supplier_code)
);

CREATE TABLE IF NOT EXISTS supplier_qr_identities (
	store_id UUID NOT NULL, 
	supplier_id UUID NOT NULL, 
	qr_code_id VARCHAR(128) NOT NULL, 
	payload_version VARCHAR(16) DEFAULT 'V1' NOT NULL, 
	is_active BOOLEAN DEFAULT true NOT NULL, 
	issued_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	revoked_reason VARCHAR(64), 
	issued_by UUID, 
	revoked_by UUID, 
	id UUID NOT NULL, 
	CONSTRAINT pk_supplier_qr_identities PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS supplier_activation_invitations (
	store_id UUID NOT NULL, 
	supplier_id UUID NOT NULL, 
	token_hash VARCHAR(128) NOT NULL, 
	token_preview VARCHAR(24) NOT NULL, 
	invited_email VARCHAR(320), 
	invited_whatsapp_e164 VARCHAR(32), 
	status VARCHAR(24) DEFAULT 'pending' NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	used_at TIMESTAMP WITH TIME ZONE, 
	used_by_user_id UUID, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	revoked_by UUID, 
	revoke_reason VARCHAR(120), 
	created_by UUID, 
	notes VARCHAR(255), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_supplier_activation_invitations PRIMARY KEY (id), 
	CONSTRAINT ck_supplier_activation_invitations_valid_supplier_activ_03a9 CHECK (status IN ('pending', 'used', 'revoked', 'expired'))
);

CREATE TABLE IF NOT EXISTS supplier_products (
	store_id UUID NOT NULL, 
	supplier_id UUID NOT NULL, 
	product_id UUID NOT NULL, 
	relationship_status VARCHAR(32) DEFAULT 'active' NOT NULL, 
	notes VARCHAR(255), 
	created_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_supplier_products PRIMARY KEY (id), 
	CONSTRAINT ck_supplier_products_valid_relationship_status CHECK (relationship_status IN ('active', 'inactive')), 
	CONSTRAINT uq_supplier_products_supplier_id_product_id UNIQUE (supplier_id, product_id)
);

CREATE TABLE IF NOT EXISTS users (
	store_id UUID, 
	email VARCHAR(320) NOT NULL, 
	email_verified BOOLEAN DEFAULT false NOT NULL, 
	full_name VARCHAR(255) NOT NULL, 
	avatar_url VARCHAR(1024), 
	password_hash VARCHAR(512), 
	role VARCHAR(32) NOT NULL, 
	account_status VARCHAR(24) DEFAULT 'active' NOT NULL, 
	is_active BOOLEAN DEFAULT true NOT NULL, 
	pending_supplier_id UUID, 
	last_login_at TIMESTAMP WITH TIME ZONE, 
	password_changed_at TIMESTAMP WITH TIME ZONE, 
	permission_overrides_json JSONB, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_users PRIMARY KEY (id), 
	CONSTRAINT ck_users_valid_role CHECK (role IN ('store_owner', 'cashier', 'store_admin', 'supplier', 'system_admin')), 
	CONSTRAINT ck_users_valid_account_status CHECK (account_status IN ('active', 'pending', 'suspended', 'disabled')), 
	CONSTRAINT ck_users_role_store_scope CHECK ((role IN ('store_owner', 'cashier', 'store_admin') AND store_id IS NOT NULL) OR (role = 'system_admin' AND store_id IS NULL) OR (role = 'supplier'))
);

CREATE TABLE IF NOT EXISTS user_auth_identities (
	user_id UUID NOT NULL, 
	provider VARCHAR(32) NOT NULL, 
	provider_subject VARCHAR(255) NOT NULL, 
	provider_email VARCHAR(320), 
	provider_email_verified BOOLEAN DEFAULT false NOT NULL, 
	provider_display_name VARCHAR(255), 
	provider_avatar_url VARCHAR(1024), 
	linked_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	last_authenticated_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_user_auth_identities PRIMARY KEY (id), 
	CONSTRAINT ck_user_auth_identities_valid_provider CHECK (provider IN ('google')), 
	CONSTRAINT uq_user_auth_identities_provider_subject UNIQUE (provider, provider_subject), 
	CONSTRAINT uq_user_auth_identities_user_provider UNIQUE (user_id, provider)
);

CREATE TABLE IF NOT EXISTS oauth_auth_challenges (
	challenge_type VARCHAR(32) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	payload_json JSONB, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	consumed_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_oauth_auth_challenges PRIMARY KEY (id), 
	CONSTRAINT ck_oauth_auth_challenges_valid_challenge_type CHECK (challenge_type IN ('oauth_state', 'google_onboarding', 'google_account_link', 'id_token_jti'))
);

CREATE TABLE IF NOT EXISTS user_sessions (
	user_id UUID NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	last_used_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	revoked_reason VARCHAR(64), 
	user_agent VARCHAR(512), 
	ip_address VARCHAR(64), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_user_sessions PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS whatsapp_conversation_sessions (
	session_key VARCHAR(140) NOT NULL, 
	store_id UUID, 
	supplier_id UUID, 
	sender_phone_e164 VARCHAR(32) NOT NULL, 
	channel_mode VARCHAR(16) DEFAULT 'demo' NOT NULL, 
	state VARCHAR(32) DEFAULT 'idle' NOT NULL, 
	draft_payload_json JSONB, 
	last_shipment_id UUID, 
	last_inbound_at TIMESTAMP WITH TIME ZONE, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_whatsapp_conversation_sessions PRIMARY KEY (id), 
	CONSTRAINT ck_whatsapp_conversation_sessions_valid_wa_session_channel_mode CHECK (channel_mode IN ('demo', 'production')), 
	CONSTRAINT ck_whatsapp_conversation_sessions_valid_wa_session_state CHECK (state IN ('idle', 'awaiting_confirmation', 'completed', 'cancelled', 'unverified'))
);

CREATE TABLE IF NOT EXISTS whatsapp_inbound_messages (
	store_id UUID, 
	supplier_id UUID, 
	channel_mode VARCHAR(16) DEFAULT 'demo' NOT NULL, 
	provider_message_id VARCHAR(128) NOT NULL, 
	sender_phone_e164 VARCHAR(32) NOT NULL, 
	direction VARCHAR(16) DEFAULT 'inbound' NOT NULL, 
	message_text TEXT NOT NULL, 
	raw_payload_json JSONB, 
	signature_verified BOOLEAN DEFAULT false NOT NULL, 
	processing_status VARCHAR(32) DEFAULT 'processed' NOT NULL, 
	shipment_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID NOT NULL, 
	CONSTRAINT pk_whatsapp_inbound_messages PRIMARY KEY (id), 
	CONSTRAINT ck_whatsapp_inbound_messages_valid_wa_msg_channel_mode CHECK (channel_mode IN ('demo', 'production')), 
	CONSTRAINT ck_whatsapp_inbound_messages_valid_wa_msg_direction CHECK (direction IN ('inbound', 'outbound')), 
	CONSTRAINT ck_whatsapp_inbound_messages_demo_message_never_marked__1777 CHECK (NOT (channel_mode = 'demo' AND signature_verified)), 
	CONSTRAINT uq_wa_inbound_messages_mode_dir_provider UNIQUE (channel_mode, direction, provider_message_id)
);

CREATE TABLE IF NOT EXISTS whatsapp_user_links (
	store_id UUID NOT NULL, 
	user_id UUID NOT NULL, 
	phone_e164 VARCHAR(32) NOT NULL, 
	verification_code_hash VARCHAR(128), 
	verification_code_expires_at TIMESTAMP WITH TIME ZONE, 
	status VARCHAR(24) DEFAULT 'pending_verification' NOT NULL, 
	opt_in_notifications BOOLEAN DEFAULT true NOT NULL, 
	verified_at TIMESTAMP WITH TIME ZONE, 
	unlinked_at TIMESTAMP WITH TIME ZONE, 
	last_interaction_at TIMESTAMP WITH TIME ZONE, 
	created_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_whatsapp_user_links PRIMARY KEY (id), 
	CONSTRAINT ck_whatsapp_user_links_valid_wa_link_status CHECK (status IN ('pending_verification', 'verified', 'unlinked', 'revoked'))
);

CREATE TABLE IF NOT EXISTS whatsapp_message_templates (
	store_id UUID NOT NULL, 
	template_name VARCHAR(128) NOT NULL, 
	purpose_code VARCHAR(48) NOT NULL, 
	category VARCHAR(24) DEFAULT 'utility' NOT NULL, 
	language_code VARCHAR(16) DEFAULT 'id' NOT NULL, 
	body_preview TEXT NOT NULL, 
	meta_approval_status VARCHAR(24) DEFAULT 'draft' NOT NULL, 
	is_active BOOLEAN DEFAULT true NOT NULL, 
	created_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_whatsapp_message_templates PRIMARY KEY (id), 
	CONSTRAINT ck_whatsapp_message_templates_valid_wa_template_category CHECK (category IN ('utility', 'authentication', 'marketing', 'service')), 
	CONSTRAINT ck_whatsapp_message_templates_valid_wa_template_approval_status CHECK (meta_approval_status IN ('draft', 'pending_meta_review', 'approved', 'rejected')), 
	CONSTRAINT uq_wa_templates_store_name_lang UNIQUE (store_id, template_name, language_code)
);

CREATE TABLE IF NOT EXISTS whatsapp_usage_records (
	store_id UUID NOT NULL, 
	user_link_id UUID, 
	wamid VARCHAR(160), 
	direction VARCHAR(16) NOT NULL, 
	channel_mode VARCHAR(16) NOT NULL, 
	message_category VARCHAR(24) NOT NULL, 
	template_name VARCHAR(128), 
	command_name VARCHAR(48), 
	delivery_status VARCHAR(24) DEFAULT 'received' NOT NULL, 
	failure_reason VARCHAR(500), 
	estimated_cost_idr NUMERIC(12, 2) DEFAULT '0.00' NOT NULL, 
	billable BOOLEAN DEFAULT false NOT NULL, 
	within_free_tier BOOLEAN DEFAULT true NOT NULL, 
	sent_at TIMESTAMP WITH TIME ZONE, 
	delivered_at TIMESTAMP WITH TIME ZONE, 
	read_at TIMESTAMP WITH TIME ZONE, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_whatsapp_usage_records PRIMARY KEY (id), 
	CONSTRAINT ck_whatsapp_usage_records_valid_wa_usage_direction CHECK (direction IN ('inbound', 'outbound')), 
	CONSTRAINT ck_whatsapp_usage_records_valid_wa_usage_channel_mode CHECK (channel_mode IN ('production', 'demo')), 
	CONSTRAINT ck_whatsapp_usage_records_valid_wa_usage_category CHECK (message_category IN ('service', 'utility', 'authentication', 'marketing', 'inbound_free')), 
	CONSTRAINT ck_whatsapp_usage_records_valid_wa_usage_delivery_status CHECK (delivery_status IN ('received', 'queued', 'sent', 'delivered', 'read', 'failed', 'simulated')), 
	CONSTRAINT ck_whatsapp_usage_records_non_negative_wa_estimated_cost CHECK (estimated_cost_idr >= 0)
);

CREATE TABLE IF NOT EXISTS whatsapp_store_quotas (
	store_id UUID NOT NULL, 
	monthly_outbound_limit INTEGER DEFAULT '1000' NOT NULL, 
	monthly_utility_limit INTEGER DEFAULT '300' NOT NULL, 
	monthly_budget_cap_idr NUMERIC(14, 2) DEFAULT '150000.00' NOT NULL, 
	free_service_monthly_allowance INTEGER DEFAULT '1000' NOT NULL, 
	allow_proactive_alerts BOOLEAN DEFAULT true NOT NULL, 
	alert_on_quota_pct INTEGER DEFAULT '80' NOT NULL, 
	updated_by UUID, 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_whatsapp_store_quotas PRIMARY KEY (id), 
	CONSTRAINT ck_whatsapp_store_quotas_non_negative_outbound_limit CHECK (monthly_outbound_limit >= 0), 
	CONSTRAINT ck_whatsapp_store_quotas_non_negative_utility_limit CHECK (monthly_utility_limit >= 0), 
	CONSTRAINT ck_whatsapp_store_quotas_non_negative_budget_cap CHECK (monthly_budget_cap_idr >= 0), 
	CONSTRAINT ck_whatsapp_store_quotas_non_negative_free_service_allowance CHECK (free_service_monthly_allowance >= 0), 
	CONSTRAINT ck_whatsapp_store_quotas_valid_alert_quota_pct CHECK (alert_on_quota_pct >= 10 AND alert_on_quota_pct <= 100), 
	CONSTRAINT uq_wa_store_quotas_store_id UNIQUE (store_id)
);

CREATE TABLE IF NOT EXISTS whatsapp_receipt_intakes (
	store_id UUID, 
	user_link_id UUID, 
	ocr_document_id UUID, 
	wamid VARCHAR(160) NOT NULL, 
	sender_phone_e164 VARCHAR(32) NOT NULL, 
	channel_mode VARCHAR(16) DEFAULT 'production' NOT NULL, 
	media_id VARCHAR(160), 
	media_mime_type VARCHAR(100), 
	media_sha256 VARCHAR(128), 
	caption VARCHAR(500), 
	intake_status VARCHAR(32) DEFAULT 'received' NOT NULL, 
	review_path VARCHAR(255), 
	reply_wamid VARCHAR(160), 
	reply_delivery_status VARCHAR(24) DEFAULT 'not_sent' NOT NULL, 
	error_code VARCHAR(64), 
	error_message VARCHAR(500), 
	id UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_whatsapp_receipt_intakes PRIMARY KEY (id), 
	CONSTRAINT ck_whatsapp_receipt_intakes_valid_wa_receipt_channel_mode CHECK (channel_mode IN ('production', 'demo')), 
	CONSTRAINT ck_whatsapp_receipt_intakes_valid_wa_receipt_intake_status CHECK (intake_status IN ('received', 'media_failed', 'validation_failed', 'ocr_ready_for_review', 'ocr_failed', 'reply_failed', 'duplicate')), 
	CONSTRAINT ck_whatsapp_receipt_intakes_valid_wa_receipt_reply_deli_ca90 CHECK (reply_delivery_status IN ('not_sent', 'queued', 'sent', 'delivered', 'read', 'failed', 'simulated')), 
	CONSTRAINT uq_wa_receipt_intakes_wamid UNIQUE (wamid)
);

-- =============================================================================
-- Indexes
-- =============================================================================

CREATE INDEX IF NOT EXISTS ix_audit_logs_action ON audit_logs (action);
CREATE INDEX IF NOT EXISTS ix_audit_logs_actor_id ON audit_logs (actor_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_actor_role ON audit_logs (actor_role);
CREATE INDEX IF NOT EXISTS ix_audit_logs_correlation_id ON audit_logs (correlation_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs (created_at);
CREATE INDEX IF NOT EXISTS ix_audit_logs_entity_id ON audit_logs (entity_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_entity_type ON audit_logs (entity_type);
CREATE INDEX IF NOT EXISTS ix_audit_logs_store_action_created ON audit_logs (store_id, action, created_at);
CREATE INDEX IF NOT EXISTS ix_audit_logs_store_actor_created ON audit_logs (store_id, actor_id, created_at);
CREATE INDEX IF NOT EXISTS ix_audit_logs_store_created_at ON audit_logs (store_id, created_at);
CREATE INDEX IF NOT EXISTS ix_audit_logs_store_entity ON audit_logs (store_id, entity_type, entity_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_store_id ON audit_logs (store_id);
CREATE INDEX IF NOT EXISTS ix_cashier_shifts_cashier_id ON cashier_shifts (cashier_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_cashier_shifts_shift_number ON cashier_shifts (shift_number);
CREATE INDEX IF NOT EXISTS ix_cashier_shifts_status ON cashier_shifts (status);
CREATE INDEX IF NOT EXISTS ix_cashier_shifts_store_cashier ON cashier_shifts (store_id, cashier_id, opened_at);
CREATE INDEX IF NOT EXISTS ix_cashier_shifts_store_id ON cashier_shifts (store_id);
CREATE INDEX IF NOT EXISTS ix_cashier_shifts_store_status ON cashier_shifts (store_id, status, opened_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_cashier_shifts_one_open_per_cashier ON cashier_shifts (store_id, cashier_id) WHERE status = 'open';
CREATE INDEX IF NOT EXISTS ix_consignment_agreements_effective_from ON consignment_agreements (effective_from);
CREATE INDEX IF NOT EXISTS ix_consignment_agreements_effective_until ON consignment_agreements (effective_until);
CREATE INDEX IF NOT EXISTS ix_consignment_agreements_status ON consignment_agreements (status);
CREATE INDEX IF NOT EXISTS ix_consignment_agreements_store_id ON consignment_agreements (store_id);
CREATE INDEX IF NOT EXISTS ix_consignment_agreements_store_supplier_status ON consignment_agreements (store_id, supplier_id, status);
CREATE INDEX IF NOT EXISTS ix_consignment_agreements_supplier_id ON consignment_agreements (supplier_id);
CREATE INDEX IF NOT EXISTS ix_consignment_receipts_agreement_id ON consignment_receipts (agreement_id);
CREATE INDEX IF NOT EXISTS ix_consignment_receipts_inventory_posting_status ON consignment_receipts (inventory_posting_status);
CREATE INDEX IF NOT EXISTS ix_consignment_receipts_received_at ON consignment_receipts (received_at);
CREATE INDEX IF NOT EXISTS ix_consignment_receipts_status ON consignment_receipts (status);
CREATE INDEX IF NOT EXISTS ix_consignment_receipts_store_id ON consignment_receipts (store_id);
CREATE INDEX IF NOT EXISTS ix_consignment_receipts_store_supplier_status ON consignment_receipts (store_id, supplier_id, status);
CREATE INDEX IF NOT EXISTS ix_consignment_receipts_supplier_id ON consignment_receipts (supplier_id);
CREATE INDEX IF NOT EXISTS ix_consignment_receipt_items_batch_reference ON consignment_receipt_items (batch_reference);
CREATE INDEX IF NOT EXISTS ix_consignment_receipt_items_expiration_date ON consignment_receipt_items (expiration_date);
CREATE INDEX IF NOT EXISTS ix_consignment_receipt_items_expiration_status ON consignment_receipt_items (expiration_status);
CREATE UNIQUE INDEX IF NOT EXISTS ix_consignment_receipt_items_inventory_batch_key ON consignment_receipt_items (inventory_batch_key);
CREATE INDEX IF NOT EXISTS ix_consignment_receipt_items_product_id ON consignment_receipt_items (product_id);
CREATE INDEX IF NOT EXISTS ix_consignment_receipt_items_receipt_id ON consignment_receipt_items (receipt_id);
CREATE INDEX IF NOT EXISTS ix_consignment_shipments_agreement_id ON consignment_shipments (agreement_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_consignment_shipments_batch_qr_code ON consignment_shipments (batch_qr_code);
CREATE INDEX IF NOT EXISTS ix_consignment_shipments_is_demo ON consignment_shipments (is_demo);
CREATE INDEX IF NOT EXISTS ix_consignment_shipments_received_receipt_id ON consignment_shipments (received_receipt_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_consignment_shipments_shipment_number ON consignment_shipments (shipment_number);
CREATE INDEX IF NOT EXISTS ix_consignment_shipments_status ON consignment_shipments (status);
CREATE INDEX IF NOT EXISTS ix_consignment_shipments_store_id ON consignment_shipments (store_id);
CREATE INDEX IF NOT EXISTS ix_consignment_shipments_store_status ON consignment_shipments (store_id, status);
CREATE INDEX IF NOT EXISTS ix_consignment_shipments_supplier_id ON consignment_shipments (supplier_id);
CREATE INDEX IF NOT EXISTS ix_consignment_shipments_supplier_status ON consignment_shipments (supplier_id, status);
CREATE INDEX IF NOT EXISTS ix_consignment_shipment_items_shipment_id ON consignment_shipment_items (shipment_id);
CREATE INDEX IF NOT EXISTS ix_consignment_shipment_revisions_shipment_id ON consignment_shipment_revisions (shipment_id);
CREATE INDEX IF NOT EXISTS ix_consignment_shipment_revisions_store_id ON consignment_shipment_revisions (store_id);
CREATE INDEX IF NOT EXISTS ix_shipment_revisions_shipment_created ON consignment_shipment_revisions (shipment_id, created_at);
CREATE INDEX IF NOT EXISTS ix_expenses_category ON expenses (category);
CREATE INDEX IF NOT EXISTS ix_expenses_expense_date ON expenses (expense_date);
CREATE INDEX IF NOT EXISTS ix_expenses_status ON expenses (status);
CREATE INDEX IF NOT EXISTS ix_expenses_store_date_status ON expenses (store_id, expense_date, status);
CREATE INDEX IF NOT EXISTS ix_expenses_store_id ON expenses (store_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_expenses_ocr_document_id ON expenses (ocr_document_id) WHERE ocr_document_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_expenses_store_idempotency_key ON expenses (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_financial_reports_parent_report_id ON financial_reports (parent_report_id);
CREATE INDEX IF NOT EXISTS ix_financial_reports_period_end ON financial_reports (period_end);
CREATE INDEX IF NOT EXISTS ix_financial_reports_period_start ON financial_reports (period_start);
CREATE INDEX IF NOT EXISTS ix_financial_reports_report_type ON financial_reports (report_type);
CREATE INDEX IF NOT EXISTS ix_financial_reports_status ON financial_reports (status);
CREATE INDEX IF NOT EXISTS ix_financial_reports_store_id ON financial_reports (store_id);
CREATE INDEX IF NOT EXISTS ix_financial_reports_store_period_status ON financial_reports (store_id, period_start, period_end, status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_financial_reports_one_approved_per_period ON financial_reports (store_id, report_type, period_start, period_end) WHERE status = 'approved';
CREATE UNIQUE INDEX IF NOT EXISTS uq_financial_reports_store_idempotency_key ON financial_reports (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_supplier_settlement_statements_financial_report_id ON supplier_settlement_statements (financial_report_id);
CREATE INDEX IF NOT EXISTS ix_supplier_settlement_statements_status ON supplier_settlement_statements (status);
CREATE INDEX IF NOT EXISTS ix_supplier_settlement_statements_store_id ON supplier_settlement_statements (store_id);
CREATE INDEX IF NOT EXISTS ix_supplier_settlement_statements_supplier_id ON supplier_settlement_statements (supplier_id);
CREATE INDEX IF NOT EXISTS ix_supplier_settlement_store_supplier_period ON supplier_settlement_statements (store_id, supplier_id, period_start, period_end);
CREATE INDEX IF NOT EXISTS ix_supplier_settlement_lines_sale_id ON supplier_settlement_lines (sale_id);
CREATE INDEX IF NOT EXISTS ix_supplier_settlement_lines_statement ON supplier_settlement_lines (statement_id);
CREATE INDEX IF NOT EXISTS ix_supplier_settlement_lines_store_id ON supplier_settlement_lines (store_id);
CREATE INDEX IF NOT EXISTS ix_financial_report_revisions_action ON financial_report_revisions (action);
CREATE INDEX IF NOT EXISTS ix_financial_report_revisions_created_at ON financial_report_revisions (created_at);
CREATE INDEX IF NOT EXISTS ix_financial_report_revisions_financial_report_id ON financial_report_revisions (financial_report_id);
CREATE INDEX IF NOT EXISTS ix_financial_report_revisions_report_created ON financial_report_revisions (financial_report_id, created_at);
CREATE INDEX IF NOT EXISTS ix_financial_report_revisions_store_id ON financial_report_revisions (store_id);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_batch_reference ON inventory_batches (batch_reference);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_consignment_receipt_id ON inventory_batches (consignment_receipt_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_inventory_batches_consignment_receipt_item_id ON inventory_batches (consignment_receipt_item_id);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_expiration_status ON inventory_batches (expiration_status);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_expiry_date ON inventory_batches (expiry_date);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_origin_classification ON inventory_batches (origin_classification);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_product_id ON inventory_batches (product_id);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_purchase_id ON inventory_batches (purchase_id);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_purchase_item_id ON inventory_batches (purchase_item_id);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_received_at ON inventory_batches (received_at);
CREATE UNIQUE INDEX IF NOT EXISTS ix_inventory_batches_source_batch_key ON inventory_batches (source_batch_key);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_source_type ON inventory_batches (source_type);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_status ON inventory_batches (status);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_store_expiry_status ON inventory_batches (store_id, expiry_date, status);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_store_id ON inventory_batches (store_id);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_store_product_fefo ON inventory_batches (store_id, product_id, status, expiry_date, received_at);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_store_product_remaining ON inventory_batches (store_id, product_id, remaining_quantity);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_store_supplier_status ON inventory_batches (store_id, supplier_id, status);
CREATE INDEX IF NOT EXISTS ix_inventory_batches_supplier_id ON inventory_batches (supplier_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_sale_consumptions_sale_id ON sale_consumptions (sale_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumptions_sale_transaction_date ON sale_consumptions (sale_transaction_date);
CREATE INDEX IF NOT EXISTS ix_sale_consumptions_status ON sale_consumptions (status);
CREATE INDEX IF NOT EXISTS ix_sale_consumptions_store_id ON sale_consumptions (store_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumptions_store_status_date ON sale_consumptions (store_id, status, sale_transaction_date);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_lines_consumption_id ON sale_consumption_lines (consumption_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_lines_ingredient_product_id ON sale_consumption_lines (ingredient_product_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_lines_menu_product_id ON sale_consumption_lines (menu_product_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_lines_recipe_id ON sale_consumption_lines (recipe_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_lines_sale_id ON sale_consumption_lines (sale_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_lines_sale_item_id ON sale_consumption_lines (sale_item_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_lines_status ON sale_consumption_lines (status);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_lines_store_id ON sale_consumption_lines (store_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_scl_item_ingredient ON sale_consumption_lines (sale_item_id, ingredient_product_id) WHERE ingredient_product_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_scl_item_unconfigured ON sale_consumption_lines (sale_item_id) WHERE ingredient_product_id IS NULL;
CREATE INDEX IF NOT EXISTS ix_sale_consumption_allocations_batch_id ON sale_consumption_allocations (batch_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_allocations_consumption_id ON sale_consumption_allocations (consumption_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_allocations_consumption_line_id ON sale_consumption_allocations (consumption_line_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_sale_consumption_allocations_movement_id ON sale_consumption_allocations (movement_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_allocations_sale_id ON sale_consumption_allocations (sale_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_allocations_store_id ON sale_consumption_allocations (store_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_reversals_allocation_id ON sale_consumption_reversals (allocation_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_reversals_batch_id ON sale_consumption_reversals (batch_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_reversals_consumption_id ON sale_consumption_reversals (consumption_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_reversals_operation_key ON sale_consumption_reversals (operation_key);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_reversals_product_id ON sale_consumption_reversals (product_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_reversals_sale_id ON sale_consumption_reversals (sale_id);
CREATE INDEX IF NOT EXISTS ix_sale_consumption_reversals_store_id ON sale_consumption_reversals (store_id);
CREATE INDEX IF NOT EXISTS ix_scr_store_sale_created ON sale_consumption_reversals (store_id, sale_id, created_at);
CREATE INDEX IF NOT EXISTS ix_kitchen_waste_records_allocation_status ON kitchen_waste_records (allocation_status);
CREATE INDEX IF NOT EXISTS ix_kitchen_waste_records_batch_id ON kitchen_waste_records (batch_id);
CREATE INDEX IF NOT EXISTS ix_kitchen_waste_records_ingredient_product_id ON kitchen_waste_records (ingredient_product_id);
CREATE INDEX IF NOT EXISTS ix_kitchen_waste_records_recorded_at ON kitchen_waste_records (recorded_at);
CREATE INDEX IF NOT EXISTS ix_kitchen_waste_records_store_id ON kitchen_waste_records (store_id);
CREATE INDEX IF NOT EXISTS ix_kitchen_waste_records_waste_category ON kitchen_waste_records (waste_category);
CREATE INDEX IF NOT EXISTS ix_kitchen_waste_store_recorded ON kitchen_waste_records (store_id, recorded_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_kitchen_waste_store_idempotency_key ON kitchen_waste_records (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_scs_store_date_status ON stock_count_sessions (store_id, count_date, status);
CREATE INDEX IF NOT EXISTS ix_stock_count_sessions_count_date ON stock_count_sessions (count_date);
CREATE INDEX IF NOT EXISTS ix_stock_count_sessions_status ON stock_count_sessions (status);
CREATE INDEX IF NOT EXISTS ix_stock_count_sessions_store_id ON stock_count_sessions (store_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_scs_store_idempotency_key ON stock_count_sessions (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_stock_count_items_batch_id ON stock_count_items (batch_id);
CREATE INDEX IF NOT EXISTS ix_stock_count_items_product_id ON stock_count_items (product_id);
CREATE INDEX IF NOT EXISTS ix_stock_count_items_session_id ON stock_count_items (session_id);
CREATE INDEX IF NOT EXISTS ix_stock_count_items_store_id ON stock_count_items (store_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_sci_session_batch ON stock_count_items (session_id, batch_id) WHERE batch_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_sci_session_product_nobatch ON stock_count_items (session_id, product_id) WHERE batch_id IS NULL;
CREATE INDEX IF NOT EXISTS ix_notifications_deduplication_key ON notifications (deduplication_key);
CREATE INDEX IF NOT EXISTS ix_notifications_is_read ON notifications (is_read);
CREATE INDEX IF NOT EXISTS ix_notifications_notification_type ON notifications (notification_type);
CREATE INDEX IF NOT EXISTS ix_notifications_recipient_read_created ON notifications (store_id, recipient_user_id, is_read, created_at);
CREATE INDEX IF NOT EXISTS ix_notifications_recipient_role ON notifications (recipient_role);
CREATE INDEX IF NOT EXISTS ix_notifications_recipient_user_id ON notifications (recipient_user_id);
CREATE INDEX IF NOT EXISTS ix_notifications_resolved_at ON notifications (resolved_at);
CREATE INDEX IF NOT EXISTS ix_notifications_severity ON notifications (severity);
CREATE INDEX IF NOT EXISTS ix_notifications_store_entity ON notifications (store_id, related_entity_type, related_entity_id);
CREATE INDEX IF NOT EXISTS ix_notifications_store_id ON notifications (store_id);
CREATE INDEX IF NOT EXISTS ix_notifications_store_type_resolved ON notifications (store_id, notification_type, resolved_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_notifications_store_recipient_active_dedup ON notifications (store_id, recipient_user_id, deduplication_key) WHERE resolved_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_ocr_documents_active_extraction_id ON ocr_documents (active_extraction_id);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_document_type ON ocr_documents (document_type);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_downstream_posting_status ON ocr_documents (downstream_posting_status);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_duplicate_status ON ocr_documents (duplicate_status);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_image_quality_status ON ocr_documents (image_quality_status);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_processing_status ON ocr_documents (processing_status);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_sha256_checksum ON ocr_documents (sha256_checksum);
CREATE UNIQUE INDEX IF NOT EXISTS ix_ocr_documents_storage_key ON ocr_documents (storage_key);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_store_checksum ON ocr_documents (store_id, sha256_checksum);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_store_duplicate ON ocr_documents (store_id, duplicate_status);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_store_id ON ocr_documents (store_id);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_store_status_created ON ocr_documents (store_id, processing_status, created_at);
CREATE INDEX IF NOT EXISTS ix_ocr_documents_uploaded_by ON ocr_documents (uploaded_by);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ocr_documents_store_upload_idempotency_key ON ocr_documents (store_id, upload_idempotency_key) WHERE upload_idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_ocr_extractions_document_id ON ocr_extractions (document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extractions_matched_supplier_id ON ocr_extractions (matched_supplier_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extractions_processing_status ON ocr_extractions (processing_status);
CREATE INDEX IF NOT EXISTS ix_ocr_extractions_store_doc_num ON ocr_extractions (store_id, extracted_document_number);
CREATE INDEX IF NOT EXISTS ix_ocr_extractions_store_id ON ocr_extractions (store_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extractions_store_tx_date ON ocr_extractions (store_id, extracted_transaction_date);
CREATE INDEX IF NOT EXISTS ix_ocr_extraction_fields_document_id ON ocr_extraction_fields (document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extraction_fields_extraction_id ON ocr_extraction_fields (extraction_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extraction_fields_store_id ON ocr_extraction_fields (store_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extraction_line_items_document_id ON ocr_extraction_line_items (document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extraction_line_items_extraction_id ON ocr_extraction_line_items (extraction_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extraction_line_items_matched_product_id ON ocr_extraction_line_items (matched_product_id);
CREATE INDEX IF NOT EXISTS ix_ocr_extraction_line_items_store_id ON ocr_extraction_line_items (store_id);
CREATE INDEX IF NOT EXISTS ix_ocr_revision_histories_action ON ocr_revision_histories (action);
CREATE INDEX IF NOT EXISTS ix_ocr_revision_histories_created_at ON ocr_revision_histories (created_at);
CREATE INDEX IF NOT EXISTS ix_ocr_revision_histories_document_id ON ocr_revision_histories (document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_revision_histories_extraction_id ON ocr_revision_histories (extraction_id);
CREATE INDEX IF NOT EXISTS ix_ocr_revision_histories_store_id ON ocr_revision_histories (store_id);
CREATE INDEX IF NOT EXISTS ix_ocr_revisions_document_created ON ocr_revision_histories (document_id, created_at);
CREATE INDEX IF NOT EXISTS ix_ocr_duplicate_matches_document_id ON ocr_duplicate_matches (document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_duplicate_matches_matched_document_id ON ocr_duplicate_matches (matched_document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_duplicate_matches_review_status ON ocr_duplicate_matches (review_status);
CREATE INDEX IF NOT EXISTS ix_ocr_duplicate_matches_store_doc ON ocr_duplicate_matches (store_id, document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_duplicate_matches_store_id ON ocr_duplicate_matches (store_id);
CREATE INDEX IF NOT EXISTS ix_ocr_field_corrections_created_at ON ocr_field_corrections (created_at);
CREATE INDEX IF NOT EXISTS ix_ocr_field_corrections_doc_created ON ocr_field_corrections (document_id, created_at);
CREATE INDEX IF NOT EXISTS ix_ocr_field_corrections_document_id ON ocr_field_corrections (document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_field_corrections_extraction_id ON ocr_field_corrections (extraction_id);
CREATE INDEX IF NOT EXISTS ix_ocr_field_corrections_line_item_id ON ocr_field_corrections (line_item_id);
CREATE INDEX IF NOT EXISTS ix_ocr_field_corrections_store_field ON ocr_field_corrections (store_id, field_name);
CREATE INDEX IF NOT EXISTS ix_ocr_field_corrections_store_id ON ocr_field_corrections (store_id);
CREATE INDEX IF NOT EXISTS ix_ocr_failure_records_created_at ON ocr_failure_records (created_at);
CREATE INDEX IF NOT EXISTS ix_ocr_failure_records_document_id ON ocr_failure_records (document_id);
CREATE INDEX IF NOT EXISTS ix_ocr_failure_records_extraction_id ON ocr_failure_records (extraction_id);
CREATE INDEX IF NOT EXISTS ix_ocr_failure_records_store_cat ON ocr_failure_records (store_id, failure_category);
CREATE INDEX IF NOT EXISTS ix_ocr_failure_records_store_created ON ocr_failure_records (store_id, created_at);
CREATE INDEX IF NOT EXISTS ix_ocr_failure_records_store_id ON ocr_failure_records (store_id);
CREATE INDEX IF NOT EXISTS ix_payments_active_attempt_id ON payments (active_attempt_id);
CREATE INDEX IF NOT EXISTS ix_payments_gateway_order_id ON payments (gateway_order_id);
CREATE INDEX IF NOT EXISTS ix_payments_gateway_transaction_id ON payments (gateway_transaction_id);
CREATE INDEX IF NOT EXISTS ix_payments_reconciliation_status ON payments (reconciliation_status);
CREATE UNIQUE INDEX IF NOT EXISTS ix_payments_sale_id ON payments (sale_id);
CREATE INDEX IF NOT EXISTS ix_payments_status ON payments (status);
CREATE INDEX IF NOT EXISTS ix_payments_store_id ON payments (store_id);
CREATE INDEX IF NOT EXISTS ix_payments_store_reconciliation ON payments (store_id, reconciliation_status);
CREATE INDEX IF NOT EXISTS ix_payments_store_status_created ON payments (store_id, status, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS ix_payment_attempts_gateway_order_id ON payment_attempts (gateway_order_id);
CREATE INDEX IF NOT EXISTS ix_payment_attempts_payment_config_id ON payment_attempts (payment_config_id);
CREATE INDEX IF NOT EXISTS ix_payment_attempts_payment_id ON payment_attempts (payment_id);
CREATE INDEX IF NOT EXISTS ix_payment_attempts_sale_id ON payment_attempts (sale_id);
CREATE INDEX IF NOT EXISTS ix_payment_attempts_status ON payment_attempts (status);
CREATE INDEX IF NOT EXISTS ix_payment_attempts_store_id ON payment_attempts (store_id);
CREATE INDEX IF NOT EXISTS ix_payment_attempts_store_status ON payment_attempts (store_id, status, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_payment_attempts_gateway_transaction_id ON payment_attempts (gateway_transaction_id) WHERE gateway_transaction_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_payment_attempts_one_active_per_payment ON payment_attempts (payment_id) WHERE status IN ('initiating', 'pending', 'reconciliation_required');
CREATE UNIQUE INDEX IF NOT EXISTS ix_payment_notification_events_event_dedup_key ON payment_notification_events (event_dedup_key);
CREATE INDEX IF NOT EXISTS ix_payment_notification_events_gateway_order_id ON payment_notification_events (gateway_order_id);
CREATE INDEX IF NOT EXISTS ix_payment_notification_events_gateway_transaction_id ON payment_notification_events (gateway_transaction_id);
CREATE INDEX IF NOT EXISTS ix_payment_notification_events_payment_attempt_id ON payment_notification_events (payment_attempt_id);
CREATE INDEX IF NOT EXISTS ix_payment_notification_events_payment_id ON payment_notification_events (payment_id);
CREATE INDEX IF NOT EXISTS ix_payment_notification_events_processing_status ON payment_notification_events (processing_status);
CREATE INDEX IF NOT EXISTS ix_payment_notification_events_received_at ON payment_notification_events (received_at);
CREATE INDEX IF NOT EXISTS ix_payment_notification_events_store_id ON payment_notification_events (store_id);
CREATE INDEX IF NOT EXISTS ix_payment_notification_events_verification_status ON payment_notification_events (verification_status);
CREATE INDEX IF NOT EXISTS ix_payment_notifications_order_received ON payment_notification_events (gateway_order_id, received_at);
CREATE INDEX IF NOT EXISTS ix_payment_status_histories_created_at ON payment_status_histories (created_at);
CREATE INDEX IF NOT EXISTS ix_payment_status_histories_payment_attempt_id ON payment_status_histories (payment_attempt_id);
CREATE INDEX IF NOT EXISTS ix_payment_status_histories_payment_created ON payment_status_histories (payment_id, created_at);
CREATE INDEX IF NOT EXISTS ix_payment_status_histories_payment_id ON payment_status_histories (payment_id);
CREATE INDEX IF NOT EXISTS ix_payment_status_histories_store_id ON payment_status_histories (store_id);
CREATE INDEX IF NOT EXISTS ix_store_payment_configs_merchant_account_id ON store_payment_configs (merchant_account_id);
CREATE INDEX IF NOT EXISTS ix_store_payment_configs_store_env ON store_payment_configs (store_id, environment);
CREATE INDEX IF NOT EXISTS ix_store_payment_configs_store_id ON store_payment_configs (store_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_store_payment_configs_active_slot ON store_payment_configs (store_id, provider, environment) WHERE is_active_version = true AND revoked_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_store_payment_configs_one_enabled_env ON store_payment_configs (store_id, provider) WHERE is_enabled = true AND is_active_version = true AND revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_shopping_lists_linked_purchase_id ON shopping_lists (linked_purchase_id);
CREATE INDEX IF NOT EXISTS ix_shopping_lists_status ON shopping_lists (status);
CREATE INDEX IF NOT EXISTS ix_shopping_lists_store_id ON shopping_lists (store_id);
CREATE INDEX IF NOT EXISTS ix_shopping_lists_store_status_created ON shopping_lists (store_id, status, created_at);
CREATE INDEX IF NOT EXISTS ix_shopping_list_items_list_status ON shopping_list_items (shopping_list_id, status);
CREATE INDEX IF NOT EXISTS ix_shopping_list_items_preferred_supplier_id ON shopping_list_items (preferred_supplier_id);
CREATE INDEX IF NOT EXISTS ix_shopping_list_items_product_id ON shopping_list_items (product_id);
CREATE INDEX IF NOT EXISTS ix_shopping_list_items_shopping_list_id ON shopping_list_items (shopping_list_id);
CREATE INDEX IF NOT EXISTS ix_shopping_list_items_status ON shopping_list_items (status);
CREATE INDEX IF NOT EXISTS ix_shopping_list_items_store_id ON shopping_list_items (store_id);
CREATE INDEX IF NOT EXISTS ix_price_change_alerts_product_id ON price_change_alerts (product_id);
CREATE INDEX IF NOT EXISTS ix_price_change_alerts_status ON price_change_alerts (status);
CREATE INDEX IF NOT EXISTS ix_price_change_alerts_store_id ON price_change_alerts (store_id);
CREATE INDEX IF NOT EXISTS ix_price_change_alerts_store_status ON price_change_alerts (store_id, status, created_at);
CREATE INDEX IF NOT EXISTS ix_price_change_alerts_supplier_id ON price_change_alerts (supplier_id);
CREATE INDEX IF NOT EXISTS ix_products_catalog_type ON products (catalog_type);
CREATE INDEX IF NOT EXISTS ix_products_category ON products (category);
CREATE INDEX IF NOT EXISTS ix_products_normalized_name ON products (normalized_name);
CREATE INDEX IF NOT EXISTS ix_products_preferred_supplier_id ON products (preferred_supplier_id);
CREATE INDEX IF NOT EXISTS ix_products_status ON products (status);
CREATE INDEX IF NOT EXISTS ix_products_store_id ON products (store_id);
CREATE INDEX IF NOT EXISTS ix_products_store_id_category ON products (store_id, category);
CREATE INDEX IF NOT EXISTS ix_products_store_id_normalized_name ON products (store_id, normalized_name);
CREATE INDEX IF NOT EXISTS ix_products_store_id_status ON products (store_id, status);
CREATE INDEX IF NOT EXISTS ix_product_aliases_is_active ON product_aliases (is_active);
CREATE INDEX IF NOT EXISTS ix_product_aliases_normalized_alias ON product_aliases (normalized_alias);
CREATE INDEX IF NOT EXISTS ix_product_aliases_product_id ON product_aliases (product_id);
CREATE INDEX IF NOT EXISTS ix_product_aliases_product_id_is_active ON product_aliases (product_id, is_active);
CREATE INDEX IF NOT EXISTS ix_purchases_inventory_posting_status ON purchases (inventory_posting_status);
CREATE INDEX IF NOT EXISTS ix_purchases_ocr_document_id ON purchases (ocr_document_id);
CREATE INDEX IF NOT EXISTS ix_purchases_status ON purchases (status);
CREATE INDEX IF NOT EXISTS ix_purchases_store_id ON purchases (store_id);
CREATE INDEX IF NOT EXISTS ix_purchases_store_status_created ON purchases (store_id, status, created_at);
CREATE INDEX IF NOT EXISTS ix_purchases_supplier_id ON purchases (supplier_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_purchases_store_active_ocr_doc ON purchases (store_id, ocr_document_id) WHERE ocr_document_id IS NOT NULL AND status != 'cancelled';
CREATE UNIQUE INDEX IF NOT EXISTS uq_purchases_store_idempotency_key ON purchases (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_purchase_items_inventory_batch_id ON purchase_items (inventory_batch_id);
CREATE INDEX IF NOT EXISTS ix_purchase_items_product_id ON purchase_items (product_id);
CREATE INDEX IF NOT EXISTS ix_purchase_items_purchase_id ON purchase_items (purchase_id);
CREATE INDEX IF NOT EXISTS ix_purchase_items_store_id ON purchase_items (store_id);
CREATE INDEX IF NOT EXISTS ix_purchase_items_store_product_mapping ON purchase_items (store_id, product_id, mapping_status);
CREATE INDEX IF NOT EXISTS ix_recipes_menu_product_id ON recipes (menu_product_id);
CREATE INDEX IF NOT EXISTS ix_recipes_status ON recipes (status);
CREATE INDEX IF NOT EXISTS ix_recipes_store_id ON recipes (store_id);
CREATE INDEX IF NOT EXISTS ix_recipes_store_menu_effective ON recipes (store_id, menu_product_id, effective_from);
CREATE UNIQUE INDEX IF NOT EXISTS uq_recipes_one_active_per_menu ON recipes (store_id, menu_product_id) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS ix_recipe_ingredients_ingredient_product_id ON recipe_ingredients (ingredient_product_id);
CREATE INDEX IF NOT EXISTS ix_recipe_ingredients_recipe_id ON recipe_ingredients (recipe_id);
CREATE INDEX IF NOT EXISTS ix_recipe_ingredients_store_id ON recipe_ingredients (store_id);
CREATE INDEX IF NOT EXISTS ix_refresh_tokens_expires_at ON refresh_tokens (expires_at);
CREATE INDEX IF NOT EXISTS ix_refresh_tokens_session_id ON refresh_tokens (session_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_refresh_tokens_token_hash ON refresh_tokens (token_hash);
CREATE INDEX IF NOT EXISTS ix_sales_cashier_id ON sales (cashier_id);
CREATE INDEX IF NOT EXISTS ix_sales_ingredient_deduction_status ON sales (ingredient_deduction_status);
CREATE INDEX IF NOT EXISTS ix_sales_refund_status ON sales (refund_status);
CREATE INDEX IF NOT EXISTS ix_sales_shift_id ON sales (shift_id);
CREATE INDEX IF NOT EXISTS ix_sales_status ON sales (status);
CREATE INDEX IF NOT EXISTS ix_sales_store_cashier_status ON sales (store_id, cashier_id, status);
CREATE INDEX IF NOT EXISTS ix_sales_store_id ON sales (store_id);
CREATE INDEX IF NOT EXISTS ix_sales_store_status_created ON sales (store_id, status, created_at);
CREATE INDEX IF NOT EXISTS ix_sales_store_transaction_date ON sales (store_id, transaction_date);
CREATE INDEX IF NOT EXISTS ix_sales_transaction_date ON sales (transaction_date);
CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_store_cart_idempotency_key ON sales (store_id, cart_idempotency_key) WHERE cart_idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_store_checkout_idempotency_key ON sales (store_id, checkout_idempotency_key) WHERE checkout_idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_transaction_number ON sales (transaction_number) WHERE transaction_number IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sale_items_product_id ON sale_items (product_id);
CREATE INDEX IF NOT EXISTS ix_sale_items_sale_id ON sale_items (sale_id);
CREATE INDEX IF NOT EXISTS ix_sale_items_sale_id_line_number ON sale_items (sale_id, line_number);
CREATE INDEX IF NOT EXISTS ix_stock_movements_actor_id ON stock_movements (actor_id);
CREATE INDEX IF NOT EXISTS ix_stock_movements_batch_id ON stock_movements (batch_id);
CREATE INDEX IF NOT EXISTS ix_stock_movements_created_at ON stock_movements (created_at);
CREATE INDEX IF NOT EXISTS ix_stock_movements_idempotency_key ON stock_movements (idempotency_key);
CREATE INDEX IF NOT EXISTS ix_stock_movements_movement_type ON stock_movements (movement_type);
CREATE INDEX IF NOT EXISTS ix_stock_movements_operation_key ON stock_movements (operation_key);
CREATE INDEX IF NOT EXISTS ix_stock_movements_product_id ON stock_movements (product_id);
CREATE INDEX IF NOT EXISTS ix_stock_movements_reference_id ON stock_movements (reference_id);
CREATE INDEX IF NOT EXISTS ix_stock_movements_reference_type ON stock_movements (reference_type);
CREATE INDEX IF NOT EXISTS ix_stock_movements_store_batch_created ON stock_movements (store_id, batch_id, created_at);
CREATE INDEX IF NOT EXISTS ix_stock_movements_store_id ON stock_movements (store_id);
CREATE INDEX IF NOT EXISTS ix_stock_movements_store_operation_key ON stock_movements (store_id, operation_key);
CREATE INDEX IF NOT EXISTS ix_stock_movements_store_product_created ON stock_movements (store_id, product_id, created_at);
CREATE INDEX IF NOT EXISTS ix_stock_movements_store_supplier_created ON stock_movements (store_id, supplier_id, created_at);
CREATE INDEX IF NOT EXISTS ix_stock_movements_store_type_created ON stock_movements (store_id, movement_type, created_at);
CREATE INDEX IF NOT EXISTS ix_stock_movements_supplier_id ON stock_movements (supplier_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_movements_store_idempotency_key ON stock_movements (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_stock_reservations_attempt_status ON stock_reservations (payment_attempt_id, status);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_batch_id ON stock_reservations (batch_id);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_batch_status ON stock_reservations (batch_id, status);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_payment_attempt_id ON stock_reservations (payment_attempt_id);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_product_id ON stock_reservations (product_id);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_sale_id ON stock_reservations (sale_id);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_sale_item_id ON stock_reservations (sale_item_id);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_status ON stock_reservations (status);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_store_id ON stock_reservations (store_id);
CREATE INDEX IF NOT EXISTS ix_stock_reservations_store_product_status ON stock_reservations (store_id, product_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS ix_stores_partner_token ON stores (partner_token);
CREATE INDEX IF NOT EXISTS ix_stores_status ON stores (status);
CREATE INDEX IF NOT EXISTS ix_suppliers_cooperation_status ON suppliers (cooperation_status);
CREATE INDEX IF NOT EXISTS ix_suppliers_normalized_name ON suppliers (normalized_name);
CREATE UNIQUE INDEX IF NOT EXISTS ix_suppliers_qr_code_id ON suppliers (qr_code_id);
CREATE INDEX IF NOT EXISTS ix_suppliers_qr_is_active ON suppliers (qr_is_active);
CREATE INDEX IF NOT EXISTS ix_suppliers_store_id ON suppliers (store_id);
CREATE INDEX IF NOT EXISTS ix_suppliers_store_id_status ON suppliers (store_id, cooperation_status);
CREATE INDEX IF NOT EXISTS ix_suppliers_user_id ON suppliers (user_id);
CREATE INDEX IF NOT EXISTS ix_suppliers_whatsapp_phone_e164 ON suppliers (whatsapp_phone_e164);
CREATE INDEX IF NOT EXISTS ix_suppliers_whatsapp_phone_verified ON suppliers (whatsapp_phone_verified);
CREATE UNIQUE INDEX IF NOT EXISTS uq_suppliers_store_user_id ON suppliers (store_id, user_id) WHERE user_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_suppliers_store_whatsapp_e164 ON suppliers (store_id, whatsapp_phone_e164) WHERE whatsapp_phone_e164 IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_supplier_qr_identities_is_active ON supplier_qr_identities (is_active);
CREATE UNIQUE INDEX IF NOT EXISTS ix_supplier_qr_identities_qr_code_id ON supplier_qr_identities (qr_code_id);
CREATE INDEX IF NOT EXISTS ix_supplier_qr_identities_store_id ON supplier_qr_identities (store_id);
CREATE INDEX IF NOT EXISTS ix_supplier_qr_identities_supplier_active ON supplier_qr_identities (supplier_id, is_active);
CREATE INDEX IF NOT EXISTS ix_supplier_qr_identities_supplier_id ON supplier_qr_identities (supplier_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_supplier_qr_identities_one_active_per_supplier ON supplier_qr_identities (supplier_id) WHERE is_active;
CREATE INDEX IF NOT EXISTS ix_supplier_activation_invitations_invited_email ON supplier_activation_invitations (invited_email);
CREATE INDEX IF NOT EXISTS ix_supplier_activation_invitations_status ON supplier_activation_invitations (status);
CREATE INDEX IF NOT EXISTS ix_supplier_activation_invitations_store_id ON supplier_activation_invitations (store_id);
CREATE INDEX IF NOT EXISTS ix_supplier_activation_invitations_store_status ON supplier_activation_invitations (store_id, status);
CREATE INDEX IF NOT EXISTS ix_supplier_activation_invitations_supplier_id ON supplier_activation_invitations (supplier_id);
CREATE INDEX IF NOT EXISTS ix_supplier_activation_invitations_supplier_status ON supplier_activation_invitations (supplier_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS ix_supplier_activation_invitations_token_hash ON supplier_activation_invitations (token_hash);
CREATE INDEX IF NOT EXISTS ix_supplier_products_product_id ON supplier_products (product_id);
CREATE INDEX IF NOT EXISTS ix_supplier_products_relationship_status ON supplier_products (relationship_status);
CREATE INDEX IF NOT EXISTS ix_supplier_products_store_id ON supplier_products (store_id);
CREATE INDEX IF NOT EXISTS ix_supplier_products_store_supplier_status ON supplier_products (store_id, supplier_id, relationship_status);
CREATE INDEX IF NOT EXISTS ix_supplier_products_supplier_id ON supplier_products (supplier_id);
CREATE INDEX IF NOT EXISTS ix_users_account_status ON users (account_status);
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email);
CREATE INDEX IF NOT EXISTS ix_users_is_active ON users (is_active);
CREATE INDEX IF NOT EXISTS ix_users_role ON users (role);
CREATE INDEX IF NOT EXISTS ix_users_store_id ON users (store_id);
CREATE INDEX IF NOT EXISTS ix_users_store_id_role_is_active ON users (store_id, role, is_active);
CREATE INDEX IF NOT EXISTS ix_user_auth_identities_provider_email ON user_auth_identities (provider, provider_email);
CREATE INDEX IF NOT EXISTS ix_user_auth_identities_user_id ON user_auth_identities (user_id);
CREATE INDEX IF NOT EXISTS ix_oauth_auth_challenges_challenge_type ON oauth_auth_challenges (challenge_type);
CREATE INDEX IF NOT EXISTS ix_oauth_auth_challenges_expires_at ON oauth_auth_challenges (expires_at);
CREATE UNIQUE INDEX IF NOT EXISTS ix_oauth_auth_challenges_token_hash ON oauth_auth_challenges (token_hash);
CREATE INDEX IF NOT EXISTS ix_oauth_auth_challenges_type_expires ON oauth_auth_challenges (challenge_type, expires_at);
CREATE INDEX IF NOT EXISTS ix_user_sessions_expires_at ON user_sessions (expires_at);
CREATE INDEX IF NOT EXISTS ix_user_sessions_revoked_at ON user_sessions (revoked_at);
CREATE INDEX IF NOT EXISTS ix_user_sessions_user_id ON user_sessions (user_id);
CREATE INDEX IF NOT EXISTS ix_user_sessions_user_id_revoked_at ON user_sessions (user_id, revoked_at);
CREATE INDEX IF NOT EXISTS ix_wa_sessions_sender_mode ON whatsapp_conversation_sessions (sender_phone_e164, channel_mode);
CREATE INDEX IF NOT EXISTS ix_whatsapp_conversation_sessions_sender_phone_e164 ON whatsapp_conversation_sessions (sender_phone_e164);
CREATE UNIQUE INDEX IF NOT EXISTS ix_whatsapp_conversation_sessions_session_key ON whatsapp_conversation_sessions (session_key);
CREATE INDEX IF NOT EXISTS ix_whatsapp_conversation_sessions_store_id ON whatsapp_conversation_sessions (store_id);
CREATE INDEX IF NOT EXISTS ix_whatsapp_conversation_sessions_supplier_id ON whatsapp_conversation_sessions (supplier_id);
CREATE INDEX IF NOT EXISTS ix_wa_messages_store_mode_created ON whatsapp_inbound_messages (store_id, channel_mode, created_at);
CREATE INDEX IF NOT EXISTS ix_whatsapp_inbound_messages_provider_message_id ON whatsapp_inbound_messages (provider_message_id);
CREATE INDEX IF NOT EXISTS ix_whatsapp_inbound_messages_sender_phone_e164 ON whatsapp_inbound_messages (sender_phone_e164);
CREATE INDEX IF NOT EXISTS ix_whatsapp_inbound_messages_store_id ON whatsapp_inbound_messages (store_id);
CREATE INDEX IF NOT EXISTS ix_whatsapp_inbound_messages_supplier_id ON whatsapp_inbound_messages (supplier_id);
CREATE INDEX IF NOT EXISTS ix_wa_user_links_phone_status ON whatsapp_user_links (phone_e164, status);
CREATE INDEX IF NOT EXISTS ix_whatsapp_user_links_status ON whatsapp_user_links (status);
CREATE INDEX IF NOT EXISTS ix_whatsapp_user_links_store_id ON whatsapp_user_links (store_id);
CREATE INDEX IF NOT EXISTS ix_whatsapp_user_links_user_id ON whatsapp_user_links (user_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_wa_user_links_store_active_user ON whatsapp_user_links (store_id, user_id) WHERE status IN ('pending_verification', 'verified');
CREATE UNIQUE INDEX IF NOT EXISTS uq_wa_user_links_store_verified_phone ON whatsapp_user_links (store_id, phone_e164) WHERE status = 'verified';
CREATE INDEX IF NOT EXISTS ix_whatsapp_message_templates_meta_approval_status ON whatsapp_message_templates (meta_approval_status);
CREATE INDEX IF NOT EXISTS ix_whatsapp_message_templates_purpose_code ON whatsapp_message_templates (purpose_code);
CREATE INDEX IF NOT EXISTS ix_whatsapp_message_templates_store_id ON whatsapp_message_templates (store_id);
CREATE INDEX IF NOT EXISTS ix_wa_usage_store_created_mode ON whatsapp_usage_records (store_id, created_at, channel_mode);
CREATE INDEX IF NOT EXISTS ix_whatsapp_usage_records_delivery_status ON whatsapp_usage_records (delivery_status);
CREATE INDEX IF NOT EXISTS ix_whatsapp_usage_records_store_id ON whatsapp_usage_records (store_id);
CREATE INDEX IF NOT EXISTS ix_whatsapp_usage_records_user_link_id ON whatsapp_usage_records (user_link_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_whatsapp_usage_records_wamid ON whatsapp_usage_records (wamid);
CREATE INDEX IF NOT EXISTS ix_whatsapp_store_quotas_store_id ON whatsapp_store_quotas (store_id);
CREATE INDEX IF NOT EXISTS ix_wa_receipt_intakes_store_created ON whatsapp_receipt_intakes (store_id, created_at);
CREATE INDEX IF NOT EXISTS ix_whatsapp_receipt_intakes_intake_status ON whatsapp_receipt_intakes (intake_status);
CREATE INDEX IF NOT EXISTS ix_whatsapp_receipt_intakes_ocr_document_id ON whatsapp_receipt_intakes (ocr_document_id);
CREATE INDEX IF NOT EXISTS ix_whatsapp_receipt_intakes_reply_wamid ON whatsapp_receipt_intakes (reply_wamid);
CREATE INDEX IF NOT EXISTS ix_whatsapp_receipt_intakes_sender_phone_e164 ON whatsapp_receipt_intakes (sender_phone_e164);
CREATE INDEX IF NOT EXISTS ix_whatsapp_receipt_intakes_store_id ON whatsapp_receipt_intakes (store_id);
CREATE INDEX IF NOT EXISTS ix_whatsapp_receipt_intakes_user_link_id ON whatsapp_receipt_intakes (user_link_id);
CREATE INDEX IF NOT EXISTS ix_whatsapp_receipt_intakes_wamid ON whatsapp_receipt_intakes (wamid);

-- =============================================================================
-- Foreign Key Constraints (idempotent)
-- =============================================================================

DO $$ BEGIN ALTER TABLE audit_logs ADD CONSTRAINT fk_audit_logs_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE audit_logs ADD CONSTRAINT fk_audit_logs_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE cashier_shifts ADD CONSTRAINT fk_cashier_shifts_cashier_id_users FOREIGN KEY(cashier_id) REFERENCES users (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE cashier_shifts ADD CONSTRAINT fk_cashier_shifts_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_agreements ADD CONSTRAINT fk_consignment_agreements_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_agreements ADD CONSTRAINT fk_consignment_agreements_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_agreements ADD CONSTRAINT fk_consignment_agreements_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_agreements ADD CONSTRAINT fk_consignment_agreements_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_agreements ADD CONSTRAINT fk_consignment_agreements_terminated_by_users FOREIGN KEY(terminated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_agreements ADD CONSTRAINT fk_consignment_agreements_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipts ADD CONSTRAINT fk_consignment_receipts_agreement_id_consignment_agreements FOREIGN KEY(agreement_id) REFERENCES consignment_agreements (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipts ADD CONSTRAINT fk_consignment_receipts_cancelled_by_users FOREIGN KEY(cancelled_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipts ADD CONSTRAINT fk_consignment_receipts_confirmed_by_users FOREIGN KEY(confirmed_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipts ADD CONSTRAINT fk_consignment_receipts_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipts ADD CONSTRAINT fk_consignment_receipts_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipts ADD CONSTRAINT fk_consignment_receipts_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipts ADD CONSTRAINT fk_consignment_receipts_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipt_items ADD CONSTRAINT fk_consignment_receipt_items_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_receipt_items ADD CONSTRAINT fk_consignment_receipt_items_receipt_id_consignment_receipts FOREIGN KEY(receipt_id) REFERENCES consignment_receipts (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipments ADD CONSTRAINT fk_consignment_shipments_accepted_by_user_id_users FOREIGN KEY(accepted_by_user_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipments ADD CONSTRAINT fk_consignment_shipments_agreement_id_consignment_agreements FOREIGN KEY(agreement_id) REFERENCES consignment_agreements (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipments ADD CONSTRAINT fk_consignment_shipments_received_receipt_id_consignmen_27da FOREIGN KEY(received_receipt_id) REFERENCES consignment_receipts (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipments ADD CONSTRAINT fk_consignment_shipments_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipments ADD CONSTRAINT fk_consignment_shipments_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipment_items ADD CONSTRAINT fk_consignment_shipment_items_consignment_receipt_item__5127 FOREIGN KEY(consignment_receipt_item_id) REFERENCES consignment_receipt_items (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipment_items ADD CONSTRAINT fk_consignment_shipment_items_declared_product_id_products FOREIGN KEY(declared_product_id) REFERENCES products (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipment_items ADD CONSTRAINT fk_consignment_shipment_items_received_product_id_products FOREIGN KEY(received_product_id) REFERENCES products (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipment_items ADD CONSTRAINT fk_consignment_shipment_items_shipment_id_consignment_shipments FOREIGN KEY(shipment_id) REFERENCES consignment_shipments (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipment_revisions ADD CONSTRAINT fk_consignment_shipment_revisions_actor_user_id_users FOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipment_revisions ADD CONSTRAINT fk_consignment_shipment_revisions_shipment_id_consignme_0d2f FOREIGN KEY(shipment_id) REFERENCES consignment_shipments (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE consignment_shipment_revisions ADD CONSTRAINT fk_consignment_shipment_revisions_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE expenses ADD CONSTRAINT fk_expenses_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE expenses ADD CONSTRAINT fk_expenses_ocr_document_id_ocr_documents FOREIGN KEY(ocr_document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE expenses ADD CONSTRAINT fk_expenses_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE expenses ADD CONSTRAINT fk_expenses_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE expenses ADD CONSTRAINT fk_expenses_voided_by_users FOREIGN KEY(voided_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE financial_reports ADD CONSTRAINT fk_financial_reports_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE financial_reports ADD CONSTRAINT fk_financial_reports_parent_report_id_financial_reports FOREIGN KEY(parent_report_id) REFERENCES financial_reports (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE financial_reports ADD CONSTRAINT fk_financial_reports_prepared_by_users FOREIGN KEY(prepared_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE financial_reports ADD CONSTRAINT fk_financial_reports_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_statements ADD CONSTRAINT fk_supplier_settlement_statements_financial_report_id_f_8fbd FOREIGN KEY(financial_report_id) REFERENCES financial_reports (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_statements ADD CONSTRAINT fk_supplier_settlement_statements_settled_by_users FOREIGN KEY(settled_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_statements ADD CONSTRAINT fk_supplier_settlement_statements_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_statements ADD CONSTRAINT fk_supplier_settlement_statements_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_lines ADD CONSTRAINT fk_supplier_settlement_lines_agreement_id_consignment_a_4db0 FOREIGN KEY(agreement_id) REFERENCES consignment_agreements (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_lines ADD CONSTRAINT fk_supplier_settlement_lines_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_lines ADD CONSTRAINT fk_supplier_settlement_lines_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_lines ADD CONSTRAINT fk_supplier_settlement_lines_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_lines ADD CONSTRAINT fk_supplier_settlement_lines_sale_item_id_sale_items FOREIGN KEY(sale_item_id) REFERENCES sale_items (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_lines ADD CONSTRAINT fk_supplier_settlement_lines_statement_id_supplier_sett_66dd FOREIGN KEY(statement_id) REFERENCES supplier_settlement_statements (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_lines ADD CONSTRAINT fk_supplier_settlement_lines_stock_movement_id_stock_movements FOREIGN KEY(stock_movement_id) REFERENCES stock_movements (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_settlement_lines ADD CONSTRAINT fk_supplier_settlement_lines_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE financial_report_revisions ADD CONSTRAINT fk_financial_report_revisions_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE financial_report_revisions ADD CONSTRAINT fk_financial_report_revisions_financial_report_id_finan_dec6 FOREIGN KEY(financial_report_id) REFERENCES financial_reports (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE financial_report_revisions ADD CONSTRAINT fk_financial_report_revisions_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_consignment_receipt_id_consignment_9bf8 FOREIGN KEY(consignment_receipt_id) REFERENCES consignment_receipts (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_consignment_receipt_item_id_consig_6afd FOREIGN KEY(consignment_receipt_item_id) REFERENCES consignment_receipt_items (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_purchase_id_purchases FOREIGN KEY(purchase_id) REFERENCES purchases (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_purchase_item_id_purchase_items FOREIGN KEY(purchase_item_id) REFERENCES purchase_items (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE inventory_batches ADD CONSTRAINT fk_inventory_batches_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumptions ADD CONSTRAINT fk_sale_consumptions_processed_by_users FOREIGN KEY(processed_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumptions ADD CONSTRAINT fk_sale_consumptions_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumptions ADD CONSTRAINT fk_sale_consumptions_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_lines ADD CONSTRAINT fk_sale_consumption_lines_consumption_id_sale_consumptions FOREIGN KEY(consumption_id) REFERENCES sale_consumptions (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_lines ADD CONSTRAINT fk_sale_consumption_lines_ingredient_product_id_products FOREIGN KEY(ingredient_product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_lines ADD CONSTRAINT fk_sale_consumption_lines_menu_product_id_products FOREIGN KEY(menu_product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_lines ADD CONSTRAINT fk_sale_consumption_lines_recipe_id_recipes FOREIGN KEY(recipe_id) REFERENCES recipes (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_lines ADD CONSTRAINT fk_sale_consumption_lines_resolved_by_users FOREIGN KEY(resolved_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_lines ADD CONSTRAINT fk_sale_consumption_lines_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_lines ADD CONSTRAINT fk_sale_consumption_lines_sale_item_id_sale_items FOREIGN KEY(sale_item_id) REFERENCES sale_items (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_lines ADD CONSTRAINT fk_sale_consumption_lines_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_allocations ADD CONSTRAINT fk_sale_consumption_allocations_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_allocations ADD CONSTRAINT fk_sale_consumption_allocations_consumption_id_sale_con_dfdd FOREIGN KEY(consumption_id) REFERENCES sale_consumptions (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_allocations ADD CONSTRAINT fk_sale_consumption_allocations_consumption_line_id_sal_f3b2 FOREIGN KEY(consumption_line_id) REFERENCES sale_consumption_lines (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_allocations ADD CONSTRAINT fk_sale_consumption_allocations_movement_id_stock_movements FOREIGN KEY(movement_id) REFERENCES stock_movements (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_allocations ADD CONSTRAINT fk_sale_consumption_allocations_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_allocations ADD CONSTRAINT fk_sale_consumption_allocations_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_allocation_id_sale_consum_b69a FOREIGN KEY(allocation_id) REFERENCES sale_consumption_allocations (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_compensating_movement_id__07ea FOREIGN KEY(compensating_movement_id) REFERENCES stock_movements (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_consumption_id_sale_consumptions FOREIGN KEY(consumption_id) REFERENCES sale_consumptions (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_original_movement_id_stoc_7cbd FOREIGN KEY(original_movement_id) REFERENCES stock_movements (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_consumption_reversals ADD CONSTRAINT fk_sale_consumption_reversals_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE kitchen_waste_records ADD CONSTRAINT fk_kitchen_waste_records_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE kitchen_waste_records ADD CONSTRAINT fk_kitchen_waste_records_ingredient_product_id_products FOREIGN KEY(ingredient_product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE kitchen_waste_records ADD CONSTRAINT fk_kitchen_waste_records_movement_id_stock_movements FOREIGN KEY(movement_id) REFERENCES stock_movements (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE kitchen_waste_records ADD CONSTRAINT fk_kitchen_waste_records_recorded_by_users FOREIGN KEY(recorded_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE kitchen_waste_records ADD CONSTRAINT fk_kitchen_waste_records_resolved_by_users FOREIGN KEY(resolved_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE kitchen_waste_records ADD CONSTRAINT fk_kitchen_waste_records_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_sessions ADD CONSTRAINT fk_stock_count_sessions_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_sessions ADD CONSTRAINT fk_stock_count_sessions_cancelled_by_users FOREIGN KEY(cancelled_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_sessions ADD CONSTRAINT fk_stock_count_sessions_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_sessions ADD CONSTRAINT fk_stock_count_sessions_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_items ADD CONSTRAINT fk_stock_count_items_adjustment_movement_id_stock_movements FOREIGN KEY(adjustment_movement_id) REFERENCES stock_movements (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_items ADD CONSTRAINT fk_stock_count_items_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_items ADD CONSTRAINT fk_stock_count_items_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_items ADD CONSTRAINT fk_stock_count_items_session_id_stock_count_sessions FOREIGN KEY(session_id) REFERENCES stock_count_sessions (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_count_items ADD CONSTRAINT fk_stock_count_items_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE notifications ADD CONSTRAINT fk_notifications_recipient_user_id_users FOREIGN KEY(recipient_user_id) REFERENCES users (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE notifications ADD CONSTRAINT fk_notifications_resolved_by_users FOREIGN KEY(resolved_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE notifications ADD CONSTRAINT fk_notifications_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_documents ADD CONSTRAINT fk_ocr_documents_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_documents ADD CONSTRAINT fk_ocr_documents_rejected_by_users FOREIGN KEY(rejected_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_documents ADD CONSTRAINT fk_ocr_documents_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_documents ADD CONSTRAINT fk_ocr_documents_uploaded_by_users FOREIGN KEY(uploaded_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_documents ADD CONSTRAINT fk_ocr_documents_verified_by_users FOREIGN KEY(verified_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extractions ADD CONSTRAINT fk_ocr_extractions_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extractions ADD CONSTRAINT fk_ocr_extractions_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extractions ADD CONSTRAINT fk_ocr_extractions_matched_supplier_id_suppliers FOREIGN KEY(matched_supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extractions ADD CONSTRAINT fk_ocr_extractions_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_fields ADD CONSTRAINT fk_ocr_extraction_fields_corrected_by_users FOREIGN KEY(corrected_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_fields ADD CONSTRAINT fk_ocr_extraction_fields_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_fields ADD CONSTRAINT fk_ocr_extraction_fields_extraction_id_ocr_extractions FOREIGN KEY(extraction_id) REFERENCES ocr_extractions (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_fields ADD CONSTRAINT fk_ocr_extraction_fields_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_line_items ADD CONSTRAINT fk_ocr_extraction_line_items_corrected_by_users FOREIGN KEY(corrected_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_line_items ADD CONSTRAINT fk_ocr_extraction_line_items_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_line_items ADD CONSTRAINT fk_ocr_extraction_line_items_extraction_id_ocr_extractions FOREIGN KEY(extraction_id) REFERENCES ocr_extractions (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_line_items ADD CONSTRAINT fk_ocr_extraction_line_items_matched_product_id_products FOREIGN KEY(matched_product_id) REFERENCES products (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_extraction_line_items ADD CONSTRAINT fk_ocr_extraction_line_items_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_revision_histories ADD CONSTRAINT fk_ocr_revision_histories_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_revision_histories ADD CONSTRAINT fk_ocr_revision_histories_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_revision_histories ADD CONSTRAINT fk_ocr_revision_histories_extraction_id_ocr_extractions FOREIGN KEY(extraction_id) REFERENCES ocr_extractions (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_revision_histories ADD CONSTRAINT fk_ocr_revision_histories_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_duplicate_matches ADD CONSTRAINT fk_ocr_duplicate_matches_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_duplicate_matches ADD CONSTRAINT fk_ocr_duplicate_matches_matched_document_id_ocr_documents FOREIGN KEY(matched_document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_duplicate_matches ADD CONSTRAINT fk_ocr_duplicate_matches_reviewed_by_users FOREIGN KEY(reviewed_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_duplicate_matches ADD CONSTRAINT fk_ocr_duplicate_matches_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_field_corrections ADD CONSTRAINT fk_ocr_field_corrections_corrected_by_users FOREIGN KEY(corrected_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_field_corrections ADD CONSTRAINT fk_ocr_field_corrections_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_field_corrections ADD CONSTRAINT fk_ocr_field_corrections_extraction_id_ocr_extractions FOREIGN KEY(extraction_id) REFERENCES ocr_extractions (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_field_corrections ADD CONSTRAINT fk_ocr_field_corrections_line_item_id_ocr_extraction_line_items FOREIGN KEY(line_item_id) REFERENCES ocr_extraction_line_items (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_field_corrections ADD CONSTRAINT fk_ocr_field_corrections_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_failure_records ADD CONSTRAINT fk_ocr_failure_records_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_failure_records ADD CONSTRAINT fk_ocr_failure_records_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_failure_records ADD CONSTRAINT fk_ocr_failure_records_extraction_id_ocr_extractions FOREIGN KEY(extraction_id) REFERENCES ocr_extractions (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE ocr_failure_records ADD CONSTRAINT fk_ocr_failure_records_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payments ADD CONSTRAINT fk_payments_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payments ADD CONSTRAINT fk_payments_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payments ADD CONSTRAINT fk_payments_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_attempts ADD CONSTRAINT fk_payment_attempts_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_attempts ADD CONSTRAINT fk_payment_attempts_payment_config_id_store_payment_configs FOREIGN KEY(payment_config_id) REFERENCES store_payment_configs (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_attempts ADD CONSTRAINT fk_payment_attempts_payment_id_payments FOREIGN KEY(payment_id) REFERENCES payments (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_attempts ADD CONSTRAINT fk_payment_attempts_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_attempts ADD CONSTRAINT fk_payment_attempts_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_notification_events ADD CONSTRAINT fk_payment_notification_events_payment_attempt_id_payme_6535 FOREIGN KEY(payment_attempt_id) REFERENCES payment_attempts (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_notification_events ADD CONSTRAINT fk_payment_notification_events_payment_id_payments FOREIGN KEY(payment_id) REFERENCES payments (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_notification_events ADD CONSTRAINT fk_payment_notification_events_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_status_histories ADD CONSTRAINT fk_payment_status_histories_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_status_histories ADD CONSTRAINT fk_payment_status_histories_payment_attempt_id_payment_attempts FOREIGN KEY(payment_attempt_id) REFERENCES payment_attempts (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_status_histories ADD CONSTRAINT fk_payment_status_histories_payment_id_payments FOREIGN KEY(payment_id) REFERENCES payments (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE payment_status_histories ADD CONSTRAINT fk_payment_status_histories_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE store_payment_configs ADD CONSTRAINT fk_store_payment_configs_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE store_payment_configs ADD CONSTRAINT fk_store_payment_configs_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_lists ADD CONSTRAINT fk_shopping_lists_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_lists ADD CONSTRAINT fk_shopping_lists_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_lists ADD CONSTRAINT fk_shopping_lists_linked_purchase_id_purchases FOREIGN KEY(linked_purchase_id) REFERENCES purchases (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_lists ADD CONSTRAINT fk_shopping_lists_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_lists ADD CONSTRAINT fk_shopping_lists_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_list_items ADD CONSTRAINT fk_shopping_list_items_linked_purchase_id_purchases FOREIGN KEY(linked_purchase_id) REFERENCES purchases (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_list_items ADD CONSTRAINT fk_shopping_list_items_linked_purchase_item_id_purchase_items FOREIGN KEY(linked_purchase_item_id) REFERENCES purchase_items (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_list_items ADD CONSTRAINT fk_shopping_list_items_preferred_supplier_id_suppliers FOREIGN KEY(preferred_supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_list_items ADD CONSTRAINT fk_shopping_list_items_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_list_items ADD CONSTRAINT fk_shopping_list_items_shopping_list_id_shopping_lists FOREIGN KEY(shopping_list_id) REFERENCES shopping_lists (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE shopping_list_items ADD CONSTRAINT fk_shopping_list_items_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE price_change_alerts ADD CONSTRAINT fk_price_change_alerts_acknowledged_by_users FOREIGN KEY(acknowledged_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE price_change_alerts ADD CONSTRAINT fk_price_change_alerts_baseline_purchase_item_id_purchase_items FOREIGN KEY(baseline_purchase_item_id) REFERENCES purchase_items (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE price_change_alerts ADD CONSTRAINT fk_price_change_alerts_latest_purchase_item_id_purchase_items FOREIGN KEY(latest_purchase_item_id) REFERENCES purchase_items (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE price_change_alerts ADD CONSTRAINT fk_price_change_alerts_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE price_change_alerts ADD CONSTRAINT fk_price_change_alerts_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE price_change_alerts ADD CONSTRAINT fk_price_change_alerts_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE products ADD CONSTRAINT fk_products_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE products ADD CONSTRAINT fk_products_preferred_supplier_id_suppliers FOREIGN KEY(preferred_supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE products ADD CONSTRAINT fk_products_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE products ADD CONSTRAINT fk_products_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE product_aliases ADD CONSTRAINT fk_product_aliases_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE product_aliases ADD CONSTRAINT fk_product_aliases_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchases ADD CONSTRAINT fk_purchases_cancelled_by_users FOREIGN KEY(cancelled_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchases ADD CONSTRAINT fk_purchases_confirmed_by_users FOREIGN KEY(confirmed_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchases ADD CONSTRAINT fk_purchases_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchases ADD CONSTRAINT fk_purchases_ocr_document_id_ocr_documents FOREIGN KEY(ocr_document_id) REFERENCES ocr_documents (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchases ADD CONSTRAINT fk_purchases_ocr_extraction_id_ocr_extractions FOREIGN KEY(ocr_extraction_id) REFERENCES ocr_extractions (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchases ADD CONSTRAINT fk_purchases_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchases ADD CONSTRAINT fk_purchases_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchase_items ADD CONSTRAINT fk_purchase_items_inventory_batch_id_inventory_batches FOREIGN KEY(inventory_batch_id) REFERENCES inventory_batches (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchase_items ADD CONSTRAINT fk_purchase_items_ocr_line_item_id_ocr_extraction_line_items FOREIGN KEY(ocr_line_item_id) REFERENCES ocr_extraction_line_items (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchase_items ADD CONSTRAINT fk_purchase_items_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchase_items ADD CONSTRAINT fk_purchase_items_purchase_id_purchases FOREIGN KEY(purchase_id) REFERENCES purchases (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE purchase_items ADD CONSTRAINT fk_purchase_items_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE recipes ADD CONSTRAINT fk_recipes_activated_by_users FOREIGN KEY(activated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE recipes ADD CONSTRAINT fk_recipes_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE recipes ADD CONSTRAINT fk_recipes_menu_product_id_products FOREIGN KEY(menu_product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE recipes ADD CONSTRAINT fk_recipes_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE recipes ADD CONSTRAINT fk_recipes_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE recipe_ingredients ADD CONSTRAINT fk_recipe_ingredients_ingredient_product_id_products FOREIGN KEY(ingredient_product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE recipe_ingredients ADD CONSTRAINT fk_recipe_ingredients_recipe_id_recipes FOREIGN KEY(recipe_id) REFERENCES recipes (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE recipe_ingredients ADD CONSTRAINT fk_recipe_ingredients_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE refresh_tokens ADD CONSTRAINT fk_refresh_tokens_replaced_by_id_refresh_tokens FOREIGN KEY(replaced_by_id) REFERENCES refresh_tokens (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE refresh_tokens ADD CONSTRAINT fk_refresh_tokens_session_id_user_sessions FOREIGN KEY(session_id) REFERENCES user_sessions (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sales ADD CONSTRAINT fk_sales_cancelled_by_users FOREIGN KEY(cancelled_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sales ADD CONSTRAINT fk_sales_cashier_id_users FOREIGN KEY(cashier_id) REFERENCES users (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sales ADD CONSTRAINT fk_sales_confirmed_by_users FOREIGN KEY(confirmed_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sales ADD CONSTRAINT fk_sales_shift_id_cashier_shifts FOREIGN KEY(shift_id) REFERENCES cashier_shifts (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sales ADD CONSTRAINT fk_sales_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_items ADD CONSTRAINT fk_sale_items_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE sale_items ADD CONSTRAINT fk_sale_items_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_movements ADD CONSTRAINT fk_stock_movements_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_movements ADD CONSTRAINT fk_stock_movements_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_movements ADD CONSTRAINT fk_stock_movements_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_movements ADD CONSTRAINT fk_stock_movements_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_movements ADD CONSTRAINT fk_stock_movements_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_reservations ADD CONSTRAINT fk_stock_reservations_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_reservations ADD CONSTRAINT fk_stock_reservations_payment_attempt_id_payment_attempts FOREIGN KEY(payment_attempt_id) REFERENCES payment_attempts (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_reservations ADD CONSTRAINT fk_stock_reservations_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_reservations ADD CONSTRAINT fk_stock_reservations_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_reservations ADD CONSTRAINT fk_stock_reservations_sale_item_id_sale_items FOREIGN KEY(sale_item_id) REFERENCES sale_items (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE stock_reservations ADD CONSTRAINT fk_stock_reservations_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE suppliers ADD CONSTRAINT fk_suppliers_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE suppliers ADD CONSTRAINT fk_suppliers_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE suppliers ADD CONSTRAINT fk_suppliers_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE suppliers ADD CONSTRAINT fk_suppliers_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE suppliers ADD CONSTRAINT fk_suppliers_whatsapp_verified_by_users FOREIGN KEY(whatsapp_verified_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_qr_identities ADD CONSTRAINT fk_supplier_qr_identities_issued_by_users FOREIGN KEY(issued_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_qr_identities ADD CONSTRAINT fk_supplier_qr_identities_revoked_by_users FOREIGN KEY(revoked_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_qr_identities ADD CONSTRAINT fk_supplier_qr_identities_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_qr_identities ADD CONSTRAINT fk_supplier_qr_identities_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_activation_invitations ADD CONSTRAINT fk_supplier_activation_invitations_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_activation_invitations ADD CONSTRAINT fk_supplier_activation_invitations_revoked_by_users FOREIGN KEY(revoked_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_activation_invitations ADD CONSTRAINT fk_supplier_activation_invitations_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_activation_invitations ADD CONSTRAINT fk_supplier_activation_invitations_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_activation_invitations ADD CONSTRAINT fk_supplier_activation_invitations_used_by_user_id_users FOREIGN KEY(used_by_user_id) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_products ADD CONSTRAINT fk_supplier_products_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_products ADD CONSTRAINT fk_supplier_products_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_products ADD CONSTRAINT fk_supplier_products_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE supplier_products ADD CONSTRAINT fk_supplier_products_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE users ADD CONSTRAINT fk_users_pending_supplier_id FOREIGN KEY(pending_supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE users ADD CONSTRAINT fk_users_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE user_auth_identities ADD CONSTRAINT fk_user_auth_identities_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE user_sessions ADD CONSTRAINT fk_user_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_conversation_sessions ADD CONSTRAINT fk_whatsapp_conversation_sessions_last_shipment_id_cons_2229 FOREIGN KEY(last_shipment_id) REFERENCES consignment_shipments (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_conversation_sessions ADD CONSTRAINT fk_whatsapp_conversation_sessions_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_conversation_sessions ADD CONSTRAINT fk_whatsapp_conversation_sessions_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_inbound_messages ADD CONSTRAINT fk_whatsapp_inbound_messages_shipment_id_consignment_shipments FOREIGN KEY(shipment_id) REFERENCES consignment_shipments (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_inbound_messages ADD CONSTRAINT fk_whatsapp_inbound_messages_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_inbound_messages ADD CONSTRAINT fk_whatsapp_inbound_messages_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_user_links ADD CONSTRAINT fk_whatsapp_user_links_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_user_links ADD CONSTRAINT fk_whatsapp_user_links_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_user_links ADD CONSTRAINT fk_whatsapp_user_links_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_message_templates ADD CONSTRAINT fk_whatsapp_message_templates_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_message_templates ADD CONSTRAINT fk_whatsapp_message_templates_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_usage_records ADD CONSTRAINT fk_whatsapp_usage_records_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_usage_records ADD CONSTRAINT fk_whatsapp_usage_records_user_link_id_whatsapp_user_links FOREIGN KEY(user_link_id) REFERENCES whatsapp_user_links (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_store_quotas ADD CONSTRAINT fk_whatsapp_store_quotas_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_store_quotas ADD CONSTRAINT fk_whatsapp_store_quotas_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_receipt_intakes ADD CONSTRAINT fk_whatsapp_receipt_intakes_ocr_document_id_ocr_documents FOREIGN KEY(ocr_document_id) REFERENCES ocr_documents (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_receipt_intakes ADD CONSTRAINT fk_whatsapp_receipt_intakes_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN ALTER TABLE whatsapp_receipt_intakes ADD CONSTRAINT fk_whatsapp_receipt_intakes_user_link_id_whatsapp_user_links FOREIGN KEY(user_link_id) REFERENCES whatsapp_user_links (id) ON DELETE SET NULL; EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Stamp Alembic revision so future `alembic upgrade head` stays in sync
CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
DELETE FROM alembic_version;
INSERT INTO alembic_version (version_num) VALUES ('20261212_0022');

COMMIT;
