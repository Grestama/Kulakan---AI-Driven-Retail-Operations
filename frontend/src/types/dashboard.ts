/**
 * Phase 12 Operational Dashboard TypeScript schemas.
 * Strictly aligned with backend/app/modules/dashboard/schemas.py.
 */

import type { InventoryBatchItem } from "@/types/inventory";

export type DashboardPeriodPreset =
  | "today"
  | "yesterday"
  | "last_7_days"
  | "current_month"
  | "custom";

export type COGSCompletenessStatus =
  | "complete"
  | "incomplete_missing_unit_cost"
  | "not_applicable";

export interface DashboardStatusCount {
  status: string;
  count: number;
  amount: string;
}

export interface DashboardPaymentMethodStat {
  payment_method: string;
  transaction_count: number;
  amount_received: string;
}

export interface DashboardRevenueSummary {
  gross_sales: string;
  discount_total: string;
  returns_adjustment_total: string;
  net_sales: string;
  store_owned_net_sales: string;
  consignment_net_sales: string;
  store_owned_cogs: string;
  gross_profit: string;
  estimated_net_profit: string;
  cogs_completeness_status: COGSCompletenessStatus;
  missing_cost_units_count: number;
}

export interface DashboardTransactionSummary {
  total_transactions: number;
  paid_count: number;
  awaiting_payment_count: number;
  awaiting_confirmation_count: number;
  draft_count: number;
  failed_count: number;
  expired_count: number;
  cancelled_count: number;
  status_breakdown: DashboardStatusCount[];
}

export interface DashboardPaymentMetrics {
  cash_payments_received: string;
  digital_payments_received: string;
  total_payments_received: string;
  paid_count: number;
  pending_count: number;
  failed_count: number;
  expired_count: number;
  cancelled_count: number;
  reconciliation_required_count: number;
  status_breakdown: DashboardStatusCount[];
  method_breakdown: DashboardPaymentMethodStat[];
}

export interface DashboardInventoryMetrics {
  active_products_count: number;
  total_on_hand_units: number;
  total_reserved_units: number;
  total_available_sellable_units: number;
  store_owned_available_units: number;
  consignment_available_units: number;
  expired_stock_units: number;
  pending_inspection_units: number;
  low_stock_products_count: number;
  out_of_stock_products_count: number;
  configured_threshold_products_count: number;
  unconfigured_threshold_products_count: number;
  default_min_stock_threshold: number | null;
}

export interface DashboardExpiryMetrics {
  expiry_warning_days: number;
  near_expiry_batches_count: number;
  near_expiry_units: number;
  expiring_today_batches_count: number;
  expired_batches_count: number;
  expired_units: number;
  unknown_expiry_batches_count: number;
}

export interface DashboardConsignmentMetrics {
  consignment_units_sold: number;
  consignment_net_sales: string;
  estimated_supplier_entitlement: string;
  store_consignment_commission: string;
  active_suppliers_count: number;
  pending_approval_reports_count: number;
  ready_settlement_statements_count: number;
  disputed_settlement_statements_count: number;
  has_unresolved_consignment_terms: boolean;
}

export interface DashboardExpenseMetrics {
  total_operating_expenses: string;
  today_operating_expenses: string;
  recorded_expense_count: number;
  by_category: Record<string, string>;
}

export interface DashboardActionableAlertsSummary {
  unread_notifications_count: number;
  unresolved_alerts_count: number;
  critical_unresolved_count: number;
  by_type: Record<string, number>;
}

export interface DataQualityWarning {
  code: string;
  message: string;
  severity: string;
  affected_count?: number | null;
}

export interface DashboardOverviewResponse {
  store_id: string;
  timezone: string;
  currency: string;
  period_preset: DashboardPeriodPreset;
  period_start: string;
  period_end: string;
  generated_at: string;
  revenue: DashboardRevenueSummary;
  transactions: DashboardTransactionSummary;
  payments: DashboardPaymentMetrics;
  inventory: DashboardInventoryMetrics;
  expiry: DashboardExpiryMetrics;
  consignment: DashboardConsignmentMetrics;
  expenses: DashboardExpenseMetrics;
  alerts: DashboardActionableAlertsSummary;
  data_quality_warnings: DataQualityWarning[];
  operational_disclaimer: string;
}

export interface DashboardProductStockItem {
  product_id: string;
  product_name: string;
  category: string;
  unit: string;
  on_hand_units: number;
  reserved_units: number;
  available_sellable_units: number;
  expired_units: number;
  pending_inspection_units: number;
  active_batch_count: number;
  effective_min_stock_threshold: number | null;
  threshold_source: "product" | "store_default" | "unconfigured";
  is_low_stock: boolean;
  is_out_of_stock: boolean;
}

