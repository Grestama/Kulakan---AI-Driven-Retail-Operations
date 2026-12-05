/**
 * In-memory access token storage & double-submit CSRF cookie reader.
 *
 * Security decision (Phase 13 Step 5.3):
 * - JWT access tokens are kept EXCLUSIVELY in JavaScript memory (never in localStorage
 *   or sessionStorage) to minimize XSS token exfiltration exposure.
 * - Persistent session continuity across page reloads relies strictly on the backend's
 *   HttpOnly, SameSite=Lax `kulakan_refresh_token` cookie rotated via POST /api/v1/auth/refresh
 *   together with the readable double-submit `kulakan_csrf_token` cookie + `X-CSRF-Token` header.
 */

import { env } from "@/lib/config/env";

let inMemoryAccessToken: string | null = null;
let accessTokenExpiresAtMs: number | null = null;

export function getAccessToken(): string | null {
  if (!inMemoryAccessToken) {
    return null;
  }
  if (accessTokenExpiresAtMs !== null && Date.now() >= accessTokenExpiresAtMs) {
    return null;
  }
  return inMemoryAccessToken;
}

export function setAccessToken(token: string, expiresInSeconds: number): void {
  inMemoryAccessToken = token;
  // Refresh slightly ahead of server expiration (5s safety buffer)
  const safeTtlMs = Math.max(0, (expiresInSeconds - 5) * 1000);
  accessTokenExpiresAtMs = Date.now() + safeTtlMs;
}

export function clearAccessToken(): void {
  inMemoryAccessToken = null;
  accessTokenExpiresAtMs = null;
}

export function getCsrfTokenFromCookie(cookieName = env.csrfCookieName): string | null {
  if (typeof document === "undefined" || !document.cookie) {
    return null;
  }
  const cookies = document.cookie.split(";");
  for (const part of cookies) {
    const trimmed = part.trim();
    const eqIndex = trimmed.indexOf("=");
    if (eqIndex <= 0) {
      continue;
    }
    const name = trimmed.slice(0, eqIndex).trim();
    if (name === cookieName) {
      const rawValue = trimmed.slice(eqIndex + 1).trim();
      try {
        return decodeURIComponent(rawValue);
      } catch {
        return rawValue;
      }
    }
  }
  return null;
}

export function hasCsrfSessionHint(): boolean {
  return Boolean(getCsrfTokenFromCookie());
}
