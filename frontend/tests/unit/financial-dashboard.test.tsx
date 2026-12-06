/**
 * Unit tests for the Financial Intelligence & Business Intelligence Dashboard (/reports).
 */
import * as React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback";
import { ReportsFeature } from "@/features/reports/ReportsFeature";
import { formatCompactIDR } from "@/features/reports/FinancialCharts";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { authService, financialService } from "@/services";
import type { FinancialAnalyticsResponse, TransactionDrilldownListResponse } from "@/types/financial";
import type { AuthenticatedUser } from "@/types/auth";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/reports",
  useSearchParams: () => new URLSearchParams(),
}));

function makeOwner(): AuthenticatedUser {
  return {
    id: "user-owner",
    email: "owner@kulakan.id",
    full_name: "Pemilik Toko",
    role: "store_owner",
    store_id: "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS.store_owner],
  };
}

function makeAnalytics(overrides?: Partial<FinancialAnalyticsResponse>): FinancialAnalyticsResponse {
  return {
    store_id: "store-1",
    timezone: "Asia/Jakarta",
    currency: "IDR",
    generated_at: "2026-12-06T08:00:00Z",
    period: {
      mode: "monthly",
      granularity: "day",
      period_start: "2026-12-01",
      period_end: "2026-12-31",
      label: "Desember 2026",
      compare_enabled: true,
      previous_period_start: "2026-11-01",
      previous_period_end: "2026-11-30",
      previous_label: "November 2026",
    },
    filters: {
      category: null,
      product_id: null,
      payment_method: null,
      input_source: null,
      stock_source: null,
      supplier_id: null,
      tx_status: "paid",
      item_level_filtered: false,
      expenses_scope: "store_period",
    },
    filter_options: {
      categories: ["Minuman", "Bakpia", "Camilan"],
      products: [
        { id: "p-1", name: "Kopi Merapi", category: "Minuman" },
        { id: "p-2", name: "Bakpia Pathok", category: "Bakpia" },
        { id: "p-3", name: "Keripik Tempe Zero", category: "Camilan" },
      ],
      payment_methods: ["cash", "qris"],
      suppliers: [{ id: "sup-1", name: "UMKM Bakpia Asli", supplier_code: "SUP-01" }],
      input_sources: ["manual", "voice", "mixed"],
      stock_sources: ["store_owned", "consignment"],
      transaction_statuses: ["paid", "awaiting_payment", "failed"],
    },
    verified_transaction_count: 2,
    excluded_unverified_transaction_count: 1,
    total_units_sold: 13,
    zero_sale_products_count: 1,
    active_catalog_products_count: 3,
    kpis: [
      {
        key: "gross_sales",
        label: "Total Gross Sales",
        value: "350000.00",
        previous_value: "110000.00",
        change_amount: "240000.00",
        change_pct: "218.2",
        direction: "up",
        sentiment: "positive",
        is_higher_better: true,
        unit: "currency",
        definition: "Total penjualan sebelum diskon & retur.",
      },
      {
        key: "net_sales",
        label: "Total Net Sales",
        value: "310000.00",
        previous_value: "110000.00",
        change_amount: "200000.00",
        change_pct: "181.8",
        direction: "up",
        sentiment: "positive",
        is_higher_better: true,
        unit: "currency",
        definition: "Penjualan bersih terverifikasi.",
      },
      {
        key: "total_transactions",
        label: "Total Transaksi Valid",
        value: "2",
        previous_value: "1",
        change_amount: "1",
        change_pct: "100.0",
        direction: "up",
        sentiment: "positive",
        is_higher_better: true,
        unit: "count",
        definition: "Jumlah transaksi lunas.",
      },
      {
        key: "aov",
        label: "Average Order Value (AOV)",
        value: "155000.00",
        previous_value: "110000.00",
        change_amount: "45000.00",
        change_pct: "40.9",
        direction: "up",
        sentiment: "positive",
        is_higher_better: true,
        unit: "currency",
        definition: "Net Sales dibagi transaksi valid.",
      },
      {
        key: "cogs",
        label: "Total COGS (Milik Toko)",
        value: "120000.00",
        previous_value: "30000.00",
        change_amount: "90000.00",
        change_pct: "300.0",
        direction: "up",
        sentiment: "negative",
        is_higher_better: false,
        unit: "currency",
        definition: "Harga pokok barang milik toko.",
      },
      {
        key: "gross_profit",
        label: "Gross Profit",
        value: "94000.00",
        previous_value: "32000.00",
        change_amount: "62000.00",
        change_pct: "193.8",
        direction: "up",
        sentiment: "positive",
        is_higher_better: true,
        unit: "currency",
        definition: "(Net Sales Toko - COGS) + Komisi Konsinyasi.",
      },
      {
        key: "estimated_net_profit",
        label: "Estimated Net Profit",
        value: "39000.00",
        previous_value: "12000.00",
        change_amount: "27000.00",
        change_pct: "225.0",
        direction: "up",
        sentiment: "positive",
        is_higher_better: true,
        unit: "currency",
        definition: "Gross Profit dikurangi beban operasional.",
      },
      {
        key: "operating_expenses",
        label: "Total Operating Expenses",
        value: "55000.00",
        previous_value: "20000.00",
        change_amount: "35000.00",
        change_pct: "175.0",
        direction: "up",
        sentiment: "negative",
        is_higher_better: false,
        unit: "currency",
        definition: "Pengeluaran tercatat (non-void).",
      },
    ],
    gross_profit_margin_pct: "30.3",
    estimated_net_profit_margin_pct: "12.6",
    prev_gross_profit_margin_pct: "29.1",
    prev_estimated_net_profit_margin_pct: "10.9",
    sales_trend: [
      {
        bucket_key: "2026-12-05",
        label: "05",
        full_label: "5 Des 2026",
        gross_sales: "250000.00",
        net_sales: "250000.00",
        discount_total: "0.00",
        returns_adjustment: "0.00",
        transaction_count: 1,
        units_sold: 9,
        prev_gross_sales: "110000.00",
        prev_net_sales: "110000.00",
        prev_transaction_count: 1,
      },
      {
        bucket_key: "2026-12-06",
        label: "06",
        full_label: "6 Des 2026",
        gross_sales: "100000.00",
        net_sales: "60000.00",
        discount_total: "10000.00",
        returns_adjustment: "30000.00",
        transaction_count: 1,
        units_sold: 4,
        prev_gross_sales: "0.00",
        prev_net_sales: "0.00",
        prev_transaction_count: 0,
      },
    ],
    product_sort: "quantity",
    top_products: [
      {
        rank: 1,
        product_id: "p-1",
        product_name: "Kopi Merapi",
        category: "Minuman",
        unit: "bungkus",
        units_sold: 8,
        store_owned_units: 8,
        consignment_units: 0,
        gross_sales: "200000.00",
        net_sales: "190000.00",
        contribution_pct: "61.3",
        transaction_count: 2,
        is_zero_sale: false,
      },
    ],
    lowest_products: [
      {
        rank: 1,
        product_id: "p-3",
        product_name: "Keripik Tempe Zero",
        category: "Camilan",
        unit: "pak",
        units_sold: 0,
        store_owned_units: 0,
        consignment_units: 0,
        gross_sales: "0.00",
        net_sales: "0.00",
        contribution_pct: "0.0",
        transaction_count: 0,
        is_zero_sale: true,
      },
    ],
    product_comparison: [
      {
        rank: 1,
        product_id: "p-1",
        product_name: "Kopi Merapi",
        category: "Minuman",
        unit: "bungkus",
        units_sold: 8,
        store_owned_units: 8,
        consignment_units: 0,
        gross_sales: "200000.00",
        net_sales: "190000.00",
        contribution_pct: "61.3",
        transaction_count: 2,
        is_zero_sale: false,
      },
    ],
    category_distribution: [
      {
        category: "Minuman",
        units_sold: 8,
        product_count: 1,
        gross_sales: "200000.00",
        net_sales: "190000.00",
        contribution_pct: "61.3",
      },
      {
        category: "Bakpia",
        units_sold: 5,
        product_count: 1,
        gross_sales: "150000.00",
        net_sales: "120000.00",
        contribution_pct: "38.7",
      },
    ],
    payments: {
      cash_received: "90000.00",
      digital_received: "250000.00",
      total_verified_received: "340000.00",
      verified_count: 2,
      pending_count: 1,
      pending_amount: "500000.00",
      failed_count: 0,
      failed_amount: "0.00",
      expired_count: 0,
      expired_amount: "0.00",
      cancelled_count: 0,
      cancelled_amount: "0.00",
      reconciliation_required_count: 0,
      reconciliation_required_amount: "0.00",
      by_method: [
        {
          payment_method: "qris",
          channel_group: "digital",
          label: "QRIS",
          transaction_count: 1,
          amount_received: "250000.00",
          share_pct: "73.5",
        },
        {
          payment_method: "cash",
          channel_group: "cash",
          label: "Tunai",
          transaction_count: 1,
          amount_received: "90000.00",
          share_pct: "26.5",
        },
      ],
      by_status: [
        { status: "paid", label: "Lunas", count: 2, amount: "340000.00", included_in_revenue: true },
        {
          status: "pending",
          label: "Menunggu Pembayaran",
          count: 1,
          amount: "500000.00",
          included_in_revenue: false,
        },
      ],
    },
    expenses: {
      total_expenses: "55000.00",
      previous_total_expenses: "20000.00",
      change_amount: "35000.00",
      change_pct: "175.0",
      expense_count: 2,
      top_category: "utilities",
      top_category_label: "Listrik / Air / Internet",
      top_category_amount: "40000.00",
      trend: [
        {
          bucket_key: "2026-12-05",
          label: "05",
          full_label: "5 Des 2026",
          amount: "40000.00",
          expense_count: 1,
          prev_amount: "20000.00",
        },
      ],
      by_category: [
        {
          category: "utilities",
          label: "Listrik / Air / Internet",
          expense_count: 1,
          amount: "40000.00",
          share_pct: "72.7",
          previous_amount: "20000.00",
          change_amount: "20000.00",
          change_pct: "100.0",
        },
      ],
    },
    profitability: {
      gross_sales: "350000.00",
      discount_total: "10000.00",
      returns_adjustment_total: "30000.00",
      net_sales: "310000.00",
      store_owned_net_sales: "190000.00",
      consignment_net_sales: "120000.00",
      store_owned_cogs: "120000.00",
      store_owned_gross_margin: "70000.00",
      supplier_entitlement_total: "96000.00",
      store_consignment_commission: "24000.00",
      gross_profit: "94000.00",
      gross_profit_margin_pct: "30.3",
      total_operating_expenses: "55000.00",
      estimated_net_profit: "39000.00",
      estimated_net_profit_margin_pct: "12.6",
      cogs_completeness_status: "complete",
      missing_cost_units_count: 0,
      waterfall: [
        {
          key: "net_sales",
          label: "Net Sales",
          step_type: "start",
          amount: "310000.00",
          delta: "310000.00",
          running_start: "0.00",
          running_end: "310000.00",
          note: "Penjualan bersih.",
        },
        {
          key: "cogs",
          label: "HPP / COGS Toko",
          step_type: "deduction",
          amount: "120000.00",
          delta: "-120000.00",
          running_start: "310000.00",
          running_end: "190000.00",
          note: "Biaya pokok milik toko.",
        },
        {
          key: "supplier_entitlement",
          label: "Hak Pemasok",
          step_type: "deduction",
          amount: "96000.00",
          delta: "-96000.00",
          running_start: "190000.00",
          running_end: "94000.00",
          note: "Hak konsinyasi terpisah dari beban operasional.",
        },
        {
          key: "gross_profit",
          label: "Laba Kotor",
          step_type: "subtotal",
          amount: "94000.00",
          delta: "94000.00",
          running_start: "0.00",
          running_end: "94000.00",
          note: "Margin toko + komisi konsinyasi.",
        },
        {
          key: "operating_expenses",
          label: "Beban Operasional",
          step_type: "deduction",
          amount: "55000.00",
          delta: "-55000.00",
          running_start: "94000.00",
          running_end: "39000.00",
          note: "Pengeluaran tercatat.",
        },
        {
          key: "estimated_net_profit",
          label: "Est. Laba Bersih",
          step_type: "total",
          amount: "39000.00",
          delta: "39000.00",
          running_start: "0.00",
          running_end: "39000.00",
          note: "Estimasi laba operasional.",
        },
      ],
    },
    consignment: {
      total_consignment_sales: "120000.00",
      total_consignment_units_sold: 5,
      total_supplier_entitlement: "96000.00",
      total_store_commission: "24000.00",
      share_of_store_net_sales_pct: "38.7",
      active_suppliers_with_sales: 1,
      has_unresolved_terms: false,
      settlement_status_counts: { ready_for_settlement: 1 },
      trend: [
        {
          bucket_key: "2026-12-05",
          label: "05",
          full_label: "5 Des 2026",
          consignment_net_sales: "120000.00",
          supplier_entitlement: "96000.00",
          store_commission: "24000.00",
          units_sold: 5,
        },
      ],
      suppliers: [
        {
          rank: 1,
          supplier_id: "sup-1",
          supplier_code: "SUP-01",
          supplier_name: "UMKM Bakpia Asli",
          units_sold: 5,
          units_returned: 1,
          units_damaged: 0,
          gross_sales: "150000.00",
          discount_adjustment: "0.00",
          return_damage_adjustment: "-30000.00",
          net_sales: "120000.00",
          contribution_pct: "100.0",
          effective_supplier_share_pct: "80.0",
          effective_store_share_pct: "20.0",
          sharing_scheme: "percentage",
          supplier_entitlement: "96000.00",
          store_commission: "24000.00",
          has_unresolved_terms: false,
          reconciliation_status: "ready_for_settlement",
          latest_statement_number: "STM-202612-001",
        },
      ],
    },
    has_unresolved_issues: false,
    warnings: [],
    operational_disclaimer: "Estimasi operasional manajemen.",
    ...overrides,
  };
}

