"use client";

import * as React from "react";
import {
  Camera,
  CheckCircle2,
  FileText,
  MessageCircle,
  Plus,
  QrCode,
  Trash2,
  XCircle,
} from "lucide-react";
import { consignmentService, supplierService, systemService, whatsappOpsService } from "@/services";
import { ShipmentAcceptancePanel } from "@/features/consignment/ShipmentAcceptancePanel";
import { WhatsAppDemoSimulator } from "@/features/consignment/WhatsAppDemoSimulator";
import { SupplierWhatsAppSendModal } from "@/features/suppliers/SupplierWhatsAppSendModal";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatDateID, formatDateTimeID, formatNumber } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { ExpirationStatus } from "@/types/inventory";
import type { SystemCapabilitiesResponse } from "@/types/system";
import type {
  AgreementItem,
  ConsignmentReceipt,
  SupplierItem,
  SupplierProductItem,
} from "@/types/supplier";
import type { SupplierWhatsAppTemplatesResponse } from "@/types/whatsappOps";
import {
  Alert,
  ConfirmationDialog,
  Drawer,
  EmptyState,
  ErrorState,
  Modal,
  ScenarioAlert,
  useToast,
} from "@/components/feedback";
import { DateTapeLabel, FeatureStatusBadge } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  DataTable,
  Input,
  PageHeader,
  Select,
  StatusBadge,
  Textarea,
  type DataTableColumn,
} from "@/components/ui";

interface DraftLine {
  product_id: string;
  quantity: string;
  batch_reference: string;
  expiration_status: ExpirationStatus;
  expiration_date: string;
}

