"use client";

import * as React from "react";
import { cn } from "@/lib/utils/cn";

export interface DonutSegment {
  id: string;
  label: string;
  value: number;
  displayValue: string;
  color: string;
  hint?: string;
}

export interface CompositionDonutChartProps {
  segments: DonutSegment[];
  centerLabel: string;
  centerValue: string;
  emptyLabel?: string;
  className?: string;
  onSelect?: (id: string) => void;
  selectedId?: string | null;
}

/**
 * Interactive, zero-dependency Material You SVG donut chart.
 * Displays strictly caller-provided values (never invents business calculations).
 */
export function CompositionDonutChart({
  segments,
  centerLabel,
  centerValue,
  emptyLabel = "Belum ada data pada periode ini",
  className,
  onSelect,
  selectedId = null,
}: CompositionDonutChartProps) {
  const [hoveredId, setHoveredId] = React.useState<string | null>(null);
  const total = segments.reduce((acc, s) => acc + Math.max(0, s.value), 0);
  const radius = 42;
  const circumference = 2 * Math.PI * radius;

  const focusedId = hoveredId ?? selectedId;
  const activeSegment = segments.find((s) => s.id === focusedId) ?? null;

  let cumulativeOffset = 0;
  const arcs = segments.map((seg) => {
    const safeVal = Math.max(0, seg.value);
    const ratio = total > 0 ? safeVal / total : 0;
    const dashLength = ratio * circumference;
    const gap = total > 0 && ratio > 0 && ratio < 1 ? 2.5 : 0;
    const offset = cumulativeOffset;
    cumulativeOffset += dashLength;
    return {
      ...seg,
      ratio,
      pctLabel: total > 0 ? `${Math.round(ratio * 100)}%` : "0%",
      strokeDasharray: `${Math.max(0, dashLength - gap)} ${circumference}`,
      strokeDashoffset: -offset,
    };
  });

  return (
    <div className={cn("flex flex-col items-center gap-4 sm:flex-row sm:items-center", className)}>
      <div className="relative h-32 w-32 shrink-0">
        <svg viewBox="0 0 110 110" className="h-full w-full -rotate-90" role="img" aria-label={centerLabel}>
          <circle
            cx="55"
            cy="55"
            r={radius}
            fill="none"
            stroke="var(--color-surface-subtle)"
            strokeWidth="14"
          />
          {total > 0
            ? arcs.map((arc) => {
                const isActive = focusedId === arc.id;
                const isDimmed = focusedId !== null && !isActive;
                return (
                  <circle
                    key={arc.id}
                    cx="55"
                    cy="55"
                    r={radius}
                    fill="none"
                    stroke={arc.color}
                    strokeWidth={isActive ? 17 : 14}
                    strokeDasharray={arc.strokeDasharray}
                    strokeDashoffset={arc.strokeDashoffset}
                    strokeLinecap="butt"
                    opacity={isDimmed ? 0.42 : 1}
                    className="cursor-pointer transition-all duration-200"
                    onMouseEnter={() => setHoveredId(arc.id)}
                    onMouseLeave={() => setHoveredId(null)}
                    onClick={onSelect ? () => onSelect(arc.id) : undefined}
                  />
                );
              })
            : null}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-2 text-center">
          <span className="text-[10px] font-medium text-text-muted leading-tight line-clamp-2">
            {activeSegment ? activeSegment.label : centerLabel}
          </span>
          <span className="mt-0.5 text-xs font-bold text-text-primary tabular-nums leading-tight">
            {activeSegment
              ? arcs.find((a) => a.id === activeSegment.id)?.pctLabel
              : centerValue}
          </span>
        </div>
      </div>

      <div className="flex w-full min-w-0 flex-1 flex-col gap-2">
        {total === 0 ? (
          <p className="rounded-2xl border border-dashed border-border bg-surface-subtle/60 px-3.5 py-2.5 text-xs text-text-muted">
            {emptyLabel}
          </p>
        ) : null}
        {arcs.map((arc) => {
          const isActive = focusedId === arc.id;
          const rowClasses = cn(
            "flex w-full items-center justify-between gap-2 rounded-2xl border px-3 py-2 text-left text-xs transition-all",
            onSelect ? "cursor-pointer" : "cursor-default",
            isActive
              ? "border-primary-border bg-primary-soft/65 shadow-xs"
              : "border-transparent bg-surface-subtle/55 hover:border-border",
          );
          const inner = (
            <>
              <div className="flex min-w-0 items-center gap-2">
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-full"
                  style={{ backgroundColor: arc.color }}
                  aria-hidden="true"
                />
                <div className="min-w-0">
                  <p className="truncate font-semibold text-text-primary">{arc.label}</p>
                  {arc.hint ? <p className="truncate text-[11px] text-text-muted">{arc.hint}</p> : null}
                </div>
              </div>
              <div className="shrink-0 text-right tabular-nums">
                <p className="font-semibold text-text-primary">{arc.displayValue}</p>
                <p className="text-[11px] text-text-muted">{arc.pctLabel}</p>
              </div>
            </>
          );
          return onSelect ? (
            <button
              key={arc.id}
              type="button"
              onMouseEnter={() => setHoveredId(arc.id)}
              onMouseLeave={() => setHoveredId(null)}
              onClick={() => onSelect(arc.id)}
              className={rowClasses}
            >
              {inner}
            </button>
          ) : (
            <div
              key={arc.id}
              onMouseEnter={() => setHoveredId(arc.id)}
              onMouseLeave={() => setHoveredId(null)}
              className={rowClasses}
            >
              {inner}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export interface HorizontalBarDatum {
  id: string;
  label: string;
  value: number;
  displayValue: string;
  subLabel?: string;
  color: string;
}

export interface InteractiveBarChartProps {
  items: HorizontalBarDatum[];
  emptyLabel?: string;
  className?: string;
  onSelect?: (id: string) => void;
  selectedId?: string | null;
}

/**
 * Interactive horizontal proportional bar chart with subtle entrance & hover emphasis.
 */
export function InteractiveBarChart({
  items,
  emptyLabel = "Belum ada data untuk divisualisasikan.",
  className,
  onSelect,
  selectedId = null,
}: InteractiveBarChartProps) {
  const [hoveredId, setHoveredId] = React.useState<string | null>(null);
  const maxVal = items.reduce((max, item) => Math.max(max, Math.abs(item.value)), 0);
  const focusedId = hoveredId ?? selectedId;

  if (items.length === 0) {
    return (
      <p className="rounded-2xl border border-dashed border-border bg-surface-subtle/60 px-4 py-3 text-xs text-text-muted">
        {emptyLabel}
      </p>
    );
  }

  return (
    <div className={cn("flex flex-col gap-2.5", className)}>
      {items.map((item, idx) => {
        const pct = maxVal > 0 ? Math.max(item.value !== 0 ? 4 : 0, (Math.abs(item.value) / maxVal) * 100) : 0;
        const isHovered = focusedId === item.id;
        const rowClass = cn(
          "w-full rounded-2xl border px-3 py-2 text-left transition-all",
          onSelect ? "cursor-pointer" : "cursor-default",
          isHovered
            ? "border-primary-border bg-primary-soft/50"
            : "border-transparent bg-surface-subtle/40 hover:border-border",
        );
        const content = (
          <>
            <div className="mb-1.5 flex items-baseline justify-between gap-2 text-xs">
              <span className="truncate font-semibold text-text-primary">{item.label}</span>
              <span className="shrink-0 font-semibold tabular-nums text-text-primary">
                {item.displayValue}
                {item.subLabel ? (
                  <span className="ml-1.5 font-normal text-text-muted">({item.subLabel})</span>
                ) : null}
              </span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-surface-hover/80">
              <div
                className="animate-bar-grow h-full rounded-full transition-opacity duration-200"
                style={{
                  width: `${pct}%`,
                  backgroundColor: item.color,
                  animationDelay: `${idx * 45}ms`,
                  opacity: focusedId && !isHovered ? 0.45 : 1,
                }}
              />
            </div>
          </>
        );
        return onSelect ? (
          <button
            key={item.id}
            type="button"
            onMouseEnter={() => setHoveredId(item.id)}
            onMouseLeave={() => setHoveredId(null)}
            onClick={() => onSelect(item.id)}
            className={rowClass}
          >
            {content}
          </button>
        ) : (
          <div
            key={item.id}
            onMouseEnter={() => setHoveredId(item.id)}
            onMouseLeave={() => setHoveredId(null)}
            className={rowClass}
          >
            {content}
          </div>
        );
      })}
    </div>
  );
}

export interface StackedSegment {
  id: string;
  label: string;
  value: number;
  displayValue: string;
  color: string;
}

export function StackedProportionBar({
  segments,
  emptyLabel = "Belum ada unit tercatat.",
  className,
}: {
  segments: StackedSegment[];
  emptyLabel?: string;
  className?: string;
}) {
  const [hoveredId, setHoveredId] = React.useState<string | null>(null);
  const total = segments.reduce((sum, s) => sum + Math.max(0, s.value), 0);

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <div className="flex h-4 w-full overflow-hidden rounded-full border border-border bg-surface-subtle p-0.5">
        {total > 0 ? (
          segments
            .filter((s) => s.value > 0)
            .map((seg) => {
              const pct = (seg.value / total) * 100;
              const dimmed = hoveredId !== null && hoveredId !== seg.id;
              return (
                <div
                  key={seg.id}
                  title={`${seg.label}: ${seg.displayValue}`}
                  onMouseEnter={() => setHoveredId(seg.id)}
                  onMouseLeave={() => setHoveredId(null)}
                  className="animate-bar-grow h-full first:rounded-l-full last:rounded-r-full transition-opacity duration-150 cursor-pointer"
                  style={{
                    width: `${pct}%`,
                    backgroundColor: seg.color,
                    opacity: dimmed ? 0.4 : 1,
                  }}
                />
              );
            })
        ) : (
          <div className="h-full w-full rounded-full bg-surface-hover/50" />
        )}
      </div>

      {total === 0 ? (
        <p className="text-xs text-text-muted">{emptyLabel}</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {segments.map((seg) => {
            const active = hoveredId === seg.id;
            return (
              <span
                key={seg.id}
                onMouseEnter={() => setHoveredId(seg.id)}
                onMouseLeave={() => setHoveredId(null)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors cursor-default",
                  active
                    ? "border-primary-border bg-primary-soft text-text-primary"
                    : "border-border bg-surface text-text-secondary",
                )}
              >
                <span
                  className="h-2 w-2 rounded-full shrink-0"
                  style={{ backgroundColor: seg.color }}
                  aria-hidden="true"
                />
                <span>{seg.label}:</span>
                <strong className="tabular-nums text-text-primary">{seg.displayValue}</strong>
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}
