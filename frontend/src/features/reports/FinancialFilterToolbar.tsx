"use client";

import * as React from "react";
import { Calendar, Filter, GitCompareArrows, RotateCcw, SlidersHorizontal, X } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { Badge, Button, Card, Input, Select } from "@/components/ui";
import type {
  AnalyticsFilterOptions,
  AnalyticsPeriodMode,
  InputSourceFilter,
  MonthlyGranularityOption,
  PeriodWindowInfo,
  StockSourceFilter,
} from "@/types/financial";

export interface FinancialFilterState {
  mode: AnalyticsPeriodMode;
  anchorDate: string;
  customStart: string;
  customEnd: string;
  monthlyGranularity: MonthlyGranularityOption;
  compare: boolean;
  category: string;
  productId: string;
  paymentMethod: string;
  inputSource: "" | InputSourceFilter;
  stockSource: "" | StockSourceFilter;
  supplierId: string;
  txStatus: string;
}

export interface FinancialFilterToolbarProps {
  filters: FinancialFilterState;
  onChange: (patch: Partial<FinancialFilterState>) => void;
  onResetFilters: () => void;
  options?: AnalyticsFilterOptions | null;
  periodInfo?: PeriodWindowInfo | null;
  isLoading?: boolean;
}

const PERIOD_MODES: Array<{ value: AnalyticsPeriodMode; label: string }> = [
  { value: "daily", label: "Harian" },
  { value: "weekly", label: "Mingguan" },
  { value: "monthly", label: "Bulanan" },
  { value: "yearly", label: "Tahunan" },
  { value: "custom", label: "Kustom" },
];

const METHOD_LABELS: Record<string, string> = {
  cash: "Tunai",
  qris: "QRIS",
  bank_transfer: "Transfer Bank",
  e_wallet: "E-Wallet",
};

const INPUT_SOURCE_LABELS: Record<string, string> = {
  manual: "Manual POS",
  voice: "Voice AI",
  mixed: "Campuran",
};

const STOCK_SOURCE_LABELS: Record<string, string> = {
  store_owned: "Milik Toko",
  consignment: "Konsinyasi",
};

const TX_STATUS_LABELS: Record<string, string> = {
  paid: "Lunas (Terverifikasi)",
  all: "Semua Status",
  awaiting_payment: "Menunggu Pembayaran",
  awaiting_confirmation: "Menunggu Konfirmasi",
  failed: "Gagal",
  expired: "Kedaluwarsa",
  cancelled: "Dibatalkan",
};

function getYearOptions(anchorDate: string): Array<{ value: string; label: string }> {
  const baseYear = Number(anchorDate.slice(0, 4)) || new Date().getFullYear();
  const years: number[] = [];
  for (let y = baseYear + 1; y >= baseYear - 4; y -= 1) {
    years.push(y);
  }
  return years.map((y) => ({ value: String(y), label: `Tahun ${y}` }));
}

