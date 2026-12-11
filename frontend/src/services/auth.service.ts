/**
 * Authentication API service integrating with FastAPI endpoints (/api/v1/auth/*),
 * including Phase 14 Google OpenID Connect (OIDC), onboarding, account linking & profile.
 */

import { apiClient, performSilentTokenRefresh } from "@/lib/api/client";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { env } from "@/lib/config/env";
import type {
  AccountProfile,
  AuthenticatedUser,
  AuthTokenResponse,
  GoogleActivateSupplierRequest,
  GoogleAuthConfigResponse,
  GoogleAuthOutcomeResponse,
  GoogleLinkExistingRequest,
  GoogleOnboardSupplierRequest,
  GoogleOnboardUmkmRequest,
  GoogleVerifyRequest,
  LoginRequest,
  LogoutResponse,
  RegisterSupplierRequest,
  RegisterUmkmRequest,
  SupplierRegisterResponse,
  UserSessionListResponse,
} from "@/types/auth";

function syncAuthenticatedOutcome(data: GoogleAuthOutcomeResponse): GoogleAuthOutcomeResponse {
  if (data.outcome === "authenticated" && data.access_token && data.expires_in) {
    setAccessToken(data.access_token, data.expires_in);
  }
  return data;
}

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

  async registerUmkm(payload: RegisterUmkmRequest): Promise<AuthTokenResponse> {
    const data = await apiClient.post<AuthTokenResponse>("/auth/register", payload, {
      auth: false,
      includeCredentials: true,
      retryOnUnauthorized: false,
    });
    setAccessToken(data.access_token, data.expires_in);
    return data;
  },

  async registerSupplier(payload: RegisterSupplierRequest): Promise<SupplierRegisterResponse> {
    const data = await apiClient.post<SupplierRegisterResponse>("/auth/register/supplier", payload, {
      auth: false,
      includeCredentials: true,
      retryOnUnauthorized: false,
    });
    if (data.outcome === "authenticated" && data.access_token && data.expires_in) {
      setAccessToken(data.access_token, data.expires_in);
    }
    return data;
  },

  async getGoogleConfig(): Promise<GoogleAuthConfigResponse> {
    return apiClient.get<GoogleAuthConfigResponse>("/auth/google/config", {
      auth: false,
      retryOnUnauthorized: false,
    });
  },

  buildGoogleRedirectStartUrl(params?: {
    next?: string | null;
    qrCode?: string | null;
    activationToken?: string | null;
  }): string {
    const search = new URLSearchParams();
    if (params?.next) {
      search.set("next", params.next);
    }
    if (params?.qrCode) {
      search.set("qr_code", params.qrCode);
    }
    if (params?.activationToken) {
      search.set("activation_token", params.activationToken);
    }
    const qs = search.toString();
    return `${env.apiBaseUrl}/auth/google/start${qs ? `?${qs}` : ""}`;
  },

  async verifyGoogleIdToken(payload: GoogleVerifyRequest): Promise<GoogleAuthOutcomeResponse> {
    const data = await apiClient.post<GoogleAuthOutcomeResponse>("/auth/google/verify", payload, {
      auth: false,
      includeCredentials: true,
      retryOnUnauthorized: false,
    });
    return syncAuthenticatedOutcome(data);
  },

  async linkExistingGoogleAccount(
    payload: GoogleLinkExistingRequest,
  ): Promise<GoogleAuthOutcomeResponse> {
    const data = await apiClient.post<GoogleAuthOutcomeResponse>(
      "/auth/google/link-existing",
      payload,
      {
        auth: false,
        includeCredentials: true,
        retryOnUnauthorized: false,
      },
    );
    return syncAuthenticatedOutcome(data);
  },

  async onboardGoogleUmkm(payload: GoogleOnboardUmkmRequest): Promise<GoogleAuthOutcomeResponse> {
    const data = await apiClient.post<GoogleAuthOutcomeResponse>(
      "/auth/google/onboarding/umkm",
      payload,
      {
        auth: false,
        includeCredentials: true,
        retryOnUnauthorized: false,
      },
    );
    return syncAuthenticatedOutcome(data);
  },

  async onboardGoogleSupplier(
    payload: GoogleOnboardSupplierRequest,
  ): Promise<GoogleAuthOutcomeResponse> {
    const data = await apiClient.post<GoogleAuthOutcomeResponse>(
      "/auth/google/onboarding/supplier",
      payload,
      {
        auth: false,
        includeCredentials: true,
        retryOnUnauthorized: false,
      },
    );
    return syncAuthenticatedOutcome(data);
  },

  async activateGoogleSupplier(
    payload: GoogleActivateSupplierRequest,
  ): Promise<GoogleAuthOutcomeResponse> {
    const data = await apiClient.post<GoogleAuthOutcomeResponse>(
      "/auth/google/activate-supplier",
      payload,
      {
        auth: false,
        includeCredentials: true,
        retryOnUnauthorized: false,
      },
    );
    return syncAuthenticatedOutcome(data);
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

  async getMyAccountProfile(): Promise<AccountProfile> {
    return apiClient.get<AccountProfile>("/auth/me/profile", {
      auth: true,
      retryOnUnauthorized: true,
    });
  },

  async updateMyAccountProfile(fullName: string): Promise<AccountProfile> {
    return apiClient.patch<AccountProfile>(
      "/auth/me/profile",
      { full_name: fullName },
      { auth: true, retryOnUnauthorized: true },
    );
  },

  async linkGoogleToCurrentUser(idToken: string, nonce?: string): Promise<AccountProfile> {
    return apiClient.post<AccountProfile>(
      "/auth/me/identities/google",
      { id_token: idToken, ...(nonce ? { nonce } : {}) },
      { auth: true, retryOnUnauthorized: true },
    );
  },

  async listMySessions(): Promise<UserSessionListResponse> {
    return apiClient.get<UserSessionListResponse>("/auth/me/sessions", {
      auth: true,
      retryOnUnauthorized: true,
    });
  },

  async revokeMySession(sessionId: string): Promise<LogoutResponse> {
    return apiClient.post<LogoutResponse>(`/auth/me/sessions/${sessionId}/revoke`, undefined, {
      auth: true,
      includeCredentials: true,
      retryOnUnauthorized: false,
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
