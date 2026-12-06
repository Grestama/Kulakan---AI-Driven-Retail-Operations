"use client";

import * as React from "react";
import { usePathname } from "next/navigation";

const SHOW_DELAY_MS = 140;
const SAFETY_TIMEOUT_MS = 8000;

/**
 * Lightweight top route navigation progress bar.
 * - Theme-aware (Nordic Slate -> Warm Terracotta Coral semantic tokens).
 * - Debounced by 140ms so instant client transitions never flash unnecessarily.
 * - Zero artificial delay and honest indeterminate motion (no fake percentages).
 * - Automatically completes on pathname update or clears safely if navigation cancels.
 */
export function NavigationProgressBar() {
  const pathname = usePathname();
  const [visible, setVisible] = React.useState(false);
  const showTimerRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const safetyTimerRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearTimers = React.useCallback(() => {
    if (showTimerRef.current) {
      clearTimeout(showTimerRef.current);
      showTimerRef.current = null;
    }
    if (safetyTimerRef.current) {
      clearTimeout(safetyTimerRef.current);
      safetyTimerRef.current = null;
    }
  }, []);

  // Hide immediately when route finishes resolving
  React.useEffect(() => {
    clearTimers();
    setVisible(false);
  }, [pathname, clearTimers]);

  // Single delegated click listener for internal App Router `<Link>` clicks
  React.useEffect(() => {
    const handleClick = (event: MouseEvent) => {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }
      const target = event.target as HTMLElement | null;
      const anchor = target?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!anchor) return;
      if (anchor.target && anchor.target !== "_self") return;
      if (anchor.hasAttribute("download")) return;

      const rawHref = anchor.getAttribute("href");
      if (!rawHref || rawHref.startsWith("#") || rawHref.startsWith("mailto:") || rawHref.startsWith("tel:")) {
        return;
      }

      try {
        const dest = new URL(anchor.href, window.location.origin);
        if (dest.origin !== window.location.origin) return;
        const current = window.location.pathname + window.location.search;
        const next = dest.pathname + dest.search;
        if (next === current) return;

        clearTimers();
        showTimerRef.current = setTimeout(() => {
          setVisible(true);
        }, SHOW_DELAY_MS);
        safetyTimerRef.current = setTimeout(() => {
          setVisible(false);
        }, SAFETY_TIMEOUT_MS);
      } catch {
        // Ignore malformed URLs
      }
    };

    // Capture phase runs BEFORE Next.js `<Link>` calls `event.preventDefault()` on bubble
    document.addEventListener("click", handleClick, { capture: true, passive: true });
    return () => {
      document.removeEventListener("click", handleClick, { capture: true });
      clearTimers();
    };
  }, [clearTimers]);

  if (!visible) return null;

  return (
    <div
      role="progressbar"
      aria-label="Memuat halaman berikutnya"
      aria-valuetext="Sedang berpindah halaman"
      className="pointer-events-none fixed inset-x-0 top-0 z-[95] h-[3px] overflow-hidden bg-primary-soft/60"
    >
      <div className="animate-route-bar h-full w-2/5 rounded-full bg-gradient-to-r from-primary via-secondary to-primary" />
    </div>
  );
}
