/**
 * Phase 7 Procurement Intelligence API service (/api/v1/procurement/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  BelanjaBesokCapacityResponse,
  DailyPrioritiesResponse,
  DailySummaryTemplateResponse,
  ForecastingReadinessResponse,
  PriceAlertListResponse,
  PriceAlertStatus,
  PriceChangeAlertItem,
  ProcurementDashboardSummaryResponse,
  RestockRecommendationsResponse,
  ShoppingListCollectionResponse,
  ShoppingListRecord,
  ShoppingListStatus,
  ShoppingListWhatsAppShareResponse,
} from "@/types/procurement";

export const procurementService = {
  async getRecommendations(params?: {
    only_needed?: boolean;
  }): Promise<RestockRecommendationsResponse> {
    return apiClient.get<RestockRecommendationsResponse>("/procurement/recommendations", {
      params,
    });
  },

  async listShoppingLists(params?: {
    status?: ShoppingListStatus;
  }): Promise<ShoppingListCollectionResponse> {
    return apiClient.get<ShoppingListCollectionResponse>("/procurement/shopping-lists", {
      params,
    });
  },

  async createShoppingList(payload: {
    title: string;
    planned_for_date?: string | null;
    notes?: string | null;
    from_recommendations?: boolean;
  }): Promise<ShoppingListRecord> {
    return apiClient.post<ShoppingListRecord>("/procurement/shopping-lists", payload);
  },

  async updateShoppingListStatus(
    listId: string,
    status: ShoppingListStatus,
  ): Promise<ShoppingListRecord> {
    return apiClient.patch<ShoppingListRecord>(`/procurement/shopping-lists/${listId}`, {
      status,
    });
  },

  async listPriceAlerts(params?: {
    status?: PriceAlertStatus;
  }): Promise<PriceAlertListResponse> {
    return apiClient.get<PriceAlertListResponse>("/procurement/price-alerts", { params });
  },

  async evaluatePriceAlerts(): Promise<PriceAlertListResponse> {
    return apiClient.post<PriceAlertListResponse>("/procurement/price-alerts/evaluate", {});
  },

  async updatePriceAlertStatus(
    alertId: string,
    status: PriceAlertStatus,
    note?: string,
  ): Promise<PriceChangeAlertItem> {
    return apiClient.patch<PriceChangeAlertItem>(`/procurement/price-alerts/${alertId}`, {
      status,
      note,
    });
  },

  async getBelanjaBesokCapacity(): Promise<BelanjaBesokCapacityResponse> {
    return apiClient.get<BelanjaBesokCapacityResponse>("/procurement/belanja-besok-capacity");
  },

  async getForecastingReadiness(): Promise<ForecastingReadinessResponse> {
    return apiClient.get<ForecastingReadinessResponse>("/procurement/forecasting-readiness");
  },

  async getSummary(): Promise<ProcurementDashboardSummaryResponse> {
    return apiClient.get<ProcurementDashboardSummaryResponse>("/procurement/summary");
  },

  async getDailyPriorities(params?: {
    as_of_date?: string;
    target_date?: string;
  }): Promise<DailyPrioritiesResponse> {
    return apiClient.get<DailyPrioritiesResponse>("/procurement/daily-priorities", { params });
  },

  async getDailySummary(params?: {
    as_of_date?: string;
    target_date?: string;
  }): Promise<DailySummaryTemplateResponse> {
    return apiClient.get<DailySummaryTemplateResponse>("/procurement/daily-summary", { params });
  },

  async getShoppingListWhatsAppShare(
    listId: string,
    phone?: string,
  ): Promise<ShoppingListWhatsAppShareResponse> {
    return apiClient.get<ShoppingListWhatsAppShareResponse>(
      `/procurement/shopping-lists/${listId}/whatsapp-share`,
      { params: phone ? { phone } : undefined },
    );
  },
};
