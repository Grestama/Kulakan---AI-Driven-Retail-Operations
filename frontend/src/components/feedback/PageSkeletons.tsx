import * as React from "react";
import { Skeleton } from "@/components/ui/DataDisplay";
import { cn } from "@/lib/utils/cn";

/**
 * Content-matched, zero-CLS skeleton presets adapted automatically to Light & Dark Mode.
 */

export function DashboardSkeleton({ includeHeader = false }: { includeHeader?: boolean }) {
  return (
    <div
      role="status"
      aria-label="Memuat ringkasan dashboard..."
      className="flex flex-col gap-6"
    >
      {includeHeader ? (
        <div className="flex flex-col gap-3 border-b border-border pb-5 sm:flex-row sm:items-end sm:justify-between">
          <div className="space-y-2">
            <Skeleton className="h-3.5 w-32 rounded-full" />
            <Skeleton className="h-7 w-64 rounded-xl" />
            <Skeleton className="h-4 w-80 max-w-full rounded-lg" />
          </div>
          <div className="flex gap-2">
            <Skeleton className="h-9 w-36 rounded-full" />
            <Skeleton className="h-9 w-28 rounded-full" />
          </div>
        </div>
      ) : null}

      {includeHeader ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-3xl border border-border bg-surface p-3.5">
          <div className="flex flex-wrap gap-1.5">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-10 w-20 rounded-full" />
            ))}
          </div>
          <div className="hidden gap-1.5 sm:flex">
            <Skeleton className="h-9 w-24 rounded-full" />
            <Skeleton className="h-9 w-24 rounded-full" />
          </div>
        </div>
      ) : null}

      {/* Row 1: Hero + Right Consignment/Payment Stack */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="flex flex-col justify-between gap-5 rounded-3xl border border-border bg-surface p-6 lg:col-span-8">
          <div className="flex items-start justify-between gap-4">
            <div className="flex-1 space-y-3">
              <Skeleton className="h-6 w-36 rounded-full" />
              <Skeleton className="h-10 w-48 rounded-xl" />
              <Skeleton className="h-4 w-72 max-w-full rounded-lg" />
            </div>
            <Skeleton className="hidden h-36 w-40 rounded-2xl sm:block" />
          </div>
          <div className="grid grid-cols-1 gap-3 border-t border-border-subtle pt-4 sm:grid-cols-3">
            <Skeleton className="h-20 rounded-2xl" />
            <Skeleton className="h-20 rounded-2xl" />
            <Skeleton className="h-20 rounded-2xl" />
          </div>
        </div>

        <div className="flex flex-col gap-5 lg:col-span-4">
          <div className="flex-1 space-y-3 rounded-3xl border border-border bg-surface p-5">
            <div className="flex items-center justify-between">
              <Skeleton className="h-10 w-10 rounded-2xl" />
              <Skeleton className="h-6 w-20 rounded-full" />
            </div>
            <Skeleton className="h-3.5 w-44 rounded-lg" />
            <Skeleton className="h-8 w-32 rounded-xl" />
            <Skeleton className="h-3.5 w-52 max-w-full rounded-lg" />
          </div>
          <div className="flex items-center justify-between rounded-3xl border border-border bg-surface p-5">
            <div className="flex items-center gap-2.5">
              <Skeleton className="h-9 w-9 rounded-2xl" />
              <div className="space-y-1.5">
                <Skeleton className="h-3.5 w-28 rounded-lg" />
                <Skeleton className="h-3 w-36 rounded-lg" />
              </div>
            </div>
            <Skeleton className="h-6 w-16 rounded-full" />
          </div>
        </div>
      </div>

      {/* Row 2: 4 KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="space-y-3 rounded-3xl border border-border bg-surface p-5">
            <div className="flex items-center justify-between">
              <Skeleton className="h-3.5 w-28 rounded-lg" />
              <Skeleton className="h-8 w-8 rounded-xl" />
            </div>
            <Skeleton className="h-8 w-24 rounded-xl" />
            <Skeleton className="h-3.5 w-40 max-w-full rounded-lg" />
            <div className="border-t border-border-subtle pt-2.5">
              <Skeleton className="h-5 w-24 rounded-full" />
            </div>
          </div>
        ))}
      </div>

      {/* Row 3: Charts */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="space-y-4 rounded-3xl border border-border bg-surface p-5 lg:col-span-5">
          <Skeleton className="h-5 w-44 rounded-lg" />
          <div className="flex items-center gap-4">
            <Skeleton className="h-32 w-32 shrink-0 rounded-full" />
            <div className="flex-1 space-y-2.5">
              <Skeleton className="h-10 w-full rounded-2xl" />
              <Skeleton className="h-10 w-full rounded-2xl" />
            </div>
          </div>
          <Skeleton className="h-4 w-full rounded-full" />
        </div>
        <div className="space-y-4 rounded-3xl border border-border bg-surface p-5 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Skeleton className="h-5 w-48 rounded-lg" />
            <Skeleton className="h-9 w-56 rounded-full" />
          </div>
          <Skeleton className="h-12 w-full rounded-2xl" />
          <Skeleton className="h-12 w-full rounded-2xl" />
          <Skeleton className="h-12 w-full rounded-2xl" />
        </div>
      </div>

      {/* Row 4: Urgent FEFO & Notifications */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Skeleton className="h-52 rounded-3xl lg:col-span-7" />
        <Skeleton className="h-52 rounded-3xl lg:col-span-5" />
      </div>
      <span className="sr-only">Memuat ringkasan dashboard...</span>
    </div>
  );
}

export function PosCatalogSkeleton({ count = 6 }: { count?: number }) {
  return (
    <div
      role="status"
      aria-label="Memuat katalog produk..."
      className="grid grid-cols-1 gap-2.5 sm:grid-cols-2"
    >
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="flex items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle/60 p-3.5"
        >
          <div className="min-w-0 flex-1 space-y-2">
            <Skeleton className="h-4 w-3/4 rounded-lg" />
            <Skeleton className="h-3.5 w-1/2 rounded-lg" />
          </div>
          <Skeleton className="h-9 w-20 shrink-0 rounded-full" />
        </div>
      ))}
      <span className="sr-only">Memuat katalog produk...</span>
    </div>
  );
}

