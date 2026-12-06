"use client";

import * as React from "react";

export type ThemePreference = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

export const THEME_STORAGE_KEY = "kulakan.theme.preference";
const THEME_META_COLORS: Record<ResolvedTheme, string> = {
  light: "#39455b",
  dark: "#111720",
};

/**
 * Blocking inline initialization script embedded in RootLayout `<head>` so the saved
 * theme (defaulting to Light Mode when unset) is applied before first paint — zero flash,
 * zero sensitive data stored.
 */
export const THEME_INIT_SCRIPT = `(function(){try{var k='${THEME_STORAGE_KEY}';var s=window.localStorage.getItem(k);var p=(s==='light'||s==='dark'||s==='system')?s:'light';var d=p==='dark'||(p==='system'&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches);var r=d?'dark':'light';var el=document.documentElement;el.setAttribute('data-theme',r);el.setAttribute('data-theme-preference',p);el.classList.toggle('dark',d);el.style.colorScheme=r;}catch(e){}})();`;

function getSystemTheme(): ResolvedTheme {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return "light";
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function readStoredPreference(): ThemePreference {
  if (typeof window === "undefined") {
    return "light";
  }
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === "light" || raw === "dark" || raw === "system") {
      return raw;
    }
  } catch {
    // Storage restricted (private mode / sandbox)
  }
  return "light";
}

function applyThemeToDocument(
  preference: ThemePreference,
  resolved: ResolvedTheme,
  animate: boolean,
) {
  if (typeof document === "undefined") return;
  const el = document.documentElement;
  const prefersReducedMotion =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let timer: ReturnType<typeof setTimeout> | null = null;
  if (animate && !prefersReducedMotion) {
    el.classList.add("kulakan-theme-transition");
    timer = setTimeout(() => {
      el.classList.remove("kulakan-theme-transition");
    }, 220);
  }

  el.setAttribute("data-theme", resolved);
  el.setAttribute("data-theme-preference", preference);
  el.classList.toggle("dark", resolved === "dark");
  el.style.colorScheme = resolved;

  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    meta.setAttribute("content", THEME_META_COLORS[resolved]);
  }

  return () => {
    if (timer) {
      clearTimeout(timer);
      el.classList.remove("kulakan-theme-transition");
    }
  };
}

export interface ThemeContextValue {
  /** User-selected theme preference: "light" | "dark" | "system". Default is "light". */
  theme: ThemePreference;
  /** Effective rendered theme after resolving "system" against OS media query. */
  resolvedTheme: ResolvedTheme;
  /** Whether client hydration has synchronized persisted preference. */
  mounted: boolean;
  /** Update & persist theme preference immediately without page reload. */
  setTheme: (next: ThemePreference) => void;
}

const FALLBACK_CONTEXT: ThemeContextValue = {
  theme: "light",
  resolvedTheme: "light",
  mounted: false,
  setTheme: () => {},
};

const ThemeContext = React.createContext<ThemeContextValue>(FALLBACK_CONTEXT);

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  // Always start deterministically with "light" on server & initial hydration to prevent mismatches
  const [theme, setThemeState] = React.useState<ThemePreference>("light");
  const [systemTheme, setSystemTheme] = React.useState<ResolvedTheme>("light");
  const [mounted, setMounted] = React.useState(false);

  React.useEffect(() => {
    const stored = readStoredPreference();
    const sys = getSystemTheme();
    setThemeState(stored);
    setSystemTheme(sys);
    setMounted(true);

    const resolved: ResolvedTheme = stored === "system" ? sys : stored;
    applyThemeToDocument(stored, resolved, false);

    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onSystemChange = (event: MediaQueryListEvent) => {
      const nextSys: ResolvedTheme = event.matches ? "dark" : "light";
      setSystemTheme(nextSys);
      const currentPref = readStoredPreference();
      if (currentPref === "system") {
        applyThemeToDocument("system", nextSys, true);
      }
    };

    if (typeof mq.addEventListener === "function") {
      mq.addEventListener("change", onSystemChange);
      return () => mq.removeEventListener("change", onSystemChange);
    }
    return undefined;
  }, []);

  // Cross-tab synchronization when theme is changed in another open Kulakan tab
  React.useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key !== THEME_STORAGE_KEY) return;
      const next: ThemePreference =
        event.newValue === "light" || event.newValue === "dark" || event.newValue === "system"
          ? event.newValue
          : "light";
      const sys = getSystemTheme();
      setThemeState(next);
      setSystemTheme(sys);
      applyThemeToDocument(next, next === "system" ? sys : next, true);
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const setTheme = React.useCallback((next: ThemePreference) => {
    const sys = getSystemTheme();
    setThemeState(next);
    setSystemTheme(sys);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // Non-blocking in restricted environments
    }
    const resolved: ResolvedTheme = next === "system" ? sys : next;
    applyThemeToDocument(next, resolved, true);
  }, []);

  const resolvedTheme: ResolvedTheme = theme === "system" ? systemTheme : theme;

  const value = React.useMemo<ThemeContextValue>(
    () => ({ theme, resolvedTheme, mounted, setTheme }),
    [theme, resolvedTheme, mounted, setTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  return React.useContext(ThemeContext);
}
