import * as React from "react";
import { cn } from "@/lib/utils/cn";
import { AmbientBackground } from "@/components/ui/AmbientVisuals";
import type { SemanticTone } from "@/styles/tokens";

export type LoaderSize = "sm" | "md" | "lg";

const LOADER_DIMENSIONS: Record<LoaderSize, { box: string; logo: number; stroke: number }> = {
  sm: { box: "h-10 w-10", logo: 22, stroke: 3.5 },
  md: { box: "h-16 w-16", logo: 34, stroke: 3 },
  lg: { box: "h-24 w-24", logo: 48, stroke: 2.6 },
};

/**
 * Branded Kulakan Motion Loader.
 * Reuses the official Kulakan `K` logo mark surrounded by a theme-aware Material You
 * orbiting ring and warm coral satellite dot. Automatically adapts to Light & Dark Mode
 * via semantic tokens and degrades cleanly under `prefers-reduced-motion`.
 */
export function KulakanMotionLoader({
  size = "md",
  label = "Memuat...",
  className,
}: {
  size?: LoaderSize;
  label?: string;
  className?: string;
}) {
  const cfg = LOADER_DIMENSIONS[size];

  return (
    <span
      role="status"
      aria-live="polite"
      aria-label={label}
      className={cn("relative inline-flex shrink-0 items-center justify-center", cfg.box, className)}
    >
      {/* Subtle tonal circular track + rotating primary arc + coral satellite */}
      <svg
        viewBox="0 0 80 80"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="animate-orbit absolute inset-0 h-full w-full"
      >
        <circle
          cx="40"
          cy="40"
          r="35"
          stroke="var(--color-border-subtle)"
          strokeWidth={cfg.stroke}
        />
        <path
          d="M40 5 A35 35 0 0 1 73 29"
          stroke="var(--color-primary)"
          strokeWidth={cfg.stroke + 0.5}
          strokeLinecap="round"
        />
        <path
          d="M40 75 A35 35 0 0 1 11 59"
          stroke="var(--color-secondary)"
          strokeWidth={cfg.stroke}
          strokeLinecap="round"
          strokeOpacity="0.8"
        />
        <circle cx="73" cy="29" r="3.6" fill="var(--color-secondary)" />
      </svg>

      {/* Authentic Kulakan K mark inside gentle breathing frame */}
      <svg
        width={cfg.logo}
        height={cfg.logo}
        viewBox="0 0 36 36"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="animate-logo-breathe relative z-10 drop-shadow-xs"
      >
        <rect
          x="1"
          y="1"
          width="34"
          height="34"
          rx="11"
          fill="var(--color-brand-badge)"
          stroke="var(--color-brand-badge-border)"
          strokeWidth="1.5"
        />
        <path
          d="M11 10.5V25.5M11 18L21.5 10.5M15.5 15L23.5 25.5"
          stroke="#FFFFFF"
          strokeWidth="2.8"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="24.5" cy="11.5" r="3" fill="var(--color-secondary)" />
      </svg>
      <span className="sr-only">{label}</span>
    </span>
  );
}

/**
 * Compact dual-arc branded spinner strictly for buttons & tiny inline controls.
 */
export function ButtonOrbitSpinner({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className={cn("animate-orbit h-4 w-4 shrink-0", className)}
    >
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" />
      <path
        d="M12 3 A9 9 0 0 1 20.5 9.2"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  );
}

/**
 * Initial application bootstrap / session verification loading screen.
 * Shown only while real initial work runs — never injects artificial delay.
 */
export function AppSplashLoader({
  title = "Menyiapkan Kulakan...",
  description,
  fullScreen = true,
  className,
}: {
  title?: string;
  description?: string;
  fullScreen?: boolean;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex w-full items-center justify-center overflow-hidden bg-bg px-4 py-6",
        fullScreen
          ? "fixed inset-0 z-[85] min-h-dvh"
          : "relative min-h-[calc(100dvh-var(--topbar-height)-3rem)]",
        className,
      )}
    >
      <div className="animate-card-enter relative z-10 flex w-full max-w-md flex-col items-center overflow-hidden rounded-3xl border border-border bg-surface px-7 py-10 text-center shadow-md">
        <AmbientBackground variant="empty" />
        <KulakanMotionLoader size="lg" label={title} className="relative z-10 mb-5" />
        <p className="relative z-10 text-base font-bold tracking-tight text-text-primary">{title}</p>
        {description ? (
          <p className="relative z-10 mt-1.5 max-w-xs text-xs leading-relaxed text-text-secondary">
            {description}
          </p>
        ) : null}
        <div
          aria-hidden="true"
          className="relative z-10 mt-5 h-1.5 w-36 overflow-hidden rounded-full bg-surface-subtle"
        >
          <span className="animate-route-bar block h-full w-1/2 rounded-full bg-gradient-to-r from-primary via-secondary to-primary" />
        </div>
      </div>
    </div>
  );
}

/**
 * Lightweight inline loading indicator for background refreshes, searches, filters,
 * or dropdown/modal secondary fetches without blocking the surrounding view.
 */
export function InlineLoader({
  label = "Memuat...",
  className,
}: {
  label?: string;
  className?: string;
}) {
  return (
    <span
      role="status"
      aria-live="polite"
      className={cn(
        "inline-flex items-center gap-2 rounded-full border-2 border-primary-border bg-primary-soft/80 px-3 py-1 text-xs font-semibold text-on-primary-container",
        className,
      )}
    >
      <ButtonOrbitSpinner className="h-3.5 w-3.5 text-primary" />
      <span>{label}</span>
      <span aria-hidden="true" className="inline-flex items-center gap-0.5">
        <span className="animate-dot-wave h-1 w-1 rounded-full bg-secondary" />
        <span
          className="animate-dot-wave h-1 w-1 rounded-full bg-secondary"
          style={{ animationDelay: "140ms" }}
        />
        <span
          className="animate-dot-wave h-1 w-1 rounded-full bg-secondary"
          style={{ animationDelay: "280ms" }}
        />
      </span>
    </span>
  );
}

const BANNER_TONES: Record<SemanticTone, string> = {
  info: "border-info-border bg-info-soft text-info",
  warning: "border-warning-border bg-warning-soft text-warning",
  success: "border-success-border bg-success-soft text-success",
  danger: "border-danger-border bg-danger-soft text-danger",
  neutral: "border-border bg-surface-subtle text-text-secondary",
};

/**
 * Honest operation-specific status banner (Voice POS, OCR, Dynamic QRIS, Inventory/Consignment).
 * Strictly indeterminate — NEVER displays fabricated progress percentages.
 */
export function OperationStatusBanner({
  label,
  description,
  tone = "info",
  isActive = true,
  className,
}: {
  label: string;
  description?: string;
  tone?: SemanticTone;
  isActive?: boolean;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center gap-3 overflow-hidden rounded-2xl border px-4 py-3 text-xs",
        BANNER_TONES[tone],
        className,
      )}
    >
      {isActive ? <ButtonOrbitSpinner className="h-4 w-4 shrink-0" /> : null}
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-text-primary">{label}</p>
        {description ? (
          <p className="mt-0.5 text-[11px] leading-relaxed text-text-secondary">{description}</p>
        ) : null}
        {isActive ? (
          <div
            aria-hidden="true"
            className="mt-2 h-1 w-full overflow-hidden rounded-full bg-surface/60"
          >
            <span className="animate-route-bar block h-full w-2/5 rounded-full bg-current opacity-75" />
          </div>
        ) : null}
      </div>
    </div>
  );
}
