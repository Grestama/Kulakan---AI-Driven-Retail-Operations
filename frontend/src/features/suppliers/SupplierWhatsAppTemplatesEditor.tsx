"use client";

import * as React from "react";
import { RotateCcw, Save } from "lucide-react";
import { whatsappOpsService } from "@/services";
import type {
  SupplierWhatsAppTemplateItem,
  SupplierWhatsAppTemplateKey,
  SupplierWhatsAppTemplatesResponse,
} from "@/types/whatsappOps";
import { formatTodayShortID, renderWhatsAppTemplate } from "@/lib/utils/whatsapp";
import { useToast } from "@/components/feedback";
import { Badge, Button, Skeleton, Textarea } from "@/components/ui";

interface SupplierWhatsAppTemplatesEditorProps {
  /** Optional preloaded templates payload to avoid duplicate fetches. */
  initialData?: SupplierWhatsAppTemplatesResponse | null;
  /** Read-only mode when user cannot edit store templates. */
  readOnly?: boolean;
  /** Called after templates are saved or reset so parent components stay in sync. */
  onUpdated?: (data: SupplierWhatsAppTemplatesResponse) => void;
}

export function SupplierWhatsAppTemplatesEditor({
  initialData = null,
  readOnly = false,
  onUpdated,
}: SupplierWhatsAppTemplatesEditorProps) {
  const { pushToast } = useToast();
  const [data, setData] = React.useState<SupplierWhatsAppTemplatesResponse | null>(initialData);
  const [drafts, setDrafts] = React.useState<Record<string, string>>({});
  const [activeKey, setActiveKey] = React.useState<SupplierWhatsAppTemplateKey>(
    "wa_web_supplier_confirm",
  );
  const [isLoading, setIsLoading] = React.useState(!initialData);
  const [isSaving, setIsSaving] = React.useState(false);
  const [isResetting, setIsResetting] = React.useState(false);
  const textareaRef = React.useRef<HTMLTextAreaElement | null>(null);

  const syncFromResponse = React.useCallback((res: SupplierWhatsAppTemplatesResponse) => {
    setData(res);
    const nextDrafts: Record<string, string> = {};
    for (const item of res.items) {
      nextDrafts[item.key] = item.body;
    }
    setDrafts(nextDrafts);
  }, []);

  React.useEffect(() => {
    if (initialData) {
      syncFromResponse(initialData);
      setIsLoading(false);
      return;
    }
    if (typeof whatsappOpsService.getSupplierTemplates !== "function") {
      setIsLoading(false);
      return;
    }
    let mounted = true;
    setIsLoading(true);
    whatsappOpsService
      .getSupplierTemplates()
      .then((res) => {
        if (mounted) syncFromResponse(res);
      })
      .catch(() => {
        if (mounted) {
          pushToast({ tone: "danger", title: "Gagal memuat format chat WhatsApp" });
        }
      })
      .finally(() => {
        if (mounted) setIsLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [initialData, pushToast, syncFromResponse]);

  const activeItem: SupplierWhatsAppTemplateItem | undefined = React.useMemo(
    () => data?.items.find((item) => item.key === activeKey) ?? data?.items[0],
    [data, activeKey],
  );

  const currentBody = activeItem ? (drafts[activeItem.key] ?? activeItem.body) : "";

  const previewText = React.useMemo(() => {
    if (!currentBody) return "";
    return renderWhatsAppTemplate(currentBody, {
      "{nama_pemasok}": "UMKM Bu Sari",
      "{kode_pemasok}": "SUP-001",
      "{nama_toko}": data?.store_name ?? "Toko Anda",
      "{tanggal}": formatTodayShortID(),
      "{detail}": "Bakpia Kacang Hijau 25 kotak",
      "{link}": "https://kulakan.app/supplier-portal/activate?token=...",
    });
  }, [currentBody, data?.store_name]);

  const insertPlaceholder = (token: string) => {
    if (!activeItem || readOnly) return;
    const el = textareaRef.current;
    const prev = drafts[activeItem.key] ?? activeItem.body;
    if (el && typeof el.selectionStart === "number") {
      const start = el.selectionStart;
      const end = el.selectionEnd ?? start;
      const updated = `${prev.slice(0, start)}${token}${prev.slice(end)}`;
      setDrafts((d) => ({ ...d, [activeItem.key]: updated }));
      requestAnimationFrame(() => {
        el.focus();
        const cursor = start + token.length;
        el.setSelectionRange(cursor, cursor);
      });
      return;
    }
    setDrafts((d) => ({ ...d, [activeItem.key]: `${prev} ${token}`.trim() }));
  };

  const handleSave = async () => {
    if (!data || readOnly) return;
    const payload = data.items.map((item) => ({
      key: item.key,
      body: (drafts[item.key] ?? item.body).trim(),
    }));
    if (payload.some((p) => p.body.length < 5)) {
      pushToast({ tone: "warning", title: "Isi pesan minimal 5 karakter" });
      return;
    }
    setIsSaving(true);
    try {
      const updated = await whatsappOpsService.updateSupplierTemplates(payload);
      syncFromResponse(updated);
      onUpdated?.(updated);
      pushToast({ tone: "success", title: "Format chat WhatsApp tersimpan" });
    } catch {
      pushToast({ tone: "danger", title: "Gagal menyimpan format chat" });
    } finally {
      setIsSaving(false);
    }
  };

  const handleResetActive = async () => {
    if (!activeItem || readOnly) return;
    setIsResetting(true);
    try {
      const updated = await whatsappOpsService.resetSupplierTemplates(activeItem.key);
      syncFromResponse(updated);
      onUpdated?.(updated);
      pushToast({ tone: "info", title: `Format "${activeItem.label}" dikembalikan ke default` });
    } catch {
      pushToast({ tone: "danger", title: "Gagal mereset format chat" });
    } finally {
      setIsResetting(false);
    }
  };

  if (isLoading || !data || !activeItem) {
    return <Skeleton className="h-52 w-full rounded-2xl" />;
  }

  return (
    <div className="flex flex-col gap-3.5">
      {/* Compact template selector pills */}
      <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Pilih jenis pesan WhatsApp">
        {data.items.map((item) => {
          const isSelected = item.key === activeItem.key;
          return (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={isSelected}
              onClick={() => setActiveKey(item.key)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-all cursor-pointer ${
                isSelected
                  ? "border-primary-outline bg-primary text-primary-foreground shadow-xs"
                  : "border-border bg-surface text-text-secondary hover:border-primary hover:text-primary"
              }`}
            >
              <span>{item.label}</span>
              {item.is_custom ? (
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    isSelected ? "bg-primary-foreground" : "bg-primary"
                  }`}
                  aria-label="Kustom"
                />
              ) : null}
            </button>
          );
        })}
      </div>

      {/* Click-to-insert placeholder chips */}
      {!readOnly ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-text-muted">Sisipkan:</span>
          {data.placeholders.map((token) => (
            <button
              key={token}
              type="button"
              onClick={() => insertPlaceholder(token)}
              className="rounded-lg border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[11px] text-text-primary transition-colors hover:border-primary hover:bg-primary-soft hover:text-primary cursor-pointer"
            >
              {token}
            </button>
          ))}
        </div>
      ) : null}

      {/* Editor + Live Preview */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <Textarea
          ref={textareaRef}
          label={`Format: ${activeItem.label}`}
          rows={4}
          disabled={readOnly}
          value={currentBody}
          onChange={(e) => setDrafts((d) => ({ ...d, [activeItem.key]: e.target.value }))}
          maxLength={1024}
        />

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-text-secondary">Pratinjau Pesan</span>
            <Badge tone={activeItem.is_custom ? "info" : "neutral"} size="sm">
              {activeItem.is_custom ? "Kustom" : "Default"}
            </Badge>
          </div>
          <div className="flex-1 rounded-2xl border border-emerald-500/30 bg-emerald-500/5 p-3 text-xs leading-relaxed text-text-primary whitespace-pre-wrap">
            {previewText}
          </div>
        </div>
      </div>

      {!readOnly ? (
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            isLoading={isResetting}
            leftIcon={<RotateCcw className="h-3.5 w-3.5" />}
            onClick={() => void handleResetActive()}
          >
            Reset Default
          </Button>
          <Button
            type="button"
            variant="primary"
            size="sm"
            isLoading={isSaving}
            leftIcon={<Save className="h-3.5 w-3.5" />}
            onClick={() => void handleSave()}
          >
            Simpan Format
          </Button>
        </div>
      ) : null}
    </div>
  );
}
