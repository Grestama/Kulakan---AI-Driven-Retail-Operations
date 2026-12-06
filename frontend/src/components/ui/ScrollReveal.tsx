"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";

export interface ScrollRevealProps extends React.HTMLAttributes<HTMLDivElement> {
  /** Reveal delay in milliseconds (keep small: 0-160ms). */
  delayMs?: number;
  /** Play reveal animation only once when entering viewport. Default: true. */
  once?: boolean;
}

/**
 * Subtle, non-blocking scroll-triggered reveal wrapper powered by `IntersectionObserver`.
 * - Content starts visible if IntersectionObserver is unavailable (SSR/old browsers/JSDOM)
 *   or when `prefers-reduced-motion: reduce` is active — NEVER traps content invisible.
 * - Use selectively for secondary below-the-fold sections (charts, secondary lists),
 *   never for immediate high-focus operational cashier controls.
 */
export function ScrollReveal({
  delayMs = 0,
  once = true,
  className,
  style,
  children,
  ...props
}: ScrollRevealProps) {
  const ref = React.useRef<HTMLDivElement>(null);
  const [state, setState] = React.useState<"idle" | "hidden" | "visible">("idle");

  React.useEffect(() => {
    const el = ref.current;
    if (!el || typeof window === "undefined") return;

    const prefersReduced =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced || typeof window.IntersectionObserver === "undefined") {
      setState("visible");
      return;
    }

    // If already within (or just beneath) the viewport on initial render, show immediately without flicker
    const rect = el.getBoundingClientRect();
    if (rect.top < window.innerHeight * 1.08) {
      setState("visible");
      return;
    }

    setState("hidden");
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setState("visible");
            if (once) observer.unobserve(el);
          } else if (!once) {
            setState("hidden");
          }
        }
      },
      { threshold: 0.01, rootMargin: "80px 0px 80px 0px" },
    );

    observer.observe(el);
    return () => observer.disconnect();
  }, [once]);

  return (
    <div
      ref={ref}
      style={
        delayMs > 0 && state !== "idle"
          ? { ...style, transitionDelay: `${delayMs}ms` }
          : style
      }
      className={cn(
        state === "hidden" && "kulakan-reveal",
        state === "visible" && "kulakan-reveal kulakan-reveal-visible",
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}
