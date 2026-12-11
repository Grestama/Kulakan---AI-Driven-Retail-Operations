import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SupplierPortalShell } from "@/components/layout/SupplierPortalShell";
import { SupplierPortalFeature } from "@/features/suppliers/SupplierPortalFeature";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { authService, notificationService, supplierService } from "@/services";
import type { AuthenticatedUser } from "@/types/auth";
import type { ShipmentRecord } from "@/types/shipment";
import type { SupplierPortalOverviewResponse } from "@/types/supplier";

const routerReplaceMock = vi.fn();
const routerPushMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: routerReplaceMock, push: routerPushMock }),
  usePathname: () => "/supplier-portal",
  useSearchParams: () => new URLSearchParams(),
}));

function makeSupplierUser(): AuthenticatedUser {
  return {
    id: "u-supplier-r5",
    full_name: "Pak Joko R5",
    email: "supplier.r5@kulakan.id",
    role: "supplier",
    store_id: "store-r5",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS.supplier],
  };
}

function makeOverview(): SupplierPortalOverviewResponse {
  return {
    currency: "IDR",
    period_preset: "current_month",
    period_start: "2026-12-01",
    period_end: "2026-12-09",
    generated_at: "2026-12-09T02:00:00Z",
    expiry_warning_days: 7,
    unread_notifications_count: 1,
    profile: {
      supplier_id: "sup-r5",
      supplier_code: "SUP-R5-01",
      name: "Pemasok Bakpia R5",
      contact_person: "Pak Joko",
      phone: "081234567890",
      email: "supplier.r5@kulakan.id",
      address: "Yogyakarta",
      business_location: "Yogyakarta",
      cooperation_status: "active",
      qr_is_active: true,
      has_qr_identity: true,
      store_name: "Warung Kuliner R5",
      store_timezone: "Asia/Jakarta",
    },
    kpis: {
      units_received_in_period: 20,
      units_received_total: 20,
      units_sold_in_period: 5,
      units_remaining_active: 15,
      units_returned_in_period: 0,
      units_damaged_in_period: 0,
      units_expired_in_period: 0,
      units_returned_or_damaged_in_period: 0,
      live_gross_consignment_sales: "125000.00",
      live_discount_adjustment: "0.00",
      live_return_damage_adjustment: "0.00",
      live_net_consignment_sales: "125000.00",
      live_estimated_entitlement: "100000.00",
      approved_settlement_entitlement: "100000.00",
      paid_settlement_entitlement: "0.00",
      pending_settlement_count: 1,
      paid_settlement_count: 0,
      disputed_settlement_count: 0,
      has_unresolved_terms: false,
      unresolved_terms_notes: [],
    },
    products: [
      {
        product_id: "prod-r5",
        product_name: "Bakpia Kacang Hijau",
        category: "Makanan Basah",
        unit: "box",
        product_status: "active",
        relationship_status: "active",
        first_received_at: "2026-12-01T08:00:00Z",
        last_received_at: "2026-12-04T08:00:00Z",
        units_received_total: 20,
        units_received_in_period: 20,
        units_sold_total: 5,
        units_sold_in_period: 5,
        units_remaining_active: 15,
        units_returned_total: 0,
        units_returned_in_period: 0,
        units_damaged_total: 0,
        units_damaged_in_period: 0,
        units_expired_total: 0,
        units_expired_in_period: 0,
        active_batch_count: 1,
        nearest_expiry_date: "2026-12-15",
        nearest_expiry_state: "normal",
        days_until_nearest_expiry: 6,
        estimated_net_sales_in_period: "125000.00",
        estimated_entitlement_in_period: "100000.00",
      },
    ],
    batches: [],
    receipts: [],
    sales_history: [],
    agreements: [],
    settlements: [
      {
        id: "stl-r5-1",
        statement_number: "STL-R5-001",
        period_start: "2026-12-01",
        period_end: "2026-12-09",
        currency: "IDR",
        status: "ready_for_settlement",
        consignment_units_sold: 5,
        consignment_units_returned: 0,
        consignment_units_damaged: 0,
        gross_consignment_sales: "125000.00",
        discount_adjustment: "0.00",
        return_damage_adjustment: "0.00",
        net_consignment_sales: "125000.00",
        supplier_entitlement_amount: "100000.00",
        has_unresolved_terms: false,
        settled_at: null,
        settlement_method: null,
        settlement_reference: null,
        settlement_note: null,
        created_at: "2026-12-09T01:00:00Z",
      },
    ],
    activities: [],
    operational_disclaimer: "Estimasi berjalan bersifat operasional.",
  };
}

