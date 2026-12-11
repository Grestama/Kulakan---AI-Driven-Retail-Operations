import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { OcrFeature } from "@/features/ocr/OcrFeature";
import { setAccessToken, clearAccessToken } from "@/lib/auth/session-store";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import {
  authService,
  ocrService,
  productService,
  purchaseService,
  supplierService,
  systemService,
} from "@/services";
import type { AuthenticatedUser } from "@/types/auth";
import type {
  OCRDocumentItem,
  OCRStructuredExtractionResponse,
  ThreeAxisFieldAssessment,
} from "@/types/ocr";
import type { SystemCapabilitiesResponse } from "@/types/system";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/ocr",
  useSearchParams: () => new URLSearchParams(),
}));

function makeOwner(): AuthenticatedUser {
  return {
    id: "u-owner-p4",
    full_name: "Pemilik Toko P4",
    email: "owner4@kulakan.id",
    role: "store_owner",
    store_id: "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS.store_owner],
  };
}

function makeCapabilities(): SystemCapabilitiesResponse {
  return {
    product_focus: "nota_pintar",
    environment: "test",
    ocr: {
      status: "inactive",
      label: "Belum Aktif",
      detail: "OCR engine lokal tidak aktif.",
      is_optional: false,
      ai_inference_enabled: false,
      provider: "paddleocr_http",
      provider_configured: false,
      live_field_dataset_verified: false,
    },
    voice_ai: {
      status: "inactive",
      label: "Belum Aktif (Opsional)",
      detail: "Opsional",
      is_optional: true,
      provider: "whisper",
      nlu_provider: "rule_based",
      regional_languages_supported: [],
      live_audio_verified: false,
    },
    whatsapp: {
      status: "simulated",
      label: "Mode Demo",
      detail: "Demo",
      is_optional: true,
      mode: "demo",
      demo_mode_enabled: true,
      cloud_api_configured: false,
    },
    qris_payment: {
      status: "not_configured",
      label: "Belum Dikonfigurasi",
      detail: "Not configured",
      is_optional: true,
      provider: "midtrans",
      server_webhook_verification_configured: false,
      verification_method: "server_webhook_sha512",
    },
    google_auth: {
      status: "not_configured",
      label: "Belum Dikonfigurasi",
      detail: "Not configured",
      is_optional: false,
      configured: false,
    },
    storage: { provider: "local", private_access_enforced: true },
  };
}

function makeAssessment(
  fieldName: string,
  label: string,
  opts: {
    ocrScore: number | null;
    confLevel: "high" | "medium" | "low" | "missing";
    hitlStatus: "unreviewed" | "needs_review" | "low_confidence" | "missing" | "user_corrected" | "approved";
    bizStatus?: "passed" | "warning" | "failed" | "pending_mapping";
    requiresReview?: boolean;
  },
): ThreeAxisFieldAssessment {
  return {
    field_name: fieldName,
    label,
    effective_value: opts.confLevel === "missing" ? null : "sample",
    raw_ocr_value: opts.confLevel === "missing" ? null : "sample",
    is_corrected: opts.hitlStatus === "user_corrected",
    ocr_confidence: {
      raw_provider_score: opts.ocrScore,
      granularity: opts.ocrScore === null ? "none" : "word",
      provider_supplied: opts.ocrScore !== null,
      note: null,
    },
    extraction_quality: {
      heuristic_score: 0.88,
      status: opts.confLevel === "missing" ? "missing" : "strong",
      basis: "rule_based_heuristic",
      is_model_probability: false,
      note: null,
    },
    business_validation: {
      status: opts.bizStatus ?? "passed",
      rule_codes: [],
      messages: [],
    },
    review: {
      confidence_level: opts.confLevel,
      hitl_status: opts.hitlStatus,
      requires_review: opts.requiresReview ?? opts.hitlStatus !== "approved",
      priority: opts.requiresReview ? "high" : "none",
      reason: "Test",
    },
  };
}

