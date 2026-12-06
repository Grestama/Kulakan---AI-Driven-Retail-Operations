"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";
import { formatCurrencyIDR, formatNumber } from "@/lib/utils/format";
import { KULAKAN_CHART_COLORS } from "@/styles/tokens";
import type {
  ConsignmentTrendPoint,
  ExpenseTrendPoint,
  SalesTrendPoint,
  SupplierAnalyticsRow,
  WaterfallStep,
} from "@/types/financial";

/**
 * Multi-series color palette derived strictly from Kulakan semantic CSS tokens
 * so every SVG chart automatically adapts between Light Mode and Dark Mode.
 */
export const BI_PALETTE = [
  KULAKAN_CHART_COLORS.primary,
  KULAKAN_CHART_COLORS.secondary,
  KULAKAN_CHART_COLORS.success,
  KULAKAN_CHART_COLORS.primaryLight,
  KULAKAN_CHART_COLORS.warning,
  KULAKAN_CHART_COLORS.info,
  KULAKAN_CHART_COLORS.danger,
] as const;

export function toSafeNumber(value: string | number | null | undefined): number {
  if (value === null || value === undefined || value === "") return 0;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function trimTrailingDecimalZeros(raw: string): string {
  return raw.includes(".") ? raw.replace(/(\.\d*?[1-9])0+|\.0+$/, "$1") : raw;
}

/**
 * Compact Indonesian Rupiah label for KPI headlines & SVG axis ticks.
 * Always pair with full `formatCurrencyIDR(...)` inside tooltips/titles.
 */
export function formatCompactIDR(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = toSafeNumber(value);
  const abs = Math.abs(num);
  const sign = num < 0 ? "-" : "";
  if (abs >= 1_000_000_000) {
    const v = trimTrailingDecimalZeros(
      (abs / 1_000_000_000).toFixed(abs >= 10_000_000_000 ? 1 : 2),
    );
    return `${sign}Rp ${v.replace(".", ",")} M`;
  }
  if (abs >= 1_000_000) {
    const v = trimTrailingDecimalZeros(
      (abs / 1_000_000).toFixed(abs >= 100_000_000 ? 0 : abs >= 10_000_000 ? 1 : 2),
    );
    return `${sign}Rp ${v.replace(".", ",")} jt`;
  }
  if (abs >= 1_000) {
    const v = trimTrailingDecimalZeros((abs / 1_000).toFixed(abs >= 100_000 ? 0 : 1));
    return `${sign}Rp ${v.replace(".", ",")} rb`;
  }
  return `${sign}Rp ${Math.round(abs).toLocaleString("id-ID")}`;
}

export function formatPercentID(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(num)) return "—";
  return `${num.toFixed(1).replace(".", ",")}%`;
}

function niceAxisMax(rawMax: number): number {
  if (rawMax <= 0) return 100_000;
  const exp = Math.floor(Math.log10(rawMax));
  const base = 10 ** exp;
  const frac = rawMax / base;
  if (frac <= 1.2) return 1.2 * base;
  if (frac <= 1.5) return 1.5 * base;
  if (frac <= 2) return 2 * base;
  if (frac <= 2.5) return 2.5 * base;
  if (frac <= 3) return 3 * base;
  if (frac <= 4) return 4 * base;
  if (frac <= 5) return 5 * base;
  if (frac <= 6) return 6 * base;
  if (frac <= 8) return 8 * base;
  return 10 * base;
}

function computeTickIndices(count: number, maxTicks: number): Set<number> {
  const result = new Set<number>();
  if (count <= 0) return result;
  if (count <= maxTicks) {
    for (let i = 0; i < count; i += 1) result.add(i);
    return result;
  }
  const step = Math.ceil((count - 1) / (maxTicks - 1));
  for (let i = 0; i < count; i += step) result.add(i);
  result.add(count - 1);
  return result;
}

/* ============================================================================
 * 1. SalesTrendLineChart — Multi-Series Interactive Line/Area Trend Chart
 * ========================================================================== */

export interface SalesTrendLineChartProps {
  points: SalesTrendPoint[];
  compareEnabled: boolean;
  onSelectBucket?: (bucketKey: string, fullLabel: string) => void;
  height?: number;
  className?: string;
}