export function PosSkeleton() {
  return (
    <div role="status" aria-label="Memuat Point of Sale..." className="flex flex-col gap-5">
      <div className="space-y-2 border-b border-border pb-5">
        <Skeleton className="h-3.5 w-32 rounded-full" />
        <Skeleton className="h-7 w-64 rounded-xl" />
        <Skeleton className="h-4 w-96 max-w-full rounded-lg" />
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {Array.from({ length: 3 }).map((_, idx) => (
          <div key={idx} className="space-y-2 rounded-3xl border border-border bg-surface p-4">
            <Skeleton className="h-3.5 w-36 rounded-lg" />
            <Skeleton className="h-7 w-28 rounded-xl" />
            <Skeleton className="h-3 w-44 max-w-full rounded-lg" />
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-stretch">
        <div className="flex flex-col gap-5 lg:col-span-7">
          <Skeleton className="h-36 rounded-3xl" />
          <div className="flex-1 space-y-4 rounded-3xl border border-border bg-surface p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Skeleton className="h-5 w-48 rounded-lg" />
              <Skeleton className="h-10 w-56 rounded-2xl" />
            </div>
            <PosCatalogSkeleton count={6} />
          </div>
        </div>
        <div className="flex flex-col gap-5 lg:col-span-5">
          <div className="space-y-4 rounded-3xl border border-border bg-surface p-5">
            <Skeleton className="h-5 w-40 rounded-lg" />
            <Skeleton className="h-24 rounded-2xl" />
            <Skeleton className="h-14 rounded-2xl" />
            <Skeleton className="h-11 rounded-full" />
          </div>
          <div className="flex-1 space-y-3 rounded-3xl border border-border bg-surface p-5">
            <Skeleton className="h-5 w-36 rounded-lg" />
            <Skeleton className="h-11 rounded-xl" />
            <Skeleton className="h-11 rounded-xl" />
            <Skeleton className="h-11 rounded-xl" />
          </div>
        </div>
      </div>
      <span className="sr-only">Memuat Point of Sale...</span>
    </div>
  );
}

export function TableModuleSkeleton({
  kpiCount = 3,
  rows = 5,
  className,
}: {
  kpiCount?: number;
  rows?: number;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-label="Memuat data halaman..."
      className={cn("flex flex-col gap-5", className)}
    >
      <div className="flex flex-col gap-3 border-b border-border pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-2">
          <Skeleton className="h-3.5 w-28 rounded-full" />
          <Skeleton className="h-7 w-56 rounded-xl" />
          <Skeleton className="h-4 w-72 max-w-full rounded-lg" />
        </div>
        <Skeleton className="h-9 w-32 rounded-full" />
      </div>

      {kpiCount > 0 ? (
        <div
          className={cn(
            "grid gap-3",
            kpiCount === 4 ? "grid-cols-2 sm:grid-cols-4" : "grid-cols-1 gap-4 sm:grid-cols-3",
          )}
        >
          {Array.from({ length: kpiCount }).map((_, i) => (
            <div key={i} className="space-y-2.5 rounded-3xl border border-border bg-surface p-4">
              <Skeleton className="h-3.5 w-28 rounded-lg" />
              <Skeleton className="h-7 w-24 rounded-xl" />
              <Skeleton className="h-3 w-36 rounded-lg" />
            </div>
          ))}
        </div>
      ) : null}

      <div className="flex flex-wrap gap-2 rounded-3xl border border-border bg-surface p-3.5">
        <Skeleton className="h-10 w-56 rounded-2xl" />
        <Skeleton className="h-10 w-40 rounded-2xl" />
      </div>

      <div className="overflow-hidden rounded-3xl border border-border bg-surface">
        <div className="border-b border-border bg-surface-subtle/80 px-4 py-3.5">
          <Skeleton className="h-3.5 w-full max-w-xl rounded-lg" />
        </div>
        <div className="divide-y divide-border-subtle">
          {Array.from({ length: rows }).map((_, r) => (
            <div key={r} className="flex items-center justify-between gap-4 px-4 py-4">
              <Skeleton className="h-4 w-1/3 rounded-lg" />
              <Skeleton className="h-4 w-1/4 rounded-lg" />
              <Skeleton className="h-6 w-20 rounded-full" />
            </div>
          ))}
        </div>
      </div>
      <span className="sr-only">Memuat data halaman...</span>
    </div>
  );
}

export function OcrWorkspaceSkeleton() {
  return (
    <div role="status" aria-label="Memuat Scan Nota OCR..." className="flex flex-col gap-5">
      <div className="space-y-2 border-b border-border pb-5">
        <Skeleton className="h-3.5 w-28 rounded-full" />
        <Skeleton className="h-7 w-56 rounded-xl" />
      </div>
      <div className="grid grid-cols-1 gap-5 rounded-3xl border border-border bg-surface p-5 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-7">
          <Skeleton className="h-5 w-48 rounded-lg" />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Skeleton className="h-11 rounded-2xl" />
            <Skeleton className="h-11 rounded-2xl" />
          </div>
          <div className="flex gap-2 pt-1">
            <Skeleton className="h-10 w-36 rounded-full" />
            <Skeleton className="h-10 w-32 rounded-full" />
          </div>
        </div>
        <Skeleton className="h-44 rounded-2xl lg:col-span-5" />
      </div>
      <TableModuleSkeleton kpiCount={0} rows={4} />
      <span className="sr-only">Memuat Scan Nota OCR...</span>
    </div>
  );
}

export function ReportsSkeleton({ includeHeader = true }: { includeHeader?: boolean }) {
  return (
    <div role="status" aria-label="Memuat Laporan Keuangan..." className="flex flex-col gap-5">
      {includeHeader ? (
        <>
          <div className="space-y-2 border-b border-border pb-5">
            <Skeleton className="h-3.5 w-28 rounded-full" />
            <Skeleton className="h-7 w-60 rounded-xl" />
          </div>
          <div className="flex gap-2">
            <Skeleton className="h-10 w-32 rounded-full" />
            <Skeleton className="h-10 w-32 rounded-full" />
            <Skeleton className="h-10 w-32 rounded-full" />
          </div>
        </>
      ) : null}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-24 rounded-2xl" />
        ))}
      </div>
      <Skeleton className="h-48 rounded-3xl" />
      <Skeleton className="h-60 rounded-3xl" />
      <span className="sr-only">Memuat Laporan Keuangan...</span>
    </div>
  );
}

export function SupplierPortalSkeleton() {
  return (
    <div role="status" aria-label="Memuat Portal Pemasok..." className="flex flex-col gap-5">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Skeleton className="h-36 rounded-3xl lg:col-span-6" />
        <Skeleton className="h-36 rounded-3xl lg:col-span-3" />
        <Skeleton className="h-36 rounded-3xl lg:col-span-3" />
      </div>
      <div className="space-y-3 rounded-3xl border border-border bg-surface p-5">
        <Skeleton className="h-5 w-56 rounded-lg" />
        <Skeleton className="h-12 w-full rounded-2xl" />
        <Skeleton className="h-12 w-full rounded-2xl" />
      </div>
      <div className="space-y-3 rounded-3xl border border-border bg-surface p-5">
        <Skeleton className="h-5 w-64 rounded-lg" />
        <Skeleton className="h-24 w-full rounded-2xl" />
      </div>
      <span className="sr-only">Memuat Portal Pemasok...</span>
    </div>
  );
}
