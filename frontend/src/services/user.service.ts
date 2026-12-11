/**
 * User profile & account provisioning API service (/api/v1/users/*, /api/v1/health/*).
 */

import { apiClient } from "@/lib/api/client";
import type {
  AccountStatus,
  Permission,
  PermissionOverrides,
  ResetUserPasswordResponse,
  UserListResponse,
  UserProfile,
  UserRole,
} from "@/types/auth";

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
  }): Promise<UserListResponse> {
    return apiClient.get<UserListResponse>("/users", { params });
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
    permission_overrides?: { grant?: Permission[]; revoke?: Permission[] } | null;
  }): Promise<UserProfile> {
    return apiClient.post<UserProfile>("/users", payload);
  },

  async updateUserPermissions(
    userId: string,
    payload: PermissionOverrides,
  ): Promise<UserProfile> {
    return apiClient.patch<UserProfile>(`/users/${userId}/permissions`, payload);
  },

  async resetUserPassword(
    userId: string,
    payload?: { new_password?: string },
  ): Promise<ResetUserPasswordResponse> {
    return apiClient.post<ResetUserPasswordResponse>(`/users/${userId}/reset-password`, payload ?? {});
  },

  async updateUserRole(userId: string, role: UserRole): Promise<UserProfile> {
    return apiClient.patch<UserProfile>(`/users/${userId}/role`, { role });
  },

  async updateUserStatus(
    userId: string,
    payload: { account_status: AccountStatus; link_supplier_id?: string | null },
  ): Promise<UserProfile> {
    return apiClient.patch<UserProfile>(`/users/${userId}/status`, payload);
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
