/**
 * Phase 12-14 Jejak Nota Traceability, Store Business Profile & Daily Expiry Scheduler API client.
 */

import { apiClient } from "@/lib/api/client";
import type {
  DailyExpirySchedulerStatusResponse,
  EvidenceTraceResponse,
  EvidenceTraceSourceType,
  StoreBusinessProfileResponse,
} from "@/types/traceability";

const SOURCE_PATH_MAP: Record<EvidenceTraceSourceType, string> = {
  batch: "/traceability/batches",
  notification: "/traceability/notifications",
  price_alert: "/traceability/price-alerts",
  purchase: "/traceability/purchases",
};

export const traceabilityService = {
  async fetchTrace(
    sourceType: EvidenceTraceSourceType,
    sourceId: string,
  ): Promise<EvidenceTraceResponse> {
    return apiClient.get<EvidenceTraceResponse>(`${SOURCE_PATH_MAP[sourceType]}/${sourceId}`);
  },

  async getStoreProfile(): Promise<StoreBusinessProfileResponse> {
    return apiClient.get<StoreBusinessProfileResponse>("/settings/profile");
  },

  async updateStoreProfile(payload: {
    business_type?: "culinary" | "retail_consignment" | "hybrid";
    consignment_enabled?: boolean;
    expiry_usable_until_policy?: "inclusive_expiry_date" | "strict_before_expiry";
  }): Promise<StoreBusinessProfileResponse> {
    return apiClient.put<StoreBusinessProfileResponse>("/settings/profile", payload);
  },

  async getExpirySchedulerStatus(): Promise<DailyExpirySchedulerStatusResponse> {
    return apiClient.get<DailyExpirySchedulerStatusResponse>("/notifications/scheduler-status");
  },
};
