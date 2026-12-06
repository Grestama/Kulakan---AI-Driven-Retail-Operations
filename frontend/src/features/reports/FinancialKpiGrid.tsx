"use client";

import * as React from "react";
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Calculator,
  Coins,
  Info,
  Minus,
  Package,
  ReceiptText,
  ShoppingBag,
  TrendingUp,
  Wallet,
} from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { formatCurrencyIDR, formatNumber } from "@/lib/utils/format";
import { Badge } from "@/components/ui";
import {
  formatCompactIDR,
  formatPercentID,
  toSafeNumber,
} from "@/features/reports/FinancialCharts";
import type { FinancialAnalyticsResponse, KpiDeltaItem } from "@/types/financial";

export interface FinancialKpiGridProps {
  analytics: FinancialAnalyticsResponse | null;
  isLoading: boolean;
  onSelectKpi?: (kpi: KpiDeltaItem) => void;
}

const KPI_ICON_MAP: Record<string, React.ComponentType<{ className?: string }>> = {
  gross_sales: Coins,
  net_sales: TrendingUp,
  total_transactions: ShoppingBag,
  aov: Calculator,
  cogs: Package,
  gross_profit: Wallet,
  estimated_net_profit: TrendingUp,
  operating_expenses: ReceiptText,
};

function deltaBadgeStyle(kpi: KpiDeltaItem): string {
  if (kpi.direction === "unavailable" || kpi.change_pct === null) {
    return "border-border-subtle bg-surface-subtle text-text-muted";
  }
  if (kpi.direction === "flat" || kpi.sentiment === "neutral") {
    return "border-border-subtle bg-surface-subtle text-text-secondary";
  }
  if (kpi.sentiment === "positive") {
    return "border-success-border bg-success-soft text-success";
  }
  // Honest polarity: rising COGS / Operating Expenses or falling sales -> warning/danger, NEVER green!
  if (!kpi.is_higher_better && kpi.direction === "up") {
    return "border-warning-border bg-warning-soft text-warning";
  }
  return "border-danger-border bg-danger-soft text-danger";
}

function formatDeltaLabel(kpi: KpiDeltaItem): string {
  if (kpi.direction === "unavailable") return "Perbandingan N/A";
  if (kpi.change_pct === null) {
    if (kpi.change_amount !== null && toSafeNumber(kpi.change_amount) !== 0) {
      const sign = toSafeNumber(kpi.change_amount) > 0 ? "+" : "";
      return kpi.unit === "count"
        ? `${sign}${formatNumber(toSafeNumber(kpi.change_amount))}`
        : `${sign}${formatCompactIDR(kpi.change_amount)}`;
    }
    return "Baru periode ini";
  }
  const pct = toSafeNumber(kpi.change_pct);
  const sign = pct > 0 ? "+" : "";
  const formatted = `${sign}${pct.toFixed(1).replace(".", ",")}%`;
  if (!kpi.is_higher_better && pct > 0) {
    return `${formatted} beban`;
  }
  return formatted;
}

function cardAccentClasses(kpi: KpiDeltaItem): string {
  if (kpi.key === "net_sales") {
    return "border-primary-border bg-primary-soft/55";
  }
  if (kpi.key === "estimated_net_profit") {
    const val = toSafeNumber(kpi.value);
    return val < 0
      ? "border-danger-border bg-danger-soft/55"
      : "border-success-border bg-success-soft/55";
  }
  if (kpi.key === "operating_expenses") {
    return "border-warning-border/80 bg-warning-soft/35";
  }
  return "border-border bg-surface";
}

