"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  FileWarning,
  Layers,
  Tag,
  Wallet,
} from "lucide-react";
import { cn } from "@/lib/utils/cn";
import type { DataQualityWarning } from "@/types/dashboard";
import { Modal } from "@/components/feedback/Overlay";
import { Badge, Button } from "@/components/ui";

interface WarningCategoryMeta {
  id: string;
  title: string;
  shortLabel: string;
  hint: string;
  action?: { label: string; href: string };
}

export interface ParsedWarningItem {
  key: string;
  code: string | null;
  label: string;
  meta: string | null;
  repeatCount: number;
  severity: string;
  rawMessage: string;
}

export interface WarningGroupSummary {
  id: string;
  title: string;
  shortLabel: string;
  hint: string;
  isBlocking: boolean;
  action?: { label: string; href: string };
  items: ParsedWarningItem[];
}

export interface DataQualitySummary {
  totalUnique: number;
  totalRaw: number;
  hasBlocking: boolean;
  groups: WarningGroupSummary[];
}

const AGREEMENT_META: WarningCategoryMeta = {
  id: "consignment_terms",
  title: "Bagi Hasil Belum Lengkap",
  shortLabel: "Bagi Hasil",
  hint: "Atur persentase pemasok atau harga setor agar hak konsinyasi terhitung.",
  action: { label: "Atur Konsinyasi", href: "/consignment" },
};

const FEFO_ALLOC_META: WarningCategoryMeta = {
  id: "batch_allocation",
  title: "Transaksi Tanpa Jejak Batch FEFO",
  shortLabel: "Batch FEFO",
  hint: "Unit terjual belum terhubung ke batch stok toko atau konsinyasi.",
  action: { label: "Cek Stok & Batch", href: "/inventory" },
};

const COST_META: WarningCategoryMeta = {
  id: "missing_cost",
  title: "Harga Modal (HPP) Belum Diisi",
  shortLabel: "HPP Produk",
  hint: "Lengkapi harga modal produk toko agar laba kotor lebih akurat.",
  action: { label: "Buka Katalog", href: "/products" },
};

const PAYMENT_META: WarningCategoryMeta = {
  id: "payment_reconciliation",
  title: "Pembayaran Perlu Rekonsiliasi",
  shortLabel: "Pembayaran",
  hint: "Status pembayaran dan catatan transaksi perlu dicocokkan ulang.",
  action: { label: "Cek Transaksi", href: "/transactions" },
};

const POLICY_META: WarningCategoryMeta = {
  id: "consignment_policy",
  title: "Aturan Konsinyasi & Settlement",
  shortLabel: "Aturan Konsinyasi",
  hint: "Periksa syarat retur, barang rusak, atau periode pelunasan pemasok.",
  action: { label: "Buka Konsinyasi", href: "/consignment" },
};

const RETURN_META: WarningCategoryMeta = {
  id: "return_unlinked",
  title: "Retur Pelanggan Belum Terhubung",
  shortLabel: "Retur Stok",
  hint: "Hubungkan retur pelanggan ke batch stok asal untuk memulihkan persediaan.",
  action: { label: "Cek Stok & Batch", href: "/inventory" },
};

const OTHER_META: WarningCategoryMeta = {
  id: "other",
  title: "Catatan Data Lainnya",
  shortLabel: "Data Lain",
  hint: "Periksa kelengkapan catatan operasional berikut.",
};

