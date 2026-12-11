"use client";

import * as React from "react";
import { Calendar, Plus, RotateCcw, Trash2 } from "lucide-react";
import { productService } from "@/services";
import { ApiClientError } from "@/types/api";
import type { ExpirationStatus } from "@/types/inventory";
import type {
  OCRExtractionLineItem,
  OCRFailureCategory,
  ThreeAxisFieldAssessment,
  UpdateOCRLineItemInput,
} from "@/types/ocr";
import type { ProductItem } from "@/types/product";
import { Alert, Modal, useToast } from "@/components/feedback";
import { CurrencyDisplay } from "@/components/shared";
import { Badge, Button, Input, Select } from "@/components/ui";
import { FAILURE_CATEGORY_OPTIONS } from "@/features/ocr/ReviewQualitySummary";

export const STANDARD_CULINARY_UNITS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "pcs", label: "pcs" },
  { value: "kg", label: "kg" },
  { value: "g", label: "gram (g)" },
  { value: "liter", label: "liter" },
  { value: "ml", label: "ml" },
  { value: "bungkus", label: "bungkus" },
  { value: "dus", label: "dus / karton" },
  { value: "kotak", label: "kotak / box" },
  { value: "pack", label: "pack" },
  { value: "botol", label: "botol" },
  { value: "kaleng", label: "kaleng" },
  { value: "ikat", label: "ikat" },
  { value: "tray", label: "tray / rak" },
  { value: "karung", label: "karung" },
  { value: "porsi", label: "porsi" },
  { value: "buah", label: "buah" },
  { value: "sachet", label: "sachet" },
  { value: "lusin", label: "lusin" },
];

export interface EditablePurchaseLine {
  localKey: string;
  line_item_id: string | null;
  product_name: string;
  raw_product_name: string | null;
  raw_line_text: string | null;
  quantity: string;
  unit: string;
  unit_price: string;
  line_total: string;
  matched_product_id: string;
  catalog_product_unit: string | null;
  product_match_candidates: Array<{
    product_id: string;
    product_name: string;
    unit?: string;
  }>;
  expiration_status: ExpirationStatus;
  expiration_date: string;
  extracted_expiry_date: string | null;
  expiry_source: "none" | "ocr_explicit" | "manual";
  entry_source: "ocr" | "ocr_corrected" | "manual";
  failure_category: OCRFailureCategory | "";
  field_assessments: Record<string, ThreeAxisFieldAssessment>;
  is_deleted: boolean;
  dirty: boolean;
  arithmetic_consistent: boolean | null;
  validation_status: string;
  validation_note: string | null;
}

export function buildEditableLinesFromExtraction(
  lineItems: OCRExtractionLineItem[],
): EditablePurchaseLine[] {
  return lineItems.map((item) => {
    const expStatusRaw = item.expiration_status;
    const expirationStatus: ExpirationStatus =
      expStatusRaw === "known" ||
      expStatusRaw === "unknown_needs_inspection" ||
      expStatusRaw === "not_applicable"
        ? expStatusRaw
        : "unknown_needs_inspection";

    return {
      localKey: item.id,
      line_item_id: item.id,
      product_name: item.effective_product_name ?? item.raw_line_text ?? "",
      raw_product_name: item.extracted_product_name,
      raw_line_text: item.raw_line_text,
      quantity: item.effective_quantity != null ? String(item.effective_quantity) : "",
      unit: (item.effective_unit ?? item.extracted_unit ?? "pcs").toLowerCase(),
      unit_price: item.effective_unit_price ?? "",
      line_total: item.effective_line_total ?? "",
      matched_product_id: item.matched_product_id ?? "",
      catalog_product_unit: item.catalog_product_unit ?? null,
      product_match_candidates: item.product_match_candidates ?? [],
      expiration_status: expirationStatus,
      expiration_date: item.expiration_date ?? "",
      extracted_expiry_date: item.extracted_expiry_date ?? null,
      expiry_source: item.expiry_source ?? "none",
      entry_source: item.entry_source ?? "ocr",
      failure_category: "",
      field_assessments: item.field_assessments ?? {},
      is_deleted: item.is_deleted_by_user,
      dirty: false,
      arithmetic_consistent: item.arithmetic_consistent,
      validation_status: item.validation_status,
      validation_note: item.validation_note,
    };
  });
}

