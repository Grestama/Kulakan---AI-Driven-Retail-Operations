"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import {
  Bell,
  CreditCard,
  MessageSquare,
  Palette,
  Plus,
  Power,
  RefreshCw,
  Shield,
  Users,
} from "lucide-react";
import { notificationService, userService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import { formatDateTimeID } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type { UserProfile, UserRole } from "@/types/auth";
import type {
  AuditLogItem,
  NotificationPreferences,
  NotificationSettingsResponse,
} from "@/types/notification";
import {
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  Modal,
  useToast,
} from "@/components/feedback";
import { ThemeSwitcher, UserRoleBadge } from "@/components/shared";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Checkbox,
  DataTable,
  Input,
  PageHeader,
  PasswordInput,
  Select,
  Skeleton,
  StatusBadge,
  TablePagination,
  type DataTableColumn,
} from "@/components/ui";

const WhatsAppOpsPanel = dynamic(() => import("@/features/settings/WhatsAppOpsPanel"), {
  loading: () => <Skeleton className="h-56 w-full rounded-xl" />,
});
const PaymentGatewayPanel = dynamic(() => import("@/features/settings/PaymentGatewayPanel"), {
  loading: () => <Skeleton className="h-56 w-full rounded-xl" />,
});
import { StoreProfileAndSchedulerCard } from "@/features/settings/StoreProfileAndSchedulerCard";

