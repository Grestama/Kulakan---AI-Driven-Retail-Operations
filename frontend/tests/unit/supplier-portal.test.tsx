import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SupplierPortalShell } from "@/components/layout/SupplierPortalShell";
import { SupplierPortalFeature } from "@/features/suppliers/SupplierPortalFeature";
import { SupplierQrAccessFeature } from "@/features/suppliers/SupplierQrAccessFeature";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS, canAccessRoute } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { authService, notificationService, supplierService } from "@/services";
import { ApiClientError } from "@/types/api";
import type { AuthenticatedUser } from "@/types/auth";
import type {
  SupplierPortalOverviewResponse,
  SupplierPortalProductDetailResponse,
} from "@/types/supplier";

const routerReplaceMock = vi.fn();
const routerPushMock = vi.fn();
let currentPathname = "/supplier-portal";
let currentSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: routerReplaceMock, push: routerPushMock }),
  usePathname: () => currentPathname,
  useSearchParams: () => currentSearchParams,
}));

function makeUser(role: AuthenticatedUser["role"]): AuthenticatedUser {
  return {
    id: `u-${role}`,
    full_name: role === "supplier" ? "Pak Joko Bakpia" : "Bu Sari Owner",
    email: `${role}@kulakan.id`,
    role,
    store_id: "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS[role]],
  };
}

