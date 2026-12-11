/**
 * Phase 3 Purchase API service (/api/v1/purchases/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  CreateManualPurchaseRequest,
  PostPurchaseToInventoryRequest,
  PurchaseListResponse,
  PurchaseRecord,
  PurchaseStatus,
} from "@/types/purchase";

export const purchaseService = {
  async listPurchases(params?: {
    status?: PurchaseStatus;
    supplier_id?: string;
    offset?: number;
    limit?: number;
  }): Promise<PurchaseListResponse> {
    return apiClient.get<PurchaseListResponse>("/purchases", { params });
  },

  async getPurchase(purchaseId: string): Promise<PurchaseRecord> {
    return apiClient.get<PurchaseRecord>(`/purchases/${purchaseId}`);
  },

  async createPurchase(
    payload: CreateManualPurchaseRequest,
    idempotencyKey?: string,
  ): Promise<PurchaseRecord> {
    const headers: Record<string, string> = {};
    if (idempotencyKey) {
      headers["Idempotency-Key"] = idempotencyKey;
    }
    return apiClient.post<PurchaseRecord>("/purchases", payload, { headers });
  },

  async postToInventory(
    purchaseId: string,
    payload?: PostPurchaseToInventoryRequest,
  ): Promise<PurchaseRecord> {
    return apiClient.post<PurchaseRecord>(
      `/purchases/${purchaseId}/post-to-inventory`,
      payload ?? {},
    );
  },

  async cancelPurchase(purchaseId: string, reason: string): Promise<PurchaseRecord> {
    return apiClient.post<PurchaseRecord>(`/purchases/${purchaseId}/cancel`, { reason });
  },
};
