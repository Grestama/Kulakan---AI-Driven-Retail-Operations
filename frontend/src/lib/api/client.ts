/**
 * Centralized Kulakan REST API Client (Phase 13 Step 7).
 *
 * Responsibilities:
 * - Resolves base URL from NEXT_PUBLIC_API_BASE_URL
 * - Injects in-memory Bearer access token on authenticated requests
 * - Sends `credentials: "include"` and double-submit `X-CSRF-Token` on cookie auth flows
 * - Enforces request timeouts via AbortController
 * - Normalizes every HTTP / validation / network / timeout error via ApiClientError
 * - Performs single-flight silent refresh on HTTP 401 before notifying unauthorized listeners
 */

import { env } from "@/lib/config/env";
import {
  clearAccessToken,
  getAccessToken,
  getCsrfTokenFromCookie,
  setAccessToken,
} from "@/lib/auth/session-store";
import {
  normalizeHttpError,
  normalizeNetworkOrTimeoutError,
} from "@/lib/api/error-normalizer";
import type { AuthTokenResponse } from "@/types/auth";

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export type QueryParamValue = string | number | boolean | null | undefined;

export interface ApiRequestOptions {
  method?: HttpMethod;
  params?: Record<string, QueryParamValue>;
  body?: unknown;
  headers?: Record<string, string>;
  timeoutMs?: number;
  signal?: AbortSignal;
  /** Attach Bearer token if present (default true). */
  auth?: boolean;
  /** Include credentials (cookies) on cross-origin calls (default false except auth cookie routes). */
  includeCredentials?: boolean;
  /** Attach X-CSRF-Token header from kulakan_csrf_token cookie (default false). */
  includeCsrf?: boolean;
  /** Retry once via /auth/refresh on HTTP 401 (default true for authenticated calls). */
  retryOnUnauthorized?: boolean;
}

type UnauthorizedListener = () => void;

const unauthorizedListeners = new Set<UnauthorizedListener>();
let inFlightRefreshPromise: Promise<AuthTokenResponse | null> | null = null;

export function subscribeUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

function notifyUnauthorized(): void {
  for (const listener of unauthorizedListeners) {
    listener();
  }
}

export function buildApiUrl(path: string, params?: Record<string, QueryParamValue>): string {
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const fullBase = `${env.apiBaseUrl}${cleanPath}`;

  if (!params) {
    return fullBase;
  }

  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `${fullBase}?${qs}` : fullBase;
}

async function parseJsonSafely(response: Response): Promise<unknown> {
  const contentType = response.headers.get("content-type") ?? "";
  if (response.status === 204 || !contentType.toLowerCase().includes("application/json")) {
    return null;
  }
  try {
    return await response.json();
  } catch {
    return null;
  }
}

async function executeFetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs: number,
  externalSignal?: AbortSignal,
): Promise<Response> {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      clearTimeout(timeoutId);
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (error) {
    throw normalizeNetworkOrTimeoutError(error);
  } finally {
    clearTimeout(timeoutId);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
  }
}

/**
 * Single-flight refresh helper prevents concurrent 401 responses from triggering
 * simultaneous refresh token rotations (which backend replay detection revokes).
 */
