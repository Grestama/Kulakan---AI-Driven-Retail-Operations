import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { LoginForm } from "@/features/auth/LoginForm";
import { AccountProfileSection } from "@/features/account/AccountProfileSection";
import { SupplierQrAccessFeature } from "@/features/suppliers/SupplierQrAccessFeature";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS, canAccessRoute } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { authService, supplierService } from "@/services";
import { ApiClientError } from "@/types/api";
import type { AccountProfile, AuthenticatedUser } from "@/types/auth";

const mockReplace = vi.fn();
const mockPush = vi.fn();
let mockPathname = "/login";
let mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mockReplace, push: mockPush }),
  usePathname: () => mockPathname,
  useSearchParams: () => mockSearchParams,
}));

function makeUser(role: AuthenticatedUser["role"]): AuthenticatedUser {
  return {
    id: `u-${role}`,
    full_name: role === "supplier" ? "Pak Joko" : "Bu Sari",
    email: `${role}@gmail.com`,
    role,
    store_id: role === "system_admin" ? null : "store-1",
    is_active: true,
    account_status: "active",
    email_verified: true,
    avatar_url: "https://lh3.googleusercontent.com/a/avatar=s96-c",
    auth_providers: ["google"],
    permissions: [...BACKEND_ROLE_PERMISSIONS[role]],
  };
}

function renderWithApp(ui: React.ReactNode) {
  return render(
    <ToastProvider>
      <AuthProvider>{ui}</AuthProvider>
    </ToastProvider>,
  );
}

function installMockGisSdk() {
  let capturedCallback: ((resp: { credential?: string }) => void) | null = null;
  let capturedNonce: string | undefined;

  const initialize = vi.fn(
    (cfg: {
      client_id: string;
      callback: (resp: { credential?: string }) => void;
      nonce?: string;
    }) => {
      capturedCallback = cfg.callback;
      capturedNonce = cfg.nonce;
    },
  );
  const renderButton = vi.fn((host: HTMLElement) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "Continue with Google";
    btn.setAttribute("data-testid", "mock-gis-btn");
    host.appendChild(btn);
  });

  window.google = {
    accounts: {
      id: { initialize, renderButton },
    },
  };

  return {
    initialize,
    renderButton,
    triggerCredential(credential?: string) {
      capturedCallback?.({ credential });
    },
    getNonce: () => capturedNonce,
  };
}