function makePortalOverview(
  overrides?: Partial<SupplierPortalOverviewResponse>,
): SupplierPortalOverviewResponse {
  return {
    currency: "IDR",
    period_preset: "current_month",
    period_start: "2026-12-01",
    period_end: "2026-12-07",
    generated_at: "2026-12-07T02:00:00Z",
    expiry_warning_days: 7,
    unread_notifications_count: 2,
    profile: {
      supplier_id: "sup-1",
      supplier_code: "SUP-BKP-01",
      name: "Bakpia Pathok 25",
      contact_person: "Pak Joko",
      phone: "081234567890",
      email: "bakpia@kulakan.id",
      address: "Jl. AIP KS Tubun No. 25, Yogyakarta",
      business_location: "Yogyakarta",
      cooperation_status: "active",
      qr_is_active: true,
      has_qr_identity: true,
      store_name: "Toko Oleh-Oleh Malioboro",
      store_timezone: "Asia/Jakarta",
    },
    kpis: {
      units_received_in_period: 20,
      units_received_total: 50,
      units_sold_in_period: 6,
      units_remaining_active: 11,
      units_returned_in_period: 2,
      units_damaged_in_period: 1,
      units_expired_in_period: 0,
      units_returned_or_damaged_in_period: 3,
      live_gross_consignment_sales: "240000.00",
      live_discount_adjustment: "0.00",
      live_return_damage_adjustment: "0.00",
      live_net_consignment_sales: "240000.00",
      live_estimated_entitlement: "192000.00",
      approved_settlement_entitlement: "192000.00",
      paid_settlement_entitlement: "0.00",
      pending_settlement_count: 1,
      paid_settlement_count: 0,
      disputed_settlement_count: 0,
      has_unresolved_terms: false,
      unresolved_terms_notes: [],
    },
    products: [
      {
        product_id: "prod-1",
        product_name: "Bakpia Kacang Hijau",
        category: "Makanan Basah",
        unit: "box",
        product_status: "active",
        relationship_status: "active",
        first_received_at: "2026-12-01T08:00:00Z",
        last_received_at: "2026-12-04T08:00:00Z",
        units_received_total: 50,
        units_received_in_period: 20,
        units_sold_total: 36,
        units_sold_in_period: 6,
        units_remaining_active: 11,
        units_returned_total: 2,
        units_returned_in_period: 2,
        units_damaged_total: 1,
        units_damaged_in_period: 1,
        units_expired_total: 0,
        units_expired_in_period: 0,
        active_batch_count: 1,
        nearest_expiry_date: "2026-12-12",
        nearest_expiry_state: "expiring_soon",
        days_until_nearest_expiry: 5,
        estimated_net_sales_in_period: "240000.00",
        estimated_entitlement_in_period: "192000.00",
      },
    ],
    batches: [
      {
        id: "batch-1",
        product_id: "prod-1",
        product_name: "Bakpia Kacang Hijau",
        unit: "box",
        batch_code: "BCH-BKP-001",
        batch_reference: "LOT-01",
        receipt_number: "RCP-202612-001",
        received_at: "2026-12-04T08:00:00Z",
        initial_quantity: 20,
        remaining_quantity: 11,
        sold_quantity: 6,
        returned_quantity: 2,
        damaged_quantity: 1,
        expired_quantity: 0,
        expiry_date: "2026-12-12",
        expiration_status: "known",
        expiry_state: "expiring_soon",
        days_until_expiry: 5,
        status: "active",
      },
    ],
    receipts: [
      {
        id: "rec-1",
        receipt_number: "RCP-202612-001",
        agreement_number: "AGR-2026-001",
        received_at: "2026-12-04T08:00:00Z",
        confirmed_at: "2026-12-04T08:15:00Z",
        inventory_posting_status: "posted",
        notes: "Titipan pagi kondisi baik",
        total_units_received: 20,
        items: [
          {
            id: "ri-1",
            product_id: "prod-1",
            product_name: "Bakpia Kacang Hijau",
            unit: "box",
            batch_reference: "LOT-01",
            quantity_received: 20,
            quantity_sold: 6,
            quantity_returned: 2,
            quantity_damaged: 1,
            quantity_expired: 0,
            quantity_remaining: 11,
            expiration_date: "2026-12-12",
            expiration_status: "known",
          },
        ],
      },
    ],
    sales_history: [
      {
        id: "sl-1",
        sold_at: "2026-12-05T05:00:00Z",
        transaction_number: "TRX-20261205-001",
        product_id: "prod-1",
        product_name: "Bakpia Kacang Hijau",
        batch_code: "BCH-BKP-001",
        quantity: 6,
        unit_sale_price: "40000.00",
        gross_amount: "240000.00",
        net_amount: "240000.00",
        sharing_scheme: "percentage",
        supplier_rate_pct: "80.00",
        supplier_share_amount: "192000.00",
        line_type: "sale",
        note: null,
      },
    ],
    agreements: [
      {
        id: "agr-1",
        agreement_number: "AGR-2026-001",
        version: 1,
        status: "active",
        effective_from: "2026-01-01",
        effective_until: null,
        terms_summary: "Bagi hasil 80% pemasok, retur ditanggung pemasok.",
        sharing_scheme: "percentage",
        supplier_rate_pct: "80.00",
        store_rate_pct: "20.00",
        default_supplier_unit_price: null,
        damage_policy: "supplier_borne",
        return_policy: "returnable",
        discount_policy: "net_after_discount",
        is_terms_valid: true,
        terms_validation_error: null,
      },
    ],
    settlements: [
      {
        id: "stl-1",
        statement_number: "STL-202612-001",
        period_start: "2026-12-01",
        period_end: "2026-12-06",
        currency: "IDR",
        status: "ready_for_settlement",
        consignment_units_sold: 6,
        consignment_units_returned: 2,
        consignment_units_damaged: 1,
        gross_consignment_sales: "240000.00",
        discount_adjustment: "0.00",
        return_damage_adjustment: "0.00",
        net_consignment_sales: "240000.00",
        supplier_entitlement_amount: "192000.00",
        has_unresolved_terms: false,
        settled_at: null,
        settlement_method: null,
        settlement_reference: null,
        settlement_note: null,
        created_at: "2026-12-06T10:00:00Z",
      },
    ],
    activities: [
      {
        id: "act-1",
        event_type: "sale_verified",
        occurred_at: "2026-12-05T05:00:00Z",
        title: "Penjualan terverifikasi",
        description: "6 box Bakpia Kacang Hijau terjual lunas",
        product_name: "Bakpia Kacang Hijau",
        batch_code: "BCH-BKP-001",
        reference_code: "TRX-20261205-001",
        quantity_delta: -6,
        amount: "192000.00",
      },
    ],
    operational_disclaimer:
      "Angka estimasi berjalan bersumber dari penjualan lunas terverifikasi dan bersifat operasional (bukan akuntansi formal).",
    ...overrides,
  };
}

