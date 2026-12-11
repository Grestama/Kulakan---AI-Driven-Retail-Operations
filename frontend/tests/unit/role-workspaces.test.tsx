import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { AdminDashboardFeature } from "@/features/dashboard/AdminDashboardFeature";
import { CashierDashboardFeature } from "@/features/cashier/CashierDashboardFeature";
import { CashierShiftFeature } from "@/features/cashier/CashierShiftFeature";
import { TeamManagementFeature } from "@/features/team/TeamManagementFeature";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { authService, dashboardService, shiftService, userService } from "@/services";
import type { AuthenticatedUser, UserProfile, UserRole } from "@/types/auth";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/dashboard",
  useSearchParams: () => new URLSearchParams(),
}));

function makeUser(role: UserRole, overrides?: Partial<AuthenticatedUser>): AuthenticatedUser {
  return {
    id: `u-${role}`,
    full_name: `User ${role}`,
    email: `${role}@kulakan.id`,
    role,
    store_id: role === "system_admin" ? null : "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS[role]],
    ...overrides,
  };
}

function renderWithApp(ui: React.ReactNode) {
  return render(
    <ToastProvider>
      <AuthProvider>{ui}</AuthProvider>
    </ToastProvider>,
  );
}

describe("Role-Based Workspaces (Administrator, Kasir & Owner Account Manager)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it("AdminDashboardFeature renders operational focus & action tasks without sensitive Owner financial profit metrics", async () => {
    setAccessToken("tok-admin", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_admin"));
    vi.spyOn(dashboardService, "getAdminOverview").mockResolvedValue({
      store_id: "store-1",
      store_name: "Toko Oleh-Oleh Nusantara",
      timezone: "Asia/Jakarta",
      as_of_date: "2026-12-10",
      generated_at: "2026-12-10T08:00:00Z",
      transactions: {
        total_transactions: 18,
        paid_count: 16,
        awaiting_payment_count: 2,
        awaiting_confirmation_count: 0,
        draft_count: 0,
        failed_count: 0,
        expired_count: 0,
        cancelled_count: 0,
        status_breakdown: [],
      },
      inventory: {
        active_products_count: 12,
        total_on_hand_units: 320,
        total_reserved_units: 20,
        total_available_sellable_units: 300,
        store_owned_available_units: 300,
        consignment_available_units: 0,
        expired_stock_units: 5,
        pending_inspection_units: 10,
        low_stock_products_count: 3,
        out_of_stock_products_count: 0,
        configured_threshold_products_count: 10,
        unconfigured_threshold_products_count: 2,
        default_min_stock_threshold: 5,
      },
      expiry: {
        expiry_warning_days: 3,
        near_expiry_batches_count: 2,
        near_expiry_units: 15,
        expiring_today_batches_count: 0,
        expired_batches_count: 1,
        expired_units: 5,
        unknown_expiry_batches_count: 1,
      },
      urgent_expiry_batches: [
        {
          id: "batch-1",
          store_id: "store-1",
          product_id: "prod-1",
          supplier_id: null,
          consignment_receipt_id: null,
          consignment_receipt_item_id: null,
          batch_code: "BKP-001",
          source_type: "store_owned",
          batch_reference: null,
          product_name_snapshot: "Bakpia Kacang Hijau",
          unit_snapshot: "kotak",
          received_at: "2026-12-01T08:00:00Z",
          initial_quantity: 20,
          remaining_quantity: 10,
          expiry_date: "2026-12-11",
          expiration_status: "known",
          requires_expiry_inspection: false,
          status: "active",
          expiry_state: "near_expiry",
          days_until_expiry: 1,
          is_allocatable: true,
          notes: null,
          created_by: null,
          updated_by: null,
          created_at: "2026-12-01T08:00:00Z",
          updated_at: "2026-12-01T08:00:00Z",
        },
      ],
      recent_movements: [
        {
          id: "mov-1",
          product_id: "prod-1",
          product_name: "Bakpia Kacang Hijau",
          unit: "kotak",
          movement_type: "sale_deduction",
          quantity_change: -2,
          reason: "Penjualan POS",
          created_at: "2026-12-10T07:55:00Z",
        },
      ],
      pending_ocr_count: 2,
      open_stock_counts_count: 1,
      active_shifts: [
        {
          shift_id: "shift-1",
          shift_number: "SHF-20261210-001",
          cashier_id: "u-cashier",
          cashier_name: "Kasir Pagi",
          opened_at: "2026-12-10T06:00:00Z",
          total_transactions_count: 12,
        },
      ],
      alerts: {
        unread_notifications_count: 4,
        unresolved_alerts_count: 6,
        critical_unresolved_count: 1,
        by_type: { near_expiry: 2 },
      },
      action_tasks: [
        {
          id: "pending_ocr",
          severity: "warning",
          title: "2 Nota OCR Perlu Diverifikasi",
          description: "Periksa hasil ekstraksi dan ajukan persetujuan pemilik.",
          href: "/ocr",
          count: 2,
        },
      ],
    });

    renderWithApp(<AdminDashboardFeature />);

    expect(await screen.findByText(/Dashboard Operasional/i)).toBeInTheDocument();
    expect(screen.getByText("2 Nota OCR Perlu Diverifikasi")).toBeInTheDocument();
    expect(screen.getAllByText(/Bakpia Kacang Hijau/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Kasir Pagi/i)).toBeInTheDocument();

    // Must never display Owner financial profit/COGS/margin metrics
    expect(screen.queryByText(/laba kotor|margin|hpp|arus kas/i)).not.toBeInTheDocument();
  });

  it("CashierDashboardFeature displays shift status, daily order count, and direct POS CTA", async () => {
    setAccessToken("tok-cashier", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("cashier"));
    vi.spyOn(dashboardService, "getCashierOverview").mockResolvedValue({
      store_id: "store-1",
      store_name: "Toko Oleh-Oleh Nusantara",
      cashier_id: "u-cashier",
      cashier_name: "Siti Kasir",
      timezone: "Asia/Jakarta",
      currency: "IDR",
      as_of_date: "2026-12-10",
      generated_at: "2026-12-10T08:00:00Z",
      active_shift: {
        shift_id: "shift-1",
        shift_number: "SHF-20261210-001",
        opened_at: "2026-12-10T06:00:00Z",
        opening_cash: "200000.00",
        cash_sales_total: "150000.00",
        qris_sales_total: "75000.00",
        expected_cash: "350000.00",
        transactions_count: 5,
        pending_transactions_count: 1,
      },
      today_summary: {
        total_orders: 6,
        paid_count: 5,
        awaiting_payment_count: 1,
        cancelled_count: 0,
        cash_total: "150000.00",
        qris_total: "75000.00",
        total_collected: "225000.00",
      },
      unfinished_sales: [],
      recent_sales: [],
    });

    renderWithApp(<CashierDashboardFeature />);

    expect(await screen.findByText(/Halo, Siti Kasir/i)).toBeInTheDocument();
    expect(screen.getByText(/Shift Aktif/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Buka Point of Sale/i })).toBeInTheDocument();
    expect(screen.queryByText(/Stok Kritis|Stock Opname|Margin/i)).not.toBeInTheDocument();
  });

  it("CashierShiftFeature handles opening and closing a shift while keeping QRIS separate from physical cash", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-cashier", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("cashier"));

    const getCurrentMock = vi
      .spyOn(shiftService, "getCurrentShift")
      .mockResolvedValueOnce(null)
      .mockResolvedValue({
        id: "shift-1",
        store_id: "store-1",
        cashier_id: "u-cashier",
        cashier_name: "Siti Kasir",
        shift_number: "SHF-20261210-001",
        status: "open",
        opened_at: "2026-12-10T06:00:00Z",
        closed_at: null,
        opening_cash: "100000.00",
        cash_sales_total: "50000.00",
        qris_sales_total: "80000.00",
        expected_cash: "150000.00",
        actual_cash: null,
        cash_variance: null,
        total_transactions_count: 2,
        pending_transactions_count: 0,
        opening_notes: "Shift Pagi",
        closing_notes: null,
        created_at: "2026-12-10T06:00:00Z",
        updated_at: "2026-12-10T06:00:00Z",
      });

    vi.spyOn(shiftService, "listShifts").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 30,
    });
    const openSpy = vi.spyOn(shiftService, "openShift").mockResolvedValue({
      id: "shift-1",
      store_id: "store-1",
      cashier_id: "u-cashier",
      cashier_name: "Siti Kasir",
      shift_number: "SHF-20261210-001",
      status: "open",
      opened_at: "2026-12-10T06:00:00Z",
      closed_at: null,
      opening_cash: "100000.00",
      cash_sales_total: "0.00",
      qris_sales_total: "0.00",
      expected_cash: "100000.00",
      actual_cash: null,
      cash_variance: null,
      total_transactions_count: 0,
      pending_transactions_count: 0,
      opening_notes: "Shift Pagi",
      closing_notes: null,
      created_at: "2026-12-10T06:00:00Z",
      updated_at: "2026-12-10T06:00:00Z",
    });
    const closeSpy = vi.spyOn(shiftService, "closeShift").mockResolvedValue({
      id: "shift-1",
      store_id: "store-1",
      cashier_id: "u-cashier",
      cashier_name: "Siti Kasir",
      shift_number: "SHF-20261210-001",
      status: "closed",
      opened_at: "2026-12-10T06:00:00Z",
      closed_at: "2026-12-10T14:00:00Z",
      opening_cash: "100000.00",
      cash_sales_total: "50000.00",
      qris_sales_total: "80000.00",
      expected_cash: "150000.00",
      actual_cash: "150000.00",
      cash_variance: "0.00",
      total_transactions_count: 2,
      pending_transactions_count: 0,
      opening_notes: "Shift Pagi",
      closing_notes: "Sesuai",
      created_at: "2026-12-10T06:00:00Z",
      updated_at: "2026-12-10T14:00:00Z",
    });

    renderWithApp(<CashierShiftFeature />);

    const openingCashInput = await screen.findByLabelText(/Kas Awal Laci/i);
    await user.clear(openingCashInput);
    await user.type(openingCashInput, "100000");
    await user.click(screen.getByRole("button", { name: /Mulai Shift/i }));

    await waitFor(() => {
      expect(openSpy).toHaveBeenCalledWith({
        opening_cash: "100000.00",
        opening_notes: undefined,
      });
    });

    expect(getCurrentMock).toHaveBeenCalledTimes(2);
    expect(
      await screen.findByText(/Pembayaran QRIS tidak dihitung sebagai kas fisik laci/i),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Tutup Shift & Hitung Kas/i }));
    const confirmCloseBtn = await screen.findByRole("button", {
      name: /Konfirmasi & Tutup Shift/i,
    });
    await user.click(confirmCloseBtn);

    await waitFor(() => {
      expect(closeSpy).toHaveBeenCalledWith("shift-1", {
        actual_cash: "150000.00",
        closing_notes: undefined,
      });
    });
  });

  it("TeamManagementFeature enforces quotas, generates account with one-time credential card, and updates Admin permission overrides", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));

    const adminAccount: UserProfile = {
      id: "u-admin-1",
      store_id: "store-1",
      email: "admin@toko.id",
      full_name: "Budi Admin",
      role: "store_admin",
      is_active: true,
      account_status: "active",
      email_verified: true,
      last_login_at: null,
      created_at: "2026-12-01T00:00:00Z",
      updated_at: "2026-12-01T00:00:00Z",
      permission_overrides: { grant: [], revoke: [] },
    };

    vi.spyOn(userService, "listUsers").mockResolvedValue({
      items: [adminAccount],
      total: 1,
      offset: 0,
      limit: 100,
      quota: {
        store_admin: { active: 1, total: 1, limit: 1, remaining: 0 },
        cashier: { active: 0, total: 0, limit: 3, remaining: 3 },
      },
    });
    const createSpy = vi.spyOn(userService, "createUser").mockResolvedValue({
      id: "u-cashier-1",
      store_id: "store-1",
      email: "kasir1@toko.id",
      full_name: "Rina Kasir",
      role: "cashier",
      is_active: true,
      account_status: "active",
      email_verified: true,
      last_login_at: null,
      created_at: "2026-12-10T08:00:00Z",
      updated_at: "2026-12-10T08:00:00Z",
      permission_overrides: { grant: [], revoke: [] },
    });
    const updatePermSpy = vi.spyOn(userService, "updateUserPermissions").mockResolvedValue({
      ...adminAccount,
      permission_overrides: { grant: ["products:price_update"], revoke: [] },
    });

    renderWithApp(<TeamManagementFeature />);

    expect(await screen.findByText("1 / 1 aktif")).toBeInTheDocument();
    expect(screen.getByText("0 / 3 aktif")).toBeInTheDocument();

    // Generate Cashier account -> Credential Card shown once
    await user.click(screen.getAllByRole("button", { name: /Generate Akun Akses/i })[0]);
    await user.type(await screen.findByLabelText(/Nama Lengkap/i), "Rina Kasir");
    await user.type(screen.getByLabelText(/Email Login/i), "kasir1@toko.id");
    await user.type(screen.getByLabelText(/Kata Sandi Awal/i), "KasirAman123!");
    await user.click(screen.getByRole("button", { name: /Buat Akun Sekarang/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          email: "kasir1@toko.id",
          full_name: "Rina Kasir",
          role: "cashier",
        }),
      );
    });
    expect(await screen.findByText(/Simpan Kredensial Ini Sekarang/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Selesai$/i }));

    // Open Permission Override modal for Budi Admin
    await user.click(screen.getByRole("button", { name: /^Izin$/i }));
    const priceCheckbox = await screen.findByLabelText(/Ubah Harga Jual Produk/i);
    await user.click(priceCheckbox);
    await user.click(screen.getByRole("button", { name: /Simpan Perubahan Izin/i }));

    await waitFor(() => {
      expect(updatePermSpy).toHaveBeenCalledWith("u-admin-1", {
        grant: ["products:price_update"],
        revoke: [],
      });
    });
  });
});
