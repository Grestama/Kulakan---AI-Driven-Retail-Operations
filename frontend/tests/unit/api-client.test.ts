import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient, buildApiUrl, subscribeUnauthorized } from "@/lib/api/client";
import {
  normalizeHttpError,
  normalizeNetworkOrTimeoutError,
  UX_FEEDBACK_CATALOG,
} from "@/lib/api/error-normalizer";
import {
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "@/lib/auth/session-store";
import { ApiClientError } from "@/types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Centralized API client, CSRF & Error Normalizer", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    clearAccessToken();
    document.cookie = "kulakan_csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it("builds URLs with query parameters while omitting null/undefined/empty values", () => {
    const url = buildApiUrl("/notifications", {
      is_read: false,
      severity: "critical",
      empty: "",
      missing: undefined,
      nothing: null,
      limit: 20,
    });
    expect(url).toContain("/notifications?");
    expect(url).toContain("is_read=false");
    expect(url).toContain("severity=critical");
    expect(url).toContain("limit=20");
    expect(url).not.toContain("empty=");
    expect(url).not.toContain("missing=");
  });

  it("injects in-memory Bearer token without ever storing tokens in localStorage/sessionStorage", async () => {
    setAccessToken("in-memory-jwt-abc", 900);
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }));
    globalThis.fetch = fetchMock;

    const result = await apiClient.get<{ ok: boolean }>("/auth/me");
    expect(result.ok).toBe(true);
    expect(getAccessToken()).toBe("in-memory-jwt-abc");
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer in-memory-jwt-abc");
  });

  it("performs single-flight refresh with CSRF cookie on 401 and retries original request", async () => {
    setAccessToken("expired-jwt", 900);
    document.cookie = "kulakan_csrf_token=csrf-secret-123; path=/";

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(
          { status: "error", error: { code: "UNAUTHORIZED", message: "Expired" } },
          401,
        ),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          access_token: "fresh-jwt-999",
          token_type: "bearer",
          expires_in: 900,
          user: {
            id: "u1",
            full_name: "Owner",
            email: "owner@kulakan.id",
            role: "store_owner",
            store_id: "s1",
            is_active: true,
            permissions: ["dashboard:read"],
          },
        }),
      )
      .mockResolvedValueOnce(jsonResponse({ unread_count: 4 }));

    globalThis.fetch = fetchMock;

    const data = await apiClient.get<{ unread_count: number }>("/notifications/unread-count");
    expect(data.unread_count).toBe(4);
    expect(getAccessToken()).toBe("fresh-jwt-999");

    // Verify second call was POST /auth/refresh with CSRF header + credentials: include
    const [refreshUrl, refreshInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(refreshUrl).toContain("/auth/refresh");
    expect(refreshInit.credentials).toBe("include");
    expect((refreshInit.headers as Record<string, string>)["X-CSRF-Token"]).toBe("csrf-secret-123");

    // Verify third call retried with the refreshed token
    const [, retryInit] = fetchMock.mock.calls[2] as [string, RequestInit];
    expect((retryInit.headers as Record<string, string>).Authorization).toBe("Bearer fresh-jwt-999");
  });

  it("notifies unauthorized subscribers and clears token when 401 refresh fails", async () => {
    setAccessToken("stale-jwt", 900);
    const onUnauthorized = vi.fn();
    const unsub = subscribeUnauthorized(onUnauthorized);

    globalThis.fetch = vi.fn().mockResolvedValue(
      jsonResponse(
        { status: "error", error: { code: "UNAUTHORIZED", message: "Token invalid" } },
        401,
      ),
    );

    await expect(apiClient.get("/auth/me")).rejects.toBeInstanceOf(ApiClientError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(getAccessToken()).toBeNull();
    unsub();
  });

  it("normalizes HTTP 422 validation errors, 403, 429, 500, timeout, and network errors cleanly", () => {
    const err422 = normalizeHttpError(422, {
      status: "error",
      error: {
        code: "VALIDATION_ERROR",
        message: "Request validation failed.",
        details: [{ loc: ["body", "email"], msg: "value is not a valid email address" }],
      },
      request_id: "req-422",
    });
    expect(err422.status).toBe(422);
    expect(err422.fieldErrors.email).toContain("email");
    expect(err422.requestId).toBe("req-422");

    const err403 = normalizeHttpError(403, {
      status: "error",
      error: { code: "FORBIDDEN", message: "Insufficient permissions" },
    });
    expect(err403.userTitle).toBe("Akses ditolak");
    expect(err403.nextStep).toContain("administrator");

    const err429 = normalizeHttpError(429, null);
    expect(err429.isRetryable).toBe(true);

    const err500 = normalizeHttpError(500, {
      status: "error",
      error: { code: "INTERNAL_SERVER_ERROR", message: "Traceback: secret SQL info" },
    });
    expect(err500.userMessage).not.toContain("Traceback");
    expect(err500.isRetryable).toBe(true);

    const timeoutErr = normalizeNetworkOrTimeoutError(new DOMException("Aborted", "AbortError"));
    expect(timeoutErr.isTimeoutError).toBe(true);
    expect(timeoutErr.code).toBe("REQUEST_TIMEOUT");

    const networkErr = normalizeNetworkOrTimeoutError(new TypeError("Failed to fetch"));
    expect(networkErr.isNetworkError).toBe(true);
    expect(networkErr.code).toBe("NETWORK_ERROR");

    // All 10 PRD page 55 scenarios present
    expect(Object.keys(UX_FEEDBACK_CATALOG)).toHaveLength(10);
  });
});
