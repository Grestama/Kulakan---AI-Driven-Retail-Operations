"use client";

import * as React from "react";
import {
  CheckCircle2,
  FlaskConical,
  PackageCheck,
  QrCode,
  RefreshCw,
  ScanLine,
  XCircle,
} from "lucide-react";
import { productService, shipmentService } from "@/services";
import { formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { ProductItem } from "@/types/product";
import type {
  AcceptShipmentItemInput,
  ShipmentExpirationStatus,
  ShipmentRecord,
  ShipmentStatus,
} from "@/types/shipment";
import type { AgreementItem } from "@/types/supplier";
import { Alert, EmptyState, ErrorState, Modal, useToast } from "@/components/feedback";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Input,
  Select,
  StatusBadge,
  Textarea,
} from "@/components/ui";

const SHIPMENT_STATUS_META: Record<
  ShipmentStatus,
  { label: string; tone: "success" | "info" | "warning" | "danger" | "neutral" }
> = {
  draft: { label: "Draft", tone: "neutral" },
  awaiting_receipt: { label: "Menunggu Diterima", tone: "info" },
  received_full: { label: "Diterima Penuh", tone: "success" },
  received_partial: { label: "Diterima Sebagian", tone: "warning" },
  pending_inspection: { label: "Perlu Inspeksi Expiry", tone: "warning" },
  rejected: { label: "Ditolak", tone: "danger" },
  cancelled: { label: "Dibatalkan", tone: "neutral" },
};

interface InspectLineDraft {
  shipment_item_id: string;
  declared_product_name: string;
  declared_quantity: number;
  declared_unit: string;
  accepted_quantity: string;
  damaged_quantity: string;
  rejected_quantity: string;
  received_product_id: string;
  expiration_status: ShipmentExpirationStatus;
  expiration_date: string;
  notes: string;
}

export interface ShipmentAcceptancePanelProps {
  agreements: AgreementItem[];
  canConfirm: boolean;
  preselectedBatchPayload?: string | null;
  onClearPreselectedBatch?: () => void;
  onAcceptedRealShipment?: () => Promise<void> | void;
}