export function SettingsFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const canManageNotif = hasPermission(user, "notifications:manage");
  const canManageUsers = hasPermission(user, "users:manage");
  const canReadAudit = hasPermission(user, "audit:read");
  const canManagePaymentGateway =
    user?.role === "store_owner" && hasPermission(user, "settings:manage");

  const defaultTab = canManageNotif
    ? "notifications"
    : canManageUsers
      ? "users"
      : canReadAudit
        ? "audit"
        : "appearance";
  const [tab, setTab] = React.useState<
    "notifications" | "users" | "audit" | "whatsapp_ops" | "payment" | "appearance"
  >(defaultTab);

  // Notification Settings state
  const [settings, setSettings] = React.useState<NotificationSettingsResponse | null>(null);
  const [expiryDays, setExpiryDays] = React.useState("3");
  const [timezone, setTimezone] = React.useState("Asia/Jakarta");
  const [defaultMinStock, setDefaultMinStock] = React.useState("");
  const [prefs, setPrefs] = React.useState<NotificationPreferences>({
    in_app_enabled: true,
    expiry_alerts_enabled: true,
    low_stock_alerts_enabled: true,
    reconciliation_alerts_enabled: true,
    transaction_alerts_enabled: true,
  });
  const [isSavingSettings, setIsSavingSettings] = React.useState(false);

  // Users state (Owner only)
  const [users, setUsers] = React.useState<UserProfile[]>([]);
  const [createUserOpen, setCreateUserOpen] = React.useState(false);
  const [newUserName, setNewUserName] = React.useState("");
  const [newUserEmail, setNewUserEmail] = React.useState("");
  const [newUserPassword, setNewUserPassword] = React.useState("");
  const [newUserRole, setNewUserRole] = React.useState<UserRole>("cashier");
  const [isCreatingUser, setIsCreatingUser] = React.useState(false);
  const [deactivatingUser, setDeactivatingUser] = React.useState<UserProfile | null>(null);

  // Immutable Audit Logs state (FR-037)
  const [auditLogs, setAuditLogs] = React.useState<AuditLogItem[]>([]);
  const [auditTotal, setAuditTotal] = React.useState(0);
  const [auditOffset, setAuditOffset] = React.useState(0);
  const [auditActionFilter, setAuditActionFilter] = React.useState("");

  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const loadTab = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      if (tab === "notifications" && canManageNotif) {
        const res = await notificationService.getNotificationSettings();
        setSettings(res);
        setExpiryDays(String(res.expiry_warning_days));
        setTimezone(res.timezone);
        setDefaultMinStock(
          res.default_min_stock_threshold !== null ? String(res.default_min_stock_threshold) : "",
        );
        setPrefs(res.preferences);
      } else if (tab === "users" && canManageUsers) {
        const res = await userService.listUsers({ limit: 50, offset: 0 });
        setUsers(res.items);
      } else if (tab === "audit" && canReadAudit) {
        const res = await notificationService.listAuditLogs({
          action: auditActionFilter.trim() || undefined,
          limit: 20,
          offset: auditOffset,
        });
        setAuditLogs(res.items);
        setAuditTotal(res.total);
      }
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat pengaturan",
              userMessage: "Data pengaturan belum dapat dimuat saat ini.",
              nextStep: "Coba muat ulang.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, [tab, canManageNotif, canManageUsers, canReadAudit, auditActionFilter, auditOffset]);

  React.useEffect(() => {
    void loadTab();
  }, [loadTab]);

  const handleSaveNotificationSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSavingSettings(true);
    try {
      const updated = await notificationService.updateNotificationSettings({
        expiry_warning_days: Number.parseInt(expiryDays, 10),
        timezone: timezone.trim(),
        default_min_stock_threshold: defaultMinStock.trim()
          ? Number.parseInt(defaultMinStock, 10)
          : null,
        preferences: prefs,
      });
      setSettings(updated);
      pushToast({
        tone: "success",
        title: "Pengaturan peringatan tersimpan",
        message: "Perubahan tercatat pada log audit toko.",
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan pengaturan",
        message: apiErr?.userMessage ?? "Periksa rentang angka yang dimasukkan.",
      });
    } finally {
      setIsSavingSettings(false);
    }
  };

  const handleCreateUser = async () => {
    if (!newUserName.trim() || !newUserEmail.trim() || newUserPassword.length < 8) return;
    setIsCreatingUser(true);
    try {
      await userService.createUser({
        full_name: newUserName.trim(),
        email: newUserEmail.trim().toLowerCase(),
        password: newUserPassword,
        role: newUserRole,
      });
      pushToast({ tone: "success", title: "Akun staf berhasil dibuat" });
      setCreateUserOpen(false);
      setNewUserName("");
      setNewUserEmail("");
      setNewUserPassword("");
      await loadTab();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuat akun",
        message: apiErr?.userMessage ?? "Pastikan email belum terdaftar dan kata sandi kuat.",
      });
    } finally {
      setIsCreatingUser(false);
    }
  };

  const handleDeactivateUser = async () => {
    if (!deactivatingUser) return;
    try {
      await userService.deactivateUser(deactivatingUser.id);
      pushToast({
        tone: "info",
        title: "Akun dinonaktifkan",
        message: "Seluruh sesi aktif pengguna tersebut telah dicabut.",
      });
      setDeactivatingUser(null);
      await loadTab();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menonaktifkan akun",
        message: apiErr?.userMessage ?? "Pemilik toko aktif terakhir tidak dapat dinonaktifkan.",
      });
    }
  };

  const handleApproveOrActivateUser = async (target: UserProfile) => {
    try {
      await userService.updateUserStatus(target.id, {
        account_status: "active",
        ...(target.pending_supplier_id ? { link_supplier_id: target.pending_supplier_id } : {}),
      });
      pushToast({
        tone: "success",
        title: target.account_status === "pending" ? "Akun disetujui" : "Akun diaktifkan kembali",
        message: `${target.full_name} kini dapat masuk ke Kulakan sesuai perannya.`,
      });
      await loadTab();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal memperbarui status akun",
        message: apiErr?.userMessage ?? "Periksa kembali status akun pengguna.",
      });
    }
  };

  const userColumns: DataTableColumn<UserProfile>[] = [
    {
      key: "name",
      header: "Pengguna",
      render: (row) => (
        <div>
          <div className="flex flex-wrap items-center gap-1.5">
            <p className="font-semibold text-text-primary">{row.full_name}</p>
            {row.auth_providers?.includes("google") ? (
              <Badge tone="info" size="sm">
                Google
              </Badge>
            ) : null}
          </div>
          <p className="text-xs text-text-muted">{row.email}</p>
        </div>
      ),
    },
    {
      key: "role",
      header: "Peran",
      render: (row) => <UserRoleBadge role={row.role} />,
    },
    {
      key: "status",
      header: "Status",
      render: (row) => {
        const status = row.account_status ?? (row.is_active ? "active" : "disabled");
        const meta =
          status === "active"
            ? { tone: "success" as const, label: "Aktif" }
            : status === "pending"
              ? { tone: "warning" as const, label: "Menunggu" }
              : status === "suspended"
                ? { tone: "warning" as const, label: "Ditangguhkan" }
                : { tone: "neutral" as const, label: "Nonaktif" };
        return <StatusBadge tone={meta.tone} label={meta.label} />;
      },
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) => {
        const status = row.account_status ?? (row.is_active ? "active" : "disabled");
        if (row.id === user?.id) {
          return <span className="text-xs text-text-muted">Akun Anda</span>;
        }
        if (status === "pending" || status === "suspended" || !row.is_active) {
          return (
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleApproveOrActivateUser(row)}
            >
              {status === "pending" ? "Setujui" : "Aktifkan"}
            </Button>
          );
        }
        return (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setDeactivatingUser(row)}
            className="text-danger hover:bg-danger-soft"
            leftIcon={<Power className="h-4 w-4" />}
          >
            Nonaktifkan
          </Button>
        );
      },
    },
  ];

  const auditColumns: DataTableColumn<AuditLogItem>[] = [
    {
      key: "time",
      header: "Waktu",
      render: (row) => (
        <span className="text-xs tabular-nums text-text-secondary">
          {formatDateTimeID(row.created_at)}
        </span>
      ),
    },
    {
      key: "action",
      header: "Aktivitas & Entitas",
      render: (row) => (
        <div>
          <p className="font-mono text-xs font-semibold text-text-primary">{row.action}</p>
          <p className="text-[11px] text-text-muted">
            {row.entity_type} &middot; {row.entity_id.slice(0, 8)}
          </p>
        </div>
      ),
    },
    {
      key: "role",
      header: "Peran Aktor",
      render: (row) => <Badge tone="neutral">{row.actor_role ?? "-"}</Badge>,
    },
    {
      key: "corr",
      header: "Correlation ID",
      render: (row) => (
        <span className="font-mono text-[11px] text-text-muted">
          {row.correlation_id ? row.correlation_id.slice(0, 12) : "-"}
        </span>
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Pengaturan Toko"
        description="Atur batas peringatan, akun staf, tampilan tema, dan riwayat aktivitas."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Pengaturan" }]}
      />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="tablist" className="flex flex-wrap gap-1.5">
          {canManageNotif ? (
            <button
              type="button"
              role="tab"
              aria-selected={tab === "notifications"}
              onClick={() => setTab("notifications")}
              className={`min-h-10 rounded-full px-4 text-sm font-medium transition-all cursor-pointer ${
                tab === "notifications"
                  ? "bg-primary text-primary-foreground shadow-xs"
                  : "bg-surface text-text-secondary border border-border hover:bg-primary-soft hover:text-primary"
              }`}
            >
              Notifikasi &amp; Ambang Batas
            </button>
          ) : null}
          {canManageUsers ? (
            <button
              type="button"
              role="tab"
              aria-selected={tab === "users"}
              onClick={() => setTab("users")}
              className={`min-h-10 rounded-full px-4 text-sm font-medium transition-all cursor-pointer ${
                tab === "users"
                  ? "bg-primary text-primary-foreground shadow-xs"
                  : "bg-surface text-text-secondary border border-border hover:bg-primary-soft hover:text-primary"
              }`}
            >
              Staf Toko
            </button>
          ) : null}
          {canReadAudit ? (
            <button
              type="button"
              role="tab"
              aria-selected={tab === "audit"}
              onClick={() => setTab("audit")}
              className={`min-h-10 rounded-full border px-4 text-sm font-medium transition-all cursor-pointer ${
                tab === "audit"
                  ? "border-primary-outline bg-primary text-primary-foreground font-semibold shadow-xs"
                  : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary"
              }`}
            >
              Log Aktivitas Audit (FR-037)
            </button>
          ) : null}
          <button
            type="button"
            role="tab"
            aria-selected={tab === "whatsapp_ops"}
            onClick={() => setTab("whatsapp_ops")}
            className={`inline-flex min-h-10 items-center gap-1.5 rounded-full border px-4 text-sm font-medium transition-all cursor-pointer ${
              tab === "whatsapp_ops"
                ? "border-primary-outline bg-primary text-primary-foreground font-semibold shadow-xs"
                : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary"
            }`}
          >
            <MessageSquare className="h-4 w-4" aria-hidden="true" />
            Kanal WhatsApp Ops
          </button>
          {canManagePaymentGateway ? (
            <button
              type="button"
              role="tab"
              aria-selected={tab === "payment"}
              onClick={() => setTab("payment")}
              className={`inline-flex min-h-10 items-center gap-1.5 rounded-full border px-4 text-sm font-medium transition-all cursor-pointer ${
                tab === "payment"
                  ? "border-primary-outline bg-primary text-primary-foreground font-semibold shadow-xs"
                  : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary"
              }`}
            >
              <CreditCard className="h-4 w-4" aria-hidden="true" />
              Pembayaran (QRIS)
            </button>
          ) : null}
          <button
            type="button"
            role="tab"
            aria-selected={tab === "appearance"}
            onClick={() => setTab("appearance")}
            className={`inline-flex min-h-10 items-center gap-1.5 rounded-full border px-4 text-sm font-medium transition-all cursor-pointer ${
              tab === "appearance"
                ? "border-primary-outline bg-primary text-primary-foreground font-semibold shadow-xs"
                : "border-border bg-surface text-text-secondary hover:border-primary hover:bg-primary-soft hover:text-primary"
            }`}
          >
            <Palette className="h-4 w-4" aria-hidden="true" />
            Tampilan &amp; Tema
          </button>
        </div>
        {tab !== "appearance" && tab !== "whatsapp_ops" && tab !== "payment" ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void loadTab()}
            leftIcon={<RefreshCw className="h-4 w-4" />}
          >
            Muat Ulang
          </Button>
        ) : null}
      </div>

      {tab === "appearance" ? (
        <Card padding="lg">
          <CardHeader>
            <div className="flex items-center gap-2">
              <Palette className="h-5 w-5 text-primary" aria-hidden="true" />
              <CardTitle>Tema Tampilan Aplikasi</CardTitle>
            </div>
            <CardDescription>
              Pilih mode Terang, Gelap, atau ikuti preferensi perangkat Anda.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ThemeSwitcher
              variant="cards"
              onThemeChange={(next) => {
                const label =
                  next === "dark"
                    ? "Mode Gelap"
                    : next === "light"
                      ? "Mode Terang"
                      : "Ikuti Sistem";
                pushToast({
                  tone: "success",
                  title: "Tema tampilan diperbarui",
                  message: `Aplikasi kini menggunakan ${label}.`,
                  durationMs: 2600,
                });
              }}
            />
          </CardContent>
        </Card>
      ) : null}

      {tab === "whatsapp_ops" ? (
        <WhatsAppOpsPanel
          canEditTemplates={
            canManageNotif || hasPermission(user, "suppliers:manage") || hasPermission(user, "settings:manage")
          }
        />
      ) : null}

      {tab === "payment" && canManagePaymentGateway ? <PaymentGatewayPanel /> : null}

      {error && tab !== "appearance" && tab !== "whatsapp_ops" && tab !== "payment" ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          onRetry={() => void loadTab()}
        />
      ) : null}

      {tab === "notifications" && canManageNotif ? (
        <Card padding="lg">
          <CardHeader>
            <div className="flex items-center gap-2">
              <Bell className="h-5 w-5 text-primary" />
              <CardTitle>Ambang Peringatan Kedaluwarsa &amp; Stok Kritis</CardTitle>
            </div>
            <CardDescription>
              Kulakan tidak menerapkan batas stok minimum paksaan. Kosongkan batas stok default
              apabila Anda hanya ingin mengatur per produk.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {isLoading && !settings && !error ? (
              <div
                role="status"
                aria-label="Memuat pengaturan notifikasi..."
                className="flex flex-col gap-5"
              >
                <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
                  <div className="flex flex-col gap-4 lg:col-span-7">
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <Skeleton className="h-4 w-44 rounded-lg" />
                        <Skeleton className="h-11 w-full rounded-2xl" />
                        <Skeleton className="h-3 w-40 rounded-lg" />
                      </div>
                      <div className="space-y-1.5">
                        <Skeleton className="h-4 w-48 rounded-lg" />
                        <Skeleton className="h-11 w-full rounded-2xl" />
                        <Skeleton className="h-3 w-36 rounded-lg" />
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      <Skeleton className="h-4 w-48 rounded-lg" />
                      <Skeleton className="h-11 w-full rounded-2xl" />
                    </div>
                  </div>
                  <div className="space-y-3 rounded-2xl border border-border bg-surface-subtle p-5 lg:col-span-5">
                    <Skeleton className="h-3.5 w-44 rounded-lg" />
                    <Skeleton className="h-5 w-56 rounded-lg" />
                    <Skeleton className="h-5 w-48 rounded-lg" />
                    <Skeleton className="h-5 w-64 rounded-lg" />
                    <Skeleton className="h-5 w-60 rounded-lg" />
                  </div>
                </div>
                <div className="flex justify-end border-t border-border pt-4">
                  <Skeleton className="h-10 w-40 rounded-full" />
                </div>
                <span className="sr-only">Memuat pengaturan notifikasi...</span>
              </div>
            ) : (
            <form onSubmit={(e) => void handleSaveNotificationSettings(e)} className="flex flex-col gap-5">
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-stretch">
                <div className="flex flex-col justify-between gap-4 rounded-2xl border border-border bg-surface-subtle/40 p-5 lg:col-span-7">
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <Input
                      label="Hari Peringatan Kedaluwarsa"
                      type="number"
                      min="1"
                      max="365"
                      required
                      value={expiryDays}
                      onChange={(e) => setExpiryDays(e.target.value)}
                      helperText="Contoh: 3 hari sebelum kedaluwarsa"
                    />
                    <Input
                      label="Batas Stok Kritis Default (Opsional)"
                      type="number"
                      min="0"
                      placeholder="Kosongkan = tidak otomatis"
                      value={defaultMinStock}
                      onChange={(e) => setDefaultMinStock(e.target.value)}
                      helperText={
                        settings?.is_default_min_stock_configured
                          ? "Aktif untuk produk tanpa batas khusus"
                          : "Saat ini belum dikonfigurasi"
                      }
                    />
                  </div>

                  <Select
                    label="Zona Waktu Operasional Toko"
                    value={timezone}
                    onChange={(e) => setTimezone(e.target.value)}
                    options={[
                      { value: "Asia/Jakarta", label: "WIB (Asia/Jakarta)" },
                      { value: "Asia/Makassar", label: "WITA (Asia/Makassar)" },
                      { value: "Asia/Jayapura", label: "WIT (Asia/Jayapura)" },
                    ]}
                  />
                </div>

                <div className="flex flex-col justify-between gap-3 rounded-2xl border border-border bg-surface-subtle p-5 lg:col-span-5">
                  <div className="flex flex-col gap-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
                      Kategori Notifikasi In-App
                    </p>
                    <Checkbox
                      label="Peringatan Kedaluwarsa Batch"
                      checked={prefs.expiry_alerts_enabled}
                      onChange={(e) => setPrefs((p) => ({ ...p, expiry_alerts_enabled: e.target.checked }))}
                    />
                    <Checkbox
                      label="Peringatan Stok Kritis"
                      checked={prefs.low_stock_alerts_enabled}
                      onChange={(e) => setPrefs((p) => ({ ...p, low_stock_alerts_enabled: e.target.checked }))}
                    />
                    <Checkbox
                      label="Peringatan Rekonsiliasi & Persetujuan Laporan"
                      checked={prefs.reconciliation_alerts_enabled}
                      onChange={(e) =>
                        setPrefs((p) => ({ ...p, reconciliation_alerts_enabled: e.target.checked }))
                      }
                    />
                    <Checkbox
                      label="Peringatan Status Transaksi & Pembayaran"
                      checked={prefs.transaction_alerts_enabled}
                      onChange={(e) =>
                        setPrefs((p) => ({ ...p, transaction_alerts_enabled: e.target.checked }))
                      }
                    />
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
                <p className="text-xs text-text-muted">
                  Perubahan berlaku langsung untuk evaluasi peringatan FEFO dan notifikasi berikutnya.
                </p>
                <Button type="submit" variant="primary" isLoading={isSavingSettings}>
                  Simpan Pengaturan
                </Button>
              </div>
            </form>
            )}
          </CardContent>
        </Card>
      ) : null}

      {tab === "notifications" && canManageNotif ? <StoreProfileAndSchedulerCard /> : null}

      {tab === "users" && canManageUsers ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Users className="h-5 w-5 text-primary" />
                <div>
                  <CardTitle>Manajemen Akun Staf Toko</CardTitle>
                  <CardDescription>
                    Khusus Pemilik Toko untuk membuat akun Kasir dan Administrator Toko.
                  </CardDescription>
                </div>
              </div>
              <Button
                variant="primary"
                size="sm"
                onClick={() => setCreateUserOpen(true)}
                leftIcon={<Plus className="h-4 w-4" />}
              >
                Tambah Akun Staf
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            <DataTable
              columns={userColumns}
              data={users}
              rowKey={(u) => u.id}
              caption="Daftar akun pengguna toko"
              isLoading={isLoading}
            />
          </CardContent>
        </Card>
      ) : null}

      {tab === "audit" && canReadAudit ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Shield className="h-5 w-5 text-primary" />
                <div>
                  <CardTitle>Riwayat Aktivitas</CardTitle>
                  <CardDescription>
                    Catatan permanen perubahan stok, nota, harga, penjualan, dan persetujuan.
                  </CardDescription>
                </div>
              </div>
              <Input
                aria-label="Filter aksi audit"
                placeholder="Filter kode aksi (mis. product.price_changed)"
                value={auditActionFilter}
                onChange={(e) => {
                  setAuditActionFilter(e.target.value);
                  setAuditOffset(0);
                }}
                containerClassName="w-full sm:w-72"
              />
            </div>
          </CardHeader>
          <CardContent>
            <DataTable
              columns={auditColumns}
              data={auditLogs}
              rowKey={(a) => a.id}
              caption="Log aktivitas audit toko"
              isLoading={isLoading}
              emptyState={
                <EmptyState
                  title="Belum ada catatan audit"
                  description="Aktivitas operasional penting akan tercatat otomatis di sini."
                />
              }
            />
            {auditTotal > 20 ? (
              <TablePagination
                total={auditTotal}
                offset={auditOffset}
                limit={20}
                onOffsetChange={setAuditOffset}
                className="mt-4"
              />
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      <Modal
        open={createUserOpen}
        onClose={() => setCreateUserOpen(false)}
        title="Tambah Akun Staf Toko"
        size="sm"
        footer={
          <>
            <Button variant="outline" onClick={() => setCreateUserOpen(false)}>
              Batal
            </Button>
            <Button
              variant="primary"
              isLoading={isCreatingUser}
              disabled={!newUserName.trim() || !newUserEmail.trim() || newUserPassword.length < 8}
              onClick={() => void handleCreateUser()}
            >
              Buat Akun
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5">
          <Input
            label="Nama Lengkap"
            required
            value={newUserName}
            onChange={(e) => setNewUserName(e.target.value)}
          />
          <Input
            label="Email"
            type="email"
            required
            value={newUserEmail}
            onChange={(e) => setNewUserEmail(e.target.value)}
          />
          <PasswordInput
            label="Kata Sandi"
            required
            value={newUserPassword}
            onChange={(e) => setNewUserPassword(e.target.value)}
            helperText="Minimal 8 karakter dengan huruf besar, kecil, angka, dan simbol."
          />
          <Select
            label="Peran Staf"
            value={newUserRole}
            onChange={(e) => setNewUserRole(e.target.value as UserRole)}
            options={[
              { value: "cashier", label: "Kasir" },
              { value: "store_admin", label: "Administrator Toko" },
            ]}
          />
        </div>
      </Modal>

      <ConfirmationDialog
        open={Boolean(deactivatingUser)}
        onClose={() => setDeactivatingUser(null)}
        onConfirm={handleDeactivateUser}
        title="Nonaktifkan Akun Staf?"
        description={`Akun ${deactivatingUser?.full_name ?? ""} akan segera dikeluarkan dari seluruh sesi aktif.`}
        confirmLabel="Ya, Nonaktifkan"
        tone="danger"
      />
    </div>
  );
}
