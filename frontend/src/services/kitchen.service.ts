/**
 * Phase 6 Kitchen Operations API service:
 * /api/v1/recipes, /api/v1/consumption, /api/v1/waste, /api/v1/stock-counts
 */

import { apiClient } from "@/lib/api/client";
import type {
  CreateRecipePayload,
  KitchenWasteItem,
  KitchenWasteListResponse,
  MenuRecipeOverviewResponse,
  RecipeItem,
  RecipeListResponse,
  RecordWastePayload,
  SaleConsumptionListResponse,
  StockCountSessionItem,
  StockCountSessionListResponse,
} from "@/types/kitchen";

export const kitchenService = {
  async getRecipeOverview(params?: { search?: string }): Promise<MenuRecipeOverviewResponse> {
    return apiClient.get<MenuRecipeOverviewResponse>("/recipes/overview", { params });
  },

  async listRecipes(params?: {
    menu_product_id?: string;
    status?: string;
    limit?: number;
  }): Promise<RecipeListResponse> {
    return apiClient.get<RecipeListResponse>("/recipes", { params });
  },

  async createRecipe(payload: CreateRecipePayload): Promise<RecipeItem> {
    return apiClient.post<RecipeItem>("/recipes", payload);
  },

  async activateRecipe(recipeId: string): Promise<RecipeItem> {
    return apiClient.post<RecipeItem>(`/recipes/${recipeId}/activate`, {});
  },

  async listConsumptions(params?: {
    status?: string;
    limit?: number;
  }): Promise<SaleConsumptionListResponse> {
    return apiClient.get<SaleConsumptionListResponse>("/consumption", { params });
  },

  async retryConsumption(saleId: string): Promise<unknown> {
    return apiClient.post(`/consumption/sales/${saleId}/retry`, {});
  },

  async listWaste(params?: { limit?: number }): Promise<KitchenWasteListResponse> {
    return apiClient.get<KitchenWasteListResponse>("/waste", { params });
  },

  async recordWaste(payload: RecordWastePayload): Promise<KitchenWasteItem> {
    return apiClient.post<KitchenWasteItem>("/waste", payload);
  },

  async listStockCounts(params?: { limit?: number }): Promise<StockCountSessionListResponse> {
    return apiClient.get<StockCountSessionListResponse>("/stock-counts", { params });
  },

  async createStockCount(payload: {
    count_date?: string;
    notes?: string;
  }): Promise<StockCountSessionItem> {
    return apiClient.post<StockCountSessionItem>("/stock-counts", payload);
  },

  async updateStockCountItems(
    sessionId: string,
    items: Array<{ item_id: string; physical_closing_stock: number; variance_reason?: string }>,
  ): Promise<StockCountSessionItem> {
    return apiClient.patch<StockCountSessionItem>(`/stock-counts/${sessionId}/items`, {
      items,
    });
  },

  async approveStockCount(sessionId: string): Promise<StockCountSessionItem> {
    return apiClient.post<StockCountSessionItem>(`/stock-counts/${sessionId}/approve`, {});
  },
};
