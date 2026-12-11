/**
 * Owner-only BYO-Merchant Midtrans payment gateway settings service
 * (/api/v1/settings/payment-gateway/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  MidtransEnvironment,
  StorePaymentGatewaySettingsResponse,
  TestMidtransConnectionResponse,
  UpsertMidtransConfigRequest,
} from "@/types/paymentConfig";

export const paymentConfigService = {
  async getSettings(): Promise<StorePaymentGatewaySettingsResponse> {
    return apiClient.get<StorePaymentGatewaySettingsResponse>("/settings/payment-gateway");
  },

  async upsertSlot(
    environment: MidtransEnvironment,
    payload: UpsertMidtransConfigRequest,
  ): Promise<StorePaymentGatewaySettingsResponse> {
    return apiClient.put<StorePaymentGatewaySettingsResponse>(
      `/settings/payment-gateway/${environment}`,
      payload,
    );
  },

  async testConnection(environment: MidtransEnvironment): Promise<TestMidtransConnectionResponse> {
    return apiClient.post<TestMidtransConnectionResponse>(
      `/settings/payment-gateway/${environment}/test`,
    );
  },

  async setActiveEnvironment(
    activeEnvironment: MidtransEnvironment | null,
  ): Promise<StorePaymentGatewaySettingsResponse> {
    return apiClient.post<StorePaymentGatewaySettingsResponse>(
      "/settings/payment-gateway/active-environment",
      { active_environment: activeEnvironment },
    );
  },

  async revokeSlot(
    environment: MidtransEnvironment,
  ): Promise<StorePaymentGatewaySettingsResponse> {
    return apiClient.delete<StorePaymentGatewaySettingsResponse>(
      `/settings/payment-gateway/${environment}`,
    );
  },
};
