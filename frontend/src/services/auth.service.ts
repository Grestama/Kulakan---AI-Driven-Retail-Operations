/**
 * Authentication API service integrating with Phase 3 FastAPI endpoints (/api/v1/auth/*).
 */

import { apiClient, performSilentTokenRefresh } from "@/lib/api/client";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import type {
  AuthenticatedUser,
  AuthTokenResponse,
  LoginRequest,
  LogoutResponse,
} from "@/types/auth";

export const authService = {
  async login(credentials: LoginRequest): Promise<AuthTokenResponse> {
    const data = await apiClient.post<AuthTokenResponse>("/auth/login", credentials, {
      auth: false,
      includeCredentials: true,
      retryOnUnauthorized: false,
    });
    setAccessToken(data.access_token, data.expires_in);
    return data;
  },

  async refreshSession(): Promise<AuthTokenResponse | null> {
    return performSilentTokenRefresh();
  },

  async getCurrentUser(): Promise<AuthenticatedUser> {
    return apiClient.get<AuthenticatedUser>("/auth/me", {
      auth: true,
      retryOnUnauthorized: true,
    });
  },

  async logout(): Promise<LogoutResponse | null> {
    try {
      return await apiClient.post<LogoutResponse>("/auth/logout", undefined, {
        auth: true,
        includeCredentials: true,
        includeCsrf: true,
        retryOnUnauthorized: false,
      });
    } finally {
      clearAccessToken();
    }
  },
};