export function ShipmentAcceptancePanel({
  agreements,
  canConfirm,
  preselectedBatchPayload,
  onClearPreselectedBatch,
  onAcceptedRealShipment,
}: ShipmentAcceptancePanelProps) {
  const { pushToast } = useToast();

  const [shipments, setShipments] = React.useState<ShipmentRecord[]>([]);
  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);
  const [includeDemo, setIncludeDemo] = React.useState(true);
  const [statusFilter, setStatusFilter] = React.useState<"" | ShipmentStatus>("");

  const [batchQrInput, setBatchQrInput] = React.useState("");
  const [isScanning, setIsScanning] = React.useState(false);
  const [scanError, setScanError] = React.useState<string | null>(null);

  const [inspectShipment, setInspectShipment] = React.useState<ShipmentRecord | null>(null);
  const [lineDrafts, setLineDrafts] = React.useState<InspectLineDraft[]>([]);
  const [selectedAgreementId, setSelectedAgreementId] = React.useState("");
  const [acceptNotes, setAcceptNotes] = React.useState("");
  const [isAccepting, setIsAccepting] = React.useState(false);

  const [rejectReason, setRejectReason] = React.useState("");
  const [isRejecting, setIsRejecting] = React.useState(false);
  const [showRejectBox, setShowRejectBox] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [shpRes, prodRes] = await Promise.all([
        shipmentService.listShipments({
          include_demo: includeDemo,
          ...(statusFilter ? { status: statusFilter } : {}),
          limit: 50,
        }),
        productService.listProducts({ status: "active", limit: 200, offset: 0 }),
      ]);
      setShipments(shpRes.items);
      setProducts(prodRes.items);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : null);
    } finally {
      setIsLoading(false);
    }
  }, [includeDemo, statusFilter]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const openInspectionModal = React.useCallback(
    (shipment: ShipmentRecord) => {
      setInspectShipment(shipment);
      setShowRejectBox(false);
      setRejectReason("");
      setAcceptNotes("");
      const activeAg = agreements.find(
        (a) => a.supplier_id === shipment.supplier_id && a.status === "active",
      );
      setSelectedAgreementId(shipment.agreement_id ?? activeAg?.id ?? "");
      setLineDrafts(
        shipment.items.map((item) => ({
          shipment_item_id: item.id,
          declared_product_name: item.declared_product_name,
          declared_quantity: item.declared_quantity,
          declared_unit: item.declared_unit,
          accepted_quantity:
            shipment.status === "awaiting_receipt"
              ? String(item.declared_quantity)
              : String(item.accepted_quantity),
          damaged_quantity: String(item.damaged_quantity ?? 0),
          rejected_quantity: String(item.rejected_quantity ?? 0),
          received_product_id: item.received_product_id ?? item.declared_product_id ?? "",
          expiration_status: item.expiration_status ?? "unknown_needs_inspection",
          expiration_date: item.expiration_date ?? "",
          notes: item.notes ?? "",
        })),
      );
    },
    [agreements],
  );

  const handleScanBatchQR = React.useCallback(
    async (rawPayload: string) => {
      const trimmed = rawPayload.trim();
      if (!trimmed) return;
      setIsScanning(true);
      setScanError(null);
      try {
        const found = await shipmentService.scanBatchQR(trimmed);
        openInspectionModal(found);
        pushToast({
          tone: "success",
          title: `Batch ${found.shipment_number} Ditemukan`,
          message: `Mitra: ${found.supplier_name} (${found.items.length} baris barang).`,
        });
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.userMessage
            : "QR yang dipindai bukan Batch Delivery QR Kulakan yang valid.";
        setScanError(msg);
      } finally {
        setIsScanning(false);
      }
    },
    [openInspectionModal, pushToast],
  );

  React.useEffect(() => {
    if (preselectedBatchPayload && preselectedBatchPayload.trim()) {
      setBatchQrInput(preselectedBatchPayload);
      void handleScanBatchQR(preselectedBatchPayload);
      onClearPreselectedBatch?.();
    }
  }, [preselectedBatchPayload, handleScanBatchQR, onClearPreselectedBatch]);

  const handleConfirmAcceptance = async () => {
    if (!inspectShipment) return;
    setIsAccepting(true);
    try {
      const items: AcceptShipmentItemInput[] = lineDrafts.map((line) => ({
        shipment_item_id: line.shipment_item_id,
        accepted_quantity: Math.max(0, parseInt(line.accepted_quantity, 10) || 0),
        damaged_quantity: Math.max(0, parseInt(line.damaged_quantity, 10) || 0),
        rejected_quantity: Math.max(0, parseInt(line.rejected_quantity, 10) || 0),
        received_product_id: line.received_product_id || null,
        expiration_status: line.expiration_status,
        expiration_date: line.expiration_status === "known" && line.expiration_date ? line.expiration_date : null,
        notes: line.notes.trim() || null,
      }));
      const updated = await shipmentService.acceptShipment(inspectShipment.id, {
        agreement_id: selectedAgreementId || null,
        items,
        notes: acceptNotes.trim() || null,
      });
      setInspectShipment(updated);
      pushToast({
        tone: "success",
        title: updated.is_demo ? "Simulasi Penerimaan Selesai" : "Barang Diterima ke Inventori FEFO",
        message: updated.is_demo
          ? `Simulasi ${updated.shipment_number} dicatat terisolasi tanpa menulis stok nyata.`
          : `Batch ${updated.shipment_number} resmi diposting ke inventori toko.`,
      });
      await loadData();
      if (!updated.is_demo && onAcceptedRealShipment) {
        await onAcceptedRealShipment();
      }
    } catch (err) {
      pushToast({
        tone: "danger",
        title: err instanceof ApiClientError ? err.userTitle : "Konfirmasi Penerimaan Gagal",
        message:
          err instanceof ApiClientError
            ? err.userMessage
            : "Periksa kembali jumlah terima, produk katalog, dan status kedaluwarsa.",
      });
    } finally {
      setIsAccepting(false);
    }
  };

  const handleRejectShipment = async () => {
    if (!inspectShipment || rejectReason.trim().length < 3) return;
    setIsRejecting(true);
    try {
      const updated = await shipmentService.rejectShipment(
        inspectShipment.id,
        rejectReason.trim(),
      );
      setInspectShipment(updated);
      setShowRejectBox(false);
      pushToast({
        tone: "info",
        title: "Pengiriman Ditolak",
        message: `Batch ${updated.shipment_number} ditandai ditolak tanpa menulis stok.`,
      });
      await loadData();
    } catch (err) {
      pushToast({
        tone: "danger",
        title: err instanceof ApiClientError ? err.userTitle : "Gagal Menolak Pengiriman",
        message: err instanceof ApiClientError ? err.userMessage : "Coba kembali.",
      });
    } finally {
      setIsRejecting(false);
    }
  };

  const supplierAgreements = inspectShipment
    ? agreements.filter(
        (a) => a.supplier_id === inspectShipment.supplier_id && a.status === "active",
      )
    : [];

  return (
    <div className="flex flex-col gap-5">
      <Card padding="md" className="border-primary-border bg-primary-soft/20">
        <CardContent className="flex flex-col gap-3">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-start gap-2.5">
              <div className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground">
                <ScanLine className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-text-primary">
                  Pindai Batch Delivery QR (`KULAKAN:BATCH:V1:...`)
                </h3>
                <p className="text-xs text-text-secondary">
                  Verifikasi fisik kedatangan barang dari supplier. QR Identitas Supplier, QR
                  Aktivasi, dan QRIS pembayaran ditolak otomatis di pemindai ini.
                </p>
              </div>
            </div>

            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <Input
                aria-label="Payload Batch Delivery QR"
                placeholder="KULAKAN:BATCH:V1:..."
                value={batchQrInput}
                onChange={(e) => setBatchQrInput(e.target.value)}
                containerClassName="w-full sm:w-72"
              />
              <Button
                type="button"
                variant="primary"
                size="sm"
                isLoading={isScanning}
                disabled={!batchQrInput.trim()}
                leftIcon={<QrCode className="h-4 w-4" />}
                onClick={() => void handleScanBatchQR(batchQrInput)}
              >
                Periksa Batch
              </Button>
            </div>
          </div>

          {scanError ? (
            <Alert tone="danger" title="QR Batch Tidak Valid" message={scanError} />
          ) : null}
        </CardContent>
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Select
            aria-label="Filter status pengiriman"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as "" | ShipmentStatus)}
            options={[
              { value: "", label: "Semua Status Batch" },
              { value: "awaiting_receipt", label: "Menunggu Diterima" },
              { value: "received_full", label: "Diterima Penuh" },
              { value: "received_partial", label: "Diterima Sebagian" },
              { value: "pending_inspection", label: "Perlu Inspeksi Expiry" },
              { value: "rejected", label: "Ditolak" },
            ]}
          />
          <label className="inline-flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2 text-xs text-text-secondary cursor-pointer">
            <input
              type="checkbox"
              checked={includeDemo}
              onChange={(e) => setIncludeDemo(e.target.checked)}
              className="rounded border-border text-primary"
            />
            <span>Tampilkan Simulasi Mode Demo</span>
          </label>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
          onClick={() => void loadData()}
        >
          Muat Ulang
        </Button>
      </div>

      {error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          onRetry={() => void loadData()}
        />
      ) : isLoading ? (
        <Card padding="md">
          <p className="text-xs text-text-muted">Memuat daftar pengiriman batch konsinyasi...</p>
        </Card>
      ) : shipments.length === 0 ? (
        <EmptyState
          title="Belum ada pengiriman batch konsinyasi"
          description="Gunakan tab Simulator WhatsApp atau webhook WhatsApp resmi supplier untuk mengajukan batch pengiriman."
        />
      ) : (
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
          {shipments.map((shp) => {
            const meta = SHIPMENT_STATUS_META[shp.status] ?? {
              label: shp.status,
              tone: "neutral" as const,
            };
            const totalDeclared = shp.items.reduce((acc, i) => acc + i.declared_quantity, 0);
            const totalAccepted = shp.items.reduce((acc, i) => acc + i.accepted_quantity, 0);
            return (
              <Card key={shp.id} padding="md">
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <CardTitle className="font-mono text-sm">{shp.shipment_number}</CardTitle>
                        {shp.is_demo ? (
                          <Badge tone="warning">
                            <FlaskConical className="mr-1 inline h-3 w-3" aria-hidden="true" />
                            DEMO
                          </Badge>
                        ) : null}
                      </div>
                      <p className="mt-0.5 text-xs text-text-secondary">
                        {shp.supplier_name} ({shp.supplier_code})
                      </p>
                    </div>
                    <StatusBadge tone={meta.tone} label={meta.label} />
                  </div>
                </CardHeader>
                <CardContent className="flex flex-col gap-3 text-xs">
                  <p className="text-text-muted">
                    Diajukan: <strong className="text-text-primary">{formatNumber(totalDeclared)}</strong> unit (
                    {shp.items.length} baris) · Diterima:{" "}
                    <strong className="text-success">{formatNumber(totalAccepted)}</strong> unit ·{" "}
                    {formatDateTimeID(shp.created_at)}
                  </p>
                  <div className="rounded-lg border border-border bg-surface-subtle px-2.5 py-1.5 font-mono text-[10px] text-text-muted break-all">
                    {shp.batch_qr_payload}
                  </div>
                  <div className="flex flex-wrap justify-end gap-2">
                    <Button
                      type="button"
                      variant={shp.status === "awaiting_receipt" ? "primary" : "outline"}
                      size="sm"
                      leftIcon={<PackageCheck className="h-3.5 w-3.5" />}
                      onClick={() => openInspectionModal(shp)}
                    >
                      {shp.status === "awaiting_receipt"
                        ? "Inspeksi & Terima Fisik"
                        : "Lihat Detail Penerimaan"}
                    </Button>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      <Modal
        open={Boolean(inspectShipment)}
        onClose={() => setInspectShipment(null)}
        title={`Inspeksi Batch — ${inspectShipment?.shipment_number ?? ""}`}
        description={
          inspectShipment?.is_demo
            ? "Simulasi Mode Demo: konfirmasi penerimaan ini hanya menghasilkan pratinjau terisolasi tanpa mengubah stok produksi."
            : "Periksa kecocokan fisik, kerusakan, penggantian produk, dan tanggal kedaluwarsa sebelum memposting ke inventori FEFO."
        }
        size="lg"
        footer={
          inspectShipment ? (
            <div className="flex w-full flex-wrap items-center justify-between gap-2">
              {canConfirm && inspectShipment.status === "awaiting_receipt" ? (
                <Button
                  type="button"
                  variant="danger"
                  size="sm"
                  leftIcon={<XCircle className="h-4 w-4" />}
                  onClick={() => setShowRejectBox((v) => !v)}
                >
                  Tolak Pengiriman
                </Button>
              ) : (
                <span />
              )}
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={() => setInspectShipment(null)}>
                  Tutup
                </Button>
                {canConfirm && inspectShipment.status === "awaiting_receipt" ? (
                  <Button
                    type="button"
                    variant="primary"
                    isLoading={isAccepting}
                    leftIcon={<CheckCircle2 className="h-4 w-4" />}
                    onClick={() => void handleConfirmAcceptance()}
                  >
                    {inspectShipment.is_demo
                      ? "Simulasikan Konfirmasi Terima"
                      : "Konfirmasi Terima & Posting Stok FEFO"}
                  </Button>
                ) : null}
              </div>
            </div>
          ) : null
        }
      >
        {inspectShipment ? (
          <div className="flex flex-col gap-4">
            {inspectShipment.is_demo ? (
              <Alert
                tone="warning"
                title="Mode Demo Terisolasi"
                message="Batch ini berasal dari Simulator WhatsApp Demo. Konfirmasi penerimaan tidak akan menulis `consignment_receipts` maupun `inventory_batches` produksi."
              />
            ) : null}

            {inspectShipment.demo_inventory_preview_json ? (
              <div className="rounded-xl border border-warning-border bg-warning-soft/40 p-3 text-xs">
                <p className="font-bold text-text-primary">
                  Hasil Simulasi Penerimaan Demo (Tanpa Mutasi Stok Nyata)
                </p>
                <p className="mt-1 text-text-secondary">
                  Nomor Nota Virtual:{" "}
                  <code className="font-mono">
                    {String(
                      inspectShipment.demo_inventory_preview_json.would_create_receipt_number ?? "-",
                    )}
                  </code>{" "}
                  · Total diterima:{" "}
                  {String(inspectShipment.demo_inventory_preview_json.total_accepted_units ?? 0)}{" "}
                  unit
                </p>
              </div>
            ) : null}

            {!inspectShipment.is_demo && inspectShipment.status === "awaiting_receipt" ? (
              <Select
                label="Perjanjian Konsinyasi (untuk Posting Stok Resmi)"
                value={selectedAgreementId}
                onChange={(e) => setSelectedAgreementId(e.target.value)}
                placeholder="Pilih perjanjian aktif pemasok..."
                options={supplierAgreements.map((a) => ({
                  value: a.id,
                  label: `${a.agreement_number} — ${a.terms_summary}`,
                }))}
              />
            ) : null}

            {showRejectBox && inspectShipment.status === "awaiting_receipt" ? (
              <div className="flex flex-col gap-2.5 rounded-xl border border-danger-border bg-danger-soft/40 p-3">
                <Textarea
                  label="Alasan Penolakan Seluruh Pengiriman"
                  placeholder="Contoh: Kemasan rusak parah / produk kedaluwarsa saat tiba"
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                />
                <div className="flex justify-end gap-2">
                  <Button variant="ghost" size="sm" onClick={() => setShowRejectBox(false)}>
                    Batal
                  </Button>
                  <Button
                    variant="danger"
                    size="sm"
                    isLoading={isRejecting}
                    disabled={rejectReason.trim().length < 3}
                    onClick={() => void handleRejectShipment()}
                  >
                    Konfirmasi Tolak Batch
                  </Button>
                </div>
              </div>
            ) : null}

            <div className="flex flex-col gap-3">
              {lineDrafts.map((line, idx) => {
                const locked = inspectShipment.status !== "awaiting_receipt" || !canConfirm;
                return (
                  <div
                    key={line.shipment_item_id}
                    className="rounded-xl border border-border bg-surface-subtle p-3.5 text-xs"
                  >
                    <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                      <p className="font-semibold text-text-primary">
                        {idx + 1}. {line.declared_product_name}
                      </p>
                      <Badge tone="info">
                        Diajukan: {line.declared_quantity} {line.declared_unit}
                      </Badge>
                    </div>

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <Input
                        label="Qty Diterima Baik"
                        type="number"
                        min={0}
                        disabled={locked}
                        value={line.accepted_quantity}
                        onChange={(e) => {
                          const v = e.target.value;
                          setLineDrafts((prev) =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, accepted_quantity: v } : item,
                            ),
                          );
                        }}
                      />
                      <Input
                        label="Qty Rusak"
                        type="number"
                        min={0}
                        disabled={locked}
                        value={line.damaged_quantity}
                        onChange={(e) => {
                          const v = e.target.value;
                          setLineDrafts((prev) =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, damaged_quantity: v } : item,
                            ),
                          );
                        }}
                      />
                      <Input
                        label="Qty Ditolak / Kurang"
                        type="number"
                        min={0}
                        disabled={locked}
                        value={line.rejected_quantity}
                        onChange={(e) => {
                          const v = e.target.value;
                          setLineDrafts((prev) =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, rejected_quantity: v } : item,
                            ),
                          );
                        }}
                      />
                    </div>

                    <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <Select
                        label="Produk Diterima (Katalog Toko)"
                        disabled={locked}
                        value={line.received_product_id}
                        onChange={(e) => {
                          const v = e.target.value;
                          setLineDrafts((prev) =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, received_product_id: v } : item,
                            ),
                          );
                        }}
                        placeholder="Pilih produk katalog..."
                        options={products.map((p) => ({
                          value: p.id,
                          label: `${p.name} (${p.unit})`,
                        }))}
                      />
                      <Select
                        label="Status Kedaluwarsa"
                        disabled={locked}
                        value={line.expiration_status}
                        onChange={(e) => {
                          const v = e.target.value as ShipmentExpirationStatus;
                          setLineDrafts((prev) =>
                            prev.map((item, i) =>
                              i === idx
                                ? {
                                    ...item,
                                    expiration_status: v,
                                    expiration_date: v === "known" ? item.expiration_date : "",
                                  }
                                : item,
                            ),
                          );
                        }}
                        options={[
                          { value: "unknown_needs_inspection", label: "Perlu Inspeksi Toko" },
                          { value: "known", label: "Tanggal Diketahui" },
                          { value: "no_expiry", label: "Tidak Ada Kedaluwarsa" },
                        ]}
                      />
                      {line.expiration_status === "known" ? (
                        <Input
                          label="Tanggal Kedaluwarsa"
                          type="date"
                          disabled={locked}
                          value={line.expiration_date}
                          onChange={(e) => {
                            const v = e.target.value;
                            setLineDrafts((prev) =>
                              prev.map((item, i) =>
                                i === idx ? { ...item, expiration_date: v } : item,
                              ),
                            );
                          }}
                        />
                      ) : (
                        <Input
                          label="Catatan Baris"
                          placeholder="Catatan selisih/substitusi"
                          disabled={locked}
                          value={line.notes}
                          onChange={(e) => {
                            const v = e.target.value;
                            setLineDrafts((prev) =>
                              prev.map((item, i) => (i === idx ? { ...item, notes: v } : item)),
                            );
                          }}
                        />
                      )}
                    </div>
                  </div>
                );
              })}
            </div>

            {inspectShipment.status === "awaiting_receipt" && canConfirm ? (
              <Textarea
                label="Catatan Penerimaan (Opsional)"
                placeholder="Catatan kondisi pengiriman saat tiba di toko"
                value={acceptNotes}
                onChange={(e) => setAcceptNotes(e.target.value)}
              />
            ) : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
