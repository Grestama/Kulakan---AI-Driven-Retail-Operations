"use client";

import * as React from "react";
import { CheckCircle2, ClipboardCopy, ExternalLink, MessageCircle, Phone } from "lucide-react";
import { supplierService } from "@/services";
import type { SupplierItem } from "@/types/supplier";
import type {
  SupplierWhatsAppTemplateKey,
  SupplierWhatsAppTemplatesResponse,
} from "@/types/whatsappOps";
import {
  buildWhatsAppWebUrl,
  formatTodayShortID,
  normalizeWhatsAppPhone,
  renderWhatsAppTemplate,
} from "@/lib/utils/whatsapp";
import { ApiClientError } from "@/types/api";
import { Modal, useToast } from "@/components/feedback";
import { Badge, Button, Input, Textarea } from "@/components/ui";

interface SupplierWhatsAppSendModalProps {
  supplier: SupplierItem | null;
  templates: SupplierWhatsAppTemplatesResponse | null;
  initialTemplateKey?: SupplierWhatsAppTemplateKey;
  initialDetail?: string;
  initialLink?: string;
  canManagePhone?: boolean;
  onClose: () => void;
  onPhoneConfirmed?: (updatedPhoneE164: string) => void;
}

export function SupplierWhatsAppSendModal({
  supplier,
  templates,
  initialTemplateKey = "wa_web_supplier_confirm",
  initialDetail = "",
  initialLink = "",
  canManagePhone = false,
  onClose,
  onPhoneConfirmed,
}: SupplierWhatsAppSendModalProps) {
  const { pushToast } = useToast();

  const [templateKey, setTemplateKey] =
    React.useState<SupplierWhatsAppTemplateKey>(initialTemplateKey);
  const [detail, setDetail] = React.useState(initialDetail);
  const [messageText, setMessageText] = React.useState("");

  // Inline phone confirmation state (when supplier has no confirmed WA yet or user clicks "Ubah")
  const [editingPhone, setEditingPhone] = React.useState(false);
  const [phoneInput, setPhoneInput] = React.useState("");
  const [phoneConfirmInput, setPhoneConfirmInput] = React.useState("");
  const [isConfirmingPhone, setIsConfirmingPhone] = React.useState(false);
  const [confirmedPhoneOverride, setConfirmedPhoneOverride] = React.useState<string | null>(null);
  const [confirmedFlagOverride, setConfirmedFlagOverride] = React.useState<boolean | null>(null);

  const effectivePhone = confirmedPhoneOverride ?? supplier?.whatsapp_phone_e164 ?? null;
  const isVerified = confirmedFlagOverride ?? Boolean(supplier?.whatsapp_phone_verified);

  React.useEffect(() => {
    if (!supplier) return;
    setTemplateKey(initialTemplateKey);
    setDetail(initialDetail);
    setConfirmedPhoneOverride(null);
    setConfirmedFlagOverride(null);
    const seedPhone = supplier.whatsapp_phone_e164 ?? supplier.phone ?? "";
    setPhoneInput(seedPhone);
    setPhoneConfirmInput(supplier.whatsapp_phone_verified ? seedPhone : "");
    setEditingPhone(!supplier.whatsapp_phone_e164 || !supplier.whatsapp_phone_verified);
  }, [supplier, initialTemplateKey, initialDetail]);

  // Re-render message whenever template, detail, or supplier changes
  React.useEffect(() => {
    if (!supplier) return;
    const tpl =
      templates?.items.find((i) => i.key === templateKey) ?? templates?.items[0] ?? null;
    const rawBody =
      tpl?.body ??
      "Halo {nama_pemasok}, ini {nama_toko}. Mohon konfirmasi koordinasi pasokan ({kode_pemasok}).";
    const rendered = renderWhatsAppTemplate(rawBody, {
      "{nama_pemasok}": supplier.name,
      "{kode_pemasok}": supplier.supplier_code,
      "{nama_toko}": templates?.store_name ?? "Toko Kami",
      "{tanggal}": formatTodayShortID(),
      "{detail}": detail || "-",
      "{link}": initialLink || "-",
    });
    setMessageText(rendered);
  }, [supplier, templates, templateKey, detail, initialLink]);

  const normPrimary = React.useMemo(() => normalizeWhatsAppPhone(phoneInput), [phoneInput]);
  const normConfirm = React.useMemo(
    () => normalizeWhatsAppPhone(phoneConfirmInput),
    [phoneConfirmInput],
  );
  const phonesMatch = Boolean(normPrimary && normConfirm && normPrimary.e164 === normConfirm.e164);

  const waUrl = React.useMemo(
    () => buildWhatsAppWebUrl(effectivePhone, messageText),
    [effectivePhone, messageText],
  );

  const handleConfirmPhone = async () => {
    if (!supplier || !normPrimary || !phonesMatch) return;
    setIsConfirmingPhone(true);
    try {
      const res = await supplierService.verifySupplierWhatsApp(supplier.id, normPrimary.e164, true);
      setConfirmedPhoneOverride(res.whatsapp_phone_e164);
      setConfirmedFlagOverride(res.whatsapp_phone_verified);
      setEditingPhone(false);
      if (res.whatsapp_phone_e164) {
        onPhoneConfirmed?.(res.whatsapp_phone_e164);
      }
      pushToast({ tone: "success", title: "Nomor WhatsApp terkonfirmasi" });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Konfirmasi nomor gagal",
        message: apiErr?.userMessage ?? "Periksa format nomor dan pastikan belum dipakai mitra lain.",
      });
    } finally {
      setIsConfirmingPhone(false);
    }
  };

  const needsDetail =
    templateKey === "wa_web_supplier_receipt" || templateKey === "wa_web_supplier_restock";

  return (
    <Modal
      open={Boolean(supplier)}
      onClose={onClose}
      title={`WhatsApp — ${supplier?.name ?? ""}`}
      size="md"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Tutup
          </Button>
          {waUrl && !editingPhone ? (
            <>
              <Button
                variant="secondary"
                leftIcon={<ClipboardCopy className="h-3.5 w-3.5" />}
                onClick={() => {
                  void navigator.clipboard?.writeText(messageText);
                  pushToast({ tone: "success", title: "Pesan disalin" });
                }}
              >
                Salin
              </Button>
              <a href={waUrl} target="_blank" rel="noopener noreferrer">
                <Button
                  variant="primary"
                  leftIcon={<MessageCircle className="h-4 w-4" />}
                  rightIcon={<ExternalLink className="h-3.5 w-3.5" />}
                >
                  Buka WhatsApp Web
                </Button>
              </a>
            </>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-3.5">
        {/* Phone confirmation bar */}
        {editingPhone && canManagePhone ? (
          <div className="flex flex-col gap-2.5 rounded-2xl border border-border bg-surface-subtle p-3.5">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-text-primary">
                <Phone className="h-3.5 w-3.5 text-primary" />
                Konfirmasi Nomor WhatsApp Pemasok
              </span>
              {effectivePhone ? (
                <button
                  type="button"
                  onClick={() => setEditingPhone(false)}
                  className="text-xs font-medium text-text-muted hover:text-text-primary cursor-pointer"
                >
                  Batal
                </button>
              ) : null}
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <Input
                label="Nomor WhatsApp"
                placeholder="0812xxxxxxxx"
                value={phoneInput}
                onChange={(e) => setPhoneInput(e.target.value)}
              />
              <Input
                label="Ketik Ulang Nomor"
                placeholder="0812xxxxxxxx"
                value={phoneConfirmInput}
                onChange={(e) => setPhoneConfirmInput(e.target.value)}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs">
                {!phoneInput.trim() ? (
                  <span className="text-text-muted">Masukkan format 08... atau +628...</span>
                ) : !normPrimary ? (
                  <span className="text-danger">Format nomor tidak valid</span>
                ) : !phoneConfirmInput.trim() ? (
                  <span className="font-mono text-text-muted">Target: {normPrimary.e164}</span>
                ) : phonesMatch ? (
                  <span className="inline-flex items-center gap-1 font-medium text-success">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Cocok · <span className="font-mono">{normPrimary.e164}</span>
                  </span>
                ) : (
                  <span className="text-danger">Nomor konfirmasi belum sama</span>
                )}
              </div>

              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={!phonesMatch}
                isLoading={isConfirmingPhone}
                leftIcon={<CheckCircle2 className="h-3.5 w-3.5" />}
                onClick={() => void handleConfirmPhone()}
              >
                Konfirmasi Nomor
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle px-3.5 py-2.5 text-xs">
            <div className="flex items-center gap-2">
              <span className="font-mono font-semibold text-text-primary">
                {effectivePhone ?? "Nomor WA belum diset"}
              </span>
              <Badge tone={isVerified ? "success" : "warning"} size="sm">
                {isVerified ? "Terkonfirmasi" : "Belum Konfirmasi"}
              </Badge>
            </div>
            {canManagePhone ? (
              <button
                type="button"
                onClick={() => setEditingPhone(true)}
                className="font-semibold text-primary hover:underline cursor-pointer"
              >
                Ubah / Konfirmasi
              </button>
            ) : null}
          </div>
        )}

        {/* Template selector pills */}
        {templates?.items.length ? (
          <div className="flex flex-wrap gap-1.5">
            {templates.items.map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => setTemplateKey(item.key)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition-all cursor-pointer ${
                  templateKey === item.key
                    ? "border-primary-outline bg-primary text-primary-foreground"
                    : "border-border bg-surface text-text-secondary hover:border-primary hover:text-primary"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        ) : null}

        {needsDetail ? (
          <Input
            label="Detail Barang / Catatan"
            placeholder="Contoh: Bakpia 25 kotak, Nota #REC-001"
            value={detail}
            onChange={(e) => setDetail(e.target.value)}
          />
        ) : null}

        <Textarea
          label="Pesan WhatsApp"
          rows={4}
          value={messageText}
          onChange={(e) => setMessageText(e.target.value)}
        />
      </div>
    </Modal>
  );
}
