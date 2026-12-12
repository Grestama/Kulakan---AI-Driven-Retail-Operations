"use client";

import * as React from "react";
import { FileSearch, ShieldCheck, AlertTriangle, Receipt, History } from "lucide-react";
import { ocrService, traceabilityService } from "@/services";
import type { EvidenceTraceResponse, EvidenceTraceSourceType } from "@/types/traceability";
import { formatCurrencyIDR, formatDateTimeID } from "@/lib/utils/format";
import { Alert, Modal } from "@/components/feedback";
import { Badge, Skeleton } from "@/components/ui";

export interface JejakNotaDrawerProps {
  open: boolean;
  onClose: () => void;
  sourceType: EvidenceTraceSourceType;
  sourceId: string | null;
}

export function JejakNotaDrawer({ open, onClose, sourceType, sourceId }: JejakNotaDrawerProps) {
  const [trace, setTrace] = React.useState<EvidenceTraceResponse | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [receiptPreviewUrl, setReceiptPreviewUrl] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!open || !sourceId) return;
    let active = true;
    let previewUrl: string | null = null;
    setLoading(true);
    setError(null);
    setTrace(null);
    setReceiptPreviewUrl(null);

    traceabilityService
      .fetchTrace(sourceType, sourceId)
      .then(async (data) => {
        if (!active) return;
        setTrace(data);
        if (data.receipt?.document_id) {
          try {
            const blob = await ocrService.getDocumentFileBlob(data.receipt.document_id);
            const url = URL.createObjectURL(blob);
            if (active) {
              previewUrl = url;
              setReceiptPreviewUrl(url);
            } else {
              URL.revokeObjectURL(url);
            }
          } catch {
            // Original receipt image may be unavailable in test/archived environments.
          }
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Gagal memuat bukti Jejak Nota.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [open, sourceType, sourceId]);

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={trace?.title || "Jejak Nota (Dasar Keputusan)"}
      description="Rantai bukti deterministik dari peringatan atau batch menuju pembelian, koreksi pemilik, dan foto nota asli."
      size="lg"
    >
      {loading ? (
        <div className="space-y-3 py-2">
          <Skeleton className="h-16 w-full rounded-lg" />
          <Skeleton className="h-32 w-full rounded-lg" />
        </div>
      ) : error ? (
        <Alert tone="danger" title="Gagal memuat Jejak Nota" message={error} />
      ) : trace ? (
        <div className="space-y-4 text-sm">
          {/* Summary & deterministic rule */}
          <div className="rounded-lg border border-border bg-muted/30 p-3 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={trace.evidence_complete ? "success" : "warning"}>
                {trace.evidence_complete ? "Rantai Bukti Lengkap" : "Bukti Parsial"}
              </Badge>
              <Badge tone="neutral">{trace.source_type}</Badge>
            </div>
            <p className="font-medium text-foreground">{trace.summary}</p>
            <p className="text-xs text-muted-foreground">{trace.rule_explanation}</p>
          </div>

          {trace.missing_evidence_notes.length > 0 && (
            <Alert
              tone="warning"
              title="Catatan Ketersediaan Bukti"
              message={trace.missing_evidence_notes.join(" ")}
            />
          )}

          {/* Price comparison evidence */}
          {trace.price_comparison && (
            <div className="rounded-lg border border-border p-3 space-y-2">
              <p className="font-semibold flex items-center gap-1.5 text-xs uppercase tracking-wide text-muted-foreground">
                <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />
                Perbandingan Harga Pemasok Sama
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 text-xs">
                <div className="rounded bg-muted/40 p-2">
                  <p className="text-muted-foreground">Nota Sebelumnya</p>
                  <p className="font-semibold">
                    {formatCurrencyIDR(Number(trace.price_comparison.previous_unit_price))} /{" "}
                    {trace.price_comparison.unit}
                  </p>
                  {trace.price_comparison.previous_purchase && (
                    <p className="text-muted-foreground">
                      {trace.price_comparison.previous_purchase.purchase_number} (
                      {trace.price_comparison.previous_purchase.transaction_date || "-"})
                    </p>
                  )}
                </div>
                <div className="rounded bg-rose-500/10 p-2">
                  <p className="text-muted-foreground">Nota Terbaru</p>
                  <p className="font-semibold text-rose-600">
                    {formatCurrencyIDR(Number(trace.price_comparison.current_unit_price))} /{" "}
                    {trace.price_comparison.unit} ({Number(trace.price_comparison.delta_pct) > 0 ? "+" : ""}
                    {trace.price_comparison.delta_pct}%)
                  </p>
                  {trace.purchase && (
                    <p className="text-muted-foreground">
                      {trace.purchase.purchase_number} ({trace.purchase.transaction_date || "-"})
                    </p>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Batch + Purchase metadata */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {trace.batch && (
              <div className="rounded-lg border border-border p-3 text-xs space-y-1">
                <p className="font-semibold text-muted-foreground uppercase">Batch Inventaris</p>
                <p className="font-mono font-semibold text-sm">{trace.batch.batch_code}</p>
                <p>
                  Produk: <span className="font-medium">{trace.batch.product_name}</span>
                </p>
                <p>
                  Sisa: {trace.batch.remaining_quantity} / {trace.batch.initial_quantity}{" "}
                  {trace.batch.unit_snapshot}
                </p>
                <p>
                  Kedaluwarsa: {trace.batch.expiry_date || "Belum diisi"}{" "}
                  <Badge tone={trace.batch.expiry_confirmed ? "success" : "warning"}>
                    {trace.batch.expiry_source}
                    {trace.batch.expiry_confirmed ? " (terkonfirmasi)" : " (belum dikonfirmasi)"}
                  </Badge>
                </p>
              </div>
            )}

            {trace.purchase && (
              <div className="rounded-lg border border-border p-3 text-xs space-y-1">
                <p className="font-semibold text-muted-foreground uppercase">Transaksi Pembelian</p>
                <p className="font-mono font-semibold text-sm">{trace.purchase.purchase_number}</p>
                <p>Pemasok: {trace.purchase.supplier_name || "Tidak tercatat"}</p>
                <p>Tanggal Nota: {trace.purchase.transaction_date || "-"}</p>
                <p>
                  Status: <Badge tone="neutral">{trace.purchase.status}</Badge>
                </p>
                {trace.purchase.confirmed_at && (
                  <p>Disetujui: {formatDateTimeID(trace.purchase.confirmed_at)}</p>
                )}
              </div>
            )}
          </div>

          {/* Receipt image & OCR line */}
          {trace.receipt && (
            <div className="rounded-lg border border-border p-3 space-y-2">
              <p className="font-semibold flex items-center gap-1.5 text-xs uppercase text-muted-foreground">
                <Receipt className="h-3.5 w-3.5" />
                Foto Nota & Hasil Ekstraksi ({trace.receipt.original_filename})
              </p>
              {receiptPreviewUrl && (
                <div className="overflow-hidden rounded border border-border bg-black/5">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={receiptPreviewUrl}
                    alt={`Foto nota ${trace.receipt.original_filename}`}
                    className="max-h-56 w-full object-contain"
                  />
                </div>
              )}
              {trace.receipt_line && (
                <div className="rounded bg-muted/40 p-2 text-xs space-y-1">
                  <p>
                    <span className="text-muted-foreground">Teks OCR Mentah:</span>{" "}
                    <span className="font-mono">
                      {trace.receipt_line.raw_line_text ||
                        trace.receipt_line.extracted_product_name ||
                        "-"}
                    </span>
                  </p>
                  {trace.receipt_line.corrected_product_name && (
                    <p>
                      <span className="text-muted-foreground">Koreksi Pemilik:</span>{" "}
                      <span className="font-medium">
                        {trace.receipt_line.corrected_product_name}
                      </span>
                    </p>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Corrections diff */}
          {trace.corrections.length > 0 && (
            <div className="rounded-lg border border-border p-3 space-y-1.5">
              <p className="font-semibold flex items-center gap-1.5 text-xs uppercase text-muted-foreground">
                <History className="h-3.5 w-3.5" />
                Riwayat Koreksi Pemilik ({trace.corrections.length})
              </p>
              <div className="space-y-1 max-h-40 overflow-y-auto">
                {trace.corrections.map((c) => (
                  <div
                    key={c.id}
                    className="rounded bg-muted/40 px-2.5 py-1.5 text-xs flex flex-wrap items-center justify-between gap-2"
                  >
                    <span>
                      <strong>{c.field_name}</strong>: {c.original_ocr_value ?? "-"} →{" "}
                      <span className="font-semibold text-primary">
                        {c.corrected_value ?? "-"}
                      </span>
                    </span>
                    <span className="text-muted-foreground">{formatDateTimeID(c.created_at)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Approval / Decision audit log */}
          {trace.approval_logs.length > 0 && (
            <div className="rounded-lg border border-border p-3 space-y-1.5">
              <p className="font-semibold flex items-center gap-1.5 text-xs uppercase text-muted-foreground">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                Log Persetujuan & Keputusan ({trace.approval_logs.length})
              </p>
              <div className="space-y-1 max-h-36 overflow-y-auto">
                {trace.approval_logs.map((log) => (
                  <div
                    key={log.id}
                    className="flex items-center justify-between text-xs border-b border-border/50 pb-1 last:border-b-0"
                  >
                    <span className="font-mono">{log.action}</span>
                    <span className="text-muted-foreground">
                      {log.actor_role || "system"} • {formatDateTimeID(log.created_at)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : null}
    </Modal>
  );
}

export function JejakNotaButton({
  sourceType,
  sourceId,
  label = "Dasar",
}: {
  sourceType: EvidenceTraceSourceType;
  sourceId: string;
  label?: string;
}) {
  const [open, setOpen] = React.useState(false);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={`Lihat Jejak Nota untuk ${sourceType}`}
        className="inline-flex h-7 shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap rounded-full border-2 border-border bg-surface px-2.5 text-[11px] font-bold text-text-primary transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary active:scale-[0.97]"
      >
        <FileSearch className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>{label}</span>
      </button>
      {open && (
        <JejakNotaDrawer
          open={open}
          onClose={() => setOpen(false)}
          sourceType={sourceType}
          sourceId={sourceId}
        />
      )}
    </>
  );
}
