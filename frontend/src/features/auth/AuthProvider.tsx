"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { subscribeUnauthorized } from "@/lib/api/client";
import {
  clearAccessToken,
  getAccessToken,
  hasCsrfSessionHint,
} from "@/lib/auth/session-store";
import { authService } from "@/services/auth.service";
import type { AuthenticatedUser, LoginRequest } from "@/types/auth";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface AuthContextValue {
  status: AuthStatus;
  user: AuthenticatedUser | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  didExplicitLogout: boolean;
  sessionNotice: string | null;
  clearSessionNotice: () => void;
  login: (credentials: LoginRequest) => Promise<AuthenticatedUser>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<AuthenticatedUser | null>;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [status, setStatus] = React.useState<AuthStatus>("loading");
  const [user, setUser] = React.useState<AuthenticatedUser | null>(null);
  const [didExplicitLogout, setDidExplicitLogout] = React.useState(false);
  const [sessionNotice, setSessionNotice] = React.useState<string | null>(null);

  const restoreSession = React.useCallback(async () => {
    setStatus("loading");
    try {
      // Case 1: Valid in-memory token already loaded during this browser session
      if (getAccessToken()) {
        const profile = await authService.getCurrentUser();
        setUser(profile);
        setStatus("authenticated");
        return;
      }

      // Case 2: Page reloaded — restore via backend HttpOnly refresh cookie + CSRF double-submit
      if (hasCsrfSessionHint()) {
        const refreshed = await authService.refreshSession();
        if (refreshed?.user) {
          setUser(refreshed.user);
          setStatus("authenticated");
          return;
        }
      }

      clearAccessToken();
      setUser(null);
      setStatus("unauthenticated");
    } catch {
      clearAccessToken();
      setUser(null);
      setStatus("unauthenticated");
    }
  }, []);

  React.useEffect(() => {
    void restoreSession();
  }, [restoreSession]);

  React.useEffect(() => {
    return subscribeUnauthorized(() => {
      clearAccessToken();
      setUser(null);
      setStatus("unauthenticated");
      setSessionNotice("Sesi Anda telah berakhir. Silakan masuk kembali untuk melanjutkan.");
      router.replace("/login?reason=session_expired");
    });
  }, [router]);

  const login = React.useCallback(async (credentials: LoginRequest): Promise<AuthenticatedUser> => {
    const response = await authService.login(credentials);
    setDidExplicitLogout(false);
    setUser(response.user);
    setStatus("authenticated");
    setSessionNotice(null);
    return response.user;
  }, []);

  const logout = React.useCallback(async (): Promise<void> => {
    setDidExplicitLogout(true);
    try {
      await authService.logout();
    } catch {
      // Even if network/session is already revoked, guarantee local state is cleared
      clearAccessToken();
    } finally {
      setUser(null);
      setStatus("unauthenticated");
      setSessionNotice(null);
      router.replace("/login");
    }
  }, [router]);

  const refreshUser = React.useCallback(async (): Promise<AuthenticatedUser | null> => {
    try {
      const profile = await authService.getCurrentUser();
      setUser(profile);
      setStatus("authenticated");
      return profile;
    } catch {
      return null;
    }
  }, []);

  const clearSessionNotice = React.useCallback(() => {
    setSessionNotice(null);
  }, []);

  const value = React.useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      isAuthenticated: status === "authenticated" && user !== null,
      isLoading: status === "loading",
      didExplicitLogout,
      sessionNotice,
      clearSessionNotice,
      login,
      logout,
      refreshUser,
    }),
    [status, user, didExplicitLogout, sessionNotice, clearSessionNotice, login, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
