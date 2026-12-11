"use client";

import * as React from "react";
import {
  Activity,
  Check,
  Copy,
  KeyRound,
  Plus,
  Power,
  RefreshCw,
  Shield,
  SlidersHorizontal,
  UserCheck,
  UserPlus,
  Users,
} from "lucide-react";
import { notificationService, userService } from "@/services";
import { useAuth } from "@/features/auth/AuthProvider";
import {
  DELEGATABLE_ADMIN_PERMISSIONS,
  REVOCABLE_ADMIN_PERMISSIONS,
  ROLE_LABELS,
  hasPermission,
} from "@/lib/permissions/rbac";
import { formatDateTimeID } from "@/lib/utils/format";
import { ApiClientError } from "@/types/api";
import type {
  Permission,
  StoreAccountQuotaSummary,
  UserProfile,
  UserRole,
} from "@/types/auth";
import type { AuditLogItem } from "@/types/notification";
import {
  Alert,
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  Modal,
  useToast,
} from "@/components/feedback";
import { UserRoleBadge } from "@/components/shared";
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
  StatusBadge,
  type DataTableColumn,
} from "@/components/ui";

function generateStrongPassword(length = 12): string {
  const upper = "ABCDEFGHJKLMNPQRSTUVWXYZ";
  const lower = "abcdefghijkmnopqrstuvwxyz";
  const digits = "23456789";
  const symbols = "!@#$%";
  const all = upper + lower + digits + symbols;
  const pick = (pool: string) => pool[Math.floor(Math.random() * pool.length)] ?? "A";
  const chars = [pick(upper), pick(lower), pick(digits), pick(symbols)];
  while (chars.length < length) {
    chars.push(pick(all));
  }
  return chars.sort(() => Math.random() - 0.5).join("");
}

interface OneTimeCredentialCard {
  fullName: string;
  email: string;
  password: string;
  role: UserRole;
  title: string;
}

