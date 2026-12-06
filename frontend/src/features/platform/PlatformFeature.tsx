"use client";

import * as React from "react";
import { Activity, RefreshCw, ShieldCheck } from "lucide-react";
import { userService, type HealthReadyResponse } from "@/services/user.service";
import { ApiClientError } from "@/types/api";
import type { UserProfile } from "@/types/auth";
import { Alert, EmptyState, ErrorState } from "@/components/feedback";
import { UserRoleBadge } from "@/components/shared";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  DataTable,
  PageHeader,
  Skeleton,
  StatusBadge,
  type DataTableColumn,
} from "@/components/ui";

export function PlatformFeature() {
  const [health, setHealth] = React.useState<HealthReadyResponse | null>(null);
  const [users, setUsers] = React.useState<UserProfile[]>([]);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiClientError | null>(null);

  const loadPlatform = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [h, u] = await Promise.all([
        userService.getHealthReady().catch(() => null),
        userService.listUsers({ limit: 50, offset: 0 }),
      ]);
      setHealth(h);
      setUsers(u.items);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              status: 0,
              code: "UNKNOWN",
              userTitle: "Gagal memuat administrasi platform",
              userMessage: "Data sistem tidak dapat dimuat saat ini.",
              nextStep: "Muat ulang kembali.",
              isRetryable: true,
            }),
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadPlatform();
  }, [loadPlatform]);

  const columns: DataTableColumn<UserProfile>[] = [
    {
      key: "name",
      header: "Akun Platform / Pemilik Toko",
      render: (row) => (
        <div>
          <p className="font-semibold">{row.full_name}</p>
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
      render: (row) => (
        <StatusBadge
          tone={row.is_active ? "success" : "neutral"}
          label={row.is_active ? "Aktif" : "Nonaktif"}
        />
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Administrasi Platform"
        description="Pemantauan kesehatan layanan dan pengelolaan akun tingkat sistem yang terpisah tegas dari data operasional privat toko."
        breadcrumbs={[{ label: "Kulakan" }, { label: "Administrasi Platform" }]}
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={() => void loadPlatform()}
            leftIcon={<RefreshCw className="h-4 w-4" />}
          >
            Muat Ulang
          </Button>
        }
      />

      <Alert
        tone="info"
        title="Isolasi Multi-Tenant Aktif"
        message="Administrator Sistem tidak memiliki akses ke omzet, transaksi POS, stok batch, maupun laporan keuangan privat toko."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Card variant="tonal-blue" className="flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase tracking-wide text-on-primary-container">
              Status Backend API
            </p>
            <Activity className="h-5 w-5 text-primary" />
          </div>
          <div className="mt-3 flex items-center gap-2">
            {isLoading && !health ? (
              <Skeleton className="h-6 w-24 rounded-full" />
            ) : (
              <StatusBadge
                tone={health?.status === "ready" ? "success" : "warning"}
                label={health?.status === "ready" ? "Ready" : "Tidak Siap"}
              />
            )}
            {health?.checks?.database?.latency_ms ? (
              <span className="text-xs tabular-nums text-text-secondary">
                DB Latency: {health.checks.database.latency_ms.toFixed(1)} ms
              </span>
            ) : null}
          </div>
        </Card>

        <Card variant="tonal-yellow" className="flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase tracking-wide text-on-secondary-container">
              Total Akun Terkelola
            </p>
            <ShieldCheck className="h-5 w-5 text-on-secondary-container" />
          </div>
          {isLoading && users.length === 0 ? (
            <Skeleton className="mt-2 h-8 w-24 rounded-xl" />
          ) : (
            <p className="mt-2 text-2xl font-bold tabular-nums">{users.length} akun</p>
          )}
        </Card>
      </div>

      {error ? (
        <ErrorState
          title={error.userTitle}
          description={error.userMessage}
          onRetry={() => void loadPlatform()}
        />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Daftar Akun Sistem &amp; Pemilik Toko</CardTitle>
            <CardDescription>Sesuai kewenangan `platform:manage` dari backend.</CardDescription>
          </CardHeader>
          <CardContent>
            <DataTable
              columns={columns}
              data={users}
              rowKey={(u) => u.id}
              caption="Daftar akun platform"
              isLoading={isLoading}
              emptyState={
                <EmptyState title="Belum ada akun" description="Tidak ada akun yang dapat ditampilkan." />
              }
            />
          </CardContent>
        </Card>
      )}
    </div>
  );
}
