"use client";

import * as React from "react";
import { Loader2 } from "lucide-react";
import { env } from "@/lib/config/env";
import { authService } from "@/services/auth.service";
import { cn } from "@/lib/utils/cn";
import type { GoogleAuthConfigResponse } from "@/types/auth";

export interface GoogleCredentialResult {
  idToken: string;
  nonce: string;
}

export interface GoogleSignInError {
  kind: "cancelled" | "network" | "failed" | "not_configured";
  message: string;
}

export interface GoogleSignInButtonProps {
  /** Label variant per official Google Identity Services button branding. */
  label?: string;
  disabled?: boolean;
  isBusy?: boolean;
  /** Optional relative next path passed when using OAuth 2.0 redirect fallback. */
  nextPath?: string | null;
  /** Optional opaque Supplier QR payload passed when using OAuth 2.0 redirect fallback. */
  supplierQrPayload?: string | null;
  /** Optional invite-only Supplier Activation token passed when using OAuth redirect fallback. */
  activationToken?: string | null;
  onCredential: (result: GoogleCredentialResult) => void | Promise<void>;
  onError?: (error: GoogleSignInError) => void;
  className?: string;
}

interface GisCredentialResponse {
  credential?: string;
  select_by?: string;
}

interface GisPromptNotification {
  isNotDisplayed?: () => boolean;
  isSkippedMoment?: () => boolean;
  isDismissedMoment?: () => boolean;
  getDismissedReason?: () => string;
}

interface GoogleIdentityNamespace {
  accounts?: {
    id?: {
      initialize: (config: {
        client_id: string;
        callback: (response: GisCredentialResponse) => void;
        nonce?: string;
        ux_mode?: "popup" | "redirect";
        auto_select?: boolean;
        cancel_on_tap_outside?: boolean;
        context?: "signin" | "signup" | "use";
      }) => void;
      renderButton: (
        parent: HTMLElement,
        options: {
          type?: "standard" | "icon";
          theme?: "outline" | "filled_blue" | "filled_black";
          size?: "large" | "medium" | "small";
          text?: "signin_with" | "signup_with" | "continue_with" | "signin";
          shape?: "rectangular" | "pill" | "circle" | "square";
          logo_alignment?: "left" | "center";
          width?: number;
          locale?: string;
        },
      ) => void;
      prompt?: (listener?: (notification: GisPromptNotification) => void) => void;
      cancel?: () => void;
    };
  };
}

declare global {
  interface Window {
    google?: GoogleIdentityNamespace;
  }
}

const GIS_SCRIPT_SRC = "https://accounts.google.com/gsi/client";
let gisScriptPromise: Promise<void> | null = null;

function generateOidcNonce(): string {
  if (typeof window !== "undefined" && window.crypto?.getRandomValues) {
    const bytes = new Uint8Array(24);
    window.crypto.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }
  return `nonce_${Date.now()}_${Math.random().toString(36).slice(2, 16)}`;
}

function loadGoogleIdentityScript(): Promise<void> {
  if (typeof window === "undefined") {
    return Promise.reject(new Error("Browser environment required"));
  }
  if (window.google?.accounts?.id) {
    return Promise.resolve();
  }
  if (gisScriptPromise) {
    return gisScriptPromise;
  }

  gisScriptPromise = new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${GIS_SCRIPT_SRC}"]`);
    if (existing) {
      if (window.google?.accounts?.id) {
        resolve();
        return;
      }
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener(
        "error",
        () => {
          gisScriptPromise = null;
          reject(new Error("Failed to load Google Identity Services script"));
        },
        { once: true },
      );
      return;
    }

    const script = document.createElement("script");
    script.src = GIS_SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.onload = () => {
      if (window.google?.accounts?.id) {
        resolve();
      } else {
        gisScriptPromise = null;
        reject(new Error("Google Identity Services SDK did not initialize"));
      }
    };
    script.onerror = () => {
      gisScriptPromise = null;
      reject(new Error("Failed to load Google Identity Services script"));
    };
    document.head.appendChild(script);
  });

  return gisScriptPromise;
}

/** Official four-color Google "G" SVG mark per Google Sign-In branding guidelines. */
function GoogleBrandMark({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 24 24"
      width="18"
      height="18"
      aria-hidden="true"
      focusable="false"
    >
      <path
        fill="#4285F4"
        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
      />
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
      />
    </svg>
  );
}

