"use client";

import * as React from "react";
import {
  ArrowDownUp,
  ArrowRight,
  ArrowUpRight,
  ChevronDown,
  ChevronRight,
  Handshake,
  Mic,
  Search,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { financialService } from "@/services";
import { cn } from "@/lib/utils/cn";
import { formatCurrencyIDR, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { KULAKAN_CHART_COLORS } from "@/styles/tokens";
import { Alert, EmptyState, ErrorState, InlineLoader } from "@/components/feedback";
import {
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
  Select,
  StatusBadge,
} from "@/components/ui";
import {
  BI_PALETTE,
  ConsignmentShareStackedChart,
  ConsignmentTrendChart,
  ExpenseTrendChart,
  ProfitabilityWaterfallChart,
  SalesTrendLineChart,
  formatCompactIDR,
  formatPercentID,
  toSafeNumber,
} from "@/features/reports/FinancialCharts";
import type { DrilldownTarget } from "@/features/reports/FinancialDrilldownDrawer";
import type { FinancialFilterState } from "@/features/reports/FinancialFilterToolbar";
import { ApiClientError } from "@/types/api";
import type {
  DrilldownSortBy,
  ExpenseCategory,
  FinancialAnalyticsResponse,
  ProductAnalyticsRow,
  ProductSortMetric,
  SortOrder,
  SupplierAnalyticsRow,
  TransactionDrilldownListResponse,
} from "@/types/financial";

const RECON_META: Record<
  SupplierAnalyticsRow["reconciliation_status"],
  { label: string; tone: "success" | "info" | "danger" | "neutral" | "warning" }
> = {
  settled: { label: "Lunas", tone: "success" },
  ready_for_settlement: { label: "Siap Bayar", tone: "info" },
  disputed: { label: "Sengketa", tone: "danger" },
  draft: { label: "Draft Laporan", tone: "warning" },
  unreported: { label: "Belum Dilaporkan", tone: "neutral" },
};

/* ============================================================================
 * 1. Overview BI Panel (Executive Summary)
 * ========================================================================== */

export function OverviewAnalyticsView({
  analytics,
  onDrilldown,
  onJumpTab,
}: {
  analytics: FinancialAnalyticsResponse;
  onDrilldown: (target: DrilldownTarget) => void;
  onJumpTab: (tab: "sales_products" | "payments_expenses" | "consignment") => void;
}) {
  const categorySegments = analytics.category_distribution.slice(0, 6).map((c, idx) => ({
    id: c.category,
    label: c.category,
    value: toSafeNumber(c.net_sales),
    displayValue: formatCompactIDR(c.net_sales),
    hint: `${formatNumber(c.units_sold)} unit`,
    color: BI_PALETTE[idx % BI_PALETTE.length],
  }));

  const paymentSegments = analytics.payments.by_method.map((pm, idx) => ({
    id: pm.payment_method,
    label: pm.label,
    value: toSafeNumber(pm.amount_received),
    displayValue: formatCompactIDR(pm.amount_received),
    hint: `${formatNumber(pm.transaction_count)} transaksi`,
    color:
      pm.channel_group === "cash"
        ? KULAKAN_CHART_COLORS.success
        : BI_PALETTE[idx % BI_PALETTE.length],
  }));

  return (
    <div className="flex flex-col gap-5">
      {/* Row 1: Sales Trend + Profitability Waterfall (uniform 50/50 equal width & height) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-stretch">
        <Card interactive className="flex flex-col">
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <CardTitle>Tren Penjualan &amp; Volume Transaksi</CardTitle>
                <CardDescription>
                  Perbandingan Gross Sales, Net Sales, dan transaksi lunas ({analytics.period.label}).
                </CardDescription>
              </div>
              <Badge tone="neutral" className="shrink-0 whitespace-nowrap">
                {analytics.period.granularity === "hour"
                  ? "Per Jam"
                  : analytics.period.granularity === "day"
                    ? "Harian"
                    : analytics.period.granularity === "week"
                      ? "Mingguan"
                      : "Bulanan"}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col">
            <SalesTrendLineChart
              className="flex-1"
              points={analytics.sales_trend}
              compareEnabled={analytics.period.compare_enabled}
              onSelectBucket={(bucketKey, fullLabel) =>
                onDrilldown({
                  kind: "transactions",
                  title: `Transaksi — ${fullLabel}`,
                  subtitle: "Transaksi terverifikasi pada titik waktu yang dipilih dari grafik tren.",
                  bucketKey,
                })
              }
            />
          </CardContent>
        </Card>

        <Card interactive className="flex flex-col">
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <CardTitle>Struktur Profitabilitas (Waterfall)</CardTitle>
                <CardDescription>
                  Net Sales hingga Estimasi Laba Bersih dengan pemisahan eksplisit hak pemasok.
                </CardDescription>
              </div>
              <Badge tone="neutral" className="shrink-0 whitespace-nowrap">
                PRD §16.7
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col">
            <ProfitabilityWaterfallChart
              className="flex-1 justify-between"
              steps={analytics.profitability.waterfall}
            />
          </CardContent>
        </Card>
      </div>

      {/* Row 2: Category Donut + Payment Composition Donut (uniform 50/50) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-stretch">
        <Card interactive className="flex flex-col">
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <CardTitle>Distribusi Penjualan per Kategori</CardTitle>
                <CardDescription>Klik kategori untuk melihat transaksi pendukung.</CardDescription>
              </div>
              <Button
                variant="ghost"
                size="sm"
                className="shrink-0 whitespace-nowrap"
                onClick={() => onJumpTab("sales_products")}
                rightIcon={<ArrowRight className="h-3.5 w-3.5" />}
              >
                Detail Produk
              </Button>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-center">
            <CompositionDonutChart
              segments={categorySegments}
              centerLabel="Net Sales"
              centerValue={formatCompactIDR(analytics.profitability.net_sales)}
              emptyLabel="Belum ada penjualan kategori pada periode ini."
              onSelect={(cat) =>
                onDrilldown({
                  kind: "transactions",
                  title: `Kategori: ${cat}`,
                  subtitle: `Rincian transaksi produk pada kategori ${cat}.`,
                  category: cat,
                  applyFilterPatch: { category: cat },
                })
              }
            />
          </CardContent>
        </Card>

        <Card interactive className="flex flex-col">
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <CardTitle>Komposisi Pembayaran Terverifikasi</CardTitle>
                <CardDescription>
                  Tunai vs digital (pembayaran pending/gagal dipisahkan).
                </CardDescription>
              </div>
              <Button
                variant="ghost"
                size="sm"
                className="shrink-0 whitespace-nowrap"
                onClick={() => onJumpTab("payments_expenses")}
                rightIcon={<ArrowRight className="h-3.5 w-3.5" />}
              >
                Detail Beban
              </Button>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-center">
            <CompositionDonutChart
              segments={paymentSegments}
              centerLabel="Diterima"
              centerValue={formatCompactIDR(analytics.payments.total_verified_received)}
              emptyLabel="Belum ada pembayaran terverifikasi pada periode ini."
              onSelect={(pm) => {
                const label =
                  analytics.payments.by_method.find((m) => m.payment_method === pm)?.label ?? pm;
                onDrilldown({
                  kind: "transactions",
                  title: `Pembayaran: ${label}`,
                  subtitle: `Transaksi terverifikasi menggunakan metode ${label}.`,
                  paymentMethod: pm,
                  applyFilterPatch: { paymentMethod: pm },
                });
              }}
            />
          </CardContent>
        </Card>
      </div>

      {/* Row 3: Top 5 Products + Consignment Quick Highlight (uniform 50/50) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-stretch">
        <Card interactive className="flex flex-col">
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <CardTitle>Top 5 Produk Terlaris</CardTitle>
                <CardDescription>Klik produk untuk drill-down transaksi terkait.</CardDescription>
              </div>
              <Button
                variant="ghost"
                size="sm"
                className="shrink-0 whitespace-nowrap"
                onClick={() => onJumpTab("sales_products")}
                rightIcon={<ArrowRight className="h-3.5 w-3.5" />}
              >
                Lihat Semua
              </Button>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col">
            {analytics.top_products.length > 0 ? (
              <InteractiveBarChart
                items={analytics.top_products.slice(0, 5).map((p, idx) => ({
                  id: p.product_id,
                  label: `#${p.rank} ${p.product_name} · ${p.category}`,
                  value:
                    analytics.product_sort === "revenue"
                      ? toSafeNumber(p.net_sales)
                      : p.units_sold,
                  displayValue: formatCurrencyIDR(p.net_sales),
                  subLabel: `${formatNumber(p.units_sold)} ${p.unit} · ${formatPercentID(p.contribution_pct)}`,
                  color: BI_PALETTE[idx % BI_PALETTE.length],
                }))}
                emptyLabel="Belum ada produk terjual pada periode ini."
                onSelect={(pid) => {
                  const row = analytics.top_products.find((p) => p.product_id === pid);
                  if (!row) return;
                  onDrilldown({
                    kind: "transactions",
                    title: `Produk: ${row.product_name}`,
                    subtitle: `${formatNumber(row.units_sold)} ${row.unit} terjual (${formatCurrencyIDR(row.net_sales)}).`,
                    productId: row.product_id,
                    applyFilterPatch: { productId: row.product_id },
                  });
                }}
              />
            ) : (
              <EmptyState
                className="flex-1"
                title="Belum ada produk terjual"
                description="Peringkat Top 5 produk terlaris muncul otomatis setelah ada transaksi lunas pada periode ini."
              />
            )}
          </CardContent>
        </Card>

        <Card interactive className="flex flex-col border-secondary-border/80 bg-secondary-soft/30">
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <CardTitle className="flex items-center gap-2">
                  <Handshake className="h-4 w-4 shrink-0 text-secondary" />
                  Ringkasan Konsinyasi UMKM
                </CardTitle>
                <CardDescription>
                  Kewajiban pemasok terpisah dari omzet &amp; beban toko.
                </CardDescription>
              </div>
              <Button
                variant="outline"
                size="sm"
                className="shrink-0 whitespace-nowrap"
                onClick={() => onJumpTab("consignment")}
              >
                Analitik
              </Button>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between gap-3">
            <div className="grid grid-cols-2 gap-2.5">
              <div className="rounded-2xl border border-border-subtle bg-surface p-3">
                <p className="text-[11px] text-text-muted">Penjualan Konsinyasi</p>
                <p className="mt-1 text-base font-bold tabular-nums text-text-primary">
                  {formatCompactIDR(analytics.consignment.total_consignment_sales)}
                </p>
                <p className="text-[10px] tabular-nums text-text-muted">
                  {formatNumber(analytics.consignment.total_consignment_units_sold)} unit terjual
                </p>
              </div>
              <div className="rounded-2xl border border-secondary-border bg-surface p-3">
                <p className="text-[11px] text-text-muted">Hak Pemasok</p>
                <p className="mt-1 text-base font-bold tabular-nums text-text-primary">
                  {formatCompactIDR(analytics.consignment.total_supplier_entitlement)}
                </p>
                <p className="text-[10px] text-text-muted">Kewajiban bagi hasil</p>
              </div>
              <div className="rounded-2xl border border-primary-border bg-surface p-3">
                <p className="text-[11px] text-text-muted">Komisi Toko</p>
                <p className="mt-1 text-base font-bold tabular-nums text-primary">
                  {formatCompactIDR(analytics.consignment.total_store_commission)}
                </p>
                <p className="text-[10px] text-text-muted">Masuk Laba Kotor</p>
              </div>
              <div className="rounded-2xl border border-border-subtle bg-surface p-3">
                <p className="text-[11px] text-text-muted">Pemasok Aktif Terjual</p>
                <p className="mt-1 text-base font-bold tabular-nums text-text-primary">
                  {formatNumber(analytics.consignment.active_suppliers_with_sales)} pemasok
                </p>
                <p className="text-[10px] text-text-muted">
                  Porsi {formatPercentID(analytics.consignment.share_of_store_net_sales_pct)}
                </p>
              </div>
            </div>
            <p className="rounded-xl border border-border-subtle bg-surface/80 px-3 py-2 text-[11px] text-text-secondary">
              {analytics.active_catalog_products_count === 0
                ? "Belum ada produk aktif pada katalog toko untuk periode ini."
                : analytics.zero_sale_products_count > 0
                  ? `${formatNumber(analytics.zero_sale_products_count)} dari ${formatNumber(analytics.active_catalog_products_count)} produk aktif belum memiliki penjualan pada periode ini.`
                  : "Seluruh produk katalog aktif memiliki catatan penjualan pada periode ini."}
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

/* ============================================================================
 * 2. Sales Performance & Product Analytics Panel
 * ========================================================================== */

export function SalesProductsAnalyticsView({
  analytics,
  productSort,
  onChangeProductSort,
  includeZeroSales,
  onToggleIncludeZeroSales,
  onDrilldown,
}: {
  analytics: FinancialAnalyticsResponse;
  productSort: ProductSortMetric;
  onChangeProductSort: (metric: ProductSortMetric) => void;
  includeZeroSales: boolean;
  onToggleIncludeZeroSales: (val: boolean) => void;
  onDrilldown: (target: DrilldownTarget) => void;
}) {
  const drillProduct = (row: ProductAnalyticsRow) => {
    onDrilldown({
      kind: "transactions",
      title: `Produk: ${row.product_name}`,
      subtitle: `${row.category} · ${formatNumber(row.units_sold)} ${row.unit} terjual (${formatCurrencyIDR(row.net_sales)}).`,
      productId: row.product_id,
      applyFilterPatch: { productId: row.product_id },
    });
  };

  return (
    <div className="flex flex-col gap-5">
      {/* Full-width Sales Trend */}
      <Card interactive>
        <CardHeader>
          <CardTitle>Tren Penjualan Multi-Seri ({analytics.period.label})</CardTitle>
          <CardDescription>
            Aktifkan/sembunyikan seri melalui legenda. Klik titik grafik untuk membuka transaksi pada rentang waktu tersebut.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <SalesTrendLineChart
            points={analytics.sales_trend}
            compareEnabled={analytics.period.compare_enabled}
            height={300}
            onSelectBucket={(bucketKey, fullLabel) =>
              onDrilldown({
                kind: "transactions",
                title: `Transaksi — ${fullLabel}`,
                subtitle: "Transaksi terverifikasi pada bucket tren yang dipilih.",
                bucketKey,
              })
            }
          />
        </CardContent>
      </Card>

      {/* Sort & Zero-Sale Control Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold text-text-secondary">Urutkan peringkat berdasarkan:</span>
          <div className="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
            {(
              [
                ["quantity", "Unit Terjual"],
                ["revenue", "Omzet (Net Sales)"],
              ] as const
            ).map(([metric, label]) => (
              <button
                key={metric}
                type="button"
                aria-pressed={productSort === metric}
                onClick={() => onChangeProductSort(metric)}
                className={cn(
                  "rounded-full px-3 py-1 text-xs font-semibold transition-all cursor-pointer",
                  productSort === metric
                    ? "bg-primary text-primary-foreground shadow-xs"
                    : "text-text-secondary hover:text-text-primary",
                )}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <label className="inline-flex items-center gap-2 text-xs font-medium text-text-secondary cursor-pointer">
          <input
            type="checkbox"
            checked={includeZeroSales}
            onChange={(e) => onToggleIncludeZeroSales(e.target.checked)}
            className="h-4 w-4 rounded accent-primary"
          />
          Tampilkan produk aktif terjual 0 ({formatNumber(analytics.zero_sale_products_count)})
        </label>
      </div>

      {/* Top Selling vs Lowest Selling side-by-side equal height */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-stretch">
        <Card interactive className="flex flex-col">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <TrendingUp className="h-4 w-4 text-success" />
              Produk Terlaris
            </CardTitle>
            <CardDescription>
              Diurutkan berdasarkan {productSort === "quantity" ? "jumlah unit terjual" : "kontribusi omzet"}.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col">
            {analytics.top_products.length > 0 ? (
              <div className="flex flex-col gap-2">
                {analytics.top_products.map((row) => (
                  <button
                    key={row.product_id}
                    type="button"
                    onClick={() => drillProduct(row)}
                    className="flex w-full items-center justify-between gap-3 rounded-2xl border border-transparent bg-surface-subtle/55 px-3 py-2.5 text-left text-xs transition-all hover:border-primary-border hover:bg-primary-soft/55 cursor-pointer"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary text-[11px] font-bold text-primary-foreground tabular-nums">
                        {row.rank}
                      </span>
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-text-primary">{row.product_name}</p>
                        <p className="truncate text-[11px] text-text-muted">
                          {row.category} &middot; {formatNumber(row.units_sold)} {row.unit} &middot;{" "}
                          {formatNumber(row.transaction_count)} tx
                        </p>
                      </div>
                    </div>
                    <div className="shrink-0 text-right tabular-nums">
                      <p className="font-bold text-text-primary">{formatCurrencyIDR(row.net_sales)}</p>
                      <p className="text-[11px] text-success">
                        {formatPercentID(row.contribution_pct)} kontribusi
                      </p>
                    </div>
                  </button>
                ))}
              </div>
            ) : (
              <EmptyState
                className="flex-1"
                title="Belum ada produk terjual"
                description="Produk terlaris muncul setelah ada transaksi terverifikasi."
              />
            )}
          </CardContent>
        </Card>

        <Card interactive className="flex flex-col">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <TrendingDown className="h-4 w-4 text-warning" />
              Produk Penjualan Terendah
            </CardTitle>
            <CardDescription>
              Identifikasi produk lambat laku atau belum terjual untuk evaluasi stok &amp; promo.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col">
            {analytics.lowest_products.length > 0 ? (
              <div className="flex flex-col gap-2">
                {analytics.lowest_products.map((row) => (
                  <button
                    key={row.product_id}
                    type="button"
                    onClick={() => drillProduct(row)}
                    className="flex w-full items-center justify-between gap-3 rounded-2xl border border-transparent bg-surface-subtle/55 px-3 py-2.5 text-left text-xs transition-all hover:border-primary-border hover:bg-primary-soft/55 cursor-pointer"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-border bg-surface text-[11px] font-bold text-text-secondary tabular-nums">
                        {row.rank}
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <p className="truncate font-semibold text-text-primary">{row.product_name}</p>
                          {row.is_zero_sale ? <Badge tone="warning">Terjual 0</Badge> : null}
                        </div>
                        <p className="truncate text-[11px] text-text-muted">
                          {row.category} &middot; {formatNumber(row.units_sold)} {row.unit}
                        </p>
                      </div>
                    </div>
                    <div className="shrink-0 text-right tabular-nums">
                      <p className="font-bold text-text-primary">{formatCurrencyIDR(row.net_sales)}</p>
                      <p className="text-[11px] text-text-muted">
                        {formatPercentID(row.contribution_pct)}
                      </p>
                    </div>
                  </button>
                ))}
              </div>
            ) : (
              <EmptyState
                className="flex-1"
                title="Tidak ada data produk"
                description={
                  includeZeroSales
                    ? "Belum ada produk aktif pada filter ini."
                    : "Aktifkan opsi tampilkan produk terjual 0 untuk meninjau katalog tanpa penjualan."
                }
              />
            )}
          </CardContent>
        </Card>
      </div>

      {/* Horizontal Comparison Bar + Category Sales Donut (uniform 50/50) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-stretch">
        <Card interactive className="flex flex-col">
          <CardHeader>
            <CardTitle>Perbandingan Performa Produk (Horizontal Bar)</CardTitle>
            <CardDescription>Klik batang produk untuk melihat daftar transaksi aktual.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col">
            {analytics.product_comparison.length > 0 ? (
              <InteractiveBarChart
                items={analytics.product_comparison.map((p, idx) => ({
                  id: p.product_id,
                  label: `${p.product_name} (${p.category})`,
                  value: productSort === "revenue" ? toSafeNumber(p.net_sales) : p.units_sold,
                  displayValue:
                    productSort === "revenue"
                      ? formatCurrencyIDR(p.net_sales)
                      : `${formatNumber(p.units_sold)} ${p.unit}`,
                  subLabel:
                    productSort === "revenue"
                      ? `${formatNumber(p.units_sold)} ${p.unit}`
                      : formatCompactIDR(p.net_sales),
                  color: BI_PALETTE[idx % BI_PALETTE.length],
                }))}
                onSelect={(pid) => {
                  const row = analytics.product_comparison.find((p) => p.product_id === pid);
                  if (row) drillProduct(row);
                }}
              />
            ) : (
              <EmptyState
                className="flex-1"
                title="Belum ada data perbandingan"
                description="Grafik perbandingan performa produk muncul saat ada produk terjual pada periode ini."
              />
            )}
          </CardContent>
        </Card>

        <Card interactive className="flex flex-col">
          <CardHeader>
            <CardTitle>Komposisi per Kategori</CardTitle>
            <CardDescription>Persentase kontribusi Net Sales tiap kategori produk.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-center">
            <CompositionDonutChart
              segments={analytics.category_distribution.map((c, idx) => ({
                id: c.category,
                label: c.category,
                value: toSafeNumber(c.net_sales),
                displayValue: formatCurrencyIDR(c.net_sales),
                hint: `${formatNumber(c.units_sold)} unit · ${c.product_count} SKU`,
                color: BI_PALETTE[idx % BI_PALETTE.length],
              }))}
              centerLabel="Total"
              centerValue={formatCompactIDR(analytics.profitability.net_sales)}
              onSelect={(cat) =>
                onDrilldown({
                  kind: "transactions",
                  title: `Kategori: ${cat}`,
                  category: cat,
                  applyFilterPatch: { category: cat },
                })
              }
            />
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

/* ============================================================================
 * 3. Payment, Expense & Profitability Analytics Panel
 * ========================================================================== */

export function PaymentsExpensesAnalyticsView({
  analytics,
  onDrilldown,
}: {
  analytics: FinancialAnalyticsResponse;
  onDrilldown: (target: DrilldownTarget) => void;
}) {
  const { payments, expenses, profitability, period } = analytics;
  const unverifiedTotalCount =
    payments.pending_count +
    payments.failed_count +
    payments.expired_count +
    payments.cancelled_count +
    payments.reconciliation_required_count;

  const expChangePct = expenses.change_pct !== null ? toSafeNumber(expenses.change_pct) : null;

  return (
    <div className="flex flex-col gap-5">
      {/* Payments Row */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
        <Card interactive className="flex flex-col lg:col-span-6">
          <CardHeader>
            <CardTitle>Komposisi Metode Pembayaran</CardTitle>
            <CardDescription>
              Hanya menghitung pembayaran berstatus lunas &amp; terverifikasi. Klik untuk drill-down.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between gap-4">
            <div className="grid grid-cols-2 gap-2.5">
              <div className="rounded-2xl border border-success-border bg-success-soft/45 p-3">
                <p className="text-[11px] font-medium text-success">Kas Tunai Diterima</p>
                <p className="mt-0.5 text-base font-bold tabular-nums text-text-primary">
                  {formatCurrencyIDR(payments.cash_received)}
                </p>
              </div>
              <div className="rounded-2xl border border-primary-border bg-primary-soft/55 p-3">
                <p className="text-[11px] font-medium text-primary">Pembayaran Digital</p>
                <p className="mt-0.5 text-base font-bold tabular-nums text-text-primary">
                  {formatCurrencyIDR(payments.digital_received)}
                </p>
              </div>
            </div>
            <CompositionDonutChart
              segments={payments.by_method.map((m, idx) => ({
                id: m.payment_method,
                label: m.label,
                value: toSafeNumber(m.amount_received),
                displayValue: formatCurrencyIDR(m.amount_received),
                hint: `${formatNumber(m.transaction_count)} transaksi · ${m.channel_group === "cash" ? "Tunai" : "Digital"}`,
                color:
                  m.channel_group === "cash"
                    ? KULAKAN_CHART_COLORS.success
                    : BI_PALETTE[idx % BI_PALETTE.length],
              }))}
              centerLabel="Terverifikasi"
              centerValue={formatCompactIDR(payments.total_verified_received)}
              onSelect={(pm) => {
                const label =
                  payments.by_method.find((x) => x.payment_method === pm)?.label ?? pm;
                onDrilldown({
                  kind: "transactions",
                  title: `Metode Bayar: ${label}`,
                  paymentMethod: pm,
                  applyFilterPatch: { paymentMethod: pm },
                });
              }}
            />
          </CardContent>
        </Card>

        <Card interactive className="flex flex-col lg:col-span-6">
          <CardHeader>
            <div className="flex items-start justify-between gap-2">
              <div>
                <CardTitle>Pemisahan Status Pembayaran</CardTitle>
                <CardDescription>
                  Pembayaran belum terverifikasi dipisahkan agar pendapatan tetap akurat.
                </CardDescription>
              </div>
              {unverifiedTotalCount > 0 ? (
                <Badge tone="warning">
                  <ShieldAlert className="mr-1 inline h-3 w-3" />
                  {formatNumber(unverifiedTotalCount)} non-pendapatan
                </Badge>
              ) : (
                <Badge tone="success">100% Terverifikasi</Badge>
              )}
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between gap-2">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-[11px] uppercase tracking-wide text-text-muted">
                    <th className="py-2 pr-2">Status</th>
                    <th className="py-2 px-2 text-right">Jumlah</th>
                    <th className="py-2 px-2 text-right">Nominal</th>
                    <th className="py-2 pl-2 text-right">Pendapatan</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {payments.by_status.map((st) => (
                    <tr
                      key={st.status}
                      onClick={() =>
                        onDrilldown({
                          kind: "transactions",
                          title: `Status Pembayaran: ${st.label}`,
                          subtitle: st.included_in_revenue
                            ? "Transaksi ini termasuk dalam perhitungan KPI penjualan."
                            : "Transaksi ini DIKECUALIKAN dari KPI penjualan & laba.",
                          txStatus: st.status === "paid" ? "paid" : st.status,
                        })
                      }
                      className="transition-colors hover:bg-surface-subtle/60 cursor-pointer"
                    >
                      <td className="py-2.5 pr-2 font-semibold text-text-primary">{st.label}</td>
                      <td className="py-2.5 px-2 text-right tabular-nums text-text-secondary">
                        {formatNumber(st.count)}
                      </td>
                      <td className="py-2.5 px-2 text-right font-semibold tabular-nums text-text-primary">
                        {formatCurrencyIDR(st.amount)}
                      </td>
                      <td className="py-2.5 pl-2 text-right">
                        <StatusBadge
                          tone={st.included_in_revenue ? "success" : "neutral"}
                          label={st.included_in_revenue ? "Termasuk" : "Dikecualikan"}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-[11px] text-text-muted">
              Klik baris status untuk menginspeksi transaksi yang mendasarinya.
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Expense Scope Notice when item-level filters active */}
      {analytics.filters.expenses_scope === "store_level_unallocated" ? (
        <Alert
          tone="info"
          title="Cakupan Beban Operasional Tingkat Toko"
          message="Filter produk/kategori/pemasok sedang aktif. Pengeluaran operasional (listrik, sewa, kemasan, dll.) tetap ditampilkan pada tingkat toko untuk periode ini karena tidak dialokasikan per SKU."
        />
      ) : null}

      {/* Expenses Row */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
        <Card interactive className="flex flex-col lg:col-span-6">
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <CardTitle>Tren Pengeluaran Operasional</CardTitle>
                <CardDescription>
                  Total {formatCurrencyIDR(expenses.total_expenses)} ({formatNumber(expenses.expense_count)} catatan non-void).
                </CardDescription>
              </div>
              {expChangePct !== null ? (
                <Badge tone={expChangePct > 0 ? "warning" : expChangePct < 0 ? "success" : "neutral"}>
                  {expChangePct > 0 ? "+" : ""}
                  {expChangePct.toFixed(1).replace(".", ",")}% {expChangePct > 0 ? "beban naik" : "vs lalu"}
                </Badge>
              ) : null}
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between">
            <ExpenseTrendChart
              points={expenses.trend}
              compareEnabled={period.compare_enabled}
            />
          </CardContent>
        </Card>

        <Card interactive className="flex flex-col lg:col-span-6">
          <CardHeader>
            <CardTitle>Pengeluaran per Kategori &amp; Perbandingan</CardTitle>
            <CardDescription>
              Kenaikan pengeluaran ditandai sebagai peringatan beban, bukan pertumbuhan positif. Klik kategori untuk rincian.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between gap-3">
            {expenses.by_category.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-[11px] uppercase tracking-wide text-text-muted">
                      <th className="py-2 pr-2">Kategori</th>
                      <th className="py-2 px-2 text-right">Periode Ini</th>
                      <th className="py-2 px-2 text-right">Porsi</th>
                      {period.compare_enabled ? (
                        <th className="py-2 pl-2 text-right">vs Lalu</th>
                      ) : null}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-subtle">
                    {expenses.by_category.map((row) => {
                      const pct = row.change_pct !== null ? toSafeNumber(row.change_pct) : null;
                      return (
                        <tr
                          key={row.category}
                          onClick={() =>
                            onDrilldown({
                              kind: "expenses",
                              title: `Pengeluaran: ${row.label}`,
                              subtitle: `${formatNumber(row.expense_count)} catatan aktif pada ${period.label}.`,
                              expenseCategory: row.category as ExpenseCategory,
                              periodStart: period.period_start,
                              periodEnd: period.period_end,
                            })
                          }
                          className="transition-colors hover:bg-warning-soft/35 cursor-pointer"
                        >
                          <td className="py-2.5 pr-2">
                            <p className="font-semibold text-text-primary">{row.label}</p>
                            <p className="text-[10px] text-text-muted">
                              {formatNumber(row.expense_count)} catatan
                            </p>
                          </td>
                          <td className="py-2.5 px-2 text-right font-semibold tabular-nums text-text-primary">
                            {formatCurrencyIDR(row.amount)}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums text-text-secondary">
                            {formatPercentID(row.share_pct)}
                          </td>
                          {period.compare_enabled ? (
                            <td className="py-2.5 pl-2 text-right tabular-nums">
                              {pct !== null ? (
                                <span
                                  className={cn(
                                    "inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-[10px] font-semibold",
                                    pct > 0
                                      ? "bg-warning-soft text-warning"
                                      : pct < 0
                                        ? "bg-success-soft text-success"
                                        : "bg-surface-subtle text-text-muted",
                                  )}
                                >
                                  {pct > 0 ? <ArrowUpRight className="h-3 w-3" /> : null}
                                  {pct > 0 ? "+" : ""}
                                  {pct.toFixed(1).replace(".", ",")}%
                                </span>
                              ) : row.previous_amount !== null ? (
                                <span className="text-[10px] text-text-muted">Baru</span>
                              ) : (
                                <span className="text-[10px] text-text-muted">—</span>
                              )}
                            </td>
                          ) : null}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState
                className="flex-1"
                title="Belum ada pengeluaran tercatat"
                description="Semua kategori pengeluaran operasional masih kosong pada periode ini."
              />
            )}
          </CardContent>
        </Card>
      </div>

      {/* Full Profitability Bridge Reconciliation */}
      <Card interactive>
        <CardHeader>
          <CardTitle>Rekonsiliasi Profitabilitas Operasional (PRD §16.7)</CardTitle>
          <CardDescription>
            Gross Profit = (Net Sales Milik Toko − COGS) + Komisi Konsinyasi Toko &middot; Est. Net Profit = Gross Profit − Beban Operasional.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-7">
            <ProfitabilityWaterfallChart steps={profitability.waterfall} height={265} />
          </div>
          <div className="flex flex-col gap-2 rounded-2xl border border-border-subtle bg-surface-subtle/45 p-4 text-xs lg:col-span-5">
            {[
              ["Gross Sales Terverifikasi", profitability.gross_sales, false],
              ["Diskon Penjualan", `-${profitability.discount_total}`, false],
              ["Penyesuaian Retur", `-${profitability.returns_adjustment_total}`, false],
              ["Net Sales Total", profitability.net_sales, true],
              ["  • Milik Toko", profitability.store_owned_net_sales, false],
              ["  • Konsinyasi", profitability.consignment_net_sales, false],
              ["COGS Milik Toko (FEFO)", `-${profitability.store_owned_cogs}`, false],
              ["Hak Bagi Hasil Pemasok (Terpisah)", `-${profitability.supplier_entitlement_total}`, false],
              ["Komisi Konsinyasi Toko", profitability.store_consignment_commission, false],
              [
                `Gross Profit (${formatPercentID(profitability.gross_profit_margin_pct)})`,
                profitability.gross_profit,
                true,
              ],
              ["Total Beban Operasional", `-${profitability.total_operating_expenses}`, false],
              [
                `Estimasi Laba Bersih (${formatPercentID(profitability.estimated_net_profit_margin_pct)})`,
                profitability.estimated_net_profit,
                true,
              ],
            ].map(([lbl, val, bold], idx) => (
              <div
                key={idx}
                className={cn(
                  "flex items-center justify-between gap-2",
                  bold ? "border-t border-border pt-1.5 font-bold text-text-primary" : "text-text-secondary",
                )}
              >
                <span className="truncate">{String(lbl)}</span>
                <span className="shrink-0 tabular-nums">
                  {String(val).startsWith("-") && toSafeNumber(String(val).slice(1)) > 0
                    ? `−${formatCurrencyIDR(String(val).slice(1))}`
                    : formatCurrencyIDR(String(val).replace(/^-/, ""))}
                </span>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

/* ============================================================================
 * 4. Consignment Financial Analytics Panel
 * ========================================================================== */

export function ConsignmentAnalyticsView({
  analytics,
  onDrilldown,
}: {
  analytics: FinancialAnalyticsResponse;
  onDrilldown: (target: DrilldownTarget) => void;
}) {
  const { consignment } = analytics;

  const drillSupplier = (sup: SupplierAnalyticsRow) => {
    onDrilldown({
      kind: "transactions",
      title: `Pemasok: ${sup.supplier_name}`,
      subtitle: `${formatNumber(sup.units_sold)} unit konsinyasi terjual · Hak Pemasok ${formatCurrencyIDR(sup.supplier_entitlement)}.`,
      supplierId: sup.supplier_id,
      stockSource: "consignment",
      applyFilterPatch: { supplierId: sup.supplier_id, stockSource: "consignment" },
    });
  };

  return (
    <div className="flex flex-col gap-5">
      {/* 4 Consignment KPIs */}
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
        {[
          {
            label: "Total Penjualan Konsinyasi",
            val: formatCurrencyIDR(consignment.total_consignment_sales),
            sub: `Porsi ${formatPercentID(consignment.share_of_store_net_sales_pct)} dari Net Sales`,
            cls: "border-border bg-surface",
          },
          {
            label: "Total Hak Pemasok",
            val: formatCurrencyIDR(consignment.total_supplier_entitlement),
            sub: "Kewajiban bagi hasil per perjanjian",
            cls: "border-secondary-border bg-secondary-soft/45",
          },
          {
            label: "Total Komisi Toko",
            val: formatCurrencyIDR(consignment.total_store_commission),
            sub: "Diakui sebagai komponen Laba Kotor",
            cls: "border-primary-border bg-primary-soft/50",
          },
          {
            label: "Unit Terjual & Pemasok Aktif",
            val: `${formatNumber(consignment.total_consignment_units_sold)} unit`,
            sub: `${formatNumber(consignment.active_suppliers_with_sales)} pemasok dengan transaksi`,
            cls: "border-border bg-surface",
          },
        ].map((item) => (
          <div
            key={item.label}
            className={cn("kulakan-card-interactive rounded-3xl border p-4", item.cls)}
          >
            <p className="text-xs font-semibold text-text-secondary">{item.label}</p>
            <p className="mt-2 text-xl font-bold tabular-nums text-text-primary">{item.val}</p>
            <p className="mt-1 text-[11px] text-text-muted">{item.sub}</p>
          </div>
        ))}
      </div>

      {consignment.has_unresolved_terms ? (
        <Alert
          tone="warning"
          title="Perjanjian Bagi Hasil Perlu Ditinjau"
          message="Sebagian penjualan konsinyasi belum memiliki skema bagi hasil yang valid/lengkap. Sistem tidak pernah mengarang persentase default."
        />
      ) : null}

      {/* Trend + Contribution Donut (uniform 50/50) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-stretch">
        <Card interactive className="flex flex-col">
          <CardHeader>
            <CardTitle>Tren Penjualan Konsinyasi &amp; Bagi Hasil</CardTitle>
            <CardDescription>
              Komposisi harian/mingguan/bulanan antara hak pemasok dan komisi toko.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col">
            <ConsignmentTrendChart className="flex-1" points={consignment.trend} />
          </CardContent>
        </Card>

        <Card interactive className="flex flex-col">
          <CardHeader>
            <CardTitle>Kontribusi Penjualan per Pemasok</CardTitle>
            <CardDescription>Klik pemasok untuk melihat transaksi terkait.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-center">
            <CompositionDonutChart
              segments={consignment.suppliers.slice(0, 6).map((s, idx) => ({
                id: s.supplier_id,
                label: s.supplier_name,
                value: toSafeNumber(s.net_sales),
                displayValue: formatCompactIDR(s.net_sales),
                hint: `${formatNumber(s.units_sold)} unit`,
                color: BI_PALETTE[idx % BI_PALETTE.length],
              }))}
              centerLabel="Konsinyasi"
              centerValue={formatCompactIDR(consignment.total_consignment_sales)}
              emptyLabel="Belum ada penjualan konsinyasi pada periode ini."
              onSelect={(sid) => {
                const found = consignment.suppliers.find((s) => s.supplier_id === sid);
                if (found) drillSupplier(found);
              }}
            />
          </CardContent>
        </Card>
      </div>

      {/* Profit-Sharing Stacked Comparison */}
      <Card interactive>
        <CardHeader>
          <CardTitle>Perbandingan Skema Bagi Hasil per Pemasok</CardTitle>
          <CardDescription>
            Visualisasi proporsi Hak Pemasok dibanding Komisi Toko (berdasarkan perjanjian aktif).
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ConsignmentShareStackedChart
            suppliers={consignment.suppliers}
            onSelectSupplier={drillSupplier}
          />
        </CardContent>
      </Card>

      {/* Detailed Supplier Recap Table */}
      <Card>
        <CardHeader>
          <CardTitle>Tabel Rekapitulasi Pemasok Konsinyasi</CardTitle>
          <CardDescription>
            Klik baris pemasok untuk drill-down ke transaksi penjualan aktual.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {consignment.suppliers.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-[11px] uppercase tracking-wide text-text-muted">
                    <th className="py-2.5 pr-2">Pemasok</th>
                    <th className="py-2.5 px-2 text-right">Penjualan Bersih</th>
                    <th className="py-2.5 px-2 text-right">Unit</th>
                    <th className="py-2.5 px-2 text-right">% Bagi Hasil</th>
                    <th className="py-2.5 px-2 text-right">Hak Pemasok</th>
                    <th className="py-2.5 px-2 text-right">Komisi Toko</th>
                    <th className="py-2.5 pl-2 text-right">Rekonsiliasi</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {consignment.suppliers.map((sup) => {
                    const rm = RECON_META[sup.reconciliation_status];
                    return (
                      <tr
                        key={sup.supplier_id}
                        onClick={() => drillSupplier(sup)}
                        className="transition-colors hover:bg-primary-soft/40 cursor-pointer"
                      >
                        <td className="py-2.5 pr-2">
                          <p className="font-semibold text-text-primary">
                            #{sup.rank} {sup.supplier_name}
                          </p>
                          <p className="font-mono text-[10px] text-text-muted">
                            {sup.supplier_code ?? "-"}
                            {sup.latest_statement_number ? ` · ${sup.latest_statement_number}` : ""}
                          </p>
                        </td>
                        <td className="py-2.5 px-2 text-right font-semibold tabular-nums text-text-primary">
                          {formatCurrencyIDR(sup.net_sales)}
                          <p className="text-[10px] font-normal text-text-muted">
                            {formatPercentID(sup.contribution_pct)}
                          </p>
                        </td>
                        <td className="py-2.5 px-2 text-right tabular-nums text-text-secondary">
                          {formatNumber(sup.units_sold)}
                          {sup.units_returned > 0 ? (
                            <p className="text-[10px] text-warning">Retur {sup.units_returned}</p>
                          ) : null}
                        </td>
                        <td className="py-2.5 px-2 text-right tabular-nums text-text-secondary">
                          {sup.effective_supplier_share_pct && sup.effective_store_share_pct
                            ? `${sup.effective_supplier_share_pct}% / ${sup.effective_store_share_pct}%`
                            : sup.sharing_scheme ?? "—"}
                        </td>
                        <td className="py-2.5 px-2 text-right font-semibold tabular-nums text-text-primary">
                          {formatCurrencyIDR(sup.supplier_entitlement)}
                        </td>
                        <td className="py-2.5 px-2 text-right font-semibold tabular-nums text-primary">
                          {formatCurrencyIDR(sup.store_commission)}
                        </td>
                        <td className="py-2.5 pl-2 text-right">
                          <StatusBadge tone={rm.tone} label={rm.label} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              title="Belum ada aktivitas konsinyasi"
              description="Rekap pemasok akan terisi otomatis saat produk dari batch konsinyasi terjual."
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

/* ============================================================================
 * 5. Detailed Financial Transactions Table (Server-Paginated, Search, Sort)
 * ========================================================================== */

const TX_PAGE_SIZE = 20;

export function DetailedTransactionsView({
  filters,
  refreshToken,
}: {
  filters: FinancialFilterState;
  refreshToken: number;
}) {
  const [searchInput, setSearchInput] = React.useState("");
  const [debouncedSearch, setDebouncedSearch] = React.useState("");
  const [sortBy, setSortBy] = React.useState<DrilldownSortBy>("date");
  const [sortOrder, setSortOrder] = React.useState<SortOrder>("desc");
  const [statusOverride, setStatusOverride] = React.useState(filters.txStatus || "paid");
  const [offset, setOffset] = React.useState(0);
  const [expandedId, setExpandedId] = React.useState<string | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [data, setData] = React.useState<TransactionDrilldownListResponse | null>(null);
  const reqIdRef = React.useRef(0);

  React.useEffect(() => {
    setStatusOverride(filters.txStatus || "paid");
    setOffset(0);
  }, [filters]);

  React.useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setOffset(0);
    }, 200);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const fetchRows = React.useCallback(async () => {
    const seq = ++reqIdRef.current;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await financialService.listAnalyticsTransactions({
        mode: filters.mode,
        anchor_date: filters.mode === "custom" ? undefined : filters.anchorDate,
        period_start: filters.mode === "custom" ? filters.customStart : undefined,
        period_end: filters.mode === "custom" ? filters.customEnd : undefined,
        monthly_granularity: filters.monthlyGranularity,
        category: filters.category || undefined,
        product_id: filters.productId || undefined,
        payment_method: filters.paymentMethod || undefined,
        input_source: filters.inputSource || undefined,
        stock_source: filters.stockSource || undefined,
        supplier_id: filters.supplierId || undefined,
        tx_status: statusOverride,
        search: debouncedSearch || undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
        offset,
        limit: TX_PAGE_SIZE,
      });
      if (seq === reqIdRef.current) {
        setData(res);
      }
    } catch (err) {
      if (seq === reqIdRef.current) {
        setErrorMsg(
          err instanceof ApiClientError
            ? err.userMessage
            : "Gagal memuat daftar transaksi keuangan.",
        );
      }
    } finally {
      if (seq === reqIdRef.current) {
        setIsLoading(false);
      }
    }
  }, [filters, statusOverride, debouncedSearch, sortBy, sortOrder, offset]);

  React.useEffect(() => {
    void fetchRows();
  }, [fetchRows, refreshToken]);

  const toggleSort = (col: DrilldownSortBy) => {
    if (sortBy === col) {
      setSortOrder((o) => (o === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(col);
      setSortOrder("desc");
    }
    setOffset(0);
  };

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle>Tabel Transaksi Keuangan Rinci</CardTitle>
            <CardDescription>
              Terhubung langsung dengan periode &amp; filter global. Klik baris untuk memeriksa rincian item &amp; kepemilikan batch.
            </CardDescription>
          </div>
          {data ? (
            <div className="flex flex-wrap gap-2 text-xs tabular-nums">
              <Badge tone="info">{formatNumber(data.filtered_verified_count)} valid</Badge>
              <Badge tone="success">
                Net Valid: {formatCurrencyIDR(data.filtered_verified_net_sales)}
              </Badge>
            </div>
          ) : null}
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-12">
          <div className="sm:col-span-6">
            <Input
              placeholder="Cari nomor transaksi, produk, kategori, atau pemasok..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              leftAddon={<Search className="h-4 w-4" />}
            />
          </div>
          <div className="sm:col-span-3">
            <Select
              aria-label="Filter status transaksi"
              value={statusOverride}
              onChange={(e) => {
                setStatusOverride(e.target.value);
                setOffset(0);
              }}
              options={[
                { value: "paid", label: "Lunas (Terverifikasi)" },
                { value: "all", label: "Semua Status" },
                { value: "awaiting_payment", label: "Menunggu Bayar" },
                { value: "awaiting_confirmation", label: "Menunggu Konfirmasi" },
                { value: "failed", label: "Gagal" },
                { value: "expired", label: "Kedaluwarsa" },
                { value: "cancelled", label: "Dibatalkan" },
              ]}
            />
          </div>
          <div className="sm:col-span-3">
            <Select
              aria-label="Urutkan transaksi"
              value={`${sortBy}:${sortOrder}`}
              onChange={(e) => {
                const [col, ord] = e.target.value.split(":") as [DrilldownSortBy, SortOrder];
                setSortBy(col);
                setSortOrder(ord);
                setOffset(0);
              }}
              options={[
                { value: "date:desc", label: "Terbaru dulu" },
                { value: "date:asc", label: "Terlama dulu" },
                { value: "net_sales:desc", label: "Net Sales terbesar" },
                { value: "net_sales:asc", label: "Net Sales terkecil" },
                { value: "items:desc", label: "Unit terbanyak" },
              ]}
            />
          </div>
        </div>

        {isLoading && !data ? (
          <div className="py-8">
            <InlineLoader label="Memuat tabel transaksi aktual..." />
          </div>
        ) : errorMsg ? (
          <ErrorState
            title="Gagal memuat transaksi"
            description={errorMsg}
            onRetry={() => void fetchRows()}
          />
        ) : data && data.items.length > 0 ? (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-[11px] uppercase tracking-wide text-text-muted">
                    <th className="py-2.5 pr-2">
                      <button
                        type="button"
                        onClick={() => toggleSort("date")}
                        className="inline-flex items-center gap-1 hover:text-text-primary cursor-pointer"
                      >
                        Tanggal &amp; No. Transaksi
                        <ArrowDownUp className="h-3 w-3" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2 text-right">
                      <button
                        type="button"
                        onClick={() => toggleSort("items")}
                        className="inline-flex items-center gap-1 hover:text-text-primary cursor-pointer"
                      >
                        Item
                        <ArrowDownUp className="h-3 w-3" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2 text-right">
                      <button
                        type="button"
                        onClick={() => toggleSort("gross_sales")}
                        className="inline-flex items-center gap-1 hover:text-text-primary cursor-pointer"
                      >
                        Gross Sales
                        <ArrowDownUp className="h-3 w-3" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2 text-right">Diskon</th>
                    <th className="py-2.5 px-2 text-right">Retur</th>
                    <th className="py-2.5 px-2 text-right">
                      <button
                        type="button"
                        onClick={() => toggleSort("net_sales")}
                        className="inline-flex items-center gap-1 hover:text-text-primary cursor-pointer"
                      >
                        Net Sales
                        <ArrowDownUp className="h-3 w-3" />
                      </button>
                    </th>
                    <th className="py-2.5 px-2">Metode</th>
                    <th className="py-2.5 pl-2 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {data.items.map((row) => {
                    const isExp = expandedId === row.sale_id;
                    return (
                      <React.Fragment key={row.sale_id}>
                        <tr
                          onClick={() => setExpandedId(isExp ? null : row.sale_id)}
                          className="transition-colors hover:bg-surface-subtle/65 cursor-pointer"
                        >
                          <td className="py-2.5 pr-2">
                            <div className="flex items-start gap-1.5">
                              {isExp ? (
                                <ChevronDown className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                              ) : (
                                <ChevronRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-text-muted" />
                              )}
                              <div>
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="font-mono font-semibold text-text-primary">
                                    {row.transaction_number}
                                  </span>
                                  {row.input_source === "voice" ? (
                                    <Badge tone="info">
                                      <Mic className="mr-0.5 inline h-2.5 w-2.5" />
                                      Voice
                                    </Badge>
                                  ) : null}
                                </div>
                                <p className="text-[10px] text-text-muted">
                                  {formatDateTimeID(row.timestamp)}
                                </p>
                              </div>
                            </div>
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums text-text-secondary">
                            {formatNumber(row.total_units)} unit
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums text-text-secondary">
                            {formatCurrencyIDR(row.gross_sales)}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums text-text-muted">
                            {toSafeNumber(row.discount_amount) > 0
                              ? `−${formatCurrencyIDR(row.discount_amount)}`
                              : "—"}
                          </td>
                          <td className="py-2.5 px-2 text-right tabular-nums text-text-muted">
                            {toSafeNumber(row.return_adjustment) > 0
                              ? `−${formatCurrencyIDR(row.return_adjustment)}`
                              : "—"}
                          </td>
                          <td className="py-2.5 px-2 text-right font-bold tabular-nums text-text-primary">
                            {formatCurrencyIDR(row.net_sales)}
                          </td>
                          <td className="py-2.5 px-2 text-text-secondary">
                            {row.payment_method_label}
                          </td>
                          <td className="py-2.5 pl-2 text-right">
                            <StatusBadge
                              tone={row.included_in_revenue ? "success" : "warning"}
                              label={row.included_in_revenue ? "Valid" : row.transaction_status}
                            />
                          </td>
                        </tr>
                        {isExp ? (
                          <tr className="bg-surface-subtle/40">
                            <td colSpan={8} className="px-6 py-3">
                              <div className="flex flex-col gap-1.5">
                                {row.items.map((it, idx) => (
                                  <div
                                    key={`${row.sale_id}-${it.product_id}-${idx}`}
                                    className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border-subtle bg-surface px-3 py-1.5"
                                  >
                                    <div>
                                      <span className="font-semibold text-text-primary">
                                        {it.product_name}
                                      </span>{" "}
                                      <span className="text-text-muted">
                                        ({it.category}) · {formatNumber(it.quantity)} {it.unit} &times;{" "}
                                        {formatCurrencyIDR(it.unit_price)}
                                      </span>
                                    </div>
                                    <div className="flex items-center gap-2">
                                      {it.store_owned_units > 0 ? (
                                        <Badge tone="neutral">
                                          {it.store_owned_units} toko
                                        </Badge>
                                      ) : null}
                                      {it.consignment_units > 0 ? (
                                        <Badge tone="info">
                                          {it.consignment_units} konsinyasi
                                        </Badge>
                                      ) : null}
                                      <span className="font-semibold tabular-nums text-text-primary">
                                        {formatCurrencyIDR(it.net_amount)}
                                      </span>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            </td>
                          </tr>
                        ) : null}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle pt-3 text-xs">
              <span className="tabular-nums text-text-muted">
                Menampilkan {offset + 1}–{Math.min(offset + TX_PAGE_SIZE, data.total)} dari{" "}
                {formatNumber(data.total)} transaksi
              </span>
              <div className="flex items-center gap-2">
                {isLoading ? <InlineLoader label="Memuat..." /> : null}
                <Button
                  variant="outline"
                  size="sm"
                  disabled={offset === 0}
                  onClick={() => setOffset((o) => Math.max(0, o - TX_PAGE_SIZE))}
                >
                  Sebelumnya
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={offset + TX_PAGE_SIZE >= data.total}
                  onClick={() => setOffset((o) => o + TX_PAGE_SIZE)}
                >
                  Berikutnya
                </Button>
              </div>
            </div>
          </>
        ) : (
          <EmptyState
            title="Belum ada transaksi ditemukan"
            description="Sesuaikan filter periode, status transaksi, atau kata kunci pencarian."
          />
        )}
      </CardContent>
    </Card>
  );
}