function makeProductDetail(): SupplierPortalProductDetailResponse {
  const ov = makePortalOverview();
  return {
    currency: "IDR",
    period_preset: "current_month",
    period_start: "2026-12-01",
    period_end: "2026-12-07",
    generated_at: "2026-12-07T02:00:00Z",
    product: ov.products[0],
    lifecycle: {
      received_total: 50,
      available_active: 11,
      sold_total: 36,
      returned_total: 2,
      damaged_total: 1,
      expired_total: 0,
      other_adjustment_net: 0,
    },
    batches: ov.batches,
    receipts: ov.receipts,
    sales_history: ov.sales_history,
    movements: [
      {
        id: "mv-1",
        occurred_at: "2026-12-04T08:15:00Z",
        batch_id: "batch-1",
        batch_code: "BCH-BKP-001",
        movement_type: "stock_in",
        quantity_change: 20,
        quantity_before: 0,
        quantity_after: 20,
        reference_type: "consignment_receipt",
        reference_code: "RCP-202612-001",
        reason: "Penerimaan konsinyasi pagi",
        description: null,
      },
      {
        id: "mv-2",
        occurred_at: "2026-12-05T05:00:00Z",
        batch_id: "batch-1",
        batch_code: "BCH-BKP-001",
        movement_type: "sale_deduction",
        quantity_change: -6,
        quantity_before: 20,
        quantity_after: 14,
        reference_type: "sale",
        reference_code: "TRX-20261205-001",
        reason: null,
        description: null,
      },
    ],
    operational_disclaimer: ov.operational_disclaimer,
  };
}

function renderWithApp(ui: React.ReactNode) {
  return render(
    <ToastProvider>
      <AuthProvider>{ui}</AuthProvider>
    </ToastProvider>,
  );
}

