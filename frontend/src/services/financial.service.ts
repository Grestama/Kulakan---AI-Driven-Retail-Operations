/**
 * Financial Reporting, Operational Expenses, Supplier Settlement & Export API service
 * (/api/v1/financial/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  AnalyticsTransactionsQuery,
  CreateExpenseRequest,
  ExpenseCategory,
  ExpenseItem,
  ExpenseListResponse,
  ExpenseStatus,
  FinancialAnalyticsQuery,
  FinancialAnalyticsResponse,
  FinancialReportDetail,
  FinancialReportListResponse,
  FinancialReportStatus,
  FinancialReportType,
  PrepareFinancialReportRequest,
  ReportExportFormat,
  SettlementMethod,
  SettlementStatus,
  SupplierSettlementListResponse,
  SupplierSettlementStatement,
  TransactionDrilldownListResponse,
} from "@/types/financial";

export const financialService = {
  async getAnalytics(
    params?: FinancialAnalyticsQuery,
  ): Promise<FinancialAnalyticsResponse> {
    return apiClient.get<FinancialAnalyticsResponse>("/financial/analytics", {
      params: params as Record<string, string | number | boolean | undefined>,
    });
  },

  async listAnalyticsTransactions(
    params?: AnalyticsTransactionsQuery,
  ): Promise<TransactionDrilldownListResponse> {
    return apiClient.get<TransactionDrilldownListResponse>(
      "/financial/analytics/transactions",
      {
        params: params as Record<string, string | number | boolean | undefined>,
      },
    );
  },

  async exportAnalyticsBlob(
    format: ReportExportFormat,
    params?: Omit<FinancialAnalyticsQuery, "include_zero_sales" | "top_limit" | "tx_status">,
  ): Promise<{ blob: Blob; filename: string | null }> {
    const res = await apiClient.getBlob("/financial/analytics/export", {
      params: {
        format,
        ...(params as Record<string, string | number | boolean | undefined>),
      },
    });
    return { blob: res.blob, filename: res.filename };
  },

  async listReports(params?: {
    report_type?: FinancialReportType;
    status?: FinancialReportStatus;
    period_start?: string;
    period_end?: string;
    offset?: number;
    limit?: number;
  }): Promise<FinancialReportListResponse> {
    return apiClient.get<FinancialReportListResponse>("/financial/reports", { params });
  },

  async getReport(reportId: string): Promise<FinancialReportDetail> {
    return apiClient.get<FinancialReportDetail>(`/financial/reports/${reportId}`);
  },

  async prepareReport(payload: PrepareFinancialReportRequest): Promise<FinancialReportDetail> {
    return apiClient.post<FinancialReportDetail>("/financial/reports", payload);
  },

  async refreshReport(reportId: string): Promise<FinancialReportDetail> {
    return apiClient.post<FinancialReportDetail>(`/financial/reports/${reportId}/refresh`);
  },

  async submitForApproval(reportId: string): Promise<FinancialReportDetail> {
    return apiClient.post<FinancialReportDetail>(`/financial/reports/${reportId}/submit`);
  },

  async approveReport(
    reportId: string,
    payload: { approval_note?: string; acknowledge_unresolved_warnings?: boolean },
  ): Promise<FinancialReportDetail> {
    return apiClient.post<FinancialReportDetail>(`/financial/reports/${reportId}/approve`, payload);
  },

  async reviseReport(reportId: string, reason: string): Promise<FinancialReportDetail> {
    return apiClient.post<FinancialReportDetail>(`/financial/reports/${reportId}/revise`, {
      reason,
    });
  },

  async exportReportBlob(
    reportId: string,
    format: ReportExportFormat,
  ): Promise<{ blob: Blob; filename: string | null }> {
    const res = await apiClient.getBlob(`/financial/reports/${reportId}/export`, {
      params: { format },
    });
    return { blob: res.blob, filename: res.filename };
  },

  async listExpenses(params?: {
    category?: ExpenseCategory;
    status?: ExpenseStatus;
    period_start?: string;
    period_end?: string;
    offset?: number;
    limit?: number;
  }): Promise<ExpenseListResponse> {
    return apiClient.get<ExpenseListResponse>("/financial/expenses", { params });
  },

  async createExpense(payload: CreateExpenseRequest): Promise<ExpenseItem> {
    return apiClient.post<ExpenseItem>("/financial/expenses", payload);
  },

  async createExpenseFromOcr(
    ocrDocumentId: string,
    payload: {
      category: ExpenseCategory;
      payment_method?: "cash" | "bank_transfer" | "qris" | "e_wallet" | "other";
      description?: string;
      expense_date_override?: string;
      notes?: string;
      idempotency_key?: string;
    },
  ): Promise<ExpenseItem> {
    return apiClient.post<ExpenseItem>(
      `/financial/expenses/from-ocr/${ocrDocumentId}`,
      payload,
    );
  },

  async voidExpense(expenseId: string, reason: string): Promise<ExpenseItem> {
    return apiClient.post<ExpenseItem>(`/financial/expenses/${expenseId}/void`, { reason });
  },

  async listSettlements(params?: {
    supplier_id?: string;
    financial_report_id?: string;
    status?: SettlementStatus;
    offset?: number;
    limit?: number;
  }): Promise<SupplierSettlementListResponse> {
    return apiClient.get<SupplierSettlementListResponse>("/financial/settlements", { params });
  },

  async markSettlementSettled(
    statementId: string,
    payload: {
      settlement_method: SettlementMethod;
      settlement_reference?: string;
      settlement_note?: string;
    },
  ): Promise<SupplierSettlementStatement> {
    return apiClient.post<SupplierSettlementStatement>(
      `/financial/settlements/${statementId}/settle`,
      payload,
    );
  },

  async markSettlementDisputed(
    statementId: string,
    reason: string,
  ): Promise<SupplierSettlementStatement> {
    return apiClient.post<SupplierSettlementStatement>(
      `/financial/settlements/${statementId}/dispute`,
      { reason },
    );
  },
};
