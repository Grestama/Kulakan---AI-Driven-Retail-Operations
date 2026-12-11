"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowRight,
  Bot,
  FlaskConical,
  MessageSquare,
  QrCode,
  RotateCcw,
  Send,
  ShieldAlert,
} from "lucide-react";
import { supplierService, whatsappService } from "@/services";
import { formatDateTimeID } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { DemoSimulationResponse, WhatsAppConfigResponse } from "@/types/shipment";
import type { SupplierItem } from "@/types/supplier";
import { Alert, EmptyState, useToast } from "@/components/feedback";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Input,
  Select,
} from "@/components/ui";

export interface WhatsAppDemoSimulatorProps {
  suppliers: SupplierItem[];
  onSimulateAcceptance?: (batchQrPayload: string) => void;
}

export function WhatsAppDemoSimulator({
  suppliers,
  onSimulateAcceptance,
}: WhatsAppDemoSimulatorProps) {
  const { pushToast } = useToast();

  const [config, setConfig] = React.useState<WhatsAppConfigResponse | null>(null);
  const [selectedSupplierId, setSelectedSupplierId] = React.useState("");
  const [sampleProductHint, setSampleProductHint] = React.useState("Keripik Singkong");
  const [messageInput, setMessageInput] = React.useState("");
  const [simState, setSimState] = React.useState<DemoSimulationResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState(false);
  const [isSending, setIsSending] = React.useState(false);
  const [sendError, setSendError] = React.useState<string | null>(null);

  const selectedSupplier = React.useMemo(
    () => suppliers.find((s) => s.id === selectedSupplierId) ?? null,
    [suppliers, selectedSupplierId],
  );

  React.useEffect(() => {
    void whatsappService
      .getConfig()
      .then(setConfig)
      .catch(() => {
        // Non-blocking
      });
  }, []);

  React.useEffect(() => {
    if (!selectedSupplierId && suppliers.length > 0) {
      const preferred =
        suppliers.find((s) => s.cooperation_status === "active" && s.whatsapp_phone_verified) ??
        suppliers.find((s) => s.cooperation_status === "active") ??
        suppliers[0];
      if (preferred) {
        setSelectedSupplierId(preferred.id);
      }
    }
  }, [suppliers, selectedSupplierId]);

  const loadHistory = React.useCallback(async (supplierId: string) => {
    if (!supplierId) return;
    setIsLoading(true);
    setSendError(null);
    try {
      const [history, linkedProducts] = await Promise.all([
        whatsappService.getDemoHistory(supplierId),
        supplierService.listSupplierProducts(supplierId).catch(() => null),
      ]);
      setSimState(history);
      const firstActive = linkedProducts?.items.find((i) => i.relationship_status === "active");
      if (firstActive) {
        setSampleProductHint(firstActive.product_name);
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        setSendError(err.userMessage);
      }
    } finally {
      setIsLoading(false);
    }
  }, []);

  React.useEffect(() => {
    if (selectedSupplierId) {
      void loadHistory(selectedSupplierId);
    }
  }, [selectedSupplierId, loadHistory]);

  const handleSendMessage = async (textToSend?: string) => {
    const text = (textToSend ?? messageInput).trim();
    if (!selectedSupplierId || !text) return;
    setIsSending(true);
    setSendError(null);
    try {
      const res = await whatsappService.simulateDemoMessage({
        supplier_id: selectedSupplierId,
        message_text: text,
      });
      setSimState(res);
      if (!textToSend) {
        setMessageInput("");
      }
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? err.userMessage
          : "Gagal mengirim pesan simulasi ke bot WhatsApp.";
      setSendError(msg);
    } finally {
      setIsSending(false);
    }
  };

  const handleReset = async () => {
    if (!selectedSupplierId) return;
    setIsSending(true);
    try {
      const res = await whatsappService.resetDemoSession(selectedSupplierId);
      setSimState(res);
      pushToast({
        tone: "info",
        title: "Sesi Demo Direset",
        message: "Percakapan simulator kembali ke status awal (`idle`).",
      });
    } catch {
      // Ignore
    } finally {
      setIsSending(false);
    }
  };

  const latestShipment = simState?.shipment ?? null;

  return (
    <div className="flex flex-col gap-5">
      <Alert
        tone="warning"
        title="Simulator Interaktif Mode Demo (Terisolasi dari Produksi)"
        message={`Mode runtime saat ini: ${
          config?.mode === "production"
            ? "Produksi Meta Cloud API (Webhook: " + config.webhook_callback_path + ")"
            : "Demo Interaktif (`whatsapp_mode=demo`)"
        }. Seluruh pengiriman dari simulator ini memakai pipeline chatbot resmi yang sama, namun ditandai is_demo=true dan tidak pernah memodifikasi stok nyata, batch FEFO, atau bagi hasil toko.`}
      />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card padding="md" className="lg:col-span-2">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <MessageSquare className="h-4 w-4 text-primary" aria-hidden="true" />
                <CardTitle className="text-sm">Percakapan WhatsApp Pemasok (Demo)</CardTitle>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone="warning">
                  <FlaskConical className="mr-1 inline h-3 w-3" aria-hidden="true" />
                  SIMULATOR DEMO
                </Badge>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  isLoading={isSending}
                  leftIcon={<RotateCcw className="h-3.5 w-3.5" />}
                  onClick={() => void handleReset()}
                >
                  Reset Sesi
                </Button>
              </div>
            </div>
          </CardHeader>

          <CardContent className="flex flex-col gap-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Select
                label="Pilih Mitra Pemasok Simulasi"
                value={selectedSupplierId}
                onChange={(e) => setSelectedSupplierId(e.target.value)}
                options={suppliers.map((s) => ({
                  value: s.id,
                  label: `${s.name} ${s.whatsapp_phone_verified && s.whatsapp_phone_e164 ? `(${s.whatsapp_phone_e164})` : "(WA Belum Verifikasi)"}`,
                }))}
              />
              <div className="flex flex-col justify-end rounded-xl border border-border bg-surface-subtle px-3 py-2 text-xs">
                <span className="text-[11px] text-text-muted">Identitas Pengirim WhatsApp</span>
                <span className="font-mono font-semibold text-text-primary">
                  {selectedSupplier?.whatsapp_phone_e164 ?? "Belum ada nomor WA"} ·{" "}
                  {selectedSupplier?.whatsapp_phone_verified ? "Terverifikasi" : "Belum Verifikasi"}
                </span>
              </div>
            </div>

            {sendError ? <Alert tone="danger" title="Simulasi Ditolak" message={sendError} /> : null}

            <div className="flex max-h-80 min-h-[220px] flex-col gap-2.5 overflow-y-auto rounded-2xl border border-border bg-surface-subtle p-3.5">
              {isLoading ? (
                <p className="text-xs text-text-muted">Memuat riwayat chat simulator...</p>
              ) : !simState || simState.messages.length === 0 ? (
                <EmptyState
                  title="Belum ada pesan simulator"
                  description="Coba kirim daftar barang (misal: `10 Nama Produk`) lalu balas `YA` setelah bot menampilkan ringkasan."
                />
              ) : (
                simState.messages.map((msg) => {
                  const isInbound = msg.direction === "inbound";
                  return (
                    <div
                      key={msg.id}
                      className={`flex ${isInbound ? "justify-end" : "justify-start"}`}
                    >
                      <div
                        className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs shadow-2xs ${
                          isInbound
                            ? "bg-primary text-primary-foreground"
                            : "border border-border bg-surface text-text-primary"
                        }`}
                      >
                        <div className="mb-1 flex items-center gap-1.5 text-[10px] opacity-80">
                          {isInbound ? (
                            <span>Pemasok ({msg.sender_phone_e164})</span>
                          ) : (
                            <span className="inline-flex items-center gap-1 font-semibold">
                              <Bot className="h-3 w-3" aria-hidden="true" /> Bot Kulakan
                            </span>
                          )}
                          <span>· {formatDateTimeID(msg.created_at)}</span>
                        </div>
                        <p className="whitespace-pre-wrap leading-relaxed">{msg.message_text}</p>
                      </div>
                    </div>
                  );
                })
              )}
            </div>

            <div className="flex flex-wrap gap-1.5">
              {[
                { label: "Katalog", text: "katalog" },
                { label: `Kirim 12 ${sampleProductHint}`, text: `12 ${sampleProductHint}` },
                { label: "Konfirmasi (YA)", text: "YA" },
                { label: "Batalkan (BATAL)", text: "BATAL" },
              ].map((chip) => (
                <button
                  key={chip.label}
                  type="button"
                  disabled={isSending || !selectedSupplierId}
                  onClick={() => void handleSendMessage(chip.text)}
                  className="rounded-full border border-border bg-surface px-3 py-1 text-[11px] font-medium text-text-secondary transition-colors hover:border-primary hover:text-primary cursor-pointer disabled:opacity-50"
                >
                  {chip.label}
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleSendMessage();
              }}
              className="flex items-end gap-2"
            >
              <Input
                aria-label="Ketik pesan WhatsApp simulasi"
                placeholder={`Contoh: 12 ${sampleProductHint}`}
                disabled={isSending || !selectedSupplierId}
                value={messageInput}
                onChange={(e) => setMessageInput(e.target.value)}
                containerClassName="flex-1"
              />
              <Button
                type="submit"
                variant="primary"
                isLoading={isSending}
                disabled={!selectedSupplierId || !messageInput.trim()}
                leftIcon={<Send className="h-4 w-4" />}
              >
                Kirim
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card padding="md">
          <CardHeader>
            <CardTitle className="flex items-center gap-1.5 text-sm">
              <QrCode className="h-4 w-4 text-primary" aria-hidden="true" />
              Output Batch Delivery QR
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-xs">
            <div className="rounded-xl border border-border bg-surface-subtle px-3 py-2">
              <span className="text-[11px] text-text-muted">Status Sesi Bot:</span>{" "}
              <strong className="font-mono text-text-primary">
                {simState?.session_state ?? "idle"}
              </strong>
            </div>

            {simState?.draft_items && simState.draft_items.length > 0 ? (
              <div className="rounded-xl border border-primary-border bg-primary-soft/30 p-3">
                <p className="font-semibold text-text-primary">
                  Draft Menunggu Konfirmasi Pemasok (`YA`):
                </p>
                <ul className="mt-1.5 list-disc space-y-1 pl-4 text-text-secondary">
                  {simState.draft_items.map((d) => (
                    <li key={d.product_id}>
                      {d.product_name}: {d.quantity} {d.unit}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {latestShipment ? (
              <div className="flex flex-col items-center gap-3 rounded-2xl border border-border bg-surface-subtle p-3.5 text-center">
                <div className="flex w-full items-center justify-between gap-2">
                  <span className="font-mono text-xs font-bold text-text-primary">
                    {latestShipment.shipment_number}
                  </span>
                  <Badge tone="warning">DEMO</Badge>
                </div>
                {latestShipment.batch_qr_svg ? (
                  <div
                    className="rounded-xl border border-border bg-white p-2.5"
                    dangerouslySetInnerHTML={{ __html: latestShipment.batch_qr_svg }}
                  />
                ) : null}
                <p className="w-full break-all rounded-lg border border-border bg-surface px-2 py-1 font-mono text-[10px] text-text-muted">
                  {latestShipment.batch_qr_payload}
                </p>
                {onSimulateAcceptance ? (
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    fullWidth
                    leftIcon={<ArrowRight className="h-3.5 w-3.5" />}
                    onClick={() => onSimulateAcceptance(latestShipment.batch_qr_payload)}
                  >
                    Simulasikan Penerimaan Batch Ini
                  </Button>
                ) : null}
                <Link
                  href={`/supplier-portal/shipments/${encodeURIComponent(latestShipment.batch_qr_code)}`}
                  className="text-[11px] font-semibold text-primary underline underline-offset-2"
                >
                  Link Tracking Pemasok (wajib login Google)
                </Link>
              </div>
            ) : (
              <div className="flex items-start gap-2 rounded-xl border border-border bg-surface-subtle p-3 text-text-muted">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                <p>
                  Kirim daftar barang lalu konfirmasi dengan <code>YA</code> untuk menerbitkan
                  Batch Delivery QR &amp; tautan pelacakan demo.
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
