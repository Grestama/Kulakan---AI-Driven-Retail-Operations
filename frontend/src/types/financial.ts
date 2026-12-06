/**
 * Financial Reporting, Operational Expenses, Supplier Settlements & Approval TypeScript contracts
 * (FR-028..FR-033). Strictly aligned with backend/app/modules/financial/schemas.py.
 */

import type { COGSCompletenessStatus, DataQualityWarning } from "@/types/dashboard";

export type FinancialReportType = "daily" | "weekly" | "monthly" | "custom";
export type FinancialReportStatus = "draft" | "pending_approval" | "approved" | "superseded";
export type SettlementStatus =
  | "draft"
  | "ready_for_settlement"
  | "settled"
  | "disputed"
  | "superseded";
export type SettlementMethod = "cash" | "bank_transfer_manual" | "other";
export type ExpenseCategory =
  | "utilities"
  | "packaging"
  | "supplies"
  | "rent"
  | "transport"
  | "labor"
  | "maintenance"
  | "marketing"
  | "store_purchase"
  | "other";
export type ExpensePaymentMethod = "cash" | "bank_transfer" | "qris" | "e_wallet" | "other";
export type ExpenseStatus = "recorded" | "voided";
export type ReportExportFormat = "csv" | "pdf";

export interface ExpenseItem {
  id: string;
  store_id: string;
  expense_number: string;
  expense_date: string;
  category: ExpenseCategory;
  description: string;
  vendor_name: string | null;
  amount: string;
  currency: string;
  payment_method: ExpensePaymentMethod;
  reference_number: string | null;
  ocr_document_id: string | null;
  status: ExpenseStatus;
  notes: string | null;
  voided_at: string | null;
  void_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExpenseListResponse {
  items: ExpenseItem[];
  total: number;
  total_recorded_amount: string;
  offset: number;
  limit: number;
}

export interface CreateExpenseRequest {
  expense_date: string;
  category: ExpenseCategory;
  description: string;
  amount: string;
  payment_method?: ExpensePaymentMethod;
  vendor_name?: string | null;
  reference_number?: string | null;
  notes?: string | null;
  idempotency_key?: string | null;
}

export interface SupplierSettlementStatement {
  id: string;
  store_id: string;
  financial_report_id: string;
  financial_report_status: FinancialReportStatus;
  supplier_id: string;
  supplier_code: string | null;
  supplier_name: string | null;
  statement_number: string;
  period_start: string;
  period_end: string;
  currency: string;
  status: SettlementStatus;
  consignment_units_sold: number;
  consignment_units_returned: number;
  consignment_units_damaged: number;
  gross_consignment_sales: string;
  discount_adjustment: string;
  return_damage_adjustment: string;
  net_consignment_sales: string;
  supplier_entitlement_amount: string;
  store_commission_amount: string;
  has_unresolved_terms: boolean;
  unresolved_issues: string[];
  settled_at: string | null;
  settlement_method: SettlementMethod | null;
  settlement_reference: string | null;
  settlement_note: string | null;
  created_at: string;
  updated_at: string;
}

export interface SupplierSettlementListResponse {
  items: SupplierSettlementStatement[];
  total: number;
  offset: number;
  limit: number;
}

export interface FinancialReportSummary {
  id: string;
  store_id: string;
  report_number: string;
  report_type: FinancialReportType;
  period_start: string;
  period_end: string;
  timezone: string;
  currency: string;
  status: FinancialReportStatus;
  version: number;
  parent_report_id: string | null;
  revision_reason: string | null;
  verified_transaction_count: number;
  excluded_unverified_transaction_count: number;
  total_units_sold: number;
  gross_sales: string;
  discount_total: string;
  returns_adjustment_total: string;
  net_sales: string;
  cash_payments_received: string;
  digital_payments_received: string;
  total_payments_received: string;
  store_owned_net_sales: string;
  consignment_net_sales: string;
  store_owned_cogs: string;
  supplier_entitlement_total: string;
  store_consignment_commission: string;
  gross_profit: string;
  total_operating_expenses: string;
  estimated_net_profit: string;
  cogs_completeness_status: COGSCompletenessStatus;
  missing_cost_units_count: number;
  has_unresolved_issues: boolean;
  data_quality_warnings: DataQualityWarning[];
  prepared_at: string;
  approved_by: string | null;
  approved_at: string | null;
  approval_note: string | null;
  operational_disclaimer: string;
  created_at: string;
  updated_at: string;
}

export interface FinancialReportRevisionItem {
  id: string;
  action: string;
  previous_status: string | null;
  new_status: string;
  reason: string | null;
  actor_id: string | null;
  created_at: string;
}

export interface FinancialReportDetail extends FinancialReportSummary {
  settlement_statements: SupplierSettlementStatement[];
  revisions: FinancialReportRevisionItem[];
}

export interface FinancialReportListResponse {
  items: FinancialReportSummary[];
  total: number;
  offset: number;
  limit: number;
}

export interface PrepareFinancialReportRequest {
  report_type: FinancialReportType;
  period_start: string;
  period_end: string;
  idempotency_key?: string | null;
}

// ---- Financial Intelligence Dashboard & BI Analytics (aligned with analytics_schemas.py) ----

export type AnalyticsPeriodMode = "daily" | "weekly" | "monthly" | "yearly" | "custom";
export type AnalyticsGranularity = "hour" | "day" | "week" | "month";
export type StockSourceFilter = "store_owned" | "consignment";
export type InputSourceFilter = "manual" | "voice" | "mixed";
export type ProductSortMetric = "quantity" | "revenue";
export type MonthlyGranularityOption = "day" | "week";
export type DrilldownSortBy = "date" | "net_sales" | "gross_sales" | "items";
export type SortOrder = "asc" | "desc";

export interface KpiDeltaItem {
  key: string;
  label: string;
  value: string | null;
  previous_value: string | null;
  change_amount: string | null;
  change_pct: string | null;
  direction: "up" | "down" | "flat" | "unavailable";
  sentiment: "positive" | "negative" | "neutral";
  is_higher_better: boolean;
  unit: "currency" | "count" | "percent";
  definition: string;
}

export interface PeriodWindowInfo {
  mode: AnalyticsPeriodMode;
  granularity: AnalyticsGranularity;
  period_start: string;
  period_end: string;
  label: string;
  compare_enabled: boolean;
  previous_period_start: string | null;
  previous_period_end: string | null;
  previous_label: string | null;
}

export interface ActiveFiltersInfo {
  category: string | null;
  product_id: string | null;
  payment_method: string | null;
  input_source: InputSourceFilter | null;
  stock_source: StockSourceFilter | null;
  supplier_id: string | null;
  tx_status: string | null;
  item_level_filtered: boolean;
  expenses_scope: "store_period" | "store_level_unallocated";
}

export interface FilterProductOption {
  id: string;
  name: string;
  category: string;
}

export interface FilterSupplierOption {
  id: string;
  name: string;
  supplier_code: string | null;
}

export interface AnalyticsFilterOptions {
  categories: string[];
  products: FilterProductOption[];
  payment_methods: string[];
  suppliers: FilterSupplierOption[];
  input_sources: string[];
  stock_sources: string[];
  transaction_statuses: string[];
}

export interface SalesTrendPoint {
  bucket_key: string;
  label: string;
  full_label: string;
  gross_sales: string;
  net_sales: string;
  discount_total: string;
  returns_adjustment: string;
  transaction_count: number;
  units_sold: number;
  prev_gross_sales: string | null;
  prev_net_sales: string | null;
  prev_transaction_count: number | null;
}

export interface ProductAnalyticsRow {
  rank: number;
  product_id: string;
  product_name: string;
  category: string;
  unit: string;
  units_sold: number;
  store_owned_units: number;
  consignment_units: number;
  gross_sales: string;
  net_sales: string;
  contribution_pct: string;
  transaction_count: number;
  is_zero_sale: boolean;
}

export interface CategoryDistributionRow {
  category: string;
  units_sold: number;
  product_count: number;
  gross_sales: string;
  net_sales: string;
  contribution_pct: string;
}

export interface PaymentMethodAnalyticsRow {
  payment_method: string;
  channel_group: "cash" | "digital";
  label: string;
  transaction_count: number;
  amount_received: string;
  share_pct: string;
}

export interface PaymentStatusAnalyticsRow {
  status: string;
  label: string;
  count: number;
  amount: string;
  included_in_revenue: boolean;
}

export interface PaymentAnalyticsSection {
  cash_received: string;
  digital_received: string;
  total_verified_received: string;
  verified_count: number;
  pending_count: number;
  pending_amount: string;
  failed_count: number;
  failed_amount: string;
  expired_count: number;
  expired_amount: string;
  cancelled_count: number;
  cancelled_amount: string;
  reconciliation_required_count: number;
  reconciliation_required_amount: string;
  by_method: PaymentMethodAnalyticsRow[];
  by_status: PaymentStatusAnalyticsRow[];
}

export interface ExpenseTrendPoint {
  bucket_key: string;
  label: string;
  full_label: string;
  amount: string;
  expense_count: number;
  prev_amount: string | null;
}

export interface ExpenseCategoryComparisonRow {
  category: string;
  label: string;
  expense_count: number;
  amount: string;
  share_pct: string;
  previous_amount: string | null;
  change_amount: string | null;
  change_pct: string | null;
}

export interface ExpenseAnalyticsSection {
  total_expenses: string;
  previous_total_expenses: string | null;
  change_amount: string | null;
  change_pct: string | null;
  expense_count: number;
  top_category: string | null;
  top_category_label: string | null;
  top_category_amount: string | null;
  trend: ExpenseTrendPoint[];
  by_category: ExpenseCategoryComparisonRow[];
}

export interface WaterfallStep {
  key: string;
  label: string;
  step_type: "start" | "deduction" | "subtotal" | "total";
  amount: string;
  delta: string;
  running_start: string;
  running_end: string;
  note: string;
}

export interface ProfitabilitySection {
  gross_sales: string;
  discount_total: string;
  returns_adjustment_total: string;
  net_sales: string;
  store_owned_net_sales: string;
  consignment_net_sales: string;
  store_owned_cogs: string;
  store_owned_gross_margin: string;
  supplier_entitlement_total: string;
  store_consignment_commission: string;
  gross_profit: string;
  gross_profit_margin_pct: string | null;
  total_operating_expenses: string;
  estimated_net_profit: string;
  estimated_net_profit_margin_pct: string | null;
  cogs_completeness_status: COGSCompletenessStatus;
  missing_cost_units_count: number;
  waterfall: WaterfallStep[];
}

export interface ConsignmentTrendPoint {
  bucket_key: string;
  label: string;
  full_label: string;
  consignment_net_sales: string;
  supplier_entitlement: string;
  store_commission: string;
  units_sold: number;
}

export interface SupplierAnalyticsRow {
  rank: number;
  supplier_id: string;
  supplier_code: string | null;
  supplier_name: string;
  units_sold: number;
  units_returned: number;
  units_damaged: number;
  gross_sales: string;
  discount_adjustment: string;
  return_damage_adjustment: string;
  net_sales: string;
  contribution_pct: string;
  effective_supplier_share_pct: string | null;
  effective_store_share_pct: string | null;
  sharing_scheme: string | null;
  supplier_entitlement: string;
  store_commission: string;
  has_unresolved_terms: boolean;
  reconciliation_status:
    | "settled"
    | "ready_for_settlement"
    | "disputed"
    | "draft"
    | "unreported";
  latest_statement_number: string | null;
}

export interface ConsignmentAnalyticsSection {
  total_consignment_sales: string;
  total_consignment_units_sold: number;
  total_supplier_entitlement: string;
  total_store_commission: string;
  share_of_store_net_sales_pct: string | null;
  active_suppliers_with_sales: number;
  has_unresolved_terms: boolean;
  settlement_status_counts: Record<string, number>;
  trend: ConsignmentTrendPoint[];
  suppliers: SupplierAnalyticsRow[];
}

export interface FinancialAnalyticsResponse {
  store_id: string;
  timezone: string;
  currency: string;
  generated_at: string;
  period: PeriodWindowInfo;
  filters: ActiveFiltersInfo;
  filter_options: AnalyticsFilterOptions;

