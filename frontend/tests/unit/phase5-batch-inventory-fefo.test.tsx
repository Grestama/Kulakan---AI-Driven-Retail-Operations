import * as React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { ToastProvider } from "@/components/feedback/ToastProvider";
import { InventoryFeature } from "@/features/inventory/InventoryFeature";
import { clearAccessToken, setAccessToken } from "@/lib/auth/session-store";
import { BACKEND_ROLE_PERMISSIONS } from "@/lib/permissions/rbac";
import {
  authService,
  dashboardService,
  inventoryService,
  productService,
  supplierService,
} from "@/services";
import type { AuthenticatedUser } from "@/types/auth";
import type { InventoryBatchItem } from "@/types/inventory";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/inventory",
  useSearchParams: () => new URLSearchParams(),
}));

function makeOwner(): AuthenticatedUser {
  return {
    id: "u-owner-p5",
    full_name: "Pemilik Toko P5",
    email: "owner5@kulakan.id",
    role: "store_owner",
    store_id: "store-1",
    is_active: true,
    permissions: [...BACKEND_ROLE_PERMISSIONS.store_owner],
  };
}

function makeBatch(overrides: Partial<InventoryBatchItem>): InventoryBatchItem {
  return {
    id: "b-1",
    store_id: "store-1",
    product_id: "prod-ayam",
    supplier_id: "sup-1",
    supplier_name: "PT Segar Jaya",
    consignment_receipt_id: null,
    consignment_receipt_item_id: null,
    purchase_id: "po-1",
    purchase_item_id: "pi-1",
    purchase_number: "PO-20261209-001",
    lot_sequence: 1,
    origin_classification: "verified_purchase",
    batch_code: "BTH-AYM-1",
    source_type: "store_owned",
    batch_reference: "PO-20261209-001-L1.1",
    product_name_snapshot: "Ayam Fillet",
    unit_snapshot: "kg",
    transaction_quantity: "10",
    transaction_unit: "kg",
    unit_conversion_factor: "1",
    unit_cost: "42000.00",
    received_at: "2026-12-08T08:00:00Z",
    initial_quantity: 10,
    remaining_quantity: 10,
    expiry_date: "2026-12-11",
    expiration_status: "known",
    requires_expiry_inspection: false,
    status: "active",
    expiry_state: "near_expiry",
    days_until_expiry: 2,
    fefo_priority_bucket: "near_expiry",
    fefo_priority_rank: 3,
    usage_recommendation: "Mendekati kedaluwarsa — prioritaskan pemakaian lebih dulu (FEFO).",
    is_allocatable: true,
    notes: null,
    created_by: "u-owner-p5",
    updated_by: null,
    created_at: "2026-12-08T08:00:00Z",
    updated_at: "2026-12-08T08:00:00Z",
    ...overrides,
  };
}

function renderInventory() {
  return render(
    <ToastProvider>
      <AuthProvider>
        <InventoryFeature />
      </AuthProvider>
    </ToastProvider>,
  );
}

