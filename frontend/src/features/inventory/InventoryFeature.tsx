"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  CalendarCheck,
  ChevronDown,
  ChevronUp,
  Eye,
  History,
  Layers,
  MoreHorizontal,
  Plus,
  RefreshCw,
  ScanLine,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import { dashboardService, inventoryService, productService, supplierService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatCurrencyIDR, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { KULAKAN_CHART_COLORS as KULAKAN_COLORS } from "@/styles/tokens";
import { ApiClientError } from "@/types/api";
import type { DashboardInventoryMetrics } from "@/types/dashboard";
import type {
  AdjustmentReason,
  BatchOriginClassification,
  BatchSourceType,
  BatchStatus,
  ExpirationStatus,
  ExpiryBucket,
  ExpiryOverviewResponse,
  FEFOPlanResponse,
  InventoryBatchDetailResponse,
  InventoryBatchItem,
  InventoryReconciliationResponse,
  ProductBatchOverviewItem,
  StockMovementItem,
} from "@/types/inventory";
import type { ProductItem } from "@/types/product";
import type { SupplierItem } from "@/types/supplier";
import {
  Alert,
  ConfirmationDialog,
  Drawer,
  EmptyState,
  ErrorState,
  InlineLoader,
  Modal,
  useToast,
} from "@/components/feedback";
import { DateTapeLabel, FeatureStatusBadge, JejakNotaButton } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  DataTable,
  DropdownMenu,
  FilterBar,
  Input,
  PageHeader,
  Select,
  Skeleton,
  StackedProportionBar,
  StatusBadge,
  TablePagination,
  Textarea,
  type DataTableColumn,
  type DropdownMenuItem,
} from "@/components/ui";

type InventoryTab =
  | "batches"
  | "products"
  | "expiry"
  | "movements"
  | "fefo"
  | "recipes"
  | "consumption"
  | "waste"
  | "opname"
  | "procurement";

const RecipesTab = dynamic(() => import("@/features/kitchen/RecipesTab"), {
  loading: () => <Skeleton className="h-48 w-full rounded-xl" />,
});
const ConsumptionTab = dynamic(() => import("@/features/kitchen/ConsumptionTab"), {
  loading: () => <Skeleton className="h-48 w-full rounded-xl" />,
});
const WasteTab = dynamic(() => import("@/features/kitchen/WasteTab"), {
  loading: () => <Skeleton className="h-48 w-full rounded-xl" />,
});
const StockCountTab = dynamic(() => import("@/features/kitchen/StockCountTab"), {
  loading: () => <Skeleton className="h-48 w-full rounded-xl" />,
});
const ProcurementTab = dynamic(() => import("@/features/procurement/ProcurementTab"), {
  loading: () => <Skeleton className="h-48 w-full rounded-xl" />,
});

const ORIGIN_LABELS: Record<
  BatchOriginClassification,
  { label: string; tone: "success" | "info" | "warning" | "neutral" }
> = {
  verified_purchase: { label: "Pembelian Terverifikasi", tone: "success" },
  verified_consignment: { label: "Konsinyasi Terverifikasi", tone: "warning" },
  manual_intake: { label: "Input Manual", tone: "info" },
  legacy_unclassified: { label: "Stok Legacy", tone: "neutral" },
};

const EXPIRY_BUCKET_LABELS: Record<
  ExpiryBucket,
  { label: string; tone: "danger" | "warning" | "success" | "info" | "neutral" }
> = {
  expired: { label: "Kedaluwarsa", tone: "danger" },
  expires_today: { label: "Kedaluwarsa Hari Ini", tone: "danger" },
  near_expiry: { label: "Mendekati Kedaluwarsa", tone: "warning" },
  safe: { label: "Aman", tone: "success" },
  unknown_expiry: { label: "Belum Ada Kedaluwarsa", tone: "info" },
  not_applicable: { label: "Tanpa Kedaluwarsa", tone: "neutral" },
};

const ADJUSTMENT_LABELS: Record<AdjustmentReason, string> = {
  damaged: "Barang Rusak",
  supplier_return: "Retur ke Pemasok",
  customer_return: "Retur dari Pelanggan",
  expired: "Barang Kedaluwarsa",
  physical_correction: "Koreksi Stok Fisik",
  manual_in: "Penambahan Manual (+)",
  manual_out: "Pengurangan Manual (-)",
};

const DEDUCTION_REASONS = new Set<AdjustmentReason>([
  "damaged",
  "supplier_return",
  "expired",
  "manual_out",
]);
const ADDITION_REASONS = new Set<AdjustmentReason>(["customer_return", "manual_in"]);

const MOVEMENT_LABELS: Record<string, string> = {
  stock_in: "Stok Masuk",
  stock_out: "Stok Keluar",
  sale_deduction: "Penjualan POS",
  damaged: "Rusak",
  supplier_return: "Retur Pemasok",
  customer_return: "Retur Pelanggan",
  expired: "Kedaluwarsa",
  physical_correction: "Koreksi Fisik",
  recipe_consumption: "Konsumsi Resep (FEFO)",
  consumption_reversal: "Pembatalan Konsumsi",
  consumption_adjustment: "Penyesuaian Konsumsi",
  kitchen_waste: "Waste Dapur",
  stock_opname: "Stock Opname",
};

