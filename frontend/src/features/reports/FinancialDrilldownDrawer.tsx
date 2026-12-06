"use client";

import * as React from "react";
import { ChevronDown, ChevronRight, FileText, Filter, Mic, Search } from "lucide-react";
import { financialService } from "@/services";
import { formatCurrencyIDR, formatDateID, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { Drawer, EmptyState, ErrorState, InlineLoader } from "@/components/feedback";
import { Badge, Button, Input, StatusBadge } from "@/components/ui";
import type { FinancialFilterState } from "@/features/reports/FinancialFilterToolbar";
import { ApiClientError } from "@/types/api";
import type {
  ExpenseCategory,
  ExpenseItem,
  TransactionDrilldownListResponse,
  TransactionDrilldownRow,
} from "@/types/financial";

export type DrilldownTarget =
  | {
      kind: "transactions";
      title: string;
      subtitle?: string;
      bucketKey?: string;
      category?: string;
      productId?: string;
      paymentMethod?: string;
      supplierId?: string;
      stockSource?: "store_owned" | "consignment";
      txStatus?: string;
      applyFilterPatch?: Partial<FinancialFilterState>;
    }
  | {
      kind: "expenses";
      title: string;
      subtitle?: string;
      expenseCategory?: ExpenseCategory;
      periodStart: string;
      periodEnd: string;
    };

export interface FinancialDrilldownDrawerProps {
  target: DrilldownTarget | null;
  baseFilters: FinancialFilterState;
  onClose: () => void;
  onApplyGlobalFilter?: (patch: Partial<FinancialFilterState>) => void;
}

const EXP_CAT_LABELS: Record<string, string> = {
  utilities: "Listrik / Air / Internet",
  packaging: "Kemasan & Kantong",
  supplies: "Perlengkapan Toko",
  rent: "Sewa Tempat",
  transport: "Transportasi & Kirim",
  labor: "Tenaga Kerja",
  maintenance: "Perawatan & Perbaikan",
  marketing: "Promosi & Pemasaran",
  store_purchase: "Pembelian Stok Toko",
  other: "Lain-lain",
};

const PAGE_SIZE = 15;

export function FinancialDrilldownDrawer({
  target,
  baseFilters,
  onClose,
  onApplyGlobalFilter,
}: FinancialDrilldownDrawerProps) {
  const [searchInput, setSearchInput] = React.useState("");
  const [debouncedSearch, setDebouncedSearch] = React.useState("");
  const [offset, setOffset] = React.useState(0);
  const [expandedId, setExpandedId] = React.useState<string | null>(null);
  const [isLoading, setIsLoading] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [txData, setTxData] = React.useState<TransactionDrilldownListResponse | null>(null);
  const [expItems, setExpItems] = React.useState<ExpenseItem[]>([]);
  const [expTotalAmount, setExpTotalAmount] = React.useState("0.00");

  // Reset pagination & search whenever target changes
  React.useEffect(() => {
    setSearchInput("");
    setDebouncedSearch("");
    setOffset(0);
    setExpandedId(null);
  }, [target]);

  // Debounce search text by 200ms
  React.useEffect(() => {
    const id = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setOffset(0);
    }, 200);
    return () => window.clearTimeout(id);
  }, [searchInput]);

  const loadData = React.useCallback(async () => {
    if (!target) return;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      if (target.kind === "transactions") {
        const res = await financialService.listAnalyticsTransactions({
          mode: baseFilters.mode,
          anchor_date: baseFilters.mode === "custom" ? undefined : baseFilters.anchorDate,
          period_start: baseFilters.mode === "custom" ? baseFilters.customStart : undefined,
          period_end: baseFilters.mode === "custom" ? baseFilters.customEnd : undefined,
          monthly_granularity: baseFilters.monthlyGranularity,
          bucket_key: target.bucketKey,
          category: target.category ?? (baseFilters.category || undefined),
          product_id: target.productId ?? (baseFilters.productId || undefined),
          payment_method: target.paymentMethod ?? (baseFilters.paymentMethod || undefined),
          input_source: baseFilters.inputSource || undefined,
          stock_source: target.stockSource ?? (baseFilters.stockSource || undefined),
          supplier_id: target.supplierId ?? (baseFilters.supplierId || undefined),
          tx_status: target.txStatus ?? (baseFilters.txStatus || "paid"),
          search: debouncedSearch || undefined,
          sort_by: "date",
          sort_order: "desc",
          offset,
          limit: PAGE_SIZE,
        });
        setTxData(res);
      } else {
        const res = await financialService.listExpenses({
          period_start: target.periodStart,
          period_end: target.periodEnd,
          category: target.expenseCategory,
          status: "recorded",
          offset: 0,
          limit: 100,
        });
        setExpItems(res.items);
        setExpTotalAmount(res.total_recorded_amount);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError
          ? err.userMessage
          : "Gagal memuat rincian drill-down dari backend.",
      );
    } finally {
      setIsLoading(false);
    }
  }, [target, baseFilters, debouncedSearch, offset]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const filteredExpenses = React.useMemo(() => {
    if (!debouncedSearch) return expItems;
    const q = debouncedSearch.toLowerCase();
    return expItems.filter(
      (e) =>
        e.description.toLowerCase().includes(q) ||
        e.expense_number.toLowerCase().includes(q) ||
        (e.vendor_name ?? "").toLowerCase().includes(q),
    );
  }, [expItems, debouncedSearch]);

  const renderTxRow = (row: TransactionDrilldownRow) => {
    const isExpanded = expandedId === row.sale_id;
    return (
      <div
        key={row.sale_id}
        className="rounded-2xl border border-border bg-surface transition-colors hover:border-primary-border"
      >
        <button
          type="button"
          onClick={() => setExpandedId(isExpanded ? null : row.sale_id)}
          className="flex w-full items-start justify-between gap-3 p-3 text-left cursor-pointer"
        >
          <div className="flex min-w-0 items-start gap-2">
            {isExpanded ? (
              <ChevronDown className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
            ) : (
              <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-text-muted" />
            )}
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-mono text-xs font-bold text-text-primary">
                  {row.transaction_number}
                </span>
                <StatusBadge
                  tone={row.included_in_revenue ? "success" : "warning"}
                  label={row.included_in_revenue ? "Lunas • Valid" : `${row.transaction_status} (Dikecualikan)`}
                />
                {row.input_source === "voice" || row.input_source === "mixed" ? (
                  <Badge tone="info">
                    <Mic className="mr-0.5 inline h-2.5 w-2.5" />
                    {row.input_source === "voice" ? "Voice" : "Campuran"}
                  </Badge>
                ) : null}
              </div>
              <p className="mt-1 text-[11px] text-text-muted">
                {formatDateTimeID(row.timestamp)} &middot; {row.payment_method_label} &middot;{" "}
                {formatNumber(row.total_units)} unit ({row.item_count} item)
              </p>
            </div>
          </div>
          <div className="shrink-0 text-right tabular-nums">
            <p className="text-xs font-bold text-text-primary">
              {formatCurrencyIDR(row.net_sales)}
            </p>
            {Number(row.discount_amount) > 0 ? (
              <p className="text-[10px] text-text-muted">
                Diskon {formatCurrencyIDR(row.discount_amount)}
              </p>
            ) : null}
          </div>
        </button>

        {isExpanded ? (
          <div className="border-t border-border-subtle bg-surface-subtle/45 px-3.5 py-2.5 text-xs">
            <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-text-muted">
              Rincian Item Transaksi
            </p>
            <div className="flex flex-col gap-1.5">
              {row.items.map((it, idx) => (
                <div
                  key={`${row.sale_id}-${it.product_id}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border-subtle bg-surface px-2.5 py-1.5"
                >
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-text-primary">{it.product_name}</p>
                    <p className="text-[11px] text-text-muted">
                      {it.category} &middot; {formatNumber(it.quantity)} {it.unit} &times;{" "}
                      {formatCurrencyIDR(it.unit_price)}
                    </p>
                    <div className="mt-0.5 flex flex-wrap gap-1">
                      {it.store_owned_units > 0 ? (
                        <Badge tone="neutral">{it.store_owned_units} milik toko</Badge>
                      ) : null}
                      {it.consignment_units > 0 ? (
                        <Badge tone="info">{it.consignment_units} konsinyasi</Badge>
                      ) : null}
                    </div>
                  </div>
                  <span className="shrink-0 font-semibold tabular-nums text-text-primary">
                    {formatCurrencyIDR(it.net_amount)}
                  </span>
                </div>
              ))}
            </div>
            {row.supplier_names.length > 0 ? (
              <p className="mt-2 text-[11px] text-text-muted">
                Pemasok terkait:{" "}
                <strong className="text-text-secondary">{row.supplier_names.join(", ")}</strong>
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <Drawer
      open={Boolean(target)}
      onClose={onClose}
      title={target?.title ?? "Rincian Drill-Down"}
      side="right"
    >
      {target ? (
        <div className="flex flex-col gap-4">
          {target.subtitle ? (
            <p className="text-xs leading-relaxed text-text-secondary">{target.subtitle}</p>
          ) : null}

          {target.kind === "transactions" && target.applyFilterPatch && onApplyGlobalFilter ? (
            <div className="flex items-center justify-between gap-2 rounded-2xl border border-primary-border bg-primary-soft/60 px-3 py-2">
              <span className="text-xs text-text-primary">
                Ingin menyaring seluruh dashboard dengan pilihan ini?
              </span>
              <Button
                variant="primary"
                size="sm"
                leftIcon={<Filter className="h-3.5 w-3.5" />}
                onClick={() => {
                  onApplyGlobalFilter(target.applyFilterPatch!);
                  onClose();
                }}
              >
                Terapkan Filter
              </Button>
            </div>
          ) : null}

          {/* Summary chips */}
          {target.kind === "transactions" && txData ? (
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-2xl border border-border bg-surface-subtle/60 p-2.5">
                <p className="text-[10px] font-medium text-text-muted">Transaksi Valid</p>
                <p className="mt-0.5 text-sm font-bold tabular-nums text-text-primary">
                  {formatNumber(txData.filtered_verified_count)}
                </p>
              </div>
              <div className="rounded-2xl border border-border bg-surface-subtle/60 p-2.5">
                <p className="text-[10px] font-medium text-text-muted">Gross Valid</p>
                <p className="mt-0.5 truncate text-xs font-bold tabular-nums text-text-primary">
                  {formatCurrencyIDR(txData.filtered_verified_gross_sales)}
                </p>
              </div>
              <div className="rounded-2xl border border-primary-border bg-primary-soft/60 p-2.5">
                <p className="text-[10px] font-medium text-primary">Net Sales Valid</p>
                <p className="mt-0.5 truncate text-xs font-bold tabular-nums text-primary">
                  {formatCurrencyIDR(txData.filtered_verified_net_sales)}
                </p>
              </div>
            </div>
          ) : null}

          {target.kind === "expenses" ? (
            <div className="flex items-center justify-between rounded-2xl border border-warning-border bg-warning-soft/50 px-3.5 py-2.5">
              <div>
                <p className="text-[11px] font-medium text-text-secondary">
                  Total Pengeluaran Tercatat (Non-Void)
                </p>
                <p className="text-[11px] text-text-muted">
                  {formatDateID(target.periodStart)} – {formatDateID(target.periodEnd)}
                </p>
              </div>
              <p className="text-sm font-bold tabular-nums text-warning">
                {formatCurrencyIDR(expTotalAmount)}
              </p>
            </div>
          ) : null}

          <Input
            placeholder={
              target.kind === "transactions"
                ? "Cari no. transaksi, produk, kategori..."
                : "Cari deskripsi, nomor catatan, vendor..."
            }
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            leftAddon={<Search className="h-4 w-4" />}
          />

          {isLoading ? (
            <div className="py-6">
              <InlineLoader label="Memuat data aktual dari backend..." />
            </div>
          ) : errorMsg ? (
            <ErrorState
              title="Gagal memuat rincian"
              description={errorMsg}
              onRetry={() => void loadData()}
            />
          ) : target.kind === "transactions" ? (
            txData && txData.items.length > 0 ? (
              <>
                <div className="flex flex-col gap-2.5">{txData.items.map(renderTxRow)}</div>
                {txData.total > PAGE_SIZE ? (
                  <div className="flex items-center justify-between gap-2 border-t border-border-subtle pt-3 text-xs">
                    <span className="tabular-nums text-text-muted">
                      Menampilkan {offset + 1}–{Math.min(offset + PAGE_SIZE, txData.total)} dari{" "}
                      {formatNumber(txData.total)}
                    </span>
                    <div className="flex gap-1.5">
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={offset === 0}
                        onClick={() => setOffset((v) => Math.max(0, v - PAGE_SIZE))}
                      >
                        Sebelumnya
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={offset + PAGE_SIZE >= txData.total}
                        onClick={() => setOffset((v) => v + PAGE_SIZE)}
                      >
                        Berikutnya
                      </Button>
                    </div>
                  </div>
                ) : null}
              </>
            ) : (
              <EmptyState
                title="Tidak ada transaksi cocok"
                description="Tidak ditemukan transaksi aktual untuk kriteria drill-down ini."
              />
            )
          ) : filteredExpenses.length > 0 ? (
            <div className="flex flex-col gap-2">
              {filteredExpenses.map((e) => (
                <div
                  key={e.id}
                  className="flex items-start justify-between gap-3 rounded-2xl border border-border bg-surface p-3"
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <p className="truncate text-xs font-semibold text-text-primary">
                        {e.description}
                      </p>
                      {e.ocr_document_id ? (
                        <Badge tone="info">
                          <FileText className="mr-0.5 inline h-2.5 w-2.5" />
                          OCR
                        </Badge>
                      ) : null}
                    </div>
                    <p className="mt-0.5 text-[11px] text-text-muted">
                      <span className="font-mono">{e.expense_number}</span> &middot;{" "}
                      {EXP_CAT_LABELS[e.category] ?? e.category} &middot;{" "}
                      {formatDateID(e.expense_date)}
                      {e.vendor_name ? ` · ${e.vendor_name}` : ""}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs font-bold tabular-nums text-warning">
                    {formatCurrencyIDR(e.amount)}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="Belum ada pengeluaran tercatat"
              description="Tidak ada catatan pengeluaran aktif pada periode & kategori ini."
            />
          )}
        </div>
      ) : null}
    </Drawer>
  );
}
