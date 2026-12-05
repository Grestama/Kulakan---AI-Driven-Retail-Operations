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
  Receipt,
  RefreshCw,
  ShoppingBag,
  TrendingUp,
} from "lucide-react";
import { dashboardService, notificationService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type {
  DashboardExpirySummaryResponse,
  DashboardOverviewResponse,
  DashboardPeriodPreset,
} from "@/types/dashboard";
import type { NotificationItem } from "@/types/notification";
import { Alert, EmptyState, ErrorState, useToast } from "@/components/feedback";
import {
  CurrencyDisplay,
  DateTapeLabel,
  StockStatusBadge,
} from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  PageHeader,
  Skeleton,
  StatusBadge,
} from "@/components/ui";

const PERIOD_OPTIONS: Array<{ value: DashboardPeriodPreset; label: string }> = [
  { value: "today", label: "Hari Ini" },
  { value: "yesterday", label: "Kemarin" },
  { value: "last_7_days", label: "7 Hari" },
  { value: "current_month", label: "Bulan Ini" },
  { value: "custom", label: "Kustom" },
];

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

  const [overview, setOverview] = React.useState<DashboardOverviewResponse | null>(null);
  const [expirySummary, setExpirySummary] = React.useState<DashboardExpirySummaryResponse | null>(
    null,
  );
  const [alerts, setAlerts] = React.useState<NotificationItem[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [isEvaluating, setIsEvaluating] = React.useState(false);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const canManageNotif = hasPermission(user, "notifications:manage");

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
          .catch(() => ({ items: [], total: 0, unread_count: 0, offset: 0, limit: 5 })),
      ]);

      setOverview(ovRes);
      setExpirySummary(expRes);
      setAlerts(notifRes.items);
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
              disabled={isLoading}
              onClick={() => void loadDashboard()}
              leftIcon={<RefreshCw className="h-4 w-4" />}
            >
              Muat Ulang
            </Button>
          </div>
        }
      />

      {/* Material You Pill Period Filter */}
      <div className="flex flex-col gap-3 rounded-3xl border border-border/80 bg-surface p-3.5 shadow-xs sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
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
                className={`min-h-10 rounded-full px-4 text-sm font-medium transition-all cursor-pointer ${
                  active
                    ? "bg-primary text-primary-foreground shadow-xs"
                    : "bg-surface-subtle text-text-secondary hover:bg-primary-soft hover:text-primary"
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
        ) : null}
      </div>

      {isLoading && !overview ? (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <Skeleton className="h-56 rounded-3xl lg:col-span-8" />
          <Skeleton className="h-56 rounded-3xl lg:col-span-4" />
          <Skeleton className="h-36 rounded-3xl lg:col-span-4" />
          <Skeleton className="h-36 rounded-3xl lg:col-span-4" />
          <Skeleton className="h-36 rounded-3xl lg:col-span-4" />
        </div>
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

          {/* Row 1: Material You Hero Revenue Panel (#305a9c) + Right Actionable Stack (#ffc95f tonal) */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <Card variant="hero" padding="lg" className="lg:col-span-8">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-3 py-1 text-xs font-semibold text-secondary-foreground">
                    <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />
                    Omzet Terealisasi
                  </span>
                  <p className="mt-4 text-3xl font-bold tracking-tight text-primary-foreground sm:text-4xl">
                    <CurrencyDisplay amount={overview.revenue.net_sales} />
                  </p>
                  <p className="mt-1.5 text-sm text-primary-foreground/80">
                    Dari {formatNumber(overview.transactions.paid_count)} transaksi lunas (total{" "}
                    {formatNumber(overview.transactions.total_transactions)} tercatat pada periode
                    ini).
                  </p>
                </div>
                <Link href="/reports">
                  <Button variant="secondary" size="sm" rightIcon={<ArrowUpRight className="h-4 w-4" />}>
                    Lihat Laporan
                  </Button>
                </Link>
              </div>

              <div className="mt-6 grid grid-cols-1 gap-3 border-t border-white/15 pt-5 sm:grid-cols-3">
                <div className="rounded-2xl bg-white/10 p-3.5">
                  <p className="text-xs text-primary-foreground/75">Estimasi Laba Bersih</p>
                  <p className="mt-1 text-lg font-bold text-primary-foreground">
                    <CurrencyDisplay amount={overview.revenue.estimated_net_profit} />
                  </p>
                  <p className="mt-0.5 text-[11px] text-primary-foreground/75">
                    Laba kotor: <CurrencyDisplay amount={overview.revenue.gross_profit} className="font-medium" />
                  </p>
                </div>
                <div className="rounded-2xl bg-white/10 p-3.5">
                  <p className="text-xs text-primary-foreground/75">Penerimaan Pembayaran</p>
                  <p className="mt-1 text-lg font-bold text-primary-foreground">
                    <CurrencyDisplay amount={overview.payments.total_payments_received} />
                  </p>
                  <p className="mt-0.5 text-[11px] text-primary-foreground/75">
                    QRIS: <CurrencyDisplay amount={overview.payments.digital_payments_received} className="font-medium" />
                  </p>
                </div>
                <div className="rounded-2xl bg-white/10 p-3.5">
                  <p className="text-xs text-primary-foreground/75">Pengeluaran Operasional</p>
                  <p className="mt-1 text-lg font-bold text-primary-foreground">
                    <CurrencyDisplay amount={overview.expenses.total_operating_expenses} />
                  </p>
                  <p className="mt-0.5 text-[11px] text-primary-foreground/75">
                    {formatNumber(overview.expenses.recorded_expense_count)} catatan tercatat
                  </p>
                </div>
              </div>
            </Card>

            {/* Right Stack: Consignment Entitlement (#ffc95f tonal) + Payment Queue */}
            <div className="flex flex-col gap-5 lg:col-span-4">
              <Card variant="tonal-yellow" padding="md" className="flex-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-secondary text-secondary-foreground">
                    <HandCoins className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <Badge tone="warning">Konsinyasi</Badge>
                </div>
                <p className="mt-3 text-xs font-semibold uppercase tracking-wide text-on-secondary-container">
                  Estimasi Hak Bagi Hasil Pemasok
                </p>
                <p className="mt-1 text-2xl font-bold text-text-primary">
                  <CurrencyDisplay amount={overview.consignment.estimated_supplier_entitlement} />
                </p>
                <p className="mt-1 text-xs text-text-secondary">
                  {formatNumber(overview.consignment.consignment_units_sold)} unit titipan terjual
                  &middot; Omzet titipan{" "}
                  <CurrencyDisplay amount={overview.consignment.consignment_net_sales} />
                </p>
                <div className="mt-3 flex flex-wrap gap-2 text-xs">
                  <Badge tone="neutral">
                    Menunggu Persetujuan: {overview.consignment.pending_approval_reports_count}
                  </Badge>
                  <Badge tone="info">
                    Siap Diselesaikan: {overview.consignment.ready_settlement_statements_count}
                  </Badge>
                </div>
              </Card>

              <Card variant="tonal-blue" padding="md">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="inline-flex h-9 w-9 items-center justify-center rounded-2xl bg-primary text-primary-foreground">
                      <CreditCard className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <div>
                      <p className="text-xs font-semibold text-on-primary-container">
                        Status Pembayaran
                      </p>
                      <p className="text-xs text-text-secondary">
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

          {/* Row 2: 4 Clean Operational Metric Cards (FR-034 Complete Coverage) */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Card>
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
                  Stok Layak Jual
                </p>
                <Boxes className="h-4 w-4 text-primary" aria-hidden="true" />
              </div>
              <p className="mt-2 text-2xl font-bold tabular-nums text-text-primary">
                {formatNumber(overview.inventory.total_available_sellable_units)}{" "}
                <span className="text-sm font-medium text-text-muted">unit</span>
              </p>
              <p className="mt-1 text-xs text-text-secondary">
                {formatNumber(overview.inventory.active_products_count)} produk aktif &middot;{" "}
                {formatNumber(overview.inventory.total_reserved_units)} tereservasi
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5">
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
            </Card>

            <Card>
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
                  Pantauan Kedaluwarsa
                </p>
                <Clock className="h-4 w-4 text-warning" aria-hidden="true" />
              </div>
              <p className="mt-2 text-2xl font-bold tabular-nums text-text-primary">
                {formatNumber(overview.expiry.near_expiry_batches_count)}{" "}
                <span className="text-sm font-medium text-text-muted">batch dekat</span>
              </p>
              <p className="mt-1 text-xs text-text-secondary">
                Ambang {overview.expiry.expiry_warning_days} hari &middot;{" "}
                {formatNumber(overview.expiry.expired_batches_count)} batch lewat (
                {formatNumber(overview.expiry.expired_units)} unit)
              </p>
              <div className="mt-3">
                <Link
                  href="/inventory"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  Cek urutan FEFO <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </Card>

            <Card>
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
                  Komposisi Penjualan
                </p>
                <ShoppingBag className="h-4 w-4 text-primary" aria-hidden="true" />
              </div>
              <p className="mt-2 text-lg font-bold text-text-primary">
                <CurrencyDisplay amount={overview.revenue.store_owned_net_sales} />
              </p>
              <p className="text-xs text-text-secondary">Barang milik toko</p>
              <p className="mt-2 text-sm font-semibold text-text-primary">
                <CurrencyDisplay amount={overview.revenue.consignment_net_sales} />
              </p>
              <p className="text-xs text-text-secondary">
                Titipan konsinyasi ({overview.consignment.active_suppliers_count} pemasok aktif)
              </p>
            </Card>

            <Card>
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
                  Peringatan Aktif
                </p>
                <AlertTriangle className="h-4 w-4 text-danger" aria-hidden="true" />
              </div>
              <p className="mt-2 text-2xl font-bold tabular-nums text-text-primary">
                {formatNumber(overview.alerts.unresolved_alerts_count)}
              </p>
              <p className="mt-1 text-xs text-text-secondary">
                {formatNumber(overview.alerts.unread_notifications_count)} belum dibaca &middot;{" "}
                {formatNumber(overview.alerts.critical_unresolved_count)} kritis
              </p>
              <div className="mt-3">
                <Link
                  href="/settings"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  Atur batas peringatan <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </Card>
          </div>

          {/* Row 3: Urgent Action Panels (DESIGN.md: "Yang mendesak di atas") */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <Card className="lg:col-span-7">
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
              <CardContent>
                {urgentBatches.length === 0 ? (
                  <EmptyState
                    icon={<PackageCheck className="h-6 w-6 text-success" />}
                    title="Tidak ada batch mendesak"
                    description="Seluruh batch aktif saat ini masih berada di luar jendela peringatan kedaluwarsa."
                  />
                ) : (
                  <ul className="divide-y divide-border">
                    {urgentBatches.map((batch) => (
                      <li
                        key={batch.id}
                        className="flex flex-col gap-2 py-3.5 sm:flex-row sm:items-center sm:justify-between"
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

            <Card className="lg:col-span-5">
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
              <CardContent>
                {alerts.length === 0 ? (
                  <EmptyState
                    icon={<Receipt className="h-6 w-6" />}
                    title="Semua notifikasi terkendali"
                    description="Belum ada peringatan aktif yang memerlukan tindak lanjut."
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
          </div>

          <p className="text-xs text-text-muted">{overview.operational_disclaimer}</p>
        </>
      ) : null}
    </div>
  );
}