export function TeamManagementFeature() {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const isOwner = user?.role === "store_owner" && hasPermission(user, "users:manage");
  const canReadAudit = hasPermission(user, "audit:read");

  const [users, setUsers] = React.useState<UserProfile[]>([]);
  const [quota, setQuota] = React.useState<StoreAccountQuotaSummary | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  // Create Account Modal
  const [createOpen, setCreateOpen] = React.useState(false);
  const [newName, setNewName] = React.useState("");
  const [newEmail, setNewEmail] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [newRole, setNewRole] = React.useState<UserRole>("cashier");
  const [initialGrants, setInitialGrants] = React.useState<Permission[]>([]);
  const [isCreating, setIsCreating] = React.useState(false);

  // One-time Credential Card Modal
  const [credentialCard, setCredentialCard] = React.useState<OneTimeCredentialCard | null>(null);
  const [copiedKey, setCopiedKey] = React.useState<string | null>(null);

  // Deactivate confirmation
  const [deactivatingUser, setDeactivatingUser] = React.useState<UserProfile | null>(null);

  // Permission Override Modal (Owner only)
  const [permTarget, setPermTarget] = React.useState<UserProfile | null>(null);
  const [selectedGrants, setSelectedGrants] = React.useState<Permission[]>([]);
  const [selectedRevokes, setSelectedRevokes] = React.useState<Permission[]>([]);
  const [isSavingPerms, setIsSavingPerms] = React.useState(false);

  // User Activity Drawer/Modal
  const [activityTarget, setActivityTarget] = React.useState<UserProfile | null>(null);
  const [activityLogs, setActivityLogs] = React.useState<AuditLogItem[]>([]);
  const [isLoadingActivity, setIsLoadingActivity] = React.useState(false);

  const loadUsers = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await userService.listUsers({ limit: 100, offset: 0 });
      setUsers(res.items);
      setQuota(res.quota ?? null);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat daftar akun",
              userMessage: "Daftar akun internal toko belum dapat dimuat.",
              nextStep: "Coba muat ulang halaman.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  const canCreateAdmin = isOwner && (!quota || quota.store_admin.remaining > 0);
  const canCreateCashier = !quota || quota.cashier.remaining > 0;
  const allQuotasFull = !canCreateAdmin && !canCreateCashier;

  const openCreateModal = () => {
    setNewName("");
    setNewEmail("");
    setNewPassword(generateStrongPassword());
    setNewRole(canCreateCashier ? "cashier" : "store_admin");
    setInitialGrants([]);
    setCreateOpen(true);
  };

  const handleCopyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 2000);
    } catch {
      pushToast({ tone: "warning", title: "Salin manual diperlukan" });
    }
  };

  const handleCreateAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || !newEmail.trim() || newPassword.length < 8) return;
    setIsCreating(true);
    try {
      const created = await userService.createUser({
        full_name: newName.trim(),
        email: newEmail.trim().toLowerCase(),
        password: newPassword,
        role: isOwner ? newRole : "cashier",
        ...(isOwner && newRole === "store_admin" && initialGrants.length > 0
          ? { permission_overrides: { grant: initialGrants, revoke: [] } }
          : {}),
      });
      setCreateOpen(false);
      setCredentialCard({
        title: "Akun Akses Berhasil Dibuat",
        fullName: created.full_name,
        email: created.email,
        password: newPassword,
        role: created.role,
      });
      pushToast({
        tone: "success",
        title: "Akun akses berhasil dibuat",
        message: `Kredensial untuk ${created.full_name} siap dibagikan.`,
      });
      await loadUsers();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal membuat akun akses",
        message: apiErr?.userMessage ?? "Periksa kuota peran, email, dan kebijakan kata sandi.",
      });
    } finally {
      setIsCreating(false);
    }
  };

  const handleDeactivate = async () => {
    if (!deactivatingUser) return;
    try {
      await userService.deactivateUser(deactivatingUser.id);
      pushToast({
        tone: "info",
        title: "Akun dinonaktifkan",
        message: "Sesi aktif akun tersebut telah dicabut. Riwayat transaksi tetap terjaga.",
      });
      setDeactivatingUser(null);
      await loadUsers();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menonaktifkan akun",
        message: apiErr?.userMessage ?? "Pemilik toko aktif terakhir tidak dapat dinonaktifkan.",
      });
    }
  };

  const handleActivate = async (target: UserProfile) => {
    try {
      await userService.updateUserStatus(target.id, {
        account_status: "active",
        ...(target.pending_supplier_id ? { link_supplier_id: target.pending_supplier_id } : {}),
      });
      pushToast({
        tone: "success",
        title: "Akun diaktifkan kembali",
        message: `${target.full_name} kini dapat login kembali.`,
      });
      await loadUsers();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mengaktifkan akun",
        message: apiErr?.userMessage ?? "Periksa kuota aktif peran tersebut.",
      });
    }
  };

  const handleResetPassword = async (target: UserProfile) => {
    try {
      const res = await userService.resetUserPassword(target.id);
      if (res.generated_password) {
        setCredentialCard({
          title: "Sandi Akses Direset",
          fullName: res.user.full_name,
          email: res.user.email,
          password: res.generated_password,
          role: res.user.role,
        });
      }
      pushToast({
        tone: "success",
        title: "Kata sandi berhasil direset",
        message: `${res.revoked_sessions} sesi aktif sebelumnya telah dicabut.`,
      });
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal mereset kata sandi",
        message: apiErr?.userMessage ?? "Coba kembali beberapa saat lagi.",
      });
    }
  };

  const openPermissionsModal = (target: UserProfile) => {
    setPermTarget(target);
    setSelectedGrants((target.permission_overrides?.grant ?? []) as Permission[]);
    setSelectedRevokes((target.permission_overrides?.revoke ?? []) as Permission[]);
  };

  const handleSavePermissions = async () => {
    if (!permTarget) return;
    setIsSavingPerms(true);
    try {
      await userService.updateUserPermissions(permTarget.id, {
        grant: selectedGrants,
        revoke: selectedRevokes,
      });
      pushToast({
        tone: "success",
        title: "Izin akses diperbarui",
        message: `Perubahan izin ${permTarget.full_name} tercatat di log audit.`,
      });
      setPermTarget(null);
      await loadUsers();
    } catch (err) {
      const apiErr = err instanceof ApiClientError ? err : null;
      pushToast({
        tone: "danger",
        title: apiErr?.userTitle ?? "Gagal menyimpan izin",
        message: apiErr?.userMessage ?? "Periksa kembali kombinasi izin yang dipilih.",
      });
    } finally {
      setIsSavingPerms(false);
    }
  };

  const openActivityModal = async (target: UserProfile) => {
    setActivityTarget(target);
    setActivityLogs([]);
    setIsLoadingActivity(true);
    try {
      const res = await notificationService.listAuditLogs({
        actor_id: target.id,
        limit: 20,
        offset: 0,
      });
      setActivityLogs(res.items);
    } catch {
      setActivityLogs([]);
    } finally {
      setIsLoadingActivity(false);
    }
  };

  const togglePermItem = (
    list: Permission[],
    setter: React.Dispatch<React.SetStateAction<Permission[]>>,
    perm: Permission,
  ) => {
    setter(list.includes(perm) ? list.filter((p) => p !== perm) : [...list, perm]);
  };

  const columns: DataTableColumn<UserProfile>[] = [
    {
      key: "user",
      header: "Pengguna",
      render: (row) => (
        <div>
          <p className="font-semibold text-text-primary">{row.full_name}</p>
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
      key: "overrides",
      header: "Izin Khusus",
      render: (row) => {
        const gCount = row.permission_overrides?.grant?.length ?? 0;
        const rCount = row.permission_overrides?.revoke?.length ?? 0;
        if (row.role === "store_owner") {
          return <Badge tone="info">Akses Penuh Pemilik</Badge>;
        }
        if (gCount === 0 && rCount === 0) {
          return <span className="text-xs text-text-muted">Standar peran</span>;
        }
        return (
          <div className="flex flex-wrap gap-1">
            {gCount > 0 ? <Badge tone="success">+{gCount} delegasi</Badge> : null}
            {rCount > 0 ? <Badge tone="warning">-{rCount} dibatasi</Badge> : null}
          </div>
        );
      },
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <div>
          <StatusBadge
            tone={row.is_active ? "success" : "neutral"}
            label={row.is_active ? "Aktif" : "Nonaktif"}
          />
          {row.last_login_at ? (
            <p className="mt-1 text-[11px] text-text-muted">
              Login: {formatDateTimeID(row.last_login_at)}
            </p>
          ) : null}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Tindakan",
      align: "right",
      render: (row) => {
        if (row.id === user?.id) {
          return <span className="text-xs text-text-muted">Akun Anda</span>;
        }
        const isStaff = row.role === "store_admin" || row.role === "cashier";
        return (
          <div className="flex flex-wrap justify-end gap-1.5">
            {isOwner && row.role === "store_admin" ? (
              <Button
                variant="outline"
                size="sm"
                leftIcon={<SlidersHorizontal className="h-3.5 w-3.5" />}
                onClick={() => openPermissionsModal(row)}
              >
                Izin
              </Button>
            ) : null}
            {isStaff ? (
              <Button
                variant="ghost"
                size="sm"
                leftIcon={<KeyRound className="h-3.5 w-3.5" />}
                onClick={() => void handleResetPassword(row)}
              >
                Reset Sandi
              </Button>
            ) : null}
            {isOwner && canReadAudit ? (
              <Button
                variant="ghost"
                size="sm"
                leftIcon={<Activity className="h-3.5 w-3.5" />}
                onClick={() => void openActivityModal(row)}
              >
                Aktivitas
              </Button>
            ) : null}
            {row.is_active ? (
              <Button
                variant="ghost"
                size="sm"
                className="text-danger hover:bg-danger-soft"
                leftIcon={<Power className="h-3.5 w-3.5" />}
                onClick={() => setDeactivatingUser(row)}
              >
                Nonaktifkan
              </Button>
            ) : (
              <Button
                variant="outline"
                size="sm"
                leftIcon={<UserCheck className="h-3.5 w-3.5" />}
                onClick={() => void handleActivate(row)}
              >
                Aktifkan
              </Button>
            )}
          </div>
        );
      },
    },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={isOwner ? "Manajemen Akun Akses" : "Kelola Akun Kasir"}
        description="Akun Administrator dan Kasir hanya dapat di-generate dari akun utama Mitra UMKM dengan batas kuota aktif."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Manajemen Akun" }]}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void loadUsers()}
              leftIcon={<RefreshCw className="h-4 w-4" />}
            >
              Muat Ulang
            </Button>
            <Button
              variant="primary"
              disabled={allQuotasFull}
              onClick={openCreateModal}
              leftIcon={<UserPlus className="h-4 w-4" />}
            >
              Generate Akun Akses
            </Button>
          </div>
        }
      />

      <Alert
        tone="info"
        title="Kontrol Akses Terpusat Mitra UMKM"
        message="Pendaftaran mandiri untuk Administrator dan Kasir dinonaktifkan demi keamanan. Nonaktifkan akun tidak menghapus riwayat transaksi historis dan langsung mencabut sesi login aktif."
      />

      {/* Quota Summary Cards */}
      {quota ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {isOwner ? (
            <Card variant="tonal-blue" padding="md">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-xs font-bold uppercase tracking-wider text-text-secondary">
                    Kuota Administrator Toko
                  </p>
                  <p className="mt-1 text-2xl font-bold tabular-nums">
                    {quota.store_admin.active} / {quota.store_admin.limit} aktif
                  </p>
                  <p className="mt-0.5 text-xs text-text-secondary">
                    Tersisa {quota.store_admin.remaining} slot aktif ({quota.store_admin.total} total terdaftar)
                  </p>
                </div>
                <Shield className="h-8 w-8 text-primary" aria-hidden="true" />
              </div>
            </Card>
          ) : null}

          <Card variant="tonal-yellow" padding="md">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-xs font-bold uppercase tracking-wider text-text-secondary">
                  Kuota Akun Kasir
                </p>
                <p className="mt-1 text-2xl font-bold tabular-nums">
                  {quota.cashier.active} / {quota.cashier.limit} aktif
                </p>
                <p className="mt-0.5 text-xs text-text-secondary">
                  Tersisa {quota.cashier.remaining} slot aktif ({quota.cashier.total} total terdaftar)
                </p>
              </div>
              <Users className="h-8 w-8 text-secondary" aria-hidden="true" />
            </div>
          </Card>
        </div>
      ) : null}

      {/* Accounts Table */}
      <Card padding="lg">
        <CardHeader>
          <CardTitle>Daftar Akun Internal Toko</CardTitle>
          <CardDescription>
            Kelola status aktif, reset kata sandi, izin khusus Administrator, dan pantau aktivitas.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {error ? (
            <ErrorState
              title={error.userTitle}
              description={error.userMessage}
              onRetry={() => void loadUsers()}
            />
          ) : (
            <DataTable
              columns={columns}
              data={users}
              rowKey={(row) => row.id}
              isLoading={isLoading}
              emptyState={
                <EmptyState
                  title="Belum Ada Akun Staf"
                  description="Klik 'Generate Akun Akses' untuk membuat akun Administrator atau Kasir."
                  action={
                    <Button variant="primary" size="sm" onClick={openCreateModal}>
                      <Plus className="mr-1 h-4 w-4" />
                      Generate Akun Akses
                    </Button>
                  }
                />
              }
            />
          )}
        </CardContent>
      </Card>

      {/* Generate Account Modal */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Generate Akun Akses Internal"
        size="md"
      >
        <form onSubmit={handleCreateAccount} className="flex flex-col gap-4">
          <Select
            label="Peran Akun"
            value={newRole}
            onChange={(e) => {
              setNewRole(e.target.value as UserRole);
              setInitialGrants([]);
            }}
            disabled={!isOwner}
            options={[
              {
                value: "cashier",
                label: quota
                  ? `Kasir (${quota.cashier.active}/${quota.cashier.limit} aktif)`
                  : "Kasir",
                disabled: !canCreateCashier,
              },
              ...(isOwner
                ? [
                    {
                      value: "store_admin",
                      label: quota
                        ? `Administrator Toko (${quota.store_admin.active}/${quota.store_admin.limit} aktif)`
                        : "Administrator Toko",
                      disabled: !canCreateAdmin,
                    },
                  ]
                : []),
            ]}
          />

          <Input
            label="Nama Lengkap"
            placeholder="Contoh: Budi Santoso"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            required
          />

          <Input
            label="Email Login"
            type="email"
            placeholder="kasir1@tokoanda.id"
            value={newEmail}
            onChange={(e) => setNewEmail(e.target.value)}
            required
          />

          <div className="flex flex-col gap-2">
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <PasswordInput
                  label="Kata Sandi Awal (min. 8 karakter)"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  required
                />
              </div>
              <Button
                type="button"
                variant="outline"
                onClick={() => setNewPassword(generateStrongPassword())}
              >
                Acak Sandi
              </Button>
            </div>
          </div>

          {isOwner && newRole === "store_admin" ? (
            <div className="rounded-xl border border-border bg-surface-subtle p-3">
              <p className="text-xs font-semibold text-text-primary">
                Delegasi Izin Tambahan (Opsional — Semua Nonaktif Secara Default)
              </p>
              <div className="mt-2.5 flex flex-col gap-2">
                {DELEGATABLE_ADMIN_PERMISSIONS.map((perm) => (
                  <Checkbox
                    key={perm.permission}
                    label={perm.label}
                    checked={initialGrants.includes(perm.permission)}
                    onChange={() =>
                      togglePermItem(initialGrants, setInitialGrants, perm.permission)
                    }
                  />
                ))}
              </div>
            </div>
          ) : null}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setCreateOpen(false)}>
              Batal
            </Button>
            <Button type="submit" variant="primary" isLoading={isCreating}>
              Buat Akun Sekarang
            </Button>
          </div>
        </form>
      </Modal>

      {/* One-time Credential Card Modal */}
      <Modal
        open={Boolean(credentialCard)}
        onClose={() => setCredentialCard(null)}
        title={credentialCard?.title ?? "Kredensial Akun"}
        size="md"
      >
        {credentialCard ? (
          <div className="flex flex-col gap-4">
            <Alert
              tone="warning"
              title="Simpan Kredensial Ini Sekarang"
              message="Kata sandi hanya ditampilkan satu kali demi keamanan. Bagikan kredensial berikut secara privat kepada staf terkait."
            />
            <div className="rounded-2xl border border-border bg-surface-subtle p-4 text-sm">
              <div className="flex items-center justify-between gap-2 pb-2">
                <span className="font-semibold text-text-primary">{credentialCard.fullName}</span>
                <Badge tone="info">{ROLE_LABELS[credentialCard.role]}</Badge>
              </div>
              <div className="mt-2 space-y-2 border-t border-border pt-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-text-muted">Email:</span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-semibold">{credentialCard.email}</span>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void handleCopyText("email", credentialCard.email)}
                    >
                      {copiedKey === "email" ? (
                        <Check className="h-3.5 w-3.5 text-success" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" />
                      )}
                    </Button>
                  </div>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-text-muted">Kata Sandi:</span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-semibold">
                      {credentialCard.password}
                    </span>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void handleCopyText("pw", credentialCard.password)}
                    >
                      {copiedKey === "pw" ? (
                        <Check className="h-3.5 w-3.5 text-success" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" />
                      )}
                    </Button>
                  </div>
                </div>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <Button
                variant="outline"
                onClick={() =>
                  void handleCopyText(
                    "all",
                    `Login Kulakan (${ROLE_LABELS[credentialCard.role]})\nEmail: ${credentialCard.email}\nPassword: ${credentialCard.password}`,
                  )
                }
              >
                {copiedKey === "all" ? "Tersalin!" : "Salin Semua Kredensial"}
              </Button>
              <Button variant="primary" onClick={() => setCredentialCard(null)}>
                Selesai
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Permission Override Modal (Owner only) */}
      <Modal
        open={Boolean(permTarget)}
        onClose={() => setPermTarget(null)}
        title={`Atur Izin Akses: ${permTarget?.full_name ?? ""}`}
        size="md"
      >
        {permTarget ? (
          <div className="flex flex-col gap-4">
            <div className="rounded-xl border border-border bg-surface-subtle p-3">
              <p className="text-xs font-bold uppercase tracking-wider text-text-secondary">
                Delegasi Izin Tambahan
              </p>
              <div className="mt-2.5 flex flex-col gap-2.5">
                {DELEGATABLE_ADMIN_PERMISSIONS.map((perm) => (
                  <Checkbox
                    key={perm.permission}
                    label={perm.label}
                    description={perm.description}
                    checked={selectedGrants.includes(perm.permission)}
                    onChange={() =>
                      togglePermItem(selectedGrants, setSelectedGrants, perm.permission)
                    }
                  />
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-border bg-surface-subtle p-3">
              <p className="text-xs font-bold uppercase tracking-wider text-text-secondary">
                Batasi Izin Bawaan Administrator
              </p>
              <div className="mt-2.5 flex flex-col gap-2.5">
                {REVOCABLE_ADMIN_PERMISSIONS.map((perm) => (
                  <Checkbox
                    key={perm.permission}
                    label={`Cabut: ${perm.label}`}
                    description={perm.description}
                    checked={selectedRevokes.includes(perm.permission)}
                    onChange={() =>
                      togglePermItem(selectedRevokes, setSelectedRevokes, perm.permission)
                    }
                  />
                ))}
              </div>
            </div>

            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setPermTarget(null)}>
                Batal
              </Button>
              <Button
                variant="primary"
                isLoading={isSavingPerms}
                onClick={() => void handleSavePermissions()}
              >
                Simpan Perubahan Izin
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Activity Audit Log Modal */}
      <Modal
        open={Boolean(activityTarget)}
        onClose={() => setActivityTarget(null)}
        title={`Riwayat Aktivitas: ${activityTarget?.full_name ?? ""}`}
        size="lg"
      >
        {isLoadingActivity ? (
          <p className="py-6 text-center text-sm text-text-muted">Memuat aktivitas...</p>
        ) : activityLogs.length === 0 ? (
          <EmptyState
            title="Belum Ada Aktivitas Tercatat"
            description="Aktivitas operasional dan perubahan akun akan muncul di sini."
          />
        ) : (
          <ul className="flex max-h-96 flex-col gap-2 overflow-y-auto">
            {activityLogs.map((log) => (
              <li
                key={log.id}
                className="flex items-center justify-between gap-3 rounded-xl border border-border p-3 text-xs"
              >
                <div>
                  <p className="font-mono font-semibold text-text-primary">{log.action}</p>
                  <p className="text-text-muted">
                    {log.entity_type} · {log.entity_id.slice(0, 8)}
                  </p>
                </div>
                <span className="tabular-nums text-text-secondary">
                  {formatDateTimeID(log.created_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Modal>

      {/* Deactivate Confirm Dialog */}
      <ConfirmationDialog
        open={Boolean(deactivatingUser)}
        onClose={() => setDeactivatingUser(null)}
        onConfirm={() => void handleDeactivate()}
        title="Nonaktifkan Akun Ini?"
        description={`Akun ${deactivatingUser?.full_name ?? ""} akan langsung logout dan tidak dapat masuk kembali sampai diaktifkan ulang.`}
        confirmLabel="Ya, Nonaktifkan"
        cancelLabel="Batal"
        tone="danger"
      />
    </div>
  );
}