/**
 * Official Google Identity Services ("Continue with Google") button with OAuth 2.0 PKCE
 * redirect fallback and honest unconfigured status (NEVER fakes/simulates Google login).
 */
export function GoogleSignInButton({
  label = "Continue with Google",
  disabled = false,
  isBusy = false,
  nextPath,
  supplierQrPayload,
  activationToken,
  onCredential,
  onError,
  className,
}: GoogleSignInButtonProps) {
  const buttonHostRef = React.useRef<HTMLDivElement | null>(null);
  const nonceRef = React.useRef<string>(generateOidcNonce());
  const onCredentialRef = React.useRef(onCredential);
  const onErrorRef = React.useRef(onError);

  React.useEffect(() => {
    onCredentialRef.current = onCredential;
    onErrorRef.current = onError;
  }, [onCredential, onError]);

  const [config, setConfig] = React.useState<GoogleAuthConfigResponse>(() => ({
    enabled: Boolean(env.googleClientId),
    client_id: env.googleClientId,
    redirect_flow_enabled: false,
    scopes: ["openid", "email", "profile"],
  }));
  const [configResolved, setConfigResolved] = React.useState(false);
  const [gisReady, setGisReady] = React.useState(false);
  const [gisFailed, setGisFailed] = React.useState(false);

  React.useEffect(() => {
    let cancelled = false;
    const fetchConfig = async () => {
      try {
        const remote = await authService.getGoogleConfig();
        if (cancelled) return;
        setConfig({
          enabled: remote.enabled,
          client_id: remote.client_id ?? (remote.enabled ? env.googleClientId : null),
          redirect_flow_enabled: remote.redirect_flow_enabled,
          scopes: remote.scopes,
        });
      } catch {
        if (!cancelled) {
          setConfig((prev) => ({
            ...prev,
            enabled: Boolean(env.googleClientId),
            client_id: env.googleClientId,
          }));
        }
      } finally {
        if (!cancelled) {
          setConfigResolved(true);
        }
      }
    };
    void fetchConfig();
    return () => {
      cancelled = true;
    };
  }, []);

  const effectiveClientId = config.enabled ? config.client_id : null;

  React.useEffect(() => {
    if (!effectiveClientId || disabled || isBusy) {
      return;
    }

    let cancelled = false;
    const initGis = async () => {
      try {
        await loadGoogleIdentityScript();
        if (cancelled || !buttonHostRef.current || !window.google?.accounts?.id) {
          return;
        }
        const activeNonce = generateOidcNonce();
        nonceRef.current = activeNonce;

        window.google.accounts.id.initialize({
          client_id: effectiveClientId,
          nonce: activeNonce,
          ux_mode: "popup",
          auto_select: false,
          cancel_on_tap_outside: true,
          context: "use",
          callback: (response: GisCredentialResponse) => {
            if (!response.credential) {
              onErrorRef.current?.({
                kind: "cancelled",
                message: "Proses masuk dengan Google dibatalkan atau tidak mengembalikan token.",
              });
              return;
            }
            const usedNonce = nonceRef.current;
            nonceRef.current = generateOidcNonce();
            void onCredentialRef.current({
              idToken: response.credential,
              nonce: usedNonce,
            });
          },
        });

        const host = buttonHostRef.current;
        host.innerHTML = "";
        const computedWidth = Math.max(240, Math.min(400, Math.floor(host.clientWidth || 340)));
        const isDark =
          typeof document !== "undefined" &&
          document.documentElement.getAttribute("data-theme") === "dark";

        window.google.accounts.id.renderButton(host, {
          type: "standard",
          theme: isDark ? "filled_black" : "outline",
          size: "large",
          text: "continue_with",
          shape: "pill",
          logo_alignment: "left",
          width: computedWidth,
          locale: "id",
        });
        setGisFailed(false);
        setGisReady(true);
      } catch {
        if (!cancelled) {
          setGisReady(false);
          setGisFailed(true);
        }
      }
    };

    void initGis();
    return () => {
      cancelled = true;
    };
  }, [effectiveClientId, disabled, isBusy]);

  const redirectHref = React.useMemo(
    () =>
      authService.buildGoogleRedirectStartUrl({
        next: nextPath,
        qrCode: supplierQrPayload,
        activationToken,
      }),
    [nextPath, supplierQrPayload, activationToken],
  );

  // Busy verifying token on backend
  if (isBusy) {
    return (
      <div
        role="status"
        aria-live="polite"
        className={cn(
          "flex h-11 w-full items-center justify-center gap-2.5 rounded-full border border-border bg-surface px-4 text-sm font-semibold text-text-primary shadow-2xs",
          className,
        )}
      >
        <Loader2 className="h-4 w-4 animate-spin text-primary" aria-hidden="true" />
        <span>Memverifikasi akun Google...</span>
      </div>
    );
  }

  // Configured with real Google Client ID -> official GIS iframe button (plus redirect option)
  if (effectiveClientId) {
    return (
      <div className={cn("flex w-full flex-col items-center gap-2", className)}>
        {!gisFailed ? (
          <div className="relative flex min-h-[44px] w-full items-center justify-center">
            <div
              ref={buttonHostRef}
              data-testid="google-gis-button-host"
              className={cn(
                "flex w-full items-center justify-center",
                disabled && "pointer-events-none opacity-60",
              )}
            />
            {!gisReady ? (
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center gap-2.5 rounded-full border border-[#747775]/40 bg-white px-4 text-sm font-medium text-[#1f1f1f] shadow-2xs">
                <GoogleBrandMark />
                <span>{label}</span>
              </div>
            ) : null}
          </div>
        ) : config.redirect_flow_enabled ? (
          <a
            href={redirectHref}
            aria-disabled={disabled || undefined}
            className={cn(
              "inline-flex h-11 w-full items-center justify-center gap-3 rounded-full border border-[#747775]/50 bg-white px-5 text-sm font-medium text-[#1f1f1f] shadow-2xs transition-colors hover:bg-[#f8fafd]",
              disabled && "pointer-events-none opacity-60",
            )}
          >
            <GoogleBrandMark />
            <span>{label}</span>
          </a>
        ) : (
          <button
            type="button"
            disabled={disabled}
            onClick={() =>
              onError?.({
                kind: "network",
                message:
                  "SDK Google Identity Services gagal dimuat. Periksa koneksi internet atau pemblokir skrip Anda, lalu muat ulang halaman.",
              })
            }
            className="inline-flex h-11 w-full items-center justify-center gap-3 rounded-full border border-[#747775]/50 bg-white px-5 text-sm font-medium text-[#1f1f1f] shadow-2xs transition-colors hover:bg-[#f8fafd] cursor-pointer disabled:cursor-not-allowed disabled:opacity-60"
          >
            <GoogleBrandMark />
            <span>{label}</span>
          </button>
        )}

        {gisReady && config.redirect_flow_enabled ? (
          <a
            href={redirectHref}
            className="text-[11px] font-medium text-text-muted underline-offset-2 hover:text-primary hover:underline"
          >
            Popup diblokir? Lanjutkan via halaman redirect Google
          </a>
        ) : null}
      </div>
    );
  }

  // Backend redirect-only fallback without GIS client_id (shouldn't happen normally)
  if (config.redirect_flow_enabled) {
    return (
      <a
        href={redirectHref}
        className={cn(
          "inline-flex h-11 w-full items-center justify-center gap-3 rounded-full border border-[#747775]/50 bg-white px-5 text-sm font-medium text-[#1f1f1f] shadow-2xs transition-colors hover:bg-[#f8fafd]",
          disabled && "pointer-events-none opacity-60",
          className,
        )}
      >
        <GoogleBrandMark />
        <span>{label}</span>
      </a>
    );
  }

  // Honest unconfigured state — NEVER fakes Google Sign-In!
  return (
    <div className={cn("flex w-full flex-col gap-1.5", className)}>
      <button
        type="button"
        disabled
        aria-label={label}
        className="inline-flex h-11 w-full cursor-not-allowed items-center justify-center gap-3 rounded-full border border-border bg-surface-subtle px-5 text-sm font-medium text-text-muted opacity-80"
      >
        <GoogleBrandMark className="opacity-65 grayscale" />
        <span>{label}</span>
      </button>
      {configResolved ? (
        <p className="text-center text-[11px] leading-snug text-text-muted">
          Google Sign-In menunggu konfigurasi{" "}
          <code className="rounded bg-surface-subtle px-1 py-0.5 font-mono text-[10px]">
            GOOGLE_CLIENT_ID
          </code>{" "}
          di server.
        </p>
      ) : null}
    </div>
  );
}
