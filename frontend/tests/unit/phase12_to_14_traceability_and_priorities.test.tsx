import React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { PrioritasHariIniCard } from "@/features/dashboard/PrioritasHariIniCard";
import { JejakNotaDrawer } from "@/components/shared/JejakNotaDrawer";
import { ToastProvider } from "@/components/feedback";

vi.mock("@/services", () => ({
  procurementService: {
    getDailyPriorities: vi.fn(),
    getDailySummary: vi.fn(),
  },
  traceabilityService: {
    fetchTrace: vi.fn(),
  },
  ocrService: {
    getDocumentFileBlob: vi.fn(),
  },
}));

import { procurementService, traceabilityService } from "@/services";

describe("Phase 12-14 Prioritas Hari Ini & Jejak Nota UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders Pakai Dulu, Beli Dulu, Harga Naik and deterministic daily summary template", async () => {
    vi.mocked(procurementService.getDailyPriorities).mockResolvedValue({
      store_id: "store-1",
      as_of_date: "2026-12-09",
      target_date: "2026-12-10",
      expiry_usable_until_policy: "inclusive_expiry_date",
      unconfigured_threshold_products_count: 0,
      explanation_note: "Aturan deterministik.",
      pakai_dulu: [
        {
          batch_id: "batch-1",
          batch_code: "AYM-01",
          product_id: "prod-1",
          product_name: "Ayam Fillet",
          remaining_quantity: 1000,
          unit: "gram",
          expiry_date: "2026-12-10",
          expiration_status: "known",
          expiry_source: "manual",
          expiry_confirmed: true,
          remaining_days: 1,
          expiry_status_label: "confirmed_urgent",
          is_usable_normally: true,
          estimated_value_at_risk: "45000.00",
          priority_rank: 1,
          reason: "Kedaluwarsa terverifikasi dalam 1 hari.",
          recommended_action: "Pakai lebih dulu (FEFO).",
          source_reference: "Purchase po-1",
          trace_endpoint: "/api/v1/traceability/batches/batch-1",
        },
      ],
      beli_dulu: [
        {
          product_id: "prod-1",
          product_name: "Ayam Fillet",
          base_unit: "gram",
          purchase_unit: "kg",
          usable_stock_for_target_date: 1000,
          confirmed_incoming_stock: 0,
          projected_available_for_target_date: 1000,
          min_stock_threshold: 2000,
          target_stock_level: 5000,
          recommended_base_quantity: 4000,
          recommended_purchase_quantity: "4",
          estimated_unit_price: "45000.00",
          estimated_total_cost: "180000.00",
          preferred_supplier_id: "sup-1",
          preferred_supplier_name: "Agen Ayam",
          has_unverified_expiry_uncertainty: false,
          requires_threshold_configuration: false,
          reason: "Stok layak besok di bawah batas minimum.",
          recommended_action: "Beli 4 kg.",
          batches_evaluated: [],
        },
      ],
      harga_naik: [
        {
          id: "alert-1",
          product_id: "prod-1",
          product_name: "Ayam Fillet",
          supplier_id: "sup-1",
          supplier_name: "Agen Ayam",
          comparison_scope: "same_supplier",
          normalized_unit: "gram",
          previous_unit_price: "40.00",
          current_unit_price: "46.00",
          price_delta: "6.00",
          change_percentage: "15.00",
          direction: "increase",
          severity: "high",
          status: "open",
          note: null,
          created_at: "2026-12-09T01:00:00Z",
        },
      ],
    });

    vi.mocked(procurementService.getDailySummary).mockResolvedValue({
      store_id: "store-1",
      as_of_date: "2026-12-09",
      target_date: "2026-12-10",
      generated_by: "deterministic_template_engine",
      summary_text: "Ringkasan Operasional Kulakan (2026-12-09)\n1. PAKAI DULU: Ayam Fillet",
      pakai_dulu_count: 1,
      beli_dulu_count: 1,
      harga_naik_count: 1,
    });

    render(
      <ToastProvider>
        <PrioritasHariIniCard />
      </ToastProvider>,
    );

    expect(await screen.findByText(/Prioritas Hari Ini/i)).toBeInTheDocument();
    expect(screen.getByText("1 hr lagi")).toBeInTheDocument();
    expect(screen.getByText(/Sisa 1\.000 gram/i)).toBeInTheDocument();
    expect(screen.getByText(/Beli 4 kg/i)).toBeInTheDocument();
    expect(screen.getByText(/Stok 1\.000 \/ min 2\.000 gram/i)).toBeInTheDocument();
    expect(screen.getByText(/\+15\.00%/i)).toBeInTheDocument();
    expect(screen.getByText("Agen Ayam")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Ringkasan Harian/i }));
    expect(await screen.findByText(/Template Ringkasan Deterministik/i)).toBeInTheDocument();
  });

  it("renders JejakNotaDrawer evidence chain, corrections and missing evidence notes", async () => {
    vi.mocked(traceabilityService.fetchTrace).mockResolvedValue({
      source_type: "batch",
      source_id: "batch-1",
      store_id: "store-1",
      title: "Jejak Nota Batch AYM-01",
      summary: "Ayam Fillet — sisa 1000/2000 gram.",
      rule_explanation: "Saldo dihitung dari StockMovement.",
      evidence_complete: true,
      missing_evidence_notes: [],
      batch: {
        batch_id: "batch-1",
        batch_code: "AYM-01",
        product_id: "prod-1",
        product_name: "Ayam Fillet",
        supplier_id: "sup-1",
        supplier_name: "Agen Ayam",
        initial_quantity: 2000,
        remaining_quantity: 1000,
        unit_snapshot: "gram",
        unit_cost: "45.00",
        expiry_date: "2026-12-10",
        expiration_status: "known",
        expiry_source: "manual",
        expiry_confirmed: true,
        status: "active",
        origin_classification: "verified_purchase",
        received_at: "2026-12-09T00:00:00Z",
      },
      purchase: {
        purchase_id: "po-1",
        purchase_number: "PO-20261209-01",
        invoice_number: "INV-01",
        transaction_date: "2026-12-09",
        supplier_id: "sup-1",
        supplier_name: "Agen Ayam",
        total_amount: "90000.00",
        status: "confirmed",
        source_type: "ocr",
        confirmed_by: "user-1",
        confirmed_at: "2026-12-09T01:00:00Z",
      },
      purchase_item: null,
      receipt: null,
      receipt_line: null,
      price_comparison: null,
      related_batches: [],
      corrections: [
        {
          id: "corr-1",
          field_name: "subtotal",
          original_ocr_value: "80000",
          previous_value: "80000",
          corrected_value: "90000",
          reason: "Salah baca angka",
          corrected_by: "user-1",
          created_at: "2026-12-09T00:30:00Z",
        },
      ],
      approval_logs: [
        {
          id: "log-1",
          action: "ocr_document.approved",
          entity_type: "ocr_document",
          entity_id: "doc-1",
          actor_id: "user-1",
          actor_role: "store_owner",
          metadata: null,
          created_at: "2026-12-09T01:00:00Z",
        },
      ],
    });

    render(
      <ToastProvider>
        <JejakNotaDrawer open={true} onClose={() => {}} sourceType="batch" sourceId="batch-1" />
      </ToastProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Jejak Nota Batch AYM-01/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/PO-20261209-01/i)).toBeInTheDocument();
    expect(screen.getByText(/ocr_document\.approved/i)).toBeInTheDocument();
  });
});
