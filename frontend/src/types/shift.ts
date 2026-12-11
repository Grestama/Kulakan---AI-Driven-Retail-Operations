/**
 * Cashier Shift Management TypeScript contracts (/api/v1/shifts/*).
 */

import type { SaleRecord } from "@/types/pos";

export type ShiftStatus = "open" | "closed";

export interface CashierShiftRecord {
  id: string;
  store_id: string;
  cashier_id: string;
  cashier_name: string;
  shift_number: string;
  status: ShiftStatus;
  opened_at: string;
  closed_at: string | null;
  opening_cash: string;
  cash_sales_total: string;
  qris_sales_total: string;
  expected_cash: string | null;
  actual_cash: string | null;
  cash_variance: string | null;
  total_transactions_count: number;
  pending_transactions_count: number;
  opening_notes: string | null;
  closing_notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface CashierShiftDetailResponse {
  shift: CashierShiftRecord;
  sales: SaleRecord[];
}

export interface CashierShiftListResponse {
  items: CashierShiftRecord[];
  total: number;
  offset: number;
  limit: number;
}

export interface OpenShiftRequest {
  opening_cash: string;
  opening_notes?: string;
}

export interface CloseShiftRequest {
  actual_cash: string;
  closing_notes?: string;
}
