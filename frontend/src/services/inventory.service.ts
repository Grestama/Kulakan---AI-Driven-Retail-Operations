/**
 * Inventory, Batch FEFO, Expiry & Stock Movement API service (/api/v1/inventory/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  BatchSourceType,
  BatchStatus,
  CreateStoreOwnedBatchRequest,
  FEFOPlanResponse,
  InspectBatchExpiryRequest,
  InventoryAdjustmentRequest,
  InventoryBatchDetailResponse,
  InventoryBatchItem,
  InventoryBatchListResponse,
  InventorySettingsResponse,
  StockMovementItem,
  StockMovementListResponse,
  StockMovementType,
} from "@/types/inventory";

export const inventoryService = {
  async listBatches(params?: {
    product_id?: string;
    supplier_id?: string;
    source_type?: BatchSourceType;
    status?: BatchStatus;
    include_depleted?: boolean;
    offset?: number;
    limit?: number;
  }): Promise<InventoryBatchListResponse> {
    return apiClient.get<InventoryBatchListResponse>("/inventory/batches", { params });
  },

  async getBatch(batchId: string): Promise<InventoryBatchDetailResponse> {
    return apiClient.get<InventoryBatchDetailResponse>(`/inventory/batches/${batchId}`);
  },

  async createStoreOwnedBatch(payload: CreateStoreOwnedBatchRequest): Promise<InventoryBatchItem> {
    return apiClient.post<InventoryBatchItem>("/inventory/batches", payload);
  },

  async inspectBatchExpiry(
    batchId: string,
    payload: InspectBatchExpiryRequest,
  ): Promise<InventoryBatchItem> {
    return apiClient.post<InventoryBatchItem>(
      `/inventory/batches/${batchId}/inspect-expiry`,
      payload,
    );
  },

  async listNearExpiry(params?: {
    offset?: number;
    limit?: number;
  }): Promise<InventoryBatchListResponse> {
    return apiClient.get<InventoryBatchListResponse>("/inventory/expiry/near", { params });
  },

  async listExpired(params?: {
    offset?: number;
    limit?: number;
  }): Promise<InventoryBatchListResponse> {
    return apiClient.get<InventoryBatchListResponse>("/inventory/expiry/expired", { params });
  },

  async listMovements(params?: {
    product_id?: string;
    batch_id?: string;
    movement_type?: StockMovementType;
    offset?: number;
    limit?: number;
  }): Promise<StockMovementListResponse> {
    return apiClient.get<StockMovementListResponse>("/inventory/movements", { params });
  },

  async createAdjustment(payload: InventoryAdjustmentRequest): Promise<StockMovementItem> {
    return apiClient.post<StockMovementItem>("/inventory/adjustments", payload);
  },

  async planFEFO(productId: string, quantity: number): Promise<FEFOPlanResponse> {
    return apiClient.post<FEFOPlanResponse>("/inventory/fefo/plan", {
      product_id: productId,
      quantity,
    });
  },

  async getSettings(): Promise<InventorySettingsResponse> {
    return apiClient.get<InventorySettingsResponse>("/inventory/settings");
  },
};
