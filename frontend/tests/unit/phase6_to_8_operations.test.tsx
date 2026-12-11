import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import ProcurementTab from "@/features/procurement/ProcurementTab";
import WhatsAppOpsPanel from "@/features/settings/WhatsAppOpsPanel";
import RecipesTab from "@/features/kitchen/RecipesTab";

const pushToastMock = vi.fn();

vi.mock("@/components/feedback", async () => {
  const actual = await vi.importActual("@/components/feedback");
  return {
    ...(actual as Record<string, unknown>),
    useToast: () => ({ pushToast: pushToastMock }),
  };
});

vi.mock("@/services", () => ({
  procurementService: {
    getRecommendations: vi.fn().mockResolvedValue({
      store_id: "store-1",
      generated_at: "2026-12-09T00:00:00Z",
      total_evaluated: 5,
      needs_restock_count: 1,
      estimated_total_procurement_cost: "120000.00",
      items: [
        {
          product_id: "p1",
          product_name: "Ayam Fillet",
          category: "Protein",
          base_unit: "gram",
          purchase_unit: "kg",
          purchase_pack_size: null,
          total_physical_stock: 4000,
          usable_stock: 1000,
          expired_stock: 3000,
          quarantined_stock: 0,
          needs_inspection_stock: 0,
          reserved_stock: 0,
          confirmed_incoming_stock: 1000,
          projected_available_stock: 2000,
          min_stock_threshold: 2000,
          target_stock_level: 5000,
          recommended_base_quantity: 3000,
          recommended_purchase_quantity: "3",
          priority: "warning",
          reason_code: "below_min_stock",
          reason_detail: "Stok proyeksi di bawah target.",
          preferred_supplier_id: null,
          preferred_supplier_name: "Pemasok Jaya",
          estimated_unit_price: "40000.00",
          estimated_total_cost: "120000.00",
          price_basis: "Nota PUR-002",
        },
      ],
    }),
    listShoppingLists: vi.fn().mockResolvedValue({ items: [], total: 0 }),
    listPriceAlerts: vi.fn().mockResolvedValue({ items: [], total: 0, open_count: 0 }),
    getBelanjaBesokCapacity: vi.fn().mockResolvedValue({
      store_id: "store-1",
      generated_at: "2026-12-09T00:00:00Z",
      disclaimer: "Kapasitas rule-based, bukan forecast penjualan.",
      menus: [],
      unconfigured_menu_count: 1,
    }),
    getForecastingReadiness: vi.fn().mockResolvedValue({
      store_id: "store-1",
      readiness_status: "not_ready_insufficient_data",
      active_sales_days: 2,
      minimum_required_sales_days: 30,
      confirmed_purchase_count: 3,
      minimum_required_purchases: 10,
      active_recipe_count: 1,
      explanation: "Data belum cukup untuk model prediksi permintaan.",
      recommendations: ["Kumpulkan minimal 30 hari penjualan."],
    }),
    createShoppingList: vi.fn().mockResolvedValue({ id: "sl-1", status: "draft", items: [] }),
    evaluatePriceAlerts: vi.fn().mockResolvedValue({ items: [], total: 0, open_count: 0 }),
  },
  whatsappOpsService: {
    getPolicy: vi.fn().mockResolvedValue({
      channel_role: "Kanal tambahan berbasis perintah operasional.",
      web_is_primary_source_of_truth: true,
      official_api_only: true,
      api_provider: "Meta WhatsApp Cloud API (Official Graph API v21.0)",
      general_purpose_ai_chatbot_enabled: false,
      allowed_commands: ["STOK", "BELANJA", "KEDALUWARSA"],
      meta_policy_note: "Sesuai Meta Section 4.7 (tanpa chatbot AI umum).",
      customer_service_window_hours: 24,
      requires_verified_account_link: true,
      supplier_wa_is_optional: true,
      qr_separation_note: "Terpisah dari QRIS dan Supplier QR.",
    }),
    listLinks: vi.fn().mockResolvedValue({ items: [], total: 0 }),
    getUsageSummary: vi.fn().mockResolvedValue({
      store_id: "store-1",
      period_month: "2026-12",
      inbound_count: 4,
      outbound_production_count: 2,
      outbound_demo_count: 3,
      service_count: 2,
      utility_count: 0,
      failed_count: 0,
      free_service_remaining: 998,
      estimated_cost_before_tax_idr: "0.00",
      estimated_ppn_idr: "0.00",
      estimated_total_cost_idr: "0.00",
      quota: {
        store_id: "store-1",
        monthly_outbound_limit: 1000,
        monthly_utility_limit: 300,
        monthly_budget_cap_idr: "150000.00",
        free_service_monthly_allowance: 1000,
        allow_proactive_alerts: true,
        alert_on_quota_pct: 80,
      },
      quota_utilization_pct: "0.20",
      quota_warning_triggered: false,
      rate_card: {
        region: "Indonesia (+62)",
        source_note: "Tarif resmi Meta Indonesia.",
        inbound_idr: "0.00",
        service_idr: "356.65",
        utility_idr: "356.65",
        authentication_idr: "356.65",
        marketing_idr: "586.33",
        free_service_monthly_allowance: 1000,
        ppn_rate_pct: "11.00",
      },
    }),
    simulateCommand: vi.fn().mockResolvedValue({
      matched_command: "RINGKASAN",
      allowed: true,
      is_demo: true,
      reply_text: "Ringkasan Operasional Kulakan: 1 bahan perlu restock.",
      web_fallback_path: "/dashboard",
      rate_category: "service",
      estimated_cost_idr: "0.00",
      within_free_tier: true,
    }),
  },
  kitchenService: {
    getRecipeOverview: vi.fn().mockResolvedValue({
      items: [],
      total: 2,
      configured_active_count: 1,
      unconfigured_count: 1,
      incomplete_draft_count: 0,
    }),
    listRecipes: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  },
  productService: {
    listProducts: vi.fn().mockResolvedValue({ items: [], total: 0, offset: 0, limit: 200 }),
  },
}));

describe("Phase 6-8 Modular Operational UI Components", () => {
  beforeEach(() => {
    pushToastMock.mockClear();
  });

  it("renders ProcurementTab with restock recommendation and honest forecasting readiness", async () => {
    render(<ProcurementTab canManage={true} />);
    await waitFor(() => {
      expect(screen.getByText("Ayam Fillet")).toBeInTheDocument();
    });
    expect(screen.getByText(/Beli 3 kg/i)).toBeInTheDocument();
    expect(screen.getByText(/Belum Siap \(Rule-Based Aktif\)/i)).toBeInTheDocument();
  });

  it("renders WhatsAppOpsPanel compliance banner and runs allowlisted command simulator", async () => {
    const user = userEvent.setup();
    render(<WhatsAppOpsPanel />);
    await waitFor(() => {
      expect(
        screen.getByText(/Kepatuhan Meta WhatsApp Business Platform/i),
      ).toBeInTheDocument();
    });
    expect(screen.getByText(/Chatbot AI Umum: Nonaktif/i)).toBeInTheDocument();
    const runBtn = screen.getByRole("button", { name: /Uji/i });
    await user.click(runBtn);
    await waitFor(() => {
      expect(screen.getByText(/Ringkasan Operasional Kulakan/i)).toBeInTheDocument();
    });
  });

  it("renders RecipesTab KPI summary cleanly", async () => {
    render(<RecipesTab canManage={true} />);
    await waitFor(() => {
      expect(screen.getByText(/Resep Aktif Terkonfigurasi/i)).toBeInTheDocument();
    });
  });
});