describe("Phase 14 — Google Authentication, Onboarding, QR Linking & Account Profile UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockReplace.mockReset();
    mockPush.mockReset();
    mockPathname = "/login";
    mockSearchParams = new URLSearchParams();
    clearAccessToken();
    delete window.google;
  });

  it("shows honest disabled Continue with Google button when backend GOOGLE_CLIENT_ID is unconfigured", async () => {
    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: false,
      client_id: null,
      redirect_flow_enabled: false,
      scopes: ["openid", "email", "profile"],
    });

    renderWithApp(<LoginForm />);
    const btn = await screen.findByRole("button", { name: "Continue with Google" });
    expect(btn).toBeDisabled();
    expect(await screen.findByText(/GOOGLE_CLIENT_ID/i)).toBeInTheDocument();
  });

  it("initializes official GIS SDK, verifies ID token + nonce on backend, and redirects returning UMKM user to /dashboard", async () => {
    const gis = installMockGisSdk();
    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: true,
      client_id: "123456.apps.googleusercontent.com",
      redirect_flow_enabled: true,
      scopes: ["openid", "email", "profile"],
    });
    const verifySpy = vi.spyOn(authService, "verifyGoogleIdToken").mockResolvedValue({
      outcome: "authenticated",
      message: "Berhasil masuk dengan akun Google.",
      access_token: "jwt-owner",
      token_type: "bearer",
      expires_in: 900,
      user: makeUser("store_owner"),
      qr_verified: null,
      continuation_token: null,
      continuation_expires_in: null,
      google_email: null,
      google_name: null,
      google_avatar_url: null,
      existing_role: null,
      allowed_onboarding_flows: [],
      qr_context: null,
    });

    renderWithApp(<LoginForm />);
    await waitFor(() => expect(gis.initialize).toHaveBeenCalledTimes(1));
    expect(gis.renderButton).toHaveBeenCalledTimes(1);

    await act(async () => {
      gis.triggerCredential("header.payload.signature-rs256");
    });

    await waitFor(() =>
      expect(verifySpy).toHaveBeenCalledWith({
        id_token: "header.payload.signature-rs256",
        nonce: gis.getNonce(),
      }),
    );
    await waitFor(() => expect(mockReplace).toHaveBeenCalledWith("/dashboard"));
  });

  it("displays cancelled, pending approval, and network error states clearly", async () => {
    // 1. Cancelled via callback query param
    mockSearchParams = new URLSearchParams("google_error=cancelled");
    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: false,
      client_id: null,
      redirect_flow_enabled: false,
      scopes: ["openid", "email", "profile"],
    });
    const { unmount } = renderWithApp(<LoginForm />);
    expect(await screen.findByText("Login Google Dibatalkan")).toBeInTheDocument();
    unmount();

    // 2. Pending approval & network error via GIS callback
    mockSearchParams = new URLSearchParams();
    const gis = installMockGisSdk();
    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: true,
      client_id: "123456.apps.googleusercontent.com",
      redirect_flow_enabled: false,
      scopes: ["openid", "email", "profile"],
    });
    const verifySpy = vi.spyOn(authService, "verifyGoogleIdToken").mockRejectedValueOnce(
      new ApiClientError({
        status: 0,
        code: "NETWORK_ERROR",
        userTitle: "Koneksi gagal",
        userMessage: "Tidak dapat menghubungi server Kulakan.",
        nextStep: "Coba lagi.",
        isNetworkError: true,
        isRetryable: true,
      }),
    );

    renderWithApp(<LoginForm />);
    await waitFor(() => expect(gis.initialize).toHaveBeenCalledTimes(1));

    await act(async () => {
      gis.triggerCredential("tok-net-fail");
    });
    expect(await screen.findByText("Koneksi Terputus")).toBeInTheDocument();

    // Now account pending approval (403 ACCOUNT_PENDING_APPROVAL)
    verifySpy.mockRejectedValueOnce(
      new ApiClientError({
        status: 403,
        code: "ACCOUNT_PENDING_APPROVAL",
        userTitle: "Pending",
        userMessage: "Akun Anda menunggu persetujuan pemilik toko.",
        nextStep: "Hubungi pemilik toko.",
      }),
    );
    await act(async () => {
      gis.triggerCredential("tok-pending");
    });
    expect(await screen.findByText("Akun Menunggu Persetujuan")).toBeInTheDocument();
  });

  it("guides brand-new Google users through minimal UMKM onboarding WITHOUT self-selected cashier/admin options", async () => {
    const user = userEvent.setup();
    const gis = installMockGisSdk();
    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: true,
      client_id: "123456.apps.googleusercontent.com",
      redirect_flow_enabled: false,
      scopes: ["openid", "email", "profile"],
    });
    vi.spyOn(authService, "verifyGoogleIdToken").mockResolvedValue({
      outcome: "onboarding_required",
      message: "Lengkapi pendaftaran akun Kulakan Anda.",
      access_token: null,
      token_type: "bearer",
      expires_in: null,
      user: null,
      qr_verified: null,
      continuation_token: "cont-token-new-owner-1234567890",
      continuation_expires_in: 900,
      google_email: "baru@gmail.com",
      google_name: "Sari Baru",
      google_avatar_url: null,
      existing_role: null,
      allowed_onboarding_flows: ["umkm_owner"],
      qr_context: null,
    });
    const onboardSpy = vi.spyOn(authService, "onboardGoogleUmkm").mockResolvedValue({
      outcome: "authenticated",
      message: "Toko dibuat!",
      access_token: "jwt-new-owner",
      token_type: "bearer",
      expires_in: 900,
      user: makeUser("store_owner"),
      qr_verified: null,
      continuation_token: null,
      continuation_expires_in: null,
      google_email: null,
      google_name: null,
      google_avatar_url: null,
      existing_role: null,
      allowed_onboarding_flows: [],
      qr_context: null,
    });

    renderWithApp(<LoginForm />);
    await waitFor(() => expect(gis.initialize).toHaveBeenCalled());
    await act(async () => {
      gis.triggerCredential("tok-new-user");
    });

    expect(await screen.findByText("Lengkapi Akun Kulakan")).toBeInTheDocument();
    // Cashier, Store Admin, and Supplier MUST NOT be selectable during public /login onboarding
    expect(screen.queryByRole("tab", { name: /kasir/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /administrator/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /mitra pemasok/i })).not.toBeInTheDocument();

    const storeInput = screen.getByLabelText(/Nama Toko UMKM/i);
    await user.type(storeInput, "Toko Bakpia Sari");
    await user.click(screen.getByRole("button", { name: /Buat Toko & Masuk Dashboard/i }));

    await waitFor(() =>
      expect(onboardSpy).toHaveBeenCalledWith({
        continuation_token: "cont-token-new-owner-1234567890",
        full_name: "Sari Baru",
        store_name: "Toko Bakpia Sari",
        timezone: "Asia/Jakarta",
        business_type: "culinary",
        consignment_enabled: false,
        expiry_warning_days: 3,
        expiry_usable_until_policy: "inclusive_expiry_date",
      }),
    );
    await waitFor(() => expect(mockReplace).toHaveBeenCalledWith("/dashboard"));
  });

  it("enforces password verification before linking an existing local Kulakan account (no silent merge)", async () => {
    const user = userEvent.setup();
    const gis = installMockGisSdk();
    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: true,
      client_id: "123456.apps.googleusercontent.com",
      redirect_flow_enabled: false,
      scopes: ["openid", "email", "profile"],
    });
    vi.spyOn(authService, "verifyGoogleIdToken").mockResolvedValue({
      outcome: "link_required",
      message: "Masukkan kata sandi lama untuk menautkan akun Google.",
      access_token: null,
      token_type: "bearer",
      expires_in: null,
      user: null,
      qr_verified: null,
      continuation_token: "cont-link-12345678901234567890",
      continuation_expires_in: 900,
      google_email: "lama@toko.id",
      google_name: "Pemilik Lama",
      google_avatar_url: null,
      existing_role: "store_owner",
      allowed_onboarding_flows: [],
      qr_context: null,
    });
    const linkSpy = vi.spyOn(authService, "linkExistingGoogleAccount").mockResolvedValue({
      outcome: "authenticated",
      message: "Tertaut!",
      access_token: "jwt-linked",
      token_type: "bearer",
      expires_in: 900,
      user: makeUser("store_owner"),
      qr_verified: null,
      continuation_token: null,
      continuation_expires_in: null,
      google_email: null,
      google_name: null,
      google_avatar_url: null,
      existing_role: null,
      allowed_onboarding_flows: [],
      qr_context: null,
    });

    renderWithApp(<LoginForm />);
    await waitFor(() => expect(gis.initialize).toHaveBeenCalled());
    await act(async () => {
      gis.triggerCredential("tok-existing-email");
    });

    expect(await screen.findByText("Tautkan Akun Google Anda")).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^Kata Sandi Kulakan Saat Ini/i), "Rahasia123");
    await user.click(screen.getByRole("button", { name: /Verifikasi & Tautkan Google/i }));

    await waitFor(() =>
      expect(linkSpy).toHaveBeenCalledWith({
        continuation_token: "cont-link-12345678901234567890",
        password: "Rahasia123",
      }),
    );
  });

  it("SupplierQrAccessFeature blocks new supplier registration via Identity QR and directs to invite-only /supplier-portal/activate", async () => {
    mockPathname = "/supplier-portal/qr";
    const qrPayload = "KULAKAN:SUPPLIER:V1:UNLINKEDSUPPLIER12345678901234";
    mockSearchParams = new URLSearchParams(`code=${encodeURIComponent(qrPayload)}`);

    vi.spyOn(supplierService, "resolvePublicSupplierQRIdentity").mockResolvedValue({
      valid: true,
      status: "active",
      platform_name: "Kulakan",
      payload_version: "V1",
      store_name: "Toko Malioboro",
      supplier_name: "Gudeg Baru",
      supplier_code: "SUP-GDG-09",
      cooperation_status: "active",
      has_portal_account: false,
      requires_authentication: true,
      message: "Identitas terdaftar.",
    });

    renderWithApp(<SupplierQrAccessFeature />);
    expect(await screen.findByText("Gudeg Baru")).toBeInTheDocument();
    expect(
      await screen.findByRole("button", {
        name: /Buka Halaman Aktivasi Undangan Supplier/i,
      }),
    ).toBeInTheDocument();
  });

  it("AccountProfileSection separates internal Kulakan vs Google identity, updates display name, and revokes remote session", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-cashier", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("cashier"));

    const sampleProfile: AccountProfile = {
      id: "u-cashier",
      full_name: "Budi Kasir",
      email: "kasir@toko.id",
      email_verified: true,
      avatar_url: "https://lh3.googleusercontent.com/a/budi=s96-c",
      role: "cashier",
      account_status: "active",
      is_active: true,
      store_id: "store-1",
      store_name: "Toko Oleh-Oleh Malioboro",
      supplier_code: null,
      supplier_name: null,
      auth_providers: ["google", "local"],
      has_local_credentials: true,
      google_identity: {
        provider: "google",
        provider_email: "budi.google@gmail.com",
        provider_email_verified: true,
        provider_display_name: "Budi Google Name",
        provider_avatar_url: "https://lh3.googleusercontent.com/a/budi=s96-c",
        linked_at: "2026-12-01T08:00:00Z",
        last_authenticated_at: "2026-12-07T02:00:00Z",
      },
      can_edit_email: false,
      created_at: "2026-11-15T08:00:00Z",
      last_login_at: "2026-12-07T02:00:00Z",
    };

    vi.spyOn(authService, "getMyAccountProfile").mockResolvedValue(sampleProfile);
    const updateSpy = vi.spyOn(authService, "updateMyAccountProfile").mockResolvedValue({
      ...sampleProfile,
      full_name: "Budi Santoso",
    });
    vi.spyOn(authService, "listMySessions").mockResolvedValue({
      items: [
        {
          id: "sess-1",
          created_at: "2026-12-07T01:00:00Z",
          last_used_at: "2026-12-07T02:00:00Z",
          expires_at: "2026-12-14T01:00:00Z",
          user_agent: "Mozilla/5.0 Chrome Windows",
          ip_address: "127.0.0.1",
          is_current: true,
        },
        {
          id: "sess-2",
          created_at: "2026-12-06T01:00:00Z",
          last_used_at: "2026-12-06T12:00:00Z",
          expires_at: "2026-12-13T01:00:00Z",
          user_agent: "Mozilla/5.0 Safari Android",
          ip_address: "10.0.0.5",
          is_current: false,
        },
      ],
    });
    const revokeSpy = vi.spyOn(authService, "revokeMySession").mockResolvedValue({
      status: "ok",
      message: "Sesi berhasil dicabut.",
    });

    renderWithApp(<AccountProfileSection />);

    expect(await screen.findByText("Informasi Akun Internal Kulakan")).toBeInTheDocument();
    expect(screen.getByText("budi.google@gmail.com")).toBeInTheDocument();
    expect(screen.getByText("Budi Google Name")).toBeInTheDocument();
    expect(screen.getByText(/Email Utama \(Terkunci\)/i)).toBeInTheDocument();

    const nameInput = screen.getByLabelText(/Nama Tampilan Internal/i);
    await user.clear(nameInput);
    await user.type(nameInput, "Budi Santoso");
    await user.click(screen.getByRole("button", { name: /Simpan Nama/i }));
    await waitFor(() => expect(updateSpy).toHaveBeenCalledWith("Budi Santoso"));

    await user.click(screen.getByRole("button", { name: /^Cabut$/i }));
    await waitFor(() => expect(revokeSpy).toHaveBeenCalledWith("sess-2"));
  });

  it("RBAC isolates /account strictly to store roles while keeping supplier inside /supplier-portal", () => {
    expect(canAccessRoute(makeUser("store_owner"), "/account")).toBe(true);
    expect(canAccessRoute(makeUser("store_admin"), "/account")).toBe(true);
    expect(canAccessRoute(makeUser("cashier"), "/account")).toBe(true);
    expect(canAccessRoute(makeUser("supplier"), "/account")).toBe(false);
    expect(canAccessRoute(makeUser("system_admin"), "/account")).toBe(false);
  });
});
