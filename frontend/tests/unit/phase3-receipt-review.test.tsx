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
import type { OCRDocumentItem, OCRStructuredExtractionResponse } from "@/types/ocr";
import type { PurchaseRecord } from "@/types/purchase";
import type { SystemCapabilitiesResponse } from "@/types/system";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/ocr",
  useSearchParams: () => new URLSearchParams(),
}));

function makeOwner(): AuthenticatedUser {
  return {
    id: "u-owner-p3",
    full_name: "Pemilik Toko Kue",
    email: "owner@kulakan.id",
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
      detail: "Mesin OCR otomatis sedang dinonaktifkan.",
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
      label: "Mode Demo (Opsional)",
      detail: "Demo",
      is_optional: true,
      mode: "demo",
      demo_mode_enabled: true,
      cloud_api_configured: false,
    },
    qris_payment: {
      status: "not_configured",
      label: "Belum Dikonfigurasi (Opsional)",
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
    storage: {
      provider: "local",
      private_access_enforced: true,
    },
  };
}

function makeDoc(overrides: Partial<OCRDocumentItem> = {}): OCRDocumentItem {
  return {
    id: "doc-p3-1",
    store_id: "store-1",
    uploaded_by: "u-owner-p3",
    document_type: "purchase_receipt",
    document_type_confirmed: false,
    original_filename: "nota_pasar_pagi.png",
    storage_provider: "local",
    mime_type: "image/png",
    file_size_bytes: 12000,
    sha256_checksum: "abc123",
    image_width: 800,
    image_height: 1000,
    image_quality_status: "acceptable",
    image_quality_report: null,
    processing_status: "needs_review",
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
    raw_file_endpoint: "/api/v1/ocr/documents/doc-p3-1/file",
    created_at: "2026-12-09T07:00:00Z",
    updated_at: "2026-12-09T07:00:00Z",
    ...overrides,
  };
}