export function computeEditableItemsSum(lines: EditablePurchaseLine[]): number {
  let sum = 0;
  for (const row of lines) {
    if (row.is_deleted) continue;
    const totalNum = Number(row.line_total);
    if (Number.isFinite(totalNum) && totalNum >= 0) {
      sum += totalNum;
      continue;
    }
    const qtyNum = Number(row.quantity);
    const priceNum = Number(row.unit_price);
    if (
      Number.isFinite(qtyNum) &&
      qtyNum > 0 &&
      Number.isFinite(priceNum) &&
      priceNum >= 0
    ) {
      sum += qtyNum * priceNum;
    }
  }
  return Math.round(sum * 100) / 100;
}

export function validateEditablePurchaseLines(
  lines: EditablePurchaseLine[],
  requireAtLeastOne: boolean,
): string | null {
  const active = lines.filter((l) => !l.is_deleted);
  if (requireAtLeastOne && active.length === 0) {
    return "Minimal satu item pembelian aktif harus terisi.";
  }
  for (let i = 0; i < active.length; i += 1) {
    const row = active[i];
    const num = i + 1;
    if (!row.product_name.trim()) {
      return `Baris #${num}: nama barang wajib diisi.`;
    }
    const qty = Number(row.quantity);
    if (!row.quantity.trim() || !Number.isInteger(qty) || qty < 1) {
      return `Baris #${num} (${row.product_name}): jumlah harus bilangan bulat minimal 1.`;
    }
    if (!row.unit.trim()) {
      return `Baris #${num} (${row.product_name}): satuan barang wajib dipilih.`;
    }
    if (row.unit_price.trim()) {
      const price = Number(row.unit_price);
      if (!Number.isFinite(price) || price < 0) {
        return `Baris #${num} (${row.product_name}): harga satuan tidak boleh negatif.`;
      }
    }
    if (row.line_total.trim()) {
      const sub = Number(row.line_total);
      if (!Number.isFinite(sub) || sub < 0) {
        return `Baris #${num} (${row.product_name}): subtotal item tidak boleh negatif.`;
      }
    }
    if (row.expiration_status === "known" && !row.expiration_date.trim()) {
      return `Baris #${num} (${row.product_name}): isi tanggal kedaluwarsa karena status 'Ada Tanggal' dipilih.`;
    }
  }
  return null;
}

export function buildLineItemCorrectionsPayload(
  lines: EditablePurchaseLine[],
): UpdateOCRLineItemInput[] {
  const edits: UpdateOCRLineItemInput[] = [];
  for (const row of lines) {
    if (row.is_deleted && row.line_item_id === null) {
      continue;
    }
    if (!row.dirty && row.line_item_id !== null && !row.is_deleted) {
      continue;
    }
    if (row.is_deleted && row.line_item_id !== null) {
      edits.push({
        line_item_id: row.line_item_id,
        delete: true,
        note: "Dihapus pengguna saat pemeriksaan nota",
      });
      continue;
    }
    const qtyNum = Number(row.quantity);
    const hasValidQty = row.quantity.trim() !== "" && Number.isInteger(qtyNum) && qtyNum >= 1;
    const priceTrim = row.unit_price.trim();
    const totalTrim = row.line_total.trim();
    edits.push({
      line_item_id: row.line_item_id,
      product_name: row.product_name.trim(),
      quantity: hasValidQty ? qtyNum : undefined,
      unit: row.unit.trim() || "pcs",
      unit_price: priceTrim ? Number(priceTrim).toFixed(2) : undefined,
      line_total: totalTrim ? Number(totalTrim).toFixed(2) : undefined,
      matched_product_id: row.matched_product_id || undefined,
      clear_matched_product: row.line_item_id !== null && !row.matched_product_id,
      expiration_status: row.expiration_status,
      expiration_date:
        row.expiration_status === "known" && row.expiration_date
          ? row.expiration_date
          : null,
      ...(row.failure_category ? { failure_category: row.failure_category } : {}),
      note:
        row.line_item_id === null
          ? "Item ditambahkan manual oleh pengguna"
          : "Dikoreksi pengguna saat verifikasi nota",
    });
  }
  return edits;
}

export interface PurchaseLineItemsEditorProps {
  lines: EditablePurchaseLine[];
  onChange: React.Dispatch<React.SetStateAction<EditablePurchaseLine[]>>;
  products: ProductItem[];
  onProductCreated: (product: ProductItem) => void;
  editable: boolean;
  isPurchaseDocument: boolean;
  canCreateProduct: boolean;
  documentApproved?: boolean;
}