export function SalesTrendLineChart({
  points,
  compareEnabled,
  onSelectBucket,
  height = 280,
  className,
}: SalesTrendLineChartProps) {
  const gradientId = React.useId().replace(/:/g, "");
  const [showGross, setShowGross] = React.useState(true);
  const [showNet, setShowNet] = React.useState(true);
  const [showTx, setShowTx] = React.useState(true);
  const [showPrev, setShowPrev] = React.useState(true);
  const [hoverIdx, setHoverIdx] = React.useState<number | null>(null);

  const hasComparison = compareEnabled && points.some((p) => p.prev_net_sales !== null);
  const hasAnySales = points.some(
    (p) =>
      toSafeNumber(p.gross_sales) > 0 ||
      toSafeNumber(p.net_sales) > 0 ||
      toSafeNumber(p.prev_net_sales) > 0 ||
      p.transaction_count > 0,
  );

  const width = 760;
  const padL = 70;
  const padR = 24;
  const padT = 18;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const rawMaxMoney = points.reduce((mx, p) => {
    let local = mx;
    if (showGross) local = Math.max(local, toSafeNumber(p.gross_sales));
    if (showNet) local = Math.max(local, toSafeNumber(p.net_sales));
    if (hasComparison && showPrev) local = Math.max(local, toSafeNumber(p.prev_net_sales));
    return local;
  }, 0);
  const rawMinMoney = points.reduce(
    (mn, p) => (showNet ? Math.min(mn, toSafeNumber(p.net_sales)) : mn),
    0,
  );
  const yMax = niceAxisMax(rawMaxMoney);
  const yMin = rawMinMoney < 0 ? -niceAxisMax(Math.abs(rawMinMoney)) : 0;
  const ySpan = Math.max(1, yMax - yMin);
  const maxTx = Math.max(1, ...points.map((p) => p.transaction_count));

  const xFor = (i: number) =>
    points.length <= 1 ? padL + plotW / 2 : padL + (i / (points.length - 1)) * plotW;
  const yFor = (val: number) => padT + ((yMax - val) / ySpan) * plotH;
  const zeroY = yFor(0);

  const buildPath = (vals: number[]) =>
    vals
      .map((v, i) => `${i === 0 ? "M" : "L"}${xFor(i).toFixed(1)},${yFor(v).toFixed(1)}`)
      .join(" ");

  const netVals = points.map((p) => toSafeNumber(p.net_sales));
  const grossVals = points.map((p) => toSafeNumber(p.gross_sales));
  const prevVals = points.map((p) => toSafeNumber(p.prev_net_sales));

  const netPath = buildPath(netVals);
  const grossPath = buildPath(grossVals);
  const prevPath = buildPath(prevVals);

  const netAreaPath =
    points.length > 0
      ? `${netPath} L${xFor(points.length - 1).toFixed(1)},${zeroY.toFixed(1)} L${xFor(0).toFixed(1)},${zeroY.toFixed(1)} Z`
      : "";

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => yMin + ySpan * t);
  const xTickSet = computeTickIndices(points.length, 8);
  const barW = Math.max(4, Math.min(18, plotW / Math.max(points.length * 1.8, 1)));
  const activePoint = hoverIdx !== null ? points[hoverIdx] ?? null : null;

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      {/* Interactive clickable legend pills */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Seri grafik tren penjualan">
          <button
            type="button"
            onClick={() => setShowNet((v) => !v)}
            aria-pressed={showNet}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-all cursor-pointer",
              showNet
                ? "border-primary-border bg-primary-soft text-text-primary"
                : "border-border bg-surface text-text-muted opacity-60",
            )}
          >
            <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: KULAKAN_CHART_COLORS.primary }} />
            Net Sales
          </button>
          <button
            type="button"
            onClick={() => setShowGross((v) => !v)}
            aria-pressed={showGross}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-all cursor-pointer",
              showGross
                ? "border-secondary-border bg-secondary-soft text-text-primary"
                : "border-border bg-surface text-text-muted opacity-60",
            )}
          >
            <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: KULAKAN_CHART_COLORS.secondary }} />
            Gross Sales
          </button>
          <button
            type="button"
            onClick={() => setShowTx((v) => !v)}
            aria-pressed={showTx}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-all cursor-pointer",
              showTx
                ? "border-border-strong bg-surface-subtle text-text-primary"
                : "border-border bg-surface text-text-muted opacity-60",
            )}
          >
            <span className="h-2.5 w-2.5 rounded-xs bg-primary-light/55" />
            Vol. Transaksi
          </button>
          {hasComparison ? (
            <button
              type="button"
              onClick={() => setShowPrev((v) => !v)}
              aria-pressed={showPrev}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-all cursor-pointer",
                showPrev
                  ? "border-border-strong bg-surface-subtle text-text-primary"
                  : "border-border bg-surface text-text-muted opacity-60",
              )}
            >
              <span className="inline-block w-3.5 border-t-2 border-dashed border-text-muted" />
              Periode Lalu
            </button>
          ) : null}
        </div>
        {onSelectBucket && hasAnySales ? (
          <span className="text-[11px] text-text-muted">Klik titik grafik untuk drill-down transaksi</span>
        ) : null}
      </div>

      {points.length === 0 || !hasAnySales ? (
        <div className="flex min-h-[210px] flex-1 flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-surface-subtle/50 px-4 py-8 text-center">
          <p className="text-sm font-semibold text-text-primary">Belum ada penjualan terverifikasi</p>
          <p className="mt-1 max-w-md text-xs text-text-muted">
            Grafik tren akan terisi otomatis saat ada transaksi berstatus lunas pada periode dan filter yang dipilih.
          </p>
        </div>
      ) : (
        <div className="relative w-full">
          <svg
            viewBox={`0 0 ${width} ${height}`}
            className="h-auto w-full select-none overflow-visible"
            role="img"
            aria-label="Grafik tren penjualan multi-seri"
            onMouseLeave={() => setHoverIdx(null)}
          >
            <defs>
              <linearGradient id={`netGrad-${gradientId}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--color-primary)" stopOpacity="0.24" />
                <stop offset="100%" stopColor="var(--color-primary)" stopOpacity="0.02" />
              </linearGradient>
            </defs>

            {/* Horizontal gridlines & compact IDR ticks */}
            {yTicks.map((tick, idx) => {
              const y = yFor(tick);
              const isZero = Math.abs(tick) < 0.01;
              return (
                <g key={idx}>
                  <line
                    x1={padL}
                    x2={width - padR}
                    y1={y}
                    y2={y}
                    stroke={isZero ? "var(--color-border)" : "var(--color-border-subtle)"}
                    strokeDasharray={isZero ? undefined : "3 4"}
                    strokeWidth={isZero ? 1.2 : 0.9}
                    opacity={0.7}
                  />
                  <text
                    x={padL - 8}
                    y={y + 3.5}
                    textAnchor="end"
                    fontSize="10"
                    fill="var(--color-text-muted)"
                    className="tabular-nums"
                  >
                    {formatCompactIDR(tick)}
                  </text>
                </g>
              );
            })}

            {/* Subtle background transaction-count bars (normalized to bottom 45% height) */}
            {showTx
              ? points.map((p, i) => {
                  if (p.transaction_count <= 0) return null;
                  const bh = (p.transaction_count / maxTx) * (plotH * 0.42);
                  const isHov = hoverIdx === i;
                  return (
                    <rect
                      key={`tx-${p.bucket_key}`}
                      x={xFor(i) - barW / 2}
                      y={zeroY - bh}
                      width={barW}
                      height={bh}
                      rx={3}
                      fill="var(--color-primary-light)"
                      opacity={isHov ? 0.34 : 0.16}
                      className="transition-opacity duration-150"
                    />
                  );
                })
              : null}

            {/* Previous period dashed reference line */}
            {hasComparison && showPrev && points.length > 1 ? (
              <path
                d={prevPath}
                fill="none"
                stroke="var(--color-text-muted)"
                strokeWidth="1.8"
                strokeDasharray="5 4"
                opacity={0.78}
              />
            ) : null}

            {/* Net Sales soft area + line */}
            {showNet && points.length > 1 ? (
              <path d={netAreaPath} fill={`url(#netGrad-${gradientId})`} />
            ) : null}

            {/* Gross Sales line */}
            {showGross && points.length > 1 ? (
              <path
                d={grossPath}
                fill="none"
                stroke="var(--color-secondary)"
                strokeWidth="2.1"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            ) : null}

            {showNet && points.length > 1 ? (
              <path
                d={netPath}
                fill="none"
                stroke="var(--color-primary)"
                strokeWidth="2.6"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            ) : null}

            {/* Hover vertical crosshair */}
            {hoverIdx !== null ? (
              <line
                x1={xFor(hoverIdx)}
                x2={xFor(hoverIdx)}
                y1={padT}
                y2={padT + plotH}
                stroke="var(--color-primary-border)"
                strokeDasharray="3 3"
                strokeWidth="1.2"
              />
            ) : null}

            {/* Interactive data points & wide transparent hit zones */}
            {points.map((p, i) => {
              const cx = xFor(i);
              const isHov = hoverIdx === i;
              const hitW = points.length <= 1 ? plotW : Math.max(12, plotW / points.length);
              return (
                <g key={p.bucket_key}>
                  {xTickSet.has(i) ? (
                    <text
                      x={cx}
                      y={height - 10}
                      textAnchor={
                        i === 0 ? "start" : i === points.length - 1 ? "end" : "middle"
                      }
                      fontSize="10"
                      fill={isHov ? "var(--color-text-primary)" : "var(--color-text-muted)"}
                      fontWeight={isHov ? 600 : 400}
                    >
                      {p.label}
                    </text>
                  ) : null}

                  {showGross && (isHov || points.length <= 12) ? (
                    <circle
                      cx={cx}
                      cy={yFor(grossVals[i])}
                      r={isHov ? 4.8 : 2.8}
                      fill="var(--color-surface)"
                      stroke="var(--color-secondary)"
                      strokeWidth={isHov ? 2.4 : 1.8}
                    />
                  ) : null}

                  {showNet && (isHov || points.length <= 12) ? (
                    <circle
                      cx={cx}
                      cy={yFor(netVals[i])}
                      r={isHov ? 5.5 : 3.2}
                      fill={isHov ? "var(--color-primary)" : "var(--color-surface)"}
                      stroke="var(--color-primary)"
                      strokeWidth={isHov ? 2.5 : 2}
                    />
                  ) : null}

                  <rect
                    x={cx - hitW / 2}
                    y={padT}
                    width={hitW}
                    height={plotH}
                    fill="transparent"
                    className={onSelectBucket ? "cursor-pointer" : "cursor-crosshair"}
                    onMouseEnter={() => setHoverIdx(i)}
                    onClick={
                      onSelectBucket ? () => onSelectBucket(p.bucket_key, p.full_label) : undefined
                    }
                  >
                    <title>{`${p.full_label}: Net ${formatCurrencyIDR(p.net_sales)} | ${p.transaction_count} tx`}</title>
                  </rect>
                </g>
              );
            })}
          </svg>

          {/* Dynamic hover summary pill bar (never clips off container edges) */}
          <div
            className={cn(
              "mt-2 flex flex-wrap items-center justify-between gap-2 rounded-2xl border px-3.5 py-2 text-xs transition-colors",
              activePoint
                ? "border-primary-border bg-primary-soft/70 text-text-primary"
                : "border-border-subtle bg-surface-subtle/50 text-text-secondary",
            )}
          >
            {activePoint ? (
              <>
                <span className="font-semibold text-text-primary">{activePoint.full_label}</span>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 tabular-nums">
                  <span>
                    Net:{" "}
                    <strong className="text-primary">{formatCurrencyIDR(activePoint.net_sales)}</strong>
                  </span>
                  <span>
                    Gross:{" "}
                    <strong className="text-text-primary">{formatCurrencyIDR(activePoint.gross_sales)}</strong>
                  </span>
                  <span>
                    Transaksi: <strong>{formatNumber(activePoint.transaction_count)}</strong> (
                    {formatNumber(activePoint.units_sold)} unit)
                  </span>
                  {hasComparison && activePoint.prev_net_sales !== null ? (
                    <span className="text-text-muted">
                      Periode lalu: <strong>{formatCurrencyIDR(activePoint.prev_net_sales)}</strong>
                    </span>
                  ) : null}
                </div>
              </>
            ) : (
              <>
                <span>Arahkan kursor ke grafik untuk melihat detail per titik waktu.</span>
                <span className="tabular-nums text-text-muted">
                  {points.length} titik periode ditampilkan
                </span>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* ============================================================================
 * 2. ExpenseTrendChart — Interactive Column Chart with Comparison Ghost Bars
 * ========================================================================== */

export function ExpenseTrendChart({
  points,
  compareEnabled,
  height = 230,
  className,
}: {
  points: ExpenseTrendPoint[];
  compareEnabled: boolean;
  height?: number;
  className?: string;
}) {
  const [hoverIdx, setHoverIdx] = React.useState<number | null>(null);
  const hasPrev = compareEnabled && points.some((p) => p.prev_amount !== null);
  const hasData = points.some(
    (p) => toSafeNumber(p.amount) > 0 || toSafeNumber(p.prev_amount) > 0,
  );

  if (points.length === 0 || !hasData) {
    return (
      <div className={cn("flex min-h-[190px] flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-surface-subtle/50 px-4 py-6 text-center", className)}>
        <p className="text-sm font-semibold text-text-primary">Belum ada pengeluaran tercatat</p>
        <p className="mt-1 text-xs text-text-muted">
          Pengeluaran berstatus void otomatis dikecualikan dari grafik ini.
        </p>
      </div>
    );
  }

  const width = 680;
  const padL = 68;
  const padR = 18;
  const padT = 16;
  const padB = 32;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const rawMax = points.reduce(
    (mx, p) => Math.max(mx, toSafeNumber(p.amount), hasPrev ? toSafeNumber(p.prev_amount) : 0),
    0,
  );
  const yMax = niceAxisMax(rawMax);
  const yFor = (val: number) => padT + ((yMax - val) / yMax) * plotH;
  const slotW = plotW / Math.max(points.length, 1);
  const barW = Math.max(4, Math.min(26, slotW * (hasPrev ? 0.38 : 0.62)));
  const xTickSet = computeTickIndices(points.length, 8);
  const active = hoverIdx !== null ? points[hoverIdx] ?? null : null;

  return (
    <div className={cn("flex flex-col gap-2.5", className)}>
      <div className="flex flex-wrap items-center gap-3 text-xs text-text-secondary">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-xs" style={{ backgroundColor: KULAKAN_CHART_COLORS.warning }} />
          Periode Aktif
        </span>
        {hasPrev ? (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-border" />
            Periode Lalu
          </span>
        ) : null}
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full select-none"
        role="img"
        aria-label="Grafik tren pengeluaran operasional"
        onMouseLeave={() => setHoverIdx(null)}
      >
        {[0, 0.5, 1].map((t, i) => {
          const val = yMax * t;
          const y = yFor(val);
          return (
            <g key={i}>
              <line
                x1={padL}
                x2={width - padR}
                y1={y}
                y2={y}
                stroke={t === 0 ? "var(--color-border)" : "var(--color-border-subtle)"}
                strokeDasharray={t === 0 ? undefined : "3 4"}
                strokeWidth={t === 0 ? 1.2 : 0.9}
              />
              <text x={padL - 8} y={y + 3.5} textAnchor="end" fontSize="10" fill="var(--color-text-muted)">
                {formatCompactIDR(val)}
              </text>
            </g>
          );
        })}

        {points.map((p, i) => {
          const cx = padL + slotW * (i + 0.5);
          const curVal = toSafeNumber(p.amount);
          const prevVal = toSafeNumber(p.prev_amount);
          const curH = curVal > 0 ? Math.max(2, (curVal / yMax) * plotH) : 0;
          const prevH = prevVal > 0 ? Math.max(2, (prevVal / yMax) * plotH) : 0;
          const isHov = hoverIdx === i;
          const dimmed = hoverIdx !== null && !isHov;
          return (
            <g
              key={p.bucket_key}
              onMouseEnter={() => setHoverIdx(i)}
              className="cursor-crosshair"
            >
              {hasPrev && prevH > 0 ? (
                <rect
                  x={cx - barW - 1}
                  y={padT + plotH - prevH}
                  width={barW}
                  height={prevH}
                  rx={3}
                  fill="var(--color-border)"
                  opacity={dimmed ? 0.25 : 0.6}
                />
              ) : null}
              {curH > 0 ? (
                <rect
                  x={hasPrev ? cx + 1 : cx - barW / 2}
                  y={padT + plotH - curH}
                  width={barW}
                  height={curH}
                  rx={3}
                  fill="var(--color-warning)"
                  opacity={dimmed ? 0.35 : 0.92}
                />
              ) : null}
              {xTickSet.has(i) ? (
                <text
                  x={cx}
                  y={height - 10}
                  textAnchor="middle"
                  fontSize="10"
                  fill={isHov ? "var(--color-text-primary)" : "var(--color-text-muted)"}
                  fontWeight={isHov ? 600 : 400}
                >
                  {p.label}
                </text>
              ) : null}
              <rect x={padL + slotW * i} y={padT} width={slotW} height={plotH} fill="transparent" />
            </g>
          );
        })}
      </svg>

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border-subtle bg-surface-subtle/50 px-3.5 py-2 text-xs">
        {active ? (
          <>
            <span className="font-semibold text-text-primary">{active.full_label}</span>
            <div className="flex flex-wrap gap-x-4 gap-y-1 tabular-nums">
              <span>
                Beban: <strong className="text-warning">{formatCurrencyIDR(active.amount)}</strong> (
                {formatNumber(active.expense_count)} catatan)
              </span>
              {hasPrev && active.prev_amount !== null ? (
                <span className="text-text-muted">
                  Periode lalu: <strong>{formatCurrencyIDR(active.prev_amount)}</strong>
                </span>
              ) : null}
            </div>
          </>
        ) : (
          <span className="text-text-secondary">
            Arahkan kursor ke batang untuk memeriksa nominal pengeluaran per periode.
          </span>
        )}
      </div>
    </div>
  );
}

/* ============================================================================
 * 3. ProfitabilityWaterfallChart — True Floating Bridge (PRD §16.7 Compliant)
 * ========================================================================== */

export function ProfitabilityWaterfallChart({
  steps,
  height = 250,
  className,
}: {
  steps: WaterfallStep[];
  height?: number;
  className?: string;
}) {
  const [hoverKey, setHoverKey] = React.useState<string | null>(null);

  if (steps.length === 0) {
    return (
      <div className={cn("flex min-h-[200px] items-center justify-center rounded-2xl border border-dashed border-border bg-surface-subtle/50 p-6 text-xs text-text-muted", className)}>
        Data waterfall profitabilitas belum tersedia.
      </div>
    );
  }

  const allValues = steps.flatMap((s) => [
    0,
    toSafeNumber(s.running_start),
    toSafeNumber(s.running_end),
    toSafeNumber(s.amount),
  ]);
  const rawMax = Math.max(...allValues, 0);
  const rawMin = Math.min(...allValues, 0);
  const yMax = rawMax > 0 ? niceAxisMax(rawMax * 1.08) : 100_000;
  const yMin = rawMin < 0 ? -niceAxisMax(Math.abs(rawMin) * 1.15) : 0;
  const ySpan = Math.max(1, yMax - yMin);

  const width = 680;
  const padL = 68;
  const padR = 16;
  const padT = 26;
  const padB = 44;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const yFor = (v: number) => padT + ((yMax - v) / ySpan) * plotH;
  const zeroY = yFor(0);
  const slotW = plotW / steps.length;
  const barW = Math.min(72, slotW * 0.62);

  const colorForStep = (s: WaterfallStep) => {
    if (s.step_type === "start") return KULAKAN_CHART_COLORS.primary;
    if (s.step_type === "subtotal") return KULAKAN_CHART_COLORS.primaryLight;
    if (s.step_type === "total") {
      return toSafeNumber(s.running_end) < 0
        ? KULAKAN_CHART_COLORS.danger
        : KULAKAN_CHART_COLORS.success;
    }
    if (s.key === "supplier_entitlement") return KULAKAN_CHART_COLORS.secondary;
    if (s.key === "operating_expenses") return KULAKAN_CHART_COLORS.warning;
    return KULAKAN_CHART_COLORS.danger;
  };

  const activeStep = steps.find((s) => s.key === hoverKey) ?? null;

  return (
    <div className={cn("flex flex-col gap-2.5", className)}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full select-none overflow-visible"
        role="img"
        aria-label="Waterfall profitabilitas dengan pemisahan hak pemasok"
        onMouseLeave={() => setHoverKey(null)}
      >
        {/* Zero line & top/mid guide lines */}
        {[yMin, 0, yMax * 0.5, yMax]
          .filter((v, idx, arr) => arr.findIndex((x) => Math.abs(x - v) < 0.01) === idx)
          .map((tick, idx) => {
            const y = yFor(tick);
            const isZero = Math.abs(tick) < 0.01;
            return (
              <g key={idx}>
                <line
                  x1={padL}
                  x2={width - padR}
                  y1={y}
                  y2={y}
                  stroke={isZero ? "var(--color-border-strong)" : "var(--color-border-subtle)"}
                  strokeDasharray={isZero ? undefined : "3 4"}
                  strokeWidth={isZero ? 1.3 : 0.9}
                />
                <text x={padL - 8} y={y + 3.5} textAnchor="end" fontSize="10" fill="var(--color-text-muted)">
                  {formatCompactIDR(tick)}
                </text>
              </g>
            );
          })}

        {/* Floating connector lines between steps */}
        {steps.map((s, i) => {
          if (i === steps.length - 1) return null;
          const x1 = padL + slotW * (i + 0.5) + barW / 2;
          const x2 = padL + slotW * (i + 1.5) - barW / 2;
          const yConn = yFor(toSafeNumber(s.running_end));
          return (
            <line
              key={`conn-${s.key}`}
              x1={x1}
              x2={x2}
              y1={yConn}
              y2={yConn}
              stroke="var(--color-border)"
              strokeDasharray="3 2"
              strokeWidth="1"
            />
          );
        })}

        {/* Bars */}
        {steps.map((s, i) => {
          const cx = padL + slotW * (i + 0.5);
          const startV = s.step_type === "deduction" ? toSafeNumber(s.running_start) : 0;
          const endV = toSafeNumber(s.running_end);
          const topY = yFor(Math.max(startV, endV));
          const botY = yFor(Math.min(startV, endV));
          const bh = Math.max(3, botY - topY);
          const isHov = hoverKey === s.key;
          const dimmed = hoverKey !== null && !isHov;
          const valPrefix = s.step_type === "deduction" && toSafeNumber(s.amount) > 0 ? "−" : "";
          const labelLines = s.label.length > 14 ? s.label.split(" ") : [s.label];

          return (
            <g
              key={s.key}
              onMouseEnter={() => setHoverKey(s.key)}
              className="cursor-pointer"
            >
              <rect
                x={cx - barW / 2}
                y={topY}
                width={barW}
                height={bh}
                rx={7}
                fill={colorForStep(s)}
                opacity={dimmed ? 0.42 : 0.94}
                stroke={isHov ? "var(--color-text-primary)" : "none"}
                strokeWidth={isHov ? 1.5 : 0}
                className="transition-opacity duration-150"
              />
              <text
                x={cx}
                y={endV < 0 && s.step_type === "total" ? botY + 13 : topY - 6}
                textAnchor="middle"
                fontSize="9.8"
                fontWeight="700"
                fill="var(--color-text-primary)"
                className="tabular-nums"
              >
                {`${valPrefix}${formatCompactIDR(s.step_type === "deduction" ? s.amount : s.running_end)}`}
              </text>
              {labelLines.length <= 2 ? (
                labelLines.map((ln, li) => (
                  <text
                    key={li}
                    x={cx}
                    y={zeroY > height - 48 ? height - 18 + li * 11 : height - 24 + li * 11}
                    textAnchor="middle"
                    fontSize="9.8"
                    fontWeight={isHov || s.step_type === "total" ? 700 : 500}
                    fill={isHov ? "var(--color-text-primary)" : "var(--color-text-secondary)"}
                  >
                    {ln}
                  </text>
                ))
              ) : (
                <>
                  <text
                    x={cx}
                    y={height - 24}
                    textAnchor="middle"
                    fontSize="9.5"
                    fontWeight={isHov ? 700 : 500}
                    fill="var(--color-text-secondary)"
                  >
                    {labelLines.slice(0, 2).join(" ")}
                  </text>
                  <text
                    x={cx}
                    y={height - 13}
                    textAnchor="middle"
                    fontSize="9.5"
                    fontWeight={isHov ? 700 : 500}
                    fill="var(--color-text-secondary)"
                  >
                    {labelLines.slice(2).join(" ")}
                  </text>
                </>
              )}
            </g>
          );
        })}
      </svg>

      {/* Active explanation bar preserving explicit consignment separation clarity */}
      <div className="rounded-2xl border border-border-subtle bg-surface-subtle/55 px-3.5 py-2 text-xs">
        {activeStep ? (
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <span className="font-semibold text-text-primary">{activeStep.label}: </span>
              <span className="text-text-secondary">{activeStep.note}</span>
            </div>
            <span className="shrink-0 font-bold tabular-nums text-text-primary">
              {activeStep.step_type === "deduction" ? "−" : ""}
              {formatCurrencyIDR(activeStep.amount)}
            </span>
          </div>
        ) : (
          <p className="text-text-secondary">
            <strong className="text-text-primary">Pemisahan Transparan:</strong> Hak bagi hasil pemasok
            konsinyasi dipisahkan eksplisit sebelum Laba Kotor dan <em>tidak</em> dicampur ke beban operasional.
          </p>
        )}
      </div>
    </div>
  );
}

/* ============================================================================
 * 4. ConsignmentTrendChart — Stacked Supplier Entitlement vs Store Commission
 * ========================================================================== */

export function ConsignmentTrendChart({
  points,
  height = 220,
  className,
}: {
  points: ConsignmentTrendPoint[];
  height?: number;
  className?: string;
}) {
  const [hoverIdx, setHoverIdx] = React.useState<number | null>(null);
  const hasData = points.some((p) => toSafeNumber(p.consignment_net_sales) > 0 || p.units_sold > 0);

  if (points.length === 0 || !hasData) {
    return (
      <div className={cn("flex min-h-[180px] flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-surface-subtle/50 p-6 text-center", className)}>
        <p className="text-sm font-semibold text-text-primary">Belum ada penjualan konsinyasi</p>
        <p className="mt-1 text-xs text-text-muted">
          Tren penjualan &amp; bagi hasil pemasok muncul saat batch konsinyasi terjual lunas.
        </p>
      </div>
    );
  }

  const width = 680;
  const padL = 68;
  const padR = 16;
  const padT = 16;
  const padB = 32;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const rawMax = Math.max(
    ...points.map((p) =>
      Math.max(
        toSafeNumber(p.consignment_net_sales),
        Math.max(0, toSafeNumber(p.supplier_entitlement)) +
          Math.max(0, toSafeNumber(p.store_commission)),
      ),
    ),
    0,
  );
  const yMax = niceAxisMax(rawMax);
  const yFor = (v: number) => padT + ((yMax - v) / yMax) * plotH;
  const slotW = plotW / points.length;
  const barW = Math.max(4, Math.min(28, slotW * 0.64));
  const xTickSet = computeTickIndices(points.length, 8);
  const active = hoverIdx !== null ? points[hoverIdx] ?? null : null;

  return (
    <div className={cn("flex flex-col gap-2.5", className)}>
      <div className="flex flex-wrap items-center gap-3 text-xs text-text-secondary">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-xs" style={{ backgroundColor: KULAKAN_CHART_COLORS.secondary }} />
          Hak Pemasok
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-xs" style={{ backgroundColor: KULAKAN_CHART_COLORS.primary }} />
          Komisi Toko
        </span>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full select-none"
        role="img"
        aria-label="Grafik tren penjualan konsinyasi dan bagi hasil"
        onMouseLeave={() => setHoverIdx(null)}
      >
        {[0, 0.5, 1].map((t, i) => {
          const val = yMax * t;
          const y = yFor(val);
          return (
            <g key={i}>
              <line
                x1={padL}
                x2={width - padR}
                y1={y}
                y2={y}
                stroke={t === 0 ? "var(--color-border)" : "var(--color-border-subtle)"}
                strokeDasharray={t === 0 ? undefined : "3 4"}
              />
              <text x={padL - 8} y={y + 3.5} textAnchor="end" fontSize="10" fill="var(--color-text-muted)">
                {formatCompactIDR(val)}
              </text>
            </g>
          );
        })}

        {points.map((p, i) => {
          const cx = padL + slotW * (i + 0.5);
          const supV = Math.max(0, toSafeNumber(p.supplier_entitlement));
          const comV = Math.max(0, toSafeNumber(p.store_commission));
          const supH = supV > 0 ? Math.max(2, (supV / yMax) * plotH) : 0;
          const comH = comV > 0 ? Math.max(2, (comV / yMax) * plotH) : 0;
          const isHov = hoverIdx === i;
          const dimmed = hoverIdx !== null && !isHov;
          return (
            <g key={p.bucket_key} onMouseEnter={() => setHoverIdx(i)} className="cursor-crosshair">
              {supH > 0 ? (
                <rect
                  x={cx - barW / 2}
                  y={padT + plotH - supH}
                  width={barW}
                  height={supH}
                  rx={comH > 0 ? 1 : 3}
                  fill="var(--color-secondary)"
                  opacity={dimmed ? 0.35 : 0.94}
                />
              ) : null}
              {comH > 0 ? (
                <rect
                  x={cx - barW / 2}
                  y={padT + plotH - supH - comH}
                  width={barW}
                  height={comH}
                  rx={3}
                  fill="var(--color-primary)"
                  opacity={dimmed ? 0.35 : 0.94}
                />
              ) : null}
              {xTickSet.has(i) ? (
                <text
                  x={cx}
                  y={height - 10}
                  textAnchor="middle"
                  fontSize="10"
                  fill={isHov ? "var(--color-text-primary)" : "var(--color-text-muted)"}
                >
                  {p.label}
                </text>
              ) : null}
              <rect x={padL + slotW * i} y={padT} width={slotW} height={plotH} fill="transparent" />
            </g>
          );
        })}
      </svg>

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border-subtle bg-surface-subtle/50 px-3.5 py-2 text-xs">
        {active ? (
          <>
            <span className="font-semibold text-text-primary">{active.full_label}</span>
            <div className="flex flex-wrap gap-x-4 gap-y-1 tabular-nums">
              <span>
                Sales: <strong>{formatCurrencyIDR(active.consignment_net_sales)}</strong>
              </span>
              <span>
                Hak Pemasok: <strong>{formatCurrencyIDR(active.supplier_entitlement)}</strong>
              </span>
              <span>
                Komisi Toko: <strong className="text-primary">{formatCurrencyIDR(active.store_commission)}</strong>
              </span>
              <span className="text-text-muted">{formatNumber(active.units_sold)} unit</span>
            </div>
          </>
        ) : (
          <span className="text-text-secondary">
            Arahkan kursor untuk membandingkan hak pemasok dan komisi toko per titik waktu.
          </span>
        )}
      </div>
    </div>
  );
}

/* ============================================================================
 * 5. ConsignmentShareStackedChart — Per-Supplier Profit-Sharing Split Bars
 * ========================================================================== */

export function ConsignmentShareStackedChart({
  suppliers,
  onSelectSupplier,
  className,
}: {
  suppliers: SupplierAnalyticsRow[];
  onSelectSupplier?: (supplier: SupplierAnalyticsRow) => void;
  className?: string;
}) {
  if (suppliers.length === 0) {
    return (
      <p className="rounded-2xl border border-dashed border-border bg-surface-subtle/60 px-4 py-3 text-xs text-text-muted">
        Belum ada pemasok dengan transaksi konsinyasi pada periode ini.
      </p>
    );
  }

  return (
    <div className={cn("flex flex-col gap-2.5", className)}>
      <div className="flex flex-wrap items-center gap-3 text-[11px] text-text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: KULAKAN_CHART_COLORS.secondary }} />
          Hak Pemasok
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: KULAKAN_CHART_COLORS.primary }} />
          Komisi Toko
        </span>
      </div>
      {suppliers.slice(0, 8).map((sup) => {
        const supAmt = Math.max(0, toSafeNumber(sup.supplier_entitlement));
        const comAmt = Math.max(0, toSafeNumber(sup.store_commission));
        const total = supAmt + comAmt;
        const supPct = total > 0 ? (supAmt / total) * 100 : 0;
        const comPct = total > 0 ? 100 - supPct : 0;
        const body = (
          <>
            <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2 text-xs">
              <span className="truncate font-semibold text-text-primary">
                #{sup.rank} {sup.supplier_name}
              </span>
              <span className="shrink-0 tabular-nums text-text-secondary">
                {formatCurrencyIDR(sup.net_sales)}{" "}
                <span className="text-[11px] text-text-muted">
                  ({sup.effective_supplier_share_pct ? `${sup.effective_supplier_share_pct}%` : `${supPct.toFixed(0)}%`} /{" "}
                  {sup.effective_store_share_pct ? `${sup.effective_store_share_pct}%` : `${comPct.toFixed(0)}%`})
                </span>
              </span>
            </div>
            <div className="flex h-3 w-full overflow-hidden rounded-full bg-surface-hover/80">
              {total > 0 ? (
                <>
                  <div
                    style={{ width: `${supPct}%`, backgroundColor: KULAKAN_CHART_COLORS.secondary }}
                    className="h-full transition-all duration-300"
                    title={`Hak Pemasok: ${formatCurrencyIDR(sup.supplier_entitlement)}`}
                  />
                  <div
                    style={{ width: `${comPct}%`, backgroundColor: KULAKAN_CHART_COLORS.primary }}
                    className="h-full transition-all duration-300"
                    title={`Komisi Toko: ${formatCurrencyIDR(sup.store_commission)}`}
                  />
                </>
              ) : null}
            </div>
            <div className="mt-1 flex flex-wrap justify-between gap-2 text-[11px] tabular-nums text-text-muted">
              <span>Hak: {formatCurrencyIDR(sup.supplier_entitlement)}</span>
              <span>Komisi: {formatCurrencyIDR(sup.store_commission)}</span>
            </div>
          </>
        );
        return onSelectSupplier ? (
          <button
            key={sup.supplier_id}
            type="button"
            onClick={() => onSelectSupplier(sup)}
            className="w-full rounded-2xl border border-transparent bg-surface-subtle/50 px-3 py-2 text-left transition-all hover:border-primary-border hover:bg-primary-soft/45 cursor-pointer"
          >
            {body}
          </button>
        ) : (
          <div
            key={sup.supplier_id}
            className="rounded-2xl border border-transparent bg-surface-subtle/50 px-3 py-2"
          >
            {body}
          </div>
        );
      })}
    </div>
  );
}