const CODE_TO_META: Record<string, WarningCategoryMeta> = {
  UNRESOLVED_AGREEMENT_TERMS: AGREEMENT_META,
  MISSING_CONSIGNMENT_AGREEMENT: AGREEMENT_META,
  AGREEMENT_OUT_OF_EFFECTIVE_RANGE: AGREEMENT_META,
  MISSING_SALE_STOCK_ALLOCATION: FEFO_ALLOC_META,
  MANUAL_STOCK_RECONCILIATION_REQUIRED: FEFO_ALLOC_META,
  CONSIGNMENT_BATCH_MISSING_SUPPLIER: FEFO_ALLOC_META,
  MISSING_STORE_OWNED_UNIT_COST: COST_META,
  PAYMENT_STATUS_MISMATCH: PAYMENT_META,
  MISSING_PAYMENT_RECORD: PAYMENT_META,
  PAYMENT_RECONCILIATION_REQUIRED: PAYMENT_META,
  UNSPECIFIED_CONSIGNMENT_RETURN_POLICY: POLICY_META,
  UNSPECIFIED_CONSIGNMENT_DAMAGE_POLICY: POLICY_META,
  PRIOR_STATEMENT_ALREADY_SETTLED: POLICY_META,
  STORE_OWNED_CUSTOMER_RETURN_UNLINKED: RETURN_META,
};

function CategoryIcon({ categoryId }: { categoryId: string }) {
  switch (categoryId) {
    case "consignment_terms":
    case "consignment_policy":
      return <FileWarning className="h-4 w-4" aria-hidden="true" />;
    case "batch_allocation":
    case "return_unlinked":
      return <Layers className="h-4 w-4" aria-hidden="true" />;
    case "missing_cost":
      return <Tag className="h-4 w-4" aria-hidden="true" />;
    case "payment_reconciliation":
      return <Wallet className="h-4 w-4" aria-hidden="true" />;
    default:
      return <AlertTriangle className="h-4 w-4" aria-hidden="true" />;
  }
}

/**
 * Extracts concise structured fields from verbose backend warning sentences so users can scan
 * affected agreements, products, and quantities immediately without reading long paragraphs.
 */
function extractWarningItem(raw: DataQualityWarning, repeatCount: number): ParsedWarningItem {
  const msg = raw.message.trim();

  // Pattern 1: "Perjanjian AGR-DEMO-2026-01 (UMKM Bakpia Bu Sari): ..."
  const agrMatch = msg.match(/^Perjanjian\s+([A-Z0-9-]+)\s+\(([^)]+)\)\s*:/i);
  if (agrMatch) {
    return {
      key: `${raw.code}::${msg}`,
      code: agrMatch[1],
      label: agrMatch[2],
      meta: "Skema bagi hasil kosong",
      repeatCount,
      severity: raw.severity,
      rawMessage: msg,
    };
  }

  // Pattern 2: "Transaksi KUL-DEMO-2026-025 produk 'Paket Sate Taichan' memiliki 2 unit ..."
  const txMatch = msg.match(
    /^Transaksi\s+([A-Z0-9-]+)\s+produk\s+['"]([^'"]+)['"]\s+memiliki\s+(\d+)\s+unit/i,
  );
  if (txMatch) {
    return {
      key: `${raw.code}::${msg}`,
      code: txMatch[1],
      label: txMatch[2],
      meta: `${txMatch[3]} unit`,
      repeatCount,
      severity: raw.severity,
      rawMessage: msg,
    };
  }

  // Pattern 3: Generic quoted product/supplier or colon-headed sentence
  const colonIdx = msg.indexOf(":");
  const label =
    colonIdx > 0 && colonIdx <= 64
      ? msg.slice(0, colonIdx).trim()
      : msg.length > 88
        ? `${msg.slice(0, 85).trimEnd()}...`
        : msg;

  return {
    key: `${raw.code}::${msg}`,
    code: null,
    label,
    meta:
      raw.affected_count !== undefined && raw.affected_count !== null
        ? `${raw.affected_count} item`
        : null,
    repeatCount,
    severity: raw.severity,
    rawMessage: msg,
  };
}

/**
 * Deduplicates identical warnings and groups them into clean operational categories.
 */
