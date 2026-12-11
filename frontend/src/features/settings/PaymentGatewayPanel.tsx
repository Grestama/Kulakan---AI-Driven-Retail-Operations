"use client";

import * as React from "react";
import {
  Banknote,
  CheckCircle2,
  Copy,
  CreditCard,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";
import { paymentConfigService } from "@/services";
import { ApiClientError } from "@/types/api";
import type {
  MidtransEnvironment,
  PaymentEnvironmentSlot,
  StorePaymentGatewaySettingsResponse,
} from "@/types/paymentConfig";
import { formatDateTimeID } from "@/lib/utils/format";
import { Alert, ConfirmationDialog, useToast } from "@/components/feedback";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Checkbox,
  Input,
  PasswordInput,
  Skeleton,
  StatusBadge,
} from "@/components/ui";

interface SlotFormState {
  merchantId: string;
  serverKey: string;
  qrisAcquirer: string;
  expiryMinutes: string;
  verifyConnection: boolean;
  enableAfterVerify: boolean;
}

function buildInitialForm(slot: PaymentEnvironmentSlot): SlotFormState {
  return {
    merchantId: slot.merchant_id ?? "",
    serverKey: "",
    qrisAcquirer: slot.qris_acquirer ?? "",
    expiryMinutes: String(slot.qris_expiry_minutes || 15),
    verifyConnection: true,
    enableAfterVerify: !slot.is_configured || slot.is_enabled,
  };
}

