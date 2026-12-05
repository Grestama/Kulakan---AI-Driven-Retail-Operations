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
