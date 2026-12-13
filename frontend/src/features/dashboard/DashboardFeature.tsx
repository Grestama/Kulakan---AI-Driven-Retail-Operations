"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  BookOpen,
  Boxes,
  Calendar,
  ChevronDown,
  Clock,
  CreditCard,
  FileText,
  HandCoins,
  Layers,
  LayoutDashboard,
  MoreHorizontal,
  PackageCheck,
  PackagePlus,
  Receipt,
  RefreshCw,
  ScanLine,
  Store,
  TrendingUp,
  Users,
  Zap,
} from "lucide-react";
import { dashboardService, notificationService, ocrService, systemService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { canAccessRoute, hasPermission } from "@/lib/permissions/rbac";
import { resolveOcrOperationalStatus } from "@/lib/config/moduleStatus";
import {
  publishUnreadCount,
  registerUnreadCountProvider,
} from "@/lib/notifications/unreadSync";
import { formatCurrencyIDR, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { KULAKAN_CHART_COLORS as KULAKAN_COLORS } from "@/styles/tokens";
import { ApiClientError } from "@/types/api";
import type {
  DashboardExpirySummaryResponse,
  DashboardOverviewResponse,
  DashboardPeriodPreset,
} from "@/types/dashboard";
import type { NotificationItem } from "@/types/notification";
import type { OCRDocumentItem } from "@/types/ocr";
import type { SystemCapabilitiesResponse } from "@/types/system";
import type { KitchenOperationalSummaryResponse } from "@/types/kitchen";
import type { ProcurementDashboardSummaryResponse } from "@/types/procurement";
import {
  DashboardSkeleton,
  EmptyState,
  ErrorState,
  InlineLoader,
  useToast,
} from "@/components/feedback";
import {
  CurrencyDisplay,
  DataQualityWarningTrigger,
  DateTapeLabel,
  FeatureStatusBadge,
  StockStatusBadge,
} from "@/components/shared";
import { PrioritasHariIniCard } from "@/features/dashboard/PrioritasHariIniCard";
import {
  AmbientBackground,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  CompositionDonutChart,
  DropdownMenu,
  Input,
  type DropdownMenuItem,
  InteractiveBarChart,
  IsometricCommerce3D,
  KpiCard,
  PageHeader,
  ScrollReveal,
  StackedProportionBar,
  StatusBadge,
  Tabs,
  type HorizontalBarDatum,
} from "@/components/ui";

const PERIOD_OPTIONS: Array<{ value: DashboardPeriodPreset; label: string }> = [
  { value: "today", label: "Hari Ini" },
  { value: "yesterday", label: "Kemarin" },
  { value: "last_7_days", label: "7 Hari" },
  { value: "current_month", label: "Bulan Ini" },
  { value: "custom", label: "Kustom" },
];

type BreakdownTab = "payments" | "transactions" | "expenses";
type ActivityTab = "notifications" | "receipts";

const PAYMENT_METHOD_LABELS: Record<string, string> = {
  cash: "Tunai",
  qris: "QRIS Dinamis",
  dynamic_qris: "QRIS Dinamis",
  transfer: "Transfer Bank",
  ewallet: "Dompet Digital",
};

const TX_STATUS_LABELS: Record<string, { label: string; color: string }> = {
  paid: { label: "Lunas", color: KULAKAN_COLORS.success },
  awaiting_payment: { label: "Menunggu QRIS", color: KULAKAN_COLORS.primaryLight },
  awaiting_confirmation: { label: "Menunggu Konfirmasi", color: KULAKAN_COLORS.secondary },
  draft: { label: "Draf", color: KULAKAN_COLORS.textMuted },
  failed: { label: "Gagal", color: KULAKAN_COLORS.danger },
  expired: { label: "Kedaluwarsa", color: KULAKAN_COLORS.warning },
  cancelled: { label: "Dibatalkan", color: KULAKAN_COLORS.borderStrong },
};

const EXPENSE_CATEGORY_LABELS: Record<string, string> = {
  inventory_purchase: "Belanja Stok",
  packaging: "Kemasan",
  utilities: "Utilitas / Listrik",
  logistics: "Ongkir & Logistik",
  salary: "Gaji / Upah",
  rent: "Sewa Tempat",
  maintenance: "Perawatan",
  marketing: "Promosi",
  other: "Lainnya",
};

function toSafeNumber(value: string | number | null | undefined): number {
  if (typeof value === "number") return Number.isFinite(value) ? value : 0;
  if (typeof value === "string") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
}

function getNotificationActionHref(item: NotificationItem): { href: string; label: string } {
  switch (item.notification_type) {
    case "expiry_warning":
    case "low_stock":
      return { href: "/inventory", label: "Buka Inventori" };
    case "reconciliation_review":
    case "report_approval_required":
      return { href: "/reports", label: "Buka Laporan" };
    default:
      return { href: "/pos", label: "Lihat Transaksi" };
  }
}

export function DashboardFeature() {
  const router = useRouter();
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [period, setPeriod] = React.useState<DashboardPeriodPreset>("today");
  const [startDate, setStartDate] = React.useState("");
  const [endDate, setEndDate] = React.useState("");
  const [breakdownTab, setBreakdownTab] = React.useState<BreakdownTab>("payments");
  const [activityTab, setActivityTab] = React.useState<ActivityTab>("notifications");

  const [overview, setOverview] = React.useState<DashboardOverviewResponse | null>(null);
  const [expirySummary, setExpirySummary] = React.useState<DashboardExpirySummaryResponse | null>(
    null,
  );
  const [alerts, setAlerts] = React.useState<NotificationItem[]>([]);
  const [recentReceipts, setRecentReceipts] = React.useState<OCRDocumentItem[] | null>(null);
  const [capabilities, setCapabilities] = React.useState<SystemCapabilitiesResponse | null>(null);
  const [kitchenSummary, setKitchenSummary] =
    React.useState<KitchenOperationalSummaryResponse | null>(null);
  const [procurementSummary, setProcurementSummary] =
    React.useState<ProcurementDashboardSummaryResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [isEvaluating, setIsEvaluating] = React.useState(false);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const canManageNotif = hasPermission(user, "notifications:manage");
  const canReadOcr = hasPermission(user, "ocr:process");

  const quickActions = React.useMemo(() => {
    const items: Array<{
      href: string;
      label: string;
      icon: React.ReactNode;
      toneCls: string;
    }> = [];
    if (canAccessRoute(user, "/ocr")) {
      items.push({
        href: "/ocr",
        label: "Scan Nota",
        icon: <ScanLine className="h-3.5 w-3.5" />,
        toneCls:
          "border-secondary-outline bg-secondary-soft text-on-secondary-container hover:bg-secondary hover:text-secondary-foreground hover:border-secondary-outline-hover",
      });
    }
    if (canAccessRoute(user, "/inventory")) {
      items.push({
        href: "/inventory",
        label: "Stok & Batch",
        icon: <Layers className="h-3.5 w-3.5" />,
        toneCls:
          "border-success-border bg-success-soft text-success hover:bg-success hover:text-text-inverse hover:border-success",
      });
    }
    if (canAccessRoute(user, "/suppliers")) {
      items.push({
        href: "/suppliers",
        label: "Pemasok",
        icon: <Users className="h-3.5 w-3.5" />,
        toneCls:
          "border-warning-border bg-warning-soft text-warning hover:bg-warning hover:text-text-inverse hover:border-warning",
      });
    }
    if (canAccessRoute(user, "/consignment")) {
      items.push({
        href: "/consignment",
        label: "Konsinyasi",
        icon: <PackagePlus className="h-3.5 w-3.5" />,
        toneCls:
          "border-info-border bg-info-soft text-info hover:bg-info hover:text-text-inverse hover:border-info",
      });
    }
    if (canAccessRoute(user, "/pos")) {
      items.push({
        href: "/pos",
        label: "Kasir POS",
        icon: <Store className="h-3.5 w-3.5" />,
        toneCls:
          "border-primary-border bg-primary-soft text-primary hover:bg-primary hover:text-primary-foreground hover:border-primary-outline",
      });
    }
    return items;
  }, [user]);

  const loadDashboard = React.useCallback(async () => {
    if (period === "custom" && (!startDate || !endDate)) {
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const query =
        period === "custom"
          ? { period, start_date: startDate, end_date: endDate }
          : { period };

      const [ovRes, expRes, notifRes] = await Promise.all([
        dashboardService.getOverview(query),
        dashboardService.getExpirySummary({ limit: 6, offset: 0 }),
        notificationService
          .listNotifications({ is_resolved: false, limit: 5, offset: 0 })
          .catch(() => null),
      ]);

      setOverview(ovRes);
      setExpirySummary(expRes);
      setAlerts(notifRes?.items ?? []);
      publishUnreadCount(
        notifRes ? notifRes.unread_count : ovRes.alerts.unread_notifications_count,
      );
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat dashboard",
              userMessage: "Ringkasan operasional tidak dapat dimuat saat ini.",
              nextStep: "Periksa koneksi lalu coba muat ulang.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, [period, startDate, endDate]);

  React.useEffect(() => {
    if (!canReadOcr) {
      setRecentReceipts(null);
      return;
    }
    let active = true;
    ocrService
      .listDocuments({ limit: 5, offset: 0 })
      .then((res) => {
        if (active) setRecentReceipts(res.items);
      })
      .catch(() => {
        if (active) setRecentReceipts(null);
      });
    return () => {
      active = false;
    };
  }, [canReadOcr]);

  React.useEffect(() => {
    return registerUnreadCountProvider();
  }, []);

  React.useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  React.useEffect(() => {
    let active = true;
    systemService
      .getCapabilities()
      .then((res) => {
        if (active) setCapabilities(res);
      })
      .catch(() => {
        // Non-blocking runtime capability hint
      });
    dashboardService
      .getKitchenSummary?.()
      ?.then((res) => {
        if (active) setKitchenSummary(res);
      })
      .catch(() => {
        // Non-blocking kitchen summary
      });
    dashboardService
      .getProcurementSummary?.()
      ?.then((res) => {
        if (active) setProcurementSummary(res);
      })
      .catch(() => {
        // Non-blocking procurement summary
      });
    return () => {
      active = false;
    };
  }, []);

  const handleEvaluateAlerts = async () => {
    setIsEvaluating(true);
    try {
      const res = await notificationService.evaluateAlerts();
      pushToast({
        tone: "success",
        title: "Peringatan diperbarui",
        message: `${res.created_count} baru, ${res.auto_resolved_count} selesai otomatis.`,
      });
      await loadDashboard();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memeriksa peringatan",
        message: apiErr?.userMessage ?? "Coba kembali beberapa saat lagi.",
      });
    } finally {
      setIsEvaluating(false);
    }
  };

  const handleMarkNotificationRead = async (item: NotificationItem) => {
    if (item.is_read) return;
    try {
      const updated = await notificationService.markAsRead(item.id);
      setAlerts((prev) => prev.map((row) => (row.id === item.id ? updated : row)));
    } catch {
      // Non-blocking
    }
  };

  const urgentBatches = React.useMemo(() => {
    if (!expirySummary) return [];
    return [
      ...expirySummary.expired_batches,
      ...expirySummary.near_expiry_batches,
    ].slice(0, 6);
  }, [expirySummary]);

  const pendingReviewCount = React.useMemo(() => {
    if (!recentReceipts) return null;
    return recentReceipts.filter(
      (d) => d.processing_status === "extracted" || d.processing_status === "needs_review",
    ).length;
  }, [recentReceipts]);

  const salesDonutSegments = React.useMemo(() => {
    if (!overview) return [];
    const storeOwned = toSafeNumber(overview.revenue.store_owned_net_sales);
    const consignment = toSafeNumber(overview.revenue.consignment_net_sales);
    return [
      {
        id: "store_owned",
        label: "Milik Toko",
        value: storeOwned,
        displayValue: formatCurrencyIDR(overview.revenue.store_owned_net_sales),
        color: KULAKAN_COLORS.primary,
        hint: "Barang kulakan toko",
      },
      {
        id: "consignment",
        label: "Titipan Konsinyasi",
        value: consignment,
        displayValue: formatCurrencyIDR(overview.revenue.consignment_net_sales),
        color: KULAKAN_COLORS.secondary,
        hint: `${formatNumber(overview.consignment.consignment_units_sold)} unit terjual`,
      },
    ];
  }, [overview]);

  const inventoryStackSegments = React.useMemo(() => {
    if (!overview) return [];
    const inv = overview.inventory;
    const storeAvail = inv.store_owned_available_units ?? 0;
    const consAvail = inv.consignment_available_units ?? 0;
    const reserved = inv.total_reserved_units ?? 0;
    const expired = inv.expired_stock_units ?? 0;
    const inspection = inv.pending_inspection_units ?? 0;

    return [
      {
        id: "store_avail",
        label: "Milik Toko",
        value: storeAvail,
        displayValue: `${formatNumber(storeAvail)} unit`,
        color: KULAKAN_COLORS.primary,
      },
      {
        id: "cons_avail",
        label: "Konsinyasi",
        value: consAvail,
        displayValue: `${formatNumber(consAvail)} unit`,
        color: KULAKAN_COLORS.secondary,
      },
      {
        id: "reserved",
        label: "Tereservasi",
        value: reserved,
        displayValue: `${formatNumber(reserved)} unit`,
        color: KULAKAN_COLORS.info,
      },
      {
        id: "inspection",
        label: "Perlu Cek",
        value: inspection,
        displayValue: `${formatNumber(inspection)} unit`,
        color: KULAKAN_COLORS.warning,
      },
      {
        id: "expired",
        label: "Kedaluwarsa",
        value: expired,
        displayValue: `${formatNumber(expired)} unit`,
        color: KULAKAN_COLORS.danger,
      },
    ];
  }, [overview]);

  const breakdownItems = React.useMemo<HorizontalBarDatum[]>(() => {
    if (!overview) return [];

    if (breakdownTab === "payments") {
      const methods = overview.payments.method_breakdown ?? [];
      if (methods.length > 0) {
        return methods.map((m, idx) => ({
          id: m.payment_method,
          label:
            PAYMENT_METHOD_LABELS[m.payment_method] ??
            m.payment_method.replace(/_/g, " ").toUpperCase(),
          value: toSafeNumber(m.amount_received),
          displayValue: formatCurrencyIDR(m.amount_received),
          subLabel: `${formatNumber(m.transaction_count)} trx`,
          color: idx % 2 === 0 ? KULAKAN_COLORS.primary : KULAKAN_COLORS.secondary,
        }));
      }
      const cashVal = toSafeNumber(overview.payments.cash_payments_received);
      const digitalVal = toSafeNumber(overview.payments.digital_payments_received);
      if (cashVal === 0 && digitalVal === 0) return [];
      return [
        {
          id: "cash",
          label: "Tunai",
          value: cashVal,
          displayValue: formatCurrencyIDR(overview.payments.cash_payments_received),
          color: KULAKAN_COLORS.primary,
        },
        {
          id: "digital",
          label: "Digital / QRIS",
          value: digitalVal,
          displayValue: formatCurrencyIDR(overview.payments.digital_payments_received),
          color: KULAKAN_COLORS.secondary,
        },
      ];
    }

    if (breakdownTab === "transactions") {
      const rows = overview.transactions.status_breakdown ?? [];
      if (rows.length > 0) {
        return rows.map((row) => {
          const meta = TX_STATUS_LABELS[row.status] ?? {
            label: row.status.replace(/_/g, " "),
            color: KULAKAN_COLORS.primaryLight,
          };
          return {
            id: row.status,
            label: meta.label,
            value: row.count,
            displayValue: `${formatNumber(row.count)} transaksi`,
            subLabel: formatCurrencyIDR(row.amount),
            color: meta.color,
          };
        });
      }
      const total = overview.transactions.total_transactions ?? 0;
      if (total === 0) return [];
      return [
        {
          id: "paid",
          label: "Lunas",
          value: overview.transactions.paid_count,
          displayValue: `${formatNumber(overview.transactions.paid_count)} transaksi`,
          color: KULAKAN_COLORS.success,
        },
        {
          id: "awaiting_payment",
          label: "Menunggu QRIS",
          value: overview.transactions.awaiting_payment_count ?? 0,
          displayValue: `${formatNumber(overview.transactions.awaiting_payment_count ?? 0)} transaksi`,
          color: KULAKAN_COLORS.primaryLight,
        },
      ];
    }

    const categories = Object.entries(overview.expenses.by_category ?? {});
    return categories
      .map(([cat, amount], idx) => ({
        id: cat,
        label: EXPENSE_CATEGORY_LABELS[cat] ?? cat.replace(/_/g, " "),
        value: toSafeNumber(amount),
        displayValue: formatCurrencyIDR(amount),
        color:
          idx % 3 === 0
            ? KULAKAN_COLORS.secondary
            : idx % 3 === 1
              ? KULAKAN_COLORS.primary
              : KULAKAN_COLORS.primaryLight,
      }))
      .filter((item) => item.value > 0)
      .sort((a, b) => b.value - a.value);
  }, [overview, breakdownTab]);

  const periodRangeLabel = overview
    ? overview.period_start === overview.period_end
      ? `Periode ${overview.period_start}`
      : `Periode ${overview.period_start} – ${overview.period_end}`
    : undefined;

  const activePeriodLabel =
    PERIOD_OPTIONS.find((opt) => opt.value === period)?.label ?? "Hari Ini";

  const mobileHeaderMenuItems = React.useMemo<DropdownMenuItem[]>(() => {
    const items: DropdownMenuItem[] = [];
    if (canManageNotif) {
      items.push({
        id: "evaluate-alerts",
        label: isEvaluating ? "Memeriksa Peringatan..." : "Periksa Peringatan",
        description: "Evaluasi stok kritis & batch kedaluwarsa",
        icon: <Bell className="h-4 w-4 text-primary" />,
        disabled: isEvaluating,
        onSelect: () => {
          void handleEvaluateAlerts();
        },
      });
    }
    items.push({
      id: "guide",
      label: "Panduan & FAQ",
      description: "Tata cara penggunaan & persyaratan",
      icon: <BookOpen className="h-4 w-4 text-text-secondary" />,
      onSelect: () => router.push("/guide"),
    });
    return items;
  }, [canManageNotif, isEvaluating, router]); // eslint-disable-line react-hooks/exhaustive-deps

  const mobilePeriodItems = React.useMemo<DropdownMenuItem[]>(
    () =>
      PERIOD_OPTIONS.map((opt) => ({
        id: `period-${opt.value}`,
        label: opt.label,
        active: period === opt.value,
        onSelect: () => setPeriod(opt.value),
      })),
    [period],
  );

  const mobileQuickActionItems = React.useMemo<DropdownMenuItem[]>(
    () =>
      quickActions.map((qa) => ({
        id: `qa-${qa.href}`,
        label: qa.label,
        icon: qa.icon,
        onSelect: () => router.push(qa.href),
      })),
    [quickActions, router],
  );

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Dashboard Operasional"
        icon={<LayoutDashboard className="h-5 w-5" />}
        accentTone="secondary"
        breadcrumbs={[{ label: "Kulakan" }, { label: "Dashboard" }]}
        badge={
          <div className="flex flex-wrap items-center gap-1.5">
            {periodRangeLabel ? <Badge tone="info">{periodRangeLabel}</Badge> : null}
            {capabilities ? (
              <FeatureStatusBadge
                status={capabilities.ocr.status}
                label={`OCR: ${capabilities.ocr.label}`}
              />
            ) : null}
          </div>
        }
        actions={
          <>
            {/* Compact Phone Action Bar: Primary CTA + Refresh + Overflow Dropdown */}
            <div className="flex w-full items-center gap-2 md:hidden">
              {canAccessRoute(user, "/ocr") ? (
                <Link href="/ocr" className="flex-1 min-w-0">
                  <Button
                    variant="secondary"
                    size="sm"
                    fullWidth
                    leftIcon={<ScanLine className="h-4 w-4" />}
                  >
                    Catat Nota
                  </Button>
                </Link>
              ) : null}
              <Button
                variant="outline"
                size="sm"
                aria-label="Segarkan data dashboard"
                isLoading={isLoading && Boolean(overview)}
                disabled={isLoading}
                onClick={() => void loadDashboard()}
                className="w-9 shrink-0 px-0"
                leftIcon={
                  !(isLoading && Boolean(overview)) ? (
                    <RefreshCw className="h-4 w-4" />
                  ) : undefined
                }
              />
              <DropdownMenu
                triggerLabel="Menu aksi lainnya"
                align="right"
                items={mobileHeaderMenuItems}
                trigger={
                  <span className="inline-flex h-9 items-center gap-1 whitespace-nowrap rounded-full border-2 border-border-strong bg-surface px-3 text-xs font-bold text-text-primary shadow-xs transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary">
                    <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                    <span>Lainnya</span>
                  </span>
                }
              />
            </div>

            {/* Desktop Full Action Row */}
            <div className="hidden flex-wrap items-center gap-2 md:flex">
              {isLoading && overview ? <InlineLoader label="Memperbarui..." /> : null}
              {canAccessRoute(user, "/ocr") ? (
                <Link href="/ocr">
                  <Button
                    variant="secondary"
                    size="sm"
                    leftIcon={<ScanLine className="h-4 w-4" />}
                  >
                    Catat Nota
                  </Button>
                </Link>
              ) : null}
              {canManageNotif ? (
                <Button
                  variant="outline"
                  size="sm"
                  isLoading={isEvaluating}
                  onClick={() => void handleEvaluateAlerts()}
                  leftIcon={<Bell className="h-4 w-4" />}
                >
                  Cek Alert
                </Button>
              ) : null}
              <Button
                variant="outline"
                size="sm"
                isLoading={isLoading && Boolean(overview)}
                disabled={isLoading}
                onClick={() => void loadDashboard()}
                leftIcon={<RefreshCw className="h-4 w-4" />}
              >
                Segarkan
              </Button>
              <Link href="/guide">
                <Button variant="soft" size="sm" leftIcon={<BookOpen className="h-4 w-4" />}>
                  Panduan
                </Button>
              </Link>
            </div>
          </>
        }
      />

      {/* Period Filter + Quick Access Bar (Clean 2-Dropdown Bar on Phone, Segmented Pills on Desktop) */}
      <div className="kulakan-container-pop rounded-2xl border border-border bg-surface p-2.5 shadow-sm">
        {/* Phone Compact 2-Column Dropdown Bar */}
        <div className="flex flex-col gap-2.5 md:hidden">
          <div
            className={
              mobileQuickActionItems.length > 0
                ? "grid grid-cols-2 gap-2"
                : "grid grid-cols-1"
            }
          >
            <DropdownMenu
              fullWidth
              align="left"
              triggerLabel="Pilih periode ringkas"
              items={mobilePeriodItems}
              header={
                <p className="text-[11px] font-bold uppercase tracking-wider text-text-muted">
                  Rentang Waktu
                </p>
              }
              trigger={
                <span className="flex min-h-10 w-full items-center justify-between gap-2 rounded-full border-2 border-primary-outline bg-primary px-3.5 text-xs font-bold text-primary-foreground shadow-xs">
                  <span className="inline-flex min-w-0 items-center gap-1.5">
                    <Calendar className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span className="truncate">{activePeriodLabel}</span>
                  </span>
                  <ChevronDown className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                </span>
              }
            />

            {mobileQuickActionItems.length > 0 ? (
              <DropdownMenu
                fullWidth
                align="right"
                triggerLabel="Menu akses cepat"
                items={mobileQuickActionItems}
                header={
                  <p className="text-[11px] font-bold uppercase tracking-wider text-text-muted">
                    Pintasan Modul
                  </p>
                }
                trigger={
                  <span className="flex min-h-10 w-full items-center justify-between gap-2 rounded-full border-2 border-secondary-outline bg-secondary-soft px-3.5 text-xs font-bold text-on-secondary-container shadow-xs">
                    <span className="inline-flex min-w-0 items-center gap-1.5">
                      <Zap className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span className="truncate">Akses Cepat</span>
                    </span>
                    <ChevronDown className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  </span>
                }
              />
            ) : null}
          </div>

          {period === "custom" ? (
            <div className="grid grid-cols-2 gap-2 border-t-2 border-border-subtle pt-2.5">
              <Input
                type="date"
                label="Mulai"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
              />
              <Input
                type="date"
                label="Sampai"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
              />
              <Button
                variant="primary"
                size="sm"
                fullWidth
                className="col-span-2"
                disabled={!startDate || !endDate}
                onClick={() => void loadDashboard()}
              >
                Terapkan Periode
              </Button>
            </div>
          ) : null}
        </div>

        {/* Desktop Segmented Period Pills + Quick Access Chips */}
        <div className="hidden flex-wrap items-center justify-between gap-3 md:flex">
          <div
            role="group"
            aria-label="Filter periode dashboard"
            className="inline-flex flex-wrap items-center gap-1.5 rounded-full border-2 border-border bg-surface-subtle p-1"
          >
            {PERIOD_OPTIONS.map((opt) => {
              const active = period === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setPeriod(opt.value)}
                  aria-pressed={active}
                  className={`min-h-9 rounded-full border-2 px-3.5 text-xs font-semibold transition-[background-color,color,border-color,box-shadow,transform] duration-150 active:scale-[0.98] cursor-pointer sm:text-sm ${
                    active
                      ? "border-primary-outline bg-primary text-primary-foreground shadow-xs"
                      : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          {period === "custom" ? (
            <div className="flex flex-wrap items-end gap-2 px-1">
              <Input
                type="date"
                label="Mulai"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                containerClassName="w-40"
              />
              <Input
                type="date"
                label="Sampai"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                containerClassName="w-40"
              />
              <Button
                variant="primary"
                size="sm"
                disabled={!startDate || !endDate}
                onClick={() => void loadDashboard()}
              >
                Terapkan
              </Button>
            </div>
          ) : quickActions.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 hidden text-[11px] font-bold uppercase tracking-wider text-text-muted xl:inline">
                Akses Cepat
              </span>
              {quickActions.map((qa) => (
                <Link
                  key={qa.href}
                  href={qa.href}
                  className={`group inline-flex h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border-2 px-3 text-xs font-semibold transition-[background-color,color,border-color,transform] duration-150 active:scale-[0.98] ${qa.toneCls}`}
                >
                  <span aria-hidden="true" className="shrink-0">
                    {qa.icon}
                  </span>
                  <span>{qa.label}</span>
                </Link>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      {isLoading && !overview ? (
        <DashboardSkeleton />
      ) : error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          nextStep={error.nextStep}
          requestId={error.requestId}
          onRetry={() => void loadDashboard()}
        />
      ) : overview ? (
        <>
          <DataQualityWarningTrigger warnings={overview.data_quality_warnings} />

          {/* Row 1: Actionable Daily Priorities */}
          <PrioritasHariIniCard />

          {/* Row 2: 4 Core Consolidated KPIs (High-contrast, zero duplication) */}
          <section aria-label="Ringkasan Operasional" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KpiCard
              label="Stok Layak Jual"
              icon={<Boxes className="h-4 w-4" />}
              iconTone="primary"
              className="animate-card-enter stagger-1"
              value={
                <>
                  {formatNumber(overview.inventory.total_available_sellable_units)}{" "}
                  <span className="text-sm font-medium text-text-muted">unit</span>
                </>
              }
              subtitle={
                <>
                  Toko {formatNumber(overview.inventory.store_owned_available_units)} &middot;
                  Titipan {formatNumber(overview.inventory.consignment_available_units)}
                </>
              }
              footer={
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  {overview.inventory.out_of_stock_products_count > 0 ? (
                    <StockStatusBadge status="out_of_stock" />
                  ) : overview.inventory.low_stock_products_count > 0 ? (
                    <StockStatusBadge status="low_stock" />
                  ) : (
                    <StockStatusBadge status="available" />
                  )}
                  {overview.inventory.low_stock_products_count > 0 ? (
                    <Badge tone="warning">
                      {overview.inventory.low_stock_products_count} kritis
                    </Badge>
                  ) : (
                    <span className="text-[11px] font-medium text-text-muted tabular-nums">
                      {formatNumber(overview.inventory.active_products_count)} produk
                    </span>
                  )}
                </div>
              }
            />

            <KpiCard
              label="Pantauan Kedaluwarsa"
              icon={<Clock className="h-4 w-4" />}
              iconTone={
                overview.expiry.near_expiry_batches_count > 0 ||
                overview.expiry.expired_batches_count > 0 ||
                overview.expiry.unknown_expiry_batches_count > 0
                  ? "warning"
                  : "primary"
              }
              className="animate-card-enter stagger-2"
              value={
                <>
                  {formatNumber(overview.expiry.near_expiry_batches_count)}{" "}
                  <span className="text-sm font-medium text-text-muted">dekat ED</span>
                </>
              }
              subtitle={
                <>
                  Perlu cek: {formatNumber(overview.expiry.unknown_expiry_batches_count)} &middot;
                  Lewat: {formatNumber(overview.expiry.expired_batches_count)}
                </>
              }
              footer={
                <Link
                  href="/inventory?tab=expiry"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  Cek urutan FEFO <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              }
            />

            <KpiCard
              label="Nota Perlu Diperiksa"
              icon={<FileText className="h-4 w-4" />}
              iconTone={pendingReviewCount && pendingReviewCount > 0 ? "warning" : "secondary"}
              className="animate-card-enter stagger-3"
              value={
                pendingReviewCount !== null ? (
                  <>
                    {formatNumber(pendingReviewCount)}{" "}
                    <span className="text-sm font-medium text-text-muted">nota</span>
                  </>
                ) : (
                  <span className="text-lg">0 nota</span>
                )
              }
              subtitle={
                recentReceipts !== null
                  ? `${formatNumber(recentReceipts.length)} nota terbaru tercatat`
                  : "Belum ada antrean nota"
              }
              footer={
                canAccessRoute(user, "/ocr") ? (
                  <Link
                    href="/ocr"
                    className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                  >
                    Buka antrean nota <ArrowUpRight className="h-3.5 w-3.5" />
                  </Link>
                ) : null
              }
            />

            <KpiCard
              label="Peringatan Aktif"
              icon={<AlertTriangle className="h-4 w-4" />}
              iconTone={
                overview.alerts.critical_unresolved_count > 0
                  ? "danger"
                  : overview.alerts.unresolved_alerts_count > 0
                    ? "warning"
                    : "success"
              }
              className="animate-card-enter stagger-4"
              value={formatNumber(overview.alerts.unresolved_alerts_count)}
              subtitle={
                <>
                  {formatNumber(overview.alerts.unread_notifications_count)} belum dibaca &middot;{" "}
                  {formatNumber(overview.alerts.critical_unresolved_count)} kritis
                </>
              }
              footer={
                <Link
                  href="/settings"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  Atur batas peringatan <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              }
            />
          </section>

          {/* Row 3: Hero Revenue Panel + Consignment & Payment Status */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <Card
              variant="hero"
              padding="lg"
              emphasis="strong"
              className="animate-card-enter stagger-2 flex flex-col justify-between overflow-hidden lg:col-span-8"
            >
              <AmbientBackground variant="hero" />

              <div className="relative z-10 flex flex-col gap-4 sm:flex-row sm:items-stretch sm:justify-between">
                <div className="flex min-w-0 flex-1 flex-col justify-center">
                  <div>
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-3 py-1 text-xs font-bold text-secondary-foreground shadow-xs">
                      <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />
                      Omzet Terealisasi
                    </span>
                  </div>
                  <p className="mt-4 text-3xl font-bold tracking-tight text-hero-foreground sm:text-4xl xl:text-[2.65rem]">
                    <CurrencyDisplay amount={overview.revenue.net_sales} />
                  </p>
                  <p className="mt-2 text-sm text-hero-foreground/85">
                    {formatNumber(overview.transactions.paid_count)} transaksi lunas dari{" "}
                    {formatNumber(overview.transactions.total_transactions)} tercatat
                  </p>
                </div>

                <div className="flex shrink-0 flex-col items-start gap-2 sm:items-end">
                  <Link href="/reports">
                    <Button
                      variant="secondary"
                      size="sm"
                      rightIcon={<ArrowUpRight className="h-4 w-4" />}
                    >
                      Lihat Laporan
                    </Button>
                  </Link>
                  <IsometricCommerce3D
                    variant="hero-mini"
                    className="mx-auto h-40 w-48 sm:mx-0 sm:-mb-3 sm:h-44 sm:w-52 xl:h-52 xl:w-60"
                  />
                </div>
              </div>

              <div className="relative z-10 mt-5 grid grid-cols-1 gap-3 border-t border-[var(--color-hero-tile-border)] pt-5 sm:grid-cols-3">
                <div className="kulakan-subtile-pop rounded-2xl border border-[var(--color-hero-tile-border)] bg-[var(--color-hero-tile-bg)] p-3.5 backdrop-blur-[2px] hover:border-[var(--color-hero-tile-border-hover)] hover:bg-[var(--color-hero-tile-bg-hover)]">
                  <p className="text-xs font-medium text-hero-foreground/80">Estimasi Laba Bersih</p>
                  <p className="mt-1 text-lg font-bold text-hero-foreground">
                    <CurrencyDisplay amount={overview.revenue.estimated_net_profit} />
                  </p>
                  <p className="mt-0.5 text-[11px] text-hero-foreground/75">
                    Kotor: <CurrencyDisplay amount={overview.revenue.gross_profit} className="font-medium" />
                  </p>
                </div>
                <div className="kulakan-subtile-pop rounded-2xl border border-[var(--color-hero-tile-border)] bg-[var(--color-hero-tile-bg)] p-3.5 backdrop-blur-[2px] hover:border-[var(--color-hero-tile-border-hover)] hover:bg-[var(--color-hero-tile-bg-hover)]">
                  <p className="text-xs font-medium text-hero-foreground/80">Pembayaran Masuk</p>
                  <p className="mt-1 text-lg font-bold text-hero-foreground">
                    <CurrencyDisplay amount={overview.payments.total_payments_received} />
                  </p>
                  <p className="mt-0.5 text-[11px] text-hero-foreground/75">
                    QRIS:{" "}
                    <CurrencyDisplay
                      amount={overview.payments.digital_payments_received}
                      className="font-medium"
                    />
                  </p>
                </div>
                <div className="kulakan-subtile-pop rounded-2xl border border-[var(--color-hero-tile-border)] bg-[var(--color-hero-tile-bg)] p-3.5 backdrop-blur-[2px] hover:border-[var(--color-hero-tile-border-hover)] hover:bg-[var(--color-hero-tile-bg-hover)]">
                  <p className="text-xs font-medium text-hero-foreground/80">Pengeluaran</p>
                  <p className="mt-1 text-lg font-bold text-hero-foreground">
                    <CurrencyDisplay amount={overview.expenses.total_operating_expenses} />
                  </p>
                  <p className="mt-0.5 text-[11px] text-hero-foreground/75">
                    {formatNumber(overview.expenses.recorded_expense_count)} catatan
                  </p>
                </div>
              </div>
            </Card>

            <div className="flex flex-col gap-4 lg:col-span-4">
              <Card
                variant="tonal-yellow"
                padding="md"
                interactive
                className="animate-card-enter stagger-3 flex flex-1 flex-col justify-between overflow-hidden"
              >
                <AmbientBackground variant="tonal-peach" />
                <div className="relative z-10">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-secondary text-secondary-foreground shadow-xs">
                      <HandCoins className="h-5 w-5" aria-hidden="true" />
                    </span>
                    <Badge tone="warning">Konsinyasi</Badge>
                  </div>
                  <p className="mt-4 text-xs font-bold uppercase tracking-wider text-on-secondary-container">
                    Hak Bagi Hasil Pemasok
                  </p>
                  <p className="mt-1 text-2xl font-bold text-text-primary sm:text-3xl">
                    <CurrencyDisplay amount={overview.consignment.estimated_supplier_entitlement} />
                  </p>
                  <p className="mt-1.5 text-xs text-text-secondary">
                    {formatNumber(overview.consignment.consignment_units_sold)} unit terjual
                    &middot; Omzet{" "}
                    <CurrencyDisplay amount={overview.consignment.consignment_net_sales} />
                  </p>
                </div>
                <div className="relative z-10 mt-4 flex flex-wrap gap-2 border-t border-secondary-border/50 pt-3 text-xs">
                  <Badge tone="neutral">
                    Persetujuan: {overview.consignment.pending_approval_reports_count}
                  </Badge>
                  <Badge tone="info">
                    Siap Bayar: {overview.consignment.ready_settlement_statements_count}
                  </Badge>
                </div>
              </Card>

              <Card
                variant="tonal-blue"
                padding="md"
                interactive
                className="animate-card-enter stagger-4"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-xs">
                      <CreditCard className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <div>
                      <p className="text-xs font-bold text-on-primary-container">
                        Status Pembayaran
                      </p>
                      <p className="text-xs text-text-secondary tabular-nums">
                        Lunas {overview.payments.paid_count} &middot; Pending{" "}
                        {overview.payments.pending_count} &middot; Gagal{" "}
                        {overview.payments.failed_count + overview.payments.expired_count}
                      </p>
                    </div>
                  </div>
                  {overview.payments.reconciliation_required_count > 0 ? (
                    <StatusBadge
                      tone="warning"
                      label={`${overview.payments.reconciliation_required_count} Rekonsiliasi`}
                    />
                  ) : (
                    <StatusBadge tone="success" label="Sinkron" />
                  )}
                </div>
              </Card>
            </div>
          </div>

          {/* Row 4: Interactive Visual Analytics */}
          <ScrollReveal className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
            <Card interactive className="flex flex-col lg:col-span-5">
              <CardHeader>
                <CardTitle>Proporsi Omzet &amp; Stok</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col justify-between gap-5">
                <CompositionDonutChart
                  segments={salesDonutSegments}
                  centerLabel="Omzet Bersih"
                  centerValue={formatCurrencyIDR(overview.revenue.net_sales)}
                  emptyLabel="Belum ada transaksi lunas."
                />
                <div className="border-t border-border-subtle pt-4">
                  <p className="mb-2 text-xs font-bold uppercase tracking-wider text-text-muted">
                    Distribusi Unit Stok
                  </p>
                  <StackedProportionBar
                    segments={inventoryStackSegments}
                    emptyLabel="Belum ada stok batch aktif."
                  />
                </div>
              </CardContent>
            </Card>

            <Card interactive className="flex flex-col lg:col-span-7">
              <CardHeader>
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <CardTitle>Distribusi Operasional</CardTitle>
                  <Tabs<BreakdownTab>
                    ariaLabel="Pilih dimensi distribusi operasional"
                    value={breakdownTab}
                    onChange={setBreakdownTab}
                    options={[
                      { value: "payments", label: "Pembayaran" },
                      { value: "transactions", label: "Transaksi" },
                      {
                        value: "expenses",
                        label: "Pengeluaran",
                        badge: overview.expenses.recorded_expense_count,
                      },
                    ]}
                  />
                </div>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col justify-center">
                <div key={breakdownTab} className="animate-tab-swap">
                  <InteractiveBarChart
                    items={breakdownItems}
                    emptyLabel={
                      breakdownTab === "payments"
                        ? "Belum ada pembayaran pada periode ini."
                        : breakdownTab === "transactions"
                          ? "Belum ada transaksi pada periode ini."
                          : "Belum ada pengeluaran pada periode ini."
                    }
                  />
                </div>
              </CardContent>
            </Card>
          </ScrollReveal>

          {/* Row 5: Urgent FEFO Batches & Unified Activity Panel (Notifications + Recent Receipts) */}
          <ScrollReveal
            delayMs={60}
            className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch"
          >
            <Card interactive className="flex flex-col lg:col-span-6">
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle>Batch Mendesak (FEFO)</CardTitle>
                  <Link href="/inventory">
                    <Button variant="outline" size="sm">
                      Kelola Stok
                    </Button>
                  </Link>
                </div>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                {urgentBatches.length === 0 ? (
                  <EmptyState
                    icon={<PackageCheck className="h-6 w-6 text-success" />}
                    title="Semua batch aman"
                    description="Tidak ada batch mendekati tanggal kedaluwarsa."
                    className="flex-1"
                  />
                ) : (
                  <ul className="divide-y divide-border-subtle">
                    {urgentBatches.map((batch) => (
                      <li
                        key={batch.id}
                        className="flex flex-col gap-2 rounded-xl px-2.5 py-3 transition-colors hover:bg-primary-soft/45 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-text-primary">
                            {batch.product_name_snapshot}
                          </p>
                          <div className="mt-1 flex flex-wrap items-center gap-2">
                            <DateTapeLabel
                              expiryDate={batch.expiry_date}
                              daysUntilExpiry={batch.days_until_expiry}
                              expirationStatus={batch.expiration_status}
                            />
                            <span className="font-mono text-xs text-text-muted">
                              {batch.batch_code}
                            </span>
                          </div>
                        </div>
                        <div className="flex shrink-0 items-center gap-2.5">
                          <span className="text-sm font-bold tabular-nums text-text-primary">
                            {formatNumber(batch.remaining_quantity)} {batch.unit_snapshot}
                          </span>
                          <Badge tone={batch.source_type === "consignment" ? "warning" : "info"}>
                            {batch.source_type === "consignment" ? "Konsinyasi" : "Toko"}
                          </Badge>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>

            <Card interactive className="flex flex-col lg:col-span-6">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle>Aktivitas &amp; Peringatan</CardTitle>
                  <Tabs<ActivityTab>
                    ariaLabel="Pilih daftar aktivitas"
                    value={activityTab}
                    onChange={setActivityTab}
                    options={[
                      {
                        value: "notifications",
                        label: "Notifikasi",
                        badge: overview.alerts.unread_notifications_count,
                      },
                      {
                        value: "receipts",
                        label: "Riwayat Nota",
                        badge: recentReceipts?.length ?? 0,
                      },
                    ]}
                  />
                </div>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                <div key={activityTab} className="animate-tab-swap flex flex-1 flex-col">
                  {activityTab === "notifications" ? (
                    alerts.length === 0 ? (
                      <EmptyState
                        icon={<Receipt className="h-6 w-6 text-primary" />}
                        title="Tidak ada peringatan aktif"
                        description="Semua indikator operasional terkendali."
                        className="flex-1"
                      />
                    ) : (
                      <ul className="flex flex-col gap-2.5">
                        {alerts.map((item) => {
                          const target = getNotificationActionHref(item);
                          return (
                            <li
                              key={item.id}
                              className={`rounded-2xl border p-3.5 transition-colors ${
                                item.is_read
                                  ? "border-border-subtle bg-surface"
                                  : "border-primary-border bg-primary-soft/55"
                              }`}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <StatusBadge
                                  tone={
                                    item.severity === "critical"
                                      ? "danger"
                                      : item.severity === "warning"
                                        ? "warning"
                                        : "info"
                                  }
                                  label={
                                    item.severity === "critical"
                                      ? "Kritis"
                                      : item.severity === "warning"
                                        ? "Perhatian"
                                        : "Info"
                                  }
                                />
                                <span className="text-[11px] text-text-muted tabular-nums">
                                  {formatDateTimeID(item.created_at)}
                                </span>
                              </div>
                              <p className="mt-2 text-sm font-semibold text-text-primary">
                                {item.title}
                              </p>
                              <p className="mt-0.5 text-xs text-text-secondary">{item.message}</p>
                              <div className="mt-2.5 flex flex-wrap items-center gap-3">
                                <Link
                                  href={target.href}
                                  onClick={() => void handleMarkNotificationRead(item)}
                                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                                >
                                  {target.label} <ArrowUpRight className="h-3.5 w-3.5" />
                                </Link>
                                {!item.is_read ? (
                                  <button
                                    type="button"
                                    onClick={() => void handleMarkNotificationRead(item)}
                                    className="cursor-pointer text-xs font-medium text-text-muted hover:text-text-primary"
                                  >
                                    Tandai dibaca
                                  </button>
                                ) : null}
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    )
                  ) : !recentReceipts || recentReceipts.length === 0 ? (
                    <EmptyState
                      icon={<FileText className="h-6 w-6 text-primary" />}
                      title="Belum ada riwayat nota"
                      description="Unggah foto nota di menu Scan Nota untuk mulai mencatat stok."
                      action={
                        canAccessRoute(user, "/ocr") ? (
                          <Link href="/ocr">
                            <Button variant="primary" size="sm" leftIcon={<ScanLine className="h-4 w-4" />}>
                              Scan Nota
                            </Button>
                          </Link>
                        ) : undefined
                      }
                      className="flex-1"
                    />
                  ) : (
                    <div className="flex flex-1 flex-col justify-between gap-3">
                      <ul className="divide-y divide-border-subtle">
                        {recentReceipts.map((doc) => {
                          const resolved = resolveOcrOperationalStatus(doc);
                          return (
                            <li
                              key={doc.id}
                              className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs"
                            >
                              <div className="min-w-0">
                                <p className="truncate font-semibold text-text-primary">
                                  {doc.original_filename}
                                </p>
                                <p className="text-[11px] text-text-muted tabular-nums">
                                  {formatDateTimeID(doc.created_at)}
                                </p>
                              </div>
                              <StatusBadge tone={resolved.tone} label={resolved.label} />
                            </li>
                          );
                        })}
                      </ul>
                      {canAccessRoute(user, "/ocr") ? (
                        <div className="flex justify-end border-t border-border-subtle pt-2.5">
                          <Link
                            href="/ocr"
                            className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                          >
                            Lihat semua antrean nota <ArrowUpRight className="h-3.5 w-3.5" />
                          </Link>
                        </div>
                      ) : null}
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          </ScrollReveal>

          {/* Row 6: Compact Kitchen & Procurement Summaries */}
          {kitchenSummary || procurementSummary ? (
            <ScrollReveal delayMs={80} className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {kitchenSummary ? (
                <Card padding="md">
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle>Dapur &amp; Resep</CardTitle>
                    <Link
                      href="/inventory?tab=recipes"
                      className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                    >
                      Kelola <ArrowUpRight className="h-3.5 w-3.5" />
                    </Link>
                  </div>
                  <div className="mt-3 grid grid-cols-3 gap-2.5 text-xs">
                    <div className="rounded-xl border border-border-subtle bg-surface-subtle/70 p-3">
                      <p className="text-text-secondary">Tanpa Resep</p>
                      <p className="mt-1 text-lg font-bold tabular-nums text-text-primary">
                        {kitchenSummary.menus_without_recipe_count}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border-subtle bg-surface-subtle/70 p-3">
                      <p className="text-text-secondary">Waste</p>
                      <p className="mt-1 text-lg font-bold tabular-nums text-warning">
                        {kitchenSummary.waste_summary.total_records}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border-subtle bg-surface-subtle/70 p-3">
                      <p className="text-text-secondary">Perlu Tinjau</p>
                      <p className="mt-1 text-lg font-bold tabular-nums text-danger">
                        {kitchenSummary.requires_review_sales_count +
                          kitchenSummary.pending_deduction_sales_count}
                      </p>
                    </div>
                  </div>
                </Card>
              ) : null}

              {procurementSummary ? (
                <Card padding="md">
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle>Pengadaan &amp; Harga</CardTitle>
                    <Link
                      href="/inventory?tab=procurement"
                      className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                    >
                      Buka <ArrowUpRight className="h-3.5 w-3.5" />
                    </Link>
                  </div>
                  <div className="mt-3 grid grid-cols-3 gap-2.5 text-xs">
                    <div className="rounded-xl border border-border-subtle bg-surface-subtle/70 p-3">
                      <p className="text-text-secondary">Perlu Restock</p>
                      <p className="mt-1 text-lg font-bold tabular-nums text-warning">
                        {procurementSummary.below_min_stock_count}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border-subtle bg-surface-subtle/70 p-3">
                      <p className="text-text-secondary">Alert Harga</p>
                      <p className="mt-1 text-lg font-bold tabular-nums text-danger">
                        {procurementSummary.open_price_alert_count}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border-subtle bg-surface-subtle/70 p-3">
                      <p className="text-text-secondary">Daftar Belanja</p>
                      <p className="mt-1 text-lg font-bold tabular-nums text-text-primary">
                        {procurementSummary.active_shopping_list_count}
                      </p>
                    </div>
                  </div>
                </Card>
              ) : null}
            </ScrollReveal>
          ) : null}

          {/* Clean Minimal Footer with Link to Panduan & FAQ */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle pt-3 text-xs text-text-muted">
            <p>{overview.operational_disclaimer}</p>
            <Link
              href="/guide"
              className="inline-flex items-center gap-1 font-semibold text-primary hover:underline"
            >
              <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
              Panduan, FAQ &amp; Persyaratan
            </Link>
          </div>
        </>
      ) : null}
    </div>
  );
}
