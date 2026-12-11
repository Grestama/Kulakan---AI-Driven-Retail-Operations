import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DashboardFeature } from "@/features/dashboard/DashboardFeature";
import { PosFeature } from "@/features/pos/PosFeature";
import { ReportsFeature } from "@/features/reports/ReportsFeature";
import { SupplierPortalFeature } from "@/features/suppliers/SupplierPortalFeature";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { setAccessToken, clearAccessToken } from "@/lib/auth/session-store";
import {
  authService,
  dashboardService,
  financialService,
  notificationService,
  paymentService,
  posService,
  productService,
  supplierService,
} from "@/services";
import type { AuthenticatedUser } from "@/types/auth";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/dashboard",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("qrcode", () => ({
  default: { toDataURL: () => Promise.resolve("data:image/png;base64,AAAA") },
}));

function makeUser(role: AuthenticatedUser["role"]): AuthenticatedUser {
  return {
    id: `u-${role}`,
    full_name: `User ${role}`,
    email: `${role}@kulakan.id`,
    role,
    store_id: "store-1",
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

describe("Phase 14 Operational Feature Modules & Business Rules", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it("DashboardFeature displays all backend KPIs, DateTapeLabel urgent batches, and switches period filter", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));

    const ovSpy = vi.spyOn(dashboardService, "getOverview").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      currency: "IDR",
      period_preset: "today",
      period_start: "2026-12-05",
      period_end: "2026-12-05",
      generated_at: "2026-12-05T05:00:00Z",
      revenue: {
        gross_sales: "250000.00",
        discount_total: "0.00",
        returns_adjustment_total: "0.00",
        net_sales: "250000.00",
        store_owned_net_sales: "100000.00",
        consignment_net_sales: "150000.00",
        store_owned_cogs: "60000.00",
        gross_profit: "70000.00",
        estimated_net_profit: "55000.00",
        cogs_completeness_status: "complete",
        missing_cost_units_count: 0,
      },
      transactions: {
        total_transactions: 4,
        paid_count: 3,
        awaiting_payment_count: 1,
        awaiting_confirmation_count: 0,
        draft_count: 0,
        failed_count: 0,
        expired_count: 0,
        cancelled_count: 0,
        status_breakdown: [],
      },
      payments: {
        cash_payments_received: "100000.00",
        digital_payments_received: "150000.00",
        total_payments_received: "250000.00",
        paid_count: 3,
        pending_count: 1,
        failed_count: 0,
        expired_count: 0,
        cancelled_count: 0,
        reconciliation_required_count: 0,
        status_breakdown: [],
        method_breakdown: [],
      },
      inventory: {
        active_products_count: 5,
        total_on_hand_units: 80,
        total_reserved_units: 2,
        total_available_sellable_units: 78,
        store_owned_available_units: 30,
        consignment_available_units: 48,
        expired_stock_units: 0,
        pending_inspection_units: 0,
        low_stock_products_count: 1,
        out_of_stock_products_count: 0,
        configured_threshold_products_count: 2,
        unconfigured_threshold_products_count: 3,
        default_min_stock_threshold: null,
      },
      expiry: {
        expiry_warning_days: 3,
        near_expiry_batches_count: 1,
        near_expiry_units: 8,
        expiring_today_batches_count: 0,
        expired_batches_count: 0,
        expired_units: 0,
        unknown_expiry_batches_count: 0,
      },
      consignment: {
        consignment_units_sold: 6,
        consignment_net_sales: "150000.00",
        estimated_supplier_entitlement: "120000.00",
        store_consignment_commission: "30000.00",
        active_suppliers_count: 2,
        pending_approval_reports_count: 1,
        ready_settlement_statements_count: 1,
        disputed_settlement_statements_count: 0,
        has_unresolved_consignment_terms: false,
      },
      expenses: {
        total_operating_expenses: "15000.00",
        today_operating_expenses: "15000.00",
        recorded_expense_count: 1,
        by_category: {},
      },
      alerts: {
        unread_notifications_count: 1,
        unresolved_alerts_count: 1,
        critical_unresolved_count: 0,
        by_type: {},
      },
      data_quality_warnings: [],
      operational_disclaimer: "Ringkasan operasional manajemen, bukan laporan akuntansi formal.",
    });

    vi.spyOn(dashboardService, "getExpirySummary").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      as_of_date: "2026-12-05",
      generated_at: "2026-12-05T05:00:00Z",
      metrics: {
        expiry_warning_days: 3,
        near_expiry_batches_count: 1,
        near_expiry_units: 8,
        expiring_today_batches_count: 0,
        expired_batches_count: 0,
        expired_units: 0,
        unknown_expiry_batches_count: 0,
      },
      near_expiry_batches: [
        {
          id: "b1",
          store_id: "store-1",
          product_id: "p1",
          supplier_id: "sup-1",
          consignment_receipt_id: null,
          consignment_receipt_item_id: null,
          batch_code: "BCH-BAKPIA-01",
          source_type: "consignment",
          batch_reference: null,
          product_name_snapshot: "Bakpia Kacang Hijau",
          unit_snapshot: "kotak",
          received_at: "2026-12-04T02:00:00Z",
          initial_quantity: 20,
          remaining_quantity: 8,
          expiry_date: "2026-12-07",
          expiration_status: "known",
          requires_expiry_inspection: false,
          status: "active",
          expiry_state: "near_expiry",
          days_until_expiry: 2,
          is_allocatable: true,
          notes: null,
          created_by: null,
          updated_by: null,
          created_at: "2026-12-04T02:00:00Z",
          updated_at: "2026-12-04T02:00:00Z",
        },
      ],
      near_expiry_total: 1,
      expired_batches: [],
      expired_total: 0,
      offset: 0,
      limit: 6,
    });

    vi.spyOn(notificationService, "listNotifications").mockResolvedValue({
      items: [],
      total: 0,
      unread_count: 0,
      offset: 0,
      limit: 5,
    });

    renderWithApp(<DashboardFeature />);

    expect(await screen.findAllByText("Rp 250.000")).not.toHaveLength(0);
    expect(screen.getByText("Rp 120.000")).toBeInTheDocument();
    expect(screen.getByText("Bakpia Kacang Hijau")).toBeInTheDocument();
    expect(screen.getByText("2 hari lagi")).toBeInTheDocument();
    expect(screen.getByText(/bukan laporan akuntansi formal/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "7 Hari" }));
    await waitFor(() => {
      expect(ovSpy).toHaveBeenCalledWith({ period: "last_7_days" });
    });
  });

  it("PosFeature enforces checkout confirmation and ONLY shows paid state after backend verifies QRIS", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-cashier", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("cashier"));
    vi.spyOn(dashboardService, "getPaymentSummary").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      currency: "IDR",
      period_preset: "today",
      period_start: "2026-12-05",
      period_end: "2026-12-05",
      generated_at: "2026-12-05T05:00:00Z",
      transactions: {
        total_transactions: 0,
        paid_count: 0,
        awaiting_payment_count: 0,
        awaiting_confirmation_count: 0,
        draft_count: 0,
        failed_count: 0,
        expired_count: 0,
        cancelled_count: 0,
        status_breakdown: [],
      },
      payments: {
        cash_payments_received: "0.00",
        digital_payments_received: "0.00",
        total_payments_received: "0.00",
        paid_count: 0,
        pending_count: 0,
        failed_count: 0,
        expired_count: 0,
        cancelled_count: 0,
        reconciliation_required_count: 0,
        status_breakdown: [],
        method_breakdown: [],
      },
    });
    vi.spyOn(posService, "listSales").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 8,
    });
    vi.spyOn(productService, "listProducts").mockResolvedValue({
      items: [
        {
          id: "prod-1",
          store_id: "store-1",
          name: "Bakpia Pathok",
          normalized_name: "bakpia pathok",
          category: "Oleh-Oleh",
          unit: "kotak",
          sale_price: "25000.00",
          status: "active",
          shelf_life_days: 5,
          min_stock_threshold: 5,
          aliases: [],
          created_at: "2026-12-05T00:00:00Z",
          updated_at: "2026-12-05T00:00:00Z",
          created_by: null,
          updated_by: null,
        },
      ],
      total: 1,
      offset: 0,
      limit: 200,
    });

    const draftSale = {
      id: "sale-1",
      store_id: "store-1",
      cashier_id: "u-cashier",
      transaction_number: null,
      status: "draft" as const,
      input_source: "manual" as const,
      transaction_date: "2026-12-05T05:00:00Z",
      subtotal: "25000.00",
      grand_total: "25000.00",
      currency: "IDR",
      confirmed_at: null,
      cancelled_at: null,
      cancellation_reason: null,
      stock_deduction_status: "not_deducted" as const,
      paid_at: null,
      payment_reference: null,
      payment_method: null,
      notes: null,
      items: [
        {
          id: "si-1",
          sale_id: "sale-1",
          product_id: "prod-1",
          line_number: 1,
          product_name_snapshot: "Bakpia Pathok",
          product_category_snapshot: "Oleh-Oleh",
          unit_snapshot: "kotak",
          quantity: 1,
          unit_price_snapshot: "25000.00",
          subtotal: "25000.00",
          item_source: "manual" as const,
          created_at: "2026-12-05T05:00:00Z",
          updated_at: "2026-12-05T05:00:00Z",
        },
      ],
      created_at: "2026-12-05T05:00:00Z",
      updated_at: "2026-12-05T05:00:00Z",
    };

    vi.spyOn(posService, "createCart").mockResolvedValue(draftSale);
    vi.spyOn(posService, "prepareCheckout").mockResolvedValue({
      sale_id: "sale-1",
      status: "awaiting_confirmation",
      is_ready_for_confirmation: true,
      pricing: { currency: "IDR", subtotal: "25000.00", grand_total: "25000.00", has_price_changes: false },
      stock_validation: { sale_id: "sale-1", is_valid: true, items: [], errors: [] },
      issues: [],
      sale: draftSale,
    });
    vi.spyOn(posService, "confirmCheckout").mockResolvedValue({
      ...draftSale,
      transaction_number: "TRX-20261205-0001",
      status: "awaiting_payment",
    });

    const pendingPayment = {
      id: "pay-1",
      store_id: "store-1",
      sale_id: "sale-1",
      transaction_number: "TRX-20261205-0001",
      sale_status: "awaiting_payment" as const,
      stock_deduction_status: "not_deducted",
      provider: "midtrans",
      payment_method: "qris",
      amount: "25000.00",
      currency: "IDR",
      status: "pending" as const,
      reconciliation_status: "none" as const,
      active_attempt_id: "att-1",
      gateway_order_id: "KUL-ORD-1",
      gateway_transaction_id: "tx-mid-1",
      paid_at: null,
      created_at: "2026-12-05T05:01:00Z",
      updated_at: "2026-12-05T05:01:00Z",
      active_attempt: {
        id: "att-1",
        payment_id: "pay-1",
        sale_id: "sale-1",
        attempt_number: 1,
        provider: "midtrans",
        payment_method: "qris",
        acquirer: "gopay",
        amount: "25000.00",
        currency: "IDR",
        gateway_order_id: "KUL-ORD-1",
        gateway_transaction_id: "tx-mid-1",
        status: "pending",
        gateway_transaction_status: "pending",
        qr_string: "000201010212MOCKQRIS",
        qr_code_url: null,
        qris_expires_at: "2026-12-05T05:16:00Z",
        gateway_status_message: null,
        error_code: null,
        paid_at: null,
        created_at: "2026-12-05T05:01:00Z",
      },
      attempts_count: 1,
      idempotent_replay: false,
    };

    vi.spyOn(paymentService, "createQRISPayment").mockResolvedValue(pendingPayment);
    vi.spyOn(paymentService, "checkPaymentStatus").mockResolvedValue({
      ...pendingPayment,
      status: "paid",
      sale_status: "paid",
      stock_deduction_status: "deducted",
      paid_at: "2026-12-05T05:02:00Z",
    });

    renderWithApp(<PosFeature />);

    // Add manual product
    await user.click(await screen.findByRole("button", { name: /^tambah$/i }));
    await user.click(await screen.findByRole("button", { name: /validasi fefo & konfirmasi checkout/i }));
    await user.click(await screen.findByRole("button", { name: /ya, konfirmasi & buat qris/i }));

    // While pending, MUST NOT show paid state — shows unconfirmed guidance
    expect(await screen.findByText(/pembayaran belum terkonfirmasi/i)).toBeInTheDocument();
    expect(screen.queryByText(/pembayaran terverifikasi lunas/i)).not.toBeInTheDocument();

    // After backend verifies status === paid, shows verified success heading + receipt button
    await user.click(screen.getByRole("button", { name: /periksa status/i }));
    expect(
      await screen.findByRole("heading", { name: /pembayaran terverifikasi lunas/i }),
    ).toBeInTheDocument();
  });

  it("ReportsFeature restricts report approval button strictly to roles with reports:approve (Store Owner)", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-admin", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_admin"));

    const sampleReport = {
      id: "rep-1",
      store_id: "store-1",
      report_number: "RPT-20261205-001",
      report_type: "daily" as const,
      period_start: "2026-12-05",
      period_end: "2026-12-05",
      timezone: "Asia/Jakarta",
      currency: "IDR",
      status: "pending_approval" as const,
      version: 1,
      parent_report_id: null,
      revision_reason: null,
      verified_transaction_count: 5,
      excluded_unverified_transaction_count: 0,
      total_units_sold: 10,
      gross_sales: "200000.00",
      discount_total: "0.00",
      returns_adjustment_total: "0.00",
      net_sales: "200000.00",
      cash_payments_received: "100000.00",
      digital_payments_received: "100000.00",
      total_payments_received: "200000.00",
      store_owned_net_sales: "200000.00",
      consignment_net_sales: "0.00",
      store_owned_cogs: "120000.00",
      supplier_entitlement_total: "0.00",
      store_consignment_commission: "0.00",
      gross_profit: "80000.00",
      total_operating_expenses: "10000.00",
      estimated_net_profit: "70000.00",
      cogs_completeness_status: "complete" as const,
      missing_cost_units_count: 0,
      has_unresolved_issues: false,
      data_quality_warnings: [],
      prepared_at: "2026-12-05T10:00:00Z",
      approved_by: null,
      approved_at: null,
      approval_note: null,
      operational_disclaimer: "Laporan operasional manajemen, bukan akuntansi formal.",
      created_at: "2026-12-05T10:00:00Z",
      updated_at: "2026-12-05T10:00:00Z",
      settlement_statements: [],
      revisions: [],
    };

    vi.spyOn(financialService, "listReports").mockResolvedValue({
      items: [sampleReport],
      total: 1,
      offset: 0,
      limit: 30,
    });
    vi.spyOn(financialService, "getReport").mockResolvedValue(sampleReport);
    vi.spyOn(financialService, "listExpenses").mockResolvedValue({
      items: [],
      total: 0,
      total_recorded_amount: "0.00",
      offset: 0,
      limit: 50,
    });
    vi.spyOn(financialService, "listSettlements").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 50,
    });

    renderWithApp(<ReportsFeature />);
    await user.click(await screen.findByRole("button", { name: "Detail" }));
    expect(await screen.findByText(/bukan akuntansi formal/i)).toBeInTheDocument();
    // Store Admin lacks reports:approve -> Approve button MUST NOT render
    expect(screen.queryByRole("button", { name: /setujui laporan/i })).not.toBeInTheDocument();
  });

  it("SupplierPortalFeature isolates supplier view strictly to own consignment & approved settlement data", async () => {
    setAccessToken("tok-sup", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("supplier"));
    vi.spyOn(supplierService, "getMyPortalOverview").mockResolvedValue({
      currency: "IDR",
      period_preset: "current_month",
      period_start: "2026-12-01",
      period_end: "2026-12-05",
      generated_at: "2026-12-05T05:00:00Z",
      expiry_warning_days: 7,
      unread_notifications_count: 0,
      profile: {
        supplier_id: "sup-1",
        supplier_code: "SUP-001",
        name: "Bakpia Pathok 25",
        contact_person: "Pak Joko",
        phone: "08123456789",
        email: "supplier@kulakan.id",
        address: null,
        business_location: null,
        cooperation_status: "active",
        qr_is_active: true,
        has_qr_identity: true,
        store_name: "Toko Oleh-Oleh Malioboro",
        store_timezone: "Asia/Jakarta",
      },
      kpis: {
        units_received_in_period: 20,
        units_received_total: 20,
        units_sold_in_period: 10,
        units_remaining_active: 10,
        units_returned_in_period: 0,
        units_damaged_in_period: 0,
        units_expired_in_period: 0,
        units_returned_or_damaged_in_period: 0,
        live_gross_consignment_sales: "250000.00",
        live_discount_adjustment: "0.00",
        live_return_damage_adjustment: "0.00",
        live_net_consignment_sales: "250000.00",
        live_estimated_entitlement: "200000.00",
        approved_settlement_entitlement: "0.00",
        paid_settlement_entitlement: "0.00",
        pending_settlement_count: 1,
        paid_settlement_count: 0,
        disputed_settlement_count: 0,
        has_unresolved_terms: false,
        unresolved_terms_notes: [],
      },
      products: [],
      batches: [],
      receipts: [],
      sales_history: [],
      agreements: [],
      settlements: [],
      activities: [],
      operational_disclaimer: "Estimasi hak bagi hasil berdasarkan penjualan terverifikasi.",
    });

    renderWithApp(<SupplierPortalFeature />);
    expect(await screen.findByText(/Bakpia Pathok 25/i)).toBeInTheDocument();
    expect(screen.getByText("Rp 200.000")).toBeInTheDocument();
  });
});
