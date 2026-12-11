import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DashboardFeature } from "@/features/dashboard/DashboardFeature";
import { OcrFeature } from "@/features/ocr/OcrFeature";
import { PosFeature } from "@/features/pos/PosFeature";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import {
  authService,
  dashboardService,
  financialService,
  ocrService,
  paymentService,
  posService,
  productService,
  voiceService,
} from "@/services";
import { ApiClientError } from "@/types/api";
import type { AuthenticatedUser } from "@/types/auth";
import type { OCRDocumentItem, OCRStructuredExtractionResponse } from "@/types/ocr";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/ocr",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("qrcode", () => ({
  default: { toDataURL: () => Promise.resolve("data:image/png;base64,LOCAL_QR_OK") },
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

function makeOcrDoc(overrides: Partial<OCRDocumentItem> = {}): OCRDocumentItem {
  return {
    id: "doc-1",
    store_id: "store-1",
    uploaded_by: "u-store_admin",
    document_type: "expense_receipt",
    document_type_confirmed: true,
    original_filename: "nota_kemasan.png",
    storage_provider: "local",
    mime_type: "image/png",
    file_size_bytes: 12000,
    sha256_checksum: "abc123",
    image_width: 680,
    image_height: 840,
    image_quality_status: "acceptable",
    image_quality_report: null,
    processing_status: "extracted",
    duplicate_status: "none",
    active_extraction_id: "ext-1",
    verified_by: null,
    verified_at: null,
    approved_by: null,
    approved_at: null,
    rejected_by: null,
    rejected_at: null,
    rejection_reason: null,
    downstream_posting_status: "not_posted",
    downstream_reference_type: null,
    downstream_reference_id: null,
    notes: null,
    raw_file_endpoint: "/api/v1/ocr/documents/doc-1/file",
    created_at: "2026-12-05T07:00:00Z",
    updated_at: "2026-12-05T07:00:00Z",
    ...overrides,
  };
}

function makeOcrExtraction(
  docOverrides: Partial<OCRDocumentItem> = {},
  extOverrides: Partial<OCRStructuredExtractionResponse> = {},
): OCRStructuredExtractionResponse {
  const doc = makeOcrDoc(docOverrides);
  return {
    document: doc,
    extraction_id: "ext-1",
    attempt_number: 1,
    processing_status: "completed",
    extracted_document_number: "EXP-QA-001",
    extracted_transaction_date: "2026-12-05",
    extracted_supplier_name: "Toko Kemasan Malioboro",
    extracted_grand_total: "35000.00",
    effective_document_number: "EXP-QA-001",
    effective_transaction_date: "2026-12-05",
    effective_supplier_name: "Toko Kemasan Malioboro",
    effective_grand_total: "35000.00",
    computed_active_items_sum: "35000.00",
    arithmetic_valid: true,
    arithmetic_warnings: [],
    matched_supplier_id: null,
    supplier_match_status: "not_applicable",
    fields: [
      {
        id: "f-total",
        field_name: "grand_total",
        extracted_value: "35000.00",
        normalized_value: "35000.00",
        corrected_value: null,
        effective_value: "35000.00",
        ocr_confidence: 0.96,
        extraction_confidence: 0.96,
        validation_status: "valid",
        validation_note: null,
      },
    ],
    line_items: [],
    duplicate_matches: [],
    ocr_provider: "mock",
    overall_ocr_confidence: 0.96,
    raw_extracted_text: "Grand Total: Rp 35.000",
    ...extOverrides,
  } as OCRStructuredExtractionResponse;
}

