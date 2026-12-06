import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  THEME_INIT_SCRIPT,
  THEME_STORAGE_KEY,
  ThemeProvider,
  useTheme,
} from "@/features/theme/ThemeProvider";
import { ThemeSwitcher } from "@/components/shared/ThemeSwitcher";
import { Topbar } from "@/components/layout/Topbar";
import { SettingsFeature } from "@/features/settings/SettingsFeature";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { KULAKAN_CHART_COLORS, KULAKAN_COLORS, KULAKAN_DARK_COLORS } from "@/styles/tokens";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { authService, notificationService } from "@/services";
import type { AuthenticatedUser } from "@/types/auth";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/settings",
  useSearchParams: () => new URLSearchParams(),
}));

function makeUser(role: AuthenticatedUser["role"]): AuthenticatedUser {
  return {
    id: `u-${role}`,
    full_name: "Pemilik Toko",
    email: "owner@lokal.kulakan.id",
    role,
    store_id: "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS[role]],
  };
}

function mockMatchMedia(initialDark: boolean) {
  let matches = initialDark;
  const listeners = new Set<(event: MediaQueryListEvent) => void>();
  const mock = vi.fn().mockImplementation((query: string) => ({
    get matches() {
      return query === "(prefers-color-scheme: dark)" ? matches : false;
    },
    media: query,
    onchange: null,
    addEventListener: (_type: string, cb: (event: MediaQueryListEvent) => void) => {
      if (query === "(prefers-color-scheme: dark)") listeners.add(cb);
    },
    removeEventListener: (_type: string, cb: (event: MediaQueryListEvent) => void) => {
      listeners.delete(cb);
    },
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
  Object.defineProperty(window, "matchMedia", { writable: true, value: mock });
  return {
    triggerDark(nextDark: boolean) {
      matches = nextDark;
      for (const cb of listeners) {
        cb({ matches: nextDark, media: "(prefers-color-scheme: dark)" } as MediaQueryListEvent);
      }
    },
  };
}

function ThemeProbe() {
  const { theme, resolvedTheme } = useTheme();
  return (
    <p data-testid="theme-probe">
      {theme}:{resolvedTheme}
    </p>
  );
}

describe("Phase 18 Dark Mode & Centralized Theme System", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
    window.localStorage.clear();
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.removeAttribute("data-theme-preference");
    document.documentElement.classList.remove("dark", "kulakan-theme-transition");
    document.documentElement.style.colorScheme = "";
    mockMatchMedia(false);
  });

  it("preserves exact Light Mode baseline tokens and exposes CSS-var chart tokens", () => {
    expect(KULAKAN_COLORS.primary).toBe("#39455B");
    expect(KULAKAN_COLORS.secondary).toBe("#F08F5C");
    expect(KULAKAN_COLORS.background).toBe("#F3F4F7");
    expect(KULAKAN_COLORS.surface).toBe("#FFFFFF");
    expect(KULAKAN_COLORS.border).toBe("#8A9BB0");
    expect(KULAKAN_COLORS.borderStrong).toBe("#5D6F87");
    expect(KULAKAN_COLORS.textPrimary).toBe("#253042");

    // Dark Mode uses deep Nordic slate (never pure black #000000) & warm terracotta accent
    expect(KULAKAN_DARK_COLORS.background).toBe("#111720");
    expect(KULAKAN_DARK_COLORS.surface).toBe("#1B2432");
    expect(KULAKAN_DARK_COLORS.primary).toBe("#9AB4CF");
    expect(KULAKAN_DARK_COLORS.secondary).toBe("#E99668");

    // Chart palette references dynamic CSS variables so both themes share exact data logic
    expect(KULAKAN_CHART_COLORS.primary).toBe("var(--color-primary)");
    expect(KULAKAN_CHART_COLORS.secondary).toBe("var(--color-secondary)");
    expect(KULAKAN_CHART_COLORS.success).toBe("var(--color-success)");
  });

  it("defaults to Light Mode when no preference is stored and persists Light/Dark selection across remount", async () => {
    const user = userEvent.setup();
    const { unmount } = render(
      <ThemeProvider>
        <ThemeProbe />
        <ThemeSwitcher variant="compact" />
      </ThemeProvider>,
    );

    expect(screen.getByTestId("theme-probe")).toHaveTextContent("light:light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.classList.contains("dark")).toBe(false);

    await user.click(screen.getByRole("button", { name: /Gelap/i }));

    expect(screen.getByTestId("theme-probe")).toHaveTextContent("dark:dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");

    // Simulate reload / logout-login remount
    unmount();
    render(
      <ThemeProvider>
        <ThemeProbe />
      </ThemeProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("theme-probe")).toHaveTextContent("dark:dark");
      expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    });
  });

  it("resolves System mode dynamically and responds to OS color-scheme changes", async () => {
    const media = mockMatchMedia(true);
    const user = userEvent.setup();

    render(
      <ThemeProvider>
        <ThemeProbe />
        <ThemeSwitcher variant="compact" />
      </ThemeProvider>,
    );

    await user.click(screen.getByRole("button", { name: /Sistem/i }));
    expect(screen.getByTestId("theme-probe")).toHaveTextContent("system:dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");

    act(() => {
      media.triggerDark(false);
    });

    expect(screen.getByTestId("theme-probe")).toHaveTextContent("system:light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
  });

  it("THEME_INIT_SCRIPT synchronously applies stored dark preference before first paint (zero flash)", () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, "dark");
    const runInit = new Function(THEME_INIT_SCRIPT);
    runInit();

    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(document.documentElement.getAttribute("data-theme-preference")).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });

  it("exposes compact ThemeSwitcher inside Topbar profile menu without altering closed header", async () => {
    const user = userEvent.setup();
    render(
      <ThemeProvider>
        <Topbar
          user={makeUser("cashier")}
          currentTitle="Point of Sale"
          unreadNotifications={0}
          onOpenMobileMenu={vi.fn()}
          onOpenNotifications={vi.fn()}
          onRequestLogout={vi.fn()}
        />
      </ThemeProvider>,
    );

    // Closed header shows zero extra clutter buttons
    expect(screen.queryByRole("group", { name: /Pilih tema tampilan/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Menu profil pengguna/i }));
    expect(screen.getByRole("group", { name: /Pilih tema tampilan/i })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Gelap/i }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });

  it("SettingsFeature offers Tampilan & Tema tab with accessible radio preview cards", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner-p18", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));
    vi.spyOn(notificationService, "getNotificationSettings").mockResolvedValue({
      store_id: "store-1",
      expiry_warning_days: 3,
      timezone: "Asia/Jakarta",
      default_min_stock_threshold: null,
      is_default_min_stock_configured: false,
      supported_channels: ["in_app"],
      preferences: {
        in_app_enabled: true,
        expiry_alerts_enabled: true,
        low_stock_alerts_enabled: true,
        reconciliation_alerts_enabled: true,
        transaction_alerts_enabled: true,
      },
      updated_at: "2026-12-06T08:00:00Z",
    });

    render(
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <SettingsFeature />
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>,
    );

    const appearanceTab = await screen.findByRole("tab", { name: /Tampilan & Tema/i });
    await user.click(appearanceTab);

    const darkRadio = screen.getByRole("radio", { name: /Mode Gelap/i });
    expect(darkRadio).toHaveAttribute("aria-checked", "false");
    await user.click(darkRadio);

    expect(darkRadio).toHaveAttribute("aria-checked", "true");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(await screen.findByText(/Tema tampilan diperbarui/i)).toBeInTheDocument();
  });
});
