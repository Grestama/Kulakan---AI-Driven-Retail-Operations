"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  Boxes,
  CheckCircle2,
  Clock,
  FileText,
  Layers,
  Package,
  RefreshCw,
  ScanLine,
  ShoppingBag,
  Users,
} from "lucide-react";
import { dashboardService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { canAccessRoute } from "@/lib/permissions/rbac";
import { publishUnreadCount } from "@/lib/notifications/unreadSync";
import { formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { AdminDashboardOverviewResponse } from "@/types/dashboard";
import { DashboardSkeleton, EmptyState, ErrorState } from "@/components/feedback";
import { ExpiryStatusBadge } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  KpiCard,
  PageHeader,
  StatusBadge,
} from "@/components/ui";

const MOVEMENT_LABELS: Record<string, string> = {
  purchase_in: "Masuk Pembelian",
  consignment_in: "Masuk Konsinyasi",
  sale_deduction: "Terjual (POS)",
  recipe_consumption: "Pemakaian Resep",
  kitchen_waste: "Waste Dapur",
  stock_opname: "Stock Opname",
  adjustment: "Penyesuaian Stok",
  damaged: "Rusak",
  expired: "Kedaluwarsa",
  supplier_return: "Retur Pemasok",
  customer_return: "Retur Pelanggan",
};

export function AdminDashboardFeature() {
  const { user } = useAuth();
  const [data, setData] = React.useState<AdminDashboardOverviewResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const loadAdminOverview = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await dashboardService.getAdminOverview();
      setData(res);
      publishUnreadCount(res.alerts.unread_notifications_count);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat ringkasan operasional",
              userMessage: "Data operasional hari ini belum dapat dimuat.",
              nextStep: "Periksa koneksi lalu coba muat ulang.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadAdminOverview();
  }, [loadAdminOverview]);

  const quickActions = React.useMemo(() => {
    const items: Array<{ href: string; label: string; icon: React.ReactNode }> = [];
    if (canAccessRoute(user, "/pos")) {
      items.push({
        href: "/pos",
        label: "Buka POS",
        icon: <ShoppingBag className="h-4 w-4" />,
      });
    }
    if (canAccessRoute(user, "/ocr")) {
      items.push({
        href: "/ocr",
        label: "Scan Nota",
        icon: <ScanLine className="h-4 w-4" />,
      });
    }
    if (canAccessRoute(user, "/inventory")) {
      items.push({
        href: "/inventory",
        label: "Stok & FEFO",
        icon: <Layers className="h-4 w-4" />,
      });
    }
    if (canAccessRoute(user, "/products")) {
      items.push({
        href: "/products",
        label: "Produk & Menu",
        icon: <Package className="h-4 w-4" />,
      });
    }
    return items;
  }, [user]);

  if (isLoading && !data) {
    return <DashboardSkeleton />;
  }

  if (error && !data) {
    return (
      <ErrorState
        title={error.userTitle}
        description={error.userMessage}
        nextStep={error.nextStep}
        onRetry={() => void loadAdminOverview()}
      />
    );
  }

  if (!data) {
    return null;
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Dashboard Operasional"
        description={`Fokus aktivitas harian ${data.store_name}: apa yang harus dikerjakan hari ini.`}
        breadcrumbs={[{ label: "Kulakan" }, { label: "Operasional" }]}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {quickActions.map((act) => (
              <Link key={act.href} href={act.href}>
                <Button variant="outline" size="sm" leftIcon={act.icon}>
                  {act.label}
                </Button>
              </Link>
            ))}
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void loadAdminOverview()}
              leftIcon={<RefreshCw className="h-4 w-4" />}
            >
              Muat Ulang
            </Button>
          </div>
        }
      />

      {/* Operational KPI Grid (strictly operational, zero profit/margin/COGS/capital) */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Transaksi Hari Ini"
          value={formatNumber(data.transactions.total_transactions)}
          subtitle={`${formatNumber(data.transactions.paid_count)} lunas · ${formatNumber(
            data.transactions.awaiting_payment_count,
          )} menunggu bayar`}
          icon={<ShoppingBag className="h-5 w-5" />}
          iconTone="primary"
          variant="tonal-blue"
        />
        <KpiCard
          label="Stok Tersedia & Kritis"
          value={`${formatNumber(data.inventory.total_available_sellable_units)} unit`}
          subtitle={`${formatNumber(data.inventory.low_stock_products_count)} produk menipis · ${formatNumber(
            data.inventory.out_of_stock_products_count,
          )} habis`}
          icon={<Boxes className="h-5 w-5" />}
          iconTone={data.inventory.low_stock_products_count > 0 ? "warning" : "success"}
        />
        <KpiCard
          label="Batch Kedaluwarsa / FEFO"
          value={formatNumber(
            data.expiry.near_expiry_batches_count + data.expiry.expired_batches_count,
          )}
          subtitle={`${formatNumber(data.expiry.expired_batches_count)} kedaluwarsa · ${formatNumber(
            data.expiry.near_expiry_batches_count,
          )} mendekati batas (${data.expiry.expiry_warning_days} hari)`}
          icon={<AlertTriangle className="h-5 w-5" />}
          iconTone={data.expiry.expired_batches_count > 0 ? "danger" : "warning"}
          variant="tonal-yellow"
        />
        <KpiCard
          label="Antrean Administrasi"
          value={`${formatNumber(data.pending_ocr_count)} nota`}
          subtitle={`${formatNumber(data.open_stock_counts_count)} sesi opname terbuka · ${formatNumber(
            data.inventory.pending_inspection_units,
          )} unit cek label`}
          icon={<FileText className="h-5 w-5" />}
          iconTone="secondary"
        />
      </div>

      {/* Action Tasks + Active Shifts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card padding="lg" className="lg:col-span-7">
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle>Apa yang Harus Dikerjakan Hari Ini?</CardTitle>
                <CardDescription>
                  Daftar prioritas operasional yang membutuhkan pemeriksaan atau tindak lanjut Anda.
                </CardDescription>
              </div>
              <Badge tone={data.action_tasks.length > 0 ? "warning" : "success"}>
                {data.action_tasks.length} Tugas
              </Badge>
            </div>
          </CardHeader>
          <CardContent>
            {data.action_tasks.length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="h-8 w-8 text-success" />}
                title="Operasional Hari Ini Terkendali"
                description="Tidak ada batch kedaluwarsa mendesak, stok kritis, atau nota tertunda saat ini."
              />
            ) : (
              <ul className="flex flex-col gap-3">
                {data.action_tasks.map((task) => (
                  <li
                    key={task.id}
                    className="flex flex-col justify-between gap-3 rounded-2xl border border-border bg-surface-subtle p-3.5 sm:flex-row sm:items-center"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <StatusBadge
                          tone={
                            task.severity === "critical"
                              ? "danger"
                              : task.severity === "warning"
                                ? "warning"
                                : "info"
                          }
                          label={
                            task.severity === "critical"
                              ? "Mendesak"
                              : task.severity === "warning"
                                ? "Perhatian"
                                : "Tindak Lanjut"
                          }
                        />
                        <p className="font-semibold text-text-primary">{task.title}</p>
                      </div>
                      <p className="mt-1 text-xs text-text-secondary">{task.description}</p>
                    </div>
                    <Link href={task.href} className="shrink-0">
                      <Button
                        variant="outline"
                        size="sm"
                        rightIcon={<ArrowRight className="h-3.5 w-3.5" />}
                      >
                        Tangani
                      </Button>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card padding="lg" className="lg:col-span-5">
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle>Shift Kasir Aktif</CardTitle>
                <CardDescription>
                  Ringkasan kasir yang sedang bertugas saat ini.
                </CardDescription>
              </div>
              <Link href="/shifts">
                <Button variant="ghost" size="sm">
                  Semua Shift
                </Button>
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.active_shifts.length === 0 ? (
              <EmptyState
                icon={<Clock className="h-7 w-7 text-text-muted" />}
                title="Belum Ada Shift Aktif"
                description="Kasir belum membuka shift hari ini."
              />
            ) : (
              <ul className="flex flex-col gap-2.5">
                {data.active_shifts.map((shift) => (
                  <li
                    key={shift.shift_id}
                    className="flex items-center justify-between gap-3 rounded-2xl border border-border bg-surface-subtle p-3"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <Users className="h-4 w-4 text-primary" aria-hidden="true" />
                        <p className="truncate text-sm font-semibold text-text-primary">
                          {shift.cashier_name}
                        </p>
                      </div>
                      <p className="mt-0.5 text-xs text-text-muted">
                        {shift.shift_number} · Buka {formatDateTimeID(shift.opened_at)}
                      </p>
                    </div>
                    <Badge tone="info">{formatNumber(shift.total_transactions_count)} tx</Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Urgent FEFO Batches + Recent Stock Movements */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card padding="lg" className="lg:col-span-6">
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle>Prioritas Batch &amp; Kedaluwarsa (FEFO)</CardTitle>
                <CardDescription>
                  Batch yang sudah kedaluwarsa atau paling mendekati batas simpan.
                </CardDescription>
              </div>
              <Link href="/inventory">
                <Button variant="ghost" size="sm">
                  Lihat Inventaris
                </Button>
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.urgent_expiry_batches.length === 0 ? (
              <EmptyState
                title="Tidak Ada Batch Mendesak"
                description="Seluruh batch aktif masih berada dalam masa simpan aman."
              />
            ) : (
              <ul className="flex flex-col gap-2.5">
                {data.urgent_expiry_batches.map((batch) => (
                  <li
                    key={batch.id}
                    className="flex items-center justify-between gap-3 rounded-2xl border border-border p-3"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-text-primary">
                        {batch.product_name_snapshot ?? "Produk"} ·{" "}
                        <span className="font-mono text-xs text-text-muted">
                          {batch.batch_code}
                        </span>
                      </p>
                      <p className="mt-0.5 text-xs text-text-secondary">
                        Sisa {formatNumber(batch.remaining_quantity)} {batch.unit_snapshot ?? "unit"}
                        {batch.expiry_date ? ` · Kedaluwarsa ${batch.expiry_date}` : ""}
                      </p>
                    </div>
                    <ExpiryStatusBadge
                      status={
                        batch.expiry_state === "expired"
                          ? "expired"
                          : batch.expiry_state === "expiring_today" ||
                              batch.expiry_state === "near_expiry"
                            ? "near_expiry"
                            : "safe"
                      }
                    />
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card padding="lg" className="lg:col-span-6">
          <CardHeader>
            <CardTitle>Aktivitas Pergerakan Stok Terbaru</CardTitle>
            <CardDescription>
              Riwayat keluar-masuk stok operasional terkini di toko.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {data.recent_movements.length === 0 ? (
              <EmptyState
                title="Belum Ada Aktivitas Stok"
                description="Pergerakan stok dari POS, waste, opname, dan penerimaan akan tampil di sini."
              />
            ) : (
              <ul className="flex flex-col gap-2.5">
                {data.recent_movements.map((mv) => {
                  const isInbound = mv.quantity_change > 0;
                  return (
                    <li
                      key={mv.id}
                      className="flex items-center justify-between gap-3 rounded-2xl border border-border p-3"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-text-primary">
                          {mv.product_name}
                        </p>
                        <p className="mt-0.5 text-xs text-text-muted">
                          {MOVEMENT_LABELS[mv.movement_type] ?? mv.movement_type} ·{" "}
                          {formatDateTimeID(mv.created_at)}
                        </p>
                      </div>
                      <Badge tone={isInbound ? "success" : "warning"}>
                        {isInbound ? `+${mv.quantity_change}` : mv.quantity_change} {mv.unit}
                      </Badge>
                    </li>
                  );
                })}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
