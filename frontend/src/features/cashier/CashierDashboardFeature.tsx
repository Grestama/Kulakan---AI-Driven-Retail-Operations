"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  CreditCard,
  Receipt,
  RefreshCw,
  ShoppingBag,
} from "lucide-react";
import { dashboardService } from "@/services";
import { formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { CashierDashboardOverviewResponse } from "@/types/dashboard";
import { DashboardSkeleton, EmptyState, ErrorState } from "@/components/feedback";
import { CurrencyDisplay, PaymentStatusBadge } from "@/components/shared";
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
} from "@/components/ui";

export function CashierDashboardFeature() {
  const [data, setData] = React.useState<CashierDashboardOverviewResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const loadCashierOverview = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await dashboardService.getCashierOverview();
      setData(res);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat beranda kasir",
              userMessage: "Ringkasan shift dan transaksi kasir belum dapat dimuat.",
              nextStep: "Coba muat ulang halaman.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadCashierOverview();
  }, [loadCashierOverview]);

  if (isLoading && !data) {
    return <DashboardSkeleton />;
  }

  if (error && !data) {
    return (
      <ErrorState
        title={error.userTitle}
        description={error.userMessage}
        nextStep={error.nextStep}
        onRetry={() => void loadCashierOverview()}
      />
    );
  }

  if (!data) {
    return null;
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={`Halo, ${data.cashier_name}`}
        description={`Workspace kasir ${data.store_name}. Layani pesanan pelanggan dengan cepat dan akurat.`}
        breadcrumbs={[{ label: "Kulakan" }, { label: "Dashboard Kasir" }]}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link href="/pos">
              <Button variant="primary" size="lg" leftIcon={<ShoppingBag className="h-4 w-4" />}>
                Buka Point of Sale
              </Button>
            </Link>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void loadCashierOverview()}
              leftIcon={<RefreshCw className="h-4 w-4" />}
            >
              Muat Ulang
            </Button>
          </div>
        }
      />

      {/* Shift Status Banner */}
      <Card variant={data.active_shift ? "tonal-blue" : "tonal-yellow"} padding="lg">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={data.active_shift ? "success" : "warning"}>
                {data.active_shift ? "Shift Aktif" : "Belum Ada Shift Aktif"}
              </Badge>
              {data.active_shift ? (
                <span className="font-mono text-xs font-semibold text-text-secondary">
                  {data.active_shift.shift_number}
                </span>
              ) : null}
            </div>
            {data.active_shift ? (
              <div className="mt-2">
                <p className="text-base font-bold text-text-primary">
                  Shift dimulai {formatDateTimeID(data.active_shift.opened_at)}
                </p>
                <p className="mt-1 text-xs text-text-secondary">
                  Kas Awal: <CurrencyDisplay amount={data.active_shift.opening_cash} /> · Tunai:{" "}
                  <CurrencyDisplay amount={data.active_shift.cash_sales_total} /> · QRIS:{" "}
                  <CurrencyDisplay amount={data.active_shift.qris_sales_total} /> ·{" "}
                  {formatNumber(data.active_shift.transactions_count)} transaksi lunas
                </p>
              </div>
            ) : (
              <div className="mt-2">
                <p className="text-base font-bold text-text-primary">
                  Mulai shift terlebih dahulu untuk mencatat kas awal laci
                </p>
                <p className="mt-1 text-xs text-text-secondary">
                  Transaksi yang dibuat setelah shift dibuka akan otomatis tercatat pada laporan shift Anda.
                </p>
              </div>
            )}
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Link href="/shifts">
              <Button variant="outline" leftIcon={<Clock className="h-4 w-4" />}>
                {data.active_shift ? "Kelola / Tutup Shift" : "Mulai Shift"}
              </Button>
            </Link>
            <Link href="/pos">
              <Button variant="primary" rightIcon={<ArrowRight className="h-4 w-4" />}>
                Transaksi Baru
              </Button>
            </Link>
          </div>
        </div>
      </Card>

      {/* Lightweight Cashier KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard
          label="Pesanan Saya Hari Ini"
          value={formatNumber(data.today_summary.paid_count)}
          subtitle={`Total pesanan: ${formatNumber(data.today_summary.total_orders)} · Dibatalkan: ${formatNumber(
            data.today_summary.cancelled_count,
          )}`}
          icon={<CheckCircle2 className="h-5 w-5" />}
          iconTone="success"
        />
        <KpiCard
          label="Menunggu Pembayaran"
          value={formatNumber(data.today_summary.awaiting_payment_count)}
          subtitle="Pesanan aktif belum lunas"
          icon={<Clock className="h-5 w-5" />}
          iconTone={data.today_summary.awaiting_payment_count > 0 ? "warning" : "primary"}
        />
        <KpiCard
          label="Total Pembayaran Shift / Hari Ini"
          value={<CurrencyDisplay amount={data.today_summary.total_collected} />}
          subtitle={
            <>
              Tunai: <CurrencyDisplay amount={data.today_summary.cash_total} /> · QRIS:{" "}
              <CurrencyDisplay amount={data.today_summary.qris_total} />
            </>
          }
          icon={<CreditCard className="h-5 w-5" />}
          iconTone="primary"
        />
      </div>

      {/* Unfinished Orders & Recent Own Transactions */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card padding="lg" className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Pesanan Belum Selesai</CardTitle>
            <CardDescription>
              Order Anda yang masih menunggu pembayaran Tunai atau QRIS.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {data.unfinished_sales.length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="h-7 w-7 text-success" />}
                title="Tidak Ada Pesanan Tertunda"
                description="Semua pesanan Anda hari ini sudah diproses."
              />
            ) : (
              <ul className="flex flex-col gap-2.5">
                {data.unfinished_sales.map((sale) => (
                  <li
                    key={sale.id}
                    className="flex items-center justify-between gap-3 rounded-2xl border border-border bg-surface-subtle p-3"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-mono text-xs font-semibold text-text-primary">
                        {sale.transaction_number ?? sale.id.slice(0, 8)}
                      </p>
                      <p className="mt-0.5 text-xs text-text-secondary">
                        {sale.item_count} item · <CurrencyDisplay amount={sale.grand_total} />
                      </p>
                    </div>
                    <Link href="/pos">
                      <Button variant="outline" size="sm">
                        Lanjutkan
                      </Button>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card padding="lg" className="lg:col-span-7">
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div>
                <CardTitle>Transaksi Terakhir Saya</CardTitle>
                <CardDescription>
                  Riwayat pesanan yang Anda layani pada perangkat ini.
                </CardDescription>
              </div>
              <Link href="/transactions">
                <Button variant="ghost" size="sm" leftIcon={<Receipt className="h-4 w-4" />}>
                  Semua Transaksi
                </Button>
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.recent_sales.length === 0 ? (
              <EmptyState
                title="Belum Ada Transaksi"
                description="Mulai transaksi pertama Anda melalui tombol Point of Sale."
                action={
                  <Link href="/pos">
                    <Button variant="primary" size="sm">
                      Buka POS
                    </Button>
                  </Link>
                }
              />
            ) : (
              <ul className="flex flex-col gap-2.5">
                {data.recent_sales.map((sale) => (
                  <li
                    key={sale.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border p-3"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="font-mono text-xs font-semibold text-text-primary">
                          {sale.transaction_number ?? sale.id.slice(0, 8)}
                        </p>
                        <PaymentStatusBadge
                          status={
                            sale.status as
                              | "paid"
                              | "awaiting_payment"
                              | "failed"
                              | "expired"
                              | "cancelled"
                          }
                        />
                      </div>
                      <p className="mt-0.5 text-xs text-text-muted">
                        {formatDateTimeID(sale.transaction_date)} · {sale.item_count} item
                        {sale.payment_method
                          ? ` · ${sale.payment_method === "cash" ? "Tunai" : "QRIS"}`
                          : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <CurrencyDisplay amount={sale.grand_total} className="text-sm" />
                      <Link href="/transactions">
                        <Button variant="ghost" size="sm">
                          Detail
                        </Button>
                      </Link>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