describe("Phase 15 Frontend QA: Defect Verification, Reliability & Safety Guards", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it("BUG-001: OcrFeature allows human review, editing, and approval for clean 'extracted' receipts", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));

    const extractedDoc = makeOcrDoc({ processing_status: "extracted" });
    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [extractedDoc],
      total: 1,
      offset: 0,
      limit: 30,
    });
    vi.spyOn(ocrService, "getExtraction").mockResolvedValue(
      makeOcrExtraction({ processing_status: "extracted" }),
    );
    vi.spyOn(ocrService, "getDocumentFileBlob").mockResolvedValue(
      new Blob(["png"], { type: "image/png" }),
    );

    renderWithApp(<OcrFeature />);

    const openBtn = await screen.findByRole("button", { name: /periksa nota/i });
    await user.click(openBtn);

    expect(await screen.findByText(/periksa nota — nota_kemasan\.png/i)).toBeInTheDocument();
    // Inputs and approval CTA must be enabled for 'extracted' documents too!
    expect(screen.getByLabelText(/total nota/i)).not.toBeDisabled();
    expect(screen.getByRole("button", { name: /setujui hasil verifikasi/i })).toBeEnabled();
  });

  it("BUG-002: OcrFeature bridges approved expense_receipt to official Cashbook via createExpenseFromOcr", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));

    const approvedExpenseDoc = makeOcrDoc({
      document_type: "expense_receipt",
      processing_status: "approved",
      approved_at: "2026-12-05T07:05:00Z",
      downstream_posting_status: "ready_for_expense_phase11",
      downstream_reference_type: "expense_handoff_pending_phase11",
    });
    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [approvedExpenseDoc],
      total: 1,
      offset: 0,
      limit: 30,
    });
    vi.spyOn(ocrService, "getExtraction").mockResolvedValue(
      makeOcrExtraction(approvedExpenseDoc),
    );
    vi.spyOn(ocrService, "getDocumentFileBlob").mockResolvedValue(
      new Blob(["png"], { type: "image/png" }),
    );

    const postExpenseSpy = vi
      .spyOn(financialService, "createExpenseFromOcr")
      .mockResolvedValue({
        id: "exp-1",
        store_id: "store-1",
        expense_number: "EXP-20261205-001",
        expense_date: "2026-12-05",
        category: "packaging",
        description: "Pengeluaran dari nota OCR EXP-QA-001",
        vendor_name: "Toko Kemasan Malioboro",
        amount: "35000.00",
        currency: "IDR",
        payment_method: "cash",
        reference_number: "EXP-QA-001",
        ocr_document_id: "doc-1",
        status: "recorded",
        voided_at: null,
        void_reason: null,
        notes: null,
        created_at: "2026-12-05T07:06:00Z",
        updated_at: "2026-12-05T07:06:00Z",
      });

    renderWithApp(<OcrFeature />);

    const viewBtn = await screen.findByRole("button", { name: /lihat/i });
    await user.click(viewBtn);

    const postBtn = await screen.findByRole("button", { name: /catat ke pengeluaran/i });
    await user.click(postBtn);

    await waitFor(() => {
      expect(postExpenseSpy).toHaveBeenCalledWith(
        "doc-1",
        expect.objectContaining({ category: "packaging", payment_method: "cash" }),
      );
    });
  });

  it("BUG-003: PosFeature renders local EMVCo QR data URL over external mock qr_code_url", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-cashier", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("cashier"));

    vi.spyOn(productService, "listProducts").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 200,
    });
    vi.spyOn(dashboardService, "getPaymentSummary").mockResolvedValue(null as never);
    vi.spyOn(posService, "listSales").mockResolvedValue({
      items: [
        {
          id: "sale-qris-1",
          store_id: "store-1",
          cashier_id: "u-cashier",
          transaction_number: "TRX-20261205-001",
          status: "awaiting_payment",
          transaction_date: "2026-12-05T07:00:00Z",
          subtotal: "50000.00",
          grand_total: "50000.00",
          payment_method: "qris",
          stock_deduction_status: "not_deducted",
          paid_at: null,
          items: [],
          created_at: "2026-12-05T07:00:00Z",
          updated_at: "2026-12-05T07:00:00Z",
        },
      ] as never,
      total: 1,
      offset: 0,
      limit: 8,
    });
    vi.spyOn(paymentService, "getPaymentBySale").mockResolvedValue({
      id: "pay-1",
      store_id: "store-1",
      sale_id: "sale-qris-1",
      provider: "mock",
      payment_method: "qris",
      amount: "50000.00",
      currency: "IDR",
      status: "pending",
      reconciliation_status: "none",
      paid_at: null,
      active_attempt: {
        id: "att-1",
        payment_id: "pay-1",
        sale_id: "sale-qris-1",
        attempt_number: 1,
        provider: "mock",
        payment_method: "qris",
        gateway_order_id: "KUL-TEST-1",
        gateway_transaction_id: "mock-tx-1",
        status: "pending",
        amount: "50000.00",
        currency: "IDR",
        qr_string: "00020101021226590016ID.CO.KULAKAN.MOCK",
        qr_code_url: "https://api.sandbox.midtrans.com/v2/qris/mock-tx-1/qr-code",
        qris_expires_at: "2026-12-05T07:15:00Z",
        created_at: "2026-12-05T07:00:00Z",
      },
      created_at: "2026-12-05T07:00:00Z",
      updated_at: "2026-12-05T07:00:00Z",
    } as never);

    renderWithApp(<PosFeature />);

    const resumeBtn = await screen.findByRole("button", { name: /buka qris/i });
    await user.click(resumeBtn);

    const qrImg = (await screen.findByAltText(/kode qris dinamis midtrans/i)) as HTMLImageElement;
    await waitFor(() => {
      expect(qrImg.src).toBe("data:image/png;base64,LOCAL_QR_OK");
    });
  });

  it("Reliability: DashboardFeature displays user-friendly network error and recovers on retry", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-owner", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("store_owner"));

    const ovSpy = vi
      .spyOn(dashboardService, "getOverview")
      .mockRejectedValueOnce(
        new ApiClientError({
          status: 0,
          code: "NETWORK_ERROR",
          userTitle: "Koneksi ke server terputus",
          userMessage: "Periksa koneksi internet Anda lalu coba lagi.",
          nextStep: "Tekan Coba Lagi setelah koneksi kembali.",
          isRetryable: true,
        }),
      )
      .mockResolvedValueOnce({
        store_id: "store-1",
        timezone: "Asia/Jakarta",
        currency: "IDR",
        period_preset: "today",
        period_start: "2026-12-05",
        period_end: "2026-12-05",
        generated_at: "2026-12-05T07:00:00Z",
        revenue: {
          gross_sales: "160000.00",
          discount_total: "0.00",
          returns_adjustment_total: "0.00",
          net_sales: "160000.00",
          store_owned_net_sales: "60000.00",
          consignment_net_sales: "100000.00",
          store_owned_cogs: "30000.00",
          gross_profit: "50000.00",
          estimated_net_profit: "14000.00",
          cogs_completeness_status: "complete",
          missing_cost_units_count: 0,
        },
        transactions: {
          total_transactions: 1,
          paid_count: 1,
          awaiting_payment_count: 0,
          awaiting_confirmation_count: 0,
          draft_count: 0,
          cancelled_count: 0,
          failed_count: 0,
          expired_count: 0,
          status_breakdown: [],
        },
        payments: {
          paid_count: 1,
          pending_count: 0,
          failed_count: 0,
          expired_count: 0,
          cancelled_count: 0,
          reconciliation_required_count: 0,
          total_payments_received: "160000.00",
          cash_payments_received: "0.00",
          digital_payments_received: "160000.00",
          status_breakdown: [],
          method_breakdown: [],
        },
        inventory: {
          active_products_count: 3,
          total_available_sellable_units: 30,
          total_on_hand_units: 30,
          total_reserved_units: 0,
          store_owned_available_units: 20,
          consignment_available_units: 10,
          expired_stock_units: 5,
          pending_inspection_units: 0,
          low_stock_products_count: 1,
          out_of_stock_products_count: 0,
          configured_threshold_products_count: 3,
          unconfigured_threshold_products_count: 0,
          default_min_stock_threshold: 8,
        },
        expiry: {
          expiry_warning_days: 7,
          near_expiry_batches_count: 1,
          near_expiry_units: 2,
          expiring_today_batches_count: 0,
          expired_batches_count: 1,
          expired_units: 5,
          unknown_expiry_batches_count: 0,
        },
        consignment: {
          consignment_units_sold: 4,
          consignment_net_sales: "100000.00",
          estimated_supplier_entitlement: "80000.00",
          store_consignment_commission: "20000.00",
          active_suppliers_count: 1,
          pending_approval_reports_count: 0,
          ready_settlement_statements_count: 1,
          disputed_settlement_statements_count: 0,
          has_unresolved_consignment_terms: false,
        },
        expenses: {
          total_operating_expenses: "36000.00",
          today_operating_expenses: "36000.00",
          recorded_expense_count: 1,
          by_category: { packaging: "36000.00" },
        },
        alerts: {
          unread_notifications_count: 1,
          unresolved_alerts_count: 1,
          critical_unresolved_count: 1,
          by_type: { expiry_warning: 1 },
        },
        data_quality_warnings: [],
        operational_disclaimer: "Estimasi operasional.",
      });
    vi.spyOn(dashboardService, "getExpirySummary").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      as_of_date: "2026-12-05",
      generated_at: "2026-12-05T07:00:00Z",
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
      limit: 5,
    });
    vi.spyOn(dashboardService, "getInventorySummary").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      as_of_date: "2026-12-05",
      generated_at: "2026-12-05T07:00:00Z",
      metrics: {
        active_products_count: 3,
        total_available_sellable_units: 30,
        total_on_hand_units: 30,
        total_reserved_units: 0,
        store_owned_available_units: 20,
        consignment_available_units: 10,
        expired_stock_units: 5,
        pending_inspection_units: 0,
        low_stock_products_count: 0,
        out_of_stock_products_count: 0,
        configured_threshold_products_count: 3,
        unconfigured_threshold_products_count: 0,
        default_min_stock_threshold: 8,
      },
      low_stock_items: [],
      items: [],
      total_items: 0,
      offset: 0,
      limit: 5,
    });

    renderWithApp(<DashboardFeature />);

    expect(await screen.findByText(/koneksi ke server terputus/i)).toBeInTheDocument();
    const retryBtn = screen.getByRole("button", { name: /coba lagi/i });
    await user.click(retryBtn);

    expect((await screen.findAllByText(/160\.000/)).length).toBeGreaterThan(0);
    expect(ovSpy).toHaveBeenCalledTimes(2);
  });

  it("Safety Guard: PosFeature never auto-inserts AMBIGUOUS voice items without cashier resolution", async () => {
    const user = userEvent.setup();
    setAccessToken("tok-cashier", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeUser("cashier"));

    vi.spyOn(productService, "listProducts").mockResolvedValue({
      items: [
        {
          id: "p-1",
          store_id: "store-1",
          name: "Bakpia Kacang Hijau",
          normalized_name: "bakpia kacang hijau",
          category: "Bakpia",
          unit: "kotak",
          sale_price: "25000.00",
          shelf_life_days: 14,
          min_stock_threshold: 8,
          status: "active",
          aliases: [],
          created_by: null,
          updated_by: null,
          created_at: "2026-12-05T00:00:00Z",
          updated_at: "2026-12-05T00:00:00Z",
        },
        {
          id: "p-2",
          store_id: "store-1",
          name: "Bakpia Cokelat",
          normalized_name: "bakpia cokelat",
          category: "Bakpia",
          unit: "kotak",
          sale_price: "28000.00",
          shelf_life_days: 14,
          min_stock_threshold: 8,
          status: "active",
          aliases: [],
          created_by: null,
          updated_by: null,
          created_at: "2026-12-05T00:00:00Z",
          updated_at: "2026-12-05T00:00:00Z",
        },
      ],
      total: 2,
      offset: 0,
      limit: 200,
    });
    vi.spyOn(dashboardService, "getPaymentSummary").mockResolvedValue(null as never);
    vi.spyOn(posService, "listSales").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 8,
    });
    vi.spyOn(voiceService, "processAudio").mockResolvedValue({
      status: "NEEDS_CONFIRMATION",
      intent: "ADD_TO_CART",
      transcript: "Masukkan dua bakpia",
      language: "id",
      asr_provider: "mock",
      nlu_provider: "rule_based",
      evaluation: {
        overall_confidence: 0.62,
        requires_confirmation: true,
        items: [
          {
            product_mention: "bakpia",
            quantity: 2,
            quantity_status: "valid",
            match_status: "AMBIGUOUS",
            matched_product_id: null,
            matched_product_name: null,
            confidence: { overall: 0.62 },
            ready_for_cart_draft: false,
            action: "select_candidate",
            reason: "Beberapa produk Bakpia cocok.",
            candidates: [
              { product_id: "p-1", product_name: "Bakpia Kacang Hijau", score: 0.85 },
              { product_id: "p-2", product_name: "Bakpia Cokelat", score: 0.84 },
            ],
          },
        ],
      },
    } as never);
    const cartSpy = vi.spyOn(posService, "createCartFromVoice");

    renderWithApp(<PosFeature />);

    const audioInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(audioInput).toBeTruthy();
    const fakeWav = new File([new Uint8Array([82, 73, 70, 70])], "ambig.wav", {
      type: "audio/wav",
    });
    await user.upload(audioInput, fakeWav);

    expect(await screen.findByText(/masukkan dua bakpia/i)).toBeInTheDocument();
    const applyBtn = screen.getByRole("button", { name: /masukkan ke keranjang/i });
    await user.click(applyBtn);

    // Must NOT call createCartFromVoice when ambiguous item has no resolved product!
    expect(cartSpy).not.toHaveBeenCalled();
  });
});
