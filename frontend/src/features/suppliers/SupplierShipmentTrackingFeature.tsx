"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowLeft,
  CheckCircle2,
  ClipboardCopy,
  Clock,
  FlaskConical,
  Package,
  QrCode,
  ShieldAlert,
  Truck,
} from "lucide-react";
import { supplierService } from "@/services/supplier.service";
import { formatDateID, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { ShipmentRecord, ShipmentStatus } from "@/types/shipment";
import { Alert, EmptyState, ErrorState, LoadingState } from "@/components/feedback";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  StatusBadge,
} from "@/components/ui";

const SHIPMENT_STATUS_META: Record<
  ShipmentStatus,
  { label: string; tone: "success" | "info" | "warning" | "danger" | "neutral" }
> = {
  draft: { label: "Draft", tone: "neutral" },
  awaiting_receipt: { label: "Menunggu Diterima", tone: "info" },
  received_full: { label: "Diterima Penuh", tone: "success" },
  received_partial: { label: "Diterima Sebagian", tone: "warning" },
  pending_inspection: { label: "Menunggu Inspeksi Expiry", tone: "warning" },
  rejected: { label: "Ditolak Toko", tone: "danger" },
  cancelled: { label: "Dibatalkan", tone: "neutral" },
};

const EXPIRATION_LABELS: Record<string, string> = {
  known: "Tanggal Diketahui",
  unknown_needs_inspection: "Perlu Inspeksi Toko",
  no_expiry: "Tanpa Kedaluwarsa",
};

/**
 * Authenticated Supplier Batch Tracking view (`/supplier-portal/shipments/[batchCode]`).
 * Ownership is strictly enforced by the FastAPI backend (`shipment.supplier_id == actor.supplier_id`).
 */
