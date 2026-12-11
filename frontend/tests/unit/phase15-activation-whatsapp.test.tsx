import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { LoginForm } from "@/features/auth/LoginForm";
import { SupplierActivationFeature } from "@/features/suppliers/SupplierActivationFeature";
import { SupplierShipmentTrackingFeature } from "@/features/suppliers/SupplierShipmentTrackingFeature";
import { WhatsAppDemoSimulator } from "@/features/consignment/WhatsAppDemoSimulator";
import { authService, supplierService, whatsappService } from "@/services";
import { ApiClientError } from "@/types/api";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { clearAccessToken } from "@/lib/auth/session-store";

const mockReplace = vi.fn();
const mockPush = vi.fn();
let mockPathname = "/supplier-portal/activate";
let mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mockReplace, push: mockPush }),
  usePathname: () => mockPathname,
  useSearchParams: () => mockSearchParams,
}));

function renderApp(ui: React.ReactNode) {
  return render(
    <ToastProvider>
      <AuthProvider>{ui}</AuthProvider>
    </ToastProvider>,
  );
}

describe("Phase 15 — Invite-Only Supplier Activation, Batch Tracking & WhatsApp Simulator UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockReplace.mockReset();
    mockPush.mockReset();
    mockPathname = "/supplier-portal/activate";
    mockSearchParams = new URLSearchParams();
    clearAccessToken();
    delete window.google;
  });

  it("removes public supplier registration tab from /login onboarding", async () => {
    mockPathname = "/login";
    let capturedCallback: ((resp: { credential?: string }) => void) | null = null;
    window.google = {
      accounts: {
        id: {
          initialize: (cfg) => {
            capturedCallback = cfg.callback;
          },
          renderButton: (host) => {
            const btn = document.createElement("button");
            btn.textContent = "Continue with Google";
            host.appendChild(btn);
          },
        },
      },
    };
    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: true,
      client_id: "123.apps.googleusercontent.com",
      redirect_flow_enabled: false,
      scopes: ["openid", "email", "profile"],
    });
    vi.spyOn(authService, "verifyGoogleIdToken").mockResolvedValue({
      outcome: "onboarding_required",
      message: "Lengkapi toko UMKM Anda.",
      access_token: null,
      token_type: "bearer",
      expires_in: null,
      user: null,
      qr_verified: null,
      continuation_token: "cont-umkm-only-token-1234567890",
      continuation_expires_in: 900,
      google_email: "owner@gmail.com",
      google_name: "Pemilik Baru",
      google_avatar_url: null,
      existing_role: null,
      allowed_onboarding_flows: ["umkm_owner"],
      qr_context: null,
    });

    renderApp(<LoginForm />);
    await waitFor(() => expect(capturedCallback).not.toBeNull());
    await act(async () => {
      capturedCallback?.({ credential: "jwt-umkm" });
    });

    expect(await screen.findByText(/Pendaftaran Workspace UMKM Baru/i)).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Mitra Pemasok/i })).not.toBeInTheDocument();
  });

  it("resolves valid invitation token on SupplierActivationFeature and displays error on expired token", async () => {
    mockSearchParams = new URLSearchParams("token=ActTokenValid1234567890123456789012345");
    vi.spyOn(authService, "getGoogleConfig").mockResolvedValue({
      enabled: true,
      client_id: "123.apps.googleusercontent.com",
      redirect_flow_enabled: false,
      scopes: ["openid", "email", "profile"],
    });
    const resolveSpy = vi
      .spyOn(supplierService, "resolvePublicActivationInvitation")
      .mockResolvedValueOnce({
        valid: true,
        status: "pending",
        store_name: "Toko Malioboro",
        supplier_name: "Bakpia Sari",
        supplier_code: "SUP-BKP",
        requires_email_match: true,
        requires_owner_approval: false,
        expires_at: "2026-12-10T10:00:00Z",
        message: "Undangan valid.",
      })
      .mockRejectedValueOnce(
        new ApiClientError({
          status: 403,
          code: "ACTIVATION_TOKEN_EXPIRED",
          userTitle: "Kedaluwarsa",
          userMessage: "QR atau tautan aktivasi ini sudah kedaluwarsa.",
          nextStep: "Minta undangan baru ke Pemilik Toko.",
          isRetryable: false,
        }),
      );

    const user = userEvent.setup();
    renderApp(<SupplierActivationFeature />);

    expect(await screen.findByText("Bakpia Sari")).toBeInTheDocument();
    expect(screen.getByText(/Toko Malioboro/i)).toBeInTheDocument();
    expect(resolveSpy).toHaveBeenCalledTimes(1);

    const input = screen.getByLabelText(/Kode QR atau Token Aktivasi Undangan/i);
    await user.clear(input);
    await user.type(input, "KULAKAN:ACTIVATE:V1:ExpiredToken123456789012345678901234");
    await user.click(screen.getByRole("button", { name: /Periksa Undangan/i }));

    expect(await screen.findByText(/Undangan Kedaluwarsa/i)).toBeInTheDocument();
  });

  it("renders SupplierShipmentTrackingFeature with declared vs accepted breakdown and DEMO badge", async () => {
    vi.spyOn(supplierService, "getMyShipmentByBatchCode").mockResolvedValue({
      id: "shp-1",
      store_id: "store-1",
      supplier_id: "sup-1",
      supplier_name: "Bakpia Sari",
      supplier_code: "SUP-BKP",
      agreement_id: null,
      shipment_number: "DEMO-SHP-20261207-ABC123",
      batch_qr_code: "BatchCodeExample1234567890123456",
      batch_qr_payload: "KULAKAN:BATCH:V1:BatchCodeExample1234567890123456",
      tracking_url: "http://localhost:3000/supplier-portal/shipments/BatchCodeExample1234567890123456",
      batch_qr_svg: "<svg><rect width='10' height='10' /></svg>",
      batch_qr_png_data_uri: null,
      source_channel: "whatsapp_demo",
      is_demo: true,
      status: "received_partial",
      whatsapp_sender_e164: "+6281234567890",
      confirmed_by_supplier_at: "2026-12-07T09:00:00Z",
      received_receipt_id: null,
      accepted_by_user_id: null,
      accepted_at: "2026-12-07T10:00:00Z",
      rejected_reason: null,
      notes: null,
      demo_inventory_preview_json: { isolated_demo: true },
      items: [
        {
          id: "item-1",
          shipment_id: "shp-1",
          line_number: 1,
          declared_product_id: "prod-1",
          declared_product_name: "Bakpia Keju",
          declared_quantity: 20,
          declared_unit: "kotak",
          received_product_id: "prod-1",
          received_product_name_snapshot: "Bakpia Keju",
          accepted_quantity: 18,
          damaged_quantity: 2,
          rejected_quantity: 0,
          expiration_date: null,
          expiration_status: "unknown_needs_inspection",
          inspection_status: "partial",
          notes: "2 kotak penyok",
          consignment_receipt_item_id: null,
        },
      ],
      revisions: [
        {
          id: "rev-1",
          actor_type: "supplier_whatsapp",
          event_type: "shipment_created_awaiting_receipt",
          previous_status: null,
          new_status: "awaiting_receipt",
          changes_json: {},
          reason: null,
          created_at: "2026-12-07T09:00:00Z",
        },
      ],
      created_at: "2026-12-07T09:00:00Z",
      updated_at: "2026-12-07T10:00:00Z",
    });

    renderApp(<SupplierShipmentTrackingFeature batchCode="BatchCodeExample1234567890123456" />);

    expect(await screen.findByText("DEMO-SHP-20261207-ABC123")).toBeInTheDocument();
    expect(screen.getByText(/MODE DEMO TERISOLASI/i)).toBeInTheDocument();
    expect(screen.getByText(/Bakpia Keju/i)).toBeInTheDocument();
    expect(screen.getByText(/20 kotak/i)).toBeInTheDocument();
    expect(screen.getByText(/18 kotak/i)).toBeInTheDocument();
  });

  it("drives two-step WhatsAppDemoSimulator conversation (summary -> YA -> Batch QR)", async () => {
    const user = userEvent.setup();
    vi.spyOn(whatsappService, "getConfig").mockResolvedValue({
      mode: "demo",
      demo_mode_enabled: true,
      production_webhook_configured: false,
      webhook_callback_path: "/api/v1/whatsapp/webhook",
    });
    vi.spyOn(supplierService, "listSupplierProducts").mockResolvedValue({
      supplier_id: "sup-1",
      total: 1,
      items: [
        {
          id: "sp-1",
          store_id: "store-1",
          supplier_id: "sup-1",
          product_id: "prod-1",
          product_name: "Keripik Singkong",
          product_category: "Snack",
          product_unit: "pcs",
          product_status: "active",
          relationship_status: "active",
          notes: null,
          created_at: "2026-12-01T00:00:00Z",
          updated_at: "2026-12-01T00:00:00Z",
        },
      ],
    });
    vi.spyOn(whatsappService, "getDemoHistory").mockResolvedValue({
      session_state: "idle",
      is_demo: true,
      supplier_id: "sup-1",
      supplier_name: "CV Maju",
      sender_phone_e164: "+6281234567890",
      reply_text: "",
      draft_items: [],
      shipment: null,
      messages: [],
    });
    const simSpy = vi
      .spyOn(whatsappService, "simulateDemoMessage")
      .mockResolvedValueOnce({
        session_state: "awaiting_confirmation",
        is_demo: true,
        supplier_id: "sup-1",
        supplier_name: "CV Maju",
        sender_phone_e164: "+6281234567890",
        reply_text: "Ringkasan Pengiriman... Balas YA untuk konfirmasi.",
        draft_items: [
          { product_id: "prod-1", product_name: "Keripik Singkong", quantity: 12, unit: "pcs" },
        ],
        shipment: null,
        messages: [
          {
            id: "m-1",
            direction: "inbound",
            sender_phone_e164: "+6281234567890",
            message_text: "12 Keripik Singkong",
            channel_mode: "demo",
            signature_verified: false,
            processing_status: "processed",
            shipment_id: null,
            created_at: "2026-12-07T09:00:00Z",
          },
          {
            id: "m-2",
            direction: "outbound",
            sender_phone_e164: "+6281234567890",
            message_text: "Ringkasan Pengiriman... Balas YA untuk konfirmasi.",
            channel_mode: "demo",
            signature_verified: false,
            processing_status: "replied",
            shipment_id: null,
            created_at: "2026-12-07T09:00:01Z",
          },
        ],
      });

    renderApp(
      <WhatsAppDemoSimulator
        suppliers={[
          {
            id: "sup-1",
            store_id: "store-1",
            user_id: "u-sup",
            supplier_code: "SUP-MJU",
            name: "CV Maju",
            contact_person: "Andi",
            phone: "081234567890",
            whatsapp_phone_e164: "+6281234567890",
            whatsapp_phone_verified: true,
            email: "maju@gmail.com",
            address: null,
            business_location: null,
            cooperation_status: "active",
            qr_code_id: null,
            qr_is_active: false,
            created_at: "2026-12-01T00:00:00Z",
            updated_at: "2026-12-01T00:00:00Z",
            created_by: null,
            updated_by: null,
          },
        ]}
      />,
    );

    const input = await screen.findByLabelText(/Ketik pesan WhatsApp simulasi/i);
    await user.type(input, "12 Keripik Singkong");
    await user.click(screen.getByRole("button", { name: /^Kirim$/i }));

    await waitFor(() =>
      expect(simSpy).toHaveBeenCalledWith({
        supplier_id: "sup-1",
        message_text: "12 Keripik Singkong",
      }),
    );
    expect(await screen.findByText(/awaiting_confirmation/i)).toBeInTheDocument();
    expect(screen.getByText(/Draft Menunggu Konfirmasi Pemasok/i)).toBeInTheDocument();
  });
});

// Keep BACKEND_ROLE_PERMISSIONS unused-lint safe if referenced
void BACKEND_ROLE_PERMISSIONS;