export function summarizeDataQualityWarnings(
  warnings: DataQualityWarning[],
): DataQualitySummary {
  if (!warnings || warnings.length === 0) {
    return { totalUnique: 0, totalRaw: 0, hasBlocking: false, groups: [] };
  }

  const deduped = new Map<string, { warning: DataQualityWarning; count: number }>();
  for (const w of warnings) {
    const key = `${w.code}::${w.message.trim()}`;
    const existing = deduped.get(key);
    if (existing) {
      existing.count += 1;
      if (w.severity === "blocking") {
        existing.warning = { ...existing.warning, severity: "blocking" };
      }
    } else {
      deduped.set(key, { warning: w, count: 1 });
    }
  }

  const groupMap = new Map<string, WarningGroupSummary>();
  let hasBlocking = false;

  for (const { warning, count } of deduped.values()) {
    const meta = CODE_TO_META[warning.code] ?? OTHER_META;
    const isBlocking = warning.severity === "blocking";
    if (isBlocking) {
      hasBlocking = true;
    }

    let group = groupMap.get(meta.id);
    if (!group) {
      group = {
        id: meta.id,
        title: meta.title,
        shortLabel: meta.shortLabel,
        hint: meta.hint,
        isBlocking,
        action: meta.action,
        items: [],
      };
      groupMap.set(meta.id, group);
    } else if (isBlocking) {
      group.isBlocking = true;
    }

    group.items.push(extractWarningItem(warning, count));
  }

  const groups = Array.from(groupMap.values()).sort(
    (a, b) => Number(b.isBlocking) - Number(a.isBlocking) || b.items.length - a.items.length,
  );

  return {
    totalUnique: deduped.size,
    totalRaw: warnings.length,
    hasBlocking,
    groups,
  };
}

export interface DataQualityWarningTriggerProps {
  warnings: DataQualityWarning[] | null | undefined;
  label?: string;
  className?: string;
}

const DEFAULT_VISIBLE_ROWS = 4;

/**
 * Compact warning trigger pill that replaces verbose inline text walls and opens a smoothly
 * animated, grouped popup dialog with deduplicated, scannable action items.
 */
