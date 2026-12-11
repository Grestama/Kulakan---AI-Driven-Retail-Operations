import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthExperience } from "@/features/auth/AuthExperience";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { clearAccessToken } from "@/lib/auth/session-store";
import { authService, supplierService } from "@/services";
import type { AuthenticatedUser } from "@/types/auth";

const mockReplace = vi.fn();
const mockPush = vi.fn();
let mockPathname = "/login";
let mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mockReplace, push: mockPush }),
  usePathname: () => mockPathname,
  useSearchParams: () => mockSearchParams,
}));

function makeUser(role: "store_owner" | "supplier"): AuthenticatedUser {
  return {
    id: `u-${role}-reg`,
    full_name: role === "supplier" ? "Pak Joko Bakpia" : "Budi Santoso",
    email: role === "supplier" ? "joko@supplier.id" : "budi@warungkita.id",
    role,
    store_id: "store-reg-1",
    is_active: true,
    account_status: "active",
    email_verified: false,
    auth_providers: ["local"],
    permissions: [...BACKEND_ROLE_PERMISSIONS[role]],
  };
}

function renderExperience(initialMode: "login" | "register" = "login") {
  return render(
    <ToastProvider>
      <AuthProvider>
        <AuthExperience initialMode={initialMode} />
      </AuthProvider>
    </ToastProvider>,
  );
}

