import * as React from "react";
import {
  AlertCircle,
  CheckCircle2,
  Inbox,
  Loader2,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { Button } from "@/components/ui/Button";

export interface StateViewProps {
  title: string;
  description: string;
  nextStep?: string;
  icon?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}

export function EmptyState({
  title = "Belum ada data",
  description = "Belum ada data untuk ditampilkan saat ini.",
  icon,
  action,
  className,
}: Partial<StateViewProps>) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-dashed border-border-strong bg-surface px-6 py-10 text-center",
        className,
      )}
    >
      <span className="mb-3 inline-flex h-12 w-12 items-center justify-center rounded-full bg-surface-subtle text-text-muted">
        {icon ?? <Inbox className="h-6 w-6" aria-hidden="true" />}
      </span>
      <h3 className="text-base font-semibold text-text-primary">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-text-secondary">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function LoadingState({
  title = "Memuat data...",
  description = "Mohon tunggu sebentar selagi aplikasi menyiapkan tampilan Anda.",
  className,
}: {
  title?: string;
  description?: string;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-border bg-surface px-6 py-12 text-center",
        className,
      )}
    >
      <Loader2 className="mb-3 h-7 w-7 animate-spin text-primary" aria-hidden="true" />
      <p className="text-sm font-semibold text-text-primary">{title}</p>
      <p className="mt-1 max-w-sm text-xs text-text-secondary">{description}</p>
    </div>
  );
}

export function ErrorState({
  title = "Gagal memuat data",
  description = "Terjadi kendala saat mengambil data dari server.",
  nextStep = "Periksa koneksi Anda lalu coba muat ulang.",
  requestId,
  onRetry,
  action,
  className,
}: {
  title?: string;
  description?: string;
  nextStep?: string;
  requestId?: string | null;
  onRetry?: () => void;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-danger-border bg-surface px-6 py-10 text-center",
        className,
      )}
    >
      <span className="mb-3 inline-flex h-12 w-12 items-center justify-center rounded-full bg-danger-soft text-danger">
        <AlertCircle className="h-6 w-6" aria-hidden="true" />
      </span>
      <h3 className="text-base font-semibold text-text-primary">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-text-secondary">{description}</p>
      {nextStep ? <p className="mt-1.5 max-w-md text-xs font-medium text-text-muted">{nextStep}</p> : null}
      {requestId ? (
        <p className="mt-2 font-mono text-[11px] text-text-muted">Ref: {requestId}</p>
      ) : null}
      <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
        {onRetry ? (
          <Button
            variant="outline"
            size="sm"
            onClick={onRetry}
            leftIcon={<RefreshCw className="h-4 w-4" />}
          >
            Coba Lagi
          </Button>
        ) : null}
        {action}
      </div>
    </div>
  );
}

export function SuccessState({
  title,
  description,
  action,
  className,
}: StateViewProps) {
  return (
    <div
      role="status"
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-success-border bg-surface px-6 py-10 text-center",
        className,
      )}
    >
      <span className="mb-3 inline-flex h-12 w-12 items-center justify-center rounded-full bg-success-soft text-success">
        <CheckCircle2 className="h-6 w-6" aria-hidden="true" />
      </span>
      <h3 className="text-base font-semibold text-text-primary">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-text-secondary">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function AccessDeniedState({
  title = "Akses Tidak Diizinkan",
  description = "Akun Anda tidak memiliki izin untuk membuka halaman ini.",
  nextStep = "Kembali ke beranda sesuai peran Anda atau hubungi pemilik/administrator toko.",
  action,
  className,
}: Partial<StateViewProps>) {
  return (
    <div
      role="alert"
      className={cn(
        "mx-auto flex max-w-lg flex-col items-center justify-center rounded-2xl border border-warning-border bg-surface px-6 py-10 text-center shadow-xs",
        className,
      )}
    >
      <span className="mb-3 inline-flex h-14 w-14 items-center justify-center rounded-full bg-warning-soft text-warning">
        <ShieldAlert className="h-7 w-7" aria-hidden="true" />
      </span>
      <h2 className="text-lg font-bold text-text-primary">{title}</h2>
      <p className="mt-1.5 text-sm text-text-secondary">{description}</p>
      {nextStep ? <p className="mt-2 text-xs text-text-muted">{nextStep}</p> : null}
      {action ? <div className="mt-5 flex flex-wrap justify-center gap-2">{action}</div> : null}
    </div>
  );
}
