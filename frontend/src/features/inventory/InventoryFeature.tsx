"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowLeft,
  CalendarCheck,
  Eye,
  History,
  Layers,
  Plus,
  RefreshCw,
  SlidersHorizontal,
} from "lucide-react";
import { dashboardService, inventoryService, productService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { KULAKAN_CHART_COLORS as KULAKAN_COLORS } from "@/styles/tokens";
import { ApiClientError } from "@/types/api";
import type { DashboardInventoryMetrics } from "@/types/dashboard";
import type {
  AdjustmentReason,
  BatchSourceType,
  BatchStatus,
  ExpirationStatus,
  FEFOPlanResponse,
  InventoryBatchDetailResponse,
  InventoryBatchItem,
  StockMovementItem,
} from "@/types/inventory";
import type { ProductItem } from "@/types/product";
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
import { DateTapeLabel } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  DataTable,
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
} from "@/components/ui";

type InventoryTab = "batches" | "expiry" | "movements" | "fefo";

const ADJUSTMENT_LABELS: Record<AdjustmentReason, string> = {
  damaged: "Barang Rusak",
  supplier_return: "Retur ke Pemasok",
  customer_return: "Retur dari Pelanggan",
  expired: "Barang Kedaluwarsa",
  physical_correction: "Koreksi Stok Fisik",
};

const MOVEMENT_LABELS: Record<string, string> = {
  stock_in: "Stok Masuk",
  stock_out: "Stok Keluar",
  sale_deduction: "Penjualan POS",
  damaged: "Rusak",
  supplier_return: "Retur Pemasok",
  customer_return: "Retur Pelanggan",
  expired: "Kedaluwarsa",
  physical_correction: "Koreksi Fisik",
};