describe("Phase R5.1 — Supplier Portal Web Shipment & Self-Service Dispute Actions", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  });

  it("allows supplier to submit shipment via web modal & dispute ready_for_settlement statement", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-r5", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeSupplierUser());
    vi.spyOn(notificationService, "getUnreadCount").mockResolvedValue({
      unread_count: 1,
      unresolved_count: 1,
      by_type: {},
      by_severity: {},
    });
    vi.spyOn(supplierService, "getMyPortalOverview").mockResolvedValue(makeOverview());
    vi.spyOn(supplierService, "listMyShipments").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 25,
    });

    const createdShipment: ShipmentRecord = {
      id: "shp-r5-1",
      store_id: "store-r5",
      supplier_id: "sup-r5",
      supplier_name: "Pemasok Bakpia R5",
      supplier_code: "SUP-R5-01",
      agreement_id: null,
      shipment_number: "SHP-20261209-R5TEST",
      batch_qr_code: "BATCHQR12345678901234567890",
      batch_qr_payload: "KULAKAN:BATCH:V1:BATCHQR12345678901234567890",
      tracking_url: "http://localhost:3000/supplier-portal/shipments/BATCHQR12345678901234567890",
      batch_qr_svg: "<svg></svg>",
      batch_qr_png_data_uri: "data:image/png;base64,R5QR",
      source_channel: "manual",
      is_demo: false,
      status: "awaiting_receipt",
      whatsapp_sender_e164: null,
      confirmed_by_supplier_at: "2026-12-09T02:00:00Z",
      received_receipt_id: null,
      accepted_by_user_id: null,
      accepted_at: null,
      rejected_reason: null,
      notes: "Dikirim pagi",
      items: [
        {
          id: "shpi-1",
          shipment_id: "shp-r5-1",
          line_number: 1,
          declared_product_id: "prod-r5",
          declared_product_name: "Bakpia Kacang Hijau",
          declared_quantity: 12,
          declared_unit: "box",
          received_product_id: null,
          received_product_name_snapshot: null,
          accepted_quantity: 0,
          damaged_quantity: 0,
          rejected_quantity: 0,
          expiration_date: null,
          expiration_status: "unknown_needs_inspection",
          inspection_status: "pending",
          notes: null,
          consignment_receipt_item_id: null,
        },
      ],
      revisions: [],
      created_at: "2026-12-09T02:00:00Z",
      updated_at: "2026-12-09T02:00:00Z",
    };

    const createSpy = vi
      .spyOn(supplierService, "createMyShipment")
      .mockResolvedValue(createdShipment);
    const disputeSpy = vi
      .spyOn(supplierService, "disputeMySettlement")
      .mockResolvedValue({ status: "disputed" });

    render(
      <ToastProvider>
        <AuthProvider>
          <SupplierPortalShell>
            <SupplierPortalFeature />
          </SupplierPortalShell>
        </AuthProvider>
      </ToastProvider>,
    );

    expect(await screen.findByRole("heading", { name: "Pemasok Bakpia R5" })).toBeInTheDocument();
    const desktopNav = screen.getByRole("navigation", { name: "Navigasi Portal Pemasok" });

    // 1. Navigate to Riwayat Titipan & open "Ajukan Pengiriman Baru"
    await user.click(within(desktopNav).getByRole("button", { name: /Riwayat Titipan/i }));
    await user.click(await screen.findByRole("button", { name: /Ajukan Pengiriman Baru/i }));

    const qtyInput = screen.getByLabelText("Jumlah baris 1");
    await user.clear(qtyInput);
    await user.type(qtyInput, "12");
    await user.click(screen.getByRole("button", { name: /Kirim & Terbitkan Batch QR/i }));

    await waitFor(() =>
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          items: [
            expect.objectContaining({
              product_id: "prod-r5",
              product_name: "Bakpia Kacang Hijau",
              quantity: 12,
              unit: "box",
            }),
          ],
        }),
      ),
    );
    expect(await screen.findByText(/KULAKAN:BATCH:V1:BATCHQR12345678901234567890/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Selesai" }));

    // 2. Navigate to Bagi Hasil & submit settlement dispute
    await user.click(within(desktopNav).getByRole("button", { name: /Bagi Hasil/i }));
    await user.click(await screen.findByRole("button", { name: /Ajukan Sanggahan/i }));

    const reasonInput = screen.getByLabelText(/Alasan \/ Selisih yang Perlu Diperiksa/i);
    await user.type(reasonInput, "Selisih 2 box antara nota kirim dan penjualan");
    await user.click(screen.getByRole("button", { name: /Kirim Sanggahan/i }));

    await waitFor(() =>
      expect(disputeSpy).toHaveBeenCalledWith(
        "stl-r5-1",
        "Selisih 2 box antara nota kirim dan penjualan",
      ),
    );
    expect(await screen.findByText(/Sanggahan Terkirim/i)).toBeInTheDocument();
  }, 15000);
});