export function DataQualityWarningTrigger({
  warnings,
  label = "Peringatan Data",
  className,
}: DataQualityWarningTriggerProps) {
  const [open, setOpen] = React.useState(false);
  const [activeGroupId, setActiveGroupId] = React.useState<string>("all");
  const [expandedGroups, setExpandedGroups] = React.useState<Record<string, boolean>>({});
  const [rawOpenGroups, setRawOpenGroups] = React.useState<Record<string, boolean>>({});

  const summary = React.useMemo(
    () => summarizeDataQualityWarnings(warnings ?? []),
    [warnings],
  );

  React.useEffect(() => {
    if (!open) {
      setActiveGroupId("all");
      setExpandedGroups({});
      setRawOpenGroups({});
    }
  }, [open]);

  if (summary.totalUnique === 0) {
    return null;
  }

  const visibleGroups =
    activeGroupId === "all"
      ? summary.groups
      : summary.groups.filter((g) => g.id === activeGroupId);

  const toggleGroupRows = (groupId: string) => {
    setExpandedGroups((prev) => ({ ...prev, [groupId]: !prev[groupId] }));
  };

  const toggleGroupRaw = (groupId: string) => {
    setRawOpenGroups((prev) => ({ ...prev, [groupId]: !prev[groupId] }));
  };

  return (
    <>
      <div className={cn("flex flex-wrap items-center gap-2", className)}>
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="dialog"
          aria-expanded={open}
          className={cn(
            "group inline-flex w-full cursor-pointer items-center justify-between gap-3 rounded-2xl border-2 border-warning-border bg-warning-soft px-3.5 py-2.5 text-left shadow-xs sm:w-auto sm:rounded-full",
            "transition-[transform,box-shadow,background-color,border-color] duration-150 ease-[var(--ease-spring-soft)]",
            "hover:-translate-y-0.5 hover:border-secondary-border-strong hover:shadow-sm active:scale-[0.99]",
          )}
        >
          <span className="flex min-w-0 items-center gap-2.5">
            <span className="relative inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border-2 border-warning-border bg-surface text-warning">
              <AlertTriangle className="h-4 w-4" aria-hidden="true" />
              <span
                aria-hidden="true"
                className="absolute -top-0.5 -right-0.5 h-2.5 w-2.5 rounded-full bg-secondary ring-2 ring-surface motion-safe:animate-pulse"
              />
            </span>
            <span className="min-w-0">
              <span className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs font-bold text-text-primary sm:text-sm">{label}</span>
                <span className="inline-flex items-center rounded-full border border-warning-border bg-surface px-2 py-0.5 text-[11px] font-bold tabular-nums text-warning">
                  {summary.totalUnique}
                </span>
                {summary.groups.slice(0, 2).map((grp) => (
                  <span
                    key={grp.id}
                    className="hidden items-center rounded-full border border-border bg-surface/90 px-2 py-0.5 text-[11px] font-medium text-text-secondary md:inline-flex"
                  >
                    {grp.shortLabel} ({grp.items.length})
                  </span>
                ))}
              </span>
            </span>
          </span>

          <span className="inline-flex shrink-0 items-center gap-1 rounded-full border-2 border-secondary-outline bg-surface px-2.5 py-1 text-[11px] font-bold text-on-secondary-container transition-colors group-hover:bg-secondary group-hover:text-secondary-foreground">
            <span>Lihat Detail</span>
            <ArrowRight
              className="h-3.5 w-3.5 transition-transform duration-150 group-hover:translate-x-0.5"
              aria-hidden="true"
            />
          </span>
        </button>
      </div>

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        size="lg"
        title="Peringatan Kelengkapan Data"
        description={`${summary.totalUnique} temuan unik dalam ${summary.groups.length} kategori — klik tautan kartu untuk menindaklanjuti.`}
        footer={
          <Button variant="primary" size="sm" onClick={() => setOpen(false)}>
            Mengerti
          </Button>
        }
      >
        <div className="space-y-4">
          {summary.groups.length > 1 ? (
            <div
              role="tablist"
              aria-label="Saring kategori peringatan"
              className="flex flex-wrap items-center gap-1.5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeGroupId === "all"}
                onClick={() => setActiveGroupId("all")}
                className={cn(
                  "cursor-pointer rounded-full border-2 px-3 py-1 text-xs font-semibold transition-colors",
                  activeGroupId === "all"
                    ? "border-primary-outline bg-primary text-primary-foreground"
                    : "border-border bg-surface-subtle text-text-secondary hover:border-primary hover:text-primary",
                )}
              >
                Semua ({summary.totalUnique})
              </button>
              {summary.groups.map((grp) => {
                const active = activeGroupId === grp.id;
                return (
                  <button
                    key={grp.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setActiveGroupId(grp.id)}
                    className={cn(
                      "cursor-pointer rounded-full border-2 px-3 py-1 text-xs font-semibold transition-colors",
                      active
                        ? "border-primary-outline bg-primary text-primary-foreground"
                        : "border-border bg-surface-subtle text-text-secondary hover:border-primary hover:text-primary",
                    )}
                  >
                    {grp.shortLabel} ({grp.items.length})
                  </button>
                );
              })}
            </div>
          ) : null}

          <div className="space-y-3">
            {visibleGroups.map((grp, idx) => {
              const isExpanded = Boolean(expandedGroups[grp.id]);
              const showRaw = Boolean(rawOpenGroups[grp.id]);
              const shownItems = isExpanded
                ? grp.items
                : grp.items.slice(0, DEFAULT_VISIBLE_ROWS);
              const hiddenCount = Math.max(0, grp.items.length - DEFAULT_VISIBLE_ROWS);

              return (
                <section
                  key={grp.id}
                  aria-label={grp.title}
                  className="animate-card-enter rounded-2xl border-2 border-border bg-surface p-4 shadow-xs"
                  style={{ animationDelay: `${idx * 45}ms` }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2.5">
                    <div className="flex min-w-0 items-start gap-2.5">
                      <span
                        className={cn(
                          "mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border",
                          grp.isBlocking
                            ? "border-danger-border bg-danger-soft text-danger"
                            : "border-warning-border bg-warning-soft text-warning",
                        )}
                      >
                        <CategoryIcon categoryId={grp.id} />
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <h3 className="text-sm font-bold text-text-primary">{grp.title}</h3>
                          <Badge tone={grp.isBlocking ? "danger" : "warning"}>
                            {grp.isBlocking ? "Perlu Tindakan" : "Catatan"}
                          </Badge>
                          <span className="rounded-full border border-border bg-surface-subtle px-2 py-0.5 text-[11px] font-bold tabular-nums text-text-secondary">
                            {grp.items.length} item
                          </span>
                        </div>
                        <p className="mt-0.5 text-xs text-text-secondary">{grp.hint}</p>
                      </div>
                    </div>

                    {grp.action ? (
                      <Link
                        href={grp.action.href}
                        onClick={() => setOpen(false)}
                        className="inline-flex min-h-8 shrink-0 items-center gap-1 rounded-full border-2 border-primary-outline bg-primary px-3 text-xs font-semibold text-primary-foreground transition-transform hover:-translate-y-0.5"
                      >
                        <span>{grp.action.label}</span>
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </Link>
                    ) : null}
                  </div>

                  <ul className="mt-3 divide-y divide-border-subtle overflow-hidden rounded-xl border border-border-subtle bg-surface-subtle/60">
                    {shownItems.map((item) => (
                      <li
                        key={item.key}
                        className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                      >
                        <div className="flex min-w-0 items-center gap-2">
                          {item.code ? (
                            <span className="shrink-0 rounded-md border border-border bg-surface px-1.5 py-0.5 font-mono text-[11px] font-bold text-text-primary">
                              {item.code}
                            </span>
                          ) : null}
                          <span className="truncate font-semibold text-text-primary">
                            {item.label}
                          </span>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          {item.meta ? (
                            <span className="rounded-full border border-border-subtle bg-surface px-2 py-0.5 text-[11px] font-semibold tabular-nums text-text-secondary">
                              {item.meta}
                            </span>
                          ) : null}
                          {item.repeatCount > 1 ? (
                            <span className="rounded-full bg-warning-soft px-1.5 py-0.5 text-[10px] font-bold tabular-nums text-warning">
                              &times;{item.repeatCount}
                            </span>
                          ) : null}
                        </div>
                      </li>
                    ))}
                  </ul>

                  <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
                    {hiddenCount > 0 ? (
                      <button
                        type="button"
                        onClick={() => toggleGroupRows(grp.id)}
                        className="inline-flex cursor-pointer items-center gap-1 text-xs font-semibold text-primary hover:underline"
                      >
                        {isExpanded ? (
                          <>
                            <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                            Ringkas daftar
                          </>
                        ) : (
                          <>
                            <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                            Tampilkan {hiddenCount} lainnya
                          </>
                        )}
                      </button>
                    ) : (
                      <span />
                    )}

                    <button
                      type="button"
                      onClick={() => toggleGroupRaw(grp.id)}
                      className="cursor-pointer text-[11px] font-medium text-text-muted hover:text-text-primary hover:underline"
                    >
                      {showRaw ? "Sembunyikan catatan asli" : "Lihat catatan asli"}
                    </button>
                  </div>

                  {showRaw ? (
                    <div className="mt-2 space-y-1 rounded-xl border border-border-subtle bg-surface-subtle p-2.5 text-[11px] leading-relaxed text-text-secondary">
                      {grp.items.map((item) => (
                        <p key={`${item.key}-raw`}>{item.rawMessage}</p>
                      ))}
                    </div>
                  ) : null}
                </section>
              );
            })}
          </div>
        </div>
      </Modal>
    </>
  );
}
