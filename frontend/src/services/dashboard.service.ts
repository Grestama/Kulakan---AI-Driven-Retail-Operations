/**
 * Phase 12 Operational Dashboard API service (/api/v1/dashboard/*).
 * Read-only integration prepared for Phase 14 dashboard implementation and Phase 13 verification.
 */

import { apiClient } from "@/lib/api/client";
import type {
  DashboardConsignmentSummaryResponse,
  DashboardExpirySummaryResponse,
  DashboardInventorySummaryResponse,
  DashboardOverviewResponse,
  DashboardPaymentSummaryResponse,
  DashboardPeriodQuery,
} from "@/types/dashboard";

export const dashboardService = {
  async getOverview(query?: DashboardPeriodQuery): Promise<DashboardOverviewResponse> {
    return apiClient.get<DashboardOverviewResponse>("/dashboard/overview", {
      params: query ? { ...query } : undefined,
    });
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
};