describe("Phase 13 — Isolated Supplier Tracking Portal & QR Identity Gate", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    routerReplaceMock.mockReset();
    routerPushMock.mockReset();
    currentPathname = "/supplier-portal";
    currentSearchParams = new URLSearchParams();
    clearAccessToken();
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  });

  it("renders dedicated 6-tab SupplierPortalShell WITHOUT UMKM sidebar menus and navigates all 6 sections", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-sup", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("supplier"));
    vi.spyOn(notificationService, "getUnreadCount").mockResolvedValue({
      unread_count: 2,
      unresolved_count: 2,
      by_type: {},
      by_severity: {},
    });
    const overviewSpy = vi
      .spyOn(supplierService, "getMyPortalOverview")
      .mockResolvedValue(makePortalOverview());
    const detailSpy = vi
      .spyOn(supplierService, "getMyProductDetail")
      .mockResolvedValue(makeProductDetail());
    const qrSpy = vi.spyOn(supplierService, "getSupplierQR").mockResolvedValue({
      supplier_id: "sup-1",
      store_id: "store-1",
      supplier_code: "SUP-BKP-01",
      supplier_name: "Bakpia Pathok 25",
      qr_code_id: "qr-1",
      payload: "KULAKAN:SUPPLIER:V1:ABCDEFGHIJKLMNOPQRSTUVWXYZ1234",
      payload_version: "V1",
      is_active: true,
      issued_at: "2026-12-01T00:00:00Z",
      svg_image: "<svg></svg>",
      png_data_uri: "data:image/png;base64,AAAA",
    });

    renderWithApp(
      <SupplierPortalShell>
        <SupplierPortalFeature />
      </SupplierPortalShell>,
    );

    // Header + 5 primary KPIs visible on default Ringkasan tab
    expect(await screen.findByRole("heading", { name: "Bakpia Pathok 25" })).toBeInTheDocument();
    expect(screen.getByText("Toko Oleh-Oleh Malioboro")).toBeInTheDocument();
    expect(screen.getByText("Dititipkan")).toBeInTheDocument();
    expect(screen.getByText("Terjual")).toBeInTheDocument();
    expect(screen.getByText("Stok Tersisa")).toBeInTheDocument();
    expect(screen.getByText(/Retur & Rusak/i)).toBeInTheDocument();
    expect(screen.getByText("Estimasi Hak Bagi Hasil")).toBeInTheDocument();

    // UMKM store administration menus MUST NOT render inside SupplierPortalShell
    expect(screen.queryByText("Point of Sale")).not.toBeInTheDocument();
    expect(screen.queryByText("Scan Nota")).not.toBeInTheDocument();
    expect(screen.queryByText("Laporan Keuangan")).not.toBeInTheDocument();
    expect(screen.queryByText("Pengaturan")).not.toBeInTheDocument();

    const desktopNav = screen.getByRole("navigation", { name: "Navigasi Portal Pemasok" });

    // Switch period to Tahun Ini
    await user.click(screen.getByRole("button", { name: "Tahun Ini" }));
    await waitFor(() =>
      expect(overviewSpy).toHaveBeenCalledWith(
        expect.objectContaining({ period: "current_year" }),
      ),
    );

    // Switch to custom range and apply
    await user.click(screen.getByRole("button", { name: "Rentang Khusus" }));
    const startInput = screen.getByLabelText("Dari Tanggal");
    const endInput = screen.getByLabelText("Sampai Tanggal");
    await user.clear(startInput);
    await user.type(startInput, "2026-11-01");
    await user.clear(endInput);
    await user.type(endInput, "2026-11-30");
    await user.click(screen.getByRole("button", { name: "Terapkan" }));
    await waitFor(() =>
      expect(overviewSpy).toHaveBeenCalledWith({
        period: "custom",
        start_date: "2026-11-01",
        end_date: "2026-11-30",
      }),
    );

    // 02. Produk Saya + open StockMovement ledger drawer
    await user.click(within(desktopNav).getByRole("button", { name: /Produk Saya/i }));
    expect(await screen.findByText(/Produk Saya \(1\)/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Lacak Stok/i }));
    await waitFor(() => expect(detailSpy).toHaveBeenCalledWith("prod-1", expect.any(Object)));
    expect(await screen.findByText(/Catatan Pergerakan Stok \(2\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Penerimaan konsinyasi pagi/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Tutup panel" }));

    // 03. Riwayat Titipan
    await user.click(within(desktopNav).getByRole("button", { name: /Riwayat Titipan/i }));
    expect(await screen.findByText(/RCP-202612-001/i)).toBeInTheDocument();

    // 04. Penjualan & Stok
    await user.click(within(desktopNav).getByRole("button", { name: /Penjualan & Stok/i }));
    expect(await screen.findByText(/TRX-20261205-001/i)).toBeInTheDocument();

    // 05. Bagi Hasil
    await user.click(within(desktopNav).getByRole("button", { name: /Bagi Hasil/i }));
    expect(await screen.findByText(/AGR-2026-001/i)).toBeInTheDocument();
    expect(screen.getByText(/STL-202612-001/i)).toBeInTheDocument();
    expect(screen.getByText(/Skema Persentase: Hak Pemasok 80%/i)).toBeInTheDocument();

    // 06. Profil & QR (lazy fetches getSupplierQR only when opened)
    expect(qrSpy).not.toHaveBeenCalled();
    await user.click(within(desktopNav).getByRole("button", { name: /Profil & QR/i }));
    await waitFor(() => expect(qrSpy).toHaveBeenCalledWith("sup-1"));
    expect(
      await screen.findByText(/KULAKAN:SUPPLIER:V1:ABCDEFGHIJKLMNOPQRSTUVWXYZ1234/i),
    ).toBeInTheDocument();
  }, 15000);

  it("QR gate displays non-sensitive identity badge and requires login for unauthenticated scans", async () => {
    currentPathname = "/supplier-portal/qr";
    const sampleQr = "KULAKAN:SUPPLIER:V1:ABCDEFGHIJKLMNOPQRSTUVWXYZ1234";
    currentSearchParams = new URLSearchParams(`code=${encodeURIComponent(sampleQr)}`);

    vi.spyOn(supplierService, "resolvePublicSupplierQRIdentity").mockResolvedValue({
      valid: true,
      status: "active",
      platform_name: "Kulakan",
      payload_version: "V1",
      store_name: "Toko Oleh-Oleh Malioboro",
      supplier_name: "Bakpia Pathok 25",
      supplier_code: "SUP-BKP-01",
      cooperation_status: "active",
      has_portal_account: true,
      requires_authentication: true,
      message: "Identitas terdaftar. Silakan masuk untuk membuka portal.",
    });

    renderWithApp(
      <SupplierPortalShell>
        <SupplierQrAccessFeature />
      </SupplierPortalShell>,
    );

    expect(await screen.findByText("Bakpia Pathok 25")).toBeInTheDocument();
    expect(screen.getByText("SUP-BKP-01")).toBeInTheDocument();
    const loginLink = screen.getByRole("link", {
      name: /Masuk untuk Verifikasi & Buka Portal/i,
    });
    expect(loginLink).toHaveAttribute(
      "href",
      expect.stringContaining("/login?next="),
    );
    // Must NEVER display financial entitlement on unauthenticated scan
    expect(screen.queryByText(/Rp 192\.000/i)).not.toBeInTheDocument();
  });

  it("QR gate blocks revoked QR and rejects payment QRIS payloads", async () => {
    const user = userEvent.setup();
    currentPathname = "/supplier-portal/qr";
    const resolveSpy = vi.spyOn(supplierService, "resolvePublicSupplierQRIdentity");

    // 1. Revoked QR
    resolveSpy.mockResolvedValueOnce({
      valid: false,
      status: "revoked",
      platform_name: "Kulakan",
      payload_version: "V1",
      store_name: null,
      supplier_name: null,
      supplier_code: null,
      cooperation_status: null,
      has_portal_account: false,
      requires_authentication: true,
      message: "Kartu QR lama sudah dicabut.",
    });

    renderWithApp(<SupplierQrAccessFeature />);
    const input = screen.getByLabelText("Kode Identitas QR Pemasok");
    await user.type(input, "KULAKAN:SUPPLIER:V1:REVOKEDTOKEN123456789012345678");
    await user.click(screen.getByRole("button", { name: /Periksa Identitas QR/i }));
    expect(await screen.findByText("Kartu QR Telah Dicabut")).toBeInTheDocument();

    // 2. Payment QRIS payload rejected by backend
    resolveSpy.mockRejectedValueOnce(
      new ApiClientError({
        status: 400,
        code: "INVALID_SUPPLIER_QR",
        userTitle: "Format QR Tidak Valid",
        userMessage: "QRIS pembayaran tidak dapat digunakan sebagai QR identitas pemasok.",
        nextStep: "Gunakan kartu QR identitas Kulakan yang diberikan pemilik toko.",
        isRetryable: false,
      }),
    );
    await user.clear(input);
    await user.type(input, "00020101021226660014ID.CO.QRIS.WWW");
    await user.click(screen.getByRole("button", { name: /Periksa Identitas QR/i }));
    expect(await screen.findByText(/QRIS pembayaran tidak dapat digunakan/i)).toBeInTheDocument();
  });

  it("QR gate auto-verifies matching supplier session and unlocks portal CTA", async () => {
    const user = userEvent.setup();
    currentPathname = "/supplier-portal/qr";
    const qrA = "KULAKAN:SUPPLIER:V1:MATCHINGSUPPLIER12345678901234";
    currentSearchParams = new URLSearchParams(`code=${encodeURIComponent(qrA)}`);

    setAccessToken("tok-sup-a", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("supplier"));
    vi.spyOn(supplierService, "resolvePublicSupplierQRIdentity").mockResolvedValue({
      valid: true,
      status: "active",
      platform_name: "Kulakan",
      payload_version: "V1",
      store_name: "Toko Oleh-Oleh Malioboro",
      supplier_name: "Bakpia Pathok 25",
      supplier_code: "SUP-BKP-01",
      cooperation_status: "active",
      has_portal_account: true,
      requires_authentication: true,
      message: "Identitas terdaftar.",
    });
    vi.spyOn(supplierService, "verifyMySupplierQR").mockResolvedValue({
      verified: true,
      supplier_code: "SUP-BKP-01",
      supplier_name: "Bakpia Pathok 25",
      store_name: "Toko Oleh-Oleh Malioboro",
      qr_is_active: true,
      message: "Kepemilikan kartu QR cocok dengan akun pemasok Anda.",
    });

    renderWithApp(<SupplierQrAccessFeature />);
    expect(await screen.findByText("Kepemilikan QR Terverifikasi")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Buka Portal Tracking Saya/i }));
    expect(routerPushMock).toHaveBeenCalledWith("/supplier-portal");
  });

  it("QR gate blocks cross-supplier ownership mismatch (403)", async () => {
    currentPathname = "/supplier-portal/qr";
    const qrB = "KULAKAN:SUPPLIER:V1:OTHERSUPPLIERTOKEN123456789012";
    currentSearchParams = new URLSearchParams(`code=${encodeURIComponent(qrB)}`);

    setAccessToken("tok-sup-a", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("supplier"));
    vi.spyOn(supplierService, "resolvePublicSupplierQRIdentity").mockResolvedValue({
      valid: true,
      status: "active",
      platform_name: "Kulakan",
      payload_version: "V1",
      store_name: "Toko Oleh-Oleh Malioboro",
      supplier_name: "Gudeg Yu Djum",
      supplier_code: "SUP-GDG-02",
      cooperation_status: "active",
      has_portal_account: true,
      requires_authentication: true,
      message: "Identitas terdaftar.",
    });
    vi.spyOn(supplierService, "verifyMySupplierQR").mockRejectedValue(
      new ApiClientError({
        status: 403,
        code: "SUPPLIER_QR_MISMATCH",
        userTitle: "Akses Ditolak",
        userMessage: "Kartu QR ini terdaftar untuk mitra pemasok lain.",
        nextStep: "Gunakan kartu QR Anda sendiri atau keluar untuk berganti akun.",
        isRetryable: false,
      }),
    );

    renderWithApp(<SupplierQrAccessFeature />);
    expect(await screen.findByText("Kepemilikan QR Tidak Cocok")).toBeInTheDocument();
    expect(screen.getByText(/terdaftar untuk mitra pemasok lain/i)).toBeInTheDocument();
  });

  it("RBAC strips query strings cleanly for post-login redirect to /supplier-portal/qr?code=...", () => {
    const supplier = makeUser("supplier");
    const owner = makeUser("store_owner");

    expect(
      canAccessRoute(supplier, "/supplier-portal/qr?code=KULAKAN%3ASUPPLIER%3AV1%3ATEST"),
    ).toBe(true);
    expect(canAccessRoute(supplier, "/dashboard?period=today")).toBe(false);
    expect(
      canAccessRoute(owner, "/supplier-portal/qr?code=KULAKAN%3ASUPPLIER%3AV1%3ATEST"),
    ).toBe(false);
    expect(canAccessRoute(owner, "/dashboard?period=today")).toBe(true);
  });
});
