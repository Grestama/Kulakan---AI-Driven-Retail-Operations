/**
 * Phase 12-14 Jejak Nota (Evidence Traceability), Decision Log, Store Profile & Daily Expiry Scheduler types.
 */

export type EvidenceTraceSourceType = "batch" | "notification" | "price_alert" | "purchase";

export interface TraceBatchSummary {
  batch_id: string;
  batch_code: string;
  product_id: string;
  product_name: string;
  supplier_id: string | null;
  supplier_name: string | null;
  initial_quantity: number;
  remaining_quantity: number;
  unit_snapshot: string;
  unit_cost: string | null;
  expiry_date: string | null;
  expiration_status: string;
  expiry_source: string;
  expiry_confirmed: boolean;
  status: string;
  origin_classification: string;
  received_at: string;
}

export interface TracePurchaseSummary {
  purchase_id: string;
  purchase_number: string;
  invoice_number: string | null;
  transaction_date: string | null;
  supplier_id: string | null;
  supplier_name: string | null;
  total_amount: string | null;
  status: string;
  source_type: string;
  confirmed_by: string | null;
  confirmed_at: string | null;
}

export interface TracePurchaseItemSummary {
  purchase_item_id: string;
  line_number: number;
  raw_item_name: string | null;
  normalized_item_name: string;
  quantity: string;
  unit: string;
  unit_price: string | null;
  subtotal: string | null;
  expiry_date: string | null;
  expiry_source: string;
}

export interface TraceReceiptSummary {
  document_id: string;
  original_filename: string;
  mime_type: string;
  raw_file_endpoint: string;
  processing_status: string;
  ocr_provider: string | null;
  raw_extracted_text: string | null;
  uploaded_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  created_at: string;
}

export interface TraceReceiptLineSummary {
  line_item_id: string;
  line_number: number;
  raw_line_text: string | null;
  extracted_product_name: string | null;
  corrected_product_name: string | null;
  extracted_quantity: number | null;
  corrected_quantity: number | null;
  extracted_unit: string | null;
  corrected_unit: string | null;
  extracted_unit_price: string | null;
  corrected_unit_price: string | null;
  extracted_expiry_date: string | null;
  expiration_date: string | null;
  expiry_source: string;
  expiry_confirmed: boolean;
  entry_source: string;
}

export interface TraceCorrectionItem {
  id: string;
  field_name: string;
  original_ocr_value: string | null;
  previous_value: string | null;
  corrected_value: string | null;
  reason: string | null;
  corrected_by: string | null;
  created_at: string;
}

export interface TraceAuditEntry {
  id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  actor_id: string | null;
  actor_role: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface TracePriceComparisonEvidence {
  alert_id: string;
  product_id: string;
  product_name: string;
  supplier_id: string | null;
  supplier_name: string | null;
  comparison_basis: string;
  previous_unit_price: string;
  current_unit_price: string;
  delta_amount: string;
  delta_pct: string;
  unit: string;
  previous_purchase: TracePurchaseSummary | null;
  previous_receipt: TraceReceiptSummary | null;
}

export interface EvidenceTraceResponse {
  source_type: EvidenceTraceSourceType;
  source_id: string;
  store_id: string;
  title: string;
  summary: string;
  rule_explanation: string;
  evidence_complete: boolean;
  missing_evidence_notes: string[];
  batch: TraceBatchSummary | null;
  purchase: TracePurchaseSummary | null;
  purchase_item: TracePurchaseItemSummary | null;
  receipt: TraceReceiptSummary | null;
  receipt_line: TraceReceiptLineSummary | null;
  price_comparison: TracePriceComparisonEvidence | null;
  related_batches: TraceBatchSummary[];
  corrections: TraceCorrectionItem[];
  approval_logs: TraceAuditEntry[];
}

export interface StoreBusinessProfileResponse {
  store_id: string;
  store_name: string;
  business_type: "culinary" | "retail_consignment" | "hybrid";
  consignment_enabled: boolean;
  expiry_usable_until_policy: "inclusive_expiry_date" | "strict_before_expiry";
  expiry_warning_days: number;
  timezone: string;
}

export interface DailyExpirySchedulerStatusResponse {
  scheduler_name: string;
  running: boolean;
  enabled: boolean;
  interval_seconds: number;
  last_run_at: string | null;
  last_run_status: string;
  last_run_stores_evaluated: number;
  last_run_alerts_created: number;
  last_run_alerts_deduplicated: number;
  last_run_alerts_resolved: number;
  last_run_confirmed_batches_checked: number;
  last_run_estimated_batches_checked: number;
  last_run_missing_expiry_batches: number;
  last_error: string | null;
  total_runs: number;
  manual_fallback_endpoint: string;
  manual_fallback_note: string;
}