function makeExtraction(doc: OCRDocumentItem): OCRStructuredExtractionResponse {
  return {
    document: doc,
    extraction_id: "ext-1",
    attempt_number: 1,
    ocr_provider: "paddleocr_http",
    processing_status: "completed",
    overall_ocr_confidence: 0.91,
    extracted_document_number: "INV-2026-09",
    extracted_transaction_date: "2026-12-08",
    extracted_supplier_name: "CV Sumber Makmur",
    matched_supplier_id: null,
    supplier_match_status: "not_found",
    extracted_grand_total: "260000.00",
    extracted_discount_amount: "0.00",
    extracted_tax_amount: "0.00",
    extracted_additional_fee: "0.00",
    extracted_store_info: null,
    extracted_notes: null,
    effective_document_number: "INV-2026-09",
    effective_transaction_date: "2026-12-08",
    effective_supplier_name: "CV Sumber Makmur",
    effective_grand_total: "260000.00",
    effective_discount_amount: "0.00",
    effective_tax_amount: "0.00",
    effective_additional_fee: "0.00",
    effective_store_info: null,
    effective_notes: null,
    computed_active_items_sum: "260000.00",
    expected_net_total: "260000.00",
    arithmetic_valid: true,
    arithmetic_warnings: [],
    fields: [],
    line_items: [
      {
        id: "li-1",
        line_number: 1,
        raw_line_text: "Tepung Terigu 10 kg 12.000 120.000",
        extracted_product_name: "Tepung Terigu",
        extracted_quantity: 10,
        extracted_unit: "kg",
        extracted_unit_price: "12000.00",
        extracted_line_total: "120000.00",
        corrected_product_name: null,
        corrected_quantity: null,
        corrected_unit: null,
        corrected_unit_price: null,
        corrected_line_total: null,
        effective_product_name: "Tepung Terigu",
        effective_quantity: 10,
        effective_unit: "kg",
        effective_unit_price: "12000.00",
        effective_line_total: "120000.00",
        extracted_expiry_date: null,
        expiry_source: "none",
        entry_source: "ocr",
        expiration_status: "unknown_needs_inspection",
        expiration_date: null,
        matched_product_id: null,
        product_match_status: "not_found",
        product_match_candidates: [],
        ocr_confidence: 0.92,
        arithmetic_consistent: true,
        validation_status: "valid",
        validation_note: null,
        is_deleted_by_user: false,
      },
      {
        id: "li-2",
        line_number: 2,
        raw_line_text: "Gula Pasir 10 kg 14.000 140.000",
        extracted_product_name: "Gula Pasir",
        extracted_quantity: 10,
        extracted_unit: "kg",
        extracted_unit_price: "14000.00",
        extracted_line_total: "140000.00",
        corrected_product_name: null,
        corrected_quantity: null,
        corrected_unit: null,
        corrected_unit_price: null,
        corrected_line_total: null,
        effective_product_name: "Gula Pasir",
        effective_quantity: 10,
        effective_unit: "kg",
        effective_unit_price: "14000.00",
        effective_line_total: "140000.00",
        extracted_expiry_date: null,
        expiry_source: "none",
        entry_source: "ocr",
        expiration_status: "unknown_needs_inspection",
        expiration_date: null,
        matched_product_id: null,
        product_match_status: "not_found",
        product_match_candidates: [],
        ocr_confidence: 0.9,
        arithmetic_consistent: true,
        validation_status: "valid",
        validation_note: null,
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

describe("Phase 3 — Smart Receipt Review, Correction & Manual Fallback UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
    setAccessToken("tok-owner-phase3", 900);

    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn(() => "blob:http://localhost/receipt-preview"),
      revokeObjectURL: vi.fn(),
    });

    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeOwner());
    vi.spyOn(systemService, "getCapabilities").mockResolvedValue(makeCapabilities());
    vi.spyOn(productService, "listProducts").mockResolvedValue({
      items: [],
      total: 0,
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

  it("supports file selection, preview rendering, replace mode label, and removal", async () => {
    const user = userEvent.setup();
    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 30,
    });

    renderOcr();
    await screen.findByText(/Unggah atau Foto Nota Fisik/i);

    const fileInput = document.querySelector(
      'input[type="file"]:not([capture])',
    ) as HTMLInputElement;
    expect(fileInput).not.toBeNull();

    const file = new File(["fake-png"], "nota_toko.png", { type: "image/png" });
    await user.upload(fileInput, file);

    expect(await screen.findByAltText("Pratinjau foto nota")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Ganti Foto/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Hapus Foto/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Unggah & Isi Manual/i })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Hapus Foto/i }));
    await waitFor(() => {
      expect(screen.queryByAltText("Pratinjau foto nota")).not.toBeInTheDocument();
    });
  });

  it(
    "edits OCR line items, separates expiry from transaction_date, deletes, adds manual row, and sends exact PATCH keys",
    async () => {
      const user = userEvent.setup();
    const doc = makeDoc();
    const extraction = makeExtraction(doc);

    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [doc],
      total: 1,
      offset: 0,
      limit: 30,
    });
    vi.spyOn(ocrService, "getExtraction").mockResolvedValue(extraction);
    const updateSpy = vi.spyOn(ocrService, "updateFields").mockResolvedValue(extraction);

    renderOcr();

    await user.click(await screen.findByRole("button", { name: /Periksa Nota/i }));
    await screen.findByText(/Periksa Nota — nota_pasar_pagi.png/i);

    // Transaction date header is populated while item expiry stays unknown and blank (never copied)
    const txDateInput = screen.getByLabelText(
      /Tanggal Transaksi \(Bukan Tanggal Kedaluwarsa\)/i,
    ) as HTMLInputElement;
    expect(txDateInput.value).toBe("2026-12-08");
    expect(screen.queryByLabelText("Tanggal Kedaluwarsa")).not.toBeInTheDocument();

    // Verify source badges initially show "Hasil OCR"
    expect(screen.getAllByText("Hasil OCR")).toHaveLength(2);

    // Edit line item 1 unit & set explicit expiry
    const unitSelects = screen.getAllByLabelText("Satuan") as HTMLSelectElement[];
    await user.selectOptions(unitSelects[0], "dus");
    expect(await screen.findByText("Dikoreksi")).toBeInTheDocument();

    const expirySelects = screen.getAllByLabelText("Status Kedaluwarsa") as HTMLSelectElement[];
    await user.selectOptions(expirySelects[0], "known");
      const expiryDateInput = (await screen.findByLabelText("Tanggal Kedaluwarsa")) as HTMLInputElement;
      await user.clear(expiryDateInput);
      await user.type(expiryDateInput, "2027-02-14");

      // Delete line item 2
      await user.click(screen.getByRole("button", { name: /Hapus item Gula Pasir/i }));

      // Add manual line item
      await user.click(screen.getByRole("button", { name: /Tambah Item Manual/i }));
      expect(await screen.findByText("Input Manual")).toBeInTheDocument();

      const nameInputs = screen.getAllByLabelText("Nama Barang") as HTMLInputElement[];
      const qtyInputs = screen.getAllByLabelText("Jumlah") as HTMLInputElement[];
      await user.type(nameInputs[nameInputs.length - 1], "Mentega Blue Band");
      await user.clear(qtyInputs[qtyInputs.length - 1]);
      await user.type(qtyInputs[qtyInputs.length - 1], "3");

      await user.click(screen.getByRole("button", { name: /Simpan Koreksi/i }));

      await waitFor(() => {
        expect(updateSpy).toHaveBeenCalledTimes(1);
      });

      const [, payload] = updateSpy.mock.calls[0];
      expect(payload.line_items).toBeDefined();
      const sentItems = payload.line_items ?? [];

      const editedItem = sentItems.find((i) => i.line_item_id === "li-1");
      expect(editedItem).toMatchObject({
        line_item_id: "li-1",
        unit: "dus",
        expiration_status: "known",
        expiration_date: "2027-02-14",
      });

      const deletedItem = sentItems.find((i) => i.line_item_id === "li-2");
      expect(deletedItem).toMatchObject({
        line_item_id: "li-2",
        delete: true,
      });
      expect("is_deleted" in (deletedItem ?? {})).toBe(false);

      const addedItem = sentItems.find((i) => i.line_item_id === null);
      expect(addedItem).toMatchObject({
        line_item_id: null,
        product_name: "Mentega Blue Band",
        quantity: 3,
      });
    },
    15000,
  );

  it("supports failed/uploaded manual-draft fallback and standalone ManualPurchaseModal submission", async () => {
    const user = userEvent.setup();
    const failedDoc = makeDoc({
      id: "doc-failed-1",
      original_filename: "nota_gelap.png",
      processing_status: "failed",
      active_extraction_id: null,
    });
    const manualDraftResp = makeExtraction({
      ...failedDoc,
      processing_status: "needs_review",
    });
    manualDraftResp.ocr_provider = "manual_entry";
    manualDraftResp.line_items = [];

    const createdPurchase: PurchaseRecord = {
      id: "po-1",
      store_id: "store-1",
      ocr_document_id: null,
      ocr_extraction_id: null,
      supplier_id: null,
      purchase_number: "PO-MAN-001",
      supplier_name_snapshot: "Toko Jaya",
      invoice_number: "MAN-1",
      transaction_date: "2026-12-09",
      subtotal_amount: "50000.00",
      discount_amount: "0.00",
      tax_amount: "0.00",
      additional_fee_amount: "0.00",
      total_amount: "50000.00",
      currency: "IDR",
      status: "confirmed",
      source_type: "manual",
      inventory_posting_status: "not_posted",
      notes: null,
      confirmed_by: "u-owner-p3",
      confirmed_at: "2026-12-09T07:05:00Z",
      cancelled_by: null,
      cancelled_at: null,
      cancel_reason: null,
      created_at: "2026-12-09T07:05:00Z",
      updated_at: "2026-12-09T07:05:00Z",
      items: [],
    };

    vi.spyOn(ocrService, "listDocuments").mockResolvedValue({
      items: [failedDoc],
      total: 1,
      offset: 0,
      limit: 30,
    });
    const manualDraftSpy = vi
      .spyOn(ocrService, "createManualDraft")
      .mockResolvedValue(manualDraftResp);
    const createPurchaseSpy = vi
      .spyOn(purchaseService, "createPurchase")
      .mockResolvedValue(createdPurchase);

    renderOcr();

    // 1. Trigger side-by-side manual draft on failed OCR document
    await user.click(await screen.findByRole("button", { name: /^Isi Manual$/i }));
    await waitFor(() => {
      expect(manualDraftSpy).toHaveBeenCalledWith("doc-failed-1");
    });

    // 2. Open standalone ManualPurchaseModal and submit
    await user.click(screen.getByRole("button", { name: /^Pembelian Manual$/i }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Nama Barang"), "Minyak Goreng 2L");
    await user.click(within(dialog).getByRole("button", { name: /Simpan Pembelian/i }));

    await waitFor(() => {
      expect(createPurchaseSpy).toHaveBeenCalledTimes(1);
    });
    expect(createPurchaseSpy.mock.calls[0][0].items[0]).toMatchObject({
      product_name: "Minyak Goreng 2L",
      quantity: 1,
      unit: "pcs",
    });
  });
});
