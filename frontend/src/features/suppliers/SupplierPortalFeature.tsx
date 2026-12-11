"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  Boxes,
  Calendar,
  Check,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Copy,
  Download,
  FileText,
  FlaskConical,
  HandCoins,
  Link2,
  MapPin,
  Package,
  PackageCheck,
  Phone,
  Plus,
  Printer,
  QrCode,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Store,
  Trash2,
  TrendingUp,
  Truck,
  User,
  X,
} from "lucide-react";
import { supplierService } from "@/services";
import { setAccessToken } from "@/lib/auth/session-store";
import type { ShipmentRecord } from "@/types/shipment";
import {
  useSupplierPortalNav,
  type SupplierPortalSection,
} from "@/components/layout/SupplierPortalShell";
import { SupplierProductDetailDrawer } from "@/features/suppliers/SupplierProductDetailDrawer";
import { AccountProfileSection } from "@/features/account/AccountProfileSection";
import {
  publishUnreadCount,
  registerUnreadCountProvider,
} from "@/lib/notifications/unreadSync";
import { cn } from "@/lib/utils/cn";
import { formatDateID, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type {
  CooperationStatus,
  SupplierPartnerItem,
  SupplierPortalActivityItem,
  SupplierPortalActivityType,
  SupplierPortalAgreementItem,
  SupplierPortalBatchItem,
  SupplierPortalOverviewResponse,
  SupplierPortalPeriodPreset,
  SupplierPortalProductItem,
  SupplierPortalSettlementItem,
  SupplierQRResponse,
} from "@/types/supplier";
import {
  Alert,
  EmptyState,
  ErrorState,
  InlineLoader,
  SupplierPortalSkeleton,
} from "@/components/feedback";
import { CurrencyDisplay, DateTapeLabel } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  DataTable,
  Input,
  Select,
  StatusBadge,
  Textarea,
  type DataTableColumn,
} from "@/components/ui";

const PERIOD_OPTIONS: readonly { value: SupplierPortalPeriodPreset; label: string }[] = [
  { value: "today", label: "Hari Ini" },
  { value: "last_7_days", label: "7 Hari" },
  { value: "current_month", label: "Bulan Ini" },
  { value: "current_year", label: "Tahun Ini" },
  { value: "custom", label: "Rentang Khusus" },
];

type BatchFilterMode = "all" | "active" | "expiring" | "expired" | "depleted";

const BATCH_FILTER_OPTIONS: readonly { value: BatchFilterMode; label: string }[] = [
  { value: "all", label: "Semua" },
  { value: "active", label: "Aktif" },
  { value: "expiring", label: "Segera Expired" },
  { value: "expired", label: "Kedaluwarsa" },
  { value: "depleted", label: "Habis" },
];

const COOPERATION_META: Record<
  CooperationStatus,
  { label: string; tone: "success" | "warning" | "neutral" }
> = {
  active: { label: "Kemitraan Aktif", tone: "success" },
  suspended: { label: "Ditangguhkan", tone: "warning" },
  inactive: { label: "Nonaktif", tone: "neutral" },
};

const SETTLEMENT_STATUS_META: Record<
  string,
  { label: string; tone: "success" | "info" | "warning" | "danger" | "neutral" }
> = {
  ready_for_settlement: { label: "Siap Dibayar", tone: "info" },
  settled: { label: "Sudah Dibayar", tone: "success" },
  disputed: { label: "Dispute", tone: "danger" },
  approved: { label: "Disetujui", tone: "info" },
};

const ACTIVITY_META: Record<
  SupplierPortalActivityType,
  { label: string; tone: "success" | "info" | "warning" | "danger" | "neutral"; icon: typeof Package }
> = {
  receipt_confirmed: { label: "Barang Masuk", tone: "success", icon: ClipboardCheck },
  sale_verified: { label: "Terjual", tone: "info", icon: TrendingUp },
  supplier_return: { label: "Retur", tone: "warning", icon: RotateCcw },
  damaged: { label: "Rusak", tone: "danger", icon: AlertTriangle },
  expired: { label: "Kedaluwarsa", tone: "danger", icon: Clock },
  stock_adjustment: { label: "Penyesuaian", tone: "neutral", icon: Boxes },
  settlement_approved: { label: "Bagi Hasil Disetujui", tone: "info", icon: FileText },
  settlement_paid: { label: "Bagi Hasil Dibayar", tone: "success", icon: CheckCircle2 },
  settlement_disputed: { label: "Bagi Hasil Dispute", tone: "danger", icon: AlertTriangle },
};

const POLICY_LABELS: Record<string, string> = {
  supplier_borne: "Ditanggung Pemasok",
  store_borne: "Ditanggung Toko",
  shared_pro_rata: "Dibagi Proporsional",
  shared: "Dibagi Bersama",
  net_after_discount: "Dihitung dari Harga Setelah Diskon",
  gross_before_discount: "Dihitung dari Harga Sebelum Diskon",
  returnable: "Dapat Diretur ke Pemasok",
  non_returnable: "Tidak Dapat Diretur",
};