describe("Phase 5 — Batch Inventory, FEFO & Audit Trail UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
    setAccessToken("tok-owner-p5", 900);
    vi.spyOn(authService, "getCurrentUser").mockResolvedValue(makeOwner());
    vi.spyOn(dashboardService, "getInventorySummary").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      as_of_date: "2026-12-09",
      generated_at: "2026-12-09T08:00:00Z",
      metrics: {
        active_products_count: 1,
        total_on_hand_units: 25,
        total_reserved_units: 0,
        total_available_sellable_units: 25,
        store_owned_available_units: 25,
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
      items: [
        {
          id: "prod-ayam",
          store_id: "store-1",
          name: "Ayam Fillet",
          normalized_name: "ayam fillet",
          category: "Protein",
          unit: "kg",
          sale_price: "48000.00",
          status: "active",
          shelf_life_days: 5,
          min_stock_threshold: 5,
          aliases: [],
          created_at: "2026-12-01T00:00:00Z",
          updated_at: "2026-12-01T00:00:00Z",
          created_by: null,
          updated_by: null,
        },
      ],
      total: 1,
      offset: 0,
      limit: 200,
    });
    vi.spyOn(supplierService, "listSuppliers").mockResolvedValue({
      items: [
        {
          id: "sup-1",
          store_id: "store-1",
          user_id: null,
          supplier_code: "SUP-1",
          name: "PT Segar Jaya",
          contact_person: null,
          phone: null,
          email: null,
          address: null,
          business_location: null,
          cooperation_status: "active",
          qr_code_id: null,
          qr_is_active: false,
          created_at: "2026-12-01T00:00:00Z",
          updated_at: "2026-12-01T00:00:00Z",
          created_by: null,
          updated_by: null,
        },
      ],
      total: 1,
      offset: 0,
      limit: 100,
    });
  });

  it("supports Ringkasan Per Bahan drill-down, new filters, 4-bucket expiry tab, settings & lazy reconciliation", async () => {
    const user = userEvent.setup();
    const b1 = makeBatch({ id: "b-1", batch_code: "BTH-AYM-1", initial_quantity: 10, remaining_quantity: 10 });
    const b2 = makeBatch({
      id: "b-2",
      batch_code: "BTH-AYM-2",
      purchase_number: "PO-20261209-002",
      initial_quantity: 15,
      remaining_quantity: 15,
      expiry_date: "2026-12-16",
      days_until_expiry: 7,
      fefo_priority_bucket: "safe",
      fefo_priority_rank: 4,
    });

    const listBatchesSpy = vi.spyOn(inventoryService, "listBatches").mockResolvedValue({
      items: [b1, b2],
      total: 2,
      offset: 0,
      limit: 15,
    });
    vi.spyOn(inventoryService, "listProductsSummary").mockResolvedValue({
      store_id: "store-1",
      as_of_date: "2026-12-09",
      threshold_days: 3,
      total: 1,
      offset: 0,
      limit: 20,
      items: [
        {
          product_id: "prod-ayam",
          product_name: "Ayam Fillet",
          base_unit: "kg",
          product_status: "active",
          category: "Protein",
          total_remaining_quantity: 25,
          allocatable_quantity: 25,
          expired_quantity: 0,
          pending_inspection_quantity: 0,
          quarantined_quantity: 0,
          legacy_unclassified_quantity: 0,
          active_batch_count: 2,
          total_batch_count: 2,
          earliest_expiry_date: "2026-12-11",
          earliest_expiry_bucket: "near_expiry",
          batches: [b1, b2],
        },
      ],
    });
    vi.spyOn(inventoryService, "getExpiryOverview").mockResolvedValue({
      store_id: "store-1",
      as_of_date: "2026-12-09",
      threshold_days: 3,
      expired: [],
      expires_today: [makeBatch({ id: "b-tdy", batch_code: "BTH-TDY", remaining_quantity: 2, expiry_date: "2026-12-09", fefo_priority_bucket: "expires_today" })],
      near_expiry: [b1],
      unknown_expiry: [
        makeBatch({
          id: "b-unk",
          batch_code: "BTH-UNK",
          remaining_quantity: 4,
          expiry_date: null,
          expiration_status: "unknown_needs_inspection",
          requires_expiry_inspection: true,
          status: "pending_inspection",
          fefo_priority_bucket: "unknown_expiry",
        }),
      ],
      counts: { expired: 0, expires_today: 1, near_expiry: 1, unknown_expiry: 1 },
    });
    vi.spyOn(inventoryService, "getSettings").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      expiry_warning_days: 3,
    });
    const updateSettingsSpy = vi.spyOn(inventoryService, "updateSettings").mockResolvedValue({
      store_id: "store-1",
      timezone: "Asia/Jakarta",
      expiry_warning_days: 5,
    });
    vi.spyOn(inventoryService, "listMovements").mockResolvedValue({
      items: [],
      total: 0,
      offset: 0,
      limit: 20,
    });
    const recSpy = vi.spyOn(inventoryService, "getReconciliation").mockResolvedValue({
      store_id: "store-1",
      checked_at: "2026-12-09T08:30:00Z",
      total_batches: 2,
      balanced_batches: 2,
      discrepancies: [],
      is_balanced: true,
      origin_counts: { verified_purchase: 2 },
      legacy_unclassified_batches_count: 0,
      legacy_unclassified_units: 0,
      unposted_confirmed_purchase_items_count: 0,
    });

    renderInventory();

    expect(await screen.findByText("BTH-AYM-1")).toBeInTheDocument();
    expect(screen.getByText("PO-20261209-001")).toBeInTheDocument();
    expect(recSpy).not.toHaveBeenCalled();

    // Filter by expiry_bucket
    await user.selectOptions(screen.getByLabelText(/Filter masa simpan/i), "near_expiry");
    await waitFor(() => {
      expect(listBatchesSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({ expiry_bucket: "near_expiry" }),
      );
    });

    // Switch to Ringkasan Per Bahan & expand Ayam -> 10 kg + 15 kg
    await user.click(screen.getByRole("tab", { name: /Ringkasan Per Bahan/i }));
    expect(await screen.findByText(/Total stok: 25 kg/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Lihat Rincian Batch \(2\)/i }));
    expect(await screen.findByText("PO-20261209-002")).toBeInTheDocument();

    // Switch to Mendekati & Lewat Tanggal -> all 4 buckets + settings save
    await user.click(screen.getByRole("tab", { name: /Mendekati & Lewat Tanggal/i }));
    expect(await screen.findByText(/Kedaluwarsa Hari Ini \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Belum Ada Data Kedaluwarsa \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText("BTH-TDY")).toBeInTheDocument();
    expect(screen.getByText("BTH-UNK")).toBeInTheDocument();

    const daysInput = screen.getByLabelText(/Batas Peringatan Mendekati Kedaluwarsa/i);
    await user.clear(daysInput);
    await user.type(daysInput, "5");
    await user.click(screen.getByRole("button", { name: /Simpan Batas Hari/i }));
    await waitFor(() => {
      expect(updateSettingsSpy).toHaveBeenCalledWith({ expiry_warning_days: 5 });
    });

    // Switch to Riwayat Mutasi & lazy-trigger Cek Konsistensi Ledger
    await user.click(screen.getByRole("tab", { name: /Riwayat Mutasi/i }));
    await user.click(await screen.findByRole("button", { name: /Cek Konsistensi Ledger/i }));
    expect(await screen.findByText(/Seluruh 2\/2 Batch Konsisten/i)).toBeInTheDocument();
    expect(recSpy).toHaveBeenCalledTimes(1);
  });

  it("enforces negative balance guard in adjustment modal and forwards unit in create batch", async () => {
    const user = userEvent.setup();
    const b1 = makeBatch({ id: "b-adj-1", remaining_quantity: 5, initial_quantity: 10 });
    vi.spyOn(inventoryService, "listBatches").mockResolvedValue({
      items: [b1],
      total: 1,
      offset: 0,
      limit: 15,
    });
    const createBatchSpy = vi
      .spyOn(inventoryService, "createStoreOwnedBatch")
      .mockResolvedValue(b1);

    renderInventory();

    await user.click(await screen.findByRole("button", { name: /Sesuaikan/i }));
    const adjDialog = await screen.findByRole("dialog", { name: /Penyesuaian Stok Beraudit/i });
    await user.selectOptions(within(adjDialog).getByLabelText(/Jenis Penyesuaian/i), "manual_out");
    const qtyInput = within(adjDialog).getByLabelText(/Perubahan Kuantitas/i);
    await user.clear(qtyInput);
    await user.type(qtyInput, "-10");
    await user.type(
      within(adjDialog).getByLabelText(/Alasan Penyesuaian/i),
      "Selisih fisik gudang",
    );

    expect(await within(adjDialog).findByText(/Saldo Negatif Ditolak/i)).toBeInTheDocument();
    expect(within(adjDialog).getByRole("button", { name: /Tinjau & Konfirmasi/i })).toBeDisabled();
    await user.click(within(adjDialog).getByRole("button", { name: /^Batal$/i }));

    // Open Catat Stok Manual & pass Satuan Transaksi + pack_size
    await user.click(screen.getByRole("button", { name: /Tambah Stok Manual/i }));
    const addDialog = await screen.findByRole("dialog", { name: /Catat Stok Milik Toko/i });
    await user.type(within(addDialog).getByLabelText(/Satuan Transaksi/i), "dus");
    await user.type(within(addDialog).getByLabelText(/Isi per Kemasan/i), "12");
    await user.selectOptions(
      within(addDialog).getByLabelText(/Status Tanggal Kedaluwarsa/i),
      "not_applicable",
    );
    await user.click(within(addDialog).getByRole("button", { name: /Simpan Batch/i }));

    await waitFor(() => {
      expect(createBatchSpy).toHaveBeenCalledWith(
        expect.objectContaining({ unit: "dus", pack_size: "12" }),
      );
    });
  });
});
