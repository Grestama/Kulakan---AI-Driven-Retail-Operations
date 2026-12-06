"use client";

import * as React from "react";
import { HandCoins, PackageCheck, RefreshCw, Store } from "lucide-react";
import {
  consignmentService,
  dashboardService,
  financialService,
  supplierService,
} from "@/services";
import { formatDateID, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type {
  DashboardConsignmentSummaryResponse,
  DashboardPeriodPreset,
} from "@/types/dashboard";
import type { SupplierSettlementStatement } from "@/types/financial";
import type { ConsignmentReceipt, SupplierItem } from "@/types/supplier";
import {
  EmptyState,
  ErrorState,
  InlineLoader,
  SupplierPortalSkeleton,
} from "@/components/feedback";
import { CurrencyDisplay, DateTapeLabel } from "@/components/shared";
import {
  AmbientBackground,
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  DataTable,
  PageHeader,
  StatusBadge,
  type DataTableColumn,
} from "@/components/ui";

/**
 * Isolated Supplier Sales Transparency Portal (FR-017, FR-018).
 * Strictly queries supplier-scoped endpoints; never displays other suppliers or store commissions.
 */
export function SupplierPortalFeature() {
  const [period, setPeriod] = React.useState<DashboardPeriodPreset>("current_month");
  const [profile, setProfile] = React.useState<SupplierItem | null>(null);
  const [summary, setSummary] = React.useState<DashboardConsignmentSummaryResponse | null>(null);
  const [receipts, setReceipts] = React.useState<ConsignmentReceipt[]>([]);
  const [settlements, setSettlements] = React.useState<SupplierSettlementStatement[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const loadPortal = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [prof, sum, rec, setl] = await Promise.all([
        supplierService.getMySupplierProfile(),
        dashboardService.getConsignmentSummary({ period }),
        consignmentService.listReceipts({ limit: 30, offset: 0 }),
        financialService.listSettlements({ limit: 30, offset: 0 }),
      ]);
      setProfile(prof);
      setSummary(sum);
      setReceipts(rec.items);
      setSettlements(setl.items);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat Portal Pemasok",
              userMessage: "Data barang titipan Anda belum dapat dimuat saat ini.",
              nextStep: "Coba muat ulang kembali.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, [period]);

  React.useEffect(() => {
    void loadPortal();
  }, [loadPortal]);

  const ownItem = summary?.items[0] ?? null;

  const settlementColumns: DataTableColumn<SupplierSettlementStatement>[] = [
    {
      key: "number",
      header: "Nomor Statement",
      render: (row) => (
        <div>
          <p className="font-mono text-sm font-semibold">{row.statement_number}</p>
          <p className="text-xs text-text-muted">
            {formatDateID(row.period_start)} – {formatDateID(row.period_end)}
          </p>
        </div>
      ),
    },
    {
      key: "sold",
      header: "Terjual",
      numeric: true,
      render: (row) => `${formatNumber(row.consignment_units_sold)} unit`,
    },
    {
      key: "entitlement",
      header: "Hak Bagi Hasil Anda",
      numeric: true,
      render: (row) => <CurrencyDisplay amount={row.supplier_entitlement_amount} />,
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <StatusBadge
          tone={
            row.status === "settled"
              ? "success"
              : row.status === "disputed"
                ? "danger"
                : "info"
          }
          label={
            row.status === "settled"
              ? "Sudah Dibayar"
              : row.status === "disputed"
                ? "Dalam Peninjauan"
                : "Disetujui — Siap Bayar"
          }
        />
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Portal Mitra Pemasok"
        description={
          profile
            ? `Transparansi barang titipan dan hak bagi hasil khusus untuk ${profile.name} (${profile.supplier_code}).`
            : "Pantau stok titipan, penjualan produk Anda, dan statement bagi hasil yang telah disetujui."
        }
        breadcrumbs={[{ label: "Kulakan" }, { label: "Portal Pemasok" }]}
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={() => void loadPortal()}
            leftIcon={<RefreshCw className="h-4 w-4" />}
          >
            Muat Ulang
          </Button>
        }
      />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["today", "Hari Ini"],
              ["last_7_days", "7 Hari"],
              ["current_month", "Bulan Ini"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setPeriod(key)}
              className={`min-h-10 rounded-full border px-4 text-sm font-medium transition-colors cursor-pointer ${
                period === key
                  ? "border-primary-outline bg-primary text-primary-foreground font-semibold shadow-xs"
                  : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary hover:text-primary-foreground"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        {isLoading && summary ? <InlineLoader label="Memperbarui ringkasan..." /> : null}
      </div>

      {isLoading && !summary ? (
        <SupplierPortalSkeleton />
      ) : error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          onRetry={() => void loadPortal()}
        />
      ) : summary ? (
        <>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:items-stretch">
            <Card
              variant="hero"
              padding="lg"
              emphasis="strong"
              className="animate-card-enter flex flex-col justify-between overflow-hidden lg:col-span-6"
            >
              <AmbientBackground variant="hero" />
              <div className="relative z-10 flex h-full flex-col justify-between">
                <div>
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-3 py-1 text-xs font-semibold text-secondary-foreground shadow-xs">
                    <HandCoins className="h-3.5 w-3.5" />
                    Estimasi Hak Bagi Hasil Anda
                  </span>
                  <p className="mt-4 text-3xl font-bold text-hero-foreground">
                    <CurrencyDisplay amount={summary.estimated_supplier_entitlement} />
                  </p>
                </div>
                <p className="mt-3 text-xs text-hero-foreground/85">
                  Periode {summary.period_start} s.d. {summary.period_end} &middot; Berdasarkan
                  perjanjian konsinyasi aktif Anda.
                </p>
              </div>
            </Card>

            <Card
              variant="tonal-yellow"
              interactive
              className="animate-card-enter stagger-1 flex flex-col justify-between overflow-hidden lg:col-span-3"
            >
              <AmbientBackground variant="tonal-peach" />
              <div className="relative z-10 flex h-full flex-col justify-between">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-on-secondary-container">
                    Unit Terjual
                  </p>
                  <p className="mt-2 text-2xl font-bold tabular-nums">
                    {formatNumber(ownItem?.units_sold_in_period ?? summary.consignment_units_sold)} unit
                  </p>
                </div>
                <p className="mt-3 border-t border-secondary-border/50 pt-2.5 text-xs text-text-secondary">
                  Penjualan bersih: <CurrencyDisplay amount={summary.consignment_net_sales} />
                </p>
              </div>
            </Card>

            <Card
              variant="tonal-blue"
              interactive
              className="animate-card-enter stagger-2 flex flex-col justify-between lg:col-span-3"
            >
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-on-primary-container">
                  Sisa Stok Aktif
                </p>
                <p className="mt-2 text-2xl font-bold tabular-nums">
                  {formatNumber(ownItem?.units_remaining_active ?? 0)} unit
                </p>
              </div>
              <p className="mt-3 border-t border-primary-border/50 pt-2.5 text-xs text-text-secondary">
                Retur: {formatNumber(ownItem?.units_returned_in_period ?? 0)} &middot; Rusak:{" "}
                {formatNumber(ownItem?.units_damaged_in_period ?? 0)}
              </p>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Statement Bagi Hasil Disetujui</CardTitle>
              <CardDescription>
                Hanya menampilkan statement dari laporan yang telah disetujui Pemilik Toko.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <DataTable
                columns={settlementColumns}
                data={settlements}
                rowKey={(s) => s.id}
                caption="Statement bagi hasil pemasok"
                emptyState={
                  <EmptyState
                    icon={<Store className="h-6 w-6" />}
                    title="Belum ada statement disetujui"
                    description="Statement bagi hasil akan muncul otomatis setelah Pemilik Toko menyetujui laporan periode."
                  />
                }
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Riwayat Berita Acara Penerimaan Terkonfirmasi</CardTitle>
              <CardDescription>Daftar serah terima barang titipan milik Anda.</CardDescription>
            </CardHeader>
            <CardContent>
              {receipts.length === 0 ? (
                <EmptyState
                  icon={<PackageCheck className="h-6 w-6" />}
                  title="Belum ada penerimaan terkonfirmasi"
                  description="Nota titip jual digital akan muncul di sini setelah dikonfirmasi toko."
                />
              ) : (
                <div className="flex flex-col gap-3">
                  {receipts.map((rec) => (
                    <div
                      key={rec.id}
                      className="rounded-2xl border border-border bg-surface-subtle p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-sm font-bold">{rec.receipt_number}</span>
                        <Badge tone="success">{formatDateTimeID(rec.received_at)}</Badge>
                      </div>
                      <ul className="mt-3 divide-y divide-border/70">
                        {rec.items.map((line) => (
                          <li
                            key={line.id}
                            className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"
                          >
                            <div>
                              <p className="font-medium">{line.product_name_snapshot}</p>
                              <DateTapeLabel
                                expiryDate={line.expiration_date}
                                expirationStatus={line.expiration_status}
                              />
                            </div>
                            <div className="text-right text-xs tabular-nums text-text-secondary">
                              <p className="font-semibold text-text-primary">
                                Diterima {line.quantity_received} {line.unit_snapshot}
                              </p>
                              <p>
                                Sisa {line.quantity_remaining ?? "-"} &middot; Rusak{" "}
                                {line.quantity_damaged ?? 0} &middot; Retur{" "}
                                {line.quantity_returned ?? 0}
                              </p>
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <p className="text-xs text-text-muted">{summary.operational_disclaimer}</p>
        </>
      ) : null}
    </div>
  );
}