export interface DashboardInventorySummaryResponse {
  store_id: string;
  timezone: string;
  as_of_date: string;
  generated_at: string;
  metrics: DashboardInventoryMetrics;
  low_stock_items: DashboardProductStockItem[];
  items: DashboardProductStockItem[];
  total_items: number;
  offset: number;
  limit: number;
}

export interface DashboardSupplierConsignmentItem {
  supplier_id: string;
  supplier_code: string | null;
  supplier_name: string | null;
  units_received_total: number;
  units_remaining_active: number;
  units_sold_in_period: number;
  units_returned_in_period: number;
  units_damaged_in_period: number;
  net_consignment_sales: string;
  estimated_supplier_entitlement: string;
  store_commission_amount: string | null;
  has_unresolved_terms: boolean;
  approved_statements_count: number;
  settled_statements_count: number;
}

export interface DashboardConsignmentSummaryResponse {
  store_id: string;
  timezone: string;
  currency: string;
  scope: "store" | "supplier_own";
  period_preset: DashboardPeriodPreset;
  period_start: string;
  period_end: string;
  generated_at: string;
  consignment_units_sold: number;
  consignment_net_sales: string;
  estimated_supplier_entitlement: string;
  store_consignment_commission: string | null;
  pending_approval_reports_count: number | null;
  ready_settlement_statements_count: number;
  disputed_settlement_statements_count: number;
  has_unresolved_consignment_terms: boolean;
  items: DashboardSupplierConsignmentItem[];
  total_suppliers: number;
  offset: number;
  limit: number;
  operational_disclaimer: string;
}

export interface DashboardPaymentSummaryResponse {
  store_id: string;
  timezone: string;
  currency: string;
  period_preset: DashboardPeriodPreset;
  period_start: string;
  period_end: string;
  generated_at: string;
  transactions: DashboardTransactionSummary;
  payments: DashboardPaymentMetrics;
}

export interface DashboardExpirySummaryResponse {
  store_id: string;
  timezone: string;
  as_of_date: string;
  generated_at: string;
  metrics: DashboardExpiryMetrics;
  near_expiry_batches: InventoryBatchItem[];
  near_expiry_total: number;
  expired_batches: InventoryBatchItem[];
  expired_total: number;
  offset: number;
  limit: number;
}

export interface DashboardPeriodQuery {
  period?: DashboardPeriodPreset;
  start_date?: string;
  end_date?: string;
}

export interface AdminActionTask {
  id: string;
  severity: "critical" | "warning" | "info";
  title: string;
  description: string;
  href: string;
  count: number;
}

export interface AdminRecentMovementItem {
  id: string;
  product_id: string;
  product_name: string;
  unit: string;
  movement_type: string;
  quantity_change: number;
  reason: string | null;
  created_at: string;
}

export interface AdminActiveShiftItem {
  shift_id: string;
  shift_number: string;
  cashier_id: string;
  cashier_name: string;
  opened_at: string;
  total_transactions_count: number;
}

export interface AdminDashboardOverviewResponse {
  store_id: string;
  store_name: string;
  timezone: string;
  as_of_date: string;
  generated_at: string;
  transactions: DashboardTransactionSummary;
  inventory: DashboardInventoryMetrics;
  expiry: DashboardExpiryMetrics;
  urgent_expiry_batches: InventoryBatchItem[];
  recent_movements: AdminRecentMovementItem[];
  pending_ocr_count: number;
  open_stock_counts_count: number;
  active_shifts: AdminActiveShiftItem[];
  alerts: DashboardActionableAlertsSummary;
  action_tasks: AdminActionTask[];
}

export interface CashierActiveShiftSummary {
  shift_id: string;
  shift_number: string;
  opened_at: string;
  opening_cash: string;
  cash_sales_total: string;
  qris_sales_total: string;
  expected_cash: string;
  transactions_count: number;
  pending_transactions_count: number;
}

export interface CashierTodaySummary {
  total_orders: number;
  paid_count: number;
  awaiting_payment_count: number;
  cancelled_count: number;
  cash_total: string;
  qris_total: string;
  total_collected: string;
}

export interface CashierRecentSaleItem {
  id: string;
  transaction_number: string | null;
  status: string;
  payment_method: string | null;
  grand_total: string;
  currency: string;
  item_count: number;
  transaction_date: string;
}

export interface CashierDashboardOverviewResponse {
  store_id: string;
  store_name: string;
  cashier_id: string;
  cashier_name: string;
  timezone: string;
  currency: string;
  as_of_date: string;
  generated_at: string;
  active_shift: CashierActiveShiftSummary | null;
  today_summary: CashierTodaySummary;
  unfinished_sales: CashierRecentSaleItem[];
  recent_sales: CashierRecentSaleItem[];
}
