/**
 * Inventory, Batch FEFO, Expiry & Stock Movement TypeScript contracts (FR-024..FR-027).
 * Strictly aligned with backend/app/modules/inventory/schemas.py.
 */

export type BatchSourceType = "consignment" | "store_owned";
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
  | "physical_correction";

export interface InventoryBatchItem {
  id: string;
  store_id: string;
  product_id: string;
  supplier_id: string | null;
  consignment_receipt_id: string | null;
  consignment_receipt_item_id: string | null;
  batch_code: string;
  source_type: BatchSourceType;
  batch_reference: string | null;
  product_name_snapshot: string;
  unit_snapshot: string;
  received_at: string;
  initial_quantity: number;
  remaining_quantity: number;
  expiry_date: string | null;
  expiration_status: ExpirationStatus;
  requires_expiry_inspection: boolean;
  status: BatchStatus;
  expiry_state: string;
  days_until_expiry: number | null;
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
  quantity: number;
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
