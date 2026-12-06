BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 20261204_0001

CREATE TABLE stores (
    name VARCHAR(255) NOT NULL, 
    status VARCHAR(32) DEFAULT 'active' NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_stores PRIMARY KEY (id), 
    CONSTRAINT ck_stores_valid_status CHECK (status IN ('active', 'inactive'))
);

CREATE INDEX ix_stores_status ON stores (status);

CREATE TABLE users (
    store_id UUID, 
    email VARCHAR(320) NOT NULL, 
    full_name VARCHAR(255) NOT NULL, 
    password_hash VARCHAR(512) NOT NULL, 
    role VARCHAR(32) NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    password_changed_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_users PRIMARY KEY (id), 
    CONSTRAINT ck_users_valid_role CHECK (role IN ('store_owner', 'cashier', 'store_admin', 'supplier', 'system_admin')), 
    CONSTRAINT ck_users_role_store_scope CHECK ((role IN ('store_owner', 'cashier', 'store_admin') AND store_id IS NOT NULL) OR (role = 'system_admin' AND store_id IS NULL) OR (role = 'supplier')), 
    CONSTRAINT fk_users_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE INDEX ix_users_is_active ON users (is_active);

CREATE INDEX ix_users_role ON users (role);

CREATE INDEX ix_users_store_id ON users (store_id);

CREATE INDEX ix_users_store_id_role_is_active ON users (store_id, role, is_active);

CREATE TABLE user_sessions (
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
    CONSTRAINT pk_user_sessions PRIMARY KEY (id), 
    CONSTRAINT fk_user_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_user_sessions_expires_at ON user_sessions (expires_at);

CREATE INDEX ix_user_sessions_revoked_at ON user_sessions (revoked_at);

CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);

CREATE INDEX ix_user_sessions_user_id_revoked_at ON user_sessions (user_id, revoked_at);

CREATE TABLE refresh_tokens (
    session_id UUID NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    consumed_at TIMESTAMP WITH TIME ZONE, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    replaced_by_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    CONSTRAINT pk_refresh_tokens PRIMARY KEY (id), 
    CONSTRAINT fk_refresh_tokens_replaced_by_id_refresh_tokens FOREIGN KEY(replaced_by_id) REFERENCES refresh_tokens (id) ON DELETE SET NULL, 
    CONSTRAINT fk_refresh_tokens_session_id_user_sessions FOREIGN KEY(session_id) REFERENCES user_sessions (id) ON DELETE CASCADE
);

CREATE INDEX ix_refresh_tokens_expires_at ON refresh_tokens (expires_at);

CREATE INDEX ix_refresh_tokens_session_id ON refresh_tokens (session_id);

CREATE UNIQUE INDEX ix_refresh_tokens_token_hash ON refresh_tokens (token_hash);

INSERT INTO alembic_version (version_num) VALUES ('20261204_0001') RETURNING alembic_version.version_num;

-- Running upgrade 20261204_0001 -> 20261204_0002

CREATE TABLE products (
    store_id UUID NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    normalized_name VARCHAR(200) NOT NULL, 
    category VARCHAR(100) NOT NULL, 
    unit VARCHAR(50) NOT NULL, 
    sale_price NUMERIC(12, 2) NOT NULL, 
    status VARCHAR(20) DEFAULT 'active' NOT NULL, 
    shelf_life_days INTEGER, 
    created_by UUID, 
    updated_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_products PRIMARY KEY (id), 
    CONSTRAINT ck_products_valid_status CHECK (status IN ('active', 'inactive')), 
    CONSTRAINT ck_products_non_negative_sale_price CHECK (sale_price >= 0), 
    CONSTRAINT ck_products_positive_shelf_life_days CHECK (shelf_life_days IS NULL OR shelf_life_days > 0), 
    CONSTRAINT fk_products_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_products_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_products_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_products_store_id_normalized_name UNIQUE (store_id, normalized_name)
);

CREATE INDEX ix_products_category ON products (category);

CREATE INDEX ix_products_normalized_name ON products (normalized_name);

CREATE INDEX ix_products_status ON products (status);

CREATE INDEX ix_products_store_id ON products (store_id);

CREATE INDEX ix_products_store_id_category ON products (store_id, category);

CREATE INDEX ix_products_store_id_normalized_name ON products (store_id, normalized_name);

CREATE INDEX ix_products_store_id_status ON products (store_id, status);

CREATE TABLE product_aliases (
    product_id UUID NOT NULL, 
    alias VARCHAR(200) NOT NULL, 
    normalized_alias VARCHAR(200) NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    created_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_product_aliases PRIMARY KEY (id), 
    CONSTRAINT fk_product_aliases_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_product_aliases_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_product_aliases_product_id_normalized_alias UNIQUE (product_id, normalized_alias)
);

CREATE INDEX ix_product_aliases_is_active ON product_aliases (is_active);

CREATE INDEX ix_product_aliases_normalized_alias ON product_aliases (normalized_alias);

CREATE INDEX ix_product_aliases_product_id ON product_aliases (product_id);

CREATE INDEX ix_product_aliases_product_id_is_active ON product_aliases (product_id, is_active);

CREATE TABLE audit_logs (
    store_id UUID, 
    actor_id UUID, 
    action VARCHAR(64) NOT NULL, 
    entity_type VARCHAR(64) NOT NULL, 
    entity_id UUID NOT NULL, 
    metadata_json JSON, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    CONSTRAINT pk_audit_logs PRIMARY KEY (id), 
    CONSTRAINT fk_audit_logs_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_audit_logs_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT
);

CREATE INDEX ix_audit_logs_action ON audit_logs (action);

CREATE INDEX ix_audit_logs_actor_id ON audit_logs (actor_id);

CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);

CREATE INDEX ix_audit_logs_entity_id ON audit_logs (entity_id);

CREATE INDEX ix_audit_logs_entity_type ON audit_logs (entity_type);

CREATE INDEX ix_audit_logs_store_id ON audit_logs (store_id);

CREATE INDEX ix_audit_logs_store_created_at ON audit_logs (store_id, created_at);

CREATE INDEX ix_audit_logs_store_entity ON audit_logs (store_id, entity_type, entity_id);

UPDATE alembic_version SET version_num='20261204_0002' WHERE alembic_version.version_num = '20261204_0001';

-- Running upgrade 20261204_0002 -> 20261204_0003

CREATE TABLE suppliers (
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
    updated_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_suppliers PRIMARY KEY (id), 
    CONSTRAINT ck_suppliers_valid_cooperation_status CHECK (cooperation_status IN ('active', 'suspended', 'inactive')), 
    CONSTRAINT fk_suppliers_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_suppliers_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_suppliers_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_suppliers_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_suppliers_store_id_supplier_code UNIQUE (store_id, supplier_code)
);

CREATE INDEX ix_suppliers_cooperation_status ON suppliers (cooperation_status);

CREATE INDEX ix_suppliers_normalized_name ON suppliers (normalized_name);

CREATE UNIQUE INDEX ix_suppliers_qr_code_id ON suppliers (qr_code_id);

CREATE INDEX ix_suppliers_qr_is_active ON suppliers (qr_is_active);

CREATE INDEX ix_suppliers_store_id ON suppliers (store_id);

CREATE INDEX ix_suppliers_store_id_status ON suppliers (store_id, cooperation_status);

CREATE UNIQUE INDEX ix_suppliers_user_id ON suppliers (user_id);