export function SupplierShipmentTrackingFeature({ batchCode }: { batchCode: string }) {
  const [shipment, setShipment] = React.useState<ShipmentRecord | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<{
    status: number;
    title: string;
    message: string;
  } | null>(null);
  const [copiedPayload, setCopiedPayload] = React.useState(false);

  const loadShipment = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await supplierService.getMyShipmentByBatchCode(batchCode);
      setShipment(data);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError({
          status: err.status,
          title:
            err.status === 403
              ? "Akses Batch Ditolak"
              : err.status === 404
                ? "Batch Pengiriman Tidak Ditemukan"
                : err.userTitle,
          message: err.userMessage,
        });
      } else {
        setError({
          status: 0,
          title: "Gagal Memuat Pelacakan Batch",
          message: "Terjadi kendala saat mengambil status pengiriman batch.",
        });
      }
    } finally {
      setIsLoading(false);
    }
  }, [batchCode]);

  React.useEffect(() => {
    void loadShipment();
  }, [loadShipment]);

  const handleCopyPayload = async () => {
    if (!shipment?.batch_qr_payload) return;
    try {
      await navigator.clipboard.writeText(shipment.batch_qr_payload);
      setCopiedPayload(true);
      setTimeout(() => setCopiedPayload(false), 2000);
    } catch {
      // Ignore clipboard unavailability in headless environments
    }
  };

  if (isLoading) {
    return (
      <LoadingState
        title="Memuat Detail Pengiriman Batch..."
        description="Memverifikasi kepemilikan batch konsinyasi Anda."
      />
    );
  }

  if (error || !shipment) {
    return (
      <div className="flex flex-col gap-4">
        <Link href="/supplier-portal?section=titipan">
          <Button variant="ghost" size="sm" leftIcon={<ArrowLeft className="h-4 w-4" />}>
            Kembali ke Riwayat Titipan
          </Button>
        </Link>
        <ErrorState
          title={error?.title ?? "Batch Tidak Ditemukan"}
          description={error?.message ?? "Pastikan tautan batch milik akun pemasok Anda."}
          onRetry={error?.status === 403 ? undefined : () => void loadShipment()}
        />
      </div>
    );
  }

  const statusMeta = SHIPMENT_STATUS_META[shipment.status] ?? {
    label: shipment.status,
    tone: "neutral" as const,
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link href="/supplier-portal?section=titipan">
          <Button variant="ghost" size="sm" leftIcon={<ArrowLeft className="h-4 w-4" />}>
            Kembali ke Riwayat Titipan
          </Button>
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          {shipment.is_demo ? (
            <Badge tone="warning">
              <FlaskConical className="mr-1 inline h-3 w-3" aria-hidden="true" />
              MODE DEMO TERISOLASI
            </Badge>
          ) : null}
          <StatusBadge tone={statusMeta.tone} label={statusMeta.label} />
        </div>
      </div>

      {shipment.is_demo ? (
        <Alert
          tone="warning"
          title="Simulasi Mode Demo WhatsApp"
          message="Pengiriman batch ini dibuat melalui simulator demo dan tidak mengubah stok produksi, batch FEFO, ataupun laporan bagi hasil resmi toko."
        />
      ) : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card padding="md" className="lg:col-span-2">
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="flex items-center gap-1.5 text-xs font-semibold text-primary">
                  <Truck className="h-4 w-4" aria-hidden="true" />
                  Batch Pengiriman Konsinyasi
                </p>
                <CardTitle className="mt-1 font-mono text-lg">{shipment.shipment_number}</CardTitle>
                <p className="mt-0.5 text-xs text-text-muted">
                  Dikirim pada {formatDateTimeID(shipment.created_at)}
                  {shipment.accepted_at ? ` · Diperiksa ${formatDateTimeID(shipment.accepted_at)}` : ""}
                </p>
              </div>
              <Badge tone="neutral">{shipment.source_channel.toUpperCase()}</Badge>
            </div>
          </CardHeader>

          <CardContent className="flex flex-col gap-4">
            {shipment.rejected_reason ? (
              <Alert
                tone="danger"
                title="Alasan Penolakan Toko"
                message={shipment.rejected_reason}
              />
            ) : null}

            <div>
              <h3 className="mb-2.5 flex items-center gap-1.5 text-sm font-semibold text-text-primary">
                <Package className="h-4 w-4 text-primary" aria-hidden="true" />
                Perbandingan Barang Diajukan vs Diterima Toko
              </h3>

              {shipment.items.length === 0 ? (
                <EmptyState title="Tidak ada baris barang" description="Batch ini tidak memiliki item." />
              ) : (
                <div className="flex flex-col gap-2.5">
                  {shipment.items.map((item) => (
                    <div
                      key={item.id}
                      className="rounded-xl border border-border bg-surface-subtle p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <p className="font-semibold text-text-primary">
                            {item.line_number}. {item.declared_product_name}
                          </p>
                          {item.received_product_name_snapshot &&
                          item.received_product_name_snapshot !== item.declared_product_name ? (
                            <p className="mt-0.5 text-[11px] font-medium text-warning">
                              Diganti / dicatat toko sebagai:{" "}
                              <strong>{item.received_product_name_snapshot}</strong>
                            </p>
                          ) : null}
                        </div>
                        <span className="rounded-full border border-border bg-surface px-2.5 py-0.5 text-[11px] font-medium text-text-secondary">
                          {EXPIRATION_LABELS[item.expiration_status] ?? item.expiration_status}
                          {item.expiration_date ? ` (${formatDateID(item.expiration_date)})` : ""}
                        </span>
                      </div>

                      <div className="mt-2.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
                        <div className="rounded-lg bg-surface px-2.5 py-1.5">
                          <span className="block text-[10px] text-text-muted">Diajukan</span>
                          <span className="font-semibold tabular-nums text-text-primary">
                            {formatNumber(item.declared_quantity)} {item.declared_unit}
                          </span>
                        </div>
                        <div className="rounded-lg bg-surface px-2.5 py-1.5">
                          <span className="block text-[10px] text-text-muted">Diterima Baik</span>
                          <span className="font-semibold tabular-nums text-success">
                            {formatNumber(item.accepted_quantity)} {item.declared_unit}
                          </span>
                        </div>
                        <div className="rounded-lg bg-surface px-2.5 py-1.5">
                          <span className="block text-[10px] text-text-muted">Rusak</span>
                          <span className="font-semibold tabular-nums text-warning">
                            {formatNumber(item.damaged_quantity)}
                          </span>
                        </div>
                        <div className="rounded-lg bg-surface px-2.5 py-1.5">
                          <span className="block text-[10px] text-text-muted">Ditolak</span>
                          <span className="font-semibold tabular-nums text-danger">
                            {formatNumber(item.rejected_quantity)}
                          </span>
                        </div>
                      </div>

                      {item.notes ? (
                        <p className="mt-2 text-[11px] text-text-muted">Catatan: {item.notes}</p>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        <div className="flex flex-col gap-4">
          <Card padding="md">
            <CardHeader>
              <CardTitle className="flex items-center gap-1.5 text-sm">
                <QrCode className="h-4 w-4 text-primary" aria-hidden="true" />
                Batch Delivery QR
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col items-center gap-3 text-center">
              {shipment.batch_qr_svg ? (
                <div
                  className="rounded-2xl border border-border bg-white p-3"
                  dangerouslySetInnerHTML={{ __html: shipment.batch_qr_svg }}
                />
              ) : null}
              <p className="w-full break-all rounded-lg border border-border bg-surface-subtle px-2.5 py-1.5 font-mono text-[10px] text-text-secondary">
                {shipment.batch_qr_payload}
              </p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                fullWidth
                leftIcon={<ClipboardCopy className="h-3.5 w-3.5" />}
                onClick={() => void handleCopyPayload()}
              >
                {copiedPayload ? "Kode Batch Disalin" : "Salin Payload Batch QR"}
              </Button>
              <p className="flex items-start gap-1.5 text-left text-[11px] leading-relaxed text-text-muted">
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
                Tunjukkan QR Batch ini kepada petugas UMKM saat serah terima barang agar stok
                diterima dan tercatat transparan.
              </p>
            </CardContent>
          </Card>

          <Card padding="md">
            <CardHeader>
              <CardTitle className="flex items-center gap-1.5 text-sm">
                <Clock className="h-4 w-4 text-primary" aria-hidden="true" />
                Jejak Status Pengiriman
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-2.5">
              {shipment.revisions.map((rev) => (
                <div
                  key={rev.id}
                  className="flex items-start gap-2.5 rounded-xl border border-border/80 bg-surface-subtle px-3 py-2 text-xs"
                >
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold text-text-primary">{rev.event_type}</p>
                    <p className="text-[11px] text-text-muted">
                      Status: {rev.new_status} · {formatDateTimeID(rev.created_at)}
                    </p>
                    {rev.reason ? (
                      <p className="mt-0.5 text-[11px] text-text-secondary">{rev.reason}</p>
                    ) : null}
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