export async function performSilentTokenRefresh(): Promise<AuthTokenResponse | null> {
  if (inFlightRefreshPromise) {
    return inFlightRefreshPromise;
  }

  inFlightRefreshPromise = (async () => {
    const csrfToken = getCsrfTokenFromCookie();
    if (!csrfToken) {
      clearAccessToken();
      return null;
    }

    try {
      const response = await executeFetchWithTimeout(
        buildApiUrl("/auth/refresh"),
        {
          method: "POST",
          credentials: "include",
          headers: {
            Accept: "application/json",
            [env.csrfHeaderName]: csrfToken,
          },
        },
        env.apiTimeoutMs,
      );

      if (!response.ok) {
        clearAccessToken();
        return null;
      }

      const data = (await parseJsonSafely(response)) as AuthTokenResponse | null;
      if (!data?.access_token) {
        clearAccessToken();
        return null;
      }
      setAccessToken(data.access_token, data.expires_in);
      return data;
    } catch {
      clearAccessToken();
      return null;
    } finally {
      inFlightRefreshPromise = null;
    }
  })();

  return inFlightRefreshPromise;
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const {
    method = "GET",
    params,
    body,
    headers: customHeaders = {},
    timeoutMs = env.apiTimeoutMs,
    signal,
    auth = true,
    includeCredentials = false,
    includeCsrf = false,
    retryOnUnauthorized = auth,
  } = options;

  const url = buildApiUrl(path, params);

  const buildRequestInit = (): RequestInit => {
    const headers: Record<string, string> = {
      Accept: "application/json",
      ...customHeaders,
    };

    if (auth) {
      const token = getAccessToken();
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }
    }

    if (includeCsrf) {
      const csrfToken = getCsrfTokenFromCookie();
      if (csrfToken) {
        headers[env.csrfHeaderName] = csrfToken;
      }
    }

    let serializedBody: BodyInit | undefined;
    if (body !== undefined && body !== null) {
      if (body instanceof FormData) {
        serializedBody = body;
      } else {
        headers["Content-Type"] = headers["Content-Type"] ?? "application/json";
        serializedBody = JSON.stringify(body);
      }
    }

    return {
      method,
      headers,
      body: serializedBody,
      credentials: includeCredentials ? "include" : "same-origin",
    };
  };

  let response = await executeFetchWithTimeout(url, buildRequestInit(), timeoutMs, signal);

  if (response.status === 401 && retryOnUnauthorized) {
    const refreshed = await performSilentTokenRefresh();
    if (refreshed) {
      response = await executeFetchWithTimeout(url, buildRequestInit(), timeoutMs, signal);
    } else {
      clearAccessToken();
      notifyUnauthorized();
      const payload = await parseJsonSafely(response);
      throw normalizeHttpError(401, payload);
    }
  }

  const payload = await parseJsonSafely(response);

  if (!response.ok) {
    if (response.status === 401 && auth) {
      clearAccessToken();
      notifyUnauthorized();
    }
    throw normalizeHttpError(response.status, payload);
  }

  return payload as T;
}

export async function apiBlobRequest(
  path: string,
  options: Omit<ApiRequestOptions, "method" | "body"> = {},
): Promise<{ blob: Blob; contentType: string; filename: string | null }> {
  const {
    params,
    headers: customHeaders = {},
    timeoutMs = env.apiTimeoutMs,
    signal,
    auth = true,
    includeCredentials = false,
    retryOnUnauthorized = auth,
  } = options;

  const url = buildApiUrl(path, params);

  const buildInit = (): RequestInit => {
    const headers: Record<string, string> = { ...customHeaders };
    if (auth) {
      const token = getAccessToken();
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }
    }
    return {
      method: "GET",
      headers,
      credentials: includeCredentials ? "include" : "same-origin",
    };
  };

  let response = await executeFetchWithTimeout(url, buildInit(), timeoutMs, signal);

  if (response.status === 401 && retryOnUnauthorized) {
    const refreshed = await performSilentTokenRefresh();
    if (refreshed) {
      response = await executeFetchWithTimeout(url, buildInit(), timeoutMs, signal);
    } else {
      clearAccessToken();
      notifyUnauthorized();
      const payload = await parseJsonSafely(response);
      throw normalizeHttpError(401, payload);
    }
  }

  if (!response.ok) {
    const payload = await parseJsonSafely(response);
    if (response.status === 401 && auth) {
      clearAccessToken();
      notifyUnauthorized();
    }
    throw normalizeHttpError(response.status, payload);
  }

  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const blob = await response.blob();
  return {
    blob,
    contentType: response.headers.get("content-type") ?? "application/octet-stream",
    filename: match ? match[1] : null,
  };
}

export const apiClient = {
  get<T>(path: string, options?: Omit<ApiRequestOptions, "method" | "body">) {
    return apiRequest<T>(path, { ...options, method: "GET" });
  },
  getBlob(path: string, options?: Omit<ApiRequestOptions, "method" | "body">) {
    return apiBlobRequest(path, options);
  },
  post<T>(path: string, body?: unknown, options?: Omit<ApiRequestOptions, "method" | "body">) {
    return apiRequest<T>(path, { ...options, method: "POST", body });
  },
  put<T>(path: string, body?: unknown, options?: Omit<ApiRequestOptions, "method" | "body">) {
    return apiRequest<T>(path, { ...options, method: "PUT", body });
  },
  patch<T>(path: string, body?: unknown, options?: Omit<ApiRequestOptions, "method" | "body">) {
    return apiRequest<T>(path, { ...options, method: "PATCH", body });
  },
  delete<T>(path: string, options?: Omit<ApiRequestOptions, "method" | "body">) {
    return apiRequest<T>(path, { ...options, method: "DELETE" });
  },
};
