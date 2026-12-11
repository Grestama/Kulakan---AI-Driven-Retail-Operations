"use client";

import * as React from "react";
import {
  CheckCircle2,
  Link2,
  MessageCircle,
  MessageSquare,
  Send,
  ShieldCheck,
  Unlink,
} from "lucide-react";
import { whatsappOpsService } from "@/services";
import { SupplierWhatsAppTemplatesEditor } from "@/features/suppliers/SupplierWhatsAppTemplatesEditor";
import type {
  OperationalCommandResponse,
  WhatsAppCompliancePolicyResponse,
  WhatsAppUsageSummaryResponse,
  WhatsAppUserLinkItem,
} from "@/types/whatsappOps";
import { formatCurrencyIDR } from "@/lib/utils/format";
import { Alert, useToast } from "@/components/feedback";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Skeleton,
} from "@/components/ui";

export default function WhatsAppOpsPanel({
  canEditTemplates = true,
}: {
  canEditTemplates?: boolean;
} = {}) {
  const { pushToast } = useToast();
  const [policy, setPolicy] = React.useState<WhatsAppCompliancePolicyResponse | null>(null);
  const [links, setLinks] = React.useState<WhatsAppUserLinkItem[]>([]);
  const [usage, setUsage] = React.useState<WhatsAppUsageSummaryResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  // Account Linking form
  const [phoneInput, setPhoneInput] = React.useState("");
  const [pendingLinkId, setPendingLinkId] = React.useState<string | null>(null);
  const [issuedCode, setIssuedCode] = React.useState<string | null>(null);
  const [verifyCodeInput, setVerifyCodeInput] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  // Operational Command Simulator
  const [cmdInput, setCmdInput] = React.useState("RINGKASAN");
  const [cmdResult, setCmdResult] = React.useState<OperationalCommandResponse | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pol, lnk, usg] = await Promise.all([
        whatsappOpsService.getPolicy(),
        whatsappOpsService.listLinks(),
        whatsappOpsService.getUsageSummary(),
      ]);
      setPolicy(pol);
      setLinks(lnk.items);
      setUsage(usg);
    } catch {
      setError("Gagal memuat konfigurasi kanal operasional WhatsApp.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleInitiateLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!phoneInput.trim()) return;
    setBusy(true);
    try {
      const res = await whatsappOpsService.initiateLink({ phone_number: phoneInput.trim() });
      setPendingLinkId(res.link.id);
      setIssuedCode(res.verification_code);
      setVerifyCodeInput(res.verification_code);
      pushToast({
        tone: "success",
        title: "Kode verifikasi dibuat",
        message: res.instructions,
      });
      await loadData();
    } catch (err) {
      pushToast({
        tone: "danger",
        title: "Gagal menautkan nomor",
        message: err instanceof Error ? err.message : "Periksa format nomor (+628...).",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyLink = async () => {
    if (!pendingLinkId || !verifyCodeInput.trim()) return;
    setBusy(true);
    try {
      await whatsappOpsService.verifyLink({
        link_id: pendingLinkId,
        verification_code: verifyCodeInput.trim(),
      });
      setPendingLinkId(null);
      setIssuedCode(null);
      setVerifyCodeInput("");
      setPhoneInput("");
      pushToast({
        tone: "success",
        title: "WhatsApp terverifikasi",
        message: "Akun Anda kini terhubung untuk perintah operasional Kulakan.",
      });
      await loadData();
    } catch (err) {
      pushToast({
        tone: "danger",
        title: "Verifikasi gagal",
        message: err instanceof Error ? err.message : "Kode tidak valid atau kedaluwarsa.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleRunCommand = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cmdInput.trim()) return;
    setBusy(true);
    try {
      const res = await whatsappOpsService.simulateCommand(cmdInput.trim());
      setCmdResult(res);
      const usg = await whatsappOpsService.getUsageSummary();
      setUsage(usg);
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <Skeleton className="h-56 w-full rounded-xl" />;
  }

  return (
    <div className="space-y-4">
      {error && <Alert tone="danger" title="Kesalahan" message={error} />}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <MessageCircle className="h-4 w-4 text-primary" />
            Format Chat WhatsApp Web Pemasok
          </CardTitle>
          <CardDescription>
            Atur format pesan otomatis saat membuka WhatsApp Web ke mitra pemasok.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <SupplierWhatsAppTemplatesEditor readOnly={!canEditTemplates} />
        </CardContent>
      </Card>

      {policy && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              Kepatuhan Meta WhatsApp Business Platform
            </CardTitle>
            <CardDescription>{policy.channel_role}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-muted-foreground">
            <div className="flex flex-wrap gap-2">
              <Badge tone="success">{policy.api_provider}</Badge>
              <Badge tone="neutral">Web = Sumber Utama</Badge>
              <Badge tone="neutral">Chatbot AI Umum: Nonaktif (Sesuai Kebijakan Meta)</Badge>
            </div>
            <p>{policy.meta_policy_note}</p>
            <p>{policy.qr_separation_note}</p>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Account Linking */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Link2 className="h-4 w-4 text-primary" />
              Tautan Nomor WhatsApp Staf / Pemilik
            </CardTitle>
            <CardDescription>
              Verifikasi kode satu kali (TTL 15 menit). Hak akses mengikuti peran akun Kulakan.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <form onSubmit={handleInitiateLink} className="flex gap-2">
              <Input
                value={phoneInput}
                onChange={(e) => setPhoneInput(e.target.value)}
                placeholder="+6281234567890"
              />
              <Button type="submit" disabled={busy}>
                Tautkan
              </Button>
            </form>

            {pendingLinkId && (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/5 p-3 text-xs space-y-2">
                <p className="font-medium">
                  Kode verifikasi aktif (berlaku 15 menit):{" "}
                  <span className="font-mono font-bold">{issuedCode}</span>
                </p>
                <div className="flex gap-2">
                  <Input
                    value={verifyCodeInput}
                    onChange={(e) => setVerifyCodeInput(e.target.value)}
                    placeholder="Masukkan 6 karakter kode"
                  />
                  <Button size="sm" onClick={() => void handleVerifyLink()} disabled={busy}>
                    <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                    Verifikasi
                  </Button>
                </div>
              </div>
            )}

            <div className="space-y-2">
              {links.map((lnk) => (
                <div
                  key={lnk.id}
                  className="flex items-center justify-between rounded border border-border px-3 py-2 text-xs"
                >
                  <div>
                    <p className="font-semibold">
                      {lnk.user_name} ({lnk.user_role})
                    </p>
                    <p className="font-mono text-muted-foreground">{lnk.phone_e164}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={lnk.status === "verified" ? "success" : "neutral"}>
                      {lnk.status}
                    </Badge>
                    {(lnk.status === "verified" || lnk.status === "pending_verification") && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={async () => {
                          await whatsappOpsService.unlink(lnk.id);
                          pushToast({ tone: "success", title: "Tautan WhatsApp diputus" });
                          await loadData();
                        }}
                      >
                        <Unlink className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        {/* Operational Command Simulator */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <MessageSquare className="h-4 w-4 text-primary" />
              Uji Perintah Operasional (Mode Simulator Demo)
            </CardTitle>
            <CardDescription>
              Menggunakan router perintah backend yang sama tanpa mengirim biaya ke Meta Cloud API.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap gap-1.5">
              {["RINGKASAN", "STOK", "KEDALUWARSA", "BELANJA", "HARGA", "BANTUAN"].map((cmd) => (
                <Button
                  key={cmd}
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-7 px-2 text-xs"
                  onClick={() => setCmdInput(cmd)}
                >
                  {cmd}
                </Button>
              ))}
            </div>
            <form onSubmit={handleRunCommand} className="flex gap-2">
              <Input
                value={cmdInput}
                onChange={(e) => setCmdInput(e.target.value)}
                placeholder="Ketik perintah (mis. STOK Ayam)..."
              />
              <Button type="submit" disabled={busy}>
                <Send className="mr-1 h-3.5 w-3.5" />
                Uji
              </Button>
            </form>
            {cmdResult && (
              <div className="rounded-lg border border-border bg-muted/40 p-3 text-xs">
                <div className="mb-1 flex items-center justify-between">
                  <Badge tone={cmdResult.allowed ? "success" : "warning"}>
                    {cmdResult.matched_command}
                  </Badge>
                  <span className="text-muted-foreground">
                    Mode: DEMO • Fallback: {cmdResult.web_fallback_path}
                  </span>
                </div>
                <pre className="whitespace-pre-wrap font-sans leading-relaxed">
                  {cmdResult.reply_text}
                </pre>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Cost & Quota Telemetry */}
      {usage && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">
              Kuota & Estimasi Biaya Meta Cloud API — {usage.period_month} ({usage.rate_card.region}
              )
            </CardTitle>
            <CardDescription>{usage.rate_card.source_note}</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
              <div className="rounded border border-border p-3">
                <p className="text-muted-foreground">Sisa Kuota Gratis Service</p>
                <p className="mt-1 text-lg font-bold text-emerald-600">
                  {usage.free_service_remaining} / {usage.quota.free_service_monthly_allowance}
                </p>
              </div>
              <div className="rounded border border-border p-3">
                <p className="text-muted-foreground">Pesan Keluar Produksi / Demo</p>
                <p className="mt-1 text-lg font-bold">
                  {usage.outbound_production_count} / {usage.outbound_demo_count}
                </p>
              </div>
              <div className="rounded border border-border p-3">
                <p className="text-muted-foreground">Estimasi Biaya (+PPN 11%)</p>
                <p className="mt-1 text-lg font-bold">
                  {formatCurrencyIDR(Number(usage.estimated_total_cost_idr))}
                </p>
              </div>
              <div className="rounded border border-border p-3">
                <p className="text-muted-foreground">Tarif Utility / Service (+62)</p>
                <p className="mt-1 text-sm font-semibold">
                  Rp {usage.rate_card.utility_idr} / pesan
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