const sampleDrilldown: TransactionDrilldownListResponse = {
  period_start: "2026-12-01",
  period_end: "2026-12-31",
  timezone: "Asia/Jakarta",
  total: 1,
  offset: 0,
  limit: 15,
  filtered_verified_net_sales: "250000.00",
  filtered_verified_gross_sales: "250000.00",
  filtered_verified_count: 1,
  items: [
    {
      sale_id: "sale-1",
      transaction_number: "TRX-20261205-0001",
      timestamp: "2026-12-05T04:00:00Z",
      business_date: "2026-12-05",
      item_count: 1,
      total_units: 4,
      gross_sales: "100000.00",
      discount_amount: "0.00",
      return_adjustment: "0.00",
      net_sales: "100000.00",
      payment_method: "qris",
      payment_method_label: "QRIS",
      payment_status: "paid",
      transaction_status: "paid",
      input_source: "manual",
      included_in_revenue: true,
      stock_sources: ["store_owned"],
      supplier_names: [],
      items: [
        {
          product_id: "p-1",
          product_name: "Kopi Merapi",
          category: "Minuman",
          unit: "bungkus",
          quantity: 4,
          unit_price: "25000.00",
          gross_amount: "100000.00",
          net_amount: "100000.00",
          item_source: "manual",
          store_owned_units: 4,
          consignment_units: 0,
        },
      ],
    },
  ],
};