export function PurchaseLineItemsEditor({
  lines,
  onChange,
  products,
  onProductCreated,
  editable,
  isPurchaseDocument,
  canCreateProduct,
  documentApproved = false,
}: PurchaseLineItemsEditorProps) {
  const { pushToast } = useToast();
  const [filterMode, setFilterMode] = React.useState<"all" | "needs_review">("all");
  const [quickTargetKey, setQuickTargetKey] = React.useState<string | null>(null);
  const [quickName, setQuickName] = React.useState("");
  const [quickCategory, setQuickCategory] = React.useState("Bahan Baku");
  const [quickUnit, setQuickUnit] = React.useState("pcs");
  const [quickSalePrice, setQuickSalePrice] = React.useState("0");
  const [isCreatingProduct, setIsCreatingProduct] = React.useState(false);

  const activeLines = lines.filter((l) => !l.is_deleted);

  const isRowRequiringReview = (row: EditablePurchaseLine): boolean => {
    const qtyNum = Number(row.quantity);
    const priceNum = Number(row.unit_price);
    const subNum = Number(row.line_total);
    const liveMismatch =
      row.quantity.trim() !== "" &&
      row.unit_price.trim() !== "" &&
      row.line_total.trim() !== "" &&
      Number.isFinite(qtyNum) &&
      Number.isFinite(priceNum) &&
      Number.isFinite(subNum) &&
      Math.abs(qtyNum * priceNum - subNum) > 1;
    const hasAssessmentNeed = Object.values(row.field_assessments).some(
      (a) => a.review.requires_review,
    );
    return (
      liveMismatch ||
      hasAssessmentNeed ||
      row.validation_status === "low_confidence" ||
      row.validation_status === "unreadable" ||
      row.validation_status === "ambiguous" ||
      row.validation_status === "missing" ||
      (isPurchaseDocument && !row.matched_product_id)
    );
  };

  const reviewQueueCount = activeLines.filter(isRowRequiringReview).length;
  const visibleLines =
    filterMode === "needs_review" ? activeLines.filter(isRowRequiringReview) : activeLines;

  const updateRow = (
    localKey: string,
    updater: (prev: EditablePurchaseLine) => EditablePurchaseLine,
  ) => {
    onChange((prevList) =>
      prevList.map((row) => (row.localKey === localKey ? updater(row) : row)),
    );
  };

  const handleAddManualLine = () => {
    const newRow: EditablePurchaseLine = {
      localKey: `manual-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      line_item_id: null,
      product_name: "",
      raw_product_name: null,
      raw_line_text: null,
      quantity: "1",
      unit: "pcs",
      unit_price: "",
      line_total: "",
      matched_product_id: "",
      catalog_product_unit: null,
      product_match_candidates: [],
      expiration_status: "unknown_needs_inspection",
      expiration_date: "",
      extracted_expiry_date: null,
      expiry_source: "none",
      entry_source: "manual",
      failure_category: "",
      field_assessments: {},
      is_deleted: false,
      dirty: true,
      arithmetic_consistent: null,
      validation_status: "user_corrected",
      validation_note: null,
    };
    onChange((prev) => [...prev, newRow]);
  };

  const openQuickCreateModal = (row: EditablePurchaseLine) => {
    setQuickTargetKey(row.localKey);
    setQuickName(row.product_name.trim());
    setQuickCategory("Bahan Baku");
    setQuickUnit(row.unit || "pcs");
    setQuickSalePrice("0");
  };

  const handleQuickCreateSubmit = async () => {
    if (!quickTargetKey || !quickName.trim()) return;
    setIsCreatingProduct(true);
    try {
      const created = await productService.createProduct({
        name: quickName.trim(),
        category: quickCategory.trim() || "Bahan Baku",
        unit: quickUnit.trim() || "pcs",
        sale_price: Number(quickSalePrice || "0").toFixed(2),
      });
      onProductCreated(created);
      updateRow(quickTargetKey, (prev) => ({
        ...prev,
        matched_product_id: created.id,
        unit: prev.unit || created.unit,
        dirty: true,
        entry_source: prev.entry_source === "ocr" ? "ocr_corrected" : prev.entry_source,
      }));
      pushToast({
        tone: "success",
        title: "Bahan/produk ditambahkan ke katalog",
        message: `${created.name} (${created.unit}) siap dihubungkan ke item nota.`,
      });
      setQuickTargetKey(null);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuat item katalog",
        message: apiErr?.userMessage ?? "Periksa nama item atau pastikan tidak duplikat.",
      });
    } finally {
      setIsCreatingProduct(false);
    }
  };

  const unitOptions = (currentUnit: string) => {
    const clean = currentUnit.trim().toLowerCase();
    const exists = STANDARD_CULINARY_UNITS.some((u) => u.value === clean);
    if (!clean || exists) return [...STANDARD_CULINARY_UNITS];
    return [{ value: clean, label: clean }, ...STANDARD_CULINARY_UNITS];
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
            Rincian Item Pembelian ({activeLines.length})
          </p>
          <p className="text-[11px] text-text-secondary">
            Perbedaan label memisahkan hasil OCR mentah, item dikoreksi, dan input manual.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl border border-border bg-surface-subtle p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setFilterMode("all")}
              className={`rounded-lg px-2.5 py-1 font-medium transition ${
                filterMode === "all"
                  ? "bg-surface text-text-primary shadow-sm"
                  : "text-text-muted hover:text-text-primary"
              }`}
            >
              Semua Item ({activeLines.length})
            </button>
            <button
              type="button"
              onClick={() => setFilterMode("needs_review")}
              className={`rounded-lg px-2.5 py-1 font-medium transition ${
                filterMode === "needs_review"
                  ? "bg-surface text-warning shadow-sm"
                  : "text-text-muted hover:text-text-primary"
              }`}
            >
              Perlu Diperiksa ({reviewQueueCount})
            </button>
          </div>
          {editable ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleAddManualLine}
              leftIcon={<Plus className="h-3.5 w-3.5" />}
            >
              Tambah Item Manual
            </Button>
          ) : null}
        </div>
      </div>

      {isPurchaseDocument &&
      activeLines.some((row) => !row.matched_product_id) &&
      editable ? (
        <Alert
          tone="info"
          message="Item berstatus 'Perlu Pemetaan' belum terhubung ke katalog. Anda tetap dapat menyimpan transaksi pembelian, lalu menghubungkan atau membuat bahan baru sebelum masuk ke stok batch."
        />
      ) : null}

      {visibleLines.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border bg-surface-subtle/60 p-4 text-center text-xs text-text-muted">
          {filterMode === "needs_review" && activeLines.length > 0
            ? "Seluruh baris item lolos pemeriksaan."
            : 'Belum ada baris item terbaca. Klik "Tambah Item Manual" untuk mencatat isi nota.'}
        </div>
      ) : (
        <ul className="flex flex-col gap-3">
          {visibleLines.map((row, idx) => {
            const qtyNum = Number(row.quantity);
            const priceNum = Number(row.unit_price);
            const subNum = Number(row.line_total);
            const liveMismatch =
              row.quantity.trim() !== "" &&
              row.unit_price.trim() !== "" &&
              row.line_total.trim() !== "" &&
              Number.isFinite(qtyNum) &&
              Number.isFinite(priceNum) &&
              Number.isFinite(subNum) &&
              Math.abs(qtyNum * priceNum - subNum) > 1;

            const isManual = row.entry_source === "manual" || row.line_item_id === null;
            const isCorrected = !isManual && (row.entry_source === "ocr_corrected" || row.dirty);
            const assessments = Object.values(row.field_assessments);
            const hasLowConfAssessment =
              row.validation_status === "low_confidence" ||
              assessments.some((a) => a.review.confidence_level === "low");
            const hasMissingAssessment =
              row.validation_status === "missing" ||
              assessments.some((a) => a.review.confidence_level === "missing");
            const hasUnreviewedAssessment = assessments.some(
              (a) =>
                a.review.hitl_status === "unreviewed" || a.review.hitl_status === "needs_review",
            );

            const matchedCatalogProduct = row.matched_product_id
              ? products.find((p) => p.id === row.matched_product_id)
              : undefined;
            const catalogUnit = matchedCatalogProduct?.unit ?? row.catalog_product_unit;
            const hasCatalogUnitMismatch =
              Boolean(catalogUnit) &&
              Boolean(row.unit.trim()) &&
              catalogUnit!.trim().toLowerCase() !== row.unit.trim().toLowerCase();

            return (
              <li
                key={row.localKey}
                className={`rounded-2xl border p-3.5 text-sm ${
                  liveMismatch ||
                  hasLowConfAssessment ||
                  row.validation_status === "ambiguous" ||
                  row.validation_status === "unreadable"
                    ? "border-warning-border bg-warning-soft/35"
                    : "border-border bg-surface"
                }`}
              >
                <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs font-bold text-text-muted">#{idx + 1}</span>
                    {isManual ? (
                      <Badge tone="neutral">Input Manual</Badge>
                    ) : isCorrected ? (
                      <Badge tone="warning">Dikoreksi</Badge>
                    ) : (
                      <Badge tone="info">Hasil OCR</Badge>
                    )}
                    {documentApproved ? (
                      <Badge tone="success">Disetujui</Badge>
                    ) : hasLowConfAssessment ? (
                      <Badge tone="danger">Confidence Rendah</Badge>
                    ) : hasMissingAssessment ? (
                      <Badge tone="warning">Tidak Ditemukan</Badge>
                    ) : hasUnreviewedAssessment ? (
                      <Badge tone="neutral">Belum Diperiksa</Badge>
                    ) : null}
                    {isPurchaseDocument && !row.matched_product_id ? (
                      <Badge tone="warning">Perlu Pemetaan</Badge>
                    ) : row.matched_product_id ? (
                      <Badge tone="success">Terhubung Katalog</Badge>
                    ) : null}
                    {liveMismatch ? <Badge tone="warning">Selisih Hitungan</Badge> : null}
                  </div>
                  {editable ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="text-danger hover:bg-danger-soft"
                      aria-label={`Hapus item ${row.product_name || `#${idx + 1}`}`}
                      onClick={() =>
                        updateRow(row.localKey, (prev) => ({
                          ...prev,
                          is_deleted: true,
                          dirty: true,
                        }))
                      }
                      leftIcon={<Trash2 className="h-3.5 w-3.5" />}
                    >
                      Hapus
                    </Button>
                  ) : null}
                </div>

                {row.raw_line_text ? (
                  <p className="mb-2 rounded-lg bg-surface-subtle px-2.5 py-1 font-mono text-[11px] text-text-muted">
                    Teks nota mentah: {row.raw_line_text}
                  </p>
                ) : null}

                {row.validation_note && !row.dirty ? (
                  <p className="mb-2 text-xs text-warning">{row.validation_note}</p>
                ) : null}

                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-12">
                  <div className="sm:col-span-5">
                    <Input
                      label="Nama Barang"
                      disabled={!editable}
                      value={row.product_name}
                      onChange={(e) => {
                        const val = e.target.value;
                        updateRow(row.localKey, (prev) => ({
                          ...prev,
                          product_name: val,
                          dirty: true,
                          entry_source:
                            prev.entry_source === "manual" ? "manual" : "ocr_corrected",
                        }));
                      }}
                      helperText={
                        row.raw_product_name && row.raw_product_name !== row.product_name
                          ? `OCR awal: ${row.raw_product_name}`
                          : undefined
                      }
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <Input
                      label="Jumlah"
                      type="number"
                      min={1}
                      disabled={!editable}
                      value={row.quantity}
                      onChange={(e) => {
                        const nextQty = e.target.value;
                        updateRow(row.localKey, (prev) => {
                          const q = Number(nextQty);
                          const p = Number(prev.unit_price);
                          const nextTotal =
                            nextQty.trim() !== "" &&
                            prev.unit_price.trim() !== "" &&
                            Number.isFinite(q) &&
                            Number.isFinite(p) &&
                            q >= 1 &&
                            p >= 0
                              ? (q * p).toFixed(2)
                              : prev.line_total;
                          return {
                            ...prev,
                            quantity: nextQty,
                            line_total: nextTotal,
                            dirty: true,
                            entry_source:
                              prev.entry_source === "manual" ? "manual" : "ocr_corrected",
                          };
                        });
                      }}
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <Select
                      label="Satuan"
                      disabled={!editable}
                      value={row.unit}
                      onChange={(e) => {
                        const nextUnit = e.target.value;
                        updateRow(row.localKey, (prev) => ({
                          ...prev,
                          unit: nextUnit,
                          dirty: true,
                          entry_source:
                            prev.entry_source === "manual" ? "manual" : "ocr_corrected",
                        }));
                      }}
                      options={unitOptions(row.unit)}
                    />
                  </div>
                  <div className="sm:col-span-3">
                    <Input
                      label="Harga Satuan (Rp)"
                      type="number"
                      min={0}
                      disabled={!editable}
                      value={row.unit_price}
                      onChange={(e) => {
                        const nextPrice = e.target.value;
                        updateRow(row.localKey, (prev) => {
                          const q = Number(prev.quantity);
                          const p = Number(nextPrice);
                          const nextTotal =
                            prev.quantity.trim() !== "" &&
                            nextPrice.trim() !== "" &&
                            Number.isFinite(q) &&
                            Number.isFinite(p) &&
                            q >= 1 &&
                            p >= 0
                              ? (q * p).toFixed(2)
                              : prev.line_total;
                          return {
                            ...prev,
                            unit_price: nextPrice,
                            line_total: nextTotal,
                            dirty: true,
                            entry_source:
                              prev.entry_source === "manual" ? "manual" : "ocr_corrected",
                          };
                        });
                      }}
                    />
                  </div>
                </div>

                <div className="mt-2.5 grid grid-cols-1 gap-2.5 sm:grid-cols-12 sm:items-end">
                  <div className="sm:col-span-3">
                    <Input
                      label="Subtotal Item (Rp)"
                      type="number"
                      min={0}
                      disabled={!editable}
                      value={row.line_total}
                      onChange={(e) => {
                        const val = e.target.value;
                        updateRow(row.localKey, (prev) => ({
                          ...prev,
                          line_total: val,
                          dirty: true,
                          entry_source:
                            prev.entry_source === "manual" ? "manual" : "ocr_corrected",
                        }));
                      }}
                    />
                  </div>

                  <div className="sm:col-span-5">
                    <Select
                      label="Pemetaan Katalog Bahan / Produk"
                      disabled={!editable}
                      value={row.matched_product_id}
                      onChange={(e) => {
                        const nextProdId = e.target.value;
                        updateRow(row.localKey, (prev) => ({
                          ...prev,
                          matched_product_id: nextProdId,
                          dirty: true,
                          entry_source:
                            prev.entry_source === "manual" ? "manual" : "ocr_corrected",
                        }));
                      }}
                      options={[
                        { value: "", label: "Belum dipetakan (simpan sebagai item pembelian)" },
                        ...row.product_match_candidates
                          .filter((c) => !products.some((p) => p.id === c.product_id))
                          .map((c) => ({
                            value: c.product_id,
                            label: `${c.product_name} (Kandidat OCR)`,
                          })),
                        ...products.map((p) => ({
                          value: p.id,
                          label: `${p.name} (${p.unit})`,
                        })),
                      ]}
                    />
                  </div>

                  {editable && canCreateProduct ? (
                    <div className="sm:col-span-4">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="w-full"
                        onClick={() => openQuickCreateModal(row)}
                        leftIcon={<Plus className="h-3.5 w-3.5" />}
                      >
                        Buat Bahan Baru
                      </Button>
                    </div>
                  ) : null}
                </div>

                {hasCatalogUnitMismatch ? (
                  <p className="mt-2 rounded-lg border border-warning-border bg-warning-soft/50 px-2.5 py-1.5 text-xs text-warning">
                    Satuan nota ({row.unit}) berbeda dari satuan katalog ({catalogUnit}); pastikan
                    konversi atau satuan batch sudah tepat.
                  </p>
                ) : null}

                {editable ? (
                  <div className="mt-2.5">
                    <Select
                      label="Kategori Kesalahan OCR (Opsional)"
                      value={row.failure_category}
                      onChange={(e) => {
                        const cat = e.target.value as OCRFailureCategory | "";
                        updateRow(row.localKey, (prev) => ({
                          ...prev,
                          failure_category: cat,
                          dirty: true,
                        }));
                      }}
                      options={[...FAILURE_CATEGORY_OPTIONS]}
                    />
                  </div>
                ) : null}

                {/* Expiry Section (Strictly separated from Transaction Date!) */}
                <div className="mt-3 rounded-xl border border-border-subtle bg-surface-subtle/60 p-2.5">
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <span className="inline-flex items-center gap-1 font-semibold text-text-secondary">
                      <Calendar className="h-3.5 w-3.5 text-primary" />
                      Tanggal Kedaluwarsa Barang (Terpisah dari Tanggal Nota)
                    </span>
                    <Badge tone={row.expiry_source === "manual" ? "info" : "neutral"}>
                      {row.expiry_source === "manual"
                        ? "Sumber: Diisi manual"
                        : row.extracted_expiry_date
                          ? `Terbaca label ED: ${row.extracted_expiry_date}`
                          : "Tidak tercantum pada nota"}
                    </Badge>
                  </div>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-12 sm:items-end">
                    <div className="sm:col-span-6">
                      <Select
                        label="Status Kedaluwarsa"
                        disabled={!editable}
                        value={row.expiration_status}
                        onChange={(e) => {
                          const nextStatus = e.target.value as ExpirationStatus;
                          updateRow(row.localKey, (prev) => ({
                            ...prev,
                            expiration_status: nextStatus,
                            expiration_date:
                              nextStatus === "known" ? prev.expiration_date : "",
                            expiry_source: nextStatus === "known" ? "manual" : "none",
                            dirty: true,
                          }));
                        }}
                        options={[
                          {
                            value: "unknown_needs_inspection",
                            label: "Belum diketahui (perlu cek fisik)",
                          },
                          { value: "known", label: "Ada tanggal kedaluwarsa" },
                          { value: "not_applicable", label: "Tidak berlaku / tahan lama" },
                        ]}
                      />
                    </div>
                    {row.expiration_status === "known" ? (
                      <div className="sm:col-span-6">
                        <Input
                          label="Tanggal Kedaluwarsa"
                          type="date"
                          disabled={!editable}
                          value={row.expiration_date}
                          onChange={(e) => {
                            const val = e.target.value;
                            updateRow(row.localKey, (prev) => ({
                              ...prev,
                              expiration_date: val,
                              expiry_source: "manual",
                              dirty: true,
                            }));
                          }}
                        />
                      </div>
                    ) : row.extracted_expiry_date && editable ? (
                      <div className="sm:col-span-6">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            updateRow(row.localKey, (prev) => ({
                              ...prev,
                              expiration_status: "known",
                              expiration_date: prev.extracted_expiry_date ?? "",
                              expiry_source: "ocr_explicit",
                              dirty: true,
                            }))
                          }
                        >
                          Pakai ED Terbaca ({row.extracted_expiry_date})
                        </Button>
                      </div>
                    ) : null}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {lines.some((l) => l.is_deleted && l.line_item_id !== null) && editable ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface-subtle px-3 py-2 text-xs text-text-secondary">
          <span>
            {lines.filter((l) => l.is_deleted && l.line_item_id !== null).length} item ditandai
            hapus (tersimpan setelah klik Simpan Koreksi).
          </span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() =>
              onChange((prev) =>
                prev.map((row) =>
                  row.is_deleted ? { ...row, is_deleted: false, dirty: true } : row,
                ),
              )
            }
            leftIcon={<RotateCcw className="h-3.5 w-3.5" />}
          >
            Batalkan Hapus
          </Button>
        </div>
      ) : null}

      <div className="flex items-center justify-between rounded-xl bg-surface-subtle px-3.5 py-2 text-xs">
        <span className="font-medium text-text-secondary">Jumlah Subtotal Baris Aktif</span>
        <span className="font-bold text-text-primary">
          <CurrencyDisplay amount={computeEditableItemsSum(lines)} />
        </span>
      </div>

      {/* Inline Quick-Create Catalog Product/Ingredient Modal */}
      <Modal
        open={quickTargetKey !== null}
        onClose={() => setQuickTargetKey(null)}
        title="Tambah Bahan / Produk Baru ke Katalog"
        description="Item baru langsung terhubung ke baris nota ini tanpa keluar dari halaman pemeriksaan."
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setQuickTargetKey(null)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isCreatingProduct}
              disabled={!quickName.trim()}
              onClick={() => void handleQuickCreateSubmit()}
            >
              Simpan &amp; Hubungkan
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <Input
            label="Nama Bahan / Produk"
            required
            value={quickName}
            onChange={(e) => setQuickName(e.target.value)}
            placeholder="Contoh: Tepung Terigu Protein Sedang"
          />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Input
              label="Kategori"
              value={quickCategory}
              onChange={(e) => setQuickCategory(e.target.value)}
            />
            <Select
              label="Satuan Dasar"
              value={quickUnit}
              onChange={(e) => setQuickUnit(e.target.value)}
              options={unitOptions(quickUnit)}
            />
          </div>
          <Input
            label="Harga Jual Referensi (Rp, isi 0 jika bahan baku dapur)"
            type="number"
            min={0}
            value={quickSalePrice}
            onChange={(e) => setQuickSalePrice(e.target.value)}
          />
        </div>
      </Modal>
    </div>
  );
}