export function ConsignmentFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canCreateReceipt = hasPermission(user, "consignment:create");
  const canConfirmReceipt = hasPermission(user, "consignment:confirm");
  const canManageAgreements = hasPermission(user, "agreements:manage");
  const canApproveAgreements = hasPermission(user, "agreements:approve");
  const canManageSuppliers = hasPermission(user, "suppliers:manage");

  const [waTemplates, setWaTemplates] = React.useState<SupplierWhatsAppTemplatesResponse | null>(
    null,
  );
  const [waReceiptTarget, setWaReceiptTarget] = React.useState<{
    supplier: SupplierItem;
    detail: string;
  } | null>(null);

  React.useEffect(() => {
    let mounted = true;
    whatsappOpsService
      .getSupplierTemplates()
      .then((res) => {
        if (mounted) setWaTemplates(res);
      })
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, []);

  const [tab, setTab] = React.useState<"receipts" | "agreements" | "shipments" | "whatsapp_demo">(
    "receipts",
  );
  const [preselectedBatchPayload, setPreselectedBatchPayload] = React.useState<string | null>(
    null,
  );
  const [suppliers, setSuppliers] = React.useState<SupplierItem[]>([]);
  const [capabilities, setCapabilities] = React.useState<SystemCapabilitiesResponse | null>(null);
  const [agreements, setAgreements] = React.useState<AgreementItem[]>([]);
  const [receipts, setReceipts] = React.useState<ConsignmentReceipt[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // QR Scan state (manual scanner input + camera BarcodeDetector when supported)
  const [qrInput, setQrInput] = React.useState("");
  const [qrInvalidError, setQrInvalidError] = React.useState(false);
  const [isScanningQr, setIsScanningQr] = React.useState(false);
  const [cameraActive, setCameraActive] = React.useState(false);
  const videoRef = React.useRef<HTMLVideoElement | null>(null);
  const streamRef = React.useRef<MediaStream | null>(null);

  // Create Receipt Modal
  const [receiptModalOpen, setReceiptModalOpen] = React.useState(false);
  const [recSupplierId, setRecSupplierId] = React.useState("");
  const [recAgreementId, setRecAgreementId] = React.useState("");
  const [recNotes, setRecNotes] = React.useState("");
  const [supplierProducts, setSupplierProducts] = React.useState<SupplierProductItem[]>([]);
  const [draftLines, setDraftLines] = React.useState<DraftLine[]>([
    {
      product_id: "",
      quantity: "10",
      batch_reference: "",
      expiration_status: "known",
      expiration_date: "",
    },
  ]);
  const [isSubmittingReceipt, setIsSubmittingReceipt] = React.useState(false);

  // Detail & Confirm Receipt
  const [selectedReceipt, setSelectedReceipt] = React.useState<ConsignmentReceipt | null>(null);
  const [confirmingReceipt, setConfirmingReceipt] = React.useState<ConsignmentReceipt | null>(null);
  const [isConfirming, setIsConfirming] = React.useState(false);

  // Create Agreement Modal
  const [agreementModalOpen, setAgreementModalOpen] = React.useState(false);
  const [agSupplierId, setAgSupplierId] = React.useState("");
  const [agNumber, setAgNumber] = React.useState("");
  const [agSummary, setAgSummary] = React.useState("");
  const [agScheme, setAgScheme] = React.useState<"percentage" | "fixed_unit_price">("percentage");
  const [agSupplierPct, setAgSupplierPct] = React.useState("80");
  const [agStorePct, setAgStorePct] = React.useState("20");
  const [agFixedPrice, setAgFixedPrice] = React.useState("");
  const [agEffectiveFrom, setAgEffectiveFrom] = React.useState(
    new Date().toISOString().slice(0, 10),
  );
  const [isSavingAgreement, setIsSavingAgreement] = React.useState(false);

  const supplierMap = React.useMemo(() => {
    const map: Record<string, SupplierItem> = {};
    for (const s of suppliers) map[s.id] = s;
    return map;
  }, [suppliers]);

  const loadAll = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [supRes, agRes, recRes] = await Promise.all([
        supplierService.listSuppliers({ limit: 200, offset: 0 }),
        consignmentService.listAgreements({ limit: 100, offset: 0 }),
        consignmentService.listReceipts({ limit: 50, offset: 0 }),
      ]);
      setSuppliers(supRes.items);
      setAgreements(agRes.items);
      setReceipts(recRes.items);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat data konsinyasi",
              userMessage: "Data penerimaan dan perjanjian konsinyasi tidak dapat dimuat.",
              nextStep: "Coba muat ulang.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadAll();
  }, [loadAll]);

  React.useEffect(() => {
    let active = true;
    systemService
      .getCapabilities()
      .then((res) => {
        if (active) setCapabilities(res);
      })
      .catch(() => {
        // Non-blocking runtime capability hint
      });
    return () => {
      active = false;
    };
  }, []);

  React.useEffect(() => {
    if (!recSupplierId) {
      setSupplierProducts([]);
      return;
    }
    void (async () => {
      try {
        const res = await supplierService.listSupplierProducts(recSupplierId);
        const active = res.items.filter((i) => i.relationship_status === "active");
        setSupplierProducts(active);
        const activeAg = agreements.find(
          (a) => a.supplier_id === recSupplierId && a.status === "active",
        );
        setRecAgreementId(activeAg?.id ?? "");
      } catch {
        setSupplierProducts([]);
      }
    })();
  }, [recSupplierId, agreements]);

  const stopCamera = React.useCallback(() => {
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) track.stop();
      streamRef.current = null;
    }
    setCameraActive(false);
  }, []);

  React.useEffect(() => () => stopCamera(), [stopCamera]);

  const verifySupplierQrPayload = async (payload: string) => {
    if (!payload.trim()) return;
    setIsScanningQr(true);
    setQrInvalidError(false);
    try {
      const res = await supplierService.scanSupplierQR(payload.trim());
      pushToast({
        tone: "success",
        title: "Pemasok teridentifikasi",
        message: `${res.supplier.name} (${res.supplier.supplier_code}) berhasil diverifikasi via QR.`,
      });
      setRecSupplierId(res.supplier.id);
      setQrInput("");
      stopCamera();
      setReceiptModalOpen(true);
    } catch {
      setQrInvalidError(true);
    } finally {
      setIsScanningQr(false);
    }
  };

  const startCameraScan = async () => {
    setQrInvalidError(false);
    if (!navigator.mediaDevices?.getUserMedia) {
      pushToast({
        tone: "warning",
        title: "Kamera tidak didukung",
        message: "Gunakan kolom input kode QR di samping untuk memindai dengan scanner atau tempel manual.",
      });
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
      });
      streamRef.current = stream;
      setCameraActive(true);
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          void videoRef.current.play();
        }
      }, 100);

      // Use native BarcodeDetector if available in Chromium browsers
      const BarcodeDetectorCtor = (
        window as unknown as {
          BarcodeDetector?: new (opts: { formats: string[] }) => {
            detect: (img: HTMLVideoElement) => Promise<Array<{ rawValue?: string }>>;
          };
        }
      ).BarcodeDetector;
      if (BarcodeDetectorCtor) {
        const detector = new BarcodeDetectorCtor({ formats: ["qr_code"] });
        const poll = async () => {
          if (!streamRef.current || !videoRef.current) return;
          try {
            const codes = await detector.detect(videoRef.current);
            if (codes[0]?.rawValue) {
              await verifySupplierQrPayload(codes[0].rawValue);
              return;
            }
          } catch {
            // Keep scanning
          }
          if (streamRef.current) {
            setTimeout(() => void poll(), 500);
          }
        };
        setTimeout(() => void poll(), 600);
      }
    } catch {
      pushToast({
        tone: "warning",
        title: "Izin kamera ditolak",
        message: "Izinkan akses kamera atau masukkan kode QR pemasok secara manual.",
      });
    }
  };

  const handleCreateReceipt = async () => {
    if (!recSupplierId || !recAgreementId) return;
    const validItems = draftLines.filter((l) => l.product_id && Number(l.quantity) > 0);
    if (validItems.length === 0) return;

    setIsSubmittingReceipt(true);
    try {
      const created = await consignmentService.createReceipt({
        supplier_id: recSupplierId,
        agreement_id: recAgreementId,
        notes: recNotes.trim() || null,
        items: validItems.map((l) => ({
          product_id: l.product_id,
          quantity: Number.parseInt(l.quantity, 10),
          batch_reference: l.batch_reference.trim() || null,
          expiration_status: l.expiration_status,
          expiration_date: l.expiration_status === "known" ? l.expiration_date : null,
        })),
      });
      pushToast({
        tone: "success",
        title: "Draft penerimaan dibuat",
        message: `Nota ${created.receipt_number} siap diperiksa lalu dikonfirmasi ke stok batch.`,
      });
      setReceiptModalOpen(false);
      await loadAll();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuat penerimaan",
        message: apiErr?.userMessage ?? "Pastikan produk sudah ditautkan ke pemasok.",
      });
    } finally {
      setIsSubmittingReceipt(false);
    }
  };

  const handleConfirmReceipt = async () => {
    if (!confirmingReceipt) return;
    setIsConfirming(true);
    try {
      const confirmed = await consignmentService.confirmReceipt(confirmingReceipt.id);
      pushToast({
        tone: "success",
        title: "Penerimaan terkonfirmasi & masuk stok",
        message: `Nota ${confirmed.receipt_number} telah diposting ke batch inventori FEFO.`,
      });
      setConfirmingReceipt(null);
      setSelectedReceipt(confirmed);
      await loadAll();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mengonfirmasi penerimaan",
        message: apiErr?.userMessage ?? "Coba kembali.",
      });
    } finally {
      setIsConfirming(false);
    }
  };

  const handleCreateAgreement = async () => {
    if (!agSupplierId || !agNumber.trim() || !agSummary.trim()) return;
    setIsSavingAgreement(true);
    try {
      const termsData =
        agScheme === "percentage"
          ? {
              scheme: "percentage_split",
              supplier_share_percentage: Number(agSupplierPct).toFixed(2),
              store_commission_percentage: Number(agStorePct).toFixed(2),
            }
          : {
              scheme: "fixed_unit_price",
              supplier_unit_price: Number(agFixedPrice).toFixed(2),
            };
      await consignmentService.createAgreement({
        supplier_id: agSupplierId,
        agreement_number: agNumber.trim(),
        terms_summary: agSummary.trim(),
        terms_data: termsData,
        effective_from: agEffectiveFrom,
        initial_status: "pending_approval",
      });
      pushToast({
        tone: "success",
        title: "Perjanjian diajukan",
        message: "Menunggu persetujuan Pemilik Toko sebelum berlaku pada penerimaan konsinyasi.",
      });
      setAgreementModalOpen(false);
      await loadAll();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan perjanjian",
        message: apiErr?.userMessage ?? "Periksa nomor perjanjian dan ketentuan bagi hasil.",
      });
    } finally {
      setIsSavingAgreement(false);
    }
  };

  const handleApproveAgreement = async (ag: AgreementItem) => {
    try {
      await consignmentService.approveAgreement(ag.id);
      pushToast({
        tone: "success",
        title: "Perjanjian disetujui & aktif",
        message: `${ag.agreement_number} kini berlaku untuk penerimaan barang pemasok.`,
      });
      await loadAll();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyetujui perjanjian",
        message: apiErr?.userMessage ?? "Hanya Pemilik Toko yang berwenang menyetujui.",
      });
    }
  };

  const receiptColumns: DataTableColumn<ConsignmentReceipt>[] = [
    {
      key: "number",
      header: "Nota & Pemasok",
      render: (row) => (
        <div>
          <p className="font-mono text-sm font-semibold text-text-primary">{row.receipt_number}</p>
          <p className="text-xs text-text-secondary">
            {supplierMap[row.supplier_id]?.name ?? row.supplier_id} &middot;{" "}
            {formatDateTimeID(row.received_at)}
          </p>
        </div>
      ),
    },
    {
      key: "items",
      header: "Ringkasan Item",
      render: (row) => (
        <span className="text-sm tabular-nums">
          {row.items.length} jenis ({formatNumber(row.items.reduce((s, i) => s + i.quantity_received, 0))} unit)
        </span>
      ),
    },
    {
      key: "status",
      header: "Status & Stok",
      render: (row) => (
        <div className="flex flex-wrap gap-1.5">
          <StatusBadge
            tone={
              row.status === "confirmed"
                ? "success"
                : row.status === "cancelled"
                  ? "danger"
                  : "warning"
            }
            label={
              row.status === "confirmed"
                ? "Terkonfirmasi"
                : row.status === "cancelled"
                  ? "Dibatalkan"
                  : "Draft"
            }
          />
          {row.inventory_posting_status === "posted" ? (
            <Badge tone="info">Masuk Batch</Badge>
          ) : null}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) => (
        <div className="flex justify-end gap-1.5">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setSelectedReceipt(row)}
            leftIcon={<FileText className="h-3.5 w-3.5" />}
          >
            Nota Digital
          </Button>
          {row.status === "confirmed" && supplierMap[row.supplier_id] ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                const sup = supplierMap[row.supplier_id];
                if (!sup) return;
                const itemsText = row.items
                  .map((i) => `${i.product_name_snapshot} (${i.quantity_received} ${i.unit_snapshot})`)
                  .join(", ");
                setWaReceiptTarget({
                  supplier: sup,
                  detail: `Nota ${row.receipt_number}: ${itemsText}`,
                });
              }}
              leftIcon={<MessageCircle className="h-3.5 w-3.5 text-success" />}
            >
              WA
            </Button>
          ) : null}
          {canConfirmReceipt && row.status === "draft" ? (
            <Button
              variant="primary"
              size="sm"
              onClick={() => setConfirmingReceipt(row)}
              leftIcon={<CheckCircle2 className="h-3.5 w-3.5" />}
            >
              Konfirmasi
            </Button>
          ) : null}
        </div>
      ),
    },
  ];

  const agreementColumns: DataTableColumn<AgreementItem>[] = [
    {
      key: "agreement",
      header: "Nomor & Pemasok",
      render: (row) => (
        <div>
          <p className="font-mono text-sm font-semibold">{row.agreement_number}</p>
          <p className="text-xs text-text-secondary">
            {supplierMap[row.supplier_id]?.name ?? row.supplier_id} &middot; v{row.version}
          </p>
        </div>
      ),
    },
    {
      key: "terms",
      header: "Ketentuan Bagi Hasil",
      render: (row) => (
        <div>
          <p className="text-sm text-text-primary">{row.terms_summary}</p>
          <p className="text-xs text-text-muted">Berlaku mulai {formatDateID(row.effective_from)}</p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <StatusBadge
          tone={
            row.status === "active"
              ? "success"
              : row.status === "pending_approval"
                ? "warning"
                : "neutral"
          }
          label={
            row.status === "active"
              ? "Aktif"
              : row.status === "pending_approval"
                ? "Menunggu Persetujuan"
                : row.status
          }
        />
      ),
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) =>
        canApproveAgreements && row.status === "pending_approval" ? (
          <Button
            variant="primary"
            size="sm"
            onClick={() => void handleApproveAgreement(row)}
            leftIcon={<CheckCircle2 className="h-3.5 w-3.5" />}
          >
            Setujui
          </Button>
        ) : (
          <span className="text-xs text-text-muted">-</span>
        ),
    },
  ];

  const activeAgreementsForSelected = agreements.filter(
    (a) => a.supplier_id === recSupplierId && a.status === "active",
  );

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Penerimaan Konsinyasi"
        description="Kelola barang titip jual pemasok, perjanjian bagi hasil, dan konfirmasi penerimaan."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Penerimaan Konsinyasi" }]}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <FeatureStatusBadge status="optional" label="Modul Opsional" />
            {capabilities ? (
              <FeatureStatusBadge
                status={capabilities.whatsapp.status}
                label={`WhatsApp: ${capabilities.whatsapp.label}`}
              />
            ) : null}
            {canManageAgreements ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setAgSupplierId(suppliers[0]?.id ?? "");
                  setAgNumber(`AGR-${Date.now().toString().slice(-6)}`);
                  setAgreementModalOpen(true);
                }}
                leftIcon={<Plus className="h-4 w-4" />}
              >
                Perjanjian Baru
              </Button>
            ) : null}
            {canCreateReceipt ? (
              <Button
                variant="primary"
                size="sm"
                onClick={() => {
                  setRecSupplierId(suppliers[0]?.id ?? "");
                  setReceiptModalOpen(true);
                }}
                leftIcon={<Plus className="h-4 w-4" />}
              >
                Catat Barang Masuk
              </Button>
            ) : null}
          </div>
        }
      />

      <Alert
        tone="info"
        title="Pemisahan Jalur Pemasok & Konsinyasi"
        message="Pembelian bahan baku toko dicatat pemilik melalui Scan Nota (jalur utama). Modul konsinyasi ini dan pengiriman WhatsApp pemasok bersifat opsional, dan tidak pernah mewajibkan pemasok mengetik ulang seluruh isi nota."
      />

      {/* Supplier QR Identification Strip (FR-015) */}
      {canCreateReceipt ? (
        <Card variant="tonal-blue">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex min-w-0 flex-1 items-start gap-3">
              <span className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-primary text-primary-foreground">
                <QrCode className="h-5 w-5" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <h2 className="text-base font-bold text-text-primary">
                  Identifikasi Cepat dengan QR Pemasok
                </h2>
                <p className="text-xs text-text-secondary">
                  Pindai QR identitas pemasok Kulakan (`KULAKAN:SUPPLIER:V1:...`). QRIS pembayaran
                  akan ditolak otomatis oleh sistem.
                </p>
              </div>
            </div>

            <div className="flex shrink-0 flex-col gap-2 sm:flex-row sm:items-center">
              <Input
                aria-label="Kode QR pemasok"
                placeholder="Tempel / scan payload QR pemasok..."
                value={qrInput}
                onChange={(e) => setQrInput(e.target.value)}
                containerClassName="w-full sm:w-64"
              />
              <Button
                variant="primary"
                size="sm"
                isLoading={isScanningQr}
                disabled={!qrInput.trim()}
                onClick={() => void verifySupplierQrPayload(qrInput)}
              >
                Verifikasi QR
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => (cameraActive ? stopCamera() : void startCameraScan())}
                leftIcon={cameraActive ? <XCircle className="h-4 w-4" /> : <Camera className="h-4 w-4" />}
              >
                {cameraActive ? "Tutup Kamera" : "Buka Kamera"}
              </Button>
            </div>
          </div>

          {qrInvalidError ? (
            <ScenarioAlert
              scenario="invalid_supplier_qr"
              onDismiss={() => setQrInvalidError(false)}
              className="mt-3"
            />
          ) : null}

          {cameraActive ? (
            <div className="mt-4 overflow-hidden rounded-2xl border border-border bg-black">
              <video ref={videoRef} className="mx-auto max-h-64 w-full object-contain" muted playsInline />
            </div>
          ) : null}
        </Card>
      ) : null}

      <div
        role="tablist"
        aria-label="Sub-navigasi konsinyasi"
        className="sticky top-[5.15rem] z-20 inline-flex w-fit max-w-full flex-nowrap items-center gap-1.5 overflow-x-auto rounded-full border-2 border-border bg-surface/95 p-1.5 shadow-sm backdrop-blur-md"
      >
        {(
          [
            ["receipts", `Berita Acara Penerimaan (${receipts.length})`],
            ["shipments", "Pengiriman Batch QR"],
            ["whatsapp_demo", "Simulator WhatsApp"],
            ["agreements", `Perjanjian Konsinyasi (${agreements.length})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={`min-h-9 shrink-0 whitespace-nowrap rounded-full px-3.5 text-xs font-semibold transition-all cursor-pointer sm:text-sm ${
              tab === key
                ? "bg-primary text-primary-foreground shadow-xs"
                : "bg-surface text-text-secondary border border-border hover:bg-primary-soft hover:text-primary"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "shipments" ? (
        <ShipmentAcceptancePanel
          agreements={agreements}
          canConfirm={canConfirmReceipt}
          preselectedBatchPayload={preselectedBatchPayload}
          onClearPreselectedBatch={() => setPreselectedBatchPayload(null)}
          onAcceptedRealShipment={loadAll}
        />
      ) : tab === "whatsapp_demo" ? (
        <WhatsAppDemoSimulator
          suppliers={suppliers}
          onSimulateAcceptance={(batchQrPayload) => {
            setPreselectedBatchPayload(batchQrPayload);
            setTab("shipments");
          }}
        />
      ) : error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          onRetry={() => void loadAll()}
        />
      ) : tab === "receipts" ? (
        <DataTable
          columns={receiptColumns}
          data={receipts}
          rowKey={(r) => r.id}
          caption="Daftar berita acara penerimaan barang konsinyasi"
          isLoading={isLoading}
          emptyState={
            <EmptyState
              title="Belum ada penerimaan konsinyasi"
              description="Pindai QR pemasok atau klik Catat Barang Masuk untuk membuat nota titip jual digital."
            />
          }
        />
      ) : (
        <DataTable
          columns={agreementColumns}
          data={agreements}
          rowKey={(a) => a.id}
          caption="Daftar perjanjian bagi hasil konsinyasi"
          isLoading={isLoading}
          emptyState={
            <EmptyState
              title="Belum ada perjanjian konsinyasi"
              description="Buat perjanjian bagi hasil untuk setiap mitra pemasok sesuai kesepakatan toko."
            />
          }
        />
      )}

      {/* Create Receipt Modal */}
      <Modal
        open={receiptModalOpen}
        onClose={() => setReceiptModalOpen(false)}
        title="Catat Penerimaan Barang Konsinyasi"
        description="Simpan sebagai draft untuk pemeriksaan, lalu konfirmasi agar masuk ke batch inventori."
        size="lg"
        footer={
          <>
            <Button variant="outline" onClick={() => setReceiptModalOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isSubmittingReceipt}
              disabled={!recSupplierId || !recAgreementId}
              onClick={() => void handleCreateReceipt()}
            >
              Simpan Draft Penerimaan
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Select
              label="Mitra Pemasok"
              required
              value={recSupplierId}
              onChange={(e) => setRecSupplierId(e.target.value)}
              placeholder="Pilih pemasok..."
              options={suppliers
                .filter((s) => s.cooperation_status === "active")
                .map((s) => ({ value: s.id, label: `${s.name} (${s.supplier_code})` }))}
            />
            <Select
              label="Perjanjian Konsinyasi Aktif"
              required
              value={recAgreementId}
              onChange={(e) => setRecAgreementId(e.target.value)}
              placeholder="Pilih perjanjian aktif..."
              options={activeAgreementsForSelected.map((a) => ({
                value: a.id,
                label: `${a.agreement_number} — ${a.terms_summary}`,
              }))}
            />
          </div>

          {recSupplierId && activeAgreementsForSelected.length === 0 ? (
            <Alert
              tone="warning"
              message="Pemasok ini belum memiliki perjanjian konsinyasi berstatus Aktif. Buat & setujui perjanjian terlebih dahulu."
            />
          ) : null}

          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <p className="text-sm font-semibold text-text-primary">Daftar Barang Diterima</p>
              <Button
                variant="outline"
                size="sm"
                onClick={() =>
                  setDraftLines((prev) => [
                    ...prev,
                    {
                      product_id: "",
                      quantity: "10",
                      batch_reference: "",
                      expiration_status: "known",
                      expiration_date: "",
                    },
                  ])
                }
                leftIcon={<Plus className="h-3.5 w-3.5" />}
              >
                Tambah Baris
              </Button>
            </div>

            {draftLines.map((line, idx) => (
              <div
                key={idx}
                className="grid grid-cols-1 gap-2.5 rounded-2xl border border-border bg-surface-subtle p-3 sm:grid-cols-12"
              >
                <div className="sm:col-span-4">
                  <Select
                    label="Produk"
                    value={line.product_id}
                    onChange={(e) =>
                      setDraftLines((prev) =>
                        prev.map((row, i) =>
                          i === idx ? { ...row, product_id: e.target.value } : row,
                        ),
                      )
                    }
                    placeholder="Pilih produk pemasok..."
                    options={supplierProducts.map((sp) => ({
                      value: sp.product_id,
                      label: `${sp.product_name} (${sp.product_unit})`,
                    }))}
                  />
                </div>
                <div className="sm:col-span-2">
                  <Input
                    label="Jumlah"
                    type="number"
                    min="1"
                    value={line.quantity}
                    onChange={(e) =>
                      setDraftLines((prev) =>
                        prev.map((row, i) =>
                          i === idx ? { ...row, quantity: e.target.value } : row,
                        ),
                      )
                    }
                  />
                </div>
                <div className="sm:col-span-3">
                  <Select
                    label="Status Tanggal"
                    value={line.expiration_status}
                    onChange={(e) =>
                      setDraftLines((prev) =>
                        prev.map((row, i) =>
                          i === idx
                            ? { ...row, expiration_status: e.target.value as ExpirationStatus }
                            : row,
                        ),
                      )
                    }
                    options={[
                      { value: "known", label: "Diketahui" },
                      { value: "unknown_needs_inspection", label: "Perlu Cek Label" },
                      { value: "not_applicable", label: "Tanpa Kedaluwarsa" },
                    ]}
                  />
                </div>
                <div className="sm:col-span-2">
                  {line.expiration_status === "known" ? (
                    <Input
                      label="Tanggal Exp"
                      type="date"
                      value={line.expiration_date}
                      onChange={(e) =>
                        setDraftLines((prev) =>
                          prev.map((row, i) =>
                            i === idx ? { ...row, expiration_date: e.target.value } : row,
                          ),
                        )
                      }
                    />
                  ) : null}
                </div>
                <div className="flex items-end justify-end sm:col-span-1">
                  {draftLines.length > 1 ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setDraftLines((prev) => prev.filter((_, i) => i !== idx))}
                      className="text-danger"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>

          <Textarea
            label="Catatan Penerimaan (Opsional)"
            value={recNotes}
            onChange={(e) => setRecNotes(e.target.value)}
          />
        </div>
      </Modal>

      <ConfirmationDialog
        open={Boolean(confirmingReceipt)}
        onClose={() => setConfirmingReceipt(null)}
        onConfirm={handleConfirmReceipt}
        title="Konfirmasi Penerimaan & Posting ke Stok?"
        description={`Konfirmasi nota ${confirmingReceipt?.receipt_number ?? ""} akan langsung membuat batch inventori konsinyasi dan mengunci perubahan isi nota.`}
        confirmLabel="Ya, Konfirmasi"
        isLoading={isConfirming}
      />

      {/* Digital Consignment Handover Receipt Drawer */}
      <Drawer
        open={Boolean(selectedReceipt)}
        onClose={() => setSelectedReceipt(null)}
        title={`Nota Digital ${selectedReceipt?.receipt_number ?? ""}`}
        side="right"
      >
        {selectedReceipt ? (
          <div className="flex flex-col gap-4">
            <Card variant="tonal-yellow" padding="sm">
              <p className="text-xs font-semibold text-on-secondary-container">
                Nota Titip Jual Digital
              </p>
              <p className="mt-1 font-mono text-base font-bold">{selectedReceipt.receipt_number}</p>
              <p className="text-xs text-text-secondary">
                Pemasok: {supplierMap[selectedReceipt.supplier_id]?.name ?? selectedReceipt.supplier_id}
              </p>
              <p className="text-xs text-text-secondary">
                Diterima: {formatDateTimeID(selectedReceipt.received_at)}
              </p>
            </Card>

            <ul className="flex flex-col gap-2.5">
              {selectedReceipt.items.map((item) => (
                <li key={item.id} className="rounded-2xl border border-border p-3 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <p className="font-semibold">{item.product_name_snapshot}</p>
                    <span className="font-semibold tabular-nums">
                      {item.quantity_received} {item.unit_snapshot}
                    </span>
                  </div>
                  <div className="mt-1.5">
                    <DateTapeLabel
                      expiryDate={item.expiration_date}
                      expirationStatus={item.expiration_status}
                    />
                  </div>
                  {item.quantity_remaining !== null ? (
                    <p className="mt-2 text-xs text-text-secondary tabular-nums">
                      Sisa: {item.quantity_remaining} &middot; Rusak: {item.quantity_damaged ?? 0}{" "}
                      &middot; Retur: {item.quantity_returned ?? 0}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </Drawer>

      {/* Create Agreement Modal */}
      <Modal
        open={agreementModalOpen}
        onClose={() => setAgreementModalOpen(false)}
        title="Buat Perjanjian Konsinyasi"
        description="Skema pembagian hasil wajib ditentukan eksplisit per mitra pemasok."
        footer={
          <>
            <Button variant="outline" onClick={() => setAgreementModalOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isSavingAgreement}
              disabled={!agSupplierId || !agNumber.trim() || !agSummary.trim()}
              onClick={() => void handleCreateAgreement()}
            >
              Ajukan Perjanjian
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <Select
            label="Mitra Pemasok"
            required
            value={agSupplierId}
            onChange={(e) => setAgSupplierId(e.target.value)}
            options={suppliers.map((s) => ({ value: s.id, label: `${s.name} (${s.supplier_code})` }))}
          />
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <Input
              label="Nomor Perjanjian"
              required
              value={agNumber}
              onChange={(e) => setAgNumber(e.target.value)}
            />
            <Input
              label="Tanggal Mulai Berlaku"
              type="date"
              required
              value={agEffectiveFrom}
              onChange={(e) => setAgEffectiveFrom(e.target.value)}
            />
          </div>
          <Select
            label="Skema Bagi Hasil"
            value={agScheme}
            onChange={(e) => setAgScheme(e.target.value as "percentage" | "fixed_unit_price")}
            options={[
              { value: "percentage", label: "Persentase Bagi Hasil (Pemasok / Toko)" },
              { value: "fixed_unit_price", label: "Harga Setoran Tetap per Unit" },
            ]}
          />
          {agScheme === "percentage" ? (
            <div className="grid grid-cols-2 gap-3.5">
              <Input
                label="Hak Pemasok (%)"
                type="number"
                value={agSupplierPct}
                onChange={(e) => {
                  setAgSupplierPct(e.target.value);
                  const rem = 100 - Number(e.target.value);
                  if (Number.isFinite(rem) && rem >= 0) setAgStorePct(String(rem));
                }}
              />
              <Input
                label="Komisi Toko (%)"
                type="number"
                value={agStorePct}
                onChange={(e) => setAgStorePct(e.target.value)}
              />
            </div>
          ) : (
            <Input
              label="Harga Setoran Pemasok per Unit (Rp)"
              type="number"
              required
              value={agFixedPrice}
              onChange={(e) => setAgFixedPrice(e.target.value)}
            />
          )}
          <Input
            label="Ringkasan Ketentuan"
            required
            placeholder="Contoh: Bagi hasil 80% pemasok / 20% toko"
            value={agSummary}
            onChange={(e) => setAgSummary(e.target.value)}
          />
        </div>
      </Modal>

      <SupplierWhatsAppSendModal
        supplier={waReceiptTarget?.supplier ?? null}
        templates={waTemplates}
        initialTemplateKey="wa_web_supplier_receipt"
        initialDetail={waReceiptTarget?.detail ?? ""}
        canManagePhone={canManageSuppliers}
        onClose={() => setWaReceiptTarget(null)}
        onPhoneConfirmed={() => void loadAll()}
      />
    </div>
  );
}