function renderDashboard() {
  return render(
    <ToastProvider>
      <AuthProvider>
        <ReportsFeature />
      </AuthProvider>
    </ToastProvider>,
  );
}

describe("Financial Intelligence Dashboard (ReportsFeature)", () => {
  beforeEach(() => {
    setAccessToken("tok-owner", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeOwner());
    vi.spyOn(financialService, "listReports").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 30,
    });
    vi.spyOn(financialService, "listExpenses").mockResolvedValue({
      items: [],
      total: 0,
      total_recorded_amount: "55000.00",
      offset: 0,
      limit: 50,
    });
    vi.spyOn(financialService, "listSettlements").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 50,
    });
  });

  afterEach(() => {
    clearAccessToken();
    vi.restoreAllMocks();
  });

  it("renders 8 KPI cards with honest negative polarity on rising expenses & COGS", async () => {
    vi.spyOn(financialService, "getAnalytics").mockResolvedValue(makeAnalytics());
    renderDashboard();

    expect(await screen.findByText("Total Gross Sales")).toBeInTheDocument();
    expect(screen.getByText("Total Net Sales")).toBeInTheDocument();
    expect(screen.getByText("Total Transaksi Valid")).toBeInTheDocument();
    expect(screen.getByText("Average Order Value (AOV)")).toBeInTheDocument();
    expect(screen.getByText("Total COGS (Milik Toko)")).toBeInTheDocument();
    expect(screen.getByText("Gross Profit")).toBeInTheDocument();
    expect(screen.getByText("Estimated Net Profit")).toBeInTheDocument();
    expect(screen.getByText("Total Operating Expenses")).toBeInTheDocument();

    // Rising expense delta marked clearly as beban increase with negative sentiment
    const expenseDelta = screen.getByText("+175,0% beban");
    expect(expenseDelta).toHaveAttribute("data-sentiment", "negative");
    const cogsDelta = screen.getByText("+300,0% beban");
    expect(cogsDelta).toHaveAttribute("data-sentiment", "negative");

    // Margin pills displayed
    expect(screen.getByText("Margin 30,3%")).toBeInTheDocument();
    expect(screen.getByText("Margin 12,6%")).toBeInTheDocument();
  });

  it("switches period modes, navigates BI tabs, and opens KPI drill-down drawer", async () => {
    const user = userEvent.setup();
    const getAnalyticsSpy = vi
      .spyOn(financialService, "getAnalytics")
      .mockResolvedValue(makeAnalytics());
    const listTxSpy = vi
      .spyOn(financialService, "listAnalyticsTransactions")
      .mockResolvedValue(sampleDrilldown);

    renderDashboard();
    await screen.findByText("Total Net Sales");

    // Switch segmented period to Tahunan
    await user.click(screen.getByRole("button", { name: "Tahunan" }));
    await waitFor(() => {
      expect(getAnalyticsSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({ mode: "yearly", compare: true }),
      );
    });

    // Navigate to Penjualan & Produk tab -> shows zero-sale product badge
    await user.click(screen.getByRole("tab", { name: /Penjualan & Produk/i }));
    expect(await screen.findByText("Keripik Tempe Zero")).toBeInTheDocument();
    expect(screen.getByText("Terjual 0")).toBeInTheDocument();

    // Navigate to Pembayaran & Beban tab -> shows unverified separation
    await user.click(screen.getByRole("tab", { name: /Pembayaran & Beban/i }));
    expect(await screen.findByText("Pemisahan Status Pembayaran")).toBeInTheDocument();
    expect(screen.getByText("Dikecualikan")).toBeInTheDocument();

    // Navigate to Konsinyasi tab -> shows supplier profit-sharing table
    await user.click(screen.getByRole("tab", { name: /Konsinyasi/i }));
    expect(await screen.findByText("Tabel Rekapitulasi Pemasok Konsinyasi")).toBeInTheDocument();
    expect(screen.getAllByText(/UMKM Bakpia Asli/).length).toBeGreaterThan(0);

    // Click Net Sales KPI card to trigger live drill-down drawer
    await user.click(screen.getByText("Total Net Sales"));
    expect(await screen.findByText("TRX-20261205-0001")).toBeInTheDocument();
    expect(listTxSpy).toHaveBeenCalled();
  });

  it("exports filtered analytics CSV/PDF matching active query & handles empty zero-division safely", async () => {
    const user = userEvent.setup();
    const emptyAnalytics = makeAnalytics({
      verified_transaction_count: 0,
      gross_profit_margin_pct: null,
      estimated_net_profit_margin_pct: null,
      sales_trend: [],
      top_products: [],
      kpis: makeAnalytics().kpis.map((k) =>
        k.key === "aov" ? { ...k, value: null, change_pct: null, direction: "unavailable" } : { ...k, value: "0.00" },
      ),
    });
    vi.spyOn(financialService, "getAnalytics").mockResolvedValue(emptyAnalytics);
    const exportSpy = vi
      .spyOn(financialService, "exportAnalyticsBlob")
      .mockResolvedValue({ blob: new Blob(["ok"]), filename: "kulakan-analytics.csv" });

    // jsdom lacks URL.createObjectURL & anchor download navigation
    const createUrl = vi.fn(() => "blob:mock");
    const revokeUrl = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createUrl, writable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeUrl, writable: true });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const { container } = renderDashboard();
    await screen.findByText("Average Order Value (AOV)");

    // Never strips integer trailing zeros in compact IDR formatting
    expect(formatCompactIDR(100_000)).toBe("Rp 100 rb");
    expect(formatCompactIDR(50_000)).toBe("Rp 50 rb");
    expect(formatCompactIDR(200_000_000)).toBe("Rp 200 jt");
    expect(formatCompactIDR(1_500_000)).toBe("Rp 1,5 jt");
    expect(formatCompactIDR(0)).toBe("Rp 0");

    // Never renders NaN or Infinity on empty period
    expect(container.textContent).not.toContain("NaN");
    expect(container.textContent).not.toContain("Infinity");

    await user.click(screen.getByRole("button", { name: /Ekspor Analitik CSV/i }));
    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledWith(
        "csv",
        expect.objectContaining({ mode: "monthly", compare: true }),
      );
    });
  });
});
