import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Sidebar } from "@/components/layout/Sidebar";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { OcrFeature } from "@/features/ocr/OcrFeature";
import {
  OPERATIONAL_STATE_STANDARDS,
  PRODUCT_SCOPE_CATALOG,
  resolveOcrOperationalStatus,
} from "@/lib/config/moduleStatus";
import { setAccessToken, clearAccessToken } from "@/lib/auth/session-store";
import { BACKEND_ROLE_PERMISSIONS, getVisibleNavigationItems } from "@/lib/permissions/rbac";
import { authService, ocrService, systemService } from "@/services";
import type { AuthenticatedUser, UserRole } from "@/types/auth";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/ocr",
  useSearchParams: () => new URLSearchParams(),
}));

function makeUser(role: UserRole): AuthenticatedUser {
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

function renderWithApp(ui: React.ReactNode) {
  return render(
    <ToastProvider>
      <AuthProvider>{ui}</AuthProvider>
    </ToastProvider>,
  );
}

describe("Phase 2 — Product Scope Refinement & Core Workflow Alignment", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it("Sidebar groups Nota Pintar core workflow first and collapses optional modules by default on /dashboard", async () => {
    const user = userEvent.setup();
    const owner = makeUser("store_owner");
    const items = getVisibleNavigationItems(owner);

    render(
      <Sidebar
        user={owner}
        items={items}
        pathname="/dashboard"
        onRequestLogout={vi.fn()}
      />,
    );

    expect(screen.getByText("Alur Utama")).toBeInTheDocument();
    expect(screen.getByText("Pendukung")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Scan Nota$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Stok & Batch$/i })).toBeInTheDocument();

    const optionalToggle = screen.getByRole("button", { name: /Modul Opsional \(2\)/i });
    expect(optionalToggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: /Point of Sale/i })).not.toBeInTheDocument();

    await user.click(optionalToggle);
    expect(optionalToggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: /Point of Sale/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Konsinyasi & WA/i })).toBeInTheDocument();
  });

  it("Sidebar auto-expands Modul Opsional when visiting /pos or for Cashier role", () => {
    const owner = makeUser("store_owner");
    const { rerender } = render(
      <Sidebar
        user={owner}
        items={getVisibleNavigationItems(owner)}
        pathname="/pos"
        onRequestLogout={vi.fn()}
      />,
    );
    expect(screen.getByRole("link", { name: /Point of Sale/i })).toBeInTheDocument();

    const cashier = makeUser("cashier");
    rerender(
      <Sidebar
        user={cashier}
        items={getVisibleNavigationItems(cashier)}
        pathname="/pos"
        onRequestLogout={vi.fn()}
      />,
    );
    expect(screen.getByRole("link", { name: /Point of Sale/i })).toBeInTheDocument();
  });

  it("resolveOcrOperationalStatus never claims stock is added when receipt is unposted", () => {
    expect(
      resolveOcrOperationalStatus({
        processing_status: "approved",
        downstream_posting_status: "not_posted",
      }).label,
    ).toBe("Disetujui — Belum Masuk Stok");

    expect(
      resolveOcrOperationalStatus({
        processing_status: "approved",
        downstream_posting_status: "posted_to_inventory",
      }).label,
    ).toBe("Berhasil Disimpan (Stok)");

    expect(
      resolveOcrOperationalStatus({
        processing_status: "needs_review",
        downstream_posting_status: "not_posted",
      }).label,
    ).toBe("Menunggu Pemeriksaan");

    expect(
      resolveOcrOperationalStatus({
        processing_status: "failed",
        downstream_posting_status: "not_posted",
      }).label,
    ).toBe("Gagal Diproses");
  });

  it("OcrFeature defaults to purchase_receipt, links manual inventory fallback, and displays inactive OCR notice", async () => {
    setAccessToken("tok-owner-phase2", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));
    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 30,
    });
    vi.spyOn(systemService, "getCapabilities").mockResolvedValue({
      product_focus: "nota_pintar",
      environment: "test",
      ocr: {
        status: "inactive",
        label: "Belum Aktif",
        detail: "Mesin OCR otomatis sedang dinonaktifkan pada konfigurasi server.",
        is_optional: false,
        ai_inference_enabled: false,
        provider: "paddleocr_http",
        provider_configured: false,
        live_field_dataset_verified: false,
      },
      voice_ai: {
        status: "inactive",
        label: "Belum Aktif (Opsional)",
        detail: "Opsional",
        is_optional: true,
        provider: "whisper",
        nlu_provider: "rule_based",
        regional_languages_supported: [],
        live_audio_verified: false,
      },
      whatsapp: {
        status: "simulated",
        label: "Mode Demo / Simulasi (Opsional)",
        detail: "Demo",
        is_optional: true,
        mode: "demo",
        demo_mode_enabled: true,
        cloud_api_configured: false,
      },
      qris_payment: {
        status: "not_configured",
        label: "Belum Dikonfigurasi (Opsional)",
        detail: "Not configured",
        is_optional: true,
        provider: "midtrans",
        server_webhook_verification_configured: false,
        verification_method: "server_webhook_sha512",
      },
      google_auth: {
        status: "not_configured",
        label: "Belum Dikonfigurasi",
        detail: "Not configured",
        is_optional: false,
        configured: false,
      },
      storage: {
        provider: "local",
        private_access_enforced: true,
      },
    });

    renderWithApp(<OcrFeature />);

    const docTypeSelect = (await screen.findByLabelText(/Jenis Dokumen/i)) as HTMLSelectElement;
    expect(docTypeSelect.value).toBe("purchase_receipt");

    await waitFor(() => {
      expect(screen.getByText(/Ekstraksi OCR Otomatis Belum Aktif/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: /Catat Stok Manual/i })).toHaveAttribute(
      "href",
      "/inventory",
    );
  });

  it("PRODUCT_SCOPE_CATALOG and OPERATIONAL_STATE_STANDARDS cover all required categories", () => {
    const tiers = new Set(PRODUCT_SCOPE_CATALOG.map((item) => item.tier));
    expect(tiers).toEqual(new Set(["core", "supporting", "optional", "roadmap"]));
    expect(Object.keys(OPERATIONAL_STATE_STANDARDS)).toEqual([
      "empty",
      "in_progress",
      "awaiting_review",
      "ready_to_confirm",
      "saved",
      "failed",
      "action_required",
    ]);
  });
});
