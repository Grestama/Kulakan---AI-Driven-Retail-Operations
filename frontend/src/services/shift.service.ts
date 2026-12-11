/**
 * Cashier Shift Management API service (/api/v1/shifts/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  CashierShiftDetailResponse,
  CashierShiftListResponse,
  CashierShiftRecord,
  CloseShiftRequest,
  OpenShiftRequest,
  ShiftStatus,
} from "@/types/shift";

export const shiftService = {
  async getCurrentShift(): Promise<CashierShiftRecord | null> {
    return apiClient.get<CashierShiftRecord | null>("/shifts/current");
  },

  async openShift(payload: OpenShiftRequest): Promise<CashierShiftRecord> {
    return apiClient.post<CashierShiftRecord>("/shifts/open", payload);
  },

  async closeShift(shiftId: string, payload: CloseShiftRequest): Promise<CashierShiftRecord> {
    return apiClient.post<CashierShiftRecord>(`/shifts/${shiftId}/close`, payload);
  },

  async listShifts(params?: {
    cashier_id?: string;
    status?: ShiftStatus;
    offset?: number;
    limit?: number;
  }): Promise<CashierShiftListResponse> {
    return apiClient.get<CashierShiftListResponse>("/shifts", { params });
  },

  async getShiftDetail(shiftId: string): Promise<CashierShiftDetailResponse> {
    return apiClient.get<CashierShiftDetailResponse>(`/shifts/${shiftId}`);
  },
};
