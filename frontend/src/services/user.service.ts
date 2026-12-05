/**
 * User profile & account provisioning API service (/api/v1/users/*, /api/v1/health/*).
 */

import { apiClient } from "@/lib/api/client";
import type { PaginatedResponse, UserProfile, UserRole } from "@/types/auth";

export interface HealthReadyResponse {
  status: string;
  service?: string;
  checks?: { database?: { status: string; latency_ms?: number | null } };
}

export const userService = {
  async listUsers(params?: {
    offset?: number;
    limit?: number;
    role?: string;
    is_active?: boolean;
  }): Promise<PaginatedResponse<UserProfile>> {
    return apiClient.get<PaginatedResponse<UserProfile>>("/users", { params });
  },

  async getUser(userId: string): Promise<UserProfile> {
    return apiClient.get<UserProfile>(`/users/${userId}`);
  },

  async createUser(payload: {
    email: string;
    full_name: string;
    password: string;
    role: UserRole;
    store_id?: string | null;
  }): Promise<UserProfile> {
    return apiClient.post<UserProfile>("/users", payload);
  },

  async updateUserRole(userId: string, role: UserRole): Promise<UserProfile> {
    return apiClient.patch<UserProfile>(`/users/${userId}/role`, { role });
  },

  async deactivateUser(userId: string): Promise<UserProfile> {
    return apiClient.post<UserProfile>(`/users/${userId}/deactivate`);
  },

  async getHealthReady(): Promise<HealthReadyResponse> {
    return apiClient.get<HealthReadyResponse>("/health/ready", {
      auth: false,
      retryOnUnauthorized: false,
    });
  },
};