export function InventoryFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canManage = hasPermission(user, "inventory:manage");

  const [tab, setTab] = React.useState<InventoryTab>("batches");
  const [sourceFilter, setSourceFilter] = React.useState<"" | BatchSourceType>("");
  const [statusFilter, setStatusFilter] = React.useState<"" | BatchStatus>("");
  const [productFilter, setProductFilter] = React.useState("");
  const [offset, setOffset] = React.useState(0);

  const [metrics, setMetrics] = React.useState<DashboardInventoryMetrics | null>(null);
  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [batches, setBatches] = React.useState<InventoryBatchItem[]>([]);
  const [batchTotal, setBatchTotal] = React.useState(0);
  const [nearBatches, setNearBatches] = React.useState<InventoryBatchItem[]>([]);
  const [expiredBatches, setExpiredBatches] = React.useState<InventoryBatchItem[]>([]);
  const [movements, setMovements] = React.useState<StockMovementItem[]>([]);
  const [movementTotal, setMovementTotal] = React.useState(0);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Create store-owned batch modal
  const [batchModalOpen, setBatchModalOpen] = React.useState(false);
  const [newProductId, setNewProductId] = React.useState("");
  const [newQty, setNewQty] = React.useState("10");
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

      if (tab === "batches") {
        const [invDash, prodRes, res] = await Promise.all([
          invDashPromise,
          productsPromise,
          inventoryService.listBatches({
            product_id: productFilter || undefined,
            source_type: sourceFilter || undefined,
            status: statusFilter || undefined,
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
        setBatches(res.items);
        setBatchTotal(res.total);
      } else if (tab === "expiry") {
        const [invDash, prodRes, near, exp] = await Promise.all([
          invDashPromise,
          productsPromise,
          inventoryService.listNearExpiry({ limit: 50, offset: 0 }),
          inventoryService.listExpired({ limit: 50, offset: 0 }),
        ]);
        if (invDash) setMetrics(invDash.metrics);
        if (prodRes) {
          productsLoadedRef.current = true;
          setProducts(prodRes.items);
        }
        setNearBatches(near.items);
        setExpiredBatches(exp.items);
      } else if (tab === "movements") {
        const [invDash, prodRes, mov] = await Promise.all([
          invDashPromise,
          productsPromise,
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
        setMovements(mov.items);
        setMovementTotal(mov.total);
      } else {
        const [invDash, prodRes] = await Promise.all([invDashPromise, productsPromise]);
        if (invDash) setMetrics(invDash.metrics);
        if (prodRes) {
          productsLoadedRef.current = true;
          setProducts(prodRes.items);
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
  }, [tab, sourceFilter, statusFilter, productFilter, offset]);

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

  const batchColumns: DataTableColumn<InventoryBatchItem>[] = [
    {
      key: "batch",
      header: "Produk & Batch",
      render: (row) => (
        <div>
          <p className="font-semibold text-text-primary">{row.product_name_snapshot}</p>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-xs text-text-muted">{row.batch_code}</span>
            <Badge tone={row.source_type === "consignment" ? "warning" : "info"}>
              {row.source_type === "consignment" ? "Konsinyasi" : "Milik Toko"}
            </Badge>
          </div>
        </div>
      ),
    },
    {
      key: "expiry",
      header: "Label Tanggal (FEFO)",
      render: (row) => (
        <DateTapeLabel
          expiryDate={row.expiry_date}
          daysUntilExpiry={row.days_until_expiry}
          expirationStatus={row.expiration_status}
        />
      ),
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
        </span>
      ),
    },
    {
      key: "before_after",
      header: "Sebelum → Sesudah",
      numeric: true,
      render: (row) => (
        <span className="text-xs text-text-secondary">
          {row.quantity_before} → <strong className="text-text-primary">{row.quantity_after}</strong>
        </span>
      ),
    },
    {
      key: "desc",
      header: "Keterangan",
      render: (row) => (
        <span className="text-xs text-text-secondary">{row.description ?? row.reason ?? "-"}</span>
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Inventori & FEFO"
        description="Pantau stok per batch berdasarkan urutan First Expired First Out (FEFO), periksa kedaluwarsa, dan catat penyesuaian stok beraudit."
        breadcrumbs={[
          { label: "Kulakan" },
          { label: "Produk dan Inventori", href: "/products" },
          { label: "Inventori & FEFO" },
        ]}
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href="/products">
              <Button variant="outline" size="sm" leftIcon={<ArrowLeft className="h-4 w-4" />}>
                Katalog Produk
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
                Catat Stok Milik Toko
              </Button>
            ) : null}
          </div>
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

      {/* Material You Pill Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" aria-label="Tampilan inventori" className="flex flex-wrap gap-1.5">
          {(
            [
              ["batches", "Daftar Batch (FEFO)"],
              ["expiry", "Mendekati & Lewat Tanggal"],
              ["movements", "Riwayat Mutasi"],
              ["fefo", "Cek Alokasi FEFO"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => {
                setTab(key);
                setOffset(0);
              }}
              className={`min-h-10 rounded-full px-4 text-sm font-medium transition-all cursor-pointer ${
                tab === key
                  ? "bg-primary text-primary-foreground shadow-xs"
                  : "bg-surface text-text-secondary border border-border hover:bg-primary-soft hover:text-primary"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <Button
          variant="ghost"
          size="sm"
          onClick={() => void loadData()}
          leftIcon={<RefreshCw className="h-4 w-4" />}
        >
          Muat Ulang
        </Button>
      </div>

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
          <FilterBar>
            <Select
              aria-label="Filter produk"
              value={productFilter}
              onChange={(e) => {
                setProductFilter(e.target.value);
                setOffset(0);
              }}
              options={[
                { value: "", label: "Semua Produk" },
                ...products.map((p) => ({ value: p.id, label: p.name })),
              ]}
              containerClassName="w-full sm:min-w-[14rem] sm:flex-1"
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
              containerClassName="w-full sm:min-w-[12rem] sm:flex-1"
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
              containerClassName="w-full sm:min-w-[12rem] sm:flex-1"
            />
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
                description="Catat penerimaan konsinyasi atau tambah batch stok milik toko."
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

      {tab === "expiry" ? (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-stretch">
          <Card className="flex flex-col">
            <CardHeader>
              <CardTitle>
                Sudah Kedaluwarsa{isLoading && expiredBatches.length === 0 ? "" : ` (${expiredBatches.length})`}
              </CardTitle>
              <CardDescription>
                Diblokir otomatis dari penjualan POS. Lakukan penyesuaian barang kedaluwarsa.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-1 flex-col">
              {isLoading && expiredBatches.length === 0 ? (
                <div
                  role="status"
                  aria-label="Memuat batch kedaluwarsa..."
                  className="flex flex-col gap-3"
                >
                  {Array.from({ length: 3 }).map((_, idx) => (
                    <div key={idx} className="flex items-center justify-between gap-2 py-2">
                      <div className="space-y-1.5">
                        <Skeleton className="h-4 w-40 rounded-md" />
                        <Skeleton className="h-5 w-28 rounded-full" />
                      </div>
                      <Skeleton className="h-4 w-16 rounded-md" />
                    </div>
                  ))}
                  <span className="sr-only">Memuat batch kedaluwarsa...</span>
                </div>
              ) : expiredBatches.length === 0 ? (
                <EmptyState
                  title="Tidak ada batch kedaluwarsa"
                  description="Semua stok dengan sisa > 0 masih dalam tanggal aman."
                  className="flex-1"
                />
              ) : (
                <ul className="divide-y divide-border">
                  {expiredBatches.map((b) => (
                    <li key={b.id} className="flex items-center justify-between gap-2 py-3">
                      <div>
                        <p className="text-sm font-semibold">{b.product_name_snapshot}</p>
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
                Mendekati Kedaluwarsa{isLoading && nearBatches.length === 0 ? "" : ` (${nearBatches.length})`}
              </CardTitle>
              <CardDescription>
                Prioritas penjualan pertama berdasarkan mesin FEFO backend.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-1 flex-col">
              {isLoading && nearBatches.length === 0 ? (
                <div
                  role="status"
                  aria-label="Memuat batch mendekati kedaluwarsa..."
                  className="flex flex-col gap-3"
                >
                  {Array.from({ length: 3 }).map((_, idx) => (
                    <div key={idx} className="flex items-center justify-between gap-2 py-2">
                      <div className="space-y-1.5">
                        <Skeleton className="h-4 w-40 rounded-md" />
                        <Skeleton className="h-5 w-28 rounded-full" />
                      </div>
                      <Skeleton className="h-4 w-16 rounded-md" />
                    </div>
                  ))}
                  <span className="sr-only">Memuat batch mendekati kedaluwarsa...</span>
                </div>
              ) : nearBatches.length === 0 ? (
                <EmptyState
                  title="Tidak ada batch mendekati kedaluwarsa"
                  description="Belum ada batch dalam rentang hari peringatan toko."
                  className="flex-1"
                />
              ) : (
                <ul className="divide-y divide-border">
                  {nearBatches.map((b) => (
                    <li key={b.id} className="flex items-center justify-between gap-2 py-3">
                      <div>
                        <p className="text-sm font-semibold">{b.product_name_snapshot}</p>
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
        </div>
      ) : null}

      {tab === "movements" ? (
        <>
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
        </>
      ) : null}

      {tab === "fefo" ? (
        <Card>
          <CardHeader>
            <CardTitle>Simulasi Urutan Pengambilan FEFO (Read-Only)</CardTitle>
            <CardDescription>
              Melihat batch mana yang akan diprioritaskan backend tanpa mengurangi stok.
            </CardDescription>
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
      <Modal
        open={Boolean(adjustBatch)}
        onClose={() => setAdjustBatch(null)}
        title="Penyesuaian Stok Beraudit"
        description={`${adjustBatch?.product_name_snapshot ?? ""} (${adjustBatch?.batch_code ?? ""}) · Sisa saat ini: ${adjustBatch?.remaining_quantity ?? 0}`}
        footer={
          <>
            <Button variant="outline" onClick={() => setAdjustBatch(null)}>
              Batal
            </Button>
            <Button
              variant="primary"
              disabled={!adjustQtyChange || Number(adjustQtyChange) === 0 || !adjustDesc.trim()}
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
            helperText="Contoh: -2 untuk mengurangi 2 unit rusak/kedaluwarsa, atau +3 untuk koreksi tambah."
          />
          <Textarea
            label="Alasan Penyesuaian"
            required
            placeholder="Jelaskan kondisi fisik barang untuk catatan audit..."
            value={adjustDesc}
            onChange={(e) => setAdjustDesc(e.target.value)}
          />
        </div>
      </Modal>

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
