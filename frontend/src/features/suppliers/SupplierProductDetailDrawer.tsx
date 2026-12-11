"use client";

import * as React from "react";
import {
  ArrowRight,
  Boxes,
  ClipboardCheck,
  History,
  Package,
  ReceiptText,
  ShieldAlert,
} from "lucide-react";
import { supplierService } from "@/services";
import { formatDateID, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type {
  SupplierPortalPeriodPreset,
  SupplierPortalProductDetailResponse,
  SupplierPortalProductItem,
} from "@/types/supplier";
import { Drawer, EmptyState, ErrorState, InlineLoader } from "@/components/feedback";
import { CurrencyDisplay, DateTapeLabel } from "@/components/shared";
import { Badge, StatusBadge } from "@/components/ui";

export interface SupplierProductDetailDrawerProps {
  open: boolean;
  product: SupplierPortalProductItem | null;
  period: SupplierPortalPeriodPreset;
  startDate?: string;
  endDate?: string;
  onClose: () => void;
}

const MOVEMENT_LABELS: Record<
  string,
  { label: string; tone: "success" | "info" | "warning" | "danger" | "neutral" }
> = {
  stock_in: { label: "Barang Masuk", tone: "success" },
  sale_deduction: { label: "Terjual", tone: "info" },
  supplier_return: { label: "Retur Pemasok", tone: "warning" },
  customer_return: { label: "Retur Pelanggan", tone: "neutral" },
  damaged: { label: "Rusak", tone: "danger" },
  expired: { label: "Kedaluwarsa", tone: "danger" },
  physical_correction: { label: "Koreksi Fisik", tone: "neutral" },
  stock_out: { label: "Stok Keluar", tone: "neutral" },
};

/**
 * Read-only Single-Product Consignment Lifecycle & StockMovement Ledger Drawer (Subphase 13.5 C).
 */
export function SupplierProductDetailDrawer({
  open,
  product,
  period,
  startDate,
  endDate,
  onClose,
}: SupplierProductDetailDrawerProps) {
  const [detail, setDetail] = React.useState<SupplierPortalProductDetailResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const loadDetail = React.useCallback(async () => {
    if (!open || !product) return;
    setIsLoading(true);
    setError(null);
    try {
      const res = await supplierService.getMyProductDetail(product.product_id, {
        period,
        ...(period === "custom" && startDate && endDate
          ? { start_date: startDate, end_date: endDate }
          : {}),
      });
      setDetail(res);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.userMessage
          : "Detail pelacakan produk belum dapat dimuat.",
      );
    } finally {
      setIsLoading(false);
    }
  }, [open, product, period, startDate, endDate]);

  React.useEffect(() => {
    if (!open) {
      setDetail(null);
      setError(null);
      return;
    }
    void loadDetail();
  }, [open, loadDetail]);

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={product ? product.product_name : "Detail Produk Konsinyasi"}
      side="right"
    >
      {product ? (
        <p className="mb-4 text-xs text-text-muted">
          {product.category} &middot; Satuan {product.unit} &middot; Akses baca-saja (read-only)
        </p>
      ) : null}
      {isLoading ? (
        <div className="flex min-h-[12rem] items-center justify-center">
          <InlineLoader label="Memuat jejak stok dan batch produk..." />
        </div>
      ) : error ? (
        <ErrorState
          title="Gagal memuat detail produk"
          description={error}
          onRetry={() => void loadDetail()}
        />
      ) : detail ? (
        <div className="flex flex-col gap-5">
          {/* 1. Product Lifecycle Flow (Subphase 13.5 A) */}
          <section aria-label="Alur siklus produk">
            <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-text-muted">
              <Package className="h-3.5 w-3.5" aria-hidden="true" />
              Siklus Barang Konsinyasi (Total Kumulatif)
            </h3>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div className="rounded-2xl border border-border bg-surface-subtle p-3">
                <p className="text-[11px] font-medium text-text-muted">1. Diterima</p>
                <p className="mt-1 text-lg font-bold tabular-nums text-text-primary">
                  {formatNumber(detail.lifecycle.received_total)} {detail.product.unit}
                </p>
              </div>
              <div className="rounded-2xl border border-primary-border/60 bg-primary-soft/50 p-3">
                <p className="text-[11px] font-medium text-on-primary-container">2. Tersedia</p>
                <p className="mt-1 text-lg font-bold tabular-nums text-text-primary">
                  {formatNumber(detail.lifecycle.available_active)} {detail.product.unit}
                </p>
              </div>
              <div className="rounded-2xl border border-success/35 bg-success/10 p-3">
                <p className="text-[11px] font-medium text-success">3. Terjual</p>
                <p className="mt-1 text-lg font-bold tabular-nums text-text-primary">
                  {formatNumber(detail.lifecycle.sold_total)} {detail.product.unit}
                </p>
              </div>
              <div className="rounded-2xl border border-secondary-border bg-secondary-container/50 p-3">
                <p className="text-[11px] font-medium text-on-secondary-container">
                  Retur / Rusak
                </p>
                <p className="mt-1 text-lg font-bold tabular-nums text-text-primary">
                  {formatNumber(
                    detail.lifecycle.returned_total +
                      detail.lifecycle.damaged_total +
                      detail.lifecycle.expired_total,
                  )}{" "}
                  {detail.product.unit}
                </p>
                <p className="text-[10px] text-text-muted">
                  Rtr {detail.lifecycle.returned_total} · Rsk {detail.lifecycle.damaged_total} ·
                  Exp {detail.lifecycle.expired_total}
                </p>
              </div>
            </div>
            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-surface px-3.5 py-2.5 text-xs">
              <span className="inline-flex items-center gap-1.5 text-text-secondary">
                <span>Diterima</span>
                <ArrowRight className="h-3 w-3 text-text-muted" />
                <span>Tersedia</span>
                <ArrowRight className="h-3 w-3 text-text-muted" />
                <span>Terjual / Retur / Rusak</span>
                <ArrowRight className="h-3 w-3 text-text-muted" />
                <span className="font-semibold text-text-primary">Rekapitulasi</span>
              </span>
              <span className="font-semibold text-text-primary">
                Est. Hak Periode Ini:{" "}
                <CurrencyDisplay amount={detail.product.estimated_entitlement_in_period} />
              </span>
            </div>
          </section>

          {/* 2. Batch & Expiry Tracking */}
          <section aria-label="Daftar batch dan kedaluwarsa">
            <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-text-muted">
              <Boxes className="h-3.5 w-3.5" aria-hidden="true" />
              Daftar Batch ({detail.batches.length})
            </h3>
            {detail.batches.length === 0 ? (
              <EmptyState
                title="Belum ada batch tercatat"
                description="Batch stok akan muncul setelah penerimaan konsinyasi diposting ke inventori."
              />
            ) : (
              <div className="flex flex-col gap-2">
                {detail.batches.map((b) => (
                  <div
                    key={b.id}
                    className="rounded-2xl border border-border bg-surface p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-text-primary">
                          {b.batch_code}
                        </span>
                        {b.receipt_number ? (
                          <Badge tone="neutral">{b.receipt_number}</Badge>
                        ) : null}
                      </div>
                      <DateTapeLabel
                        expiryDate={b.expiry_date}
                        expirationStatus={b.expiration_status}
                      />
                    </div>
                    <div className="mt-2 grid grid-cols-5 gap-1.5 text-center tabular-nums">
                      <div className="rounded-lg bg-surface-subtle py-1">
                        <p className="text-[10px] text-text-muted">Masuk</p>
                        <p className="font-semibold">{formatNumber(b.initial_quantity)}</p>
                      </div>
                      <div className="rounded-lg bg-surface-subtle py-1">
                        <p className="text-[10px] text-text-muted">Terjual</p>
                        <p className="font-semibold text-success">
                          {formatNumber(b.sold_quantity)}
                        </p>
                      </div>
                      <div className="rounded-lg bg-primary-soft/60 py-1">
                        <p className="text-[10px] text-text-muted">Sisa</p>
                        <p className="font-bold text-text-primary">
                          {formatNumber(b.remaining_quantity)}
                        </p>
                      </div>
                      <div className="rounded-lg bg-surface-subtle py-1">
                        <p className="text-[10px] text-text-muted">Retur</p>
                        <p className="font-semibold">{formatNumber(b.returned_quantity)}</p>
                      </div>
                      <div className="rounded-lg bg-surface-subtle py-1">
                        <p className="text-[10px] text-text-muted">Rusak</p>
                        <p className="font-semibold text-danger">
                          {formatNumber(b.damaged_quantity)}
                        </p>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 3. Own Sales History in Period */}
          <section aria-label="Riwayat penjualan produk periode ini">
            <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-text-muted">
              <ReceiptText className="h-3.5 w-3.5" aria-hidden="true" />
              Penjualan Terverifikasi ({formatDateID(detail.period_start)} –{" "}
              {formatDateID(detail.period_end)})
            </h3>
            {detail.sales_history.length === 0 ? (
              <p className="rounded-2xl border border-dashed border-border p-3.5 text-center text-xs text-text-muted">
                Belum ada penjualan lunas terverifikasi untuk produk ini pada periode terpilih.
              </p>
            ) : (
              <div className="divide-y divide-border rounded-2xl border border-border bg-surface">
                {detail.sales_history.map((line) => (
                  <div
                    key={line.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-text-primary">
                        {formatNumber(line.quantity)} {detail.product.unit} &times;{" "}
                        <CurrencyDisplay amount={line.unit_sale_price} />
                      </p>
                      <p className="text-[11px] text-text-muted">
                        {line.sold_at ? formatDateTimeID(line.sold_at) : "-"}
                        {line.batch_code ? ` · ${line.batch_code}` : ""}
                        {line.transaction_number ? ` · ${line.transaction_number}` : ""}
                      </p>
                    </div>
                    <div className="text-right tabular-nums">
                      <p className="font-semibold text-text-primary">
                        Hak: <CurrencyDisplay amount={line.supplier_share_amount} />
                      </p>
                      <p className="text-[11px] text-text-muted">
                        Bersih: <CurrencyDisplay amount={line.net_amount} />
                        {line.supplier_rate_pct
                          ? ` (${Number(line.supplier_rate_pct)}%)`
                          : ""}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 4. Confirmed Consignment Receipts */}
          <section aria-label="Riwayat penerimaan barang">
            <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-text-muted">
              <ClipboardCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Bukti Titipan Terkonfirmasi ({detail.receipts.length})
            </h3>
            {detail.receipts.length === 0 ? (
              <p className="rounded-2xl border border-dashed border-border p-3.5 text-center text-xs text-text-muted">
                Belum ada berita acara penerimaan terkonfirmasi untuk produk ini.
              </p>
            ) : (
              <div className="flex flex-col gap-2">
                {detail.receipts.map((rec) => (
                  <div
                    key={rec.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle px-3.5 py-2.5 text-xs"
                  >
                    <div>
                      <p className="font-mono font-bold text-text-primary">{rec.receipt_number}</p>
                      <p className="text-[11px] text-text-muted">
                        Diterima {formatDateTimeID(rec.received_at)}
                        {rec.agreement_number ? ` · ${rec.agreement_number}` : ""}
                      </p>
                    </div>
                    <Badge tone="success">
                      +{formatNumber(rec.total_units_received)} {detail.product.unit}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 5. Immutable StockMovement Ledger (Subphase 13.5 D) */}
          <section aria-label="Riwayat perubahan stok">
            <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-text-muted">
              <History className="h-3.5 w-3.5" aria-hidden="true" />
              Catatan Pergerakan Stok ({detail.movements.length})
            </h3>
            {detail.movements.length === 0 ? (
              <p className="rounded-2xl border border-dashed border-border p-3.5 text-center text-xs text-text-muted">
                Belum ada catatan pergerakan stok.
              </p>
            ) : (
              <div className="divide-y divide-border rounded-2xl border border-border bg-surface">
                {detail.movements.map((mv) => {
                  const meta = MOVEMENT_LABELS[mv.movement_type] ?? {
                    label: mv.movement_type,
                    tone: "neutral" as const,
                  };
                  return (
                    <div
                      key={mv.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <StatusBadge tone={meta.tone} label={meta.label} />
                          <span className="font-mono text-[11px] text-text-muted">
                            {mv.batch_code}
                          </span>
                          {mv.reference_code ? (
                            <span className="font-mono text-[11px] text-text-secondary">
                              &middot; {mv.reference_code}
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-1 text-[11px] text-text-muted">
                          {formatDateTimeID(mv.occurred_at)}
                          {mv.reason ? ` · ${mv.reason}` : ""}
                        </p>
                      </div>
                      <div className="text-right font-mono tabular-nums">
                        <p
                          className={`font-bold ${
                            mv.quantity_change > 0 ? "text-success" : "text-text-primary"
                          }`}
                        >
                          {mv.quantity_change > 0
                            ? `+${mv.quantity_change}`
                            : mv.quantity_change}
                        </p>
                        <p className="text-[10px] text-text-muted">
                          {mv.quantity_before} &rarr; {mv.quantity_after}
                        </p>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <div className="flex items-start gap-2 rounded-2xl border border-border bg-surface-subtle p-3 text-[11px] text-text-muted">
            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
            <p>
              Data stok bersumber langsung dari ledger pergerakan stok toko (read-only). Jika
              terdapat selisih pencatatan, silakan hubungi Pemilik Toko untuk penyesuaian resmi.
            </p>
          </div>
        </div>
      ) : null}
    </Drawer>
  );
}