export function InventoryFeature() {
  const router = useRouter();
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canManage = hasPermission(user, "inventory:manage");
  const canManageRecipes = hasPermission(user, "recipes:manage");
  const canRecordWaste = hasPermission(user, "waste:record");
  const canApproveOpname = hasPermission(user, "stock_opname:approve");
  const canManageSettings = hasPermission(user, "settings:manage");

  const [tab, setTab] = React.useState<InventoryTab>("batches");

  React.useEffect(() => {
    if (typeof window === "undefined") return;
    const qp = new URLSearchParams(window.location.search).get("tab");
    const validTabs: InventoryTab[] = [
      "batches",
      "products",
      "expiry",
      "movements",
      "fefo",
      "recipes",
      "consumption",
      "waste",
      "opname",
      "procurement",
    ];
    if (qp && validTabs.includes(qp as InventoryTab)) {
      setTab(qp as InventoryTab);
    }
  }, []);
  const [sourceFilter, setSourceFilter] = React.useState<"" | BatchSourceType>("");
  const [statusFilter, setStatusFilter] = React.useState<"" | BatchStatus>("");
  const [productFilter, setProductFilter] = React.useState("");
  const [supplierFilter, setSupplierFilter] = React.useState("");
  const [expiryBucketFilter, setExpiryBucketFilter] = React.useState<"" | ExpiryBucket>("");
  const [receivedFrom, setReceivedFrom] = React.useState("");
  const [receivedTo, setReceivedTo] = React.useState("");
  const [offset, setOffset] = React.useState(0);

  const [metrics, setMetrics] = React.useState<DashboardInventoryMetrics | null>(null);
  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [suppliers, setSuppliers] = React.useState<SupplierItem[]>([]);
  const [batches, setBatches] = React.useState<InventoryBatchItem[]>([]);
  const [batchTotal, setBatchTotal] = React.useState(0);
  const [productOverview, setProductOverview] = React.useState<ProductBatchOverviewItem[]>([]);
  const [productOverviewTotal, setProductOverviewTotal] = React.useState(0);
  const [expandedProductIds, setExpandedProductIds] = React.useState<Record<string, boolean>>({});
  const [expiryOverview, setExpiryOverview] = React.useState<ExpiryOverviewResponse | null>(null);
  const [warningDaysInput, setWarningDaysInput] = React.useState("3");
  const [isSavingSettings, setIsSavingSettings] = React.useState(false);
  const [movements, setMovements] = React.useState<StockMovementItem[]>([]);
  const [movementTotal, setMovementTotal] = React.useState(0);
  const [reconciliation, setReconciliation] =
    React.useState<InventoryReconciliationResponse | null>(null);
  const [isCheckingReconciliation, setIsCheckingReconciliation] = React.useState(false);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Create store-owned batch modal
  const [batchModalOpen, setBatchModalOpen] = React.useState(false);
  const [newProductId, setNewProductId] = React.useState("");
  const [newQty, setNewQty] = React.useState("10");
  const [newUnit, setNewUnit] = React.useState("");
  const [newPackSize, setNewPackSize] = React.useState("");
  const [newUnitCost, setNewUnitCost] = React.useState("");
  const [newExpStatus, setNewExpStatus] = React.useState<ExpirationStatus>("known");
  const [newExpDate, setNewExpDate] = React.useState("");
  const [newBatchNotes, setNewBatchNotes] = React.useState("");
  const [isSubmittingBatch, setIsSubmittingBatch] = React.useState(false);

  // Inspect expiry modal
  const [inspectBatch, setInspectBatch] = React.useState<InventoryBatchItem | null>(null);
  const [inspectStatus, setInspectStatus] = React.useState<ExpirationStatus>("known");
  const [inspectDate, setInspectDate] = React.useState("");
  const [isInspecting, setIsInspecting] = React.useState(false);

  // Audited Adjustment modal + confirmation
  const [adjustBatch, setAdjustBatch] = React.useState<InventoryBatchItem | null>(null);
  const [adjustReason, setAdjustReason] = React.useState<AdjustmentReason>("damaged");
  const [adjustQtyChange, setAdjustQtyChange] = React.useState("-1");
  const [adjustDesc, setAdjustDesc] = React.useState("");
  const [confirmAdjustOpen, setConfirmAdjustOpen] = React.useState(false);
  const [isAdjusting, setIsAdjusting] = React.useState(false);

  // FEFO Dry-Run Simulator
  const [fefoProductId, setFefoProductId] = React.useState("");
  const [fefoQty, setFefoQty] = React.useState("5");
  const [fefoPlan, setFefoPlan] = React.useState<FEFOPlanResponse | null>(null);
  const [isPlanningFefo, setIsPlanningFefo] = React.useState(false);

  // Batch Detail Drawer (Phase 17 wiring to inventoryService.getBatch)
  const [detailBatchOpen, setDetailBatchOpen] = React.useState(false);
  const [detailBatchPreview, setDetailBatchPreview] = React.useState<InventoryBatchItem | null>(
    null,
  );
  const [detailBatchData, setDetailBatchData] = React.useState<InventoryBatchDetailResponse | null>(
    null,
  );
  const [isLoadingBatchDetail, setIsLoadingBatchDetail] = React.useState(false);
  const [batchDetailError, setBatchDetailError] = React.useState<string | null>(null);

  const handleOpenBatchDetail = async (row: InventoryBatchItem) => {
    setDetailBatchPreview(row);
    setDetailBatchData(null);
    setBatchDetailError(null);
    setDetailBatchOpen(true);
    setIsLoadingBatchDetail(true);
    try {
      const detail = await inventoryService.getBatch(row.id);
      setDetailBatchData(detail);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setBatchDetailError(apiErr?.userMessage ?? "Riwayat mutasi detail batch belum dapat dimuat.");
    } finally {
      setIsLoadingBatchDetail(false);
    }
  };

  const productsLoadedRef = React.useRef(false);
  const suppliersLoadedRef = React.useRef(false);

  const loadData = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const invDashPromise = dashboardService
        .getInventorySummary({ limit: 1, offset: 0 })
        .catch(() => null);
      const productsPromise = productsLoadedRef.current
        ? Promise.resolve(null)
        : productService.listProducts({ status: "active", limit: 200, offset: 0 });
      const suppliersPromise = suppliersLoadedRef.current
        ? Promise.resolve(null)
        : supplierService.listSuppliers({ limit: 100, offset: 0 }).catch(() => null);

      if (tab === "batches") {
        const [invDash, prodRes, supRes, res] = await Promise.all([
          invDashPromise,
          productsPromise,
          suppliersPromise,
          inventoryService.listBatches({
            product_id: productFilter || undefined,
            supplier_id: supplierFilter || undefined,
            source_type: sourceFilter || undefined,
            status: statusFilter || undefined,
            expiry_bucket: expiryBucketFilter || undefined,
            received_from: receivedFrom || undefined,
            received_to: receivedTo || undefined,
            include_depleted: statusFilter === "depleted",
            offset,
            limit: 15,
          }),
        ]);
        if (invDash) setMetrics(invDash.metrics);
        if (prodRes) {
          productsLoadedRef.current = true;
          setProducts(prodRes.items);
        }
        if (supRes) {
          suppliersLoadedRef.current = true;
          setSuppliers(supRes.items);
        }
        setBatches(res.items);
        setBatchTotal(res.total);
      } else if (tab === "products") {
        const [invDash, prodRes, supRes, ovRes] = await Promise.all([
          invDashPromise,
          productsPromise,
          suppliersPromise,
          inventoryService.listProductsSummary({
            product_id: productFilter || undefined,
            supplier_id: supplierFilter || undefined,
            offset,
            limit: 20,
          }),
        ]);
        if (invDash) setMetrics(invDash.metrics);
        if (prodRes) {
          productsLoadedRef.current = true;
          setProducts(prodRes.items);
        }
        if (supRes) {
          suppliersLoadedRef.current = true;
          setSuppliers(supRes.items);
        }
        setProductOverview(ovRes.items);
        setProductOverviewTotal(ovRes.total);
      } else if (tab === "expiry") {
        const [invDash, prodRes, supRes, expOv, invSettings] = await Promise.all([
          invDashPromise,
          productsPromise,
          suppliersPromise,
          inventoryService.getExpiryOverview({
            product_id: productFilter || undefined,
            supplier_id: supplierFilter || undefined,
          }),
          inventoryService.getSettings().catch(() => null),
        ]);
        if (invDash) setMetrics(invDash.metrics);
        if (prodRes) {
          productsLoadedRef.current = true;
          setProducts(prodRes.items);
        }
        if (supRes) {
          suppliersLoadedRef.current = true;
          setSuppliers(supRes.items);
        }
        setExpiryOverview(expOv);
        setWarningDaysInput(String(invSettings?.expiry_warning_days ?? expOv.threshold_days));
      } else if (tab === "movements") {
        const [invDash, prodRes, supRes, mov] = await Promise.all([
          invDashPromise,
          productsPromise,
          suppliersPromise,
          inventoryService.listMovements({
            product_id: productFilter || undefined,
            offset,
            limit: 20,
          }),
        ]);
        if (invDash) setMetrics(invDash.metrics);
        if (prodRes) {
          productsLoadedRef.current = true;
          setProducts(prodRes.items);
        }
        if (supRes) {
          suppliersLoadedRef.current = true;
          setSuppliers(supRes.items);
        }
        setMovements(mov.items);
        setMovementTotal(mov.total);
      } else {
        const [invDash, prodRes, supRes] = await Promise.all([
          invDashPromise,
          productsPromise,
          suppliersPromise,
        ]);
        if (invDash) setMetrics(invDash.metrics);
        if (prodRes) {
          productsLoadedRef.current = true;
          setProducts(prodRes.items);
        }
        if (supRes) {
          suppliersLoadedRef.current = true;
          setSuppliers(supRes.items);
        }
      }
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat inventori",
              userMessage: "Data batch dan stok tidak dapat dimuat saat ini.",
              nextStep: "Muat ulang kembali.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, [
    tab,
    sourceFilter,
    statusFilter,
    productFilter,
    supplierFilter,
    expiryBucketFilter,
    receivedFrom,
    receivedTo,
    offset,
  ]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateBatch = async () => {
    if (!newProductId || Number(newQty) < 1) return;
    setIsSubmittingBatch(true);
    try {
      await inventoryService.createStoreOwnedBatch({
        product_id: newProductId,
        quantity: Number.parseInt(newQty, 10),
        unit: newUnit.trim() || null,
        pack_size: newPackSize.trim() || null,
        unit_cost: newUnitCost.trim() ? Number(newUnitCost).toFixed(2) : null,
        expiration_status: newExpStatus,
        expiry_date: newExpStatus === "known" ? newExpDate : null,
        notes: newBatchNotes.trim() || null,
        idempotency_key: `ui-batch-${Date.now()}`,
      });
      pushToast({
        tone: "success",
        title: "Batch stok ditambahkan",
        message: "Stok milik toko baru telah dicatat beserta mutasi stok masuk.",
      });
      setBatchModalOpen(false);
      setNewUnit("");
      setNewPackSize("");
      await loadData();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menambah batch",
        message: apiErr?.userMessage ?? "Periksa kembali isian batch.",
      });
    } finally {
      setIsSubmittingBatch(false);
    }
  };

  const handleInspectExpiry = async () => {
    if (!inspectBatch) return;
    setIsInspecting(true);
    try {
      await inventoryService.inspectBatchExpiry(inspectBatch.id, {
        expiration_status: inspectStatus,
        expiry_date: inspectStatus === "known" ? inspectDate : null,
      });
      pushToast({
        tone: "success",
        title: "Label tanggal diperbarui",
        message: `Batch ${inspectBatch.batch_code} telah diperiksa.`,
      });
      setInspectBatch(null);
      await loadData();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memperbarui label tanggal",
        message: apiErr?.userMessage ?? "Pastikan tanggal valid.",
      });
    } finally {
      setIsInspecting(false);
    }
  };

  const handleConfirmAdjustment = async () => {
    if (!adjustBatch) return;
    setIsAdjusting(true);
    try {
      await inventoryService.createAdjustment({
        batch_id: adjustBatch.id,
        adjustment_reason: adjustReason,
        quantity_change: Number.parseInt(adjustQtyChange, 10),
        description: adjustDesc.trim() || ADJUSTMENT_LABELS[adjustReason],
        idempotency_key: `ui-adj-${adjustBatch.id}-${Date.now()}`,
      });
      pushToast({
        tone: "success",
        title: "Penyesuaian stok tercatat",
        message: `Mutasi stok untuk batch ${adjustBatch.batch_code} berhasil disimpan dengan jejak audit.`,
      });
      setConfirmAdjustOpen(false);
      setAdjustBatch(null);
      await loadData();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Penyesuaian ditolak",
        message: apiErr?.userMessage ?? "Jumlah tidak valid atau melebihi sisa stok batch.",
      });
      setConfirmAdjustOpen(false);
    } finally {
      setIsAdjusting(false);
    }
  };

  const handleSimulateFEFO = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fefoProductId || Number(fefoQty) < 1) return;
    setIsPlanningFefo(true);
    try {
      const plan = await inventoryService.planFEFO(
        fefoProductId,
        Number.parseInt(fefoQty, 10),
      );
      setFefoPlan(plan);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menghitung urutan FEFO",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    } finally {
      setIsPlanningFefo(false);
    }
  };

  const handleSaveWarningDays = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = Number.parseInt(warningDaysInput, 10);
    if (!Number.isFinite(parsed) || parsed < 1 || parsed > 365) return;
    setIsSavingSettings(true);
    try {
      await inventoryService.updateSettings({ expiry_warning_days: parsed });
      pushToast({
        tone: "success",
        title: "Batas peringatan disimpan",
        message: `Peringatan mendekati kedaluwarsa diatur ke H-${parsed}.`,
      });
      await loadData();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan pengaturan",
        message: apiErr?.userMessage ?? "Periksa rentang hari (1-365).",
      });
    } finally {
      setIsSavingSettings(false);
    }
  };

  const handleCheckReconciliation = async () => {
    setIsCheckingReconciliation(true);
    try {
      const report = await inventoryService.getReconciliation();
      setReconciliation(report);
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memeriksa rekonsiliasi",
        message: apiErr?.userMessage ?? "Coba lagi.",
      });
    } finally {
      setIsCheckingReconciliation(false);
    }
  };

  const batchColumns: DataTableColumn<InventoryBatchItem>[] = [
    {
      key: "batch",
      header: "Produk & Batch",
      render: (row) => {
        const originMeta = row.origin_classification
          ? ORIGIN_LABELS[row.origin_classification]
          : null;
        return (
          <div>
            <p className="font-semibold text-text-primary">{row.product_name_snapshot}</p>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-xs text-text-muted">{row.batch_code}</span>
              <Badge tone={row.source_type === "consignment" ? "warning" : "info"}>
                {row.source_type === "consignment" ? "Konsinyasi" : "Milik Toko"}
              </Badge>
              {row.purchase_number ? (
                <Badge tone="success">{row.purchase_number}</Badge>
              ) : originMeta ? (
                <Badge tone={originMeta.tone}>{originMeta.label}</Badge>
              ) : null}
            </div>
            <p className="mt-0.5 text-[11px] text-text-muted">
              {row.supplier_name ? `Pemasok: ${row.supplier_name}` : "Tanpa pemasok"}
              {row.unit_cost !== null && row.unit_cost !== undefined
                ? ` · ${formatCurrencyIDR(row.unit_cost)}/${row.unit_snapshot}`
                : ""}
            </p>
          </div>
        );
      },
    },
    {
      key: "expiry",
      header: "Label Tanggal (FEFO)",
      render: (row) => {
        const bucketMeta = row.fefo_priority_bucket
          ? EXPIRY_BUCKET_LABELS[row.fefo_priority_bucket]
          : null;
        return (
          <div className="flex flex-col gap-1">
            <DateTapeLabel
              expiryDate={row.expiry_date}
              daysUntilExpiry={row.days_until_expiry}
              expirationStatus={row.expiration_status}
            />
            {bucketMeta ? (
              <span className="text-[11px] font-medium text-text-secondary">
                {row.fefo_priority_rank ? `#${row.fefo_priority_rank} · ` : ""}
                {bucketMeta.label}
              </span>
            ) : null}
          </div>
        );
      },
    },
    {
      key: "qty",
      header: "Sisa / Awal",
      numeric: true,
      render: (row) => (
        <div>
          <span className="font-semibold text-text-primary">
            {formatNumber(row.remaining_quantity)}
          </span>
          <span className="text-xs text-text-muted">
            {" "}
            / {formatNumber(row.initial_quantity)} {row.unit_snapshot}
          </span>
          {row.transaction_unit && row.transaction_unit !== row.unit_snapshot ? (
            <p className="text-[11px] text-text-muted">
              Nota: {formatNumber(row.transaction_quantity)} {row.transaction_unit}
            </p>
          ) : null}
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <StatusBadge
          tone={
            row.status === "expired"
              ? "danger"
              : row.status === "pending_inspection" || row.status === "quarantined"
                ? "warning"
                : row.is_allocatable
                  ? "success"
                  : "neutral"
          }
          label={
            row.status === "pending_inspection"
              ? "Perlu Cek Label"
              : row.status === "expired"
                ? "Kedaluwarsa"
                : row.is_allocatable
                  ? "Layak Jual"
                  : row.status
          }
        />
      ),
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right" as const,
      render: (row: InventoryBatchItem) => (
        <div className="flex flex-wrap justify-end gap-1.5">
          <JejakNotaButton sourceType="batch" sourceId={row.id} />
          <Button
            variant="ghost"
            size="sm"
            onClick={(e) => {
              e.stopPropagation();
              void handleOpenBatchDetail(row);
            }}
            leftIcon={<Eye className="h-3.5 w-3.5" />}
          >
            Detail
          </Button>
          {canManage && row.requires_expiry_inspection ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={(e) => {
                e.stopPropagation();
                setInspectBatch(row);
                setInspectStatus("known");
                setInspectDate("");
              }}
              leftIcon={<CalendarCheck className="h-3.5 w-3.5" />}
            >
              Cek Tanggal
            </Button>
          ) : null}
          {canManage ? (
            <Button
              variant="outline"
              size="sm"
              onClick={(e) => {
                e.stopPropagation();
                setAdjustBatch(row);
                setAdjustReason("damaged");
                setAdjustQtyChange("-1");
                setAdjustDesc("");
              }}
              leftIcon={<SlidersHorizontal className="h-3.5 w-3.5" />}
            >
              Sesuaikan
            </Button>
          ) : null}
        </div>
      ),
    } satisfies DataTableColumn<InventoryBatchItem>,
  ];

  const movementColumns: DataTableColumn<StockMovementItem>[] = [
    {
      key: "created_at",
      header: "Waktu",
      render: (row) => (
        <span className="text-xs tabular-nums text-text-secondary">
          {formatDateTimeID(row.created_at)}
        </span>
      ),
    },
    {
      key: "type",
      header: "Jenis Mutasi",
      render: (row) => (
        <Badge tone={row.quantity_change < 0 ? "warning" : "success"}>
          {MOVEMENT_LABELS[row.movement_type] ?? row.movement_type}
        </Badge>
      ),
    },
    {
      key: "delta",
      header: "Perubahan",
      numeric: true,
      render: (row) => (
        <span
          className={
            row.quantity_change < 0 ? "font-semibold text-danger" : "font-semibold text-success"
          }
        >
          {row.quantity_change > 0 ? `+${row.quantity_change}` : row.quantity_change}
          {row.unit_snapshot ? ` ${row.unit_snapshot}` : ""}
        </span>
      ),
    },
    {
      key: "before_after",
      header: "Sebelum → Sesudah",
      numeric: true,
      render: (row) => (
        <span className="text-xs text-text-secondary">
          {row.quantity_before} →{" "}
          <strong className="text-text-primary">
            {row.quantity_after}
            {row.unit_snapshot ? ` ${row.unit_snapshot}` : ""}
          </strong>
        </span>
      ),
    },
    {
      key: "desc",
      header: "Sumber & Keterangan",
      render: (row) => (
        <div className="flex flex-col gap-0.5">
          {row.reference_type ? (
            <span className="font-mono text-[10px] uppercase text-text-muted">
              {row.reference_type}
            </span>
          ) : null}
          <span className="text-xs text-text-secondary">{row.description ?? row.reason ?? "-"}</span>
        </div>
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Inventori & FEFO"
        description="Pantau stok per batch, tanggal kedaluwarsa, dan mutasi stok."
        breadcrumbs={[
          { label: "Kulakan" },
          { label: "Produk dan Inventori", href: "/products" },
          { label: "Inventori & FEFO" },
        ]}
        actions={
          <>
            {/* Compact Phone Action Bar */}
            <div className="flex w-full items-center gap-2 md:hidden">
              {canManage ? (
                <Button
                  variant="primary"
                  size="sm"
                  fullWidth
                  className="flex-1"
                  onClick={() => {
                    setNewProductId(products[0]?.id ?? "");
                    setBatchModalOpen(true);
                  }}
                  leftIcon={<Plus className="h-4 w-4" />}
                >
                  Tambah Stok
                </Button>
              ) : null}
              <DropdownMenu
                triggerLabel="Menu aksi inventori"
                align="right"
                items={[
                  {
                    id: "inv-ocr",
                    label: "Catat via Nota (OCR)",
                    icon: <ScanLine className="h-4 w-4 text-primary" />,
                    onSelect: () => router.push("/ocr"),
                  },
                  {
                    id: "inv-products",
                    label: "Katalog Bahan",
                    icon: <ArrowLeft className="h-4 w-4 text-text-secondary" />,
                    onSelect: () => router.push("/products"),
                  },
                  {
                    id: "inv-refresh",
                    label: "Muat Ulang Data",
                    icon: <RefreshCw className="h-4 w-4 text-text-secondary" />,
                    onSelect: () => {
                      void loadData();
                    },
                  },
                ]}
                trigger={
                  <span className="inline-flex h-10 items-center gap-1 rounded-full border-2 border-border bg-surface px-3.5 text-xs font-bold text-text-primary shadow-xs">
                    <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                    <span>Menu</span>
                  </span>
                }
              />
            </div>

            {/* Desktop Full Action Row */}
            <div className="hidden flex-wrap gap-2 md:flex">
              <Link href="/ocr">
                <Button variant="outline" size="sm" leftIcon={<ScanLine className="h-4 w-4" />}>
                  Catat via Nota
                </Button>
              </Link>
              <Link href="/products">
                <Button variant="outline" size="sm" leftIcon={<ArrowLeft className="h-4 w-4" />}>
                  Katalog Bahan
                </Button>
              </Link>
              {canManage ? (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => {
                    setNewProductId(products[0]?.id ?? "");
                    setBatchModalOpen(true);
                  }}
                  leftIcon={<Plus className="h-4 w-4" />}
                >
                  Tambah Stok Manual
                </Button>
              ) : null}
            </div>
          </>
        }
      />

      {isLoading && !metrics ? (
        <div
          role="status"
          aria-label="Memuat ringkasan stok..."
          className="grid grid-cols-2 gap-3 sm:grid-cols-4"
        >
          <Card variant="tonal-blue" padding="sm">
            <Skeleton className="h-3.5 w-20 rounded-lg" />
            <Skeleton className="mt-2 h-7 w-24 rounded-xl" />
            <Skeleton className="mt-1.5 h-3 w-28 max-w-full rounded-lg" />
          </Card>
          <Card variant="tonal-yellow" padding="sm">
            <Skeleton className="h-3.5 w-24 rounded-lg" />
            <Skeleton className="mt-2 h-7 w-24 rounded-xl" />
            <Skeleton className="mt-1.5 h-3 w-28 max-w-full rounded-lg" />
          </Card>
          <Card padding="sm">
            <Skeleton className="h-3.5 w-24 rounded-lg" />
            <Skeleton className="mt-2 h-7 w-20 rounded-xl" />
            <Skeleton className="mt-1.5 h-3 w-36 max-w-full rounded-lg" />
          </Card>
          <Card padding="sm">
            <Skeleton className="h-3.5 w-28 rounded-lg" />
            <Skeleton className="mt-2 h-7 w-20 rounded-xl" />
            <Skeleton className="mt-1.5 h-3 w-32 max-w-full rounded-lg" />
          </Card>
          <span className="sr-only">Memuat ringkasan stok...</span>
        </div>
      ) : metrics ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Card variant="tonal-blue" padding="sm" className="flex flex-col justify-between">
            <div>
              <p className="text-xs font-medium text-on-primary-container">Layak Jual</p>
              <p className="mt-1 text-xl font-bold tabular-nums">
                {formatNumber(metrics.total_available_sellable_units)} unit
              </p>
            </div>
            <p className="mt-1 text-[11px] text-text-secondary">
              Tereservasi: {formatNumber(metrics.total_reserved_units)}
            </p>
          </Card>
          <Card variant="tonal-yellow" padding="sm" className="flex flex-col justify-between">
            <div>
              <p className="text-xs font-medium text-on-secondary-container">Stok Konsinyasi</p>
              <p className="mt-1 text-xl font-bold tabular-nums">
                {formatNumber(metrics.consignment_available_units)} unit
              </p>
            </div>
            <p className="mt-1 text-[11px] text-text-secondary">
              Milik toko: {formatNumber(metrics.store_owned_available_units)}
            </p>
          </Card>
          <Card padding="sm" className="flex flex-col justify-between">
            <div>
              <p className="text-xs font-medium text-text-muted">Perlu Cek Label</p>
              <p className="mt-1 text-xl font-bold tabular-nums text-warning">
                {formatNumber(metrics.pending_inspection_units)} unit
              </p>
            </div>
            <p className="mt-1 text-[11px] text-text-secondary">Belum bisa dijual sebelum diperiksa</p>
          </Card>
          <Card padding="sm" className="flex flex-col justify-between">
            <div>
              <p className="text-xs font-medium text-text-muted">Lewat Kedaluwarsa</p>
              <p className="mt-1 text-xl font-bold tabular-nums text-danger">
                {formatNumber(metrics.expired_stock_units)} unit
              </p>
            </div>
            <p className="mt-1 text-[11px] text-text-secondary">Otomatis diblokir dari POS</p>
          </Card>
        </div>
      ) : null}

      {/* Inventory View Switcher (Dropdown Picker on Phone, Pill Tabs on Desktop) */}
      {(() => {
        const invTabOptions = [
          ["batches", "Daftar Batch (FEFO)"],
          ["products", "Ringkasan Per Bahan"],
          ["expiry", "Mendekati & Lewat Tanggal"],
          ["movements", "Riwayat Mutasi"],
          ["fefo", "Cek Alokasi FEFO"],
          ["recipes", "Resep (BOM)"],
          ["consumption", "Konsumsi Bahan"],
          ["waste", "Waste Dapur"],
          ["opname", "Stock Opname"],
          ["procurement", "Pengadaan & Harga"],
        ] as const;
        const activeTabLabel =
          invTabOptions.find(([k]) => k === tab)?.[1] ?? "Daftar Batch (FEFO)";
        const mobileTabItems: DropdownMenuItem[] = invTabOptions.map(([key, label]) => ({
          id: `inv-tab-${key}`,
          label,
          active: tab === key,
          onSelect: () => {
            setTab(key);
            setOffset(0);
          },
        }));

        return (
          <div className="flex flex-col gap-2.5 md:flex-row md:flex-wrap md:items-center md:justify-between">
            {/* Phone Compact Dropdown Selector */}
            <div className="flex items-center gap-2 md:hidden">
              <DropdownMenu
                fullWidth
                align="left"
                triggerLabel="Pilih tampilan inventori"
                items={mobileTabItems}
                header={
                  <p className="text-[11px] font-bold uppercase tracking-wider text-text-muted">
                    Pilih Modul Inventori
                  </p>
                }
                trigger={
                  <span className="flex min-h-10 w-full items-center justify-between gap-2 rounded-full border-2 border-primary-outline bg-primary px-4 text-xs font-bold text-primary-foreground shadow-xs">
                    <span className="inline-flex min-w-0 items-center gap-2">
                      <Layers className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span className="truncate">{activeTabLabel}</span>
                    </span>
                    <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />
                  </span>
                }
              />
              <Button
                variant="outline"
                size="sm"
                aria-label="Segarkan inventori"
                onClick={() => void loadData()}
                className="w-10 shrink-0 px-0"
                leftIcon={<RefreshCw className="h-4 w-4" />}
              />
            </div>

            {/* Desktop Pill Tabs */}
            <div
              role="tablist"
              aria-label="Tampilan inventori"
              className="hidden flex-wrap gap-1.5 md:flex"
            >
              {invTabOptions.map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={tab === key}
                  onClick={() => {
                    setTab(key);
                    setOffset(0);
                  }}
                  className={`min-h-10 rounded-full border-2 px-4 text-sm font-medium transition-all cursor-pointer ${
                    tab === key
                      ? "border-primary-outline bg-primary text-primary-foreground shadow-xs font-semibold"
                      : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <Button
              variant="ghost"
              size="sm"
              className="hidden md:inline-flex"
              onClick={() => void loadData()}
              leftIcon={<RefreshCw className="h-4 w-4" />}
            >
              Muat Ulang
            </Button>
          </div>
        );
      })()}

      {error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          nextStep={error.nextStep}
          onRetry={() => void loadData()}
        />
      ) : null}

      {tab === "batches" ? (
        <>
          <FilterBar
            collapsibleOnMobile
            mobileLabel="Filter Batch"
            activeCount={
              [
                productFilter,
                supplierFilter,
                expiryBucketFilter,
                sourceFilter,
                statusFilter,
                receivedFrom,
                receivedTo,
              ].filter(Boolean).length
            }
          >
            <Select
              aria-label="Filter produk"
              value={productFilter}
              onChange={(e) => {
                setProductFilter(e.target.value);
                setOffset(0);
              }}
              options={[
                { value: "", label: "Semua Produk / Bahan" },
                ...products.map((p) => ({ value: p.id, label: p.name })),
              ]}
              containerClassName="w-full sm:min-w-[12rem] sm:flex-1"
            />
            <Select
              aria-label="Filter pemasok"
              value={supplierFilter}
              onChange={(e) => {
                setSupplierFilter(e.target.value);
                setOffset(0);
              }}
              options={[
                { value: "", label: "Semua Pemasok" },
                ...suppliers.map((s) => ({ value: s.id, label: s.name })),
              ]}
              containerClassName="w-full sm:min-w-[11rem] sm:flex-1"
            />
            <Select
              aria-label="Filter masa simpan"
              value={expiryBucketFilter}
              onChange={(e) => {
                setExpiryBucketFilter(e.target.value as "" | ExpiryBucket);
                setOffset(0);
              }}
              options={[
                { value: "", label: "Semua Masa Simpan" },
                { value: "expired", label: "Sudah Kedaluwarsa" },
                { value: "expires_today", label: "Kedaluwarsa Hari Ini" },
                { value: "near_expiry", label: "Mendekati Kedaluwarsa" },
                { value: "safe", label: "Aman" },
                { value: "unknown_expiry", label: "Belum Ada Data Kedaluwarsa" },
                { value: "not_applicable", label: "Tanpa Kedaluwarsa" },
              ]}
              containerClassName="w-full sm:min-w-[12rem] sm:flex-1"
            />
            <Select
              aria-label="Filter sumber stok"
              value={sourceFilter}
              onChange={(e) => {
                setSourceFilter(e.target.value as "" | BatchSourceType);
                setOffset(0);
              }}
              options={[
                { value: "", label: "Semua Kepemilikan" },
                { value: "store_owned", label: "Milik Toko" },
                { value: "consignment", label: "Titipan Konsinyasi" },
              ]}
              containerClassName="w-full sm:min-w-[11rem] sm:flex-1"
            />
            <Select
              aria-label="Filter status batch"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as "" | BatchStatus);
                setOffset(0);
              }}
              options={[
                { value: "", label: "Semua Status Aktif" },
                { value: "active", label: "Aktif" },
                { value: "pending_inspection", label: "Perlu Cek Label" },
                { value: "expired", label: "Kedaluwarsa" },
                { value: "depleted", label: "Habis" },
              ]}
              containerClassName="w-full sm:min-w-[11rem] sm:flex-1"
            />
            <div className="flex w-full flex-wrap items-center gap-2 rounded-2xl border border-border-subtle bg-surface-subtle/60 px-3 py-1.5 sm:w-auto">
              <span className="text-xs font-semibold whitespace-nowrap text-text-secondary">
                Tgl Masuk
              </span>
              <Input
                aria-label="Dari tanggal penerimaan"
                title="Dari tanggal penerimaan"
                type="date"
                value={receivedFrom}
                onChange={(e) => {
                  setReceivedFrom(e.target.value);
                  setOffset(0);
                }}
                className="min-h-9 py-1 text-xs"
                containerClassName="w-36"
              />
              <span className="text-xs font-medium text-text-muted">s.d.</span>
              <Input
                aria-label="Sampai tanggal penerimaan"
                title="Sampai tanggal penerimaan"
                type="date"
                value={receivedTo}
                onChange={(e) => {
                  setReceivedTo(e.target.value);
                  setOffset(0);
                }}
                className="min-h-9 py-1 text-xs"
                containerClassName="w-36"
              />
              {(receivedFrom || receivedTo) ? (
                <button
                  type="button"
                  onClick={() => {
                    setReceivedFrom("");
                    setReceivedTo("");
                    setOffset(0);
                  }}
                  className="cursor-pointer rounded-full px-2 py-1 text-xs font-semibold text-primary transition-colors hover:bg-primary-soft"
                >
                  Reset
                </button>
              ) : null}
            </div>
          </FilterBar>

          <DataTable
            columns={batchColumns}
            data={batches}
            rowKey={(b) => b.id}
            onRowClick={(row) => void handleOpenBatchDetail(row)}
            caption="Daftar batch inventori berdasarkan urutan FEFO"
            isLoading={isLoading}
            emptyState={
              <EmptyState
                icon={<Layers className="h-6 w-6" />}
                title="Belum ada batch stok"
                description="Catat pembelian terkonfirmasi, penerimaan konsinyasi, atau tambah batch stok milik toko."
              />
            }
          />
          {batchTotal > 15 ? (
            <TablePagination
              total={batchTotal}
              offset={offset}
              limit={15}
              onOffsetChange={setOffset}
            />
          ) : null}
        </>
      ) : null}

      {tab === "products" ? (
        <div className="flex flex-col gap-4">
          <FilterBar
            collapsibleOnMobile
            mobileLabel="Filter Ringkasan"
            activeCount={[productFilter, supplierFilter].filter(Boolean).length}
          >
            <Select
              aria-label="Filter bahan ringkasan"
              value={productFilter}
              onChange={(e) => {
                setProductFilter(e.target.value);
                setOffset(0);
              }}
              options={[
                { value: "", label: "Semua Bahan / Produk" },
                ...products.map((p) => ({ value: p.id, label: p.name })),
              ]}
              containerClassName="w-full sm:min-w-[14rem] sm:flex-1"
            />
            <Select
              aria-label="Filter pemasok ringkasan"
              value={supplierFilter}
              onChange={(e) => {
                setSupplierFilter(e.target.value);
                setOffset(0);
              }}
              options={[
                { value: "", label: "Semua Pemasok" },
                ...suppliers.map((s) => ({ value: s.id, label: s.name })),
              ]}
              containerClassName="w-full sm:min-w-[14rem] sm:flex-1"
            />
          </FilterBar>

          {isLoading ? (
            <InlineLoader label="Memuat ringkasan stok per bahan..." />
          ) : productOverview.length === 0 ? (
            <EmptyState
              icon={<Layers className="h-6 w-6" />}
              title="Belum ada data bahan di inventori"
              description="Tambahkan katalog bahan atau catat pembelian terkonfirmasi untuk melihat rincian per batch."
            />
          ) : (
            <div className="flex flex-col gap-3">
              {productOverview.map((item) => {
                const isExpanded = Boolean(expandedProductIds[item.product_id]);
                const bucketMeta = item.earliest_expiry_bucket
                  ? EXPIRY_BUCKET_LABELS[item.earliest_expiry_bucket]
                  : null;
                return (
                  <Card key={item.product_id}>
                    <CardHeader>
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <CardTitle>{item.product_name}</CardTitle>
                            <Badge tone="neutral">{item.category}</Badge>
                            {bucketMeta ? (
                              <Badge tone={bucketMeta.tone}>{bucketMeta.label}</Badge>
                            ) : null}
                          </div>
                          <CardDescription>
                            Total stok: {formatNumber(item.total_remaining_quantity)} {item.base_unit}{" "}
                            &middot; Layak pakai FEFO: {formatNumber(item.allocatable_quantity)}{" "}
                            {item.base_unit} &middot; {item.active_batch_count} batch aktif /{" "}
                            {item.total_batch_count} batch
                            {item.legacy_unclassified_quantity > 0
                              ? ` · Stok Legacy: ${formatNumber(item.legacy_unclassified_quantity)} ${item.base_unit}`
                              : ""}
                          </CardDescription>
                        </div>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            setExpandedProductIds((prev) => ({
                              ...prev,
                              [item.product_id]: !prev[item.product_id],
                            }))
                          }
                          rightIcon={
                            isExpanded ? (
                              <ChevronUp className="h-4 w-4" />
                            ) : (
                              <ChevronDown className="h-4 w-4" />
                            )
                          }
                        >
                          {isExpanded
                            ? "Sembunyikan Batch"
                            : `Lihat Rincian Batch (${item.batches.length})`}
                        </Button>
                      </div>
                    </CardHeader>
                    {isExpanded ? (
                      <CardContent>
                        {item.batches.length === 0 ? (
                          <p className="text-xs text-text-muted">
                            Belum ada batch tercatat untuk bahan ini.
                          </p>
                        ) : (
                          <ul className="divide-y divide-border">
                            {item.batches.map((b) => {
                              const bOrigin = b.origin_classification
                                ? ORIGIN_LABELS[b.origin_classification]
                                : null;
                              return (
                                <li
                                  key={b.id}
                                  className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between"
                                >
                                  <div>
                                    <div className="flex flex-wrap items-center gap-2">
                                      <span className="font-mono text-xs font-bold text-primary">
                                        {b.batch_code}
                                      </span>
                                      {b.purchase_number ? (
                                        <Badge tone="success">{b.purchase_number}</Badge>
                                      ) : bOrigin ? (
                                        <Badge tone={bOrigin.tone}>{bOrigin.label}</Badge>
                                      ) : null}
                                      <DateTapeLabel
                                        expiryDate={b.expiry_date}
                                        daysUntilExpiry={b.days_until_expiry}
                                        expirationStatus={b.expiration_status}
                                      />
                                    </div>
                                    <p className="mt-1 text-xs text-text-secondary">
                                      Diterima: {formatDateTimeID(b.received_at)}
                                      {b.supplier_name ? ` · Pemasok: ${b.supplier_name}` : ""}
                                      {b.unit_cost !== null && b.unit_cost !== undefined
                                        ? ` · Harga: ${formatCurrencyIDR(b.unit_cost)}/${b.unit_snapshot}`
                                        : ""}
                                    </p>
                                    {b.usage_recommendation ? (
                                      <p className="mt-0.5 text-[11px] text-text-muted">
                                        {b.usage_recommendation}
                                      </p>
                                    ) : null}
                                  </div>
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="text-sm font-bold tabular-nums">
                                      {formatNumber(b.remaining_quantity)} /{" "}
                                      {formatNumber(b.initial_quantity)} {b.unit_snapshot}
                                    </span>
                                    <Button
                                      variant="ghost"
                                      size="sm"
                                      onClick={() => void handleOpenBatchDetail(b)}
                                    >
                                      Detail
                                    </Button>
                                    {canManage ? (
                                      <Button
                                        variant="outline"
                                        size="sm"
                                        onClick={() => {
                                          setAdjustBatch(b);
                                          setAdjustReason("physical_correction");
                                          setAdjustQtyChange("-1");
                                          setAdjustDesc("");
                                        }}
                                      >
                                        Sesuaikan
                                      </Button>
                                    ) : null}
                                  </div>
                                </li>
                              );
                            })}
                          </ul>
                        )}
                      </CardContent>
                    ) : null}
                  </Card>
                );
              })}
            </div>
          )}
          {productOverviewTotal > 20 ? (
            <TablePagination
              total={productOverviewTotal}
              offset={offset}
              limit={20}
              onOffsetChange={setOffset}
            />
          ) : null}
        </div>
      ) : null}

      {tab === "expiry" ? (
        <div className="flex flex-col gap-5">
          {canManageSettings ? (
            <Card>
              <CardContent>
                <form
                  onSubmit={(e) => void handleSaveWarningDays(e)}
                  className="flex flex-col gap-3 pt-4 sm:flex-row sm:items-end"
                >
                  <Input
                    label="Batas Peringatan Mendekati Kedaluwarsa (Hari)"
                    type="number"
                    min="1"
                    max="365"
                    value={warningDaysInput}
                    onChange={(e) => setWarningDaysInput(e.target.value)}
                    helperText="Batch habis (0 stok) otomatis berhenti memicu peringatan aktif."
                    containerClassName="flex-1"
                  />
                  <Button type="submit" variant="outline" isLoading={isSavingSettings}>
                    Simpan Batas Hari
                  </Button>
                </form>
              </CardContent>
            </Card>
          ) : null}

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-stretch">
            <Card className="flex flex-col">
              <CardHeader>
                <CardTitle>
                  Sudah Kedaluwarsa ({expiryOverview?.expired.length ?? 0})
                </CardTitle>
                <CardDescription>
                  Dipisahkan dari penggunaan normal. Segera lakukan penyesuaian barang kedaluwarsa.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                {!expiryOverview || expiryOverview.expired.length === 0 ? (
                  <EmptyState
                    title="Tidak ada batch kedaluwarsa"
                    description="Semua stok dengan sisa > 0 masih dalam tanggal aman."
                    className="flex-1"
                  />
                ) : (
                  <ul className="divide-y divide-border">
                    {expiryOverview.expired.map((b) => (
                      <li key={b.id} className="flex items-center justify-between gap-2 py-3">
                        <div>
                          <p className="text-sm font-semibold">{b.product_name_snapshot}</p>
                          <p className="font-mono text-[11px] text-text-muted">{b.batch_code}</p>
                          <div className="mt-1">
                            <DateTapeLabel
                              expiryDate={b.expiry_date}
                              daysUntilExpiry={b.days_until_expiry}
                            />
                          </div>
                        </div>
                        <span className="text-sm font-semibold tabular-nums text-danger">
                          {formatNumber(b.remaining_quantity)} {b.unit_snapshot}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>

            <Card className="flex flex-col">
              <CardHeader>
                <CardTitle>
                  Kedaluwarsa Hari Ini ({expiryOverview?.expires_today.length ?? 0})
                </CardTitle>
                <CardDescription>
                  Prioritas mendesak (FEFO rank #2) untuk ditangani sebelum akhir hari ini.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                {!expiryOverview || expiryOverview.expires_today.length === 0 ? (
                  <EmptyState
                    title="Tidak ada batch kedaluwarsa hari ini"
                    description="Tidak ada stok aktif yang jatuh tempo tepat hari ini."
                    className="flex-1"
                  />
                ) : (
                  <ul className="divide-y divide-border">
                    {expiryOverview.expires_today.map((b) => (
                      <li key={b.id} className="flex items-center justify-between gap-2 py-3">
                        <div>
                          <p className="text-sm font-semibold">{b.product_name_snapshot}</p>
                          <p className="font-mono text-[11px] text-text-muted">{b.batch_code}</p>
                          <div className="mt-1">
                            <DateTapeLabel
                              expiryDate={b.expiry_date}
                              daysUntilExpiry={b.days_until_expiry}
                            />
                          </div>
                        </div>
                        <span className="text-sm font-semibold tabular-nums text-danger">
                          {formatNumber(b.remaining_quantity)} {b.unit_snapshot}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>

            <Card className="flex flex-col">
              <CardHeader>
                <CardTitle>
                  Mendekati Kedaluwarsa ({expiryOverview?.near_expiry.length ?? 0})
                </CardTitle>
                <CardDescription>
                  Prioritas pemakaian FEFO dalam rentang {expiryOverview?.threshold_days ?? 3} hari ke depan.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                {!expiryOverview || expiryOverview.near_expiry.length === 0 ? (
                  <EmptyState
                    title="Tidak ada batch mendekati kedaluwarsa"
                    description="Belum ada batch dalam rentang hari peringatan toko."
                    className="flex-1"
                  />
                ) : (
                  <ul className="divide-y divide-border">
                    {expiryOverview.near_expiry.map((b) => (
                      <li key={b.id} className="flex items-center justify-between gap-2 py-3">
                        <div>
                          <p className="text-sm font-semibold">{b.product_name_snapshot}</p>
                          <p className="font-mono text-[11px] text-text-muted">{b.batch_code}</p>
                          <div className="mt-1">
                            <DateTapeLabel
                              expiryDate={b.expiry_date}
                              daysUntilExpiry={b.days_until_expiry}
                            />
                          </div>
                        </div>
                        <span className="text-sm font-semibold tabular-nums text-warning">
                          {formatNumber(b.remaining_quantity)} {b.unit_snapshot}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>

            <Card className="flex flex-col">
              <CardHeader>
                <CardTitle>
                  Belum Ada Data Kedaluwarsa ({expiryOverview?.unknown_expiry.length ?? 0})
                </CardTitle>
                <CardDescription>
                  Tidak diberi tanggal perkiraan fiktif; periksa label kemasan untuk mengaktifkan prioritas FEFO.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                {!expiryOverview || expiryOverview.unknown_expiry.length === 0 ? (
                  <EmptyState
                    title="Semua batch sudah berlabel tanggal"
                    description="Tidak ada batch berstatus belum memiliki data kedaluwarsa."
                    className="flex-1"
                  />
                ) : (
                  <ul className="divide-y divide-border">
                    {expiryOverview.unknown_expiry.map((b) => (
                      <li key={b.id} className="flex items-center justify-between gap-2 py-3">
                        <div>
                          <p className="text-sm font-semibold">{b.product_name_snapshot}</p>
                          <p className="font-mono text-[11px] text-text-muted">{b.batch_code}</p>
                          <p className="mt-0.5 text-xs text-text-secondary">
                            {formatNumber(b.remaining_quantity)} {b.unit_snapshot}
                          </p>
                        </div>
                        {canManage ? (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              setInspectBatch(b);
                              setInspectStatus("known");
                              setInspectDate("");
                            }}
                          >
                            Cek Tanggal
                          </Button>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      ) : null}

      {tab === "movements" ? (
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Konsistensi Saldo Stok</CardTitle>
                  <CardDescription>
                    Pemeriksaan kesesuaian saldo batch dengan riwayat mutasi stok.
                  </CardDescription>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  isLoading={isCheckingReconciliation}
                  onClick={() => void handleCheckReconciliation()}
                  leftIcon={<ShieldCheck className="h-4 w-4" />}
                >
                  Cek Konsistensi Ledger
                </Button>
              </div>
            </CardHeader>
            {reconciliation ? (
              <CardContent>
                <Alert
                  tone={reconciliation.is_balanced ? "success" : "danger"}
                  title={
                    reconciliation.is_balanced
                      ? `Seluruh ${reconciliation.balanced_batches}/${reconciliation.total_batches} Batch Konsisten`
                      : `Ditemukan ${reconciliation.discrepancies.length} Ketidaksesuaian Saldo`
                  }
                  message={`Stok Legacy: ${reconciliation.legacy_unclassified_batches_count} batch (${reconciliation.legacy_unclassified_units} unit) · Item pembelian terkonfirmasi belum masuk stok: ${reconciliation.unposted_confirmed_purchase_items_count}.`}
                />
              </CardContent>
            ) : null}
          </Card>

          <DataTable
            columns={movementColumns}
            data={movements}
            rowKey={(m) => m.id}
            caption="Riwayat mutasi stok append-only"
            isLoading={isLoading}
            emptyState={
              <EmptyState
                icon={<History className="h-6 w-6" />}
                title="Belum ada riwayat mutasi stok"
                description="Setiap stok masuk, penjualan terverifikasi, dan penyesuaian akan tercatat di sini."
              />
            }
          />
          {movementTotal > 20 ? (
            <TablePagination
              total={movementTotal}
              offset={offset}
              limit={20}
              onOffsetChange={setOffset}
            />
          ) : null}
        </div>
      ) : null}

      {tab === "fefo" ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>Simulasi Urutan FEFO</CardTitle>
                <CardDescription>
                  Pratinjau urutan batch yang diprioritaskan tanpa mengubah saldo stok.
                </CardDescription>
              </div>
              <FeatureStatusBadge
                status="partial"
                label="Pratinjau"
              />
            </div>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => void handleSimulateFEFO(e)}
              className="flex flex-col gap-3 sm:flex-row sm:items-end"
            >
              <Select
                label="Pilih Produk"
                value={fefoProductId}
                onChange={(e) => setFefoProductId(e.target.value)}
                placeholder="Pilih produk..."
                options={products.map((p) => ({ value: p.id, label: p.name }))}
                containerClassName="flex-1"
              />
              <Input
                label="Jumlah Diminta"
                type="number"
                min="1"
                value={fefoQty}
                onChange={(e) => setFefoQty(e.target.value)}
                containerClassName="w-full sm:w-40"
              />
              <Button
                type="submit"
                variant="primary"
                isLoading={isPlanningFefo}
                disabled={!fefoProductId}
              >
                Cek Urutan FEFO
              </Button>
            </form>

            {isPlanningFefo ? (
              <div className="mt-4">
                <InlineLoader label="Menghitung simulasi urutan FEFO..." />
              </div>
            ) : null}

            {fefoPlan ? (
              <div className="mt-5 flex flex-col gap-3">
                <Alert
                  tone={fefoPlan.can_fulfill ? "success" : "danger"}
                  title={
                    fefoPlan.can_fulfill
                      ? "Stok Layak Jual Mencukupi"
                      : `Stok Kurang ${fefoPlan.shortage_quantity} Unit`
                  }
                  message={`Total tersedia layak jual: ${formatNumber(fefoPlan.total_available_quantity)} unit dari permintaan ${formatNumber(fefoPlan.requested_quantity)} unit.`}
                />
                {fefoPlan.allocations.length > 0 ? (
                  <ol className="flex flex-col gap-2">
                    {fefoPlan.allocations.map((line, idx) => (
                      <li
                        key={line.batch_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle px-4 py-3 text-sm"
                      >
                        <div className="flex flex-wrap items-center gap-3">
                          <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-primary text-xs font-bold text-primary-foreground">
                            {idx + 1}
                          </span>
                          <span className="font-mono font-semibold">{line.batch_code}</span>
                          <DateTapeLabel expiryDate={line.expiry_date} />
                        </div>
                        <span className="tabular-nums font-semibold">
                          Ambil {line.allocated_quantity} (sisa {line.available_before} →{" "}
                          {line.remaining_after})
                        </span>
                      </li>
                    ))}
                  </ol>
                ) : null}
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      {tab === "recipes" ? <RecipesTab canManage={canManageRecipes} /> : null}
      {tab === "consumption" ? <ConsumptionTab canManage={canManage} /> : null}
      {tab === "waste" ? <WasteTab canManage={canRecordWaste} /> : null}
      {tab === "opname" ? (
        <StockCountTab canManage={canManage} canApprove={canApproveOpname} />
      ) : null}
      {tab === "procurement" ? <ProcurementTab canManage={canManage} /> : null}

      {/* Create Store-Owned Batch Modal */}
      <Modal
        open={batchModalOpen}
        onClose={() => setBatchModalOpen(false)}
        title="Catat Stok Milik Toko"
        description="Membuat batch milik toko baru dan mencatat mutasi stok masuk."
        footer={
          <>
            <Button variant="outline" onClick={() => setBatchModalOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isSubmittingBatch}
              disabled={!newProductId || (newExpStatus === "known" && !newExpDate)}
              onClick={() => void handleCreateBatch()}
            >
              Simpan Batch
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <Select
            label="Produk"
            required
            value={newProductId}
            onChange={(e) => setNewProductId(e.target.value)}
            placeholder="Pilih produk..."
            options={products.map((p) => ({ value: p.id, label: `${p.name} (${p.unit})` }))}
          />
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Input
              label="Jumlah Masuk"
              type="number"
              min="1"
              required
              value={newQty}
              onChange={(e) => setNewQty(e.target.value)}
            />
            <Input
              label="Harga Beli / Unit (Rp)"
              type="number"
              min="0"
              placeholder="Opsional (untuk COGS)"
              value={newUnitCost}
              onChange={(e) => setNewUnitCost(e.target.value)}
            />
          </div>
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Input
              label="Satuan Transaksi (Opsional)"
              placeholder="Contoh: kg, liter, dus (kosong = satuan katalog)"
              value={newUnit}
              onChange={(e) => setNewUnit(e.target.value)}
            />
            <Input
              label="Isi per Kemasan (Opsional)"
              type="number"
              min="1"
              placeholder="Wajib bila satuan kemasan → pcs/g"
              value={newPackSize}
              onChange={(e) => setNewPackSize(e.target.value)}
            />
          </div>
          <p className="text-[11px] text-text-muted">
            Konversi otomatis hanya untuk satuan kompatibel (g ↔ kg, ml ↔ l, pcs ↔ lusin). Massa ↔ volume membutuhkan densitas dan tidak dikonversi sepihak.
          </p>
          <Select
            label="Status Tanggal Kedaluwarsa"
            value={newExpStatus}
            onChange={(e) => setNewExpStatus(e.target.value as ExpirationStatus)}
            options={[
              { value: "known", label: "Tanggal Diketahui" },
              { value: "unknown_needs_inspection", label: "Belum Diketahui (Perlu Inspeksi)" },
              { value: "not_applicable", label: "Tidak Memiliki Kedaluwarsa" },
            ]}
          />
          {newExpStatus === "known" ? (
            <Input
              label="Tanggal Kedaluwarsa"
              type="date"
              required
              value={newExpDate}
              onChange={(e) => setNewExpDate(e.target.value)}
            />
          ) : null}
          <Textarea
            label="Catatan (Opsional)"
            value={newBatchNotes}
            onChange={(e) => setNewBatchNotes(e.target.value)}
          />
        </div>
      </Modal>

      {/* Inspect Expiry Modal */}
      <Modal
        open={Boolean(inspectBatch)}
        onClose={() => setInspectBatch(null)}
        title="Verifikasi Label Tanggal Kedaluwarsa"
        description={`Batch ${inspectBatch?.batch_code ?? ""} — ${inspectBatch?.product_name_snapshot ?? ""}`}
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setInspectBatch(null)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isInspecting}
              disabled={inspectStatus === "known" && !inspectDate}
              onClick={() => void handleInspectExpiry()}
            >
              Simpan Verifikasi
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <Select
            label="Hasil Pemeriksaan Label Fisik"
            value={inspectStatus}
            onChange={(e) => setInspectStatus(e.target.value as ExpirationStatus)}
            options={[
              { value: "known", label: "Tanggal Tertera pada Kemasan" },
              { value: "not_applicable", label: "Produk Tanpa Kedaluwarsa" },
            ]}
          />
          {inspectStatus === "known" ? (
            <Input
              label="Tanggal Kedaluwarsa"
              type="date"
              required
              value={inspectDate}
              onChange={(e) => setInspectDate(e.target.value)}
            />
          ) : null}
        </div>
      </Modal>

      {/* Stock Adjustment Modal */}
      {(() => {
        const parsedDelta = Number.parseInt(adjustQtyChange || "0", 10);
        const projectedAfter = (adjustBatch?.remaining_quantity ?? 0) + (Number.isFinite(parsedDelta) ? parsedDelta : 0);
        const badDeductionSign =
          DEDUCTION_REASONS.has(adjustReason) && (!Number.isFinite(parsedDelta) || parsedDelta >= 0);
        const badAdditionSign =
          ADDITION_REASONS.has(adjustReason) && (!Number.isFinite(parsedDelta) || parsedDelta <= 0);
        const wouldGoNegative = projectedAfter < 0;
        const adjustInvalid =
          !adjustQtyChange ||
          !Number.isFinite(parsedDelta) ||
          parsedDelta === 0 ||
          badDeductionSign ||
          badAdditionSign ||
          wouldGoNegative ||
          adjustDesc.trim().length < 3;
        return (
          <Modal
            open={Boolean(adjustBatch)}
            onClose={() => setAdjustBatch(null)}
            title="Penyesuaian Stok Beraudit"
            description={`${adjustBatch?.product_name_snapshot ?? ""} (${adjustBatch?.batch_code ?? ""}) · Sisa saat ini: ${adjustBatch?.remaining_quantity ?? 0} ${adjustBatch?.unit_snapshot ?? ""}`}
            footer={
              <>
                <Button variant="outline" onClick={() => setAdjustBatch(null)}>
                  Batal
                </Button>
                <Button
                  variant="primary"
                  disabled={adjustInvalid}
                  onClick={() => setConfirmAdjustOpen(true)}
                >
                  Tinjau &amp; Konfirmasi
                </Button>
              </>
            }
          >
            <div className="flex flex-col gap-3.5">
              <Select
                label="Jenis Penyesuaian"
                value={adjustReason}
                onChange={(e) => setAdjustReason(e.target.value as AdjustmentReason)}
                options={Object.entries(ADJUSTMENT_LABELS).map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
              <Input
                label="Perubahan Kuantitas (negatif untuk pengurangan)"
                type="number"
                required
                value={adjustQtyChange}
                onChange={(e) => setAdjustQtyChange(e.target.value)}
                helperText={`Pratinjau saldo: ${adjustBatch?.remaining_quantity ?? 0} → ${projectedAfter} ${adjustBatch?.unit_snapshot ?? ""}`}
              />
              {wouldGoNegative ? (
                <Alert
                  tone="danger"
                  title="Saldo Negatif Ditolak"
                  message="Perubahan ini menyebabkan sisa stok menjadi negatif dan ditolak oleh sistem."
                />
              ) : badDeductionSign ? (
                <Alert
                  tone="warning"
                  message="Alasan pengurangan/kerusakan mewajibkan angka negatif (mis. -2)."
                />
              ) : badAdditionSign ? (
                <Alert
                  tone="warning"
                  message="Alasan penambahan/retur pelanggan mewajibkan angka positif (mis. +2)."
                />
              ) : null}
              <Textarea
                label="Alasan Penyesuaian"
                required
                placeholder="Jelaskan kondisi fisik barang minimal 3 karakter untuk catatan audit..."
                value={adjustDesc}
                onChange={(e) => setAdjustDesc(e.target.value)}
              />
            </div>
          </Modal>
        );
      })()}

      <ConfirmationDialog
        open={confirmAdjustOpen}
        onClose={() => setConfirmAdjustOpen(false)}
        onConfirm={handleConfirmAdjustment}
        title="Konfirmasi Mutasi Stok?"
        description={`Catat ${ADJUSTMENT_LABELS[adjustReason]} sebesar ${adjustQtyChange} unit pada batch ${adjustBatch?.batch_code ?? ""}? Mutasi stok bersifat permanen di buku besar inventori.`}
        confirmLabel="Ya, Catat Mutasi"
        tone="danger"
        isLoading={isAdjusting}
      />

      {/* Batch Detail & Movement History Drawer */}
      <Drawer
        open={detailBatchOpen}
        onClose={() => setDetailBatchOpen(false)}
        title="Detail Batch Inventori"
        side="right"
      >
        {(() => {
          const active = detailBatchData ?? detailBatchPreview;
          if (!active) return null;
          const usedQty = Math.max(0, active.initial_quantity - active.remaining_quantity);
          return (
            <div className="flex flex-col gap-4">
              <div className="rounded-2xl border border-border bg-surface-subtle/70 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-xs font-semibold text-primary">
                    {active.batch_code}
                  </span>
                  <Badge tone={active.source_type === "consignment" ? "warning" : "info"}>
                    {active.source_type === "consignment" ? "Titipan Konsinyasi" : "Milik Toko"}
                  </Badge>
                </div>
                <p className="mt-1.5 text-base font-bold text-text-primary">
                  {active.product_name_snapshot}
                </p>
                <div className="mt-2.5">
                  <DateTapeLabel
                    expiryDate={active.expiry_date}
                    daysUntilExpiry={active.days_until_expiry}
                    expirationStatus={active.expiration_status}
                  />
                </div>
              </div>

              <div>
                <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">
                  Proporsi Kuantitas Batch ({formatNumber(active.initial_quantity)}{" "}
                  {active.unit_snapshot} awal)
                </p>
                <StackedProportionBar
                  segments={[
                    {
                      id: "remaining",
                      label: "Sisa Aktif",
                      value: active.remaining_quantity,
                      displayValue: `${formatNumber(active.remaining_quantity)} ${active.unit_snapshot}`,
                      color: active.is_allocatable
                        ? KULAKAN_COLORS.primary
                        : KULAKAN_COLORS.danger,
                    },
                    {
                      id: "used",
                      label: "Keluar / Terpakai",
                      value: usedQty,
                      displayValue: `${formatNumber(usedQty)} ${active.unit_snapshot}`,
                      color: KULAKAN_COLORS.secondary,
                    },
                  ]}
                />
              </div>

              <dl className="grid grid-cols-2 gap-2.5 rounded-2xl border border-border bg-surface p-3.5 text-xs">
                <div>
                  <dt className="text-text-muted">Status Batch</dt>
                  <dd className="mt-0.5 font-semibold text-text-primary">
                    {active.is_allocatable ? "Layak Jual (FEFO)" : active.status}
                  </dd>
                </div>
                <div>
                  <dt className="text-text-muted">Diterima Pada</dt>
                  <dd className="mt-0.5 font-semibold tabular-nums text-text-primary">
                    {formatDateTimeID(active.received_at)}
                  </dd>
                </div>
                <div>
                  <dt className="text-text-muted">Asal Pembelian / Sumber</dt>
                  <dd className="mt-0.5 font-semibold text-text-primary">
                    {active.purchase_number
                      ? `Pembelian ${active.purchase_number}`
                      : active.origin_classification
                        ? ORIGIN_LABELS[active.origin_classification].label
                        : active.source_type === "consignment"
                          ? "Konsinyasi"
                          : "Milik Toko"}
                  </dd>
                </div>
                <div>
                  <dt className="text-text-muted">Harga Beli &amp; Pemasok</dt>
                  <dd className="mt-0.5 font-semibold text-text-primary">
                    {active.unit_cost !== null && active.unit_cost !== undefined
                      ? `${formatCurrencyIDR(active.unit_cost)}/${active.unit_snapshot}`
                      : "Tidak tercatat"}
                    {active.supplier_name ? ` · ${active.supplier_name}` : ""}
                  </dd>
                </div>
                {active.transaction_unit && active.transaction_quantity ? (
                  <div className="col-span-2">
                    <dt className="text-text-muted">Konversi Satuan Transaksi → Dasar</dt>
                    <dd className="mt-0.5 font-mono text-text-primary">
                      {formatNumber(active.transaction_quantity)} {active.transaction_unit} &rarr;{" "}
                      {formatNumber(active.initial_quantity)} {active.unit_snapshot} (faktor{" "}
                      {active.unit_conversion_factor ?? "1"})
                    </dd>
                  </div>
                ) : null}
                {active.usage_recommendation ? (
                  <div className="col-span-2">
                    <dt className="text-text-muted">Rekomendasi Prioritas FEFO</dt>
                    <dd className="mt-0.5 text-text-secondary">{active.usage_recommendation}</dd>
                  </div>
                ) : null}
                {active.batch_reference ? (
                  <div className="col-span-2">
                    <dt className="text-text-muted">Referensi Batch</dt>
                    <dd className="mt-0.5 font-mono text-text-primary">{active.batch_reference}</dd>
                  </div>
                ) : null}
                {active.notes ? (
                  <div className="col-span-2">
                    <dt className="text-text-muted">Catatan</dt>
                    <dd className="mt-0.5 text-text-secondary">{active.notes}</dd>
                  </div>
                ) : null}
              </dl>

              <div>
                <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-text-muted">
                  <History className="h-3.5 w-3.5" aria-hidden="true" />
                  Riwayat Mutasi Batch
                </p>
                {isLoadingBatchDetail ? (
                  <div className="flex flex-col gap-2">
                    <Skeleton className="h-14 rounded-2xl" />
                    <Skeleton className="h-14 rounded-2xl" />
                  </div>
                ) : batchDetailError ? (
                  <Alert tone="warning" message={batchDetailError} />
                ) : !detailBatchData || detailBatchData.movements.length === 0 ? (
                  <p className="rounded-2xl border border-dashed border-border bg-surface-subtle/60 px-3.5 py-3 text-xs text-text-muted">
                    Belum ada riwayat mutasi tercatat pada batch ini.
                  </p>
                ) : (
                  <ul className="flex flex-col gap-2">
                    {detailBatchData.movements.map((mov) => (
                      <li
                        key={mov.id}
                        className="rounded-2xl border border-border bg-surface p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <Badge tone={mov.quantity_change < 0 ? "warning" : "success"}>
                            {MOVEMENT_LABELS[mov.movement_type] ?? mov.movement_type}
                          </Badge>
                          <span
                            className={`font-bold tabular-nums ${
                              mov.quantity_change < 0 ? "text-danger" : "text-success"
                            }`}
                          >
                            {mov.quantity_change > 0
                              ? `+${mov.quantity_change}`
                              : mov.quantity_change}{" "}
                            {active.unit_snapshot}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] tabular-nums text-text-muted">
                          Stok: {mov.quantity_before} &rarr; {mov.quantity_after} &middot;{" "}
                          {formatDateTimeID(mov.created_at)}
                        </p>
                        {mov.description ? (
                          <p className="mt-1 text-text-secondary">{mov.description}</p>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          );
        })()}
      </Drawer>
    </div>
  );
}