  verified_transaction_count: number;
  excluded_unverified_transaction_count: number;
  total_units_sold: number;
  zero_sale_products_count: number;
  active_catalog_products_count: number;

  kpis: KpiDeltaItem[];
  gross_profit_margin_pct: string | null;
  estimated_net_profit_margin_pct: string | null;
  prev_gross_profit_margin_pct: string | null;
  prev_estimated_net_profit_margin_pct: string | null;

  sales_trend: SalesTrendPoint[];
  product_sort: ProductSortMetric;
  top_products: ProductAnalyticsRow[];
  lowest_products: ProductAnalyticsRow[];
  product_comparison: ProductAnalyticsRow[];
  category_distribution: CategoryDistributionRow[];

  payments: PaymentAnalyticsSection;
  expenses: ExpenseAnalyticsSection;
  profitability: ProfitabilitySection;
  consignment: ConsignmentAnalyticsSection;

  has_unresolved_issues: boolean;
  warnings: DataQualityWarning[];
  operational_disclaimer: string;
}

export interface TransactionDrilldownItemRow {
  product_id: string;
  product_name: string;
  category: string;
  unit: string;
  quantity: number;
  unit_price: string;
  gross_amount: string;
  net_amount: string;
  item_source: string;
  store_owned_units: number;
  consignment_units: number;
}

export interface TransactionDrilldownRow {
  sale_id: string;
  transaction_number: string;
  timestamp: string;
  business_date: string;
  item_count: number;
  total_units: number;
  gross_sales: string;
  discount_amount: string;
  return_adjustment: string;
  net_sales: string;
  payment_method: string;
  payment_method_label: string;
  payment_status: string;
  transaction_status: string;
  input_source: string;
  included_in_revenue: boolean;
  stock_sources: string[];
  supplier_names: string[];
  items: TransactionDrilldownItemRow[];
}

export interface TransactionDrilldownListResponse {
  period_start: string;
  period_end: string;
  timezone: string;
  total: number;
  offset: number;
  limit: number;
  filtered_verified_net_sales: string;
  filtered_verified_gross_sales: string;
  filtered_verified_count: number;
  items: TransactionDrilldownRow[];
}

export interface FinancialAnalyticsQuery {
  mode?: AnalyticsPeriodMode;
  anchor_date?: string;
  period_start?: string;
  period_end?: string;
  monthly_granularity?: MonthlyGranularityOption;
  compare?: boolean;
  category?: string;
  product_id?: string;
  payment_method?: string;
  input_source?: InputSourceFilter;
  stock_source?: StockSourceFilter;
  supplier_id?: string;
  tx_status?: string;
  product_sort?: ProductSortMetric;
  include_zero_sales?: boolean;
  top_limit?: number;
}

export interface AnalyticsTransactionsQuery {
  mode?: AnalyticsPeriodMode;
  anchor_date?: string;
  period_start?: string;
  period_end?: string;
  monthly_granularity?: MonthlyGranularityOption;
  bucket_key?: string;
  category?: string;
  product_id?: string;
  payment_method?: string;
  input_source?: InputSourceFilter;
  stock_source?: StockSourceFilter;
  supplier_id?: string;
  tx_status?: string;
  search?: string;
  sort_by?: DrilldownSortBy;
  sort_order?: SortOrder;
  offset?: number;
  limit?: number;
}
