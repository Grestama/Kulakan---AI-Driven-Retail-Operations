/**
 * Centralized public frontend environment configuration.
 *
 * Security invariant: ONLY `NEXT_PUBLIC_*` variables are ever read here.
 * Backend secrets (database credentials, Supabase service role, Midtrans server key,
 * JWT secret) must NEVER be introduced into browser-exposed environment variables.
 */

export type PublicAppEnv = "development" | "staging" | "production" | "test";

export interface PublicAppConfig {
  readonly appName: string;
  readonly appEnv: PublicAppEnv;
  readonly apiBaseUrl: string;
  readonly apiTimeoutMs: number;
  readonly csrfCookieName: string;
  readonly csrfHeaderName: string;
  readonly googleClientId: string | null;
}

function normalizeBaseUrl(rawUrl: string | undefined): string {
  const candidate = (rawUrl ?? "http://localhost:8000/api/v1").trim();
  if (!candidate) {
    return "http://localhost:8000/api/v1";
  }
  return candidate.replace(/\/+$/, "");
}

function parseAppEnv(rawEnv: string | undefined): PublicAppEnv {
  switch ((rawEnv ?? "development").trim().toLowerCase()) {
    case "production":
      return "production";
    case "staging":
      return "staging";
    case "test":
      return "test";
    default:
      return "development";
  }
}

function parseTimeoutMs(rawTimeout: string | undefined): number {
  const parsed = Number.parseInt(rawTimeout ?? "15000", 10);
  if (!Number.isFinite(parsed) || parsed < 1000 || parsed > 120000) {
    return 15000;
  }
  return parsed;
}

export const env: PublicAppConfig = Object.freeze({
  appName: (process.env.NEXT_PUBLIC_APP_NAME ?? "Kulakan").trim() || "Kulakan",
  appEnv: parseAppEnv(process.env.NEXT_PUBLIC_APP_ENV),
  apiBaseUrl: normalizeBaseUrl(process.env.NEXT_PUBLIC_API_BASE_URL),
  apiTimeoutMs: parseTimeoutMs(process.env.NEXT_PUBLIC_API_TIMEOUT_MS),
  csrfCookieName:
    (process.env.NEXT_PUBLIC_CSRF_COOKIE_NAME ?? "kulakan_csrf_token").trim() ||
    "kulakan_csrf_token",
  csrfHeaderName:
    (process.env.NEXT_PUBLIC_CSRF_HEADER_NAME ?? "X-CSRF-Token").trim() || "X-CSRF-Token",
  googleClientId: (process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "").trim() || null,
});
