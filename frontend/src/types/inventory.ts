/**
 * Inventory, Batch FEFO, Expiry & Stock Movement TypeScript contracts (FR-024..FR-027).
 * Strictly aligned with backend/app/modules/inventory/schemas.py.
 */

export type BatchSourceType = "consignment" | "store_owned";
export type BatchOriginClassification =
  | "verified_purchase"
  | "verified_consignment"
  | "manual_intake"
  | "legacy_unclassified";
export type ExpiryBucket =
  | "expired"
  | "expires_today"
  | "near_expiry"
  | "safe"
  | "unknown_expiry"
  | "not_applicable";
export type BatchStatus =
  | "active"
  | "depleted"
  | "expired"
  | "quarantined"
  | "pending_inspection";
export type ExpirationStatus = "known" | "unknown_needs_inspection" | "not_applicable";
export type StockMovementType =
  | "stock_in"
  | "stock_out"
  | "sale_deduction"
  | "damaged"
  | "supplier_return"
  | "customer_return"
  | "expired"
  | "physical_correction";
export type AdjustmentReason =
  | "damaged"
  | "supplier_return"
  | "customer_return"
  | "expired"
  | "physical_correction"
  | "manual_in"
  | "manual_out";

export interface InventoryBatchItem {
  id: string;
  store_id: string;
  product_id: string;
  supplier_id: string | null;
  supplier_name?: string | null;
  consignment_receipt_id: string | null;
  consignment_receipt_item_id: string | null;
  purchase_id?: string | null;
  purchase_item_id?: string | null;
  purchase_number?: string | null;
  lot_sequence?: number | null;
  origin_classification?: BatchOriginClassification;
  batch_code: string;
  source_type: BatchSourceType;
  batch_reference: string | null;
  product_name_snapshot: string;
  unit_snapshot: string;
  transaction_quantity?: string | null;
  transaction_unit?: string | null;
  unit_conversion_factor?: string | null;
  unit_cost?: string | null;
  received_at: string;
  initial_quantity: number;
  remaining_quantity: number;
  expiry_date: string | null;
  expiration_status: ExpirationStatus;
  requires_expiry_inspection: boolean;
  status: BatchStatus;
  expiry_state: string;
  days_until_expiry: number | null;
  fefo_priority_bucket?: ExpiryBucket;
  fefo_priority_rank?: number;
  usage_recommendation?: string;
  is_allocatable: boolean;
  notes: string | null;
  created_by: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface StockMovementItem {
  id: string;
  store_id: string;
  batch_id: string;
  product_id: string;
  supplier_id: string | null;
  movement_type: StockMovementType;
  quantity_change: number;
  quantity_before: number;
  quantity_after: number;
  unit_snapshot?: string | null;
  reference_type: string | null;
  reference_id: string | null;
  reason: string | null;
  description: string | null;
  actor_id: string | null;
  operation_key: string | null;
  idempotency_key: string | null;
  created_at: string;
}

export interface InventoryBatchDetailResponse extends InventoryBatchItem {
  movements: StockMovementItem[];
}

export interface InventoryBatchListResponse {
  items: InventoryBatchItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface StockMovementListResponse {
  items: StockMovementItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface FEFOAllocationLine {
  batch_id: string;
  batch_code: string;
  supplier_id: string | null;
  source_type: BatchSourceType;
  expiry_date: string | null;
  received_at: string;
  available_before: number;
  allocated_quantity: number;
  remaining_after: number;
}

export interface FEFOPlanResponse {
  store_id: string;
  product_id: string;
  as_of_date: string;
  requested_quantity: number;
  total_available_quantity: number;
  can_fulfill: boolean;
  shortage_quantity: number;
  allocations: FEFOAllocationLine[];
}

export interface CreateStoreOwnedBatchRequest {
  product_id: string;
  supplier_id?: string | null;
  quantity: number;
  unit?: string | null;
  pack_size?: string | null;
  unit_cost?: string | null;
  batch_code?: string | null;
  batch_reference?: string | null;
  expiration_status: ExpirationStatus;
  expiry_date?: string | null;
  notes?: string | null;
  idempotency_key?: string | null;
}

export interface InventoryAdjustmentRequest {
  batch_id: string;
  adjustment_reason: AdjustmentReason;
  quantity_change: number;
  description?: string | null;
  idempotency_key?: string | null;
}

export interface InspectBatchExpiryRequest {
  expiration_status: ExpirationStatus;
  expiry_date?: string | null;
  notes?: string | null;
}

export interface InventorySettingsResponse {
  store_id: string;
  expiry_warning_days: number;
  timezone: string;
}

export interface UpdateInventorySettingsRequest {
  expiry_warning_days?: number;
  timezone?: string;
}

export interface ProductBatchOverviewItem {
  product_id: string;
  product_name: string;
  base_unit: string;
  product_status: string;
  category: string;
  total_remaining_quantity: number;
  allocatable_quantity: number;
  expired_quantity: number;
  pending_inspection_quantity: number;
  quarantined_quantity: number;
  legacy_unclassified_quantity: number;
  active_batch_count: number;
  total_batch_count: number;
  earliest_expiry_date: string | null;
  earliest_expiry_bucket: ExpiryBucket | null;
  batches: InventoryBatchItem[];
}

export interface ProductStockOverviewListResponse {
  store_id: string;
  as_of_date: string;
  threshold_days: number;
  items: ProductBatchOverviewItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface ExpiryOverviewResponse {
  store_id: string;
  as_of_date: string;
  threshold_days: number;
  expired: InventoryBatchItem[];
  expires_today: InventoryBatchItem[];
  near_expiry: InventoryBatchItem[];
  unknown_expiry: InventoryBatchItem[];
  counts: Record<string, number>;
}

export interface BatchReconciliationDiscrepancy {
  batch_id: string;
  batch_code: string;
  product_name: string;
  batch_remaining_quantity: number;
  ledger_sum_quantity: number;
  delta: number;
  origin_classification: BatchOriginClassification;
}

export interface InventoryReconciliationResponse {
  store_id: string;
  checked_at: string;
  total_batches: number;
  balanced_batches: number;
  discrepancies: BatchReconciliationDiscrepancy[];
  is_balanced: boolean;
  origin_counts: Record<string, number>;
  legacy_unclassified_batches_count: number;
  legacy_unclassified_units: number;
  unposted_confirmed_purchase_items_count: number;
}