function formatPolicyLabel(value: string): string {
  if (!value) return "-";
  const mapped = POLICY_LABELS[value.toLowerCase()];
  if (mapped) return mapped;
  return value
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function isBatchExpiring(batch: SupplierPortalBatchItem): boolean {
  return (
    batch.remaining_quantity > 0 &&
    (batch.expiry_state === "expiring_soon" ||
      batch.expiry_state === "near_expiry" ||
      batch.expiry_state === "warning")
  );
}

function isBatchExpired(batch: SupplierPortalBatchItem): boolean {
  return batch.expiry_state === "expired" || batch.status === "expired";
}

function isBatchDepleted(batch: SupplierPortalBatchItem): boolean {
  return batch.remaining_quantity <= 0 && !isBatchExpired(batch);
}

function formatExpiryShort(product: SupplierPortalProductItem): {
  text: string;
  tone: "danger" | "warning" | "neutral" | "success";
} | null {
  if (!product.nearest_expiry_date) return null;
  if (product.nearest_expiry_state === "expired") {
    return { text: `Exp ${formatDateID(product.nearest_expiry_date)}`, tone: "danger" };
  }
  if (
    product.days_until_nearest_expiry !== null &&
    product.days_until_nearest_expiry <= 7
  ) {
    return {
      text:
        product.days_until_nearest_expiry <= 0
          ? "Expired hari ini"
          : `Exp ${product.days_until_nearest_expiry} hari lagi`,
      tone: "warning",
    };
  }
  return { text: `Exp ${formatDateID(product.nearest_expiry_date)}`, tone: "neutral" };
}

/**
 * Isolated, Mobile-First 6-Section Supplier Tracking Portal (Phase 13 — Subphase 13.4–13.7).
 *
 * Strictly scoped to `/api/v1/suppliers/me/portal` & `/api/v1/suppliers/me/products/{id}`
 * with read-only transparency: NEVER exposes other suppliers, store-wide revenue/profit,
 * expenses, customer payment breakdowns, or internal administrative controls.
 */
export function SupplierPortalFeature() {
  const { activeSection, setActiveSection } = useSupplierPortalNav();

  const [period, setPeriod] = React.useState<SupplierPortalPeriodPreset>("current_month");
  const [draftStartDate, setDraftStartDate] = React.useState("");
  const [draftEndDate, setDraftEndDate] = React.useState("");
  const [appliedStartDate, setAppliedStartDate] = React.useState("");
  const [appliedEndDate, setAppliedEndDate] = React.useState("");
  const [customDateError, setCustomDateError] = React.useState<string | null>(null);

  const [data, setData] = React.useState<SupplierPortalOverviewResponse | null>(null);
  const [shipments, setShipments] = React.useState<ShipmentRecord[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [isRefreshing, setIsRefreshing] = React.useState(false);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const [productQuery, setProductQuery] = React.useState("");
  const [receiptQuery, setReceiptQuery] = React.useState("");
  const [batchFilter, setBatchFilter] = React.useState<BatchFilterMode>("all");
  const [selectedProduct, setSelectedProduct] =
    React.useState<SupplierPortalProductItem | null>(null);

  // Lazy-loaded Supplier QR card on section 06 (`profil-qr`)
  const [qrData, setQrData] = React.useState<SupplierQRResponse | null>(null);
  const [qrLoading, setQrLoading] = React.useState(false);
  const [qrError, setQrError] = React.useState<string | null>(null);
  const [copiedKey, setCopiedKey] = React.useState<"link" | "payload" | "batchLink" | null>(null);

  // Web Fallback Shipment Submission modal (Phase R5.1)
  const [shipmentModalOpen, setShipmentModalOpen] = React.useState(false);
  const [shipmentRows, setShipmentRows] = React.useState<
    Array<{ product_id: string; product_name: string; quantity: string; unit: string }>
  >([{ product_id: "", product_name: "", quantity: "1", unit: "pcs" }]);
  const [shipmentNotes, setShipmentNotes] = React.useState("");
  const [shipmentSubmitting, setShipmentSubmitting] = React.useState(false);
  const [shipmentError, setShipmentError] = React.useState<string | null>(null);
  const [createdShipment, setCreatedShipment] = React.useState<ShipmentRecord | null>(null);

  // Self-service Settlement Dispute modal (Phase R5.1)
  const [disputeTarget, setDisputeTarget] = React.useState<SupplierPortalSettlementItem | null>(
    null,
  );
  const [disputeReason, setDisputeReason] = React.useState("");
  const [disputeSubmitting, setDisputeSubmitting] = React.useState(false);
  const [disputeError, setDisputeError] = React.useState<string | null>(null);
  const [disputeSuccessMsg, setDisputeSuccessMsg] = React.useState<string | null>(null);

  // Optional Multi-UMKM Partner Token Join & Switcher
  const [partners, setPartners] = React.useState<SupplierPartnerItem[]>([]);
  const [activePartnerStoreId, setActivePartnerStoreId] = React.useState<string | null>(null);
  const [isSwitchingPartner, setIsSwitchingPartner] = React.useState(false);
  const [joinModalOpen, setJoinModalOpen] = React.useState(false);
  const [joinTokenInput, setJoinTokenInput] = React.useState("");
  const [joinSubmitting, setJoinSubmitting] = React.useState(false);
  const [joinError, setJoinError] = React.useState<string | null>(null);
  const [joinSuccessMsg, setJoinSuccessMsg] = React.useState<string | null>(null);

  React.useEffect(() => {
    return registerUnreadCountProvider();
  }, []);

  const loadPortal = React.useCallback(
    async (opts?: { silent?: boolean }) => {
      if (period === "custom" && (!appliedStartDate || !appliedEndDate)) {
        return;
      }
      if (opts?.silent) {
        setIsRefreshing(true);
      } else {
        setIsLoading(true);
      }
      setError(null);
      try {
        const [res, shipmentsRes, partnersRes] = await Promise.all([
          supplierService.getMyPortalOverview({
            period,
            ...(period === "custom"
              ? { start_date: appliedStartDate, end_date: appliedEndDate }
              : {}),
          }),
          typeof supplierService.listMyShipments === "function"
            ? supplierService.listMyShipments({ limit: 25 }).catch(() => null)
            : Promise.resolve(null),
          typeof supplierService.listMyUmkmPartners === "function"
            ? supplierService.listMyUmkmPartners().catch(() => null)
            : Promise.resolve(null),
        ]);
        setData(res);
        setShipments(shipmentsRes?.items ?? []);
        if (partnersRes) {
          setPartners(partnersRes.items);
          setActivePartnerStoreId(partnersRes.active_store_id);
        }
        publishUnreadCount(res.unread_notifications_count);
        setDraftStartDate((prev) => prev || res.period_start);
        setDraftEndDate((prev) => prev || res.period_end);
      } catch (err) {
        setError(
          err instanceof ApiClientError
            ? err
            : new ApiClientError({
                status: 0,
                code: "UNKNOWN",
                userTitle: "Gagal memuat Portal Pemasok",
                userMessage: "Data barang titipan Anda belum dapat dimuat saat ini.",
                nextStep: "Coba muat ulang kembali beberapa saat lagi.",
                isRetryable: true,
              }),
        );
      } finally {
        setIsLoading(false);
        setIsRefreshing(false);
      }
    },
    [period, appliedStartDate, appliedEndDate],
  );

  React.useEffect(() => {
    void loadPortal({ silent: Boolean(data) });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [period, appliedStartDate, appliedEndDate]);

  // Lazy-load QR image only when `profil-qr` tab is active and supplier has an active QR
  const supplierId = data?.profile.supplier_id ?? null;
  const qrIsActive = data?.profile.qr_is_active ?? false;
  const hasQrIdentity = data?.profile.has_qr_identity ?? false;

  const loadMyQr = React.useCallback(async () => {
    if (!supplierId || !hasQrIdentity || !qrIsActive) {
      setQrData(null);
      setQrError(null);
      return;
    }
    setQrLoading(true);
    setQrError(null);
    try {
      const res = await supplierService.getSupplierQR(supplierId);
      setQrData(res);
    } catch (err) {
      setQrError(
        err instanceof ApiClientError
          ? err.userMessage
          : "Kartu QR identitas belum dapat dimuat saat ini.",
      );
    } finally {
      setQrLoading(false);
    }
  }, [supplierId, hasQrIdentity, qrIsActive]);

  React.useEffect(() => {
    if (activeSection !== "profil-qr") return;
    if (!supplierId || !hasQrIdentity || !qrIsActive) return;
    if (qrData && qrData.supplier_id === supplierId) return;
    void loadMyQr();
  }, [activeSection, supplierId, hasQrIdentity, qrIsActive, qrData, loadMyQr]);

  const handleSelectPeriod = (nextPeriod: SupplierPortalPeriodPreset) => {
    setCustomDateError(null);
    if (nextPeriod === "custom") {
      const fallbackStart = draftStartDate || data?.period_start || "";
      const fallbackEnd = draftEndDate || data?.period_end || "";
      setDraftStartDate(fallbackStart);
      setDraftEndDate(fallbackEnd);
      setPeriod("custom");
      if (fallbackStart && fallbackEnd && !appliedStartDate && !appliedEndDate) {
        setAppliedStartDate(fallbackStart);
        setAppliedEndDate(fallbackEnd);
      }
      return;
    }
    setPeriod(nextPeriod);
  };

  const handleApplyCustomRange = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!draftStartDate || !draftEndDate) {
      setCustomDateError("Pilih tanggal mulai dan tanggal akhir terlebih dahulu.");
      return;
    }
    if (draftStartDate > draftEndDate) {
      setCustomDateError("Tanggal mulai tidak boleh melebihi tanggal akhir.");
      return;
    }
    setCustomDateError(null);
    setAppliedStartDate(draftStartDate);
    setAppliedEndDate(draftEndDate);
    if (period === "custom" && draftStartDate === appliedStartDate && draftEndDate === appliedEndDate) {
      void loadPortal({ silent: true });
    }
  };

  const handleCopyText = async (key: "link" | "payload", value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((current) => (current === key ? null : current));
      }, 2400);
    } catch {
      // Clipboard blocked in non-HTTPS or headless browsers; silently ignore
    }
  };

  const filteredProducts = React.useMemo(() => {
    const items = data?.products ?? [];
    const q = productQuery.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.product_name.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q) ||
        item.unit.toLowerCase().includes(q),
    );
  }, [data?.products, productQuery]);

  const filteredReceipts = React.useMemo(() => {
    const items = data?.receipts ?? [];
    const q = receiptQuery.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (rec) =>
        rec.receipt_number.toLowerCase().includes(q) ||
        (rec.agreement_number?.toLowerCase().includes(q) ?? false) ||
        rec.items.some((line) => line.product_name.toLowerCase().includes(q)),
    );
  }, [data?.receipts, receiptQuery]);

  const filteredBatches = React.useMemo(() => {
    const items = data?.batches ?? [];
    switch (batchFilter) {
      case "active":
        return items.filter(
          (b) => b.remaining_quantity > 0 && !isBatchExpired(b),
        );
      case "expiring":
        return items.filter(isBatchExpiring);
      case "expired":
        return items.filter(isBatchExpired);
      case "depleted":
        return items.filter(isBatchDepleted);
      default:
        return items;
    }
  }, [data?.batches, batchFilter]);

  const activeBatchCount = React.useMemo(
    () =>
      (data?.batches ?? []).filter(
        (b) => b.remaining_quantity > 0 && !isBatchExpired(b),
      ).length,
    [data?.batches],
  );

  const qrPortalUrl = React.useMemo(() => {
    if (!qrData) return "";
    const origin = typeof window !== "undefined" ? window.location.origin : "";
    return `${origin}/supplier-portal/qr?code=${encodeURIComponent(qrData.payload)}`;
  }, [qrData]);

  const settlementColumns: DataTableColumn<SupplierPortalSettlementItem>[] = React.useMemo(
    () => [
      {
        key: "statement",
        header: "Statement",
        render: (row) => (
          <div>
            <p className="font-mono text-xs font-bold text-text-primary sm:text-sm">
              {row.statement_number}
            </p>
            <p className="text-[11px] text-text-muted">
              {formatDateID(row.period_start)} – {formatDateID(row.period_end)}
            </p>
          </div>
        ),
      },
      {
        key: "units",
        header: "Unit",
        numeric: true,
        render: (row) => (
          <div className="text-right text-xs tabular-nums">
            <p className="font-semibold text-text-primary">
              {formatNumber(row.consignment_units_sold)} terjual
            </p>
            {row.consignment_units_returned > 0 || row.consignment_units_damaged > 0 ? (
              <p className="text-[10px] text-text-muted">
                Rtr {row.consignment_units_returned} &middot; Rsk {row.consignment_units_damaged}
              </p>
            ) : null}
          </div>
        ),
      },
      {
        key: "net",
        header: "Penjualan Bersih",
        numeric: true,
        render: (row) => (
          <span className="text-xs tabular-nums text-text-secondary sm:text-sm">
            <CurrencyDisplay amount={row.net_consignment_sales} />
          </span>
        ),
      },
      {
        key: "entitlement",
        header: "Hak Bagi Hasil Anda",
        numeric: true,
        render: (row) => (
          <span className="text-xs font-bold tabular-nums text-text-primary sm:text-sm">
            <CurrencyDisplay amount={row.supplier_entitlement_amount} />
          </span>
        ),
      },
      {
        key: "status",
        header: "Status",
        render: (row) => {
          const meta = SETTLEMENT_STATUS_META[row.status] ?? {
            label: row.status,
            tone: "neutral" as const,
          };
          return (
            <div className="flex flex-col items-start gap-1">
              <StatusBadge tone={meta.tone} label={meta.label} />
              {row.settled_at ? (
                <span className="text-[10px] text-text-muted">
                  {formatDateID(row.settled_at)}
                  {row.settlement_method ? ` · ${row.settlement_method}` : ""}
                  {row.settlement_reference ? ` · ${row.settlement_reference}` : ""}
                </span>
              ) : null}
              {row.status === "ready_for_settlement" ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setDisputeTarget(row);
                    setDisputeReason("");
                    setDisputeError(null);
                  }}
                  className="mt-1 h-auto px-2 py-1 text-[11px] text-warning hover:bg-warning/10"
                >
                  Ajukan Sanggahan
                </Button>
              ) : null}
            </div>
          );
        },
      },
    ],
    [],
  );

  if (isLoading && !data) {
    return <SupplierPortalSkeleton />;
  }

  if (error && !data) {
    return (
      <ErrorState
        title={error.userTitle}
        description={error.userMessage}
        onRetry={() => void loadPortal()}
      />
    );
  }

  if (!data) {
    return null;
  }

  const { profile, kpis } = data;
  const coopMeta = COOPERATION_META[profile.cooperation_status] ?? {
    label: profile.cooperation_status,
    tone: "neutral" as const,
  };

  const jumpTo = (section: SupplierPortalSection) => setActiveSection(section);

  return (
    <div className="flex flex-col gap-5">
      {/* Compact Supplier Identity Header */}
      <section
        aria-label="Identitas mitra pemasok"
        className="rounded-3xl border border-border bg-surface p-4 shadow-[var(--shadow-xs)] sm:p-5"
      >
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-surface-subtle px-2.5 py-0.5 font-mono text-[11px] font-semibold text-text-secondary">
                {profile.supplier_code}
              </span>
              <StatusBadge tone={coopMeta.tone} label={coopMeta.label} />
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border bg-surface-subtle px-2 py-0.5 text-[11px] font-medium text-text-muted">
                <ShieldCheck className="h-3 w-3 text-primary" aria-hidden="true" />
                Baca-Saja
              </span>
            </div>
            <h1 className="mt-2 truncate text-xl font-bold tracking-tight text-text-primary sm:text-2xl">
              {profile.name}
            </h1>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-text-secondary">
              <span className="inline-flex items-center gap-1.5">
                <Store className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                <span className="font-medium text-text-primary">{profile.store_name}</span>
              </span>
              <span className="text-border" aria-hidden="true">
                &bull;
              </span>
              <span>
                Data diperbarui {formatDateTimeID(data.generated_at)}
              </span>
            </p>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2 print:hidden">
            {partners.length > 1 ? (
              <Select
                aria-label="Pilih mitra UMKM aktif"
                value={activePartnerStoreId ?? ""}
                disabled={isSwitchingPartner}
                onChange={(e) => {
                  const nextId = e.target.value;
                  if (!nextId || nextId === activePartnerStoreId) return;
                  void (async () => {
                    setIsSwitchingPartner(true);
                    try {
                      const switched = await supplierService.switchActiveUmkmPartner(nextId);
                      setAccessToken(switched.access_token, switched.expires_in);
                      setPartners(switched.partners);
                      setActivePartnerStoreId(switched.active_store_id);
                      setQrData(null);
                      await loadPortal({ silent: true });
                    } finally {
                      setIsSwitchingPartner(false);
                    }
                  })();
                }}
                options={partners.map((p) => ({
                  value: p.store_id,
                  label: p.store_name,
                }))}
                containerClassName="w-44"
              />
            ) : null}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setJoinTokenInput("");
                setJoinError(null);
                setJoinModalOpen(true);
              }}
              leftIcon={<Plus className="h-3.5 w-3.5" />}
              className="shrink-0 whitespace-nowrap"
            >
              Mitra UMKM
            </Button>
            <button
              type="button"
              onClick={() => jumpTo("profil-qr")}
              className={cn(
                "inline-flex min-h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer",
                profile.qr_is_active
                  ? "border-success/40 bg-success/10 text-success hover:bg-success/15"
                  : "border-warning/40 bg-warning/10 text-warning hover:bg-warning/15",
              )}
            >
              <QrCode className="h-3.5 w-3.5" aria-hidden="true" />
              {profile.qr_is_active ? "QR Aktif" : "QR Belum Aktif"}
            </button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              isLoading={isRefreshing}
              onClick={() => void loadPortal({ silent: true })}
              leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
              className="shrink-0 whitespace-nowrap"
            >
              Muat Ulang
            </Button>
          </div>
        </div>
      </section>

      {joinSuccessMsg ? (
        <Alert tone="success" title="Mitra UMKM Terhubung" message={joinSuccessMsg} />
      ) : null}

      {/* Inline non-blocking error banner when refreshing failed */}
      {error && data ? (
        <Alert
          tone="warning"
          title={error.userTitle}
          message={`${error.userMessage} Menampilkan data terakhir yang berhasil dimuat.`}
        />
      ) : null}

      {/* Period Filter Bar (shown on tracking sections 01–05) */}
      {activeSection !== "profil-qr" ? (
        <section
          aria-label="Filter periode pemantauan"
          className="flex flex-col gap-2.5 rounded-2xl border border-border bg-surface px-3.5 py-3 print:hidden"
        >
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5 sm:pb-0">
              {PERIOD_OPTIONS.map((opt) => {
                const active = period === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => handleSelectPeriod(opt.value)}
                    aria-pressed={active}
                    className={cn(
                      "inline-flex shrink-0 items-center whitespace-nowrap rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer",
                      active
                        ? "border-primary bg-primary text-primary-foreground shadow-2xs"
                        : "border-border bg-surface-subtle text-text-secondary hover:border-primary/50 hover:text-text-primary",
                    )}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
            <div className="flex shrink-0 items-center gap-1.5 text-[11px] font-medium text-text-muted">
              <Calendar className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
              <span>
                {formatDateID(data.period_start)} – {formatDateID(data.period_end)}
              </span>
              {isRefreshing ? <InlineLoader label="" /> : null}
            </div>
          </div>

          {period === "custom" ? (
            <form
              onSubmit={handleApplyCustomRange}
              className="flex flex-col gap-2 border-t border-border/70 pt-2.5 sm:flex-row sm:items-end"
            >
              <div className="grid flex-1 grid-cols-2 gap-2">
                <Input
                  type="date"
                  label="Dari Tanggal"
                  value={draftStartDate}
                  onChange={(e) => setDraftStartDate(e.target.value)}
                />
                <Input
                  type="date"
                  label="Sampai Tanggal"
                  value={draftEndDate}
                  onChange={(e) => setDraftEndDate(e.target.value)}
                />
              </div>
              <Button
                type="submit"
                variant="primary"
                size="sm"
                isLoading={isRefreshing}
                className="shrink-0 whitespace-nowrap sm:mb-0.5"
              >
                Terapkan
              </Button>
            </form>
          ) : null}

          {customDateError ? (
            <p className="text-xs font-medium text-danger" role="alert">
              {customDateError}
            </p>
          ) : null}
        </section>
      ) : null}

      {/* SECTION 01 — RINGKASAN */}
      {activeSection === "ringkasan" ? (
        <div className="flex flex-col gap-5">
          {/* 5 Primary Supplier KPIs */}
          <section aria-label="Ringkasan 5 indikator utama pemasok">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
              <div className="flex flex-col justify-between rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow-2xs)]">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-text-muted">Dititipkan</span>
                  <ClipboardCheck className="h-4 w-4 text-primary" aria-hidden="true" />
                </div>
                <p className="mt-2 text-2xl font-bold tabular-nums text-text-primary">
                  {formatNumber(kpis.units_received_in_period)}{" "}
                  <span className="text-xs font-medium text-text-muted">unit</span>
                </p>
                <p className="mt-1 text-[11px] text-text-muted">
                  Total kumulatif: {formatNumber(kpis.units_received_total)} unit
                </p>
              </div>

              <div className="flex flex-col justify-between rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow-2xs)]">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-text-muted">Terjual</span>
                  <TrendingUp className="h-4 w-4 text-success" aria-hidden="true" />
                </div>
                <p className="mt-2 text-2xl font-bold tabular-nums text-text-primary">
                  {formatNumber(kpis.units_sold_in_period)}{" "}
                  <span className="text-xs font-medium text-text-muted">unit</span>
                </p>
                <p className="mt-1 text-[11px] text-text-muted">
                  Bersih: <CurrencyDisplay amount={kpis.live_net_consignment_sales} />
                </p>
              </div>

              <div className="flex flex-col justify-between rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow-2xs)]">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-text-muted">Stok Tersisa</span>
                  <PackageCheck className="h-4 w-4 text-primary" aria-hidden="true" />
                </div>
                <p className="mt-2 text-2xl font-bold tabular-nums text-text-primary">
                  {formatNumber(kpis.units_remaining_active)}{" "}
                  <span className="text-xs font-medium text-text-muted">unit</span>
                </p>
                <p className="mt-1 text-[11px] text-text-muted">
                  {formatNumber(activeBatchCount)} batch aktif di toko
                </p>
              </div>

              <div className="flex flex-col justify-between rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow-2xs)]">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-text-muted">Retur &amp; Rusak</span>
                  <RotateCcw className="h-4 w-4 text-warning" aria-hidden="true" />
                </div>
                <p className="mt-2 text-2xl font-bold tabular-nums text-text-primary">
                  {formatNumber(kpis.units_returned_or_damaged_in_period)}{" "}
                  <span className="text-xs font-medium text-text-muted">unit</span>
                </p>
                <p className="mt-1 text-[11px] text-text-muted">
                  Rtr {kpis.units_returned_in_period} &middot; Rsk {kpis.units_damaged_in_period}{" "}
                  &middot; Exp {kpis.units_expired_in_period}
                </p>
              </div>

              <div className="col-span-2 flex flex-col justify-between rounded-2xl border border-primary-border bg-primary-soft/50 p-4 shadow-[var(--shadow-2xs)] sm:col-span-2 lg:col-span-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-on-primary-container">
                    Estimasi Hak Bagi Hasil
                  </span>
                  <HandCoins className="h-4 w-4 text-primary" aria-hidden="true" />
                </div>
                <p className="mt-2 text-xl font-bold tabular-nums text-text-primary sm:text-2xl">
                  <CurrencyDisplay amount={kpis.live_estimated_entitlement} />
                </p>
                <p className="mt-1 text-[11px] text-text-secondary">
                  Siap cair: {kpis.pending_settlement_count} &middot; Lunas:{" "}
                  {kpis.paid_settlement_count}
                </p>
              </div>
            </div>
          </section>

          {kpis.has_unresolved_terms ? (
            <Alert
              tone="warning"
              title="Ada ketentuan bagi hasil yang perlu dikonfirmasi toko"
              message={
                kpis.unresolved_terms_notes.length > 0
                  ? kpis.unresolved_terms_notes.join(" ")
                  : "Sebagian penjualan periode ini belum memiliki ketentuan perjanjian konsinyasi yang lengkap. Hubungi pemilik toko untuk finalisasi."
              }
            />
          ) : null}

          {/* Symmetrical 2-Column Overview: Quick Products + Recent Activity */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 lg:items-stretch">
            <Card className="flex h-full flex-col">
              <CardHeader className="flex flex-row items-start justify-between gap-3">
                <div className="min-w-0">
                  <CardTitle className="text-base">Produk Titipan Anda</CardTitle>
                  <CardDescription>
                    Ketuk produk untuk melacak batch &amp; riwayat pergerakan stok.
                  </CardDescription>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => jumpTo("produk")}
                  className="shrink-0 whitespace-nowrap"
                >
                  Lihat Semua
                  <ArrowRight className="ml-1 h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col gap-2.5">
                {data.products.length === 0 ? (
                  <div className="flex flex-1 items-center justify-center rounded-2xl border border-dashed border-border p-6 text-center text-xs text-text-muted">
                    Belum ada produk konsinyasi yang terhubung ke akun pemasok Anda.
                  </div>
                ) : (
                  data.products.slice(0, 5).map((prod) => {
                    const expBadge = formatExpiryShort(prod);
                    return (
                      <button
                        key={prod.product_id}
                        type="button"
                        onClick={() => setSelectedProduct(prod)}
                        className="flex w-full items-center justify-between gap-3 rounded-2xl border border-border bg-surface-subtle/60 px-3.5 py-3 text-left transition-colors hover:border-primary/60 hover:bg-primary-soft/30 cursor-pointer"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <p className="truncate text-sm font-semibold text-text-primary">
                              {prod.product_name}
                            </p>
                            {expBadge ? (
                              <Badge tone={expBadge.tone}>{expBadge.text}</Badge>
                            ) : null}
                          </div>
                          <p className="mt-0.5 text-[11px] text-text-muted">
                            Terjual {formatNumber(prod.units_sold_in_period)} {prod.unit} &middot;
                            Hak{" "}
                            <CurrencyDisplay amount={prod.estimated_entitlement_in_period} />
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-2 text-right">
                          <div className="tabular-nums">
                            <p className="text-sm font-bold text-text-primary">
                              {formatNumber(prod.units_remaining_active)}
                            </p>
                            <p className="text-[10px] text-text-muted">sisa {prod.unit}</p>
                          </div>
                          <ArrowRight
                            className="h-4 w-4 text-text-muted"
                            aria-hidden="true"
                          />
                        </div>
                      </button>
                    );
                  })
                )}
              </CardContent>
            </Card>

            <Card className="flex h-full flex-col">
              <CardHeader className="flex flex-row items-start justify-between gap-3">
                <div className="min-w-0">
                  <CardTitle className="text-base">Aktivitas Terbaru</CardTitle>
                  <CardDescription>
                    Penerimaan barang, penjualan lunas, retur, dan update bagi hasil Anda.
                  </CardDescription>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => jumpTo("penjualan")}
                  className="shrink-0 whitespace-nowrap"
                >
                  Detail Stok
                  <ArrowRight className="ml-1 h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                {data.activities.length === 0 ? (
                  <div className="flex flex-1 items-center justify-center rounded-2xl border border-dashed border-border p-6 text-center text-xs text-text-muted">
                    Belum ada aktivitas tercatat pada periode ini.
                  </div>
                ) : (
                  <ol className="divide-y divide-border/80">
                    {data.activities.slice(0, 7).map((act: SupplierPortalActivityItem) => {
                      const meta = ACTIVITY_META[act.event_type] ?? {
                        label: act.event_type,
                        tone: "neutral" as const,
                        icon: Package,
                      };
                      const Icon = meta.icon;
                      return (
                        <li
                          key={act.id}
                          className="flex items-start justify-between gap-3 py-2.5 first:pt-0 last:pb-0"
                        >
                          <div className="flex min-w-0 flex-1 items-start gap-2.5">
                            <span className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xl border border-border bg-surface-subtle text-text-secondary">
                              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                            </span>
                            <div className="min-w-0 flex-1">
                              <p className="truncate text-xs font-semibold text-text-primary">
                                {act.title}
                              </p>
                              <p className="line-clamp-2 text-[11px] text-text-secondary">
                                {act.description}
                              </p>
                              <p className="mt-0.5 text-[10px] text-text-muted">
                                {formatDateTimeID(act.occurred_at)}
                                {act.reference_code ? ` · ${act.reference_code}` : ""}
                              </p>
                            </div>
                          </div>
                          <div className="shrink-0 text-right tabular-nums">
                            {act.amount !== null ? (
                              <p className="text-xs font-bold text-text-primary">
                                <CurrencyDisplay amount={act.amount} />
                              </p>
                            ) : null}
                            {act.quantity_delta !== null ? (
                              <p
                                className={cn(
                                  "font-mono text-[11px] font-semibold",
                                  act.quantity_delta > 0 ? "text-success" : "text-text-secondary",
                                )}
                              >
                                {act.quantity_delta > 0
                                  ? `+${act.quantity_delta}`
                                  : act.quantity_delta}{" "}
                                unit
                              </p>
                            ) : null}
                          </div>
                        </li>
                      );
                    })}
                  </ol>
                )}
              </CardContent>
            </Card>
          </div>

          <p className="rounded-2xl border border-border bg-surface-subtle px-4 py-3 text-xs leading-relaxed text-text-muted">
            {data.operational_disclaimer}
          </p>
        </div>
      ) : null}

      {/* SECTION 02 — PRODUK SAYA */}
      {activeSection === "produk" ? (
        <section aria-label="Daftar produk konsinyasi Anda" className="flex flex-col gap-4">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-lg font-bold text-text-primary">
                Produk Saya ({filteredProducts.length})
              </h2>
              <p className="text-xs text-text-secondary">
                Hanya menampilkan produk yang dipasok oleh {profile.name}. Ketuk{" "}
                <span className="font-semibold text-text-primary">Lacak Stok</span> untuk melihat
                siklus &amp; ledger pergerakan stok.
              </p>
            </div>
            <div className="w-full sm:w-64">
              <Input
                type="search"
                aria-label="Cari produk konsinyasi"
                placeholder="Cari produk atau kategori..."
                leftAddon={<Search className="h-4 w-4" />}
                value={productQuery}
                onChange={(e) => setProductQuery(e.target.value)}
              />
            </div>
          </div>

          {filteredProducts.length === 0 ? (
            <EmptyState
              icon={<Package className="h-6 w-6" />}
              title={productQuery ? "Produk tidak ditemukan" : "Belum ada produk titipan"}
              description={
                productQuery
                  ? "Coba ubah kata kunci pencarian produk Anda."
                  : "Produk akan muncul setelah pemilik toko menghubungkan katalog konsinyasi Anda."
              }
            />
          ) : (
            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 md:items-stretch">
              {filteredProducts.map((prod) => {
                const expBadge = formatExpiryShort(prod);
                const rtrRskPeriod =
                  prod.units_returned_in_period +
                  prod.units_damaged_in_period +
                  prod.units_expired_in_period;
                return (
                  <Card key={prod.product_id} className="flex h-full flex-col">
                    <CardContent className="flex flex-1 flex-col justify-between gap-3.5 p-4">
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <h3 className="truncate text-sm font-bold text-text-primary sm:text-base">
                              {prod.product_name}
                            </h3>
                            <p className="mt-0.5 text-xs text-text-muted">
                              {prod.category} &middot; Satuan {prod.unit} &middot;{" "}
                              {prod.active_batch_count} batch aktif
                            </p>
                          </div>
                          <StatusBadge
                            tone={prod.relationship_status === "active" ? "success" : "neutral"}
                            label={prod.relationship_status === "active" ? "Aktif" : "Nonaktif"}
                          />
                        </div>

                        {expBadge ? (
                          <div className="mt-2">
                            <Badge tone={expBadge.tone}>{expBadge.text}</Badge>
                          </div>
                        ) : null}

                        <div className="mt-3 grid grid-cols-4 gap-1.5 text-center tabular-nums">
                          <div className="rounded-xl bg-surface-subtle p-2">
                            <p className="text-[10px] text-text-muted">Titip</p>
                            <p className="text-sm font-bold text-text-primary">
                              {formatNumber(prod.units_received_in_period)}
                            </p>
                            <p className="text-[9px] text-text-muted">
                              tot {formatNumber(prod.units_received_total)}
                            </p>
                          </div>
                          <div className="rounded-xl bg-success/10 p-2">
                            <p className="text-[10px] text-success">Terjual</p>
                            <p className="text-sm font-bold text-text-primary">
                              {formatNumber(prod.units_sold_in_period)}
                            </p>
                            <p className="text-[9px] text-text-muted">
                              tot {formatNumber(prod.units_sold_total)}
                            </p>
                          </div>
                          <div className="rounded-xl bg-primary-soft/60 p-2">
                            <p className="text-[10px] text-on-primary-container">Tersisa</p>
                            <p className="text-sm font-bold text-text-primary">
                              {formatNumber(prod.units_remaining_active)}
                            </p>
                            <p className="text-[9px] text-text-muted">{prod.unit}</p>
                          </div>
                          <div className="rounded-xl bg-surface-subtle p-2">
                            <p className="text-[10px] text-text-muted">Rtr/Rsk</p>
                            <p className="text-sm font-bold text-text-primary">
                              {formatNumber(rtrRskPeriod)}
                            </p>
                            <p className="text-[9px] text-text-muted">periode</p>
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/70 pt-3">
                        <div className="text-xs tabular-nums">
                          <p className="text-[10px] text-text-muted">Est. Hak Periode Ini</p>
                          <p className="font-bold text-text-primary">
                            <CurrencyDisplay amount={prod.estimated_entitlement_in_period} />
                          </p>
                        </div>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => setSelectedProduct(prod)}
                          className="shrink-0 whitespace-nowrap"
                        >
                          Lacak Stok
                          <ArrowRight className="ml-1.5 h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}
        </section>
      ) : null}

      {/* SECTION 03 — RIWAYAT TITIPAN */}
      {activeSection === "titipan" ? (
        <section aria-label="Riwayat bukti titipan terkonfirmasi" className="flex flex-col gap-4">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-lg font-bold text-text-primary">
                Riwayat Titipan ({filteredReceipts.length})
              </h2>
              <p className="text-xs text-text-secondary">
                Bukti digital serah terima konsinyasi yang telah dikonfirmasi toko (draft &amp;
                dibatalkan tidak ditampilkan).
              </p>
            </div>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center print:hidden">
              <div className="w-full sm:w-60">
                <Input
                  type="search"
                  aria-label="Cari bukti titipan"
                  placeholder="Cari nomor bukti / produk..."
                  leftAddon={<Search className="h-4 w-4" />}
                  value={receiptQuery}
                  onChange={(e) => setReceiptQuery(e.target.value)}
                />
              </div>
              {filteredReceipts.length > 0 ? (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  leftIcon={<Printer className="h-3.5 w-3.5" />}
                  onClick={() => window.print()}
                  className="shrink-0 whitespace-nowrap"
                >
                  Cetak Bukti
                </Button>
              ) : null}
              {profile.cooperation_status === "active" ? (
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  leftIcon={<Plus className="h-3.5 w-3.5" />}
                  onClick={() => {
                    const defaultProd = data.products[0];
                    setShipmentRows([
                      {
                        product_id: defaultProd?.product_id ?? "",
                        product_name: defaultProd?.product_name ?? "",
                        quantity: "1",
                        unit: defaultProd?.unit ?? "pcs",
                      },
                    ]);
                    setShipmentNotes("");
                    setShipmentError(null);
                    setCreatedShipment(null);
                    setShipmentModalOpen(true);
                  }}
                  className="shrink-0 whitespace-nowrap"
                >
                  Ajukan Pengiriman Baru
                </Button>
              ) : null}
            </div>
          </div>

          {shipments.length > 0 ? (
            <Card padding="md">
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Truck className="h-4 w-4 text-primary" aria-hidden="true" />
                  Pengiriman Batch (WhatsApp &amp; QR Batch) ({shipments.length})
                </CardTitle>
                <CardDescription className="text-xs">
                  Pantau status pengiriman yang diajukan via chatbot WhatsApp sebelum maupun sesudah
                  pemeriksaan fisik oleh toko.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-2.5">
                {shipments.map((shp) => (
                  <Link
                    key={shp.id}
                    href={`/supplier-portal/shipments/${encodeURIComponent(shp.batch_qr_code)}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface-subtle px-3.5 py-2.5 text-xs transition-colors hover:border-primary"
                  >
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono font-bold text-text-primary">
                          {shp.shipment_number}
                        </span>
                        {shp.is_demo ? (
                          <Badge tone="warning">
                            <FlaskConical className="mr-1 inline h-3 w-3" aria-hidden="true" />
                            Demo
                          </Badge>
                        ) : null}
                      </div>
                      <p className="mt-0.5 text-[11px] text-text-muted">
                        {shp.items.length} baris barang · {formatDateTimeID(shp.created_at)}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge
                        tone={
                          shp.status === "received_full"
                            ? "success"
                            : shp.status === "rejected"
                              ? "danger"
                              : shp.status === "awaiting_receipt"
                                ? "info"
                                : "warning"
                        }
                        label={shp.status}
                      />
                      <ArrowRight className="h-3.5 w-3.5 text-text-muted" aria-hidden="true" />
                    </div>
                  </Link>
                ))}
              </CardContent>
            </Card>
          ) : null}

          {filteredReceipts.length === 0 ? (
            <EmptyState
              icon={<ClipboardCheck className="h-6 w-6" />}
              title={receiptQuery ? "Bukti titipan tidak ditemukan" : "Belum ada bukti titipan"}
              description={
                receiptQuery
                  ? "Coba cari dengan nomor penerimaan atau nama produk lain."
                  : "Berita acara penerimaan konsinyasi akan muncul di sini setelah dikonfirmasi oleh toko."
              }
            />
          ) : (
            <div className="flex flex-col gap-3.5">
              {filteredReceipts.map((rec) => (
                <Card key={rec.id}>
                  <CardHeader className="pb-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <CardTitle className="font-mono text-sm sm:text-base">
                            {rec.receipt_number}
                          </CardTitle>
                          <StatusBadge
                            tone={
                              rec.inventory_posting_status === "posted" ? "success" : "warning"
                            }
                            label={
                              rec.inventory_posting_status === "posted"
                                ? "Masuk Stok"
                                : "Menunggu Posting"
                            }
                          />
                        </div>
                        <CardDescription className="mt-1 text-xs">
                          Diterima {formatDateTimeID(rec.received_at)}
                          {rec.confirmed_at
                            ? ` · Dikonfirmasi ${formatDateTimeID(rec.confirmed_at)}`
                            : ""}
                          {rec.agreement_number ? ` · Perjanjian ${rec.agreement_number}` : ""}
                        </CardDescription>
                      </div>
                      <Badge tone="success">
                        +{formatNumber(rec.total_units_received)} unit
                      </Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="flex flex-col gap-2 pt-0">
                    <div className="divide-y divide-border rounded-2xl border border-border bg-surface-subtle/40">
                      {rec.items.map((line) => (
                        <div
                          key={line.id}
                          className="flex flex-col gap-2 px-3.5 py-2.5 text-xs sm:flex-row sm:items-center sm:justify-between"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="font-semibold text-text-primary">
                              {line.product_name}
                            </p>
                            <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-text-muted">
                              {line.batch_reference ? (
                                <span className="font-mono">Batch {line.batch_reference}</span>
                              ) : null}
                              <DateTapeLabel
                                expiryDate={line.expiration_date}
                                expirationStatus={line.expiration_status}
                              />
                            </div>
                          </div>
                          <div className="grid grid-cols-4 gap-2 text-center font-mono text-[11px] tabular-nums sm:w-72">
                            <div className="rounded-lg bg-surface px-1.5 py-1">
                              <span className="block text-[9px] text-text-muted">Masuk</span>
                              <span className="font-bold text-text-primary">
                                {formatNumber(line.quantity_received)}
                              </span>
                            </div>
                            <div className="rounded-lg bg-surface px-1.5 py-1">
                              <span className="block text-[9px] text-text-muted">Terjual</span>
                              <span className="font-semibold text-success">
                                {formatNumber(line.quantity_sold)}
                              </span>
                            </div>
                            <div className="rounded-lg bg-primary-soft/60 px-1.5 py-1">
                              <span className="block text-[9px] text-text-muted">Sisa</span>
                              <span className="font-bold text-text-primary">
                                {formatNumber(line.quantity_remaining)}
                              </span>
                            </div>
                            <div className="rounded-lg bg-surface px-1.5 py-1">
                              <span className="block text-[9px] text-text-muted">Rtr/Rsk</span>
                              <span className="font-semibold text-text-secondary">
                                {formatNumber(
                                  line.quantity_returned +
                                    line.quantity_damaged +
                                    line.quantity_expired,
                                )}
                              </span>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                    {rec.notes ? (
                      <p className="text-xs italic text-text-muted">Catatan: {rec.notes}</p>
                    ) : null}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </section>
      ) : null}

      {/* SECTION 04 — PENJUALAN & STOK */}
      {activeSection === "penjualan" ? (
        <div className="flex flex-col gap-5">
          {/* Batch & FEFO Stock Table */}
          <Card>
            <CardHeader>
              <div className="flex flex-col gap-2.5 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <CardTitle className="text-base">
                    Batch Stok &amp; Kedaluwarsa ({filteredBatches.length})
                  </CardTitle>
                  <CardDescription>
                    Pantau sisa stok per batch dan peringatan kedaluwarsa ({data.expiry_warning_days}{" "}
                    hari sebelum expired).
                  </CardDescription>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {BATCH_FILTER_OPTIONS.map((opt) => {
                    const active = batchFilter === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        onClick={() => setBatchFilter(opt.value)}
                        aria-pressed={active}
                        className={cn(
                          "shrink-0 whitespace-nowrap rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer",
                          active
                            ? "border-primary bg-primary-soft text-primary"
                            : "border-border bg-surface-subtle text-text-secondary hover:text-text-primary",
                        )}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {filteredBatches.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-border p-6 text-center text-xs text-text-muted">
                  Tidak ada batch stok yang cocok dengan filter ini.
                </div>
              ) : (
                <div className="flex flex-col gap-2.5">
                  {filteredBatches.map((b) => (
                    <div
                      key={b.id}
                      className="rounded-2xl border border-border bg-surface-subtle/40 p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-semibold text-text-primary">
                              {b.product_name}
                            </span>
                            <span className="font-mono text-[11px] text-text-muted">
                              ({b.batch_code})
                            </span>
                            {b.receipt_number ? (
                              <Badge tone="neutral">{b.receipt_number}</Badge>
                            ) : null}
                          </div>
                          <p className="mt-0.5 text-[11px] text-text-muted">
                            Masuk {formatDateID(b.received_at)}
                            {b.days_until_expiry !== null
                              ? b.days_until_expiry < 0
                                ? ` · Lewat ${Math.abs(b.days_until_expiry)} hari`
                                : ` · ${b.days_until_expiry} hari tersisa`
                              : ""}
                          </p>
                        </div>
                        <DateTapeLabel
                          expiryDate={b.expiry_date}
                          expirationStatus={b.expiration_status}
                        />
                      </div>
                      <div className="mt-2.5 grid grid-cols-5 gap-1.5 text-center tabular-nums">
                        <div className="rounded-lg bg-surface py-1.5">
                          <span className="block text-[10px] text-text-muted">Masuk</span>
                          <span className="font-semibold">{formatNumber(b.initial_quantity)}</span>
                        </div>
                        <div className="rounded-lg bg-surface py-1.5">
                          <span className="block text-[10px] text-text-muted">Terjual</span>
                          <span className="font-semibold text-success">
                            {formatNumber(b.sold_quantity)}
                          </span>
                        </div>
                        <div className="rounded-lg bg-primary-soft/60 py-1.5">
                          <span className="block text-[10px] text-text-muted">Sisa</span>
                          <span className="font-bold text-text-primary">
                            {formatNumber(b.remaining_quantity)}
                          </span>
                        </div>
                        <div className="rounded-lg bg-surface py-1.5">
                          <span className="block text-[10px] text-text-muted">Retur</span>
                          <span className="font-semibold">
                            {formatNumber(b.returned_quantity)}
                          </span>
                        </div>
                        <div className="rounded-lg bg-surface py-1.5">
                          <span className="block text-[10px] text-text-muted">Rusak/Exp</span>
                          <span className="font-semibold text-danger">
                            {formatNumber(b.damaged_quantity + b.expired_quantity)}
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Own Verified Sales History */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Riwayat Penjualan Terverifikasi ({data.sales_history.length})
              </CardTitle>
              <CardDescription>
                Hanya menampilkan baris transaksi lunas milik produk Anda (tanpa total struk toko
                atau produk pemasok lain).
              </CardDescription>
            </CardHeader>
            <CardContent>
              {data.sales_history.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-border p-6 text-center text-xs text-text-muted">
                  Belum ada penjualan lunas terverifikasi pada periode{" "}
                  {formatDateID(data.period_start)} – {formatDateID(data.period_end)}.
                </div>
              ) : (
                <div className="divide-y divide-border rounded-2xl border border-border bg-surface">
                  {data.sales_history.map((line) => (
                    <div
                      key={line.id}
                      className="flex flex-col gap-1.5 px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-semibold text-text-primary">
                            {line.product_name}
                          </span>
                          <span className="text-text-secondary">
                            &times; {formatNumber(line.quantity)} (
                            <CurrencyDisplay amount={line.unit_sale_price} />)
                          </span>
                        </div>
                        <p className="mt-0.5 text-[11px] text-text-muted">
                          {line.sold_at ? formatDateTimeID(line.sold_at) : "-"}
                          {line.batch_code ? ` · ${line.batch_code}` : ""}
                          {line.transaction_number ? ` · ${line.transaction_number}` : ""}
                          {line.note ? ` · ${line.note}` : ""}
                        </p>
                      </div>
                      <div className="flex items-center justify-between gap-3 tabular-nums sm:block sm:text-right">
                        <p className="font-bold text-text-primary">
                          Hak: <CurrencyDisplay amount={line.supplier_share_amount} />
                        </p>
                        <p className="text-[11px] text-text-muted">
                          Bersih: <CurrencyDisplay amount={line.net_amount} />
                          {line.supplier_rate_pct
                            ? ` (${Number(line.supplier_rate_pct)}%)`
                            : ""}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}

      {/* SECTION 05 — BAGI HASIL */}
      {activeSection === "bagi-hasil" ? (
        <div className="flex flex-col gap-5">
          {/* 4 Profit-Sharing Summary Cards */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs font-medium text-text-muted">Penjualan Bersih (Periode)</p>
              <p className="mt-1.5 text-xl font-bold tabular-nums text-text-primary">
                <CurrencyDisplay amount={kpis.live_net_consignment_sales} />
              </p>
              <p className="mt-1 text-[11px] text-text-muted">
                {formatNumber(kpis.units_sold_in_period)} unit terjual lunas
              </p>
            </div>
            <div className="rounded-2xl border border-primary-border bg-primary-soft/50 p-4">
              <p className="text-xs font-semibold text-on-primary-container">
                Estimasi Hak Berjalan
              </p>
              <p className="mt-1.5 text-xl font-bold tabular-nums text-text-primary">
                <CurrencyDisplay amount={kpis.live_estimated_entitlement} />
              </p>
              <p className="mt-1 text-[11px] text-text-secondary">
                Sebelum persetujuan resmi toko
              </p>
            </div>
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs font-medium text-text-muted">Disetujui (Siap Cair)</p>
              <p className="mt-1.5 text-xl font-bold tabular-nums text-text-primary">
                <CurrencyDisplay amount={kpis.approved_settlement_entitlement} />
              </p>
              <p className="mt-1 text-[11px] text-text-muted">
                {formatNumber(kpis.pending_settlement_count)} statement menunggu pencairan
              </p>
            </div>
            <div className="rounded-2xl border border-success/35 bg-success/10 p-4">
              <p className="text-xs font-medium text-success">Sudah Dibayarkan</p>
              <p className="mt-1.5 text-xl font-bold tabular-nums text-text-primary">
                <CurrencyDisplay amount={kpis.paid_settlement_entitlement} />
              </p>
              <p className="mt-1 text-[11px] text-text-muted">
                {formatNumber(kpis.paid_settlement_count)} statement selesai
              </p>
            </div>
          </div>

          {/* Transparent Formula Breakdown */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Rincian Dasar Perhitungan Periode Ini</CardTitle>
              <CardDescription className="text-xs">
                Transparansi angka dari penjualan kotor hingga estimasi hak bagi hasil Anda.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-2 gap-2.5 text-xs tabular-nums sm:grid-cols-4">
                <div className="rounded-xl bg-surface-subtle p-3">
                  <p className="text-[11px] text-text-muted">Penjualan Kotor</p>
                  <p className="mt-1 font-bold text-text-primary">
                    <CurrencyDisplay amount={kpis.live_gross_consignment_sales} />
                  </p>
                </div>
                <div className="rounded-xl bg-surface-subtle p-3">
                  <p className="text-[11px] text-text-muted">Penyesuaian Diskon</p>
                  <p className="mt-1 font-bold text-text-secondary">
                    &minus; <CurrencyDisplay amount={kpis.live_discount_adjustment} />
                  </p>
                </div>
                <div className="rounded-xl bg-surface-subtle p-3">
                  <p className="text-[11px] text-text-muted">Retur &amp; Rusak</p>
                  <p className="mt-1 font-bold text-text-secondary">
                    &minus; <CurrencyDisplay amount={kpis.live_return_damage_adjustment} />
                  </p>
                </div>
                <div className="rounded-xl border border-primary-border/60 bg-primary-soft/40 p-3">
                  <p className="text-[11px] text-on-primary-container">Penjualan Bersih</p>
                  <p className="mt-1 font-bold text-text-primary">
                    <CurrencyDisplay amount={kpis.live_net_consignment_sales} />
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>

          {kpis.has_unresolved_terms ? (
            <Alert
              tone="warning"
              title="Ketentuan bagi hasil belum lengkap"
              message={
                kpis.unresolved_terms_notes.length > 0
                  ? kpis.unresolved_terms_notes.join(" ")
                  : "Sebagian item belum dapat dihitung otomatis karena aturan perjanjian belum lengkap."
              }
            />
          ) : null}

          {/* Approved Agreement Terms */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Ketentuan Perjanjian Konsinyasi ({data.agreements.length})
              </CardTitle>
              <CardDescription>
                Skema bagi hasil &amp; kebijakan retur/rusak resmi yang disepakati dengan toko.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {data.agreements.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-border p-6 text-center text-xs text-text-muted">
                  Belum ada perjanjian konsinyasi resmi yang aktif.
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 md:items-stretch">
                  {data.agreements.map((agr: SupplierPortalAgreementItem) => (
                    <div
                      key={agr.id}
                      className="flex flex-col justify-between gap-2.5 rounded-2xl border border-border bg-surface-subtle/50 p-4 text-xs"
                    >
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-bold text-text-primary">
                            {agr.agreement_number} (v{agr.version})
                          </span>
                          <StatusBadge
                            tone={agr.status === "active" ? "success" : "neutral"}
                            label={agr.status === "active" ? "Aktif" : agr.status}
                          />
                        </div>
                        <p className="mt-1 text-[11px] text-text-muted">
                          Berlaku {formatDateID(agr.effective_from)}
                          {agr.effective_until
                            ? ` – ${formatDateID(agr.effective_until)}`
                            : " – Seterusnya"}
                        </p>
                        <div className="mt-2.5 rounded-xl border border-border bg-surface px-3 py-2 font-semibold text-text-primary">
                          {agr.sharing_scheme === "percentage" && agr.supplier_rate_pct ? (
                            <>
                              Skema Persentase: Hak Pemasok {Number(agr.supplier_rate_pct)}%
                              {agr.store_rate_pct ? ` · Toko ${Number(agr.store_rate_pct)}%` : ""}
                            </>
                          ) : agr.sharing_scheme === "fixed_unit_price" &&
                            agr.default_supplier_unit_price ? (
                            <>
                              Harga Tetap Pemasok:{" "}
                              <CurrencyDisplay amount={agr.default_supplier_unit_price} /> / unit
                            </>
                          ) : (
                            <span className="text-warning">
                              Skema bagi hasil perlu konfirmasi toko
                            </span>
                          )}
                        </div>
                        <dl className="mt-2.5 space-y-1 text-[11px]">
                          <div className="flex justify-between gap-2">
                            <dt className="text-text-muted">Kebijakan Retur:</dt>
                            <dd className="text-right font-medium text-text-primary">
                              {formatPolicyLabel(agr.return_policy)}
                            </dd>
                          </div>
                          <div className="flex justify-between gap-2">
                            <dt className="text-text-muted">Kebijakan Rusak:</dt>
                            <dd className="text-right font-medium text-text-primary">
                              {formatPolicyLabel(agr.damage_policy)}
                            </dd>
                          </div>
                          <div className="flex justify-between gap-2">
                            <dt className="text-text-muted">Kebijakan Diskon:</dt>
                            <dd className="text-right font-medium text-text-primary">
                              {formatPolicyLabel(agr.discount_policy)}
                            </dd>
                          </div>
                        </dl>
                      </div>
                      {agr.terms_summary ? (
                        <p className="border-t border-border/70 pt-2 text-[11px] text-text-secondary">
                          {agr.terms_summary}
                        </p>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Approved Settlement Statements */}
          {disputeSuccessMsg ? (
            <Alert tone="success" title="Sanggahan Terkirim" message={disputeSuccessMsg} />
          ) : null}
          <Card>
            <CardHeader className="flex flex-row items-start justify-between gap-3">
              <div>
                <CardTitle className="text-base">
                  Statement Bagi Hasil Resmi ({data.settlements.length})
                </CardTitle>
                <CardDescription>
                  Hanya menampilkan statement dari laporan keuangan yang telah disetujui pemilik
                  toko.
                </CardDescription>
              </div>
              {data.settlements.length > 0 ? (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  leftIcon={<Printer className="h-3.5 w-3.5" />}
                  onClick={() => window.print()}
                  className="shrink-0 whitespace-nowrap print:hidden"
                >
                  Cetak
                </Button>
              ) : null}
            </CardHeader>
            <CardContent>
              <DataTable
                columns={settlementColumns}
                data={data.settlements}
                rowKey={(row) => row.id}
                caption="Daftar statement bagi hasil konsinyasi resmi Anda"
                emptyState={
                  <EmptyState
                    icon={<HandCoins className="h-6 w-6" />}
                    title="Belum ada statement resmi"
                    description="Statement bagi hasil muncul setelah laporan periode disetujui oleh pemilik toko."
                  />
                }
              />
            </CardContent>
          </Card>

          <p className="rounded-2xl border border-border bg-surface-subtle px-4 py-3 text-xs leading-relaxed text-text-muted">
            {data.operational_disclaimer}
          </p>
        </div>
      ) : null}

      {/* SECTION 06 — PROFIL & QR */}
      {activeSection === "profil-qr" ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 lg:items-stretch">
          <Card className="flex h-full flex-col">
            <CardHeader>
              <CardTitle className="text-base">Profil Mitra Pemasok</CardTitle>
              <CardDescription>
                Informasi kemitraan resmi yang terdaftar di {profile.store_name}.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-1 flex-col justify-between gap-4">
              <dl className="divide-y divide-border/70 text-sm">
                <div className="flex items-start justify-between gap-3 py-2.5 first:pt-0">
                  <dt className="text-xs text-text-muted">Nama Usaha</dt>
                  <dd className="text-right font-semibold text-text-primary">{profile.name}</dd>
                </div>
                <div className="flex items-start justify-between gap-3 py-2.5">
                  <dt className="text-xs text-text-muted">Kode Pemasok</dt>
                  <dd className="font-mono text-xs font-bold text-text-primary">
                    {profile.supplier_code}
                  </dd>
                </div>
                <div className="flex items-start justify-between gap-3 py-2.5">
                  <dt className="text-xs text-text-muted">Status Kemitraan</dt>
                  <dd>
                    <StatusBadge tone={coopMeta.tone} label={coopMeta.label} />
                  </dd>
                </div>
                <div className="flex items-start justify-between gap-3 py-2.5">
                  <dt className="flex items-center gap-1.5 text-xs text-text-muted">
                    <User className="h-3.5 w-3.5" aria-hidden="true" />
                    Narahubung
                  </dt>
                  <dd className="text-right text-xs font-medium text-text-primary">
                    {profile.contact_person ?? "-"}
                  </dd>
                </div>
                <div className="flex items-start justify-between gap-3 py-2.5">
                  <dt className="flex items-center gap-1.5 text-xs text-text-muted">
                    <Phone className="h-3.5 w-3.5" aria-hidden="true" />
                    Telepon / Email
                  </dt>
                  <dd className="text-right text-xs font-medium text-text-primary">
                    <span className="block">{profile.phone ?? "-"}</span>
                    {profile.email ? (
                      <span className="text-text-muted">{profile.email}</span>
                    ) : null}
                  </dd>
                </div>
                <div className="flex items-start justify-between gap-3 py-2.5 last:pb-0">
                  <dt className="flex items-center gap-1.5 text-xs text-text-muted">
                    <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                    Alamat / Lokasi
                  </dt>
                  <dd className="max-w-[65%] text-right text-xs font-medium text-text-primary">
                    {profile.address || profile.business_location || "-"}
                  </dd>
                </div>
              </dl>

              <Alert
                tone="info"
                message="Profil mitra bersifat baca-saja untuk menjaga konsistensi pencatatan. Hubungi Pemilik Toko jika perlu memperbarui kontak atau alamat usaha."
              />
            </CardContent>
          </Card>

          <Card className="flex h-full flex-col">
            <CardHeader>
              <CardTitle className="text-base">Kartu Identitas QR Resmi</CardTitle>
              <CardDescription>
                Tunjukkan saat serah terima barang titipan atau pindai untuk menuju gerbang login
                terverifikasi Anda.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-1 flex-col items-center justify-center gap-4">
              {!profile.has_qr_identity || !profile.qr_is_active ? (
                <div className="w-full rounded-2xl border border-dashed border-border p-6 text-center">
                  <QrCode
                    className="mx-auto h-9 w-9 text-text-muted"
                    aria-hidden="true"
                  />
                  <p className="mt-2.5 text-sm font-semibold text-text-primary">
                    {profile.has_qr_identity
                      ? "Kartu QR Anda sedang dicabut / nonaktif"
                      : "Kartu QR belum diterbitkan"}
                  </p>
                  <p className="mt-1 text-xs text-text-muted">
                    Hubungi Pemilik Toko ({profile.store_name}) untuk menerbitkan atau mengaktifkan
                    kembali kartu identitas QR Anda.
                  </p>
                </div>
              ) : qrLoading ? (
                <InlineLoader label="Memuat kartu identitas QR..." />
              ) : qrError ? (
                <ErrorState
                  title="Gagal memuat kartu QR"
                  description={qrError}
                  onRetry={() => void loadMyQr()}
                />
              ) : qrData ? (
                <>
                  <div className="flex flex-col items-center rounded-3xl border border-border bg-white p-5 text-center shadow-xs">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={qrData.png_data_uri}
                      alt={`Kartu QR Identitas ${qrData.supplier_name}`}
                      className="h-48 w-48 object-contain"
                    />
                    <p className="mt-2 text-xs font-bold text-slate-900">
                      {qrData.supplier_name}
                    </p>
                    <p className="font-mono text-[11px] text-slate-600">
                      {qrData.supplier_code} &middot; {profile.store_name}
                    </p>
                  </div>

                  <div className="w-full rounded-2xl bg-surface-subtle px-3.5 py-2.5 text-center">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-text-muted">
                      Kode Identitas Opaque (Bukan QRIS Pembayaran)
                    </p>
                    <p className="mt-0.5 break-all font-mono text-[11px] text-text-secondary">
                      {qrData.payload}
                    </p>
                  </div>

                  <div className="flex flex-wrap justify-center gap-2 print:hidden">
                    <a
                      href={qrData.png_data_uri}
                      download={`kulakan-qr-${qrData.supplier_code}.png`}
                    >
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        leftIcon={<Download className="h-3.5 w-3.5" />}
                      >
                        Unduh PNG
                      </Button>
                    </a>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      leftIcon={
                        copiedKey === "link" ? (
                          <Check className="h-3.5 w-3.5 text-success" />
                        ) : (
                          <Link2 className="h-3.5 w-3.5" />
                        )
                      }
                      onClick={() => void handleCopyText("link", qrPortalUrl)}
                    >
                      {copiedKey === "link" ? "Tautan Disalin" : "Salin Tautan Portal"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      leftIcon={
                        copiedKey === "payload" ? (
                          <Check className="h-3.5 w-3.5 text-success" />
                        ) : (
                          <Copy className="h-3.5 w-3.5" />
                        )
                      }
                      onClick={() => void handleCopyText("payload", qrData.payload)}
                    >
                      {copiedKey === "payload" ? "Kode Disalin" : "Salin Kode"}
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      leftIcon={<Printer className="h-3.5 w-3.5" />}
                      onClick={() => window.print()}
                    >
                      Cetak Kartu
                    </Button>
                  </div>

                  <p className="text-center text-[11px] leading-relaxed text-text-muted">
                    Demi keamanan data bagi hasil Anda, memindai QR ini hanya menampilkan badge
                    identitas singkat dan tetap meminta login akun resmi Anda.
                  </p>
                </>
              ) : null}
            </CardContent>
          </Card>
        </div>
      ) : null}

      {activeSection === "profil-qr" ? (
        <div className="print:hidden">
          <AccountProfileSection compact />
        </div>
      ) : null}

      {/* Single-Product Consignment Lifecycle & StockMovement Ledger Drawer */}
      <SupplierProductDetailDrawer
        open={Boolean(selectedProduct)}
        product={selectedProduct}
        period={period}
        startDate={period === "custom" ? appliedStartDate : undefined}
        endDate={period === "custom" ? appliedEndDate : undefined}
        onClose={() => setSelectedProduct(null)}
      />

      {/* Web Fallback Shipment Submission Modal (Phase R5.1) */}
      {shipmentModalOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="supplier-shipment-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
        >
          <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-3xl border border-border bg-surface p-5 shadow-xl sm:p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id="supplier-shipment-modal-title"
                  className="text-base font-bold text-text-primary sm:text-lg"
                >
                  {createdShipment ? "Batch Delivery QR Terbit" : "Ajukan Pengiriman Baru"}
                </h3>
                <p className="mt-0.5 text-xs text-text-secondary">
                  {createdShipment
                    ? "Tunjukkan QR ini ke kasir/admin toko saat menyerahkan barang fisik."
                    : "Buat pengajuan pengiriman konsinyasi langsung via Web tanpa harus melalui WhatsApp."}
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                aria-label="Tutup modal pengiriman"
                onClick={() => setShipmentModalOpen(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>

            {createdShipment ? (
              <div className="mt-4 flex flex-col items-center gap-4">
                <div className="w-full rounded-2xl border border-success/40 bg-success/10 px-4 py-3 text-xs text-text-primary">
                  Pengiriman{" "}
                  <span className="font-mono font-bold">{createdShipment.shipment_number}</span>{" "}
                  berhasil dibuat dengan status{" "}
                  <span className="font-semibold">Menunggu Diterima</span>.
                </div>
                {createdShipment.batch_qr_png_data_uri ? (
                  <div className="flex flex-col items-center rounded-2xl border border-border bg-white p-4 text-center">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={createdShipment.batch_qr_png_data_uri}
                      alt={`Batch Delivery QR ${createdShipment.shipment_number}`}
                      className="h-44 w-44 object-contain"
                    />
                    <p className="mt-2 font-mono text-xs font-bold text-slate-900">
                      {createdShipment.batch_qr_payload}
                    </p>
                  </div>
                ) : (
                  <div className="w-full rounded-2xl bg-surface-subtle p-3 text-center font-mono text-xs text-text-primary">
                    {createdShipment.batch_qr_payload}
                  </div>
                )}
                <div className="flex w-full flex-wrap justify-end gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      if (typeof navigator !== "undefined" && navigator.clipboard) {
                        void navigator.clipboard.writeText(createdShipment.tracking_url);
                        setCopiedKey("batchLink");
                        setTimeout(() => setCopiedKey(null), 2000);
                      }
                    }}
                  >
                    {copiedKey === "batchLink" ? "Tautan Disalin" : "Salin Tautan Pelacakan"}
                  </Button>
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    onClick={() => setShipmentModalOpen(false)}
                  >
                    Selesai
                  </Button>
                </div>
              </div>
            ) : (
              <form
                className="mt-4 flex flex-col gap-3.5"
                onSubmit={(e) => {
                  e.preventDefault();
                  void (async () => {
                    const cleanItems = shipmentRows
                      .map((r) => ({
                        ...(r.product_id ? { product_id: r.product_id } : {}),
                        product_name: r.product_name.trim(),
                        quantity: Number.parseInt(r.quantity, 10),
                        unit: r.unit.trim() || "pcs",
                      }))
                      .filter((r) => r.product_name.length > 0 && Number.isFinite(r.quantity) && r.quantity > 0);
                    if (cleanItems.length === 0) {
                      setShipmentError("Lengkapi minimal 1 barang dengan jumlah lebih dari 0.");
                      return;
                    }
                    setShipmentSubmitting(true);
                    setShipmentError(null);
                    try {
                      const created = await supplierService.createMyShipment({
                        items: cleanItems,
                        ...(shipmentNotes.trim() ? { notes: shipmentNotes.trim() } : {}),
                      });
                      setCreatedShipment(created);
                      setShipments((prev) => [created, ...prev]);
                    } catch (err) {
                      setShipmentError(
                        err instanceof ApiClientError
                          ? err.userMessage
                          : "Gagal mengajukan pengiriman konsinyasi.",
                      );
                    } finally {
                      setShipmentSubmitting(false);
                    }
                  })();
                }}
              >
                {shipmentError ? <Alert tone="danger" message={shipmentError} /> : null}
                <div className="flex flex-col gap-2.5">
                  {shipmentRows.map((row, rIdx) => (
                    <div
                      key={rIdx}
                      className="grid grid-cols-1 gap-2 rounded-2xl border border-border bg-surface-subtle/50 p-3 sm:grid-cols-12"
                    >
                      <div className="sm:col-span-6">
                        <label className="mb-1 block text-[11px] font-medium text-text-muted">
                          Produk Titipan
                        </label>
                        {data.products.length > 0 ? (
                          <Select
                            aria-label={`Pilih produk baris ${rIdx + 1}`}
                            value={row.product_id}
                            options={[
                              { value: "", label: "-- Pilih produk / ketik manual --" },
                              ...data.products.map((p) => ({
                                value: p.product_id,
                                label: `${p.product_name} (${p.unit})`,
                              })),
                            ]}
                            onChange={(e) => {
                              const pid = e.target.value;
                              const prod = data.products.find((p) => p.product_id === pid);
                              setShipmentRows((prev) =>
                                prev.map((it, idx) =>
                                  idx === rIdx
                                    ? {
                                        ...it,
                                        product_id: pid,
                                        product_name: prod ? prod.product_name : it.product_name,
                                        unit: prod ? prod.unit : it.unit,
                                      }
                                    : it,
                                ),
                              );
                            }}
                          />
                        ) : null}
                        {!row.product_id ? (
                          <Input
                            className="mt-1.5"
                            placeholder="Nama barang yang dikirim"
                            value={row.product_name}
                            onChange={(e) =>
                              setShipmentRows((prev) =>
                                prev.map((it, idx) =>
                                  idx === rIdx ? { ...it, product_name: e.target.value } : it,
                                ),
                              )
                            }
                          />
                        ) : null}
                      </div>
                      <div className="sm:col-span-3">
                        <label className="mb-1 block text-[11px] font-medium text-text-muted">
                          Jumlah
                        </label>
                        <Input
                          type="number"
                          min={1}
                          aria-label={`Jumlah baris ${rIdx + 1}`}
                          value={row.quantity}
                          onChange={(e) =>
                            setShipmentRows((prev) =>
                              prev.map((it, idx) =>
                                idx === rIdx ? { ...it, quantity: e.target.value } : it,
                              ),
                            )
                          }
                        />
                      </div>
                      <div className="flex items-end gap-1.5 sm:col-span-3">
                        <div className="flex-1">
                          <label className="mb-1 block text-[11px] font-medium text-text-muted">
                            Satuan
                          </label>
                          <Input
                            aria-label={`Satuan baris ${rIdx + 1}`}
                            value={row.unit}
                            onChange={(e) =>
                              setShipmentRows((prev) =>
                                prev.map((it, idx) =>
                                  idx === rIdx ? { ...it, unit: e.target.value } : it,
                                ),
                              )
                            }
                          />
                        </div>
                        {shipmentRows.length > 1 ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            aria-label={`Hapus baris ${rIdx + 1}`}
                            onClick={() =>
                              setShipmentRows((prev) => prev.filter((_, idx) => idx !== rIdx))
                            }
                          >
                            <Trash2 className="h-3.5 w-3.5 text-danger" />
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  ))}
                </div>

                <div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    leftIcon={<Plus className="h-3.5 w-3.5" />}
                    onClick={() =>
                      setShipmentRows((prev) => [
                        ...prev,
                        { product_id: "", product_name: "", quantity: "1", unit: "pcs" },
                      ])
                    }
                  >
                    Tambah Baris Barang
                  </Button>
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-text-secondary">
                    Catatan Pengiriman (Opsional)
                  </label>
                  <Textarea
                    rows={2}
                    placeholder="Contoh: Dikirim pukul 09.00 WIB oleh kurir internal"
                    value={shipmentNotes}
                    onChange={(e) => setShipmentNotes(e.target.value)}
                  />
                </div>

                <div className="flex justify-end gap-2 pt-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setShipmentModalOpen(false)}
                  >
                    Batal
                  </Button>
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    isLoading={shipmentSubmitting}
                  >
                    Kirim &amp; Terbitkan Batch QR
                  </Button>
                </div>
              </form>
            )}
          </div>
        </div>
      ) : null}

      {/* Optional Join Mitra UMKM via 6-Character Partner Token Modal */}
      {joinModalOpen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="supplier-join-umkm-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-sm rounded-3xl border border-border bg-surface p-5 shadow-xl sm:p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id="supplier-join-umkm-title"
                  className="text-base font-bold text-text-primary"
                >
                  Tambah Mitra UMKM
                </h3>
                <p className="mt-0.5 text-xs text-text-muted">
                  Masukkan token 6 karakter dari akun Mitra UMKM.
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                aria-label="Tutup modal tambah mitra"
                onClick={() => setJoinModalOpen(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>

            <form
              className="mt-4 flex flex-col gap-3.5"
              onSubmit={(e) => {
                e.preventDefault();
                void (async () => {
                  const cleaned = joinTokenInput.replace(/[\s-]+/g, "").toUpperCase();
                  if (!/^[A-Z0-9]{6}$/.test(cleaned)) {
                    setJoinError("Token harus gabungan 6 huruf dan angka.");
                    return;
                  }
                  setJoinSubmitting(true);
                  setJoinError(null);
                  try {
                    const res = await supplierService.joinUmkmPartnerByToken({
                      partner_token: cleaned,
                      switch_now: true,
                    });
                    if (res.access_token) {
                      setAccessToken(res.access_token, res.expires_in ?? 900);
                    }
                    setPartners(res.partners);
                    setActivePartnerStoreId(res.active_store_id);
                    setQrData(null);
                    setJoinModalOpen(false);
                    setJoinSuccessMsg(
                      `Berhasil terhubung ke ${res.joined_partner.store_name} (${res.joined_partner.supplier_code}).`,
                    );
                    await loadPortal({ silent: true });
                  } catch (err) {
                    setJoinError(
                      err instanceof ApiClientError
                        ? err.userMessage
                        : "Token Mitra UMKM tidak ditemukan.",
                    );
                  } finally {
                    setJoinSubmitting(false);
                  }
                })();
              }}
            >
              {joinError ? <Alert tone="danger" message={joinError} /> : null}
              <Input
                label="Token Mitra UMKM"
                placeholder="K7M4P9"
                maxLength={6}
                value={joinTokenInput}
                onChange={(e) =>
                  setJoinTokenInput(e.target.value.replace(/[^a-zA-Z0-9]/g, "").toUpperCase())
                }
                className="text-center font-mono text-lg font-bold tracking-[0.28em] uppercase"
              />
              <div className="flex justify-end gap-2 pt-1">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setJoinModalOpen(false)}
                >
                  Batal
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  disabled={joinTokenInput.length !== 6}
                  isLoading={joinSubmitting}
                >
                  Hubungkan
                </Button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      {/* Self-service Settlement Dispute Modal (Phase R5.1) */}
      {disputeTarget ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="supplier-dispute-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-3xl border border-border bg-surface p-5 shadow-xl sm:p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id="supplier-dispute-modal-title"
                  className="text-base font-bold text-text-primary"
                >
                  Ajukan Sanggahan Bagi Hasil
                </h3>
                <p className="mt-0.5 text-xs text-text-secondary">
                  Statement{" "}
                  <span className="font-mono font-semibold">{disputeTarget.statement_number}</span>
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                aria-label="Tutup modal sanggahan"
                onClick={() => setDisputeTarget(null)}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
            <form
              className="mt-4 flex flex-col gap-3.5"
              onSubmit={(e) => {
                e.preventDefault();
                void (async () => {
                  const trimmed = disputeReason.trim();
                  if (trimmed.length < 5) {
                    setDisputeError("Jelaskan alasan sanggahan minimal 5 karakter.");
                    return;
                  }
                  setDisputeSubmitting(true);
                  setDisputeError(null);
                  try {
                    await supplierService.disputeMySettlement(disputeTarget.id, trimmed);
                    setDisputeSuccessMsg(
                      `Sanggahan untuk ${disputeTarget.statement_number} telah dikirim ke pemilik toko.`,
                    );
                    setDisputeTarget(null);
                    await loadPortal({ silent: true });
                  } catch (err) {
                    setDisputeError(
                      err instanceof ApiClientError
                        ? err.userMessage
                        : "Gagal mengirim sanggahan statement.",
                    );
                  } finally {
                    setDisputeSubmitting(false);
                  }
                })();
              }}
            >
              {disputeError ? <Alert tone="danger" message={disputeError} /> : null}
              <div>
                <label
                  htmlFor="dispute-reason-input"
                  className="mb-1 block text-xs font-medium text-text-secondary"
                >
                  Alasan / Selisih yang Perlu Diperiksa
                </label>
                <Textarea
                  id="dispute-reason-input"
                  rows={3}
                  placeholder="Contoh: Jumlah terjual di periode ini berbeda 2 box dengan bukti pengiriman."
                  value={disputeReason}
                  onChange={(e) => setDisputeReason(e.target.value)}
                />
              </div>
              <div className="flex justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setDisputeTarget(null)}
                >
                  Batal
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  isLoading={disputeSubmitting}
                >
                  Kirim Sanggahan
                </Button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </div>
  );
}
