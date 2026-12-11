import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { LoginForm } from "@/features/auth/LoginForm";
import { AppShell } from "@/components/layout/AppShell";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { authService } from "@/services/auth.service";
import { notificationService } from "@/services/notification.service";
import { ApiClientError } from "@/types/api";
import type { AuthenticatedUser } from "@/types/auth";

const mockReplace = vi.fn();
const mockPush = vi.fn();
let mockPathname = "/dashboard";
let mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    replace: mockReplace,
    push: mockPush,
  }),
  usePathname: () => mockPathname,
  useSearchParams: () => mockSearchParams,
}));

function makeUser(role: AuthenticatedUser["role"]): AuthenticatedUser {
  return {
    id: `u-${role}`,
    full_name: `Nama ${role}`,
    email: `${role}@kulakan.id`,
    role,
    store_id: role === "system_admin" ? null : "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS[role]],
  };
}

function renderWithProviders(ui: React.ReactNode) {
  return render(
    <ToastProvider>
      <AuthProvider>{ui}</AuthProvider>
    </ToastProvider>,
  );
}

describe("Authentication UI, Session Handling & Protected Shell", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockReplace.mockReset();
    mockPush.mockReset();
    mockPathname = "/dashboard";
    mockSearchParams = new URLSearchParams();
    clearAccessToken();
    document.cookie = "kulakan_csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  });

  it("validates login form, toggles password visibility, and redirects cashier to /cashier on success", async () => {
    const user = userEvent.setup();
    const cashier = makeUser("cashier");

    vi.spyOn(authService, "login").mockResolvedValue({
      access_token: "tok-cashier",
      token_type: "bearer",
      expires_in: 900,
      user: cashier,
    });

    renderWithProviders(<LoginForm />);

    // Wait for unauthenticated form to show
    const emailInput = await screen.findByLabelText(/email/i);
    const passwordInput = screen.getByLabelText(/^kata sandi/i);
    const submitBtn = screen.getByRole("button", { name: /^masuk$/i });

    // Submit empty -> client validation messages
    await user.click(submitBtn);
    expect(screen.getByText(/email wajib diisi/i)).toBeInTheDocument();
    expect(screen.getByText(/kata sandi wajib diisi/i)).toBeInTheDocument();

    // Toggle password visibility
    const toggleBtn = screen.getByRole("button", { name: /tampilkan kata sandi/i });
    expect(passwordInput).toHaveAttribute("type", "password");
    await user.click(toggleBtn);
    expect(passwordInput).toHaveAttribute("type", "text");

    // No open registration or unimplemented forgot-password links
    expect(screen.queryByRole("link", { name: /daftar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /lupa kata sandi/i })).not.toBeInTheDocument();

    // Fill valid credentials and submit
    await user.type(emailInput, "cashier@kulakan.id");
    await user.type(passwordInput, "StrongPass123!");
    await user.click(submitBtn);

    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/cashier");
    });
  });

  it("displays user-friendly Indonesian error alert on failed login without stack traces", async () => {
    const user = userEvent.setup();
    vi.spyOn(authService, "login").mockRejectedValue(
      new ApiClientError({
        status: 401,
        code: "UNAUTHORIZED",
        userTitle: "Autentikasi diperlukan",
        userMessage: "Email atau kata sandi tidak sesuai.",
        nextStep: "Periksa kembali kredensial Anda lalu silakan login kembali.",
      }),
    );

    renderWithProviders(<LoginForm />);
    await user.type(await screen.findByLabelText(/email/i), "wrong@kulakan.id");
    await user.type(screen.getByLabelText(/^kata sandi/i), "WrongPass!");
    await user.click(screen.getByRole("button", { name: /^masuk$/i }));

    expect(await screen.findByText(/email atau kata sandi tidak sesuai/i)).toBeInTheDocument();
    expect(screen.getByText(/langkah lanjut/i)).toBeInTheDocument();
  });

  it("restores authenticated session via CSRF hint + /auth/refresh and renders role-filtered navigation", async () => {
    const user = userEvent.setup();
    const owner = makeUser("store_owner");
    document.cookie = "kulakan_csrf_token=valid-csrf; path=/";

    vi.spyOn(authService, "refreshSession").mockResolvedValue({
      access_token: "restored-token",
      token_type: "bearer",
      expires_in: 900,
      user: owner,
    });
    vi.spyOn(notificationService, "getUnreadCount").mockResolvedValue({
      unread_count: 3,
      unresolved_count: 3,
      by_type: {},
      by_severity: {},
    });
    const logoutSpy = vi
      .spyOn(authService, "logout")
      .mockResolvedValue({ status: "ok", message: "Logged out" });

    mockPathname = "/dashboard";
    renderWithProviders(
      <AppShell>
        <div>Konten Dashboard</div>
      </AppShell>,
    );

    expect(await screen.findByText("Konten Dashboard")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /laporan keuangan/i })).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: /buka notifikasi \(3 belum dibaca\)/i }),
    ).toBeInTheDocument();

    // Logout requires confirmation dialog before calling backend logout
    await user.click(screen.getByRole("button", { name: /^keluar$/i }));
    expect(await screen.findByText(/keluar dari kulakan\?/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /ya, keluar/i }));

    await waitFor(() => {
      expect(logoutSpy).toHaveBeenCalledTimes(1);
      expect(mockReplace).toHaveBeenCalledWith("/login");
    });
  });

  it("blocks Supplier from accessing internal /dashboard route and shows AccessDeniedState", async () => {
    const supplier = makeUser("supplier");
    setAccessToken("sup-token", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(supplier);

    mockPathname = "/dashboard";
    renderWithProviders(
      <AppShell>
        <div>Rahasia Toko</div>
      </AppShell>,
    );

    expect(
      await screen.findByText(/anda tidak memiliki akses ke halaman ini/i),
    ).toBeInTheDocument();
    expect(screen.queryByText("Rahasia Toko")).not.toBeInTheDocument();
    const backLink = screen.getByRole("link", { name: /kembali ke beranda/i });
    expect(backLink).toHaveAttribute("href", "/supplier-portal");
  });

  it("redirects unauthenticated visitors on protected routes to /login?next=...", async () => {
    mockPathname = "/reports";
    renderWithProviders(
      <AppShell>
        <div>Laporan Privat</div>
      </AppShell>,
    );

    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/login?next=%2Freports");
    });
    expect(screen.queryByText("Laporan Privat")).not.toBeInTheDocument();
  });
});
