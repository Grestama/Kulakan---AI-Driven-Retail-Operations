/**
 * Phase 2 Read-Only System Capabilities Service (/api/v1/system/capabilities).
 */

import { apiClient } from "@/lib/api/client";
import type { SystemCapabilitiesResponse } from "@/types/system";

export const systemService = {
  async getCapabilities(): Promise<SystemCapabilitiesResponse> {
    return apiClient.get<SystemCapabilitiesResponse>("/system/capabilities");
  },
};