export default function PaymentGatewayPanel() {
  const { pushToast } = useToast();
  const [data, setData] = React.useState<StorePaymentGatewaySettingsResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [selectedEnv, setSelectedEnv] = React.useState<MidtransEnvironment>("sandbox");
  const [forms, setForms] = React.useState<Record<MidtransEnvironment, SlotFormState>>({
    sandbox: {
      merchantId: "",
      serverKey: "",
      qrisAcquirer: "",
      expiryMinutes: "15",
      verifyConnection: true,
      enableAfterVerify: true,
    },
    production: {
      merchantId: "",
      serverKey: "",
      qrisAcquirer: "",
      expiryMinutes: "15",
      verifyConnection: true,
      enableAfterVerify: false,
    },
  });
  const [busyAction, setBusyAction] = React.useState<string | null>(null);
  const [revokeTarget, setRevokeTarget] = React.useState<MidtransEnvironment | null>(null);

  const loadSettings = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await paymentConfigService.getSettings();
      setData(res);
      setForms({
        sandbox: buildInitialForm(res.sandbox),
        production: buildInitialForm(res.production),
      });
      if (res.active_environment === "production") {
        setSelectedEnv("production");
      }
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      setError(apiErr?.userMessage ?? "Gagal memuat konfigurasi payment gateway toko.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const syncFromResponse = (res: StorePaymentGatewaySettingsResponse) => {
    setData(res);
    setForms({
      sandbox: buildInitialForm(res.sandbox),
      production: buildInitialForm(res.production),
    });
  };

  const updateForm = (env: MidtransEnvironment, patch: Partial<SlotFormState>) => {
    setForms((prev) => ({
      ...prev,
      [env]: { ...prev[env], ...patch },
    }));
  };

  const handleSaveSlot = async (env: MidtransEnvironment, e: React.FormEvent) => {
    e.preventDefault();
    const form = forms[env];
    const slot = data?.[env];
    const merchantId = form.merchantId.trim();
    if (!merchantId) {
      pushToast({
        tone: "danger",
        title: "Merchant ID wajib diisi",
        message: "Salin Merchant ID dari Dashboard Midtrans Anda.",
      });
      return;
    }
    if (!slot?.is_configured && !form.serverKey.trim()) {
      pushToast({
        tone: "danger",
        title: "Server Key wajib diisi",
        message: "Masukkan Server Key Midtrans untuk menghubungkan slot ini pertama kali.",
      });
      return;
    }
    const expiryInt = Number.parseInt(form.expiryMinutes, 10);
    if (!Number.isFinite(expiryInt) || expiryInt < 15 || expiryInt > 1440) {
      pushToast({
        tone: "danger",
        title: "Masa berlaku QRIS tidak valid",
        message: "Minimal masa berlaku QRIS Midtrans adalah 15 menit (maks 1440 menit).",
      });
      return;
    }

    setBusyAction(`save-${env}`);
    try {
      const res = await paymentConfigService.upsertSlot(env, {
        merchant_id: merchantId,
        server_key: form.serverKey.trim() || undefined,
        qris_acquirer: form.qrisAcquirer.trim() || null,
        qris_expiry_minutes: expiryInt,
        verify_connection: form.verifyConnection,
        enable_after_verify: form.enableAfterVerify,
      });
      syncFromResponse(res);
      const updatedSlot = res[env];
      pushToast({
        tone: updatedSlot.verification_status === "verified" ? "success" : "warning",
        title:
          updatedSlot.verification_status === "verified"
            ? `Midtrans ${env === "production" ? "Production" : "Sandbox"} terhubung`
            : "Konfigurasi tersimpan, verifikasi gagal",
        message:
          updatedSlot.last_verification_message ??
          "Kredensial disimpan terenkripsi (AES-256-GCM).",
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan konfigurasi Midtrans",
        message: apiErr?.userMessage ?? "Periksa kembali Merchant ID dan Server Key.",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleTestConnection = async (env: MidtransEnvironment) => {
    setBusyAction(`test-${env}`);
    try {
      const res = await paymentConfigService.testConnection(env);
      pushToast({
        tone: res.verified ? "success" : "danger",
        title: res.verified ? "Koneksi Midtrans Valid" : "Koneksi Midtrans Ditolak",
        message: res.message,
      });
      await loadSettings();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menguji koneksi",
        message: apiErr?.userMessage ?? "Tidak dapat menghubungi Midtrans saat ini.",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSwitchEnvironment = async (nextEnv: MidtransEnvironment | null) => {
    setBusyAction("switch-env");
    try {
      const res = await paymentConfigService.setActiveEnvironment(nextEnv);
      syncFromResponse(res);
      pushToast({
        tone: "success",
        title: "Mode pembayaran POS diperbarui",
        message:
          nextEnv === null
            ? "QRIS dinonaktifkan. Kasir tetap berjalan normal dalam mode Tunai."
            : `Kasir POS kini menggunakan Midtrans ${nextEnv === "production" ? "Production" : "Sandbox"}.`,
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mengganti mode pembayaran",
        message: apiErr?.userMessage ?? "Pastikan slot sudah diuji koneksi sebelum diaktifkan.",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRevoke = async () => {
    if (!revokeTarget) return;
    const target = revokeTarget;
    setBusyAction(`revoke-${target}`);
    try {
      const res = await paymentConfigService.revokeSlot(target);
      syncFromResponse(res);
      setRevokeTarget(null);
      pushToast({
        tone: "info",
        title: `Integrasi ${target} dicabut`,
        message: "Server Key dicabut. Pembayaran Tunai di POS tetap aktif sepenuhnya.",
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mencabut kredensial",
        message: apiErr?.userMessage ?? "Coba lagi sesaat.",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleCopyWebhookUrl = async () => {
    if (!data?.webhook_url) return;
    try {
      await navigator.clipboard.writeText(data.webhook_url);
      pushToast({
        tone: "success",
        title: "URL Webhook disalin",
        message: "Tempel URL ini pada menu Payment Notification URL di Dashboard Midtrans Anda.",
      });
    } catch {
      pushToast({
        tone: "info",
        title: "Salin manual URL Webhook",
        message: data.webhook_url,
      });
    }
  };

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-28 w-full rounded-2xl" />
        <Skeleton className="h-72 w-full rounded-2xl" />
      </div>
    );
  }

  if (error && !data) {
    return <Alert tone="danger" title="Gagal Memuat Pengaturan Pembayaran" message={error} />;
  }

  if (!data) return null;

  const activeSlot = data[selectedEnv];
  const form = forms[selectedEnv];

  return (
    <div className="flex flex-col gap-5">
      {/* Cash vs Midtrans BYO-Merchant Status Summary */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Card padding="md">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-success-soft text-success">
                <Banknote className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <p className="text-sm font-bold text-text-primary">Pembayaran Tunai (Cash POS)</p>
                <p className="text-xs text-text-secondary">
                  Berjalan mandiri tanpa ketergantungan payment gateway.
                </p>
              </div>
            </div>
            <StatusBadge tone="success" label="Selalu Aktif" />
          </div>
        </Card>

        <Card padding="md">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary-soft text-primary">
                <CreditCard className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <p className="text-sm font-bold text-text-primary">Midtrans Dynamic QRIS (BYO-Merchant)</p>
                <p className="text-xs text-text-secondary">
                  {data.active_environment === "production"
                    ? "Aktif pada akun Midtrans Production milik toko ini."
                    : data.active_environment === "sandbox"
                      ? "Aktif pada mode Sandbox (Uji Coba tanpa dana nyata)."
                      : "Belum aktif — kasir tetap berjalan dengan metode Tunai."}
                </p>
              </div>
            </div>
            <StatusBadge
              tone={
                data.active_environment === "production"
                  ? "success"
                  : data.active_environment === "sandbox"
                    ? "warning"
                    : "neutral"
              }
              label={
                data.active_environment === "production"
                  ? "Production Aktif"
                  : data.active_environment === "sandbox"
                    ? "Sandbox Aktif"
                    : "Tunai Saja"
              }
            />
          </div>
        </Card>
      </div>

      {/* Active Mode Switcher + Security Notice */}
      <Card padding="lg">
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-primary" aria-hidden="true" />
              <div>
                <CardTitle>Mode Aktif POS &amp; Webhook Terpusat</CardTitle>
                <CardDescription>
                  Dana settlement masuk langsung ke rekening akun Midtrans Anda sendiri (terisolasi per merchant).
                </CardDescription>
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Pilih mode QRIS POS">
              <Button
                type="button"
                size="sm"
                variant={data.active_environment === null ? "primary" : "outline"}
                isLoading={busyAction === "switch-env"}
                onClick={() => void handleSwitchEnvironment(null)}
              >
                Tunai Saja (QRIS Nonaktif)
              </Button>
              <Button
                type="button"
                size="sm"
                variant={data.active_environment === "sandbox" ? "primary" : "outline"}
                disabled={data.sandbox.verification_status !== "verified"}
                isLoading={busyAction === "switch-env"}
                onClick={() => void handleSwitchEnvironment("sandbox")}
              >
                Aktifkan Sandbox
              </Button>
              <Button
                type="button"
                size="sm"
                variant={data.active_environment === "production" ? "primary" : "outline"}
                disabled={data.production.verification_status !== "verified"}
                isLoading={busyAction === "switch-env"}
                onClick={() => void handleSwitchEnvironment("production")}
              >
                Aktifkan Production
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-col gap-2 rounded-2xl border border-border bg-surface-subtle p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
                Payment Notification URL (Midtrans Dashboard &rarr; Settings &rarr; Configuration)
              </p>
              <p className="mt-1 truncate font-mono text-xs font-semibold text-text-primary">
                {data.webhook_url}
              </p>
            </div>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => void handleCopyWebhookUrl()}
              leftIcon={<Copy className="h-3.5 w-3.5" />}
            >
              Salin URL
            </Button>
          </div>

          <Alert
            tone="info"
            title="Keamanan Kredensial (Write-Only AES-256-GCM)"
            message="Server Key dienkripsi terpisah di backend, tidak pernah dikirim ulang ke browser setelah tersimpan, dan hanya Pemilik UMKM yang dapat mengakses pengaturan ini. Admin & Kasir hanya dapat membuat QRIS di POS."
          />
        </CardContent>
      </Card>

      {/* Separate Sandbox & Production Credential Slots */}
      <Card padding="lg">
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <KeyRound className="h-5 w-5 text-primary" aria-hidden="true" />
              <div>
                <CardTitle>Kredensial Midtrans Core API (QRIS)</CardTitle>
                <CardDescription>
                  Slot Sandbox dan Production disimpan terpisah sehingga uji coba tidak menimpa konfigurasi live.
                </CardDescription>
              </div>
            </div>
            <div className="flex gap-1.5" role="tablist" aria-label="Pilih slot environment Midtrans">
              {(["sandbox", "production"] as const).map((env) => {
                const slot = data[env];
                const isSelected = selectedEnv === env;
                return (
                  <button
                    key={env}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    onClick={() => setSelectedEnv(env)}
                    className={`inline-flex min-h-9 items-center gap-2 rounded-full border px-4 text-xs font-semibold transition-all cursor-pointer ${
                      isSelected
                        ? "border-primary-outline bg-primary text-primary-foreground shadow-xs"
                        : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary"
                    }`}
                  >
                    <span>{env === "sandbox" ? "Sandbox (Uji Coba)" : "Production (Live)"}</span>
                    {slot.is_enabled ? (
                      <Badge tone="success" size="sm">
                        Aktif
                      </Badge>
                    ) : slot.verification_status === "verified" ? (
                      <Badge tone="info" size="sm">
                        Terverifikasi
                      </Badge>
                    ) : null}
                  </button>
                );
              })}
            </div>
          </div>
        </CardHeader>

        <CardContent>
          <form onSubmit={(e) => void handleSaveSlot(selectedEnv, e)} className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle/60 px-4 py-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-text-primary">
                  Status Slot {selectedEnv === "sandbox" ? "Sandbox" : "Production"}:
                </span>
                {activeSlot.verification_status === "verified" ? (
                  <Badge tone="success">
                    <CheckCircle2 className="mr-1 inline h-3 w-3" aria-hidden="true" />
                    Terverifikasi
                  </Badge>
                ) : activeSlot.verification_status === "invalid" ? (
                  <Badge tone="danger">
                    <XCircle className="mr-1 inline h-3 w-3" aria-hidden="true" />
                    Kredensial Ditolak
                  </Badge>
                ) : (
                  <Badge tone="neutral">
                    {activeSlot.is_configured ? "Belum Diuji" : "Belum Terhubung"}
                  </Badge>
                )}
                {activeSlot.credential_version ? (
                  <Badge tone="neutral">Versi Key #{activeSlot.credential_version}</Badge>
                ) : null}
                {activeSlot.server_key_masked ? (
                  <span className="font-mono text-text-secondary">
                    Tersimpan: <strong>{activeSlot.server_key_masked}</strong>
                  </span>
                ) : null}
              </div>
              {activeSlot.last_verified_at ? (
                <span className="text-text-muted">
                  Diperiksa: {formatDateTimeID(activeSlot.last_verified_at)}
                </span>
              ) : null}
            </div>

            {activeSlot.last_verification_message ? (
              <p
                className={`text-xs ${
                  activeSlot.verification_status === "invalid" ? "text-danger" : "text-text-secondary"
                }`}
              >
                {activeSlot.last_verification_message}
              </p>
            ) : null}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Input
                label="Merchant ID Midtrans"
                required
                placeholder={selectedEnv === "sandbox" ? "Contoh: G123456789" : "Merchant ID Live"}
                value={form.merchantId}
                onChange={(e) => updateForm(selectedEnv, { merchantId: e.target.value })}
                helperText="Ambil dari Midtrans Dashboard -> Settings -> Access Keys."
              />

              <PasswordInput
                label={
                  activeSlot.is_configured
                    ? "Server Key Baru (Opsional untuk rotasi)"
                    : "Server Key Midtrans"
                }
                required={!activeSlot.is_configured}
                placeholder={
                  activeSlot.is_configured
                    ? "Kosongkan jika tidak mengganti Server Key"
                    : selectedEnv === "sandbox"
                      ? "SB-Mid-server-..."
                      : "Mid-server-..."
                }
                value={form.serverKey}
                onChange={(e) => updateForm(selectedEnv, { serverKey: e.target.value })}
                helperText={
                  selectedEnv === "sandbox"
                    ? "Gunakan Server Key berawalan SB-Mid-server-."
                    : "Gunakan Server Key Production berawalan Mid-server-."
                }
              />

              <Input
                label="Masa Berlaku QRIS (Menit)"
                type="number"
                min={15}
                max={1440}
                required
                value={form.expiryMinutes}
                onChange={(e) => updateForm(selectedEnv, { expiryMinutes: e.target.value })}
                helperText="Minimum 15 menit sesuai kebijakan scheduler expiry Midtrans."
              />

              <Input
                label="Acquirer QRIS (Opsional)"
                placeholder="Kosongkan untuk default merchant (mis. gopay)"
                value={form.qrisAcquirer}
                onChange={(e) => updateForm(selectedEnv, { qrisAcquirer: e.target.value })}
                helperText="Biarkan kosong jika mengikuti acquirer bawaan akun Midtrans."
              />
            </div>

            <div className="flex flex-wrap gap-4 pt-1">
              <Checkbox
                label="Uji koneksi otomatis ke Midtrans saat menyimpan"
                checked={form.verifyConnection}
                onChange={(e) => updateForm(selectedEnv, { verifyConnection: e.target.checked })}
              />
              <Checkbox
                label="Aktifkan slot ini untuk kasir POS setelah terverifikasi"
                checked={form.enableAfterVerify}
                onChange={(e) => updateForm(selectedEnv, { enableAfterVerify: e.target.checked })}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
              <div className="flex flex-wrap gap-2">
                <Button
                  type="submit"
                  variant="primary"
                  isLoading={busyAction === `save-${selectedEnv}`}
                >
                  Simpan &amp; Verifikasi
                </Button>
                {activeSlot.is_configured ? (
                  <Button
                    type="button"
                    variant="outline"
                    isLoading={busyAction === `test-${selectedEnv}`}
                    onClick={() => void handleTestConnection(selectedEnv)}
                    leftIcon={<RefreshCw className="h-4 w-4" />}
                  >
                    Uji Koneksi Sekarang
                  </Button>
                ) : null}
              </div>

              {activeSlot.is_configured ? (
                <Button
                  type="button"
                  variant="ghost"
                  className="text-danger hover:bg-danger-soft"
                  onClick={() => setRevokeTarget(selectedEnv)}
                  leftIcon={<Trash2 className="h-4 w-4" />}
                >
                  Cabut Integrasi
                </Button>
              ) : null}
            </div>
          </form>
        </CardContent>
      </Card>

      <ConfirmationDialog
        open={revokeTarget !== null}
        onClose={() => setRevokeTarget(null)}
        onConfirm={handleRevoke}
        title={`Cabut Integrasi Midtrans ${revokeTarget === "production" ? "Production" : "Sandbox"}?`}
        description="Server Key aktif akan dicabut dan QRIS untuk slot ini dinonaktifkan. Pembayaran Tunai di POS dan histori transaksi sebelumnya tetap aman."
        confirmLabel="Ya, Cabut Kredensial"
        tone="danger"
        isLoading={busyAction !== null && busyAction.startsWith("revoke-")}
      />
    </div>
  );
}
