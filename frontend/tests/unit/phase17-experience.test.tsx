import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Bell, Boxes } from "lucide-react";
import {
  AmbientBackground,
  CompositionDonutChart,
  IconButton,
  InteractiveBarChart,
  IsometricCommerce3D,
  KpiCard,
  StackedProportionBar,
  Tabs,
  Toggle,
} from "@/components/ui";
import { DashboardFeature } from "@/features/dashboard/DashboardFeature";
import { InventoryFeature } from "@/features/inventory/InventoryFeature";
import { OcrFeature } from "@/features/ocr/OcrFeature";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import {
  authService,
  dashboardService,
  inventoryService,
  notificationService,
  ocrService,
  productService,
} from "@/services";
import type { AuthenticatedUser } from "@/types/auth";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/dashboard",
  useSearchParams: () => new URLSearchParams(),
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

describe("Phase 17 Material You Visual System & Interactive Features", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it("renders Material You KpiCard, IconButton, Tabs, and Toggle with accessible semantics", async () => {
    const user = userEvent.setup();
    const onTab = vi.fn();
    const onToggle = vi.fn();
    const onIconClick = vi.fn();

    render(
      <div>
        <KpiCard
          label="Stok Layak Jual"
          value="120 unit"
          subtitle="12 produk aktif"
          icon={<Boxes className="h-4 w-4" />}
          iconTone="primary"
        />
        <IconButton
          label="Buka peringatan"
          icon={<Bell className="h-4 w-4" />}
          onClick={onIconClick}
        />
        <Tabs
          ariaLabel="Tab analitik"
          value="payments"
          onChange={onTab}
          options={[
            { value: "payments", label: "Pembayaran" },
            { value: "expenses", label: "Pengeluaran", badge: 3 },
          ]}
        />
        <Toggle
          label="Peringatan otomatis"
          checked={false}
          onChange={onToggle}
        />
      </div>,
    );

    expect(screen.getByText("Stok Layak Jual")).toBeInTheDocument();
    expect(screen.getByText("120 unit")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Buka peringatan" }));
    expect(onIconClick).toHaveBeenCalledTimes(1);

    const expTab = screen.getByRole("tab", { name: /Pengeluaran/i });
    expect(expTab).toHaveAttribute("aria-selected", "false");
    await user.click(expTab);
    expect(onTab).toHaveBeenCalledWith("expenses");

    const sw = screen.getByRole("switch", { name: /Peringatan otomatis/i });
    expect(sw).toHaveAttribute("aria-checked", "false");
    await user.click(sw);
    expect(onToggle).toHaveBeenCalledWith(true);
  });

  it("marks decorative AmbientBackground & IsometricCommerce3D strictly non-blocking and accessible", () => {
    const { container } = render(
      <div>
        <AmbientBackground variant="auth" />
        <AmbientBackground variant="hero" />
        <AmbientBackground variant="tonal-peach" />
        <AmbientBackground variant="empty" />
        <IsometricCommerce3D variant="showcase" />
        <IsometricCommerce3D variant="hero-mini" />
      </div>,
    );

    const hiddenNodes = container.querySelectorAll('[aria-hidden="true"]');
    expect(hiddenNodes.length).toBeGreaterThanOrEqual(4);
    expect(container.querySelectorAll("svg").length).toBeGreaterThanOrEqual(2);
  });

  it("renders interactive SVG charts honestly for empty and populated caller datasets", () => {
    const { rerender } = render(
      <div>
        <CompositionDonutChart
          segments={[
            { id: "a", label: "Milik Toko", value: 0, displayValue: "Rp 0", color: "#39455b" },
          ]}
          centerLabel="Omzet Bersih"
          centerValue="Rp 0"
          emptyLabel="Belum ada omzet"
        />
        <InteractiveBarChart items={[]} emptyLabel="Belum ada baris" />
        <StackedProportionBar
          segments={[{ id: "s1", label: "Aktif", value: 0, displayValue: "0 unit", color: "#39455b" }]}
          emptyLabel="Stok kosong"
        />
      </div>,
    );

    expect(screen.getByText("Belum ada omzet")).toBeInTheDocument();
    expect(screen.getByText("Belum ada baris")).toBeInTheDocument();
    expect(screen.getByText("Stok kosong")).toBeInTheDocument();

    rerender(
      <div>
        <CompositionDonutChart
          segments={[
            { id: "a", label: "Milik Toko", value: 100000, displayValue: "Rp 100.000", color: "#39455b" },
            { id: "b", label: "Konsinyasi", value: 300000, displayValue: "Rp 300.000", color: "#f08f5c" },
          ]}
          centerLabel="Omzet Bersih"
          centerValue="Rp 400.000"
        />
        <InteractiveBarChart
          items={[
            { id: "qris", label: "QRIS Dinamis", value: 400000, displayValue: "Rp 400.000", subLabel: "4 trx", color: "#39455b" },
          ]}
        />
        <StackedProportionBar
          segments={[
            { id: "s1", label: "Milik Toko", value: 25, displayValue: "25 unit", color: "#39455b" },
            { id: "s2", label: "Konsinyasi", value: 15, displayValue: "15 unit", color: "#f08f5c" },
          ]}
        />
      </div>,
    );

    expect(screen.getByText("75%")).toBeInTheDocument();
    expect(screen.getByText("25%")).toBeInTheDocument();
    expect(screen.getByText("QRIS Dinamis")).toBeInTheDocument();
    expect(screen.getByText("25 unit")).toBeInTheDocument();

    const circles = document.querySelectorAll("circle");
    if (circles[1]) {
      fireEvent.mouseEnter(circles[1]);
      fireEvent.mouseLeave(circles[1]);
    }
  });

  it("DashboardFeature renders RBAC quick actions and interactive breakdown tabs from real payload", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner-p17", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));
    vi.spyOn(dashboardService, "getOverview").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      currency: "IDR",
      period_preset: "today",
      period_start: "2026-12-06",
      period_end: "2026-12-06",
      generated_at: "2026-12-06T08:00:00Z",
      revenue: {
        gross_sales: "500000.00",
        discount_total: "0.00",
        returns_adjustment_total: "0.00",
        net_sales: "500000.00",
        store_owned_net_sales: "200000.00",
        consignment_net_sales: "300000.00",
        store_owned_cogs: "120000.00",
        gross_profit: "140000.00",
        estimated_net_profit: "90000.00",
        cogs_completeness_status: "complete",
        missing_cost_units_count: 0,
      },
      transactions: {
        total_transactions: 5,
        paid_count: 5,
        awaiting_payment_count: 0,
        awaiting_confirmation_count: 0,
        draft_count: 0,
        failed_count: 0,
        expired_count: 0,
        cancelled_count: 0,
        status_breakdown: [{ status: "paid", count: 5, amount: "500000.00" }],
      },
      payments: {
        cash_payments_received: "100000.00",
        digital_payments_received: "400000.00",
        total_payments_received: "500000.00",
        paid_count: 5,
        pending_count: 0,
        failed_count: 0,
        expired_count: 0,
        cancelled_count: 0,
        reconciliation_required_count: 0,
        status_breakdown: [{ status: "paid", count: 5, amount: "500000.00" }],
        method_breakdown: [
          { payment_method: "qris", transaction_count: 4, amount_received: "400000.00" },
          { payment_method: "cash", transaction_count: 1, amount_received: "100000.00" },
        ],
      },
      inventory: {
        active_products_count: 8,
        total_on_hand_units: 60,
        total_reserved_units: 4,
        total_available_sellable_units: 56,
        store_owned_available_units: 30,
        consignment_available_units: 26,
        expired_stock_units: 0,
        pending_inspection_units: 0,
        low_stock_products_count: 0,
        out_of_stock_products_count: 0,
        configured_threshold_products_count: 8,
        unconfigured_threshold_products_count: 0,
        default_min_stock_threshold: 5,
      },
      expiry: {
        expiry_warning_days: 7,
        near_expiry_batches_count: 0,
        near_expiry_units: 0,
        expiring_today_batches_count: 0,
        expired_batches_count: 0,
        expired_units: 0,
        unknown_expiry_batches_count: 0,
      },
      consignment: {
        consignment_units_sold: 10,
        consignment_net_sales: "300000.00",
        estimated_supplier_entitlement: "240000.00",
        store_consignment_commission: "60000.00",
        active_suppliers_count: 2,
        pending_approval_reports_count: 0,
        ready_settlement_statements_count: 1,
        disputed_settlement_statements_count: 0,
        has_unresolved_consignment_terms: false,
      },
      expenses: {
        total_operating_expenses: "50000.00",
        today_operating_expenses: "50000.00",
        recorded_expense_count: 1,
        by_category: { packaging: "50000.00" },
      },
      alerts: {
        unread_notifications_count: 0,
        unresolved_alerts_count: 0,
        critical_unresolved_count: 0,
        by_type: {},
      },
      data_quality_warnings: [],
      operational_disclaimer: "Laporan operasional internal.",
    });
    vi.spyOn(dashboardService, "getExpirySummary").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      as_of_date: "2026-12-06",
      generated_at: "2026-12-06T08:00:00Z",
      metrics: {
        expiry_warning_days: 7,
        near_expiry_batches_count: 0,
        near_expiry_units: 0,
        expiring_today_batches_count: 0,
        expired_batches_count: 0,
        expired_units: 0,
        unknown_expiry_batches_count: 0,
      },
      near_expiry_batches: [],
      near_expiry_total: 0,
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

    await waitFor(() => {
      expect(screen.getByText("Proporsi Omzet & Stok")).toBeInTheDocument();
    });

    expect(screen.getByRole("link", { name: /Kasir POS/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Scan Nota/i })).toBeInTheDocument();
    expect(screen.getByText("QRIS Dinamis")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /Pengeluaran/i }));
    expect(screen.getByText("Kemasan")).toBeInTheDocument();
  });

  it("InventoryFeature opens Batch Detail Drawer calling inventoryService.getBatch", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner-inv", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));
    vi.spyOn(dashboardService, "getInventorySummary").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      as_of_date: "2026-12-06",
      generated_at: "2026-12-06T08:00:00Z",
      metrics: {
        active_products_count: 1,
        total_on_hand_units: 12,
        total_reserved_units: 0,
        total_available_sellable_units: 12,
        store_owned_available_units: 12,
        consignment_available_units: 0,
        expired_stock_units: 0,
        pending_inspection_units: 0,
        low_stock_products_count: 0,
        out_of_stock_products_count: 0,
        configured_threshold_products_count: 1,
        unconfigured_threshold_products_count: 0,
        default_min_stock_threshold: 5,
      },
      low_stock_items: [],
      items: [],
      total_items: 0,
      offset: 0,
      limit: 1,
    });
    vi.spyOn(productService, "listProducts").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 200,
    });
    const batchRow = {
      id: "batch-1",
      store_id: "store-1",
      product_id: "prod-1",
      supplier_id: null,
      consignment_receipt_id: null,
      consignment_receipt_item_id: null,
      batch_code: "BCH-2026-001",
      source_type: "store_owned" as const,
      batch_reference: null,
      product_name_snapshot: "Bakpia Pathok 25",
      unit_snapshot: "kotak",
      received_at: "2026-12-05T08:00:00Z",
      initial_quantity: 20,
      remaining_quantity: 12,
      expiry_date: "2026-12-20",
      expiration_status: "known" as const,
      requires_expiry_inspection: false,
      status: "active" as const,
      expiry_state: "safe",
      days_until_expiry: 14,
      is_allocatable: true,
      notes: "Stok kulakan pagi",
      created_by: "u-store_owner",
      updated_by: null,
      created_at: "2026-12-05T08:00:00Z",
      updated_at: "2026-12-05T08:00:00Z",
    };
    vi.spyOn(inventoryService, "listBatches").mockResolvedValue({
      items: [batchRow],
      total: 1,
      offset: 0,
      limit: 15,
    });
    const detailSpy = vi.spyOn(inventoryService, "getBatch").mockResolvedValue({
      ...batchRow,
      movements: [
        {
          id: "mov-1",
          store_id: "store-1",
          batch_id: "batch-1",
          product_id: "prod-1",
          supplier_id: null,
          movement_type: "sale_deduction",
          quantity_change: -8,
          quantity_before: 20,
          quantity_after: 12,
          reference_type: "sale",
          reference_id: "sale-1",
          reason: null,
          description: "Terjual di kasir",
          actor_id: "u-cashier",
          operation_key: null,
          idempotency_key: null,
          created_at: "2026-12-05T12:00:00Z",
        },
      ],
    });

    renderWithApp(<InventoryFeature />);

    await waitFor(() => {
      expect(screen.getByText("Bakpia Pathok 25")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Detail/i }));

    await waitFor(() => {
      expect(detailSpy).toHaveBeenCalledWith("batch-1");
      expect(screen.getByText("Detail Batch Inventori")).toBeInTheDocument();
      expect(screen.getByText("Terjual di kasir")).toBeInTheDocument();
    });
  });

  it("OcrFeature displays non-null confidence scores, opens raw/history modal, and reviews suspected duplicate", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner-ocr", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));

    const doc = {
      id: "doc-1",
      store_id: "store-1",
      uploaded_by: "u-store_owner",
      document_type: "expense_receipt" as const,
      document_type_confirmed: false,
      original_filename: "nota-kemasan.jpg",
      storage_provider: "local",
      mime_type: "image/jpeg",
      file_size_bytes: 12000,
      sha256_checksum: "abc",
      image_width: 800,
      image_height: 1200,
      image_quality_status: "good",
      image_quality_report: null,
      processing_status: "needs_review" as const,
      duplicate_status: "suspected" as const,
      active_extraction_id: "ext-1",
      verified_by: null,
      verified_at: null,
      approved_by: null,
      approved_at: null,
      rejected_by: null,
      rejected_at: null,
      rejection_reason: null,
      downstream_posting_status: "not_posted" as const,
      downstream_reference_type: null,
      downstream_reference_id: null,
      notes: null,
      raw_file_endpoint: "/api/v1/ocr/documents/doc-1/file",
      created_at: "2026-12-06T07:00:00Z",
      updated_at: "2026-12-06T07:00:00Z",
    };

    const extraction = {
      document: doc,
      extraction_id: "ext-1",
      attempt_number: 1,
      ocr_provider: "paddleocr",
      processing_status: "completed",
      overall_ocr_confidence: 0.87,
      extracted_document_number: "INV-01",
      extracted_transaction_date: "2026-12-06",
      extracted_supplier_name: "Toko Plastik Jaya",
      matched_supplier_id: null,
      supplier_match_status: "unmatched",
      extracted_grand_total: "75000",
      effective_document_number: "INV-01",
      effective_transaction_date: "2026-12-06",
      effective_supplier_name: "Toko Plastik Jaya",
      effective_grand_total: "75000",
      computed_active_items_sum: "75000",
      arithmetic_valid: true,
      arithmetic_warnings: [],
      fields: [
        {
          id: "f-1",
          field_name: "grand_total",
          extracted_value: "75000",
          normalized_value: "75000",
          corrected_value: null,
          effective_value: "75000",
          ocr_confidence: 0.91,
          extraction_confidence: 0.91,
          validation_status: "valid" as const,
          validation_note: null,
        },
      ],
      line_items: [],
      duplicate_matches: [
        {
          id: "dup-1",
          document_id: "doc-1",
          matched_document_id: "doc-0",
          matched_original_filename: "nota-lama.jpg",
          matched_document_status: "approved",
          similarity_score: 0.84,
          match_reasons: ["total_sama"],
          review_status: "suspected" as const,
          review_note: null,
          created_at: "2026-12-06T07:01:00Z",
        },
      ],
    };

    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [doc],
      total: 1,
      offset: 0,
      limit: 20,
    });
    vi.spyOn(ocrService, "getExtraction").mockResolvedValue(extraction);
    vi.spyOn(ocrService, "getDocumentFileBlob").mockRejectedValue(new Error("no preview"));
    const rawSpy = vi.spyOn(ocrService, "getRawExtraction").mockResolvedValue({
      extraction_id: "ext-1",
      document_id: "doc-1",
      attempt_number: 1,
      ocr_provider: "paddleocr",
      ocr_model_version: "v4",
      processing_status: "completed",
      raw_extracted_text: "TOKO PLASTIK JAYA\nTOTAL 75.000",
      raw_regions: [],
      preprocessing_metadata: null,
      overall_ocr_confidence: 0.87,
      processing_duration_ms: 420,
      error_code: null,
      error_message: null,
      created_at: "2026-12-06T07:00:05Z",
    });
    const histSpy = vi.spyOn(ocrService, "getProcessingHistory").mockResolvedValue({
      document_id: "doc-1",
      extractions: [],
      revisions: [
        {
          id: "rev-1",
          document_id: "doc-1",
          extraction_id: "ext-1",
          action: "uploaded",
          previous_status: null,
          new_status: "uploaded",
          changed_fields: null,
          reason: "Unggahan kasir",
          actor_id: "u-store_owner",
          created_at: "2026-12-06T07:00:00Z",
        },
      ],
    });
    const dupSpy = vi.spyOn(ocrService, "reviewDuplicateMatch").mockResolvedValue({
      ...extraction.duplicate_matches[0],
      review_status: "confirmed_distinct",
    });

    renderWithApp(<OcrFeature />);

    await waitFor(() => {
      expect(screen.getByText("nota-kemasan.jpg")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Periksa/i }));

    await waitFor(() => {
      expect(screen.getByText(/Skor keseluruhan: 87%/i)).toBeInTheDocument();
      expect(screen.getByText("91%")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Tandai Beda/i }));
    await waitFor(() => {
      expect(dupSpy).toHaveBeenCalledWith("doc-1", "dup-1", { decision: "confirmed_distinct" });
    });

    await user.click(screen.getByRole("button", { name: /Teks Mentah & Riwayat/i }));
    await waitFor(() => {
      expect(rawSpy).toHaveBeenCalledWith("doc-1");
      expect(histSpy).toHaveBeenCalledWith("doc-1");
      expect(screen.getByText(/TOTAL 75\.000/i)).toBeInTheDocument();
      expect(screen.getByText(/Unggahan kasir/i)).toBeInTheDocument();
    });
  });
});
