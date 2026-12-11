/**
 * Phase 12 Operational Dashboard API service (/api/v1/dashboard/*).
 * Read-only integration prepared for Phase 14 dashboard implementation and Phase 13 verification.
 */

import { apiClient } from "@/lib/api/client";
import type {
  AdminDashboardOverviewResponse,
  CashierDashboardOverviewResponse,
  DashboardConsignmentSummaryResponse,
  DashboardExpirySummaryResponse,
  DashboardInventorySummaryResponse,
  DashboardOverviewResponse,
  DashboardPaymentSummaryResponse,
  DashboardPeriodQuery,
} from "@/types/dashboard";
import type { KitchenOperationalSummaryResponse } from "@/types/kitchen";
import type { ProcurementDashboardSummaryResponse } from "@/types/procurement";

export const dashboardService = {
  async getOverview(query?: DashboardPeriodQuery): Promise<DashboardOverviewResponse> {
    return apiClient.get<DashboardOverviewResponse>("/dashboard/overview", {
      params: query ? { ...query } : undefined,
    });
  },

  async getAdminOverview(): Promise<AdminDashboardOverviewResponse> {
    return apiClient.get<AdminDashboardOverviewResponse>("/dashboard/admin-overview");
  },

  async getCashierOverview(): Promise<CashierDashboardOverviewResponse> {
    return apiClient.get<CashierDashboardOverviewResponse>("/dashboard/cashier-overview");
  },

  async getInventorySummary(params?: {
    offset?: number;
    limit?: number;
    low_stock_only?: boolean;
  }): Promise<DashboardInventorySummaryResponse> {
    return apiClient.get<DashboardInventorySummaryResponse>("/dashboard/inventory-summary", {
      params,
    });
  },

  async getExpirySummary(params?: {
    offset?: number;
    limit?: number;
  }): Promise<DashboardExpirySummaryResponse> {
    return apiClient.get<DashboardExpirySummaryResponse>("/dashboard/expiry-summary", {
      params,
    });
  },

  async getConsignmentSummary(
    query?: DashboardPeriodQuery & { offset?: number; limit?: number },
  ): Promise<DashboardConsignmentSummaryResponse> {
    return apiClient.get<DashboardConsignmentSummaryResponse>("/dashboard/consignment-summary", {
      params: query ? { ...query } : undefined,
    });
  },

  async getPaymentSummary(query?: DashboardPeriodQuery): Promise<DashboardPaymentSummaryResponse> {
    return apiClient.get<DashboardPaymentSummaryResponse>("/dashboard/payment-summary", {
      params: query ? { ...query } : undefined,
    });
  },

  async getKitchenSummary(
    query?: DashboardPeriodQuery,
  ): Promise<KitchenOperationalSummaryResponse> {
    return apiClient.get<KitchenOperationalSummaryResponse>("/dashboard/kitchen-summary", {
      params: query ? { ...query } : undefined,
    });
  },

  async getProcurementSummary(): Promise<ProcurementDashboardSummaryResponse> {
    return apiClient.get<ProcurementDashboardSummaryResponse>("/dashboard/procurement-summary");
  },
};