function makePhase4Extraction(status: "needs_review" | "approved" = "needs_review"): OCRStructuredExtractionResponse {
  const doc: OCRDocumentItem = {
    id: "doc-p4-1",
    store_id: "store-1",
    uploaded_by: "u-owner-p4",
    document_type: "purchase_receipt",
    document_type_confirmed: false,
    original_filename: "nota_phase4.png",
    storage_provider: "local",
    mime_type: "image/png",
    file_size_bytes: 15000,
    sha256_checksum: "def456",
    image_width: 720,
    image_height: 920,
    image_quality_status: "acceptable",
    image_quality_report: null,
    processing_status: status,
    duplicate_status: "none",
    active_extraction_id: "ext-p4-1",
    verified_by: null,
    verified_at: null,
    approved_by: status === "approved" ? "u-owner-p4" : null,
    approved_at: status === "approved" ? "2026-12-09T08:00:00Z" : null,
    rejected_by: null,
    rejected_at: null,
    rejection_reason: null,
    downstream_posting_status: "not_posted",
    downstream_reference_type: null,
    downstream_reference_id: null,
    notes: null,
    raw_file_endpoint: "/api/v1/ocr/documents/doc-p4-1/file",
    created_at: "2026-12-09T07:50:00Z",
    updated_at: "2026-12-09T07:55:00Z",
  };

  return {
    document: doc,
    extraction_id: "ext-p4-1",
    attempt_number: 1,
    ocr_provider: "paddleocr_http",
    processing_status: "completed",
    overall_ocr_confidence: null,
    confidence_granularity: "none",
    confidence_available: false,
    thresholds_calibrated: false,
    confidence_policy: {
      thresholds_calibrated: false,
      calibration_note: "Ambang batas sementara belum dikalibrasi 30 nota nyata.",
      provider_confidence_available: false,
      provider_confidence_granularity: "none",
      field_thresholds: {},
    },
    review_summary: {
      total_fields_evaluated: 5,
      high_confidence_count: 1,
      medium_confidence_count: 1,
      low_confidence_count: 1,
      missing_count: 1,
      user_corrected_count: 1,
      approved_count: 1,
      unreviewed_count: 1,
      business_rule_warning_count: 1,
      business_rule_failed_count: 0,
      fields_requiring_review_count: 3,
      items_requiring_review_count: 1,
      blocking_rules_present: false,
    },
    header_assessments: {
      supplier_name: makeAssessment("supplier_name", "Nama Pemasok", {
        ocrScore: null,
        confLevel: "missing",
        hitlStatus: "missing",
        requiresReview: true,
      }),
      grand_total: makeAssessment("grand_total", "Total Nota", {
        ocrScore: 0.62,
        confLevel: "low",
        hitlStatus: "low_confidence",
        bizStatus: "warning",
        requiresReview: true,
      }),
    },
    business_rule_findings: [
      {
        rule_code: "UNIT_CATALOG_MISMATCH",
        severity: "warning",
        scope: "line_item",
        field_name: "unit",
        line_item_id: "li-p4-1",
        message: "Baris #1: satuan nota 'kg' tidak cocok dengan satuan katalog 'dus'.",
      },
    ],
    extracted_document_number: "P4-100",
    extracted_transaction_date: "2026-12-08",
    extracted_supplier_name: null,
    matched_supplier_id: null,
    supplier_match_status: "not_found",
    extracted_grand_total: "60000.00",
    effective_document_number: "P4-100",
    effective_transaction_date: "2026-12-08",
    effective_supplier_name: null,
    effective_grand_total: "60000.00",
    computed_active_items_sum: "60000.00",
    arithmetic_valid: true,
    arithmetic_warnings: [],
    fields: [],
    line_items: [
      {
        id: "li-p4-1",
        line_number: 1,
        raw_line_text: "Tepung Terigu 5 kg 12.000 60.000",
        extracted_product_name: "Tepung Terigu",
        extracted_quantity: 5,
        extracted_unit: "kg",
        extracted_unit_price: "12000.00",
        extracted_line_total: "60000.00",
        corrected_product_name: null,
        corrected_quantity: null,
        corrected_unit: null,
        corrected_unit_price: null,
        corrected_line_total: null,
        effective_product_name: "Tepung Terigu",
        effective_quantity: 5,
        effective_unit: "kg",
        effective_unit_price: "12000.00",
        effective_line_total: "60000.00",
        extracted_expiry_date: null,
        expiry_source: "none",
        entry_source: "ocr",
        expiration_status: "unknown_needs_inspection",
        expiration_date: null,
        matched_product_id: "prod-1",
        catalog_product_unit: "dus",
        product_match_status: "matched",
        product_match_candidates: [],
        ocr_confidence: null,
        confidence_granularity: "none",
        arithmetic_consistent: true,
        validation_status: "low_confidence",
        validation_note: "Perlu cek satuan & nominal",
        field_assessments: {
          unit: makeAssessment("unit", "Satuan", {
            ocrScore: null,
            confLevel: "low",
            hitlStatus: "low_confidence",
            bizStatus: "warning",
            requiresReview: true,
          }),
        },
        is_deleted_by_user: false,
      },
      {
        id: "li-p4-2",
        line_number: 2,
        raw_line_text: "Gula Halus 2 kg 15.000 30.000",
        extracted_product_name: "Gula Halus",
        extracted_quantity: 2,
        extracted_unit: "kg",
        extracted_unit_price: "15000.00",
        extracted_line_total: "30000.00",
        corrected_product_name: null,
        corrected_quantity: null,
        corrected_unit: null,
        corrected_unit_price: null,
        corrected_line_total: null,
        effective_product_name: "Gula Halus",
        effective_quantity: 2,
        effective_unit: "kg",
        effective_unit_price: "15000.00",
        effective_line_total: "30000.00",
        extracted_expiry_date: null,
        expiry_source: "none",
        entry_source: "ocr",
        expiration_status: "unknown_needs_inspection",
        expiration_date: null,
        matched_product_id: "prod-2",
        catalog_product_unit: "kg",
        product_match_status: "matched",
        product_match_candidates: [],
        ocr_confidence: 0.96,
        confidence_granularity: "word",
        arithmetic_consistent: true,
        validation_status: "valid",
        validation_note: null,
        field_assessments: {
          item_name: makeAssessment("item_name", "Nama Barang", {
            ocrScore: 0.96,
            confLevel: "high",
            hitlStatus: "approved",
            bizStatus: "passed",
            requiresReview: false,
          }),
        },
        is_deleted_by_user: false,
      },
    ],
    duplicate_matches: [],
  };
}