describe("Sign In / Decluttered UMKM & Supplier Sign Up + Interactive 3D Showcase", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockReplace.mockReset();
    mockPush.mockReset();
    mockPathname = "/login";
    mockSearchParams = new URLSearchParams();
    clearAccessToken();

    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: false,
      client_id: null,
      redirect_flow_enabled: false,
      scopes: ["openid", "email", "profile"],
    });
  });

  it("completes decluttered 2-step UMKM registration without cramped buttons", async () => {
    const user = userEvent.setup();
    const regSpy = vi.spyOn(authService, "registerUmkm").mockResolvedValue({
      access_token: "jwt-new-umkm",
      token_type: "bearer",
      expires_in: 900,
      user: makeUser("store_owner"),
    });

    renderExperience("login");

    expect(await screen.findByText("Masuk ke Akun")).toBeInTheDocument();
    expect(screen.getByText(/Nota Pintar & Stok FEFO untuk UMKM/i)).toBeInTheDocument();

    // Switch to Daftar tab
    await user.click(screen.getByRole("tab", { name: "Daftar" }));
    expect(await screen.findByRole("heading", { name: "Daftar UMKM" })).toBeInTheDocument();

    // Step 1: Account info
    await user.type(screen.getByLabelText(/Nama Lengkap/i), "Budi Santoso");
    await user.type(screen.getByLabelText(/^Email/i), "Budi@WarungKita.id");
    await user.type(screen.getByLabelText(/^Kata Sandi/i), "Rahasia2026!");
    expect(screen.getByText("Kuat")).toBeInTheDocument();

    await user.type(screen.getByLabelText(/^Konfirmasi Kata Sandi/i), "Rahasia2026!");
    await user.click(screen.getByRole("button", { name: /^Lanjut$/i }));

    // Step 2: Clean Store profile (Google button hidden on Step 2)
    expect(screen.queryByRole("button", { name: /Daftar dengan Google/i })).not.toBeInTheDocument();
    await user.type(await screen.findByLabelText(/Nama Toko UMKM/i), "Warung Nusantara Budi");

    // Select Hybrid from clean Tipe Usaha dropdown
    await user.selectOptions(screen.getByLabelText(/Tipe Usaha/i), "hybrid");

    // Optional settings collapsed cleanly -> expand & adjust expiry alert + policy
    await user.click(screen.getByText(/Pengaturan tambahan/i));
    await user.selectOptions(screen.getByLabelText(/Peringatan Kedaluwarsa/i), "5");
    await user.selectOptions(
      screen.getByLabelText(/Kebijakan Pakai Batch/i),
      "strict_before_expiry",
    );
    expect(
      screen.getByRole("checkbox", { name: /Aktifkan Modul Konsinyasi/i }),
    ).toBeChecked();

    await user.click(
      screen.getByRole("checkbox", { name: /Saya mendaftar sebagai Pemilik Toko UMKM/i }),
    );
    await user.click(screen.getByRole("button", { name: /Buat Akun/i }));

    await waitFor(() =>
      expect(regSpy).toHaveBeenCalledWith({
        full_name: "Budi Santoso",
        email: "budi@warungkita.id",
        password: "Rahasia2026!",
        store_name: "Warung Nusantara Budi",
        business_type: "hybrid",
        timezone: "Asia/Jakarta",
        consignment_enabled: true,
        expiry_warning_days: 5,
        expiry_usable_until_policy: "strict_before_expiry",
      }),
    );
    await waitFor(() => expect(mockReplace).toHaveBeenCalledWith("/dashboard"));
  }, 15000);

  it("completes 2-step invite-based Supplier registration directly inside Daftar mode", async () => {
    const user = userEvent.setup();
    const resolveSpy = vi
      .spyOn(supplierService, "resolvePublicActivationInvitation")
      .mockResolvedValue({
        valid: true,
        status: "pending",
        store_name: "Toko Malioboro",
        supplier_name: "Bakpia Sari",
        supplier_code: "SUP-BKP",
        requires_email_match: true,
        requires_owner_approval: false,
        expires_at: "2026-12-20T10:00:00Z",
        message: "Undangan valid.",
      });
    const supRegSpy = vi.spyOn(authService, "registerSupplier").mockResolvedValue({
      outcome: "authenticated",
      message: "Akun aktif!",
      access_token: "jwt-sup",
      token_type: "bearer",
      expires_in: 900,
      user: makeUser("supplier"),
      store_name: "Toko Malioboro",
      supplier_name: "Bakpia Sari",
      supplier_code: "SUP-BKP",
    });

    renderExperience("register");
    expect(await screen.findByRole("heading", { name: "Daftar UMKM" })).toBeInTheDocument();

    // Switch account kind to Supplier
    await user.click(screen.getByRole("radio", { name: /Supplier/i }));
    expect(await screen.findByRole("heading", { name: "Daftar Supplier" })).toBeInTheDocument();

    // Step 1: Resolve UMKM activation code
    await user.type(
      screen.getByLabelText(/Kode Undangan \/ QR Aktivasi/i),
      "KULAKAN:ACTIVATE:V1:TokenValid1234567890",
    );
    await user.click(screen.getByRole("button", { name: /Periksa Undangan/i }));

    await waitFor(() =>
      expect(resolveSpy).toHaveBeenCalledWith("KULAKAN:ACTIVATE:V1:TokenValid1234567890"),
    );
    expect(await screen.findByText("Bakpia Sari")).toBeInTheDocument();

    // Step 2: Fill Supplier credentials & submit
    await user.type(screen.getByLabelText(/^Email/i), "joko@supplier.id");
    await user.type(screen.getByLabelText(/^Kata Sandi/i), "SupplierPass2026");
    await user.type(screen.getByLabelText(/^Konfirmasi Kata Sandi/i), "SupplierPass2026");
    await user.type(screen.getByLabelText(/No\. WhatsApp/i), "081234567890");
    await user.click(screen.getByRole("button", { name: /Aktifkan Akun/i }));

    await waitFor(() =>
      expect(supRegSpy).toHaveBeenCalledWith({
        activation_token: "KULAKAN:ACTIVATE:V1:TokenValid1234567890",
        full_name: "Bakpia Sari",
        email: "joko@supplier.id",
        password: "SupplierPass2026",
        whatsapp_phone: "081234567890",
      }),
    );
    await waitFor(() => expect(mockReplace).toHaveBeenCalledWith("/supplier-portal"));
  }, 15000);
});
