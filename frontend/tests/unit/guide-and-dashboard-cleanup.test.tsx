import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GuideFeature } from "@/features/guide/GuideFeature";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS, canAccessRoute } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { authService } from "@/services";
import type { AuthenticatedUser } from "@/types/auth";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/guide",
  useSearchParams: () => new URLSearchParams(),
}));

function makeUser(role: AuthenticatedUser["role"]): AuthenticatedUser {
  return {
    id: `u-${role}`,
    full_name: `Pengguna ${role}`,
    email: `${role}@kulakan.id`,
    role,
    store_id: role === "system_admin" ? null : "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS[role]],
  };
}

describe("GuideFeature — Panduan, FAQ & Persyaratan", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it("allows store_owner, store_admin, and cashier to access /guide while blocking supplier", () => {
    expect(canAccessRoute(makeUser("store_owner"), "/guide")).toBe(true);
    expect(canAccessRoute(makeUser("store_admin"), "/guide")).toBe(true);
    expect(canAccessRoute(makeUser("cashier"), "/guide")).toBe(true);
    expect(canAccessRoute(makeUser("supplier"), "/guide")).toBe(false);
  });

  it("renders workflow steps, interactive FAQ accordion, policy requirements, and live search", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-guide-owner", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));

    render(
      <ToastProvider>
        <AuthProvider>
          <GuideFeature />
        </AuthProvider>
      </ToastProvider>,
    );

    expect(await screen.findByText("Panduan, FAQ & Persyaratan")).toBeInTheDocument();
    expect(screen.getByText("Catat Pembelian & Scan Nota")).toBeInTheDocument();
    expect(screen.getByText("Pantau Stok & Urutan FEFO")).toBeInTheDocument();

    // Switch to FAQ tab and toggle accordion item
    await user.click(screen.getByRole("tab", { name: /FAQ/i }));
    const qButton = screen.getByRole("button", {
      name: /Mengapa peringatan 'Harga Naik' masih kosong/i,
    });
    expect(qButton).toHaveAttribute("aria-expanded", "false");
    await user.click(qButton);
    expect(qButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/minimal 2 nota pembelian terverifikasi/i)).toBeInTheDocument();

    // Switch to Persyaratan tab
    await user.click(screen.getByRole("tab", { name: /Persyaratan & Kebijakan/i }));
    expect(screen.getByText("Persyaratan Foto Nota & Verifikasi")).toBeInTheDocument();
    expect(screen.getByText("Kebijakan Masa Simpan & FEFO")).toBeInTheDocument();

    // Filter using search input
    const searchBox = screen.getByPlaceholderText(/Cari panduan, FEFO, OCR, QR/i);
    await user.type(searchBox, "QRIS");
    expect(screen.queryByText("Persyaratan Foto Nota & Verifikasi")).not.toBeInTheDocument();
  });
});