export function FinancialFilterToolbar({
  filters,
  onChange,
  onResetFilters,
  options,
  periodInfo,
  isLoading = false,
}: FinancialFilterToolbarProps) {
  const [filtersOpen, setFiltersOpen] = React.useState(false);

  const activeChips = React.useMemo(() => {
    const chips: Array<{ key: keyof FinancialFilterState; label: string }> = [];
    if (filters.category) chips.push({ key: "category", label: `Kategori: ${filters.category}` });
    if (filters.productId) {
      const pname =
        options?.products.find((p) => p.id === filters.productId)?.name ?? "Produk terpilih";
      chips.push({ key: "productId", label: `Produk: ${pname}` });
    }
    if (filters.paymentMethod) {
      chips.push({
        key: "paymentMethod",
        label: `Bayar: ${METHOD_LABELS[filters.paymentMethod] ?? filters.paymentMethod.toUpperCase()}`,
      });
    }
    if (filters.inputSource) {
      chips.push({
        key: "inputSource",
        label: `Input: ${INPUT_SOURCE_LABELS[filters.inputSource] ?? filters.inputSource}`,
      });
    }
    if (filters.stockSource) {
      chips.push({
        key: "stockSource",
        label: `Stok: ${STOCK_SOURCE_LABELS[filters.stockSource] ?? filters.stockSource}`,
      });
    }
    if (filters.supplierId) {
      const sname =
        options?.suppliers.find((s) => s.id === filters.supplierId)?.name ?? "Pemasok terpilih";
      chips.push({ key: "supplierId", label: `Pemasok: ${sname}` });
    }
    if (filters.txStatus && filters.txStatus !== "paid") {
      chips.push({
        key: "txStatus",
        label: `Status: ${TX_STATUS_LABELS[filters.txStatus] ?? filters.txStatus}`,
      });
    }
    return chips;
  }, [filters, options]);

  const monthValue = filters.anchorDate.slice(0, 7);
  const yearValue = filters.anchorDate.slice(0, 4);

  return (
    <Card padding="md" className="border-border">
      <div className="flex flex-col gap-3.5">
        {/* Top Row: Segmented Period Selector + Contextual Picker + Compare Toggle */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Segmented control */}
          <div
            role="group"
            aria-label="Pilih mode periode analisis"
            className="inline-flex flex-wrap items-center gap-1 rounded-full border border-border bg-surface-subtle p-1"
          >
            {PERIOD_MODES.map((m) => {
              const active = filters.mode === m.value;
              return (
                <button
                  key={m.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onChange({ mode: m.value })}
                  className={cn(
                    "min-h-8 rounded-full px-3.5 text-xs font-semibold transition-all cursor-pointer",
                    active
                      ? "bg-primary text-primary-foreground shadow-xs"
                      : "text-text-secondary hover:bg-surface hover:text-text-primary",
                  )}
                >
                  {m.label}
                </button>
              );
            })}
          </div>

          {/* Right controls: Comparison Toggle + Filter Drawer Toggle */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              role="switch"
              aria-checked={filters.compare}
              onClick={() => onChange({ compare: !filters.compare })}
              className={cn(
                "inline-flex min-h-9 items-center gap-2 rounded-full border px-3 text-xs font-medium transition-all cursor-pointer",
                filters.compare
                  ? "border-primary-border bg-primary-soft text-primary"
                  : "border-border bg-surface text-text-secondary hover:bg-surface-subtle",
              )}
            >
              <GitCompareArrows className="h-3.5 w-3.5" />
              <span>Bandingkan Periode Lalu</span>
            </button>

            <Button
              variant={filtersOpen || activeChips.length > 0 ? "secondary" : "outline"}
              size="sm"
              onClick={() => setFiltersOpen((v) => !v)}
              leftIcon={<SlidersHorizontal className="h-3.5 w-3.5" />}
            >
              Filter Global{activeChips.length > 0 ? ` (${activeChips.length})` : ""}
            </Button>
          </div>
        </div>

        {/* Second Row: Contextual Date/Month/Year/Custom Picker + Active Period Badge */}
        <div className="flex flex-wrap items-end justify-between gap-3 border-t border-border-subtle pt-3">
          <div className="flex flex-wrap items-end gap-2.5">
            {filters.mode === "daily" ? (
              <div className="w-44">
                <Input
                  label="Tanggal Analisis"
                  type="date"
                  value={filters.anchorDate}
                  onChange={(e) => {
                    if (e.target.value) onChange({ anchorDate: e.target.value });
                  }}
                />
              </div>
            ) : null}

            {filters.mode === "weekly" ? (
              <div className="w-48">
                <Input
                  label="Pilih Tanggal dalam Minggu"
                  type="date"
                  value={filters.anchorDate}
                  onChange={(e) => {
                    if (e.target.value) onChange({ anchorDate: e.target.value });
                  }}
                />
              </div>
            ) : null}

            {filters.mode === "monthly" ? (
              <>
                <div className="w-44">
                  <Input
                    label="Bulan & Tahun"
                    type="month"
                    value={monthValue}
                    onChange={(e) => {
                      if (e.target.value) onChange({ anchorDate: `${e.target.value}-01` });
                    }}
                  />
                </div>
                <div className="flex flex-col gap-1">
                  <span className="text-[11px] font-medium text-text-muted">Granularitas</span>
                  <div className="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
                    {(
                      [
                        ["day", "Per Tanggal"],
                        ["week", "Per Minggu"],
                      ] as const
                    ).map(([gVal, gLabel]) => (
                      <button
                        key={gVal}
                        type="button"
                        aria-pressed={filters.monthlyGranularity === gVal}
                        onClick={() => onChange({ monthlyGranularity: gVal })}
                        className={cn(
                          "rounded-full px-3 py-1.5 text-xs font-medium transition-all cursor-pointer",
                          filters.monthlyGranularity === gVal
                            ? "bg-surface text-text-primary shadow-xs"
                            : "text-text-muted hover:text-text-primary",
                        )}
                      >
                        {gLabel}
                      </button>
                    ))}
                  </div>
                </div>
              </>
            ) : null}

            {filters.mode === "yearly" ? (
              <div className="w-40">
                <Select
                  label="Tahun Analisis"
                  value={yearValue}
                  onChange={(e) => onChange({ anchorDate: `${e.target.value}-01-01` })}
                  options={getYearOptions(filters.anchorDate)}
                />
              </div>
            ) : null}

            {filters.mode === "custom" ? (
              <>
                <div className="w-42">
                  <Input
                    label="Mulai"
                    type="date"
                    value={filters.customStart}
                    onChange={(e) => {
                      if (e.target.value) onChange({ customStart: e.target.value });
                    }}
                  />
                </div>
                <div className="w-42">
                  <Input
                    label="Selesai"
                    type="date"
                    value={filters.customEnd}
                    onChange={(e) => {
                      if (e.target.value) onChange({ customEnd: e.target.value });
                    }}
                  />
                </div>
              </>
            ) : null}
          </div>

          {/* Resolved period window summary */}
          <div className="flex flex-wrap items-center gap-2 text-xs text-text-secondary">
            <Badge tone={isLoading ? "neutral" : "info"}>
              <Calendar className="mr-1 inline h-3 w-3" />
              {periodInfo ? periodInfo.label : "Memuat periode..."}
            </Badge>
            {filters.compare && periodInfo?.previous_label ? (
              <span className="text-[11px] text-text-muted">
                vs <strong className="text-text-secondary">{periodInfo.previous_label}</strong>
              </span>
            ) : null}
          </div>
        </div>

        {/* Collapsible Global BI Filter Panel */}
        {filtersOpen ? (
          <div className="rounded-2xl border border-border-subtle bg-surface-subtle/50 p-3.5">
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-text-primary">
                <Filter className="h-3.5 w-3.5 text-primary" />
                Saring Seluruh KPI &amp; Grafik (Data Aktual Backend)
              </span>
              {activeChips.length > 0 ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={onResetFilters}
                  leftIcon={<RotateCcw className="h-3.5 w-3.5" />}
                >
                  Reset Filter
                </Button>
              ) : null}
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Select
                label="Kategori Produk"
                value={filters.category}
                onChange={(e) => onChange({ category: e.target.value })}
                options={[
                  { value: "", label: "Semua Kategori" },
                  ...(options?.categories ?? []).map((cat) => ({ value: cat, label: cat })),
                ]}
              />
              <Select
                label="Produk Spesifik"
                value={filters.productId}
                onChange={(e) => onChange({ productId: e.target.value })}
                options={[
                  { value: "", label: "Semua Produk" },
                  ...(options?.products ?? []).map((p) => ({
                    value: p.id,
                    label: `${p.name} (${p.category})`,
                  })),
                ]}
              />
              <Select
                label="Metode Pembayaran"
                value={filters.paymentMethod}
                onChange={(e) => onChange({ paymentMethod: e.target.value })}
                options={[
                  { value: "", label: "Semua Metode" },
                  ...(options?.payment_methods ?? ["cash", "qris"]).map((pm) => ({
                    value: pm,
                    label: METHOD_LABELS[pm] ?? pm.toUpperCase(),
                  })),
                ]}
              />
              <Select
                label="Jenis Input POS"
                value={filters.inputSource}
                onChange={(e) =>
                  onChange({ inputSource: e.target.value as "" | InputSourceFilter })
                }
                options={[
                  { value: "", label: "Semua Input" },
                  { value: "manual", label: "Manual POS" },
                  { value: "voice", label: "Voice AI" },
                  { value: "mixed", label: "Campuran" },
                ]}
              />
              <Select
                label="Sumber Stok"
                value={filters.stockSource}
                onChange={(e) =>
                  onChange({ stockSource: e.target.value as "" | StockSourceFilter })
                }
                options={[
                  { value: "", label: "Semua (Toko & Konsinyasi)" },
                  { value: "store_owned", label: "Milik Toko" },
                  { value: "consignment", label: "Konsinyasi Pemasok" },
                ]}
              />
              <Select
                label="Pemasok Konsinyasi"
                value={filters.supplierId}
                onChange={(e) => onChange({ supplierId: e.target.value })}
                options={[
                  { value: "", label: "Semua Pemasok" },
                  ...(options?.suppliers ?? []).map((s) => ({
                    value: s.id,
                    label: s.supplier_code ? `${s.name} (${s.supplier_code})` : s.name,
                  })),
                ]}
              />
              <Select
                label="Status Tabel Transaksi"
                value={filters.txStatus}
                onChange={(e) => onChange({ txStatus: e.target.value })}
                options={Object.entries(TX_STATUS_LABELS).map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
              <div className="flex items-end">
                <Button
                  variant="outline"
                  size="sm"
                  className="w-full"
                  disabled={activeChips.length === 0}
                  onClick={onResetFilters}
                  leftIcon={<RotateCcw className="h-3.5 w-3.5" />}
                >
                  Bersihkan Filter
                </Button>
              </div>
            </div>
          </div>
        ) : null}

        {/* Active Filter Chips */}
        {activeChips.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium text-text-muted">Filter aktif:</span>
            {activeChips.map((chip) => (
              <button
                key={chip.key}
                type="button"
                onClick={() =>
                  onChange({ [chip.key]: chip.key === "txStatus" ? "paid" : "" })
                }
                className="inline-flex items-center gap-1 rounded-full border border-primary-border bg-primary-soft px-2.5 py-0.5 text-[11px] font-medium text-primary transition-colors hover:bg-surface cursor-pointer"
              >
                <span>{chip.label}</span>
                <X className="h-3 w-3" />
              </button>
            ))}
            <button
              type="button"
              onClick={onResetFilters}
              className="ml-1 text-[11px] font-semibold text-text-secondary underline-offset-2 hover:text-primary hover:underline cursor-pointer"
            >
              Reset semua
            </button>
          </div>
        ) : null}
      </div>
    </Card>
  );
}