function renderOcr() {
  return render(
    <ToastProvider>
      <AuthProvider>
        <OcrFeature />
      </AuthProvider>
    </ToastProvider>,
  );
}

describe("Phase 4 — AI Validation & Human-in-the-Loop UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
    setAccessToken("tok-owner-p4", 900);
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn(() => "blob:http://localhost/p4-receipt"),
      revokeObjectURL: vi.fn(),
    });
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeOwner());
    vi.spyOn(systemService, "getCapabilities").mockResolvedValue(makeCapabilities());
    vi.spyOn(productService, "listProducts").mockResolvedValue({
      items: [
        {
          id: "prod-1",
          store_id: "store-1",
          name: "Tepung Terigu",
          normalized_name: "tepung terigu",
          category: "Bahan",
          unit: "dus",
          sale_price: "12000.00",
          status: "active",
          shelf_life_days: null,
          min_stock_threshold: 5,
          aliases: [],
          created_at: "2026-12-01T00:00:00Z",
          updated_at: "2026-12-01T00:00:00Z",
          created_by: null,
          updated_by: null,
        },
        {
          id: "prod-2",
          store_id: "store-1",
          name: "Gula Halus",
          normalized_name: "gula halus",
          category: "Bahan",
          unit: "kg",
          sale_price: "15000.00",
          status: "active",
          shelf_life_days: null,
          min_stock_threshold: 5,
          aliases: [],
          created_at: "2026-12-01T00:00:00Z",
          updated_at: "2026-12-01T00:00:00Z",
          created_by: null,
          updated_by: null,
        },
      ],
      total: 2,
      offset: 0,
      limit: 200,
    });
    vi.spyOn(supplierService, "listSuppliers").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 100,
    });
    vi.spyOn(purchaseService, "listPurchases").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 50,
    });
    vi.spyOn(ocrService, "getDocumentFileBlob").mockResolvedValue(
      new Blob(["img"], { type: "image/png" }),
    );
  });

  it("displays separated 3-axis assessment, null confidence honesty, 5 HITL indicators, unit mismatch & priority filter", async () => {
    const user = userEvent.setup();
    const extraction = makePhase4Extraction("needs_review");
    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [extraction.document],
      total: 1,
      offset: 0,
      limit: 30,
    });
    vi.spyOn(ocrService, "getExtraction").mockResolvedValue(extraction);

    renderOcr();
    await user.click(await screen.findByRole("button", { name: /Periksa Nota/i }));

    expect(await screen.findByText(/Evaluasi Tiga Sumbu & Kesiapan Verifikasi/i)).toBeInTheDocument();
    expect(screen.getByText(/Skor OCR: Tidak tersedia dari provider/i)).toBeInTheDocument();
    expect(screen.getByText(/Threshold Belum Dikalibrasi/i)).toBeInTheDocument();

    // All 5 HITL status labels
    expect(screen.getByText(/Belum Diperiksa: 1/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Confidence Rendah/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText(/Tidak Ditemukan/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Dikoreksi: 1/i)).toBeInTheDocument();
    expect(screen.getByText(/Disetujui: 1/i)).toBeInTheDocument();

    // Unit catalog mismatch notice (kg vs dus)
    expect(
      screen.getByText(/Satuan nota \(kg\) berbeda dari satuan katalog \(dus\)/i),
    ).toBeInTheDocument();

    // Priority filter hides high-confidence row #2
    expect(screen.getByDisplayValue("Gula Halus")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Perlu Diperiksa \(1\)/i }));
    await waitFor(() => {
      expect(screen.queryByDisplayValue("Gula Halus")).not.toBeInTheDocument();
    });
    expect(screen.getByDisplayValue("Tepung Terigu")).toBeInTheDocument();
  });

  it(
    "shows append-only field corrections in audit modal, sends rejection failure_category, and lazy-loads analytics tab",
    async () => {
      const user = userEvent.setup();
    const extraction = makePhase4Extraction("needs_review");
    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [extraction.document],
      total: 1,
      offset: 0,
      limit: 30,
    });
    vi.spyOn(ocrService, "getExtraction").mockResolvedValue(extraction);
    vi.spyOn(ocrService, "getRawExtraction").mockResolvedValue({
      extraction_id: "ext-p4-1",
      document_id: "doc-p4-1",
      attempt_number: 1,
      ocr_provider: "paddleocr_http",
      ocr_model_version: "PP-OCRv4",
      processing_status: "completed",
      raw_extracted_text: "Tepung Terigu 5 kg",
      raw_regions: [],
      preprocessing_metadata: null,
      overall_ocr_confidence: null,
      processing_duration_ms: 40,
      error_code: null,
      error_message: null,
      created_at: "2026-12-09T07:50:00Z",
    });
    vi.spyOn(ocrService, "getProcessingHistory").mockResolvedValue({
      document_id: "doc-p4-1",
      extractions: [],
      revisions: [],
    });
    vi.spyOn(ocrService, "getFieldCorrections").mockResolvedValue({
      document_id: "doc-p4-1",
      corrections: [
        {
          id: "corr-1",
          store_id: "store-1",
          document_id: "doc-p4-1",
          extraction_id: "ext-p4-1",
          line_item_id: "li-p4-1",
          field_name: "unit_price",
          original_ocr_value: "12000.00",
          previous_value: "12000.00",
          corrected_value: "13500.00",
          validation_status: "user_corrected",
          failure_category: "numeric_recognition_error",
          ocr_confidence_at_edit: 0.62,
          reason: "Salah angka",
          training_consent_status: "not_approved",
          corrected_by: "u-owner-p4",
          created_at: "2026-12-09T07:55:00Z",
        },
      ],
    });
    const analyticsSpy = vi.spyOn(ocrService, "getQualitySummary").mockResolvedValue({
      store_id: "store-1",
      total_documents: 4,
      status_breakdown: { needs_review: 2, approved: 2 },
      approved_count: 2,
      rejected_count: 0,
      failed_count: 0,
      manual_entry_count: 1,
      manual_entry_rate: 0.25,
      total_field_corrections: 3,
      top_corrected_fields: [{ field_name: "unit_price", correction_count: 2 }],
      failure_taxonomy: [
        {
          category: "numeric_recognition_error",
          label: "Salah Baca Angka/Harga",
          count: 2,
        },
      ],
      average_review_seconds: 18.5,
      thresholds_calibrated: false,
      privacy_retraining_notice:
        "Koreksi tidak digunakan otomatis untuk melatih ulang model tanpa kurasi.",
    });
    const rejectSpy = vi.spyOn(ocrService, "rejectDocument").mockResolvedValue({
      ...extraction.document,
      processing_status: "rejected",
    });

    renderOcr();

    // Ensure quality analytics was NOT eagerly fetched on initial render
    expect(analyticsSpy).not.toHaveBeenCalled();

    // Switch to Evaluasi & Kualitas OCR tab -> triggers lazy fetch
    await user.click(await screen.findByRole("tab", { name: /Evaluasi & Kualitas OCR/i }));
    expect(await screen.findByText(/Ringkasan Evaluasi & Kualitas OCR Toko/i)).toBeInTheDocument();
    expect(analyticsSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Rasio Input Manual/i)).toBeInTheDocument();
    expect(screen.getByText(/25% \(1\)/i)).toBeInTheDocument();

    // Return to Scan tab -> open workspace & audit modal
    await user.click(screen.getByRole("tab", { name: /Scan & Verifikasi Nota/i }));
    await user.click(await screen.findByRole("button", { name: /Periksa Nota/i }));
    await user.click(await screen.findByRole("button", { name: /Teks Mentah & Riwayat/i }));

    expect(await screen.findByText(/Riwayat Koreksi Field \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText("13500.00")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Tutup$/i }));

    // Reject modal sends selected failure_category
    await user.click(screen.getByRole("button", { name: /^Tolak Nota$/i }));
    const rejectDialog = await screen.findByRole("dialog", { name: /Tolak Dokumen Nota/i });
    await user.selectOptions(
      within(rejectDialog).getByLabelText(/Kategori Kesalahan \(Opsional\)/i),
      "blurry_image",
    );
    const reasonBox = within(rejectDialog).getByLabelText(/Alasan Penolakan/i);
    await user.type(reasonBox, "Foto buram sekali");
    expect(reasonBox).toHaveValue("Foto buram sekali");
    const confirmRejectBtn = within(rejectDialog).getByRole("button", { name: /Tolak Dokumen/i });
    expect(confirmRejectBtn).toBeEnabled();
    await user.click(confirmRejectBtn);

    await waitFor(() => {
      expect(rejectSpy).toHaveBeenCalledWith("doc-p4-1", "Foto buram sekali", "blurry_image");
    });
  }, 15000);
});