export function FinancialKpiGrid({
  analytics,
  isLoading,
  onSelectKpi,
}: FinancialKpiGridProps) {
  const [openInfoKey, setOpenInfoKey] = React.useState<string | null>(null);

  if (isLoading && !analytics) {
    return (
      <div
        className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4"
        aria-label="Memuat ringkasan KPI keuangan"
      >
        {Array.from({ length: 8 }).map((_, i) => (
          <div
            key={i}
            className="flex min-h-[144px] flex-col justify-between rounded-3xl border border-border bg-surface p-4"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="h-3.5 w-32 animate-pulse rounded-full bg-surface-subtle" />
              <div className="h-7 w-7 animate-pulse rounded-full bg-surface-subtle" />
            </div>
            <div className="my-2 h-7 w-36 animate-pulse rounded-xl bg-surface-subtle" />
            <div className="flex items-center justify-between gap-2">
              <div className="h-5 w-20 animate-pulse rounded-full bg-surface-subtle" />
              <div className="h-3.5 w-24 animate-pulse rounded-full bg-surface-subtle" />
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (!analytics || analytics.kpis.length === 0) {
    return null;
  }

  const cogsIncomplete =
    analytics.profitability.cogs_completeness_status === "incomplete_missing_unit_cost";

  return (
    <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
      {analytics.kpis.map((kpi) => {
        const Icon = KPI_ICON_MAP[kpi.key] ?? Coins;
        const isCurrency = kpi.unit === "currency";
        const isNull = kpi.value === null;
        const primaryValue = isNull
          ? "—"
          : isCurrency
            ? formatCompactIDR(kpi.value)
            : formatNumber(toSafeNumber(kpi.value));
        const exactTooltip = isNull
          ? "Belum ada transaksi valid untuk dihitung"
          : isCurrency
            ? formatCurrencyIDR(kpi.value as string)
            : `${formatNumber(toSafeNumber(kpi.value))} transaksi valid`;

        const showMarginPill =
          (kpi.key === "gross_profit" && analytics.gross_profit_margin_pct !== null) ||
          (kpi.key === "estimated_net_profit" &&
            analytics.estimated_net_profit_margin_pct !== null);
        const marginText =
          kpi.key === "gross_profit"
            ? `Margin ${formatPercentID(analytics.gross_profit_margin_pct)}`
            : `Margin ${formatPercentID(analytics.estimated_net_profit_margin_pct)}`;

        const infoVisible = openInfoKey === kpi.key;
        const DeltaIcon =
          kpi.direction === "up"
            ? ArrowUpRight
            : kpi.direction === "down"
              ? ArrowDownRight
              : Minus;

        return (
          <div
            key={kpi.key}
            className={cn(
              "kulakan-card-interactive group relative flex min-h-[146px] flex-col justify-between rounded-3xl border p-4 transition-all",
              cardAccentClasses(kpi),
              onSelectKpi ? "cursor-pointer" : "",
            )}
            onClick={() => onSelectKpi?.(kpi)}
            role={onSelectKpi ? "button" : undefined}
            tabIndex={onSelectKpi ? 0 : undefined}
            onKeyDown={
              onSelectKpi
                ? (e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onSelectKpi(kpi);
                    }
                  }
                : undefined
            }
            title={`${kpi.label}: ${exactTooltip}`}
          >
            {/* Header */}
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0 flex items-center gap-1.5">
                <p className="truncate text-xs font-semibold text-text-secondary">{kpi.label}</p>
                <button
                  type="button"
                  aria-label={`Definisi ${kpi.label}`}
                  aria-expanded={infoVisible}
                  onClick={(e) => {
                    e.stopPropagation();
                    setOpenInfoKey((cur) => (cur === kpi.key ? null : kpi.key));
                  }}
                  onMouseEnter={() => setOpenInfoKey(kpi.key)}
                  onMouseLeave={() =>
                    setOpenInfoKey((cur) => (cur === kpi.key ? null : cur))
                  }
                  className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-text-muted transition-colors hover:bg-surface-hover hover:text-text-primary cursor-pointer"
                >
                  <Info className="h-3.5 w-3.5" />
                </button>
              </div>
              <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-2xl border border-border-subtle bg-surface/90 text-primary">
                <Icon className="h-4 w-4" aria-hidden="true" />
              </span>
            </div>

            {/* Info Definition Popover */}
            {infoVisible ? (
              <div
                role="tooltip"
                onClick={(e) => e.stopPropagation()}
                className="absolute left-3 right-3 top-12 z-20 rounded-2xl border border-border-strong bg-surface p-2.5 text-[11px] leading-relaxed text-text-secondary shadow-md"
              >
                <p className="font-semibold text-text-primary">{kpi.label}</p>
                <p className="mt-0.5">{kpi.definition}</p>
                {kpi.previous_value !== null ? (
                  <p className="mt-1 tabular-nums text-text-muted">
                    Periode lalu:{" "}
                    <strong className="text-text-primary">
                      {isCurrency
                        ? formatCurrencyIDR(kpi.previous_value)
                        : formatNumber(toSafeNumber(kpi.previous_value))}
                    </strong>
                  </p>
                ) : null}
              </div>
            ) : null}

            {/* Primary Value & Full IDR exact line */}
            <div className="my-2.5">
              <p
                className={cn(
                  "text-2xl font-bold tracking-tight tabular-nums leading-none",
                  kpi.key === "estimated_net_profit" && toSafeNumber(kpi.value) < 0
                    ? "text-danger"
                    : kpi.key === "net_sales"
                      ? "text-primary"
                      : "text-text-primary",
                )}
              >
                {primaryValue}
              </p>
              <p className="mt-1 truncate text-[11px] tabular-nums text-text-muted">
                {exactTooltip}
              </p>
            </div>

            {/* Footer: Honest delta badge + Margin / Completeness / Drill indicator */}
            <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1">
              <div className="flex flex-wrap items-center gap-1.5">
                {analytics.period.compare_enabled ? (
                  <span
                    data-sentiment={kpi.sentiment}
                    className={cn(
                      "inline-flex items-center gap-0.5 rounded-full border px-2 py-0.5 text-[11px] font-semibold tabular-nums",
                      deltaBadgeStyle(kpi),
                    )}
                  >
                    {kpi.direction !== "unavailable" ? (
                      <DeltaIcon className="h-3 w-3 shrink-0" aria-hidden="true" />
                    ) : null}
                    {formatDeltaLabel(kpi)}
                  </span>
                ) : null}
                {showMarginPill ? <Badge tone="neutral">{marginText}</Badge> : null}
                {kpi.key === "cogs" && cogsIncomplete ? (
                  <Badge tone="warning">COGS Parsial</Badge>
                ) : null}
                {kpi.key === "total_transactions" &&
                analytics.excluded_unverified_transaction_count > 0 ? (
                  <Badge tone="neutral">
                    {formatNumber(analytics.excluded_unverified_transaction_count)} dikecualikan
                  </Badge>
                ) : null}
              </div>
              {onSelectKpi ? (
                <span className="inline-flex items-center gap-0.5 text-[11px] font-medium text-text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-primary">
                  Rinci
                  <ArrowRight className="h-3 w-3" />
                </span>
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}
