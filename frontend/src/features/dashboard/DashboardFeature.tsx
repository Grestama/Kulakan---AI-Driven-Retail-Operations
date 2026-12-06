"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  Boxes,
  Clock,
  CreditCard,
  HandCoins,
  PackageCheck,
  PackagePlus,
  Receipt,
  RefreshCw,
  ScanLine,
  ShoppingBag,
  Store,
  TrendingUp,
} from "lucide-react";
import { dashboardService, notificationService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { canAccessRoute, hasPermission } from "@/lib/permissions/rbac";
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
import {
  Alert,
  DashboardSkeleton,
  EmptyState,
  ErrorState,
  InlineLoader,
  useToast,
} from "@/components/feedback";
import {
  CurrencyDisplay,
  DateTapeLabel,
  StockStatusBadge,
} from "@/components/shared";
import {
  AmbientBackground,
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  CompositionDonutChart,
  Input,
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
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [period, setPeriod] = React.useState<DashboardPeriodPreset>("today");
  const [startDate, setStartDate] = React.useState("");
  const [endDate, setEndDate] = React.useState("");
  const [breakdownTab, setBreakdownTab] = React.useState<BreakdownTab>("payments");

  const [overview, setOverview] = React.useState<DashboardOverviewResponse | null>(null);
  const [expirySummary, setExpirySummary] = React.useState<DashboardExpirySummaryResponse | null>(
    null,
  );
  const [alerts, setAlerts] = React.useState<NotificationItem[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [isEvaluating, setIsEvaluating] = React.useState(false);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const canManageNotif = hasPermission(user, "notifications:manage");

  const quickActions = React.useMemo(() => {
    const items: Array<{ href: string; label: string; icon: React.ReactNode }> = [];
    if (canAccessRoute(user, "/pos")) {
      items.push({ href: "/pos", label: "Kasir POS", icon: <Store className="h-3.5 w-3.5" /> });
    }
    if (canAccessRoute(user, "/consignment")) {
      items.push({
        href: "/consignment",
        label: "Konsinyasi",
        icon: <PackagePlus className="h-3.5 w-3.5" />,
      });
    }
    if (canAccessRoute(user, "/ocr")) {
      items.push({ href: "/ocr", label: "Scan Nota", icon: <ScanLine className="h-3.5 w-3.5" /> });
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
    return registerUnreadCountProvider();
  }, []);

  React.useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const handleEvaluateAlerts = async () => {
    setIsEvaluating(true);
    try {
      const res = await notificationService.evaluateAlerts();
      pushToast({
        tone: "success",
        title: "Pemeriksaan peringatan selesai",
        message: `${res.created_count} peringatan baru dibuat, ${res.auto_resolved_count} selesai otomatis.`,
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
        label: "Perlu Inspeksi",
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

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Dashboard Operasional"
        description={
          overview
            ? `Ringkasan performa toko periode ${overview.period_start} s.d. ${overview.period_end} (${overview.timezone}).`
            : "Pantau omzet, transaksi, stok layak jual, kedaluwarsa, konsinyasi, dan hak bagi hasil."
        }
        breadcrumbs={[{ label: "Kulakan" }, { label: "Dashboard" }]}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {isLoading && overview ? (
              <InlineLoader label="Memperbarui ringkasan..." />
            ) : null}
            {canManageNotif ? (
              <Button
                variant="secondary"
                size="sm"
                isLoading={isEvaluating}
                onClick={() => void handleEvaluateAlerts()}
                leftIcon={<Bell className="h-4 w-4" />}
              >
                Periksa Peringatan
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
              Muat Ulang
            </Button>
          </div>
        }
      />

      {/* Material You Pill Period Filter + RBAC-Gated Quick Actions */}
      <div className="kulakan-container-pop flex flex-col gap-3 rounded-3xl border border-border bg-surface p-3.5 shadow-xs sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <div
          role="group"
          aria-label="Filter periode dashboard"
          className="flex flex-wrap items-center gap-1.5"
        >
          {PERIOD_OPTIONS.map((opt) => {
            const active = period === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => setPeriod(opt.value)}
                aria-pressed={active}
                className={`min-h-10 rounded-full border px-4 text-sm font-medium transition-[background-color,color,border-color] duration-150 cursor-pointer ${
                  active
                    ? "border-primary-outline bg-primary text-primary-foreground font-semibold shadow-xs hover:bg-surface hover:text-primary hover:border-primary"
                    : "border-border bg-surface-subtle text-text-secondary hover:border-primary hover:bg-primary hover:text-primary-foreground"
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        {period === "custom" ? (
          <div className="flex flex-wrap items-end gap-2">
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
          <div className="flex flex-wrap items-center gap-1.5 border-t border-border-subtle pt-2.5 sm:border-t-0 sm:pt-0">
            <span className="mr-1 hidden text-[11px] font-semibold uppercase tracking-wider text-text-muted xl:inline">
              Akses Cepat
            </span>
            {quickActions.map((qa) => (
              <Link
                key={qa.href}
                href={qa.href}
                className="group inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-surface-subtle/60 px-3 text-xs font-semibold text-text-secondary transition-[background-color,color,border-color] duration-150 hover:border-primary hover:bg-primary hover:text-primary-foreground"
              >
                <span aria-hidden="true" className="text-primary group-hover:text-primary-foreground transition-colors">
                  {qa.icon}
                </span>
                <span>{qa.label}</span>
              </Link>
            ))}
          </div>
        ) : null}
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
          {overview.data_quality_warnings.length > 0 ? (
            <Alert
              tone="warning"
              title="Catatan Kelengkapan Data"
              message={overview.data_quality_warnings.map((w) => w.message).join(" • ")}
            />
          ) : null}

          {/* Row 1: Hero Revenue Panel (Nordic Slate #39455b) + Right Actionable Stack (Coral tonal #f08f5c) */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <Card
              variant="hero"
              padding="lg"
              emphasis="strong"
              className="animate-card-enter flex flex-col justify-between overflow-hidden lg:col-span-8"
            >
              <AmbientBackground variant="hero" />

              <div className="relative z-10 flex flex-col gap-4 sm:flex-row sm:items-stretch sm:justify-between">
                <div className="flex min-w-0 flex-1 flex-col justify-center">
                  <div>
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-3 py-1 text-xs font-semibold text-secondary-foreground shadow-xs">
                      <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />
                      Omzet Terealisasi
                    </span>
                  </div>
                  <p className="mt-4 text-3xl font-bold tracking-tight text-hero-foreground sm:text-4xl xl:text-[2.65rem]">
                    <CurrencyDisplay amount={overview.revenue.net_sales} />
                  </p>
                  <p className="mt-2 max-w-md text-sm leading-relaxed text-hero-foreground/85">
                    Dari {formatNumber(overview.transactions.paid_count)} transaksi lunas (total{" "}
                    {formatNumber(overview.transactions.total_transactions)} tercatat pada periode
                    ini).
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
                    className="mx-auto h-44 w-52 sm:mx-0 sm:-mb-3 sm:h-48 sm:w-56 xl:h-56 xl:w-64"
                  />
                </div>
              </div>

              <div className="relative z-10 mt-5 grid grid-cols-1 gap-3 border-t border-[var(--color-hero-tile-border)] pt-5 sm:grid-cols-3">
                <div className="kulakan-subtile-pop rounded-2xl border-2 border-[var(--color-hero-tile-border)] bg-[var(--color-hero-tile-bg)] p-3.5 backdrop-blur-[2px] hover:border-[var(--color-hero-tile-border-hover)] hover:bg-[var(--color-hero-tile-bg-hover)]">
                  <p className="text-xs text-hero-foreground/80">Estimasi Laba Bersih</p>
                  <p className="mt-1 text-lg font-bold text-hero-foreground">
                    <CurrencyDisplay amount={overview.revenue.estimated_net_profit} />
                  </p>
                  <p className="mt-0.5 text-[11px] text-hero-foreground/75">
                    Laba kotor:{" "}
                    <CurrencyDisplay amount={overview.revenue.gross_profit} className="font-medium" />
                  </p>
                </div>
                <div className="kulakan-subtile-pop rounded-2xl border-2 border-[var(--color-hero-tile-border)] bg-[var(--color-hero-tile-bg)] p-3.5 backdrop-blur-[2px] hover:border-[var(--color-hero-tile-border-hover)] hover:bg-[var(--color-hero-tile-bg-hover)]">
                  <p className="text-xs text-hero-foreground/80">Penerimaan Pembayaran</p>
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
                <div className="kulakan-subtile-pop rounded-2xl border-2 border-[var(--color-hero-tile-border)] bg-[var(--color-hero-tile-bg)] p-3.5 backdrop-blur-[2px] hover:border-[var(--color-hero-tile-border-hover)] hover:bg-[var(--color-hero-tile-bg-hover)]">
                  <p className="text-xs text-hero-foreground/80">Pengeluaran Operasional</p>
                  <p className="mt-1 text-lg font-bold text-hero-foreground">
                    <CurrencyDisplay amount={overview.expenses.total_operating_expenses} />
                  </p>
                  <p className="mt-0.5 text-[11px] text-hero-foreground/75">
                    {formatNumber(overview.expenses.recorded_expense_count)} catatan tercatat
                  </p>
                </div>
              </div>
            </Card>

            {/* Right Stack: Consignment Entitlement (Coral tonal #f08f5c) + Payment Queue */}
            <div className="flex flex-col gap-5 lg:col-span-4">
              <Card
                variant="tonal-yellow"
                padding="md"
                interactive
                className="animate-card-enter stagger-1 flex flex-1 flex-col justify-between overflow-hidden"
              >
                <AmbientBackground variant="tonal-peach" />
                <div className="relative z-10">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-secondary text-secondary-foreground shadow-xs">
                      <HandCoins className="h-5 w-5" aria-hidden="true" />
                    </span>
                    <Badge tone="warning">Konsinyasi</Badge>
                  </div>
                  <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-on-secondary-container">
                    Estimasi Hak Bagi Hasil Pemasok
                  </p>
                  <p className="mt-1.5 text-2xl font-bold text-text-primary sm:text-3xl">
                    <CurrencyDisplay amount={overview.consignment.estimated_supplier_entitlement} />
                  </p>
                  <p className="mt-1.5 text-xs leading-relaxed text-text-secondary">
                    {formatNumber(overview.consignment.consignment_units_sold)} unit titipan terjual
                    &middot; Omzet titipan{" "}
                    <CurrencyDisplay amount={overview.consignment.consignment_net_sales} />
                  </p>
                </div>
                <div className="relative z-10 mt-4 flex flex-wrap gap-2 border-t border-secondary-border/50 pt-3.5 text-xs">
                  <Badge tone="neutral">
                    Menunggu Persetujuan: {overview.consignment.pending_approval_reports_count}
                  </Badge>
                  <Badge tone="info">
                    Siap Diselesaikan: {overview.consignment.ready_settlement_statements_count}
                  </Badge>
                </div>
              </Card>

              <Card
                variant="tonal-blue"
                padding="md"
                interactive
                className="animate-card-enter stagger-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="inline-flex h-9 w-9 items-center justify-center rounded-2xl bg-primary text-primary-foreground shadow-xs">
                      <CreditCard className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <div>
                      <p className="text-xs font-semibold text-on-primary-container">
                        Status Pembayaran
                      </p>
                      <p className="text-xs text-text-secondary tabular-nums">
                        Lunas {overview.payments.paid_count} &middot; Pending{" "}
                        {overview.payments.pending_count} &middot; Gagal/Exp{" "}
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

          {/* Row 2: 4 Reusable Material You KPI Cards (FR-034 Complete Coverage) */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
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
                  {formatNumber(overview.inventory.active_products_count)} produk aktif &middot;{" "}
                  {formatNumber(overview.inventory.total_reserved_units)} tereservasi
                </>
              }
              footer={
                <div className="flex flex-wrap gap-1.5">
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
                  ) : null}
                </div>
              }
            />

            <KpiCard
              label="Pantauan Kedaluwarsa"
              icon={<Clock className="h-4 w-4" />}
              iconTone={overview.expiry.near_expiry_batches_count > 0 ? "warning" : "primary"}
              className="animate-card-enter stagger-2"
              value={
                <>
                  {formatNumber(overview.expiry.near_expiry_batches_count)}{" "}
                  <span className="text-sm font-medium text-text-muted">batch dekat</span>
                </>
              }
              subtitle={
                <>
                  Ambang {overview.expiry.expiry_warning_days} hari &middot;{" "}
                  {formatNumber(overview.expiry.expired_batches_count)} batch lewat (
                  {formatNumber(overview.expiry.expired_units)} unit)
                </>
              }
              footer={
                <Link
                  href="/inventory"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  Cek urutan FEFO <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              }
            />

            <KpiCard
              label="Komposisi Penjualan"
              icon={<ShoppingBag className="h-4 w-4" />}
              iconTone="secondary"
              className="animate-card-enter stagger-3"
              value={
                <span className="text-xl">
                  <CurrencyDisplay amount={overview.revenue.store_owned_net_sales} />
                </span>
              }
              subtitle="Barang milik toko"
              footer={
                <div className="flex items-baseline justify-between gap-2 text-xs">
                  <span className="text-text-secondary">
                    Titipan konsinyasi ({overview.consignment.active_suppliers_count} pemasok aktif)
                  </span>
                  <CurrencyDisplay
                    amount={overview.revenue.consignment_net_sales}
                    className="shrink-0 text-text-primary"
                  />
                </div>
              }
            />

            <KpiCard
              label="Peringatan Aktif"
              icon={<AlertTriangle className="h-4 w-4" />}
              iconTone={overview.alerts.critical_unresolved_count > 0 ? "danger" : "warning"}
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
          </div>

          {/* Row 2.5: Real-Data Interactive SVG Visual Analytics (strictly from backend overview payload) */}
          <ScrollReveal className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
            <Card interactive className="flex flex-col lg:col-span-5">
              <CardHeader>
                <CardTitle>Proporsi Omzet &amp; Stok</CardTitle>
                <CardDescription>
                  Perbandingan aktual barang milik toko dan titipan konsinyasi pada periode aktif.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col justify-between gap-5">
                <CompositionDonutChart
                  segments={salesDonutSegments}
                  centerLabel="Omzet Bersih"
                  centerValue={formatCurrencyIDR(overview.revenue.net_sales)}
                  emptyLabel="Belum ada transaksi lunas pada periode ini."
                />
                <div className="border-t border-border-subtle pt-4">
                  <p className="mb-2 text-xs font-semibold text-text-primary">
                    Distribusi Unit Inventori Saat Ini
                  </p>
                  <StackedProportionBar
                    segments={inventoryStackSegments}
                    emptyLabel="Belum ada stok batch aktif tercatat di gudang toko."
                  />
                </div>
              </CardContent>
            </Card>

            <Card interactive className="flex flex-col lg:col-span-7">
              <CardHeader>
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <CardTitle>Distribusi Operasional Periode</CardTitle>
                    <CardDescription>
                      Ringkasan langsung dari agregasi backend tanpa data simulasi.
                    </CardDescription>
                  </div>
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
                <InteractiveBarChart
                  items={breakdownItems}
                  emptyLabel={
                    breakdownTab === "payments"
                      ? "Belum ada penerimaan pembayaran pada periode ini."
                      : breakdownTab === "transactions"
                        ? "Belum ada transaksi tercatat pada periode ini."
                        : "Belum ada pengeluaran operasional tercatat pada periode ini."
                  }
                />
              </CardContent>
            </Card>
          </ScrollReveal>

          {/* Row 3: Urgent Action Panels (DESIGN.md: "Yang mendesak di atas") */}
          <ScrollReveal delayMs={60} className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
            <Card interactive className="flex flex-col lg:col-span-7">
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <CardTitle>Pakai Dulu &amp; Batch Mendesak (FEFO)</CardTitle>
                    <CardDescription>
                      Urutan batch yang sudah lewat atau mendekati tanggal kedaluwarsa.
                    </CardDescription>
                  </div>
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
                    title="Tidak ada batch mendesak"
                    description="Seluruh batch aktif saat ini masih berada di luar jendela peringatan kedaluwarsa."
                    className="flex-1"
                  />
                ) : (
                  <ul className="divide-y divide-border">
                    {urgentBatches.map((batch) => (
                      <li
                        key={batch.id}
                        className="flex flex-col gap-2 rounded-xl px-2 py-3.5 transition-colors hover:bg-primary-soft/35 sm:flex-row sm:items-center sm:justify-between"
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
                        <div className="flex shrink-0 items-center gap-3">
                          <span className="text-sm font-semibold tabular-nums text-text-primary">
                            Sisa {formatNumber(batch.remaining_quantity)} {batch.unit_snapshot}
                          </span>
                          <Badge tone={batch.source_type === "consignment" ? "warning" : "info"}>
                            {batch.source_type === "consignment" ? "Konsinyasi" : "Milik Toko"}
                          </Badge>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>

            <Card interactive className="flex flex-col lg:col-span-5">
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <CardTitle>Notifikasi Perlu Tindakan</CardTitle>
                    <CardDescription>
                      Membaca notifikasi tidak otomatis menyelesaikan status operasional.
                    </CardDescription>
                  </div>
                  <Badge tone="info">{overview.alerts.unread_notifications_count} baru</Badge>
                </div>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                {alerts.length === 0 ? (
                  <EmptyState
                    icon={<Receipt className="h-6 w-6" />}
                    title="Semua notifikasi terkendali"
                    description="Belum ada peringatan aktif yang memerlukan tindak lanjut."
                    className="flex-1"
                  />
                ) : (
                  <ul className="flex flex-col gap-2.5">
                    {alerts.map((item) => {
                      const target = getNotificationActionHref(item);
                      return (
                        <li
                          key={item.id}
                          className={`kulakan-card-interactive rounded-2xl border p-3.5 ${
                            item.is_read
                              ? "border-border bg-surface"
                              : "border-primary-border bg-primary-soft/50"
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
                                className="text-xs font-medium text-text-muted hover:text-text-primary cursor-pointer"
                              >
                                Tandai dibaca
                              </button>
                            ) : null}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </CardContent>
            </Card>
          </ScrollReveal>

          <p className="text-xs text-text-muted">{overview.operational_disclaimer}</p>
        </>
      ) : null}
    </div>
  );
}
