"use client";

import * as React from "react";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { Button } from "@/components/ui/Button";

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn("animate-shimmer rounded-xl", className)}
    />
  );
}

export interface SearchInputProps {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  label?: string;
  className?: string;
  disabled?: boolean;
}

export function SearchInput({
  value,
  onChange,
  placeholder = "Cari data...",
  label = "Pencarian",
  className,
  disabled,
}: SearchInputProps) {
  const inputId = React.useId();

  return (
    <div className={cn("relative flex items-center", className)}>
      <label htmlFor={inputId} className="sr-only">
        {label}
      </label>
      <Search
        className="pointer-events-none absolute left-3.5 h-4 w-4 text-text-muted"
        aria-hidden="true"
      />
      <input
        id={inputId}
        type="search"
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="min-h-11 w-full rounded-2xl border border-border-strong bg-surface-input pl-10 pr-9 text-sm text-text-primary placeholder:text-text-muted transition-[border-color,box-shadow] duration-150 hover:border-primary-light focus:border-primary focus:shadow-[var(--focus-ring)] disabled:bg-surface-subtle"
      />
      {value ? (
        <button
          type="button"
          onClick={() => onChange("")}
          aria-label="Hapus kata kunci pencarian"
          className="absolute right-2 inline-flex h-7 w-7 items-center justify-center rounded-full text-text-muted transition-colors hover:bg-surface-subtle hover:text-text-primary cursor-pointer"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
}

export interface FilterBarProps {
  children: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
  collapsibleOnMobile?: boolean;
  mobileLabel?: string;
  activeCount?: number;
  /** Keep the filter bar floating smoothly below the sticky Topbar when scrolling long lists. */
  sticky?: boolean;
  stickyLabel?: string;
}

export function FilterBar({
  children,
  actions,
  className,
  collapsibleOnMobile = false,
  mobileLabel = "Filter & Saring",
  activeCount = 0,
  sticky = true,
  stickyLabel = "Filter & Cari",
}: FilterBarProps) {
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [isPinned, setIsPinned] = React.useState(false);
  const [pinnedCollapsed, setPinnedCollapsed] = React.useState(false);
  const sentinelRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!sticky || typeof IntersectionObserver === "undefined") {
      setIsPinned(false);
      return;
    }
    const el = sentinelRef.current;
    if (!el) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (!entry) return;
        const pinned = !entry.isIntersecting && entry.boundingClientRect.top < 110;
        setIsPinned(pinned);
        if (!pinned) {
          setPinnedCollapsed(false);
        }
      },
      { threshold: 0, rootMargin: "-82px 0px 0px 0px" },
    );

    observer.observe(el);
    return () => observer.disconnect();
  }, [sticky]);

  const innerContent = (
    <div
      className={cn(
        "border-2 bg-surface transition-[transform,max-width,background-color,border-color,padding,box-shadow,border-radius] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none",
        isPinned
          ? "mx-auto max-w-[96%] md:max-w-[92%] rounded-2xl md:rounded-full border-border-strong bg-surface/95 px-3 py-2 shadow-md backdrop-blur-md [transform:translate3d(0,0,0)_scale(0.985)]"
          : "w-full rounded-2xl sm:rounded-3xl border-border p-3 shadow-xs md:p-3.5",
        className,
      )}
    >
      {/* Compact Pinned Mini Sub-Navbar Fold Strip */}
      {isPinned ? (
        <div
          className={cn(
            "flex items-center justify-between gap-2",
            !pinnedCollapsed && "mb-2 border-b border-border-subtle pb-2 md:mb-1.5 md:pb-1.5",
          )}
        >
          <button
            type="button"
            onClick={() => setPinnedCollapsed((prev) => !prev)}
            aria-expanded={!pinnedCollapsed}
            className="inline-flex cursor-pointer items-center gap-2 rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-[11px] font-bold text-text-primary transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary"
          >
            <span aria-hidden="true" className="h-2 w-2 rounded-full bg-secondary" />
            <SlidersHorizontal className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span>{stickyLabel}</span>
            {activeCount > 0 ? (
              <span className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-bold tabular-nums text-primary-foreground">
                {activeCount}
              </span>
            ) : null}
            {pinnedCollapsed ? (
              <ChevronDown className="h-3.5 w-3.5 text-text-muted" aria-hidden="true" />
            ) : (
              <ChevronUp className="h-3.5 w-3.5 text-text-muted" aria-hidden="true" />
            )}
          </button>

          {pinnedCollapsed ? (
            <span className="truncate text-[11px] font-medium text-text-muted">
              Klik untuk buka pencarian &amp; filter
            </span>
          ) : null}
        </div>
      ) : null}

      {/* Phone Toggle when collapsibleOnMobile is enabled & bar is not folded in pinned mode */}
      {collapsibleOnMobile && !pinnedCollapsed ? (
        <div className={cn("flex items-center justify-between gap-2 md:hidden", isPinned && "mb-1")}>
          <button
            type="button"
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((prev) => !prev)}
            className={cn(
              "inline-flex min-h-10 flex-1 items-center justify-between gap-2 rounded-full border-2 px-4 text-xs font-bold transition-colors cursor-pointer",
              mobileOpen || activeCount > 0
                ? "border-primary bg-primary-soft text-primary"
                : "border-border bg-surface-subtle text-text-primary",
            )}
          >
            <span className="inline-flex items-center gap-2">
              <SlidersHorizontal className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{mobileLabel}</span>
              {activeCount > 0 ? (
                <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-primary px-1.5 text-[10px] font-bold text-primary-foreground tabular-nums">
                  {activeCount}
                </span>
              ) : null}
            </span>
            <ChevronDown
              className={cn(
                "h-4 w-4 shrink-0 transition-transform duration-200",
                mobileOpen && "rotate-180",
              )}
              aria-hidden="true"
            />
          </button>
          {actions ? <div className="flex shrink-0 items-center gap-1.5">{actions}</div> : null}
        </div>
      ) : null}

      {/* Main Controls Row */}
      {!pinnedCollapsed ? (
        <div
          className={cn(
            "flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between",
            collapsibleOnMobile && !mobileOpen && "hidden md:flex",
            collapsibleOnMobile &&
              mobileOpen &&
              "mt-3 border-t-2 border-border-subtle pt-3 md:mt-0 md:border-t-0 md:pt-0",
          )}
        >
          <div className="flex flex-1 flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
            {children}
          </div>
          {actions ? (
            <div
              className={cn(
                "flex shrink-0 flex-wrap items-center gap-2",
                collapsibleOnMobile && "hidden md:flex",
              )}
            >
              {actions}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );

  if (!sticky) {
    return innerContent;
  }

  return (
    <>
      <div
        ref={sentinelRef}
        aria-hidden="true"
        className="-mb-px h-px w-full pointer-events-none"
      />
      <div className="sticky top-[5.1rem] z-20 w-full">{innerContent}</div>
    </>
  );
}

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "center" | "right";
  numeric?: boolean;
  className?: string;
  render: (row: T, index: number) => React.ReactNode;
}

export interface DataTableProps<T> {
  columns: DataTableColumn<T>[];
  data: T[];
  rowKey: (row: T, index: number) => string;
  caption?: string;
  isLoading?: boolean;
  loadingRows?: number;
  emptyState?: React.ReactNode;
  onRowClick?: (row: T) => void;
  className?: string;
  /** Maximum rows shown before offering dropdown expansion & page controls. */
  defaultVisibleRows?: number;
  /** Allows collapsing/expanding long tables like a clean dropdown. */
  collapsible?: boolean;
  defaultCollapsed?: boolean;
  listLabel?: string;
}

type RowLimitOption = 6 | 10 | 20 | "all";

export function DataTable<T>({
  columns,
  data,
  rowKey,
  caption,
  isLoading = false,
  loadingRows = 5,
  emptyState,
  onRowClick,
  className,
  defaultVisibleRows = 6,
  collapsible = true,
  defaultCollapsed = false,
  listLabel,
}: DataTableProps<T>) {
  const rowsSelectId = React.useId();
  const initialLimit: RowLimitOption =
    defaultVisibleRows === 10 || defaultVisibleRows === 20 ? defaultVisibleRows : 6;
  const [rowLimit, setRowLimit] = React.useState<RowLimitOption>(initialLimit);
  const [pageIndex, setPageIndex] = React.useState(0);
  const [collapsed, setCollapsed] = React.useState(defaultCollapsed);

  React.useEffect(() => {
    setPageIndex(0);
  }, [data.length, rowLimit]);

  const alignClass = (align?: "left" | "center" | "right", numeric?: boolean) => {
    if (align === "right" || numeric) return "text-right";
    if (align === "center") return "text-center";
    return "text-left";
  };

  if (!isLoading && data.length === 0 && emptyState) {
    return (
      <div className={cn("rounded-3xl border border-border bg-surface p-6 shadow-xs", className)}>
        {emptyState}
      </div>
    );
  }

  const effectiveInitial = rowLimit === "all" ? data.length : Math.max(1, rowLimit);
  const showControls = !isLoading && (data.length > defaultVisibleRows || defaultCollapsed);
  const totalPages =
    rowLimit === "all" ? 1 : Math.max(1, Math.ceil(data.length / effectiveInitial));
  const safePageIndex = Math.min(pageIndex, totalPages - 1);
  const startIdx = rowLimit === "all" ? 0 : safePageIndex * effectiveInitial;
  const endIdx =
    rowLimit === "all" ? data.length : Math.min(data.length, startIdx + effectiveInitial);
  const visibleData = showControls && rowLimit !== "all" ? data.slice(startIdx, endIdx) : data;
  const isBoundedScroll = showControls && rowLimit !== 6;
  const resolvedLabel = listLabel ?? caption ?? "Daftar data";

  const stepRowLimitMore = () => {
    if (rowLimit === 6) {
      setRowLimit(data.length <= 10 ? "all" : 10);
    } else if (rowLimit === 10) {
      setRowLimit(data.length <= 20 ? "all" : 20);
    } else {
      setRowLimit("all");
    }
  };

  return (
    <div
      className={cn(
        "kulakan-container-pop overflow-hidden rounded-3xl border border-border bg-surface shadow-sm",
        className,
      )}
    >
      {showControls ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-subtle/75 px-4 py-2.5">
          {collapsible ? (
            <button
              type="button"
              onClick={() => setCollapsed((prev) => !prev)}
              aria-expanded={!collapsed}
              className="inline-flex cursor-pointer items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs font-bold text-text-primary transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary"
            >
              <ChevronDown
                className={cn(
                  "h-3.5 w-3.5 shrink-0 transition-transform duration-200",
                  collapsed && "-rotate-90",
                )}
                aria-hidden="true"
              />
              <span>
                {collapsed
                  ? `${resolvedLabel} (${data.length} data · Buka)`
                  : `Menampilkan ${startIdx + 1}–${endIdx} dari ${data.length}`}
              </span>
            </button>
          ) : (
            <span className="text-xs font-semibold text-text-secondary tabular-nums">
              Menampilkan {startIdx + 1}&ndash;{endIdx} dari {data.length}
            </span>
          )}

          {!collapsed ? (
            <div className="flex flex-wrap items-center gap-2">
              <label className="sr-only" htmlFor={rowsSelectId}>
                Jumlah baris ditampilkan
              </label>
              <select
                id={rowsSelectId}
                aria-label="Jumlah baris ditampilkan"
                value={String(rowLimit)}
                onChange={(e) => {
                  const val = e.target.value;
                  setRowLimit(val === "all" ? "all" : (Number(val) as 6 | 10 | 20));
                }}
                className="h-8 cursor-pointer rounded-full border-2 border-border bg-surface px-3 text-xs font-semibold text-text-primary transition-colors hover:border-primary focus:border-primary focus:outline-none"
              >
                <option value="6">6 baris</option>
                <option value="10">10 baris</option>
                <option value="20">20 baris</option>
                <option value="all">Semua ({data.length})</option>
              </select>

              {rowLimit !== "all" && totalPages > 1 ? (
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label="Halaman tabel sebelumnya"
                    disabled={safePageIndex <= 0}
                    onClick={() => setPageIndex((p) => Math.max(0, p - 1))}
                    className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-full border border-border bg-surface text-text-primary transition-colors hover:border-primary hover:bg-primary-soft disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                  <span className="min-w-[2.5rem] text-center text-[11px] font-bold tabular-nums text-text-secondary">
                    {safePageIndex + 1}/{totalPages}
                  </span>
                  <button
                    type="button"
                    aria-label="Halaman tabel berikutnya"
                    disabled={safePageIndex >= totalPages - 1}
                    onClick={() => setPageIndex((p) => Math.min(totalPages - 1, p + 1))}
                    className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-full border border-border bg-surface text-text-primary transition-colors hover:border-primary hover:bg-primary-soft disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      {!collapsed ? (
        <div className={cn("overflow-x-auto", isBoundedScroll && "max-h-[34rem] overflow-y-auto overscroll-contain")}>
          <table className="w-full min-w-[36rem] border-collapse text-sm">
            {caption ? <caption className="sr-only">{caption}</caption> : null}
            <thead>
              <tr
                className={cn(
                  "border-b border-border bg-surface-subtle/95",
                  isBoundedScroll && "sticky top-0 z-10 backdrop-blur-sm",
                )}
              >
                {columns.map((col) => (
                  <th
                    key={col.key}
                    scope="col"
                    className={cn(
                      "px-4 py-3 text-[11px] font-bold uppercase tracking-wider text-text-secondary whitespace-nowrap",
                      alignClass(col.align, col.numeric),
                      col.className,
                    )}
                  >
                    {col.header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {isLoading
                ? Array.from({ length: loadingRows }).map((_, rIdx) => (
                    <tr key={`skeleton-${rIdx}`}>
                      {columns.map((col) => (
                        <td key={`${col.key}-${rIdx}`} className="px-4 py-3">
                          <Skeleton className="h-4 w-full max-w-[10rem]" />
                        </td>
                      ))}
                    </tr>
                  ))
                : visibleData.map((row, idx) => (
                    <tr
                      key={rowKey(row, idx)}
                      onClick={onRowClick ? () => onRowClick(row) : undefined}
                      className={cn(
                        "transition-colors duration-150 hover:bg-primary-soft/45",
                        onRowClick && "cursor-pointer",
                      )}
                    >
                      {columns.map((col) => (
                        <td
                          key={col.key}
                          className={cn(
                            "px-4 py-3 text-text-primary align-middle",
                            alignClass(col.align, col.numeric),
                            col.numeric && "tabular-nums font-medium",
                            col.className,
                          )}
                        >
                          {col.render(row, idx)}
                        </td>
                      ))}
                    </tr>
                  ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {showControls && !collapsed && endIdx < data.length ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle bg-surface-subtle/60 px-4 py-2">
          <span className="text-[11px] text-text-muted tabular-nums">
            Sisa {data.length - endIdx} baris berikutnya
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={stepRowLimitMore}
              className="cursor-pointer rounded-full border border-border bg-surface px-3 py-1 text-[11px] font-bold text-text-primary transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary"
            >
              Tampilkan lebih banyak
            </button>
            {safePageIndex < totalPages - 1 ? (
              <button
                type="button"
                onClick={() => setPageIndex((p) => Math.min(totalPages - 1, p + 1))}
                className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-primary-outline bg-primary px-3 py-1 text-[11px] font-bold text-primary-foreground transition-colors hover:bg-primary-hover"
              >
                <span>Berikutnya</span>
                <ChevronRight className="h-3 w-3" aria-hidden="true" />
              </button>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export interface TablePaginationProps {
  total: number;
  offset: number;
  limit: number;
  onOffsetChange: (nextOffset: number) => void;
  className?: string;
}

export function TablePagination({
  total,
  offset,
  limit,
  onOffsetChange,
  className,
}: TablePaginationProps) {
  const safeLimit = Math.max(1, limit);
  const currentPage = Math.floor(offset / safeLimit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / safeLimit));
  const startItem = total === 0 ? 0 : offset + 1;
  const endItem = Math.min(total, offset + safeLimit);

  return (
    <div
      className={cn(
        "kulakan-container-pop flex flex-col gap-3 rounded-2xl border border-border bg-surface px-4 py-3 shadow-xs sm:flex-row sm:items-center sm:justify-between",
        className,
      )}
    >
      <p className="text-xs text-text-secondary tabular-nums">
        Menampilkan <span className="font-semibold text-text-primary">{startItem}</span>–
        <span className="font-semibold text-text-primary">{endItem}</span> dari{" "}
        <span className="font-semibold text-text-primary">{total}</span> data
      </p>

      <div className="flex items-center justify-between gap-2 sm:justify-end">
        <span className="text-xs text-text-muted tabular-nums">
          Halaman {currentPage} / {totalPages}
        </span>
        <div className="flex items-center gap-1.5">
          <Button
            variant="outline"
            size="sm"
            disabled={offset <= 0}
            onClick={() => onOffsetChange(Math.max(0, offset - safeLimit))}
            leftIcon={<ChevronLeft className="h-4 w-4" />}
          >
            Sebelumnya
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={offset + safeLimit >= total}
            onClick={() => onOffsetChange(offset + safeLimit)}
            rightIcon={<ChevronRight className="h-4 w-4" />}
          >
            Berikutnya
          </Button>
        </div>
      </div>
    </div>
  );
}
