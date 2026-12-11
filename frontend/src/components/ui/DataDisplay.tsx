"use client";

import * as React from "react";
import { ChevronDown, ChevronLeft, ChevronRight, Search, SlidersHorizontal, X } from "lucide-react";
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
}

export function FilterBar({
  children,
  actions,
  className,
  collapsibleOnMobile = false,
  mobileLabel = "Filter & Saring",
  activeCount = 0,
}: FilterBarProps) {
  const [mobileOpen, setMobileOpen] = React.useState(false);

  if (!collapsibleOnMobile) {
    return (
      <div
        className={cn(
          "kulakan-container-pop flex flex-col gap-3 rounded-3xl border border-border bg-surface p-3.5 shadow-xs sm:flex-row sm:flex-wrap sm:items-center sm:justify-between",
          className,
        )}
      >
        <div className="flex flex-1 flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center">
          {children}
        </div>
        {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
    );
  }

  return (
    <div
      className={cn(
        "kulakan-container-pop rounded-2xl border border-border bg-surface p-3 shadow-xs sm:rounded-3xl md:p-3.5",
        className,
      )}
    >
      {/* Compact Phone Toggle */}
      <div className="flex items-center justify-between gap-2 md:hidden">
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

      {/* Collapsible Content on Mobile, Always Open on Desktop */}
      <div
        className={cn(
          "flex flex-col gap-3 md:flex-row md:flex-wrap md:items-center md:justify-between",
          mobileOpen ? "mt-3 flex border-t-2 border-border-subtle pt-3 md:mt-0 md:border-t-0 md:pt-0" : "hidden md:flex",
        )}
      >
        <div className="flex flex-1 flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center">
          {children}
        </div>
        {actions ? (
          <div className="hidden shrink-0 flex-wrap items-center gap-2 md:flex">{actions}</div>
        ) : null}
      </div>
    </div>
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
}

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
}: DataTableProps<T>) {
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

  return (
    <div
      className={cn(
        "kulakan-container-pop overflow-hidden rounded-3xl border border-border bg-surface shadow-sm",
        className,
      )}
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[36rem] border-collapse text-sm">
          {caption ? <caption className="sr-only">{caption}</caption> : null}
          <thead>
            <tr className="border-b border-border bg-surface-subtle/90">
              {columns.map((col) => (
                <th
                  key={col.key}
                  scope="col"
                  className={cn(
                    "px-4 py-3.5 text-[11px] font-bold uppercase tracking-wider text-text-secondary whitespace-nowrap",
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
                      <td key={`${col.key}-${rIdx}`} className="px-4 py-3.5">
                        <Skeleton className="h-4 w-full max-w-[10rem]" />
                      </td>
                    ))}
                  </tr>
                ))
              : data.map((row, idx) => (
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
                          "px-4 py-3.5 text-text-primary align-middle",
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