CREATE TABLE supplier_qr_identities (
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
    CONSTRAINT pk_supplier_qr_identities PRIMARY KEY (id), 
    CONSTRAINT fk_supplier_qr_identities_issued_by_users FOREIGN KEY(issued_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_supplier_qr_identities_revoked_by_users FOREIGN KEY(revoked_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_supplier_qr_identities_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_qr_identities_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT
);

CREATE INDEX ix_supplier_qr_identities_is_active ON supplier_qr_identities (is_active);

CREATE UNIQUE INDEX ix_supplier_qr_identities_qr_code_id ON supplier_qr_identities (qr_code_id);

CREATE INDEX ix_supplier_qr_identities_store_id ON supplier_qr_identities (store_id);

CREATE INDEX ix_supplier_qr_identities_supplier_active ON supplier_qr_identities (supplier_id, is_active);

CREATE INDEX ix_supplier_qr_identities_supplier_id ON supplier_qr_identities (supplier_id);

CREATE TABLE supplier_products (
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
    CONSTRAINT fk_supplier_products_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_supplier_products_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_products_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_products_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_supplier_products_supplier_id_product_id UNIQUE (supplier_id, product_id)
);

CREATE INDEX ix_supplier_products_product_id ON supplier_products (product_id);

CREATE INDEX ix_supplier_products_relationship_status ON supplier_products (relationship_status);

CREATE INDEX ix_supplier_products_store_id ON supplier_products (store_id);

CREATE INDEX ix_supplier_products_store_supplier_status ON supplier_products (store_id, supplier_id, relationship_status);

CREATE INDEX ix_supplier_products_supplier_id ON supplier_products (supplier_id);

CREATE TABLE consignment_agreements (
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
    CONSTRAINT fk_consignment_agreements_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_consignment_agreements_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_consignment_agreements_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_consignment_agreements_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_consignment_agreements_terminated_by_users FOREIGN KEY(terminated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_consignment_agreements_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_consignment_agreements_store_id_agreement_number UNIQUE (store_id, agreement_number)
);

CREATE INDEX ix_consignment_agreements_effective_from ON consignment_agreements (effective_from);

CREATE INDEX ix_consignment_agreements_effective_until ON consignment_agreements (effective_until);

CREATE INDEX ix_consignment_agreements_status ON consignment_agreements (status);

CREATE INDEX ix_consignment_agreements_store_id ON consignment_agreements (store_id);

CREATE INDEX ix_consignment_agreements_store_supplier_status ON consignment_agreements (store_id, supplier_id, status);

CREATE INDEX ix_consignment_agreements_supplier_id ON consignment_agreements (supplier_id);

CREATE TABLE consignment_receipts (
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
    CONSTRAINT fk_consignment_receipts_agreement_id_consignment_agreements FOREIGN KEY(agreement_id) REFERENCES consignment_agreements (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_consignment_receipts_cancelled_by_users FOREIGN KEY(cancelled_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_consignment_receipts_confirmed_by_users FOREIGN KEY(confirmed_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_consignment_receipts_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_consignment_receipts_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_consignment_receipts_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_consignment_receipts_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_consignment_receipts_store_id_receipt_number UNIQUE (store_id, receipt_number)
);

CREATE INDEX ix_consignment_receipts_agreement_id ON consignment_receipts (agreement_id);

CREATE INDEX ix_consignment_receipts_inventory_posting_status ON consignment_receipts (inventory_posting_status);

CREATE INDEX ix_consignment_receipts_received_at ON consignment_receipts (received_at);

CREATE INDEX ix_consignment_receipts_status ON consignment_receipts (status);

CREATE INDEX ix_consignment_receipts_store_id ON consignment_receipts (store_id);

CREATE INDEX ix_consignment_receipts_store_supplier_status ON consignment_receipts (store_id, supplier_id, status);

CREATE INDEX ix_consignment_receipts_supplier_id ON consignment_receipts (supplier_id);

CREATE TABLE consignment_receipt_items (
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
    CONSTRAINT fk_consignment_receipt_items_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_consignment_receipt_items_receipt_id_consignment_receipts FOREIGN KEY(receipt_id) REFERENCES consignment_receipts (id) ON DELETE CASCADE, 
    CONSTRAINT uq_receipt_items_receipt_id_line_number UNIQUE (receipt_id, line_number)
);

CREATE INDEX ix_consignment_receipt_items_batch_reference ON consignment_receipt_items (batch_reference);

CREATE INDEX ix_consignment_receipt_items_expiration_date ON consignment_receipt_items (expiration_date);

CREATE INDEX ix_consignment_receipt_items_expiration_status ON consignment_receipt_items (expiration_status);

CREATE UNIQUE INDEX ix_consignment_receipt_items_inventory_batch_key ON consignment_receipt_items (inventory_batch_key);

CREATE INDEX ix_consignment_receipt_items_product_id ON consignment_receipt_items (product_id);

CREATE INDEX ix_consignment_receipt_items_receipt_id ON consignment_receipt_items (receipt_id);

UPDATE alembic_version SET version_num='20261204_0003' WHERE alembic_version.version_num = '20261204_0002';

-- Running upgrade 20261204_0003 -> 20261204_0004

CREATE UNIQUE INDEX uq_supplier_qr_identities_one_active_per_supplier ON supplier_qr_identities (supplier_id) WHERE is_active;

UPDATE alembic_version SET version_num='20261204_0004' WHERE alembic_version.version_num = '20261204_0003';

-- Running upgrade 20261204_0004 -> 20261205_0005

ALTER TABLE stores ADD COLUMN timezone VARCHAR(64) DEFAULT 'Asia/Jakarta' NOT NULL;

ALTER TABLE stores ADD COLUMN expiry_warning_days INTEGER DEFAULT '3' NOT NULL;

ALTER TABLE stores ADD CONSTRAINT ck_stores_ck_stores_valid_expiry_warning_days CHECK (expiry_warning_days >= 1 AND expiry_warning_days <= 365);

CREATE TABLE inventory_batches (
    store_id UUID NOT NULL, 
    product_id UUID NOT NULL, 
    supplier_id UUID, 
    consignment_receipt_id UUID, 
    consignment_receipt_item_id UUID, 
    batch_code VARCHAR(64) NOT NULL, 
    source_batch_key VARCHAR(128), 
    source_type VARCHAR(32) DEFAULT 'consignment' NOT NULL, 
    batch_reference VARCHAR(100), 
    product_name_snapshot VARCHAR(200) NOT NULL, 
    unit_snapshot VARCHAR(50) NOT NULL, 
    received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    initial_quantity INTEGER NOT NULL, 
    remaining_quantity INTEGER NOT NULL, 
    expiry_date DATE, 
    expiration_status VARCHAR(32) NOT NULL, 
    requires_expiry_inspection BOOLEAN DEFAULT false NOT NULL, 
    status VARCHAR(32) DEFAULT 'active' NOT NULL, 
    notes VARCHAR(500), 
    created_by UUID, 
    updated_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_inventory_batches PRIMARY KEY (id), 
    CONSTRAINT ck_inventory_batches_valid_source_type CHECK (source_type IN ('consignment', 'store_owned')), 
    CONSTRAINT ck_inventory_batches_consignment_requires_supplier CHECK (source_type != 'consignment' OR supplier_id IS NOT NULL), 
    CONSTRAINT ck_inventory_batches_positive_initial_quantity CHECK (initial_quantity > 0), 
    CONSTRAINT ck_inventory_batches_non_negative_remaining_quantity CHECK (remaining_quantity >= 0), 
    CONSTRAINT ck_inventory_batches_valid_expiration_status CHECK (expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')), 
    CONSTRAINT ck_inventory_batches_expiry_date_matches_status CHECK ((expiration_status = 'known' AND expiry_date IS NOT NULL) OR (expiration_status IN ('unknown_needs_inspection', 'not_applicable') AND expiry_date IS NULL)), 
    CONSTRAINT ck_inventory_batches_valid_batch_status CHECK (status IN ('active', 'depleted', 'expired', 'quarantined', 'pending_inspection')), 
    CONSTRAINT fk_inventory_batches_consignment_receipt_id_consignment_9bf8 FOREIGN KEY(consignment_receipt_id) REFERENCES consignment_receipts (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_inventory_batches_consignment_receipt_item_id_consig_6afd FOREIGN KEY(consignment_receipt_item_id) REFERENCES consignment_receipt_items (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_inventory_batches_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_inventory_batches_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_inventory_batches_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_inventory_batches_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_inventory_batches_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_inventory_batches_store_id_batch_code UNIQUE (store_id, batch_code)
);

CREATE INDEX ix_inventory_batches_batch_reference ON inventory_batches (batch_reference);

CREATE INDEX ix_inventory_batches_consignment_receipt_id ON inventory_batches (consignment_receipt_id);

CREATE UNIQUE INDEX ix_inventory_batches_consignment_receipt_item_id ON inventory_batches (consignment_receipt_item_id);

CREATE INDEX ix_inventory_batches_expiration_status ON inventory_batches (expiration_status);

CREATE INDEX ix_inventory_batches_expiry_date ON inventory_batches (expiry_date);

CREATE INDEX ix_inventory_batches_product_id ON inventory_batches (product_id);

CREATE INDEX ix_inventory_batches_received_at ON inventory_batches (received_at);

CREATE UNIQUE INDEX ix_inventory_batches_source_batch_key ON inventory_batches (source_batch_key);

CREATE INDEX ix_inventory_batches_source_type ON inventory_batches (source_type);

CREATE INDEX ix_inventory_batches_status ON inventory_batches (status);

CREATE INDEX ix_inventory_batches_store_id ON inventory_batches (store_id);

CREATE INDEX ix_inventory_batches_supplier_id ON inventory_batches (supplier_id);

CREATE INDEX ix_inventory_batches_store_expiry_status ON inventory_batches (store_id, expiry_date, status);

CREATE INDEX ix_inventory_batches_store_product_fefo ON inventory_batches (store_id, product_id, status, expiry_date, received_at);

CREATE INDEX ix_inventory_batches_store_supplier_status ON inventory_batches (store_id, supplier_id, status);

CREATE TABLE stock_movements (
    store_id UUID NOT NULL, 
    batch_id UUID NOT NULL, 
    product_id UUID NOT NULL, 
    supplier_id UUID, 
    movement_type VARCHAR(32) NOT NULL, 
    quantity_change INTEGER NOT NULL, 
    quantity_before INTEGER NOT NULL, 
    quantity_after INTEGER NOT NULL, 
    reference_type VARCHAR(64) NOT NULL, 
    reference_id VARCHAR(128), 
    reason VARCHAR(128), 
    description VARCHAR(500), 
    actor_id UUID, 
    operation_key VARCHAR(128), 
    idempotency_key VARCHAR(128), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_stock_movements PRIMARY KEY (id), 
    CONSTRAINT ck_stock_movements_valid_movement_type CHECK (movement_type IN ('stock_in', 'stock_out', 'sale_deduction', 'damaged', 'supplier_return', 'customer_return', 'expired', 'physical_correction')), 
    CONSTRAINT ck_stock_movements_non_zero_change CHECK (quantity_change != 0), 
    CONSTRAINT ck_stock_movements_non_negative_before CHECK (quantity_before >= 0), 
    CONSTRAINT ck_stock_movements_non_negative_after CHECK (quantity_after >= 0), 
    CONSTRAINT ck_stock_movements_consistent_balance CHECK (quantity_after = quantity_before + quantity_change), 
    CONSTRAINT fk_stock_movements_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_stock_movements_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_stock_movements_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_stock_movements_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_stock_movements_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT
);

CREATE INDEX ix_stock_movements_actor_id ON stock_movements (actor_id);

CREATE INDEX ix_stock_movements_batch_id ON stock_movements (batch_id);

CREATE INDEX ix_stock_movements_created_at ON stock_movements (created_at);

CREATE INDEX ix_stock_movements_idempotency_key ON stock_movements (idempotency_key);

CREATE INDEX ix_stock_movements_movement_type ON stock_movements (movement_type);

CREATE INDEX ix_stock_movements_operation_key ON stock_movements (operation_key);

CREATE INDEX ix_stock_movements_product_id ON stock_movements (product_id);

CREATE INDEX ix_stock_movements_reference_id ON stock_movements (reference_id);

CREATE INDEX ix_stock_movements_reference_type ON stock_movements (reference_type);

CREATE INDEX ix_stock_movements_store_id ON stock_movements (store_id);

CREATE INDEX ix_stock_movements_supplier_id ON stock_movements (supplier_id);

CREATE INDEX ix_stock_movements_store_batch_created ON stock_movements (store_id, batch_id, created_at);

CREATE INDEX ix_stock_movements_store_operation_key ON stock_movements (store_id, operation_key);

CREATE INDEX ix_stock_movements_store_product_created ON stock_movements (store_id, product_id, created_at);

CREATE INDEX ix_stock_movements_store_supplier_created ON stock_movements (store_id, supplier_id, created_at);

CREATE UNIQUE INDEX uq_stock_movements_store_idempotency_key ON stock_movements (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

UPDATE alembic_version SET version_num='20261205_0005' WHERE alembic_version.version_num = '20261204_0004';

-- Running upgrade 20261205_0005 -> 20261205_0006

CREATE TABLE sales (
    store_id UUID NOT NULL, 
    cashier_id UUID NOT NULL, 
    transaction_number VARCHAR(64), 
    status VARCHAR(32) DEFAULT 'draft' NOT NULL, 
    input_source VARCHAR(16) DEFAULT 'manual' NOT NULL, 
    transaction_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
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
    stock_deducted_at TIMESTAMP WITH TIME ZONE, 
    paid_at TIMESTAMP WITH TIME ZONE, 
    payment_reference VARCHAR(128), 
    payment_method VARCHAR(32), 
    notes VARCHAR(500), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_sales PRIMARY KEY (id), 
    CONSTRAINT ck_sales_valid_status CHECK (status IN ('draft', 'awaiting_confirmation', 'awaiting_payment', 'paid', 'failed', 'expired', 'cancelled')), 
    CONSTRAINT ck_sales_valid_input_source CHECK (input_source IN ('manual', 'voice', 'mixed')), 
    CONSTRAINT ck_sales_valid_stock_deduction_status CHECK (stock_deduction_status IN ('not_deducted', 'deducted')), 
    CONSTRAINT ck_sales_non_negative_subtotal CHECK (subtotal >= 0), 
    CONSTRAINT ck_sales_non_negative_grand_total CHECK (grand_total >= 0), 
    CONSTRAINT ck_sales_transaction_number_matches_lifecycle CHECK ((status IN ('draft', 'awaiting_confirmation') AND transaction_number IS NULL) OR (status IN ('awaiting_payment', 'paid', 'failed', 'expired') AND transaction_number IS NOT NULL) OR (status = 'cancelled')), 
    CONSTRAINT ck_sales_paid_requires_paid_at CHECK (status != 'paid' OR paid_at IS NOT NULL), 
    CONSTRAINT ck_sales_stock_deduction_requires_paid CHECK (stock_deduction_status != 'deducted' OR status = 'paid'), 
    CONSTRAINT fk_sales_cancelled_by_users FOREIGN KEY(cancelled_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_sales_cashier_id_users FOREIGN KEY(cashier_id) REFERENCES users (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_sales_confirmed_by_users FOREIGN KEY(confirmed_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_sales_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT
);

CREATE INDEX ix_sales_cashier_id ON sales (cashier_id);

CREATE INDEX ix_sales_status ON sales (status);

CREATE INDEX ix_sales_store_id ON sales (store_id);

CREATE INDEX ix_sales_transaction_date ON sales (transaction_date);

CREATE INDEX ix_sales_store_status_created ON sales (store_id, status, created_at);

CREATE INDEX ix_sales_store_cashier_status ON sales (store_id, cashier_id, status);

CREATE INDEX ix_sales_store_transaction_date ON sales (store_id, transaction_date);

CREATE UNIQUE INDEX uq_sales_transaction_number ON sales (transaction_number) WHERE transaction_number IS NOT NULL;

CREATE UNIQUE INDEX uq_sales_store_cart_idempotency_key ON sales (store_id, cart_idempotency_key) WHERE cart_idempotency_key IS NOT NULL;

CREATE UNIQUE INDEX uq_sales_store_checkout_idempotency_key ON sales (store_id, checkout_idempotency_key) WHERE checkout_idempotency_key IS NOT NULL;

CREATE TABLE sale_items (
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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_sale_items PRIMARY KEY (id), 
    CONSTRAINT ck_sale_items_positive_line_number CHECK (line_number >= 1), 
    CONSTRAINT ck_sale_items_positive_quantity CHECK (quantity > 0), 
    CONSTRAINT ck_sale_items_non_negative_unit_price CHECK (unit_price_snapshot >= 0), 
    CONSTRAINT ck_sale_items_non_negative_subtotal CHECK (subtotal >= 0), 
    CONSTRAINT ck_sale_items_valid_item_source CHECK (item_source IN ('manual', 'voice')), 
    CONSTRAINT fk_sale_items_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_sale_items_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE CASCADE, 
    CONSTRAINT uq_sale_items_sale_id_line_number UNIQUE (sale_id, line_number), 
    CONSTRAINT uq_sale_items_sale_id_product_id UNIQUE (sale_id, product_id)
);

CREATE INDEX ix_sale_items_product_id ON sale_items (product_id);

CREATE INDEX ix_sale_items_sale_id ON sale_items (sale_id);

CREATE INDEX ix_sale_items_sale_id_line_number ON sale_items (sale_id, line_number);

UPDATE alembic_version SET version_num='20261205_0006' WHERE alembic_version.version_num = '20261205_0005';

-- Running upgrade 20261205_0006 -> 20261205_0007

CREATE TABLE payments (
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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_payments PRIMARY KEY (id), 
    CONSTRAINT ck_payments_valid_status CHECK (status IN ('pending', 'reconciliation_required', 'paid', 'failed', 'expired', 'cancelled')), 
    CONSTRAINT ck_payments_valid_reconciliation_status CHECK (reconciliation_status IN ('none', 'reconciliation_required', 'reconciled', 'manual_stock_reconciliation_required')), 
    CONSTRAINT ck_payments_positive_amount CHECK (amount > 0), 
    CONSTRAINT ck_payments_paid_requires_paid_at CHECK (status != 'paid' OR paid_at IS NOT NULL), 
    CONSTRAINT fk_payments_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_payments_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_payments_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT
);

CREATE INDEX ix_payments_active_attempt_id ON payments (active_attempt_id);

CREATE INDEX ix_payments_gateway_order_id ON payments (gateway_order_id);

CREATE INDEX ix_payments_gateway_transaction_id ON payments (gateway_transaction_id);

CREATE INDEX ix_payments_reconciliation_status ON payments (reconciliation_status);

CREATE UNIQUE INDEX ix_payments_sale_id ON payments (sale_id);

CREATE INDEX ix_payments_status ON payments (status);

CREATE INDEX ix_payments_store_id ON payments (store_id);

CREATE INDEX ix_payments_store_status_created ON payments (store_id, status, created_at);

CREATE INDEX ix_payments_store_reconciliation ON payments (store_id, reconciliation_status);

CREATE TABLE payment_attempts (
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
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_payment_attempts PRIMARY KEY (id), 
    CONSTRAINT ck_payment_attempts_positive_attempt_number CHECK (attempt_number >= 1), 
    CONSTRAINT ck_payment_attempts_positive_amount CHECK (amount > 0), 
    CONSTRAINT ck_payment_attempts_valid_status CHECK (status IN ('initiating', 'pending', 'reconciliation_required', 'paid', 'failed', 'expired', 'cancelled')), 
    CONSTRAINT fk_payment_attempts_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_payment_attempts_payment_id_payments FOREIGN KEY(payment_id) REFERENCES payments (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_payment_attempts_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_payment_attempts_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_payment_attempts_payment_id_attempt_number UNIQUE (payment_id, attempt_number), 
    CONSTRAINT uq_payment_attempts_store_id_idempotency_key UNIQUE (store_id, idempotency_key)
);

CREATE UNIQUE INDEX ix_payment_attempts_gateway_order_id ON payment_attempts (gateway_order_id);

CREATE INDEX ix_payment_attempts_payment_id ON payment_attempts (payment_id);

CREATE INDEX ix_payment_attempts_sale_id ON payment_attempts (sale_id);

CREATE INDEX ix_payment_attempts_status ON payment_attempts (status);

CREATE INDEX ix_payment_attempts_store_id ON payment_attempts (store_id);

CREATE INDEX ix_payment_attempts_store_status ON payment_attempts (store_id, status, created_at);

CREATE UNIQUE INDEX uq_payment_attempts_gateway_transaction_id ON payment_attempts (gateway_transaction_id) WHERE gateway_transaction_id IS NOT NULL;

CREATE UNIQUE INDEX uq_payment_attempts_one_active_per_payment ON payment_attempts (payment_id) WHERE status IN ('initiating', 'pending', 'reconciliation_required');

CREATE TABLE payment_notification_events (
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
    received_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    processed_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    CONSTRAINT pk_payment_notification_events PRIMARY KEY (id), 
    CONSTRAINT ck_payment_notification_events_valid_verification_status CHECK (verification_status IN ('verified', 'rejected_invalid_signature', 'rejected_mismatch')), 
    CONSTRAINT ck_payment_notification_events_valid_processing_status CHECK (processing_status IN ('received', 'processed', 'ignored_duplicate', 'ignored_out_of_order', 'failed')), 
    CONSTRAINT fk_payment_notification_events_payment_attempt_id_payme_6535 FOREIGN KEY(payment_attempt_id) REFERENCES payment_attempts (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_payment_notification_events_payment_id_payments FOREIGN KEY(payment_id) REFERENCES payments (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_payment_notification_events_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX ix_payment_notification_events_event_dedup_key ON payment_notification_events (event_dedup_key);

CREATE INDEX ix_payment_notification_events_gateway_order_id ON payment_notification_events (gateway_order_id);

CREATE INDEX ix_payment_notification_events_gateway_transaction_id ON payment_notification_events (gateway_transaction_id);

CREATE INDEX ix_payment_notification_events_payment_attempt_id ON payment_notification_events (payment_attempt_id);

CREATE INDEX ix_payment_notification_events_payment_id ON payment_notification_events (payment_id);

CREATE INDEX ix_payment_notification_events_processing_status ON payment_notification_events (processing_status);

CREATE INDEX ix_payment_notification_events_received_at ON payment_notification_events (received_at);

CREATE INDEX ix_payment_notification_events_store_id ON payment_notification_events (store_id);

CREATE INDEX ix_payment_notification_events_verification_status ON payment_notification_events (verification_status);

CREATE INDEX ix_payment_notifications_order_received ON payment_notification_events (gateway_order_id, received_at);

CREATE TABLE payment_status_histories (
    store_id UUID NOT NULL, 
    payment_id UUID NOT NULL, 
    payment_attempt_id UUID NOT NULL, 
    previous_status VARCHAR(32), 
    new_status VARCHAR(32) NOT NULL, 
    gateway_transaction_status VARCHAR(32), 
    source VARCHAR(32) NOT NULL, 
    reason VARCHAR(500), 
    actor_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    id UUID NOT NULL, 
    CONSTRAINT pk_payment_status_histories PRIMARY KEY (id), 
    CONSTRAINT fk_payment_status_histories_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_payment_status_histories_payment_attempt_id_payment_attempts FOREIGN KEY(payment_attempt_id) REFERENCES payment_attempts (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_payment_status_histories_payment_id_payments FOREIGN KEY(payment_id) REFERENCES payments (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_payment_status_histories_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT
);

CREATE INDEX ix_payment_status_histories_created_at ON payment_status_histories (created_at);

CREATE INDEX ix_payment_status_histories_payment_attempt_id ON payment_status_histories (payment_attempt_id);

CREATE INDEX ix_payment_status_histories_payment_id ON payment_status_histories (payment_id);

CREATE INDEX ix_payment_status_histories_store_id ON payment_status_histories (store_id);

CREATE INDEX ix_payment_status_histories_payment_created ON payment_status_histories (payment_id, created_at);

CREATE TABLE stock_reservations (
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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_stock_reservations PRIMARY KEY (id), 
    CONSTRAINT ck_stock_reservations_positive_reserved_quantity CHECK (reserved_quantity > 0), 
    CONSTRAINT ck_stock_reservations_valid_status CHECK (status IN ('active', 'consumed', 'released')), 
    CONSTRAINT fk_stock_reservations_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_stock_reservations_payment_attempt_id_payment_attempts FOREIGN KEY(payment_attempt_id) REFERENCES payment_attempts (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_stock_reservations_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_stock_reservations_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_stock_reservations_sale_item_id_sale_items FOREIGN KEY(sale_item_id) REFERENCES sale_items (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_stock_reservations_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_stock_reservations_attempt_item_batch UNIQUE (payment_attempt_id, sale_item_id, batch_id)
);

CREATE INDEX ix_stock_reservations_batch_id ON stock_reservations (batch_id);

CREATE INDEX ix_stock_reservations_payment_attempt_id ON stock_reservations (payment_attempt_id);

CREATE INDEX ix_stock_reservations_product_id ON stock_reservations (product_id);

CREATE INDEX ix_stock_reservations_sale_id ON stock_reservations (sale_id);

CREATE INDEX ix_stock_reservations_sale_item_id ON stock_reservations (sale_item_id);

CREATE INDEX ix_stock_reservations_status ON stock_reservations (status);

CREATE INDEX ix_stock_reservations_store_id ON stock_reservations (store_id);

CREATE INDEX ix_stock_reservations_store_product_status ON stock_reservations (store_id, product_id, status);

CREATE INDEX ix_stock_reservations_batch_status ON stock_reservations (batch_id, status);

CREATE INDEX ix_stock_reservations_attempt_status ON stock_reservations (payment_attempt_id, status);

UPDATE alembic_version SET version_num='20261205_0007' WHERE alembic_version.version_num = '20261205_0006';

-- Running upgrade 20261205_0007 -> 20261205_0008

CREATE TABLE ocr_documents (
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
    notes VARCHAR(500), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_ocr_documents PRIMARY KEY (id), 
    CONSTRAINT ck_ocr_documents_positive_file_size CHECK (file_size_bytes > 0), 
    CONSTRAINT ck_ocr_documents_valid_document_type CHECK (document_type IN ('purchase_receipt', 'supplier_document', 'consignment_handover', 'expense_receipt', 'unknown')), 
    CONSTRAINT ck_ocr_documents_valid_processing_status CHECK (processing_status IN ('uploaded', 'validating', 'processing', 'extracted', 'needs_review', 'approved', 'rejected', 'failed')), 
    CONSTRAINT ck_ocr_documents_valid_image_quality_status CHECK (image_quality_status IN ('not_evaluated', 'acceptable', 'warning', 'unreadable')), 
    CONSTRAINT ck_ocr_documents_valid_duplicate_status CHECK (duplicate_status IN ('not_checked', 'none', 'suspected', 'confirmed_duplicate', 'confirmed_distinct')), 
    CONSTRAINT ck_ocr_documents_valid_downstream_posting_status CHECK (downstream_posting_status IN ('not_posted', 'pending_downstream_action', 'posted_to_inventory', 'posted_to_consignment', 'ready_for_expense_phase11', 'posting_failed')), 
    CONSTRAINT ck_ocr_documents_approved_requires_approved_at CHECK (processing_status != 'approved' OR approved_at IS NOT NULL), 
    CONSTRAINT ck_ocr_documents_rejected_requires_rejected_at CHECK (processing_status != 'rejected' OR rejected_at IS NOT NULL), 
    CONSTRAINT ck_ocr_documents_downstream_posting_requires_approval CHECK (downstream_posting_status IN ('not_posted', 'pending_downstream_action') OR processing_status = 'approved'), 
    CONSTRAINT fk_ocr_documents_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_documents_rejected_by_users FOREIGN KEY(rejected_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_documents_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_ocr_documents_uploaded_by_users FOREIGN KEY(uploaded_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_documents_verified_by_users FOREIGN KEY(verified_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_ocr_documents_active_extraction_id ON ocr_documents (active_extraction_id);

CREATE INDEX ix_ocr_documents_document_type ON ocr_documents (document_type);

CREATE INDEX ix_ocr_documents_downstream_posting_status ON ocr_documents (downstream_posting_status);

CREATE INDEX ix_ocr_documents_duplicate_status ON ocr_documents (duplicate_status);

CREATE INDEX ix_ocr_documents_image_quality_status ON ocr_documents (image_quality_status);

CREATE INDEX ix_ocr_documents_processing_status ON ocr_documents (processing_status);

CREATE INDEX ix_ocr_documents_sha256_checksum ON ocr_documents (sha256_checksum);

CREATE UNIQUE INDEX ix_ocr_documents_storage_key ON ocr_documents (storage_key);

CREATE INDEX ix_ocr_documents_store_id ON ocr_documents (store_id);

CREATE INDEX ix_ocr_documents_uploaded_by ON ocr_documents (uploaded_by);

CREATE INDEX ix_ocr_documents_store_status_created ON ocr_documents (store_id, processing_status, created_at);

CREATE INDEX ix_ocr_documents_store_checksum ON ocr_documents (store_id, sha256_checksum);

CREATE INDEX ix_ocr_documents_store_duplicate ON ocr_documents (store_id, duplicate_status);

CREATE UNIQUE INDEX uq_ocr_documents_store_upload_idempotency_key ON ocr_documents (store_id, upload_idempotency_key) WHERE upload_idempotency_key IS NOT NULL;

CREATE TABLE ocr_extractions (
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
    arithmetic_valid BOOLEAN, 
    arithmetic_warnings_json JSON, 
    overall_ocr_confidence NUMERIC(5, 4), 
    error_code VARCHAR(64), 
    error_message VARCHAR(500), 
    processing_duration_ms INTEGER, 
    created_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_ocr_extractions PRIMARY KEY (id), 
    CONSTRAINT ck_ocr_extractions_positive_attempt_number CHECK (attempt_number >= 1), 
    CONSTRAINT ck_ocr_extractions_valid_processing_status CHECK (processing_status IN ('processing', 'completed', 'partial', 'failed')), 
    CONSTRAINT ck_ocr_extractions_valid_supplier_match_status CHECK (supplier_match_status IN ('matched', 'ambiguous', 'not_found', 'not_applicable')), 
    CONSTRAINT fk_ocr_extractions_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_extractions_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_ocr_extractions_matched_supplier_id_suppliers FOREIGN KEY(matched_supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_extractions_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_ocr_extractions_document_id_attempt_number UNIQUE (document_id, attempt_number)
);

CREATE INDEX ix_ocr_extractions_document_id ON ocr_extractions (document_id);

CREATE INDEX ix_ocr_extractions_matched_supplier_id ON ocr_extractions (matched_supplier_id);

CREATE INDEX ix_ocr_extractions_processing_status ON ocr_extractions (processing_status);

CREATE INDEX ix_ocr_extractions_store_id ON ocr_extractions (store_id);

CREATE INDEX ix_ocr_extractions_store_doc_num ON ocr_extractions (store_id, extracted_document_number);

CREATE INDEX ix_ocr_extractions_store_tx_date ON ocr_extractions (store_id, extracted_transaction_date);

CREATE TABLE ocr_extraction_fields (
    store_id UUID NOT NULL, 
    document_id UUID NOT NULL, 
    extraction_id UUID NOT NULL, 
    field_name VARCHAR(64) NOT NULL, 
    extracted_value TEXT, 
    normalized_value TEXT, 
    corrected_value TEXT, 
    ocr_confidence NUMERIC(5, 4), 
    extraction_confidence NUMERIC(5, 4), 
    source_text TEXT, 
    bounding_box_json JSON, 
    validation_status VARCHAR(24) DEFAULT 'valid' NOT NULL, 
    validation_note VARCHAR(500), 
    corrected_by UUID, 
    corrected_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_ocr_extraction_fields PRIMARY KEY (id), 
    CONSTRAINT ck_ocr_extraction_fields_valid_validation_status CHECK (validation_status IN ('valid', 'low_confidence', 'unreadable', 'ambiguous', 'mismatch', 'user_corrected', 'user_verified')), 
    CONSTRAINT fk_ocr_extraction_fields_corrected_by_users FOREIGN KEY(corrected_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_extraction_fields_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_ocr_extraction_fields_extraction_id_ocr_extractions FOREIGN KEY(extraction_id) REFERENCES ocr_extractions (id) ON DELETE CASCADE, 
    CONSTRAINT fk_ocr_extraction_fields_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_ocr_extraction_fields_extraction_field_name UNIQUE (extraction_id, field_name)
);

CREATE INDEX ix_ocr_extraction_fields_document_id ON ocr_extraction_fields (document_id);

CREATE INDEX ix_ocr_extraction_fields_extraction_id ON ocr_extraction_fields (extraction_id);

CREATE INDEX ix_ocr_extraction_fields_store_id ON ocr_extraction_fields (store_id);

CREATE TABLE ocr_extraction_line_items (
    store_id UUID NOT NULL, 
    document_id UUID NOT NULL, 
    extraction_id UUID NOT NULL, 
    line_number INTEGER NOT NULL, 
    raw_line_text TEXT, 
    extracted_product_name VARCHAR(255), 
    extracted_quantity INTEGER, 
    extracted_unit_price NUMERIC(14, 2), 
    extracted_line_total NUMERIC(14, 2), 
    corrected_product_name VARCHAR(255), 
    corrected_quantity INTEGER, 
    corrected_unit_price NUMERIC(14, 2), 
    corrected_line_total NUMERIC(14, 2), 
    expiration_status VARCHAR(32), 
    expiration_date DATE, 
    matched_product_id UUID, 
    product_match_status VARCHAR(24) DEFAULT 'not_found' NOT NULL, 
    product_match_score NUMERIC(5, 4), 
    product_match_candidates_json JSON, 
    ocr_confidence NUMERIC(5, 4), 
    extraction_confidence NUMERIC(5, 4), 
    bounding_box_json JSON, 
    arithmetic_consistent BOOLEAN, 
    validation_status VARCHAR(24) DEFAULT 'valid' NOT NULL, 
    validation_note VARCHAR(500), 
    is_deleted_by_user BOOLEAN DEFAULT false NOT NULL, 
    corrected_by UUID, 
    corrected_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_ocr_extraction_line_items PRIMARY KEY (id), 
    CONSTRAINT ck_ocr_extraction_line_items_positive_line_number CHECK (line_number >= 1), 
    CONSTRAINT ck_ocr_extraction_line_items_valid_product_match_status CHECK (product_match_status IN ('matched', 'ambiguous', 'not_found', 'not_applicable')), 
    CONSTRAINT ck_ocr_extraction_line_items_valid_validation_status CHECK (validation_status IN ('valid', 'low_confidence', 'unreadable', 'ambiguous', 'mismatch', 'user_corrected', 'user_verified')), 
    CONSTRAINT ck_ocr_extraction_line_items_valid_expiration_status CHECK (expiration_status IS NULL OR expiration_status IN ('known', 'unknown_needs_inspection', 'not_applicable')), 
    CONSTRAINT fk_ocr_extraction_line_items_corrected_by_users FOREIGN KEY(corrected_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_extraction_line_items_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_ocr_extraction_line_items_extraction_id_ocr_extractions FOREIGN KEY(extraction_id) REFERENCES ocr_extractions (id) ON DELETE CASCADE, 
    CONSTRAINT fk_ocr_extraction_line_items_matched_product_id_products FOREIGN KEY(matched_product_id) REFERENCES products (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_extraction_line_items_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_ocr_extraction_line_items_extraction_line UNIQUE (extraction_id, line_number)
);

CREATE INDEX ix_ocr_extraction_line_items_document_id ON ocr_extraction_line_items (document_id);

CREATE INDEX ix_ocr_extraction_line_items_extraction_id ON ocr_extraction_line_items (extraction_id);

CREATE INDEX ix_ocr_extraction_line_items_matched_product_id ON ocr_extraction_line_items (matched_product_id);

CREATE INDEX ix_ocr_extraction_line_items_store_id ON ocr_extraction_line_items (store_id);

CREATE TABLE ocr_revision_histories (
    store_id UUID NOT NULL, 
    document_id UUID NOT NULL, 
    extraction_id UUID, 
    action VARCHAR(64) NOT NULL, 
    previous_status VARCHAR(32), 
    new_status VARCHAR(32), 
    changed_fields_json JSON, 
    reason VARCHAR(500), 
    actor_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    id UUID NOT NULL, 
    CONSTRAINT pk_ocr_revision_histories PRIMARY KEY (id), 
    CONSTRAINT fk_ocr_revision_histories_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_revision_histories_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_ocr_revision_histories_extraction_id_ocr_extractions FOREIGN KEY(extraction_id) REFERENCES ocr_extractions (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_revision_histories_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT
);

CREATE INDEX ix_ocr_revision_histories_action ON ocr_revision_histories (action);

CREATE INDEX ix_ocr_revision_histories_created_at ON ocr_revision_histories (created_at);

CREATE INDEX ix_ocr_revision_histories_document_id ON ocr_revision_histories (document_id);

CREATE INDEX ix_ocr_revision_histories_extraction_id ON ocr_revision_histories (extraction_id);

CREATE INDEX ix_ocr_revision_histories_store_id ON ocr_revision_histories (store_id);

CREATE INDEX ix_ocr_revisions_document_created ON ocr_revision_histories (document_id, created_at);

CREATE TABLE ocr_duplicate_matches (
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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    CONSTRAINT pk_ocr_duplicate_matches PRIMARY KEY (id), 
    CONSTRAINT ck_ocr_duplicate_matches_distinct_documents CHECK (document_id != matched_document_id), 
    CONSTRAINT ck_ocr_duplicate_matches_valid_review_status CHECK (review_status IN ('suspected', 'confirmed_duplicate', 'confirmed_distinct')), 
    CONSTRAINT fk_ocr_duplicate_matches_document_id_ocr_documents FOREIGN KEY(document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_ocr_duplicate_matches_matched_document_id_ocr_documents FOREIGN KEY(matched_document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_ocr_duplicate_matches_reviewed_by_users FOREIGN KEY(reviewed_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ocr_duplicate_matches_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_ocr_duplicate_matches_pair UNIQUE (document_id, matched_document_id)
);

CREATE INDEX ix_ocr_duplicate_matches_document_id ON ocr_duplicate_matches (document_id);

CREATE INDEX ix_ocr_duplicate_matches_matched_document_id ON ocr_duplicate_matches (matched_document_id);

CREATE INDEX ix_ocr_duplicate_matches_review_status ON ocr_duplicate_matches (review_status);

CREATE INDEX ix_ocr_duplicate_matches_store_id ON ocr_duplicate_matches (store_id);

CREATE INDEX ix_ocr_duplicate_matches_store_doc ON ocr_duplicate_matches (store_id, document_id);

UPDATE alembic_version SET version_num='20261205_0008' WHERE alembic_version.version_num = '20261205_0007';

-- Running upgrade 20261205_0008 -> 20261205_0009

ALTER TABLE inventory_batches ADD COLUMN unit_cost NUMERIC(12, 2);

ALTER TABLE inventory_batches ADD CONSTRAINT ck_inventory_batches_ck_inventory_batches_non_negative__561f CHECK (unit_cost IS NULL OR unit_cost >= 0);

CREATE TABLE expenses (
    id UUID NOT NULL, 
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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_expenses PRIMARY KEY (id), 
    CONSTRAINT ck_expenses_ck_expenses_positive_amount CHECK (amount > 0), 
    CONSTRAINT ck_expenses_ck_expenses_valid_category CHECK (category IN ('utilities', 'packaging', 'supplies', 'rent', 'transport', 'labor', 'maintenance', 'marketing', 'store_purchase', 'other')), 
    CONSTRAINT ck_expenses_ck_expenses_valid_payment_method CHECK (payment_method IN ('cash', 'bank_transfer', 'qris', 'e_wallet', 'other')), 
    CONSTRAINT ck_expenses_ck_expenses_valid_status CHECK (status IN ('recorded', 'voided')), 
    CONSTRAINT ck_expenses_ck_expenses_voided_requires_voided_at CHECK (status != 'voided' OR voided_at IS NOT NULL), 
    CONSTRAINT uq_expenses_store_id_expense_number UNIQUE (store_id, expense_number), 
    CONSTRAINT fk_expenses_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_expenses_ocr_document_id_ocr_documents FOREIGN KEY(ocr_document_id) REFERENCES ocr_documents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_expenses_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_expenses_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_expenses_voided_by_users FOREIGN KEY(voided_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_expenses_store_id ON expenses (store_id);

CREATE INDEX ix_expenses_expense_date ON expenses (expense_date);

CREATE INDEX ix_expenses_category ON expenses (category);

CREATE INDEX ix_expenses_status ON expenses (status);

CREATE INDEX ix_expenses_store_date_status ON expenses (store_id, expense_date, status);

CREATE UNIQUE INDEX uq_expenses_ocr_document_id ON expenses (ocr_document_id) WHERE ocr_document_id IS NOT NULL;

CREATE UNIQUE INDEX uq_expenses_store_idempotency_key ON expenses (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE TABLE financial_reports (
    id UUID NOT NULL, 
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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_financial_reports PRIMARY KEY (id), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_valid_report_type CHECK (report_type IN ('daily', 'weekly', 'monthly', 'custom')), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_valid_status CHECK (status IN ('draft', 'pending_approval', 'approved', 'superseded')), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_valid_cogs_co_d08b CHECK (cogs_completeness_status IN ('complete', 'incomplete_missing_unit_cost', 'not_applicable')), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_valid_period_range CHECK (period_end >= period_start), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_positive_version CHECK (version >= 1), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_non_negative_tx_count CHECK (verified_transaction_count >= 0), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_non_negative__09b9 CHECK (excluded_unverified_transaction_count >= 0), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_non_negative__c4ae CHECK (total_units_sold >= 0), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_non_negative__1b0c CHECK (missing_cost_units_count >= 0), 
    CONSTRAINT ck_financial_reports_ck_financial_reports_approved_requ_9931 CHECK (status != 'approved' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)), 
    CONSTRAINT uq_financial_reports_store_id_report_number UNIQUE (store_id, report_number), 
    CONSTRAINT fk_financial_reports_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_financial_reports_parent_report_id_financial_reports FOREIGN KEY(parent_report_id) REFERENCES financial_reports (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_financial_reports_prepared_by_users FOREIGN KEY(prepared_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_financial_reports_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_financial_reports_store_id ON financial_reports (store_id);

CREATE INDEX ix_financial_reports_report_type ON financial_reports (report_type);

CREATE INDEX ix_financial_reports_period_start ON financial_reports (period_start);

CREATE INDEX ix_financial_reports_period_end ON financial_reports (period_end);

CREATE INDEX ix_financial_reports_status ON financial_reports (status);

CREATE INDEX ix_financial_reports_parent_report_id ON financial_reports (parent_report_id);

CREATE INDEX ix_financial_reports_store_period_status ON financial_reports (store_id, period_start, period_end, status);

CREATE UNIQUE INDEX uq_financial_reports_one_approved_per_period ON financial_reports (store_id, report_type, period_start, period_end) WHERE status = 'approved';

CREATE UNIQUE INDEX uq_financial_reports_store_idempotency_key ON financial_reports (store_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE TABLE supplier_settlement_statements (
    id UUID NOT NULL, 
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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_supplier_settlement_statements PRIMARY KEY (id), 
    CONSTRAINT ck_supplier_settlement_statements_ck_supplier_settlemen_44ce CHECK (status IN ('draft', 'ready_for_settlement', 'settled', 'disputed', 'superseded')), 
    CONSTRAINT ck_supplier_settlement_statements_ck_supplier_settlemen_1f69 CHECK (settlement_method IS NULL OR settlement_method IN ('cash', 'bank_transfer_manual', 'other')), 
    CONSTRAINT ck_supplier_settlement_statements_ck_supplier_settlemen_a30c CHECK (period_end >= period_start), 
    CONSTRAINT ck_supplier_settlement_statements_ck_supplier_settlemen_3afd CHECK (status != 'settled' OR (settled_by IS NOT NULL AND settled_at IS NOT NULL)), 
    CONSTRAINT uq_supplier_settlement_store_statement_number UNIQUE (store_id, statement_number), 
    CONSTRAINT uq_supplier_settlement_report_supplier UNIQUE (financial_report_id, supplier_id), 
    CONSTRAINT fk_supplier_settlement_statements_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_settlement_statements_financial_report_id_f_8fbd FOREIGN KEY(financial_report_id) REFERENCES financial_reports (id) ON DELETE CASCADE, 
    CONSTRAINT fk_supplier_settlement_statements_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_settlement_statements_settled_by_users FOREIGN KEY(settled_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_supplier_settlement_statements_store_id ON supplier_settlement_statements (store_id);

CREATE INDEX ix_supplier_settlement_statements_financial_report_id ON supplier_settlement_statements (financial_report_id);

CREATE INDEX ix_supplier_settlement_statements_supplier_id ON supplier_settlement_statements (supplier_id);

CREATE INDEX ix_supplier_settlement_statements_status ON supplier_settlement_statements (status);

CREATE INDEX ix_supplier_settlement_store_supplier_period ON supplier_settlement_statements (store_id, supplier_id, period_start, period_end);

CREATE TABLE supplier_settlement_lines (
    id UUID NOT NULL, 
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
    CONSTRAINT pk_supplier_settlement_lines PRIMARY KEY (id), 
    CONSTRAINT ck_supplier_settlement_lines_ck_supplier_settlement_lin_744d CHECK (line_type IN ('sale', 'damage_adjustment', 'return_adjustment', 'unresolved')), 
    CONSTRAINT fk_supplier_settlement_lines_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_settlement_lines_statement_id_supplier_sett_66dd FOREIGN KEY(statement_id) REFERENCES supplier_settlement_statements (id) ON DELETE CASCADE, 
    CONSTRAINT fk_supplier_settlement_lines_sale_id_sales FOREIGN KEY(sale_id) REFERENCES sales (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_settlement_lines_sale_item_id_sale_items FOREIGN KEY(sale_item_id) REFERENCES sale_items (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_settlement_lines_stock_movement_id_stock_movements FOREIGN KEY(stock_movement_id) REFERENCES stock_movements (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_settlement_lines_batch_id_inventory_batches FOREIGN KEY(batch_id) REFERENCES inventory_batches (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_settlement_lines_product_id_products FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_supplier_settlement_lines_agreement_id_consignment_a_4db0 FOREIGN KEY(agreement_id) REFERENCES consignment_agreements (id) ON DELETE RESTRICT
);

CREATE INDEX ix_supplier_settlement_lines_store_id ON supplier_settlement_lines (store_id);

CREATE INDEX ix_supplier_settlement_lines_statement ON supplier_settlement_lines (statement_id);

CREATE INDEX ix_supplier_settlement_lines_sale_id ON supplier_settlement_lines (sale_id);

CREATE TABLE financial_report_revisions (
    id UUID NOT NULL, 
    store_id UUID NOT NULL, 
    financial_report_id UUID NOT NULL, 
    action VARCHAR(64) NOT NULL, 
    previous_status VARCHAR(32), 
    new_status VARCHAR(32), 
    changed_data_json JSON, 
    reason VARCHAR(500), 
    actor_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_financial_report_revisions PRIMARY KEY (id), 
    CONSTRAINT fk_financial_report_revisions_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_financial_report_revisions_financial_report_id_finan_dec6 FOREIGN KEY(financial_report_id) REFERENCES financial_reports (id) ON DELETE CASCADE, 
    CONSTRAINT fk_financial_report_revisions_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_financial_report_revisions_store_id ON financial_report_revisions (store_id);

CREATE INDEX ix_financial_report_revisions_financial_report_id ON financial_report_revisions (financial_report_id);

CREATE INDEX ix_financial_report_revisions_action ON financial_report_revisions (action);

CREATE INDEX ix_financial_report_revisions_created_at ON financial_report_revisions (created_at);

CREATE INDEX ix_financial_report_revisions_report_created ON financial_report_revisions (financial_report_id, created_at);

UPDATE alembic_version SET version_num='20261205_0009' WHERE alembic_version.version_num = '20261205_0008';

-- Running upgrade 20261205_0009 -> 20261205_0010

ALTER TABLE stores ADD COLUMN default_min_stock_threshold INTEGER;

ALTER TABLE stores ADD COLUMN notification_preferences_json JSONB;

ALTER TABLE stores ADD CONSTRAINT ck_stores_ck_stores_non_negative_default_min_stock_threshold CHECK (default_min_stock_threshold IS NULL OR default_min_stock_threshold >= 0);

ALTER TABLE products ADD COLUMN min_stock_threshold INTEGER;

ALTER TABLE products ADD CONSTRAINT ck_products_ck_products_non_negative_min_stock_threshold CHECK (min_stock_threshold IS NULL OR min_stock_threshold >= 0);

ALTER TABLE audit_logs ADD COLUMN actor_role VARCHAR(32);

ALTER TABLE audit_logs ADD COLUMN previous_value JSONB;

ALTER TABLE audit_logs ADD COLUMN new_value JSONB;

ALTER TABLE audit_logs ADD COLUMN correlation_id VARCHAR(64);

CREATE INDEX ix_audit_logs_actor_role ON audit_logs (actor_role);

CREATE INDEX ix_audit_logs_correlation_id ON audit_logs (correlation_id);

CREATE INDEX ix_audit_logs_store_action_created ON audit_logs (store_id, action, created_at);

CREATE INDEX ix_audit_logs_store_actor_created ON audit_logs (store_id, actor_id, created_at);

CREATE TABLE notifications (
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
    CONSTRAINT ck_notifications_ck_notifications_valid_notification_type CHECK (notification_type IN ('expiry_warning', 'low_stock', 'reconciliation_review', 'report_approval_required', 'transaction_status')), 
    CONSTRAINT ck_notifications_ck_notifications_valid_severity CHECK (severity IN ('info', 'warning', 'critical')), 
    CONSTRAINT ck_notifications_ck_notifications_valid_channel CHECK (channel IN ('in_app')), 
    CONSTRAINT ck_notifications_ck_notifications_consistent_read_state CHECK ((NOT is_read AND read_at IS NULL) OR (is_read AND read_at IS NOT NULL)), 
    CONSTRAINT fk_notifications_store_id_stores FOREIGN KEY(store_id) REFERENCES stores (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_notifications_recipient_user_id_users FOREIGN KEY(recipient_user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT fk_notifications_resolved_by_users FOREIGN KEY(resolved_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_notifications_store_id ON notifications (store_id);

CREATE INDEX ix_notifications_recipient_user_id ON notifications (recipient_user_id);

CREATE INDEX ix_notifications_recipient_role ON notifications (recipient_role);

CREATE INDEX ix_notifications_notification_type ON notifications (notification_type);

CREATE INDEX ix_notifications_severity ON notifications (severity);

CREATE INDEX ix_notifications_deduplication_key ON notifications (deduplication_key);

CREATE INDEX ix_notifications_is_read ON notifications (is_read);

CREATE INDEX ix_notifications_resolved_at ON notifications (resolved_at);

CREATE UNIQUE INDEX uq_notifications_store_recipient_active_dedup ON notifications (store_id, recipient_user_id, deduplication_key) WHERE resolved_at IS NULL;

CREATE INDEX ix_notifications_recipient_read_created ON notifications (store_id, recipient_user_id, is_read, created_at);

CREATE INDEX ix_notifications_store_type_resolved ON notifications (store_id, notification_type, resolved_at);

CREATE INDEX ix_notifications_store_entity ON notifications (store_id, related_entity_type, related_entity_id);

UPDATE alembic_version SET version_num='20261205_0010' WHERE alembic_version.version_num = '20261205_0009';

COMMIT;

